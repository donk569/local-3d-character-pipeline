"""ComfyUI → 本地混元3D → Blender 绑骨 → 动画 → GLB 全本地流水线

每个阶段跑完后停下，等前端点「确认」才进入下一阶段。
"""
import json
import os
import shutil
import sys
import subprocess
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, field_validator

# 项目根目录默认取 app.py 所在目录（换盘/换用户不用改），可用 PIPE_ROOT 覆盖
ROOT = os.path.abspath(os.environ.get("PIPE_ROOT") or os.path.dirname(os.path.abspath(__file__)))
# 允许测试/多实例用环境变量换工作目录（默认仍是 <ROOT>\work）
WORK = os.environ.get("PIPE_WORK") or os.path.join(ROOT, "work")
BLENDER = os.path.abspath(os.environ.get("BLENDER_EXE") or r"D:\blender\blender.exe")
H3D_ROOT = os.path.abspath(os.environ.get("HY3D_ROOT") or r"D:\ai\Hunyuan3D-2")
H3D_PY = (os.environ.get("HY3D_PY")
          or os.path.join(H3D_ROOT, ".venv", "Scripts", "python.exe"))
H3D_GEN = os.path.join(ROOT, "tools", "gen3d.py")
H3D_ENV = {
    "U2NET_HOME": os.path.abspath(os.environ.get("U2NET_HOME") or r"D:\ai\models\u2net"),
    "HF_HOME": os.path.abspath(os.environ.get("HF_HOME") or r"D:\ai\models\hf-cache"),
    "HY3D_WEIGHTS": os.path.abspath(os.environ.get("HY3D_WEIGHTS") or r"D:\ai\models\hunyuan3d"),
    "HY3D_ROOT": H3D_ROOT,
    "HY3D_REMBG_MODEL": os.environ.get("HY3D_REMBG_MODEL") or "bria-rmbg",
}
COMFY = (os.environ.get("COMFY_URL") or "http://127.0.0.1:8188").rstrip("/")

STAGES = [
    {"key": "image", "title": "① 生图", "desc": "提示词 → Flux 出角色图"},
    {"key": "mesh", "title": "② 图生3D", "desc": "图片 → 本地混元3D 出 GLB"},
    {"key": "rig", "title": "③ 绑骨", "desc": "减面 · 测体型 · 骨架 · 蒙皮 · X光校验"},
    {"key": "anim", "title": "④ 动画", "desc": "步态规划 · 写帧 · 贴地 · 自检"},
    {"key": "export", "title": "⑤ 导出", "desc": "材质归一 · 导出 GLB + 清单"},
]
STAGE_KEYS = [s["key"] for s in STAGES]

# 每个阶段的产物文件（重跑某一步时要清掉后面阶段的旧文件，避免拿到上次的模型/动画）
STAGE_OUTPUTS = {
    "image": ["01_image.png", "01_sheet.png", "01_view_left.png", "01_view_back.png"],
    "mesh": ["02_model.glb", "02_mesh_preview.png"],
    "rig": ["03_rig.blend", "rig_metrics.json", "rig_preview"],
    "anim": ["04_anim.blend", "anim_metrics.json", "anim_preview"],
    "export": ["05_final.glb", "05_colored.glb", "05_manifest.json", "05_manifest_status.json"],
}
STAGE_ARTIFACT_KEYS = {
    "image": ["image", "view_left", "view_back"],
    "mesh": ["mesh", "mesh_size", "mesh_preview"],
    "rig": ["rig_blend", "rig_rest", "rig_xray"],
    "anim": ["anim_blend", "anim_gif", "anim_frame"],
    "export": ["final_glb", "colored_glb", "manifest"],
}

CFG_DEFAULTS = {"prompt": "", "english": False, "steps": 20, "width": 832,
                "height": 1216, "seed": 0, "char_height": 1.75, "faces": 80000,
                "texture": False, "mv": False}

app = FastAPI(title="本地出模流水线")
os.makedirs(WORK, exist_ok=True)
app.mount("/static", StaticFiles(directory=os.path.join(ROOT, "static")), name="static")
app.mount("/work", StaticFiles(directory=WORK), name="work")

runs = {}
_lock = threading.Lock()

# ---- 落盘与保留策略 ----
RETENTION_DAYS = int(os.environ.get("PIPE_RETENTION_DAYS", "7"))     # 超过多少天清理
RETENTION_MAX_RUNS = int(os.environ.get("PIPE_RETENTION_RUNS", "20"))  # 最多保留多少个任务
RETENTION_KEEP_NEWEST = 5                                              # 最近 5 个永不自动删


def run_json(rid):
    return os.path.join(WORK, rid, "run.json")


def save_run(run):
    """把任务状态写进 run.json（原子替换，避免写一半断电）"""
    try:
        os.makedirs(run["dir"], exist_ok=True)
        payload = {
            "id": run["id"], "cfg": run["cfg"], "status": run["status"],
            "stage_index": run["stage_index"], "stage_status": run["stage_status"],
            "artifacts": run["artifacts"], "metrics": run["metrics"],
            "error": run.get("error"),
            "created_at": run.get("created_at"), "updated_at": time.time(),
            "log": run["log"][-200:],
        }
        tmp = run_json(run["id"]) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
        os.replace(tmp, run_json(run["id"]))
    except Exception as e:
        print("[save_run]", e, flush=True)


def load_all_runs():
    """启动时恢复历史任务；上次正在跑的标记为中断"""
    n = 0
    if not os.path.isdir(WORK):
        return n
    for rid in os.listdir(WORK):
        if rid.startswith("_"):
            continue
        p = run_json(rid)
        if not os.path.isfile(p):
            continue
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        rid = d.get("id") or rid
        d["dir"] = os.path.join(WORK, rid)
        d["busy"] = False
        d.setdefault("log", [])
        if not isinstance(d["log"], list):
            d["log"] = []
        # 老版本 run.json 缺字段时补齐，避免 KeyError / IndexError
        d.setdefault("artifacts", {})
        d.setdefault("metrics", {})
        d.setdefault("error", None)
        d.setdefault("created_at", _safe_mtime(p, time.time()))
        cfg = d.get("cfg") if isinstance(d.get("cfg"), dict) else {}
        d["cfg"] = {**CFG_DEFAULTS, **cfg}
        ss = d.get("stage_status") if isinstance(d.get("stage_status"), dict) else {}
        d["stage_status"] = {k: ss.get(k, "pending") for k in STAGE_KEYS}
        try:
            d["stage_index"] = max(0, min(int(d.get("stage_index") or 0), len(STAGES) - 1))
        except (TypeError, ValueError):
            d["stage_index"] = 0
        if d.get("status") not in ("idle", "running", "waiting_confirm",
                                   "error", "finished"):
            d["status"] = "idle"
        if d.get("status") == "running" or "running" in d["stage_status"].values():
            for k, v in list(d["stage_status"].items()):
                if v == "running":
                    d["stage_status"][k] = "error"
            d["status"] = "error"
            d["error"] = "服务重启导致中断，可重新跑该阶段"
            d["log"].append(f"[{now()}] 服务重启，任务标记为中断")
        runs[rid] = d
        n += 1
    return n


