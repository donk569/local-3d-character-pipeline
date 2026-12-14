# 安装指南（Windows，逐步命令版）

> 目标：从零到能在浏览器里跑通五步。预计 1~2 小时，时间主要花在下载 30+ GB 模型。
> 全程建议放在 D 盘（默认路径都按 D 盘写，换盘见文末）。

## 0. 先确认硬件和驱动

```bat
nvidia-smi
```

- 显存 **≥ 6 GB**（8 GB 最舒服）；内存建议 16 GB。
- 看右上角 `CUDA Version`：
  - **≥ 13.0**（驱动 580+）→ 用 ComfyUI 的 `cu130` 包
  - **12.x**（驱动 550~579）→ 用 `cu126` 包
- 低于 12.0：先升级显卡驱动，否则混元3D 装不上。

磁盘预留 **50 GB**。

---

## 1. 项目本体 + 后端依赖

```bat
git clone https://github.com/donk569/local-3d-character-pipeline.git D:\pipeline
cd /d D:\pipeline
python -m venv py
py\Scripts\python.exe -m pip install -U pip
py\Scripts\python.exe -m pip install -r requirements.txt
```

国内网络慢可以加镜像：

```bat
py\Scripts\python.exe -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

验证：

```bat
py\Scripts\python.exe -c "import fastapi,uvicorn,PIL;print('ok')"
```

> 没有 `git`？直接下 [Release 懒人包](https://github.com/donk569/local-3d-character-pipeline/releases/latest/download/local-3d-character-pipeline-v1.0.0.zip) 解压到 `D:\pipeline` 也行。

---

## 2. ComfyUI（阶段①）

### 2.1 下载便携版

到 [ComfyUI Releases](https://github.com/comfyanonymous/ComfyUI/releases/latest) 下载：

- 驱动新：`ComfyUI_windows_portable_nvidia.7z`（内置 cu130）
- 驱动旧（<580）：`ComfyUI_windows_portable_nvidia_cu126.7z`

解压到 `D:\comfuUI`，确认存在：

```
D:\comfuUI\ComfyUI\main.py
D:\comfuUI\python_embeded\python.exe
D:\comfuUI\run_nvidia_gpu.bat
```

双击 `run_nvidia_gpu.bat` 跑一次，浏览器能打开 `http://127.0.0.1:8188` 就算成功，然后关掉。

### 2.2 装节点

```bat
git clone https://github.com/city96/ComfyUI-GGUF D:\comfuUI\ComfyUI\custom_nodes\ComfyUI-GGUF
xcopy /E /I D:\pipeline\comfyui_nodes\comfyui-zh-prompt-translate D:\comfuUI\ComfyUI\custom_nodes\comfyui-zh-prompt-translate
D:\comfuUI\python_embeded\python.exe -m pip install gguf sentencepiece
```

可选：中文界面

```bat
git clone https://github.com/AIGODLIKE/AIGODLIKE-ComfyUI-Translation D:\comfuUI\ComfyUI\custom_nodes\AIGODLIKE-ComfyUI-Translation
```

### 2.3 放模型