def cleanup_runs(force=False):
    """按保留策略删除旧任务目录：超过 RETENTION_DAYS 天或超过 RETENTION_MAX_RUNS 个"""
    if not os.path.isdir(WORK):
        return []
    # 内存里有、磁盘上已经没有的，顺手丢掉
    for rid in list(runs):
        if not os.path.isdir(runs[rid].get("dir") or os.path.join(WORK, rid)):
            runs.pop(rid, None)
    items = []
    for rid in os.listdir(WORK):
        d = os.path.join(WORK, rid)
        if rid.startswith("_") or not os.path.isdir(d) or not os.path.isfile(run_json(rid)):
            continue
        try:
            mt = os.path.getmtime(run_json(rid))
        except OSError:
            continue
        items.append((mt, rid, d))
    items.sort(reverse=True)
    nowt = time.time()
    deleted = []
    for idx, (mt, rid, d) in enumerate(items):
        if rid in runs and runs[rid].get("busy"):
            continue
        age_days = (nowt - mt) / 86400.0
        too_old = age_days > RETENTION_DAYS
        too_many = idx >= RETENTION_MAX_RUNS
        keep_newest = idx < RETENTION_KEEP_NEWEST
        if keep_newest and not force:
            continue
        if too_old or too_many or force:
            ok = _purge_dir(d)
            if ok:
                runs.pop(rid, None)
                deleted.append(rid)
    return deleted


def _purge_dir(d):
    """尽力删除目录；服务进程可能被禁止删除文件，则改名隔离，等外部脚本清扫"""
    try:
        shutil.rmtree(d, ignore_errors=True)
    except Exception:
        pass
    if not os.path.exists(d):
        return True
    # 兜底：改名成 _trash_*，让任务列表里看不见，外部脚本会真正删除
    trash = os.path.join(WORK, "_trash_" + os.path.basename(d))
    try:
        if os.path.exists(trash):
            shutil.rmtree(trash, ignore_errors=True)
        os.rename(d, trash)
        return True
    except Exception as e:
        print("[purge] 无法处理", d, repr(e)[:100], flush=True)
        return False


def _remove(p):
    """删文件/目录，失败不抛（可能被别的进程占着）"""
    try:
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
        elif os.path.exists(p):
            os.remove(p)
    except OSError:
        pass


def strip_outputs(d, names):
    for n in names:
        _remove(os.path.join(d, n.replace("/", os.sep)))


def reset_downstream(run, idx):
    """重跑第 idx 步：把后面步骤的产物和状态清掉，避免沿用上次的旧模型/旧动画"""
    d = run["dir"]
    for j, key in enumerate(STAGE_KEYS):
        if j <= idx:
            continue
        strip_outputs(d, STAGE_OUTPUTS[key])
        run["stage_status"][key] = "pending"
        for k in STAGE_ARTIFACT_KEYS[key]:
            run["artifacts"].pop(k, None)
        run.setdefault("metrics", {}).pop(key, None)


def _safe_mtime(p, default=0.0):
    try:
        return os.path.getmtime(p)
    except OSError:
        return default


def _decode_log(chunk):
    """子进程日志可能是 UTF-8，也可能被 Windows 写成 GBK，都试一遍"""
    for enc in ("utf-8", "gbk"):
        try:
            return chunk.decode(enc)
        except UnicodeDecodeError:
            continue
    return chunk.decode("utf-8", "replace")


def sweep_trash():
    """清掉隔离区（外部进程权限下才能真正删掉）"""
    n = 0
    for name in os.listdir(WORK):
        if not name.startswith("_trash_"):
            continue
        p = os.path.join(WORK, name)
        shutil.rmtree(p, ignore_errors=True)
        if not os.path.exists(p):
            n += 1
    return n


def cleanup_loop():
    while True:
        time.sleep(6 * 3600)
        try:
            gone = cleanup_runs()
            if gone:
                print(f"[cleanup] 自动清理 {len(gone)} 个旧任务: {gone}", flush=True)
        except Exception as e:
            print("[cleanup]", e, flush=True)



class NewRun(BaseModel):
    prompt: str
    english: bool = False
    steps: int = 20
    width: int = 832
    height: int = 1216
    seed: int = 0
    char_height: float = 1.75
    faces: int = 80000
    texture: bool = False
    mv: bool = False          # 三视图模式：额外生成左侧/背面，喂给多视角模型

    # 参数都要卡边界：手填/旧 localStorage 里的脏值会把 ComfyUI 拖死或让 Blender 崩
    @field_validator("prompt")
    @classmethod
    def _v_prompt(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("提示词不能为空")
        return v[:2000]

    @field_validator("steps")
    @classmethod
    def _v_steps(cls, v):
        return max(1, min(int(v), 60))

    @field_validator("width", "height")
    @classmethod
    def _v_size(cls, v):
        v = max(256, min(int(v), 1536))
        return v - v % 8

    @field_validator("seed")
    @classmethod
    def _v_seed(cls, v):
        return max(0, min(int(v), 2**63 - 1))

    @field_validator("char_height")
    @classmethod
    def _v_height(cls, v):
        return max(0.3, min(float(v), 4.0))

    @field_validator("faces")
    @classmethod
    def _v_faces(cls, v):
        return max(2000, min(int(v), 400000))


def now():
    return time.strftime("%H:%M:%S")


def log(run, msg):
    run["log"].append(f"[{now()}] {msg}")
    if len(run["log"]) > 300:
        del run["log"][:100]


def set_state(run, status, stage=None):
    run["status"] = status
    if stage:
        run["stage_status"][stage] = status


# ---------------- 阶段1：ComfyUI 生图 ----------------
def comfy_graph(run, cfg, text_override=None, seed_override=None):
    text = text_override or cfg["prompt"]
    mode = "关闭(直通·纯英文)" if cfg["english"] else "词典+机翻(推荐)"
    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "flux1-dev-Q4_K_S.gguf"}},
        "2": {"class_type": "DualCLIPLoaderGGUF", "inputs": {
            "clip_name1": "t5xxl_fp8_e4m3fn.safetensors",
            "clip_name2": "clip_l.safetensors", "type": "flux"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
        "55": {"class_type": "ZhEnPromptTranslate", "inputs": {
            "中文提示词": text, "翻译模式": mode, "保留原文": "否"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": ["55", 0], "clip": ["2", 0]}},
        "5": {"class_type": "FluxGuidance", "inputs": {"guidance": 3.5, "conditioning": ["4", 0]}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["2", 0]}},
        "7": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["6", 0]}},
        "8": {"class_type": "EmptySD3LatentImage", "inputs": {
            "width": cfg["width"], "height": cfg["height"], "batch_size": 1}},
        "9": {"class_type": "KSampler", "inputs": {
            "seed": (seed_override if seed_override is not None else cfg["seed"]) or 12345,
            "steps": cfg["steps"], "cfg": 1.0,
            "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0,
            "model": ["1", 0], "positive": ["5", 0], "negative": ["7", 0], "latent_image": ["8", 0]}},
        "10": {"class_type": "VAEDecode", "inputs": {"samples": ["9", 0], "vae": ["3", 0]}},
        "11": {"class_type": "SaveImage", "inputs": {"filename_prefix": "pipe_" + run["id"][:8], "images": ["10", 0]}},
    }


def http_json(url, payload=None, timeout=60):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        # ComfyUI 校验失败时会在 body 里给节点错误，别只抛 "HTTP Error 400"
        try:
            detail = e.read().decode("utf-8", "replace")[:600]
        except Exception:
            detail = ""
        raise RuntimeError(f"ComfyUI 返回 {e.code}：{detail or e.reason}") from e


def _generate_one(run, cfg, dst_name, text=None, seed=None, label=""):
    """提交一次 ComfyUI 出图并存到 dst_name，返回相对文件名"""
    resp = http_json(COMFY + "/prompt",
                     {"prompt": comfy_graph(run, cfg, text, seed), "client_id": "pipe"})
    pid = resp["prompt_id"]
    log(run, f"{label}prompt_id={pid}，等待出图…")

    t0 = time.time()
    while time.time() - t0 < 900:
        h = http_json(f"{COMFY}/history/{pid}")
        if h and pid in h:
            outs = h[pid].get("outputs", {})
            imgs = []
            for node in outs.values():
                imgs += node.get("images", [])
            if not imgs:
                raise RuntimeError("ComfyUI 没有返回图片")
            img = imgs[0]
            q = urllib.parse.urlencode({"filename": img["filename"],
                                        "subfolder": img.get("subfolder", ""),
                                        "type": img.get("type", "output")})
            dst = os.path.join(run["dir"], dst_name)
            os.makedirs(run["dir"], exist_ok=True)
            with urllib.request.urlopen(f"{COMFY}/view?{q}", timeout=60) as r, open(dst, "wb") as f:
                f.write(r.read())
            log(run, f"{label}出图完成（{time.time()-t0:.0f}s）→ {img['filename']}")
            return dst_name
        time.sleep(3)
    raise RuntimeError(f"{label}ComfyUI 超时（15 分钟）")


SHEET_HINT = ("，同一张图里并排画出这个角色的三个视角：正面、正侧面、背面，"
              "三个形象大小一致、等距排列、都是完整全身，纯白背景，光照统一，"
              "画面上不要任何文字和标注")


def stage_image(run):
    cfg = run["cfg"]
    d = run["dir"]
    try:
        http_json(COMFY + "/system_stats", timeout=5)
    except Exception as e:
        raise RuntimeError(f"ComfyUI 没在运行（{e}）。请先双击桌面 ComfyUI") from e

    # 重跑生图：先清掉上一轮的图与三视图，避免旧的 view_left/back 被下一阶段误用
    strip_outputs(d, STAGE_OUTPUTS["image"])
    for k in STAGE_ARTIFACT_KEYS["image"]:
        run["artifacts"].pop(k, None)

    # 三视图：一次画出转面图，再切成三张（角色天然一致，比画三次靠谱得多）
    if cfg.get("mv"):
        c2 = dict(cfg)
        c2["width"], c2["height"] = 1216, 832          # 横版才放得下三个形象
        log(run, "生成三视图转面图（横版）…")
        _generate_one(run, c2, "01_sheet.png",
                      text=cfg["prompt"] + SHEET_HINT, label="转面图 ")
        log(run, "自动切分三视图…")
        import subprocess as sp
        r = sp.run([sys.executable, os.path.join(ROOT, "tools", "split_views.py"),
                    os.path.join(run["dir"], "01_sheet.png"), run["dir"]],
                   capture_output=True, text=True, encoding="utf-8", errors="replace")
        for line in (r.stdout or "").splitlines():
            if line.startswith("[split]"):
                log(run, line)
        ok = all(os.path.exists(os.path.join(run["dir"], n)) for n in
                 ("01_image.png", "01_view_left.png", "01_view_back.png"))
        if not ok:
            log(run, "切分失败，退回单图（用整张转面图）")
            shutil.copy(os.path.join(run["dir"], "01_sheet.png"),
                        os.path.join(run["dir"], "01_image.png"))
            run["artifacts"]["image"] = "01_image.png"
        else:
            run["artifacts"].update({"image": "01_image.png",
                                     "view_left": "01_view_left.png",
                                     "view_back": "01_view_back.png"})
            log(run, "三视图就绪：正面 / 侧面 / 背面")
        return

    log(run, "提交 ComfyUI 任务…")
    resp = http_json(COMFY + "/prompt", {"prompt": comfy_graph(run, cfg), "client_id": "pipe"})
    pid = resp["prompt_id"]
    log(run, f"prompt_id={pid}，等待出图…")

    t0 = time.time()
    while time.time() - t0 < 900:
        h = http_json(f"{COMFY}/history/{pid}")
        if h and pid in h:
            outs = h[pid].get("outputs", {})
            imgs = []
            for node in outs.values():
                imgs += node.get("images", [])
            if not imgs:
                raise RuntimeError("ComfyUI 没有返回图片")
            img = imgs[0]
            q = urllib.parse.urlencode({"filename": img["filename"],
                                        "subfolder": img.get("subfolder", ""),
                                        "type": img.get("type", "output")})
            dst = os.path.join(run["dir"], "01_image.png")
            with urllib.request.urlopen(f"{COMFY}/view?{q}", timeout=60) as r, open(dst, "wb") as f:
                f.write(r.read())
            run["artifacts"]["image"] = "01_image.png"
            log(run, f"出图完成（{time.time()-t0:.0f}s）→ {img['filename']}")
            return
        time.sleep(3)
    raise RuntimeError("ComfyUI 超时（15 分钟）")