| 文件 | 目标目录 | 来源 |
|---|---|---|
| `flux1-dev-Q4_K_S.gguf` | `ComfyUI\models\diffusion_models\` | [ModelScope city96/FLUX.1-dev-gguf](https://modelscope.cn/models/city96/FLUX.1-dev-gguf) |
| `t5xxl_fp8_e4m3fn.safetensors` | `ComfyUI\models\text_encoders\` | [AI-ModelScope/flux_text_encoders](https://modelscope.cn/models/AI-ModelScope/flux_text_encoders) |
| `clip_l.safetensors` | `ComfyUI\models\text_encoders\` | 同上 |
| `ae.safetensors` | `ComfyUI\models\vae\` | [AI-ModelScope/FLUX.1-dev](https://modelscope.cn/models/AI-ModelScope/FLUX.1-dev) |

ModelScope 网页上点"下载模型"或用命令行：

```bat
py\Scripts\python.exe -m pip install modelscope
py\Scripts\python.exe -m modelscope download --model city96/FLUX.1-dev-gguf flux1-dev-Q4_K_S.gguf --local_dir D:\tmp_dl
```

放完后 `ComfyUI\models\diffusion_models\` 里应能看到 6.4 G 的 gguf，`text_encoders\` 里两个 safetensors。

### 2.4 中文提示词的可选机翻模型

不装也能用（只走内置术语词典）。装了长句效果更好：

```bat
py\Scripts\python.exe -m modelscope download --model AI-ModelScope/opus-mt-zh-en --local_dir D:\comfuUI\ComfyUI\models\translation\opus-mt-zh-en
```

目录结构必须是 `ComfyUI\models\translation\opus-mt-zh-en\{config.json, *.bin/*.safetensors, vocab...}`。

---

## 3. 混元3D-2（阶段②）

### 3.1 代码 + 虚拟环境

```bat
git clone https://github.com/Tencent-Hunyuan/Hunyuan3D-2 D:\ai\Hunyuan3D-2
cd /d D:\ai\Hunyuan3D-2
python -m venv .venv
.venv\Scripts\python.exe -m pip install -U pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

> 官方 `requirements.txt` 会自动装 torch（cu124 版）。如果它装成了 CPU 版：
> ```bat
> .venv\Scripts\python.exe -m pip install --force-reinstall torch torchvision --index-url https://download.pytorch.org/whl/cu124
> ```
> 装完验证：`.venv\Scripts\python.exe -c "import torch;print(torch.cuda.is_available())"` → `True`

### 3.2 权重（约 14 G）

```bat
.venv\Scripts\python.exe -m pip install modelscope
.venv\Scripts\python.exe -m modelscope download --model Tencent-Hunyuan/Hunyuan3D-2mini --local_dir D:\ai\models\hunyuan3d
.venv\Scripts\python.exe -m modelscope download --model Tencent-Hunyuan/Hunyuan3D-2mv  --local_dir D:\ai\models\hunyuan3d
```

下载完成后应长这样（`--local_dir` 会把仓库里的子目录原样铺进去）：

```
D:\ai\models\hunyuan3d\
├─ hunyuan3d-dit-v2-mini\      # 单图模型（必装）
├─ hunyuan3d-vae-v2-mini\      # 配套 VAE（必装）
├─ hunyuan3d-dit-v2-mv\        # 三视图模型（用三视图模式才需要）
└─ ...
```

### 3.3 抠图模型（首次运行自动下）

`gen3d.py` 默认用 `bria-rmbg`，会从 HuggingFace 下载到 `D:\ai\models\u2net`。
国内网络已默认 `HF_ENDPOINT=https://hf-mirror.com`；如果下载失败，手动开代理再跑一次。

### 3.4 单独验证一下（强烈建议）

```bat
D:\ai\Hunyuan3D-2\.venv\Scripts\python.exe D:\pipeline\tools\gen3d.py 某张白底全身图.png -o D:\tmp\test.glb
```

能出 `test.glb` 就说明阶段② 的环境通了。

---

## 4. Blender（阶段③④⑤）

- 下载 [Blender 4.2+](https://www.blender.org/download/)（实测 5.0.1），解压/安装到 `D:\blender`。
- 保证 `D:\blender\blender.exe` 存在即可，不用装任何插件。
- 绑骨与步态算法在仓库的 `blender\skill_scripts\`，无需另装。

验证：

```bat
D:\blender\blender.exe -b --python-expr "import bpy;print('BLENDER_OK',bpy.app.version_string)"
```

---

## 5. 启动

两种方式，选一个：

**A. 命令行（排错时用）**

```bat
rem 终端 1
D:\comfuUI\start_comfyui_hidden.bat

rem 终端 2
cd /d D:\pipeline
py\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8199
```

打开 <http://127.0.0.1:8199/>，右上角三个探针（ComfyUI / Blender / 混元3D）应全绿。

**B. 桌面图标（日常用）**

```bat
cd /d D:\pipeline
py\Scripts\python.exe tools\make_shortcut.py
```

桌面会出现「出模流水线」：双击 → 等待页 → 自动起 ComfyUI 和流水线 → 切到界面。
关掉窗口后，守护进程会在确认没有任务在跑时自动退出并停掉它自己拉起的服务。

---

## 6. 装完自检清单

- [ ] `http://127.0.0.1:8188` 能打开 ComfyUI
- [ ] ComfyUI 节点搜索里能看到 `UnetLoaderGGUF` 和 `ZhEnPromptTranslate`
- [ ] `http://127.0.0.1:8199/api/health` 返回三个 `true`
- [ ] 流水线首页右上角三个圆点全绿
- [ ] 用一张白底全身图单独跑通 `gen3d.py`（见 3.4）
- [ ] Blender 命令行能打印 `BLENDER_OK`

---

## 换盘 / 换路径

默认路径是 `D:\pipeline`、`D:\comfuUI`、`D:\ai`、`D:\blender`。不想这么放，设环境变量：

```bat
set PIPE_ROOT=E:\ai\pipeline
set COMFY_DIR=E:\ai\comfuUI
set HY3D_ROOT=E:\ai\Hunyuan3D-2
set BLENDER_EXE=E:\blender\blender.exe
```

项目根目录默认取 `app.py` 所在目录，`PIPE_ROOT` 只是覆盖用；`requirements`/静态页/work 都跟着走。