# ---------------- 阶段2：本地混元3D ----------------
def run_bat(run, name, cmd, env=None, cwd=None, timeout=2400):
    """通过 ShellExecute 执行子进程。

    某些启动上下文里 Popen 会被系统拒绝（退出码 5、无输出），
    而 os.startfile 走 ShellExecute 不受影响，所以统一改成：
    生成 .bat → startfile → 轮询日志与退出码文件。
    """
    d = run["dir"]
    os.makedirs(d, exist_ok=True)
    jobs = os.path.join(ROOT, "_jobs")
    os.makedirs(jobs, exist_ok=True)
    bat = os.path.join(jobs, run["id"] + "_" + name + ".bat")
    logf = os.path.join(d, f"_{name}.log")
    done = os.path.join(d, f"_{name}.done")
    for f in (logf, done):
        if os.path.exists(f):
            try:
                os.remove(f)
            except OSError:
                pass

    lines = ["@echo off", "chcp 65001 >nul",
             # 子进程（混元3D 的 python）默认按系统代码页输出中文，日志会变乱码
             'set "PYTHONIOENCODING=utf-8"', 'set "PYTHONUTF8=1"']
    if cwd:
        lines.append(f'cd /d "{cwd}"')
    for k, v in (env or {}).items():
        lines.append(f'set "{k}={v}"')
    q = " ".join(f'"{a}"' if (" " in str(a) or not str(a)) else str(a) for a in cmd)
    lines.append(f'{q} >> "{logf}" 2>&1')
    lines.append(f'echo %ERRORLEVEL% > "{done}"')
    with open(bat, "w", encoding="ascii", errors="replace", newline="\r\n") as f:
        f.write("\r\n".join(lines) + "\r\n")

    log(run, f"run {name}: {os.path.basename(str(cmd[0]))}")
    started = False
    try:
        os.startfile(bat)
        # startfile 在部分上下文/线程里静默失效，5 秒内没有产出就换 cmd 兜底
        for _ in range(10):
            time.sleep(0.5)
            if os.path.exists(logf) or os.path.exists(done):
                started = True
                break
    except Exception:
        started = False

    if not started:
        log(run, "startfile 未生效，改用 cmd 启动")
        try:
            p = subprocess.Popen(["cmd.exe", "/c", bat],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            run["_proc"] = p
        except Exception as ex:
            raise RuntimeError(f"无法启动 {name}: {ex!r}") from ex

    pos = 0
    tail = ""            # 上次读到的半行，等下一块补齐
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(2)
        if os.path.exists(logf):
            try:
                with open(logf, "rb") as f:
                    f.seek(pos)
                    chunk = f.read()
                    pos = f.tell()
                tail += _decode_log(chunk)
                if "\n" in tail:
                    body, tail = tail.rsplit("\n", 1)
                    for ln in body.splitlines():
                        if ln.strip():
                            log(run, ln.strip()[:400])
            except OSError:
                pass
        if os.path.exists(done):
            time.sleep(1)
            if tail.strip():          # 补上日志最后没有换行的那半行
                log(run, tail.strip()[:400])
                tail = ""
            try:
                rc = int((open(done, encoding="utf-8", errors="replace").read().strip() or "1").split()[0])
            except Exception:
                rc = 1
            if rc == 0:
                return
            raise RuntimeError(f"{name} 失败，退出码 {rc}")
    raise RuntimeError(f"{name} 超时（{timeout}s）")


def stream(cmd, run, env=None, cwd=None):
    """兼容老调用：统一走 run_bat"""
    run_bat(run, "step", cmd, env=env, cwd=cwd)




def stage_mesh(run):
    src = os.path.join(run["dir"], "01_image.png")
    if not os.path.exists(src):
        raise RuntimeError("缺上一步的图")
    out = os.path.join(run["dir"], "02_model.glb")

    # 有三视图就走多视角模型（形状明显更准），否则单图
    # 只有这轮确实选了三视图、且三张都在，才走多视角；否则退回单图
    l = os.path.join(run["dir"], "01_view_left.png")
    b = os.path.join(run["dir"], "01_view_back.png")
    if run["cfg"].get("mv") and os.path.exists(l):
        cmd = [H3D_PY, H3D_GEN, "--front", src, "-o", out, "--res", "380", "--steps", "50"]
        cmd += ["--left", l]
        if os.path.exists(b):
            cmd += ["--back", b]
        log(run, "三视图 → 多视角模型（更慢但形状更准）…")
    else:
        cmd = [H3D_PY, H3D_GEN, src, "-o", out, "--res", "380", "--steps", "50"]
        log(run, "单图 → 单视角模型…")
    # 注意：不给 gen3d 传 --texture。官方 paint 权重与仓库代码版本不匹配（已证实跑不通），
    # 上色统一在导出阶段用顶点色投影完成（见 vertex_color.py）。
    log(run, "本地混元3D 生成中（8GB 显存约 2~4 分钟）…")
    stream(cmd, run, env=H3D_ENV, cwd=H3D_ROOT)
    if not os.path.exists(out):
        raise RuntimeError("3D 模型没有生成")
    run["artifacts"]["mesh"] = "02_model.glb"
    run["artifacts"]["mesh_size"] = f"{os.path.getsize(out)/1024/1024:.1f} MB"
    log(run, f"模型完成：{run['artifacts']['mesh_size']}")

    # 快速渲染一张预览
    prev = os.path.join(run["dir"], "02_mesh_preview.png")
    try:
        stream([BLENDER, "-b", "--python", os.path.join(ROOT, "blender", "preview.py"),
                "--", "--glb", out, "--out", prev], run)
        if os.path.exists(prev):
            run["artifacts"]["mesh_preview"] = "02_mesh_preview.png"
    except Exception as e:
        log(run, f"预览渲染跳过：{e}")


# ---------------- 阶段3：绑骨 ----------------
def stage_rig(run):
    src = os.path.join(run["dir"], "02_model.glb")
    if not os.path.exists(src):
        raise RuntimeError("缺 3D 模型")
    outdir = os.path.join(run["dir"], "rig_preview")
    metrics = os.path.join(run["dir"], "rig_metrics.json")

    # 先只做体型判定：四足/非人形直接跳过绑骨（自动腰带骨架对圆胖动物必错）
    log(run, "判定体型（是否适合自动绑骨）…")
    # 旧指标可能是上一次绑骨留下的，先删掉再跑，避免误判
    _remove(metrics)
    stream([BLENDER, "-b", "--python", os.path.join(ROOT, "blender", "rig.py"), "--",
            "--glb", src, "--probe", "1",
            "--height", str(run["cfg"]["char_height"]), "--faces", str(run["cfg"]["faces"]),
            "--outdir", outdir, "--metrics", metrics], run)
    try:
        probe = json.load(open(metrics, encoding="utf-8"))
    except Exception:
        probe = {}
        log(run, "⚠️ 体型判定没有产出指标（Blender 可能崩了），按人形继续尝试绑骨")
    arch = probe.get("archetype", "")
    if arch and arch != "humanoid" and arch != "biped_small":
        run["_skip"] = True
        # 清掉可能残留的旧骨架/旧动画，避免导出阶段误用
        strip_outputs(run["dir"], ["03_rig.blend", "04_anim.blend"])
        run["metrics"]["rig"] = {"archetype": arch,
                                 "archetype_reason": probe.get("archetype_reason", ""),
                                 "blocked": True,
                                 "blocked_reason": probe.get("archetype_reason") or "非人形",
                                 "skipped": True}
        log(run, f"⏭ 跳过绑骨：判定为 {arch}（{probe.get('archetype_reason','')}）")
        log(run, "   这类造型四肢与躯干黏连，自动骨架会插到体外，硬做只会得到坏动画")
        log(run, "   已保留静态模型，第⑤步导出时仍会上色")
        return
    log(run, f"体型：{arch or '未知'}，适合自动绑骨，继续…")

    log(run, "Blender 绑骨中（减面 → 测量 → 骨架 → 蒙皮）…")
    _remove(metrics)
    stream([BLENDER, "-b", "--python", os.path.join(ROOT, "blender", "rig.py"), "--",
            "--glb", src, "--out", os.path.join(run["dir"], "03_rig.blend"),
            "--height", str(run["cfg"]["char_height"]), "--faces", str(run["cfg"]["faces"]),
            "--outdir", outdir, "--metrics", metrics], run)
    if not os.path.exists(metrics):
        raise RuntimeError("绑骨没有产出指标文件（Blender 异常退出，看日志）")
    m = json.load(open(metrics, encoding="utf-8"))
    if not m.get("ok"):
        raise RuntimeError(m.get("error", "绑骨失败"))
    if not os.path.exists(os.path.join(run["dir"], "03_rig.blend")):
        raise RuntimeError("绑骨工程没有生成（03_rig.blend 不存在）")
    run["metrics"]["rig"] = {k: m.get(k) for k in
                             ("archetype", "archetype_reason", "weights", "bone_check", "feasibility")}
    run["artifacts"]["rig_blend"] = "03_rig.blend"
    for f in ("01_rest.png", "02_xray.png"):
        if os.path.exists(os.path.join(outdir, f)):
            run["artifacts"]["rig_" + f.split("_")[1].split(".")[0]] = f"rig_preview/{f}"
    bc = (m.get("bone_check") or {})
    total, bad = bc.get("bones", 0), bc.get("problem_bones", 0)
    feas = (m.get("feasibility") or {})
    bad_ratio = (bad / total) if total else 0
    blocked = bad_ratio > 0.25 or not bc.get("ok", True)
    run["metrics"]["rig"]["blocked"] = bool(blocked)
    run["metrics"]["rig"]["blocked_reason"] = (
        f"{bad}/{total} 根骨骼落在模型外面" if blocked else ""
    )
    if blocked:
        log(run, f"⚠️ 骨架检查未通过：{bad}/{total} 根骨在模型外（阈值 25%）")
        log(run, "   常见原因：参考图里四肢与躯干黏连（圆胖/合并造型），自动骨架无法定位关节")
        for r in (feas.get("reasons") or [])[:2]:
            log(run, f"   体型限制：{r}")
    log(run, "绑骨完成")


# ---------------- 阶段4：动画 ----------------
def stage_anim(run):
    blend = os.path.join(run["dir"], "03_rig.blend")
    if not os.path.exists(blend):
        rig_m = (run.get("metrics") or {}).get("rig") or {}
        if rig_m.get("skipped"):
            run["_skip"] = True
            log(run, "⏭ 跳过动画：上一步已判定不适合自动绑骨")
            return
        raise RuntimeError("缺绑骨工程")
    rig_m = (run.get("metrics") or {}).get("rig") or {}
    if rig_m.get("blocked"):
        run["_skip"] = True
        log(run, f"⏭ 跳过动画：{rig_m.get('blocked_reason') or '骨架检查未通过'}")
        log(run, "   继续下去只会得到「肢体被拉扯」的垃圾动画，所以这里主动停下")
        log(run, "   建议：① 参考图让四肢与躯干分开（别黏成一团）② 或直接用直立人形角色")
        return

    outdir = os.path.join(run["dir"], "anim_preview")
    metrics = os.path.join(run["dir"], "anim_metrics.json")
    log(run, "Blender 生成走路循环 + 自检…")
    _remove(metrics)                      # 防止读到上次的指标
    stream([BLENDER, "-b", blend, "--python", os.path.join(ROOT, "blender", "anim.py"), "--",
            "--outdir", outdir, "--metrics", metrics,
            "--blend", os.path.join(run["dir"], "04_anim.blend")], run)
    if not os.path.exists(metrics):
        raise RuntimeError("动画没有产出指标（Blender 异常退出，看日志）")
    m = json.load(open(metrics, encoding="utf-8"))
    if not m.get("ok"):
        raise RuntimeError(m.get("error", "动画失败"))
    run["metrics"]["anim"] = m.get("verify", {})
    run["artifacts"]["anim_blend"] = "04_anim.blend"

    # 用后端 Pillow 合成 GIF（Blender 自带 Python 没有 Pillow）
    try:
        from PIL import Image
        seq = sorted(f for f in os.listdir(outdir)
                     if f.startswith("seq_") and f.endswith(".png"))
        if seq:
            imgs = [Image.open(os.path.join(outdir, f)).convert("RGB") for f in seq]
            gif = os.path.join(outdir, "anim.gif")
            imgs[0].save(gif, save_all=True, append_images=imgs[1:],
                         duration=int(1000 / 12), loop=0)
            for im in imgs:
                im.close()
            run["artifacts"]["anim_gif"] = "anim_preview/anim.gif"
            log(run, f"GIF 合成完成（{len(imgs)} 帧）")
    except Exception as e:
        log(run, f"GIF 合成跳过：{e}")

    if os.path.exists(os.path.join(outdir, "frame_mid.png")):
        run["artifacts"]["anim_frame"] = "anim_preview/frame_mid.png"
    log(run, "动画完成")


# ---------------- 阶段5：导出 ----------------
def stage_export(run):
    d = run["dir"]
    anim_blend = os.path.join(d, "04_anim.blend")
    rig_blend = os.path.join(d, "03_rig.blend")
    mesh_glb = os.path.join(d, "02_model.glb")

    out_glb = os.path.join(d, "05_final.glb")
    manifest = os.path.join(d, "05_manifest.json")

    if os.path.exists(anim_blend):
        base, extra = anim_blend, []
        log(run, "导出 GLB + 清单（带骨骼动画）…")
    elif os.path.exists(rig_blend):
        base, extra = rig_blend, []
        log(run, "导出 GLB + 清单（带骨骼，无动画）…")
    elif os.path.exists(mesh_glb):
        # 动物/非人形：没有骨骼，直接导出静态模型（仍会上色）
        base, extra = None, ["--in_glb", mesh_glb]
        log(run, "导出静态模型（这个体型不做骨骼，仅导出网格）…")
    else:
        raise RuntimeError("缺模型文件，无法导出")

    # 名字优先用任务名，没有就从提示词里摘一段（清单里可读性好一点）
    name = run["cfg"].get("name") or (run["cfg"].get("prompt") or "").strip()[:24] or "character"
    _remove(out_glb)                      # 上次导出的残留会让"成功"判断失真
    _remove(manifest)
    cmd = [BLENDER, "-b"] + ([base] if base else []) + [
        "--python", os.path.join(ROOT, "blender", "export.py"), "--",
        "--glb", out_glb, "--manifest", manifest,
        "--name", name, "--faces", str(run["cfg"]["faces"]),
        "--image", os.path.join(d, "01_image.png")] + extra
    stream(cmd, run)
    status_path = manifest.replace(".json", "_status.json")
    if not os.path.exists(out_glb):
        detail = ""
        try:
            detail = (json.load(open(status_path, encoding="utf-8")).get("error") or "")
        except Exception:
            pass
        raise RuntimeError("GLB 没有导出" + (f"：{detail}" if detail else "（看日志）"))
    run["artifacts"]["final_glb"] = "05_final.glb"
    run["artifacts"]["manifest"] = "05_manifest.json"
    log(run, f"导出完成：{os.path.getsize(out_glb)/1024/1024:.1f} MB")

    # 贴图（投影顶点色）：零额外模型，秒级完成
    if run["cfg"].get("texture"):
        colored = os.path.join(run["dir"], "05_colored.glb")
        _remove(colored)
        log(run, "投影上色（顶点色）…")
        try:
            stream([BLENDER, "-b", "--python", os.path.join(ROOT, "blender", "vertex_color.py"), "--",
                    "--in_glb", out_glb, "--image", os.path.join(run["dir"], "01_image.png"),
                    "--glb", colored], run)
            if os.path.exists(colored):
                run["artifacts"]["colored_glb"] = "05_colored.glb"
                log(run, f"上色完成：{os.path.getsize(colored)/1024/1024:.1f} MB")
        except Exception as e:
            log(run, f"上色跳过：{e}")



STAGE_FN = {"image": stage_image, "mesh": stage_mesh, "rig": stage_rig,
            "anim": stage_anim, "export": stage_export}


def worker(run_id, key):
    run = runs.get(run_id)
    if not run:
        return
    os.makedirs(run["dir"], exist_ok=True)  # 目录可能被外部清掉，先确保存在
    set_state(run, "running", key)
    run.pop("_skip", None)
    t0 = time.time()
    try:
        STAGE_FN[key](run)
        if run.pop("_skip", False):
            run["stage_status"][key] = "skipped"
            run["status"] = "waiting_confirm"
            log(run, f"⏭ {key} 已跳过（自动检查未通过），等待确认")
        else:
            run["stage_status"][key] = "done"
            run["status"] = "waiting_confirm"
            log(run, f"✅ {key} 完成（{time.time()-t0:.0f}s），等待确认")
    except Exception as e:
        run["stage_status"][key] = "error"
        run["status"] = "error"
        run["error"] = str(e)
        log(run, f"❌ {key} 失败：{e}")
        log(run, traceback.format_exc()[-1200:])
    finally:
        run["busy"] = False
        save_run(run)


@app.post("/api/runs")
def create_run(cfg: NewRun):
    rid = uuid.uuid4().hex[:10]
    d = os.path.join(WORK, rid)
    os.makedirs(d, exist_ok=True)
    run = {
        "id": rid, "dir": d, "cfg": cfg.model_dump(), "status": "idle", "busy": False,
        "stage_index": 0,
        "stage_status": {s["key"]: "pending" for s in STAGES},
        "artifacts": {}, "metrics": {}, "log": [], "error": None,
    }
    run["created_at"] = time.time()
    log(run, f"新建任务：{cfg.prompt[:40]}")
    with _lock:
        runs[rid] = run
    save_run(run)
    return {"id": rid}


def _other_busy(rid):
    """8G 显存跑不了两个混元3D，同一时间只允许一个任务在跑阶段"""
    return any(r.get("busy") for k, r in runs.items() if k != rid)


@app.post("/api/runs/{rid}/run")
def start_stage(rid: str, force: bool = False):
    with _lock:
        run = runs.get(rid)
        if not run:
            raise HTTPException(404, "任务不存在")
        if run["busy"]:
            raise HTTPException(409, "当前阶段还在跑")
        if _other_busy(rid):
            raise HTTPException(409, "另一个任务正在跑，等它跑完再继续")
        if run["status"] == "finished" and not force:
            raise HTTPException(409, "任务已结束，请新建任务（或用「重跑本阶段」重新打开）")
        key = STAGES[run["stage_index"]]["key"]
        if run["stage_status"][key] == "done" and not force:
            raise HTTPException(409, "该阶段已完成，请确认后进入下一步")
        # 重跑/重试当前阶段：后面阶段的产物已经作废，先清干净
        reset_downstream(run, run["stage_index"])
        run["busy"] = True
        run["error"] = None
        if force:
            log(run, f"手动重跑 {key}（后面阶段的产物已清空）")
        save_run(run)
    threading.Thread(target=worker, args=(rid, key), daemon=True).start()
    return {"started": key}


@app.post("/api/runs/{rid}/confirm")
def confirm(rid: str):
    with _lock:
        run = runs.get(rid)
        if not run:
            raise HTTPException(404, "任务不存在")
        if run["busy"]:
            raise HTTPException(409, "还在跑")
        if _other_busy(rid):
            raise HTTPException(409, "另一个任务正在跑，等它跑完再继续")
        key = STAGES[run["stage_index"]]["key"]
        if run["stage_status"][key] not in ("done", "skipped"):
            raise HTTPException(409, "该阶段还没完成")
        if run["stage_index"] >= len(STAGES) - 1:
            run["status"] = "finished"
            log(run, "全部阶段完成")
            save_run(run)          # 必须落盘，否则重启后又是"待确认"
            return {"finished": True}
        run["stage_index"] += 1
        nxt = STAGES[run["stage_index"]]["key"]
        log(run, f"已确认 {key}，自动开始 {nxt}")
        run["busy"] = True
        run["error"] = None
        save_run(run)
    threading.Thread(target=worker, args=(rid, nxt), daemon=True).start()
    return {"next": nxt}


def _artifact_url(rid, value):
    """只有真正的文件才拼 URL；mesh_size 这类纯文本原样返回"""
    if not isinstance(value, str):
        return value
    if value.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".glb",
                               ".gltf", ".json", ".blend", ".zip")):
        return f"/work/{rid}/{value}"
    return value


@app.get("/api/runs/{rid}")
def get_run(rid: str):
    run = runs.get(rid)
    if not run:
        raise HTTPException(404, "任务不存在")
    idx = max(0, min(int(run.get("stage_index") or 0), len(STAGES) - 1))
    return {
        "id": rid,
        "status": run["status"],
        "busy": run["busy"],
        "error": run.get("error"),
        "stage_index": idx,
        "stage_key": STAGES[idx]["key"],
        "stage_status": run["stage_status"],
        "artifacts": {k: _artifact_url(rid, v) for k, v in run["artifacts"].items()},
        "metrics": run["metrics"],
        "log": run["log"][-40:],
        "cfg": run["cfg"],
    }


@app.get("/api/stages")
def stages():
    return STAGES


STAGE_FILES = {
    "image": ["01_image.png"],
    "mesh": ["02_model.glb", "02_mesh_preview.png"],
    "rig": ["03_rig.blend", "rig_metrics.json", "rig_preview/01_rest.png", "rig_preview/02_xray.png"],
    "anim": ["04_anim.blend", "anim_metrics.json", "anim_preview/anim.gif",
             "anim_preview/frame_mid.png", "anim_preview/frame_quarter.png"],
    "export": ["05_final.glb", "05_manifest.json", "05_colored.glb"],
}


@app.get("/api/runs/{rid}/zip/{stage}")
def zip_stage(rid: str, stage: str):
    if not _valid_rid(rid):
        raise HTTPException(400, "任务 ID 不合法")
    d = os.path.join(WORK, rid)
    if not os.path.isdir(d):
        raise HTTPException(404, "任务目录不存在")
    names = STAGE_FILES.get(stage)
    if not names:
        raise HTTPException(400, "未知阶段")
    run = runs.get(rid)
    if run and run.get("busy"):
        raise HTTPException(409, "这个阶段还在跑，跑完再打包")
    import zipfile
    zpath = os.path.join(d, f"{stage}_files.zip")
    have = 0
    try:
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for n in names:
                p = os.path.join(d, n.replace("/", os.sep))
                if os.path.isfile(p):
                    z.write(p, n)
                    have += 1
    except OSError as e:
        _remove(zpath)
        raise HTTPException(500, f"打包失败：{e}")
    if not have:
        _remove(zpath)                     # 别在任务目录里留下空包
        raise HTTPException(404, "这个阶段还没有产物")
    return FileResponse(zpath, filename=f"{rid}_{stage}.zip",
                        media_type="application/zip")


def _valid_rid(rid):
    return bool(rid) and len(rid) <= 40 and all(c.isalnum() or c in "_-" for c in rid)


def _inside_work(target):
    """路径必须在 work 目录里面（用 commonpath，别用 startswith 前缀判断）"""
    try:
        root = os.path.abspath(WORK)
        t = os.path.abspath(target)
        return os.path.commonpath([root, t]) == root
    except (ValueError, OSError):
        return False


@app.get("/api/open")
def open_folder(run: str = "", path: str = ""):
    """在资源管理器里打开任务目录（只允许 work 下的路径）"""
    if run and not _valid_rid(run):
        raise HTTPException(400, "任务 ID 不合法")
    target = path or os.path.join(WORK, run)
    if not _inside_work(target):
        raise HTTPException(403, "只允许打开任务目录")
    try:
        os.makedirs(target, exist_ok=True)
        os.startfile(target)
    except Exception as e:
        raise HTTPException(500, f"打开失败：{e}")
    return {"opened": target}


@app.get("/api/history")
def history(limit: int = 30):
    """侧栏历史：任务 ID / 提示词 / 状态 / 缩略图 / 时间"""
    out = []
    ids = set(runs.keys())
    if os.path.isdir(WORK):
        for n in os.listdir(WORK):
            if os.path.isdir(os.path.join(WORK, n)) and not n.startswith("_"):
                ids.add(n)
    for rid in ids:
        d = os.path.join(WORK, rid)
        if not os.path.isdir(d):
            runs.pop(rid, None)   # 目录已被外部清理，内存记录同步丢弃
            continue
        rj = run_json(rid)
        meta = runs.get(rid, {})
        if os.path.isfile(rj):
            try:
                disk = json.load(open(rj, encoding="utf-8"))
                meta = {**disk, **{k: v for k, v in meta.items() if k in ("busy", "status")}}
            except Exception:
                pass
        if not meta:
            continue
        thumb = None
        for cand in ("05_colored.glb", "05_final.glb", "02_mesh_preview.png",
                     "rig_preview/01_rest.png", "01_image.png"):
            fp = os.path.join(d, cand.replace("/", os.sep))
            if os.path.exists(fp):
                thumb = cand
                break
        preview = None
        if thumb and thumb.endswith(".png"):
            preview = f"/work/{rid}/{thumb}"
        elif os.path.exists(os.path.join(d, "01_image.png")):
            preview = f"/work/{rid}/01_image.png"
        try:
            mtime = os.path.getmtime(rj)
        except OSError:
            mtime = meta.get("created_at") or 0
        st = meta.get("status")
        try:
            s_idx = max(0, min(int(meta.get("stage_index") or 0), len(STAGES) - 1))
        except (TypeError, ValueError):
            s_idx = 0
        out.append({
            "id": rid,
            "prompt": (meta.get("cfg") or {}).get("prompt", ""),
            "status": st,
            "stage_index": s_idx,
            "stage_status": meta.get("stage_status", {}),
            "created_at": meta.get("created_at") or mtime,
            "mtime": mtime,
            "thumb": preview,
            "has_model": os.path.exists(os.path.join(d, "05_colored.glb"))
                         or os.path.exists(os.path.join(d, "05_final.glb")),
            "has_anim": os.path.exists(os.path.join(d, "anim_preview", "anim.gif")),
        })
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out[:limit]


@app.get("/api/library")
def library():
    """列出所有任务的产物，供「资源保存位置」面板使用"""
    out = []
    if not os.path.isdir(WORK):
        return out
    rids = [r for r in os.listdir(WORK) if not r.startswith("_")]
    # 排序时目录可能刚好被清掉，用安全取时间，别让接口 500
    rids.sort(key=lambda x: _safe_mtime(os.path.join(WORK, x)), reverse=True)
    for rid in rids:
        d = os.path.join(WORK, rid)
        if not os.path.isdir(d):
            continue
        files = []
        total = 0
        for root, _, fns in os.walk(d):
            for fn in fns:
                if (fn.startswith("_") or fn.endswith(".zip")
                        or fn.endswith("_status.json")):
                    continue
                p = os.path.join(root, fn)
                try:
                    sz = os.path.getsize(p)
                    mt = os.path.getmtime(p)
                except OSError:
                    continue
                rel = os.path.relpath(p, d).replace(os.sep, "/")
                files.append({"name": rel, "size": sz,
                              "url": f"/work/{rid}/{rel}", "mtime": mt})
                total += sz
        if not files:
            continue
        files.sort(key=lambda f: f["name"])
        out.append({
            "run": rid,
            "dir": d,
            "total": total,
            "files": files,
            "mtime": max(f["mtime"] for f in files),
        })
    return out


@app.get("/api/_selftest")
def selftest(mode: str = "basic"):
    """诊断：能否从服务进程拉起混元3D 的 python（只在开 PIPE_DEBUG=1 时可用，
    否则一个 URL 就能偷偷拉起几分钟的 GPU 任务）"""
    if not os.environ.get("PIPE_DEBUG"):
        raise HTTPException(404, "未开启调试接口（设 PIPE_DEBUG=1 后重启）")
    try:
        if mode == "basic":
            cmd = [H3D_PY, "-c", "print('ok')"]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            return {"mode": mode, "rc": p.returncode, "out": p.stdout.strip()[:200], "err": p.stderr.strip()[:400]}
        if mode == "cwd":
            cmd = [H3D_PY, "-c", "import os;print(os.getcwd())"]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=60, cwd=r"D:\ai\Hunyuan3D-2")
            return {"mode": mode, "rc": p.returncode, "out": p.stdout.strip()[:200], "err": p.stderr.strip()[:400]}
        if mode == "script":
            cmd = [H3D_PY, H3D_GEN, "--help"]
            env = os.environ.copy()
            env.update(H3D_ENV)
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=120,
                               cwd=r"D:\ai\Hunyuan3D-2", env=env)
            return {"mode": mode, "rc": p.returncode, "cmd": cmd,
                    "out": p.stdout.strip()[:400], "err": p.stderr.strip()[:800]}
        if mode == "stream":
            rid = sorted(os.listdir(WORK))[-1]
            src = os.path.join(WORK, rid, "01_image.png")
            out = os.path.join(WORK, rid, "02_model.glb")
            cmd = [H3D_PY, H3D_GEN, src, "-o", out, "--res", "380", "--steps", "50"]
            e = os.environ.copy()
            e.update(H3D_ENV)
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, encoding="utf-8", errors="replace", env=e,
                                 cwd=r"D:\ai\Hunyuan3D-2")
            lines = []
            for line in p.stdout:
                lines.append(line.rstrip()[:200])
            p.wait()
            return {"mode": mode, "rc": p.returncode, "tail": lines[-25:]}
        if mode == "thread":
            result = {}

            def job():
                e = os.environ.copy()
                e.update(H3D_ENV)
                p = subprocess.Popen([H3D_PY, "-c", "print('thread ok')"],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace",
                                     env=e, cwd=r"D:\ai\Hunyuan3D-2")
                out = p.stdout.read()
                p.wait()
                result.update(rc=p.returncode, out=out.strip()[:200])

            t = threading.Thread(target=job, daemon=True)
            t.start()
            t.join(60)
            return {"mode": mode, **result}
        if mode == "blender":
            p = subprocess.run([BLENDER, "-b", "--python-expr", "print('BL_OK')"],
                               capture_output=True, text=True, timeout=180)
            return {"mode": mode, "rc": p.returncode,
                    "out": p.stdout.strip()[-300:], "err": p.stderr.strip()[-300:]}
        if mode == "blender_cmd":
            p = subprocess.run(f'"{BLENDER}" -b --python-expr "print(\'BL_OK\')"',
                               capture_output=True, text=True, timeout=180, shell=True)
            return {"mode": mode, "rc": p.returncode,
                    "out": p.stdout.strip()[-300:], "err": p.stderr.strip()[-300:]}
        if mode == "startfile":
            bat = os.path.join(WORK, "_probe.bat")
            out = os.path.join(WORK, "_probe_out.txt")
            for f in (out,):
                if os.path.exists(f):
                    os.remove(f)
            with open(bat, "w", encoding="ascii", newline="\r\n") as f:
                f.write("@echo off\r\n")
                f.write(f'"{H3D_PY}" -c "print(\'SF_OK\')" > "{out}" 2>&1\r\n')
            os.startfile(bat)
            for _ in range(40):
                time.sleep(0.5)
                if os.path.exists(out) and os.path.getsize(out) > 0:
                    break
            return {"mode": mode, "out": open(out, encoding="utf-8", errors="replace").read().strip()[:200]
                    if os.path.exists(out) else "no output file"}
        return {"error": "unknown mode"}
    except Exception as e:
        return {"mode": mode, "error": repr(e)}



@app.post("/api/runs/{rid}/setstage/{idx}")
def set_stage(rid: str, idx: int):
    """调试用：跳转到指定阶段（仅当该阶段还没跑过）"""
    with _lock:
        run = runs.get(rid)
        if not run:
            raise HTTPException(404, "任务不存在")
        if run["busy"]:
            raise HTTPException(409, "还在跑")
        idx = max(0, min(idx, len(STAGES) - 1))
        run["stage_index"] = idx
        log(run, f"[调试] 跳到阶段 {idx}（{STAGES[idx]['key']}）")
        save_run(run)
    return {"stage_index": idx, "stage_key": STAGES[idx]["key"]}


def _sweep_jobs(max_age_days=2):
    """清掉 _jobs 里过期的 .bat（每次跑阶段都会生成一个）"""
    jobs = os.path.join(ROOT, "_jobs")
    if not os.path.isdir(jobs):
        return 0
    n, now_t = 0, time.time()
    for fn in os.listdir(jobs):
        if not fn.endswith(".bat"):
            continue
        p = os.path.join(jobs, fn)
        if now_t - _safe_mtime(p) > max_age_days * 86400:
            _remove(p)
            n += 1
    return n


@app.on_event("startup")
def _boot():
    n = load_all_runs()
    gone = cleanup_runs()
    swept = sweep_trash()
    jobs = _sweep_jobs()
    print(f"[boot] 恢复 {n} 个历史任务，清理 {len(gone)} 个过期任务，"
          f"清扫隔离区 {swept} 个，清旧脚本 {jobs} 个", flush=True)
    threading.Thread(target=cleanup_loop, daemon=True).start()


@app.get("/api/config")
def get_config():
    runs_info = []
    for rid, r in runs.items():
        runs_info.append({"id": rid, "status": r.get("status"),
                          "created_at": r.get("created_at")})
    total = 0
    for root, _, fns in os.walk(WORK):
        for fn in fns:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return {"retention_days": RETENTION_DAYS, "retention_max_runs": RETENTION_MAX_RUNS,
            "keep_newest": RETENTION_KEEP_NEWEST, "run_count": len(runs_info),
            "work_bytes": total, "work_dir": WORK}


@app.post("/api/cleanup")
def do_cleanup():
    gone = cleanup_runs()
    return {"deleted": gone, "count": len(gone)}


@app.get("/api/health")
def health():
    st = {"comfy": False, "blender": os.path.exists(BLENDER), "h3d": os.path.exists(H3D_PY)}
    try:
        http_json(COMFY + "/system_stats", timeout=3)
        st["comfy"] = True
    except Exception:
        pass
    return st


@app.get("/")
def index():
    return FileResponse(os.path.join(ROOT, "static", "index.html"),
                        headers={"Cache-Control": "no-store, max-age=0"})
