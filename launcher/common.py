"""启动器公共部分：单实例锁 + 打开窗口 + 日志"""
import json
import os
import subprocess
import time
import urllib.request

ROOT = os.path.abspath(os.environ.get("PIPE_ROOT")
                       or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COMFY_DIR = os.path.abspath(os.environ.get("COMFY_DIR") or r"D:\comfuUI")
LOGDIR = os.path.join(ROOT, "_logs")
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def log(msg, name="launcher"):
    try:
        os.makedirs(LOGDIR, exist_ok=True)
        with open(os.path.join(LOGDIR, name + ".log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + msg + "\n")
    except Exception:
        pass


def up(url, timeout=2.0):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def spawn_bat(path, cwd):
    subprocess.Popen([path], cwd=cwd, shell=True, creationflags=NO_WIN,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


_spawned = []          # 本进程拉起的子进程，退出时要一并收掉


def stop_spawned():
    """收掉自己拉起的服务，避免关窗后端口还被占着"""
    import signal
    n = 0
    for p in list(_spawned):
        try:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except Exception:
                    p.kill()
                n += 1
        except Exception:
            pass
    _spawned.clear()
    if n:
        log(f"已停止自己拉起的 {n} 个服务进程")
    return n


def start_pipeline():
    """直接拉起 uvicorn（不经过 cmd，可靠性更高）"""
    py = os.path.join(ROOT, "py", "Scripts", "python.exe")
    # 顺手清扫一次旧任务
    try:
        subprocess.run([py, os.path.join(ROOT, "tools", "purge.py")],
                       cwd=ROOT, creationflags=NO_WIN, timeout=120,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        log(f"purge 跳过：{e!r}")

    logpath = os.path.join(LOGDIR, "pipeline.log")
    os.makedirs(LOGDIR, exist_ok=True)
    # CREATE_NO_WINDOW 必须加：pythonw 是无控制台的 GUI 进程，
    # 拉起控制台程序（python.exe）时系统会新建一个黑窗，导致桌面不断弹终端。
    # 注意别和 start_new_session 一起用（那个组合会让子进程静默退出）。
    logf = open(logpath, "ab", buffering=0)
    p = subprocess.Popen(
        [py, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "8199"],
        cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW,
        stdout=logf, stderr=subprocess.STDOUT)
    logf.close()          # 句柄被子进程继承了，父进程这份要关掉，不然每次重启漏一个
    log(f"流水线进程已启动 pid={p.pid}")
    _spawned.append(p)
    return p


def start_comfy():
    bat = os.path.join(COMFY_DIR, "start_comfyui_hidden.bat")
    if os.path.exists(bat):
        spawn_bat(bat, COMFY_DIR)
        log("ComfyUI 启动脚本已触发")
        return True
    return False


def _any_job_running(base_url):
    try:
        with urllib.request.urlopen(base_url + "api/history", timeout=3) as r:
            data = json.loads(r.read().decode())
        return any(x.get("status") == "running" for x in data)
    except Exception:
        return False


def supervise(targets, log_name="launcher", interval=15,
              window_title=None, idle_exit_checks=4, max_restarts=6):
    """常驻守护：子进程随本进程退出而结束，所以这里必须一直活着。

    两条自我约束：
    1) 用户把窗口关了就退出（否则会一直在后台拉起服务，像幽灵进程）
    2) 重启次数过多就放弃，避免"服务起不来→不停重启"的刷屏
    """
    missing = 0
    restarts = 0
    while True:
        time.sleep(interval)

        if window_title and not find_windows(window_title):
            missing += 1
            if missing >= idle_exit_checks:
                base = targets[0][0] if targets else ""
                if _any_job_running(base):
                    log("窗口已关闭，但有任务在跑，继续守护", log_name)
                    missing = 0
                else:
                    log("窗口已关闭且无任务在跑，守护退出", log_name)
                    stop_spawned()
                    return "closed"
        else:
            missing = 0

        down = [(u, s, n) for (u, s, n) in targets if not up(u, 1.5)]
        if not down:
            restarts = 0
            continue
        if restarts >= max_restarts:
            log(f"连续重启 {restarts} 次仍不健康，停止自动拉起", log_name)
            stop_spawned()
            return "storm"
        for _u, starter, name in down:
            log(f"{name} 不在线，自动拉起", log_name)
            try:
                starter()
            except Exception as e:
                log(f"{name} 拉起失败：{e!r}", log_name)
            restarts += 1


def fit_window(hwnd, w=1500, h=940, x=80, y=40):
    """把窗口恢复并摆到正常大小（--window-size 在已有 Edge 进程时会被忽略）"""
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.ShowWindow(hwnd, 9)                       # SW_RESTORE
        user32.MoveWindow(hwnd, x, y, w, h, True)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def open_window(url, size="1500,940", title=None):
    exe = next((b for b in BROWSERS if os.path.exists(b)), None)
    if not exe:
        os.startfile(url)
        return None
    # 带时间戳，逼浏览器重新加载，避免旧版页面被缓存后一直显示
    sep = "&" if "?" in url else "?"
    fresh = f"{url}{sep}_={int(time.time())}"
    subprocess.Popen([exe, f"--app={fresh}", f"--window-size={size}",
                      "--window-position=80,40"], creationflags=NO_WIN)

    # 等窗口出现并强制摆正（否则可能只有一小条）
    if title:
        w, h = (int(v) for v in size.split(","))
        for _ in range(40):
            time.sleep(0.5)
            hits = find_windows(title)
            if hits:
                fit_window(hits[-1], w, h)
                break
    return exe


def find_windows(title_part):
    """按标题关键字找可见顶层窗口，返回 hwnd 列表"""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    hits = []
    CB = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if title_part in buf.value:
                    hits.append(hwnd)
        return True

    user32.EnumWindows(CB(cb), 0)
    return hits


def focus(hwnd):
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.ShowWindow(hwnd, 9)          # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def close(hwnd):
    try:
        import ctypes
        ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)   # WM_CLOSE
        return True
    except Exception:
        return False


class SingleInstance:
    """同一个启动器只允许跑一个实例；重复点击直接退出，避免开出第二个窗口"""

    def __init__(self, name):
        self.path = os.path.join(LOGDIR, f".{name}.lock")
        self.held = False

    def acquire(self):
        os.makedirs(LOGDIR, exist_ok=True)
        # 原子创建：同一瞬间双击两次也只有一个能成功
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                self.held = True
                return True
            except FileExistsError:
                age = time.time() - os.path.getmtime(self.path) if os.path.exists(self.path) else 99
                try:
                    pid = int(open(self.path).read().strip() or 0)
                except Exception:
                    pid = 0
                if (pid and _alive(pid)) or age < 15:
                    log(f"已有启动器在运行(pid {pid}, {age:.0f}s)，本次退出")
                    return False
                try:
                    os.remove(self.path)
                except Exception:
                    return False
            except Exception as e:
                # 锁文件建不了（杀软/权限）时不能当作"拿到了锁"，
                # 否则会出现两个启动器同时守护、抢着拉起服务
                log(f"单实例锁异常：{e!r}，本次不启动")
                return False
        return False

    def release(self):
        if not self.held:
            return
        try:
            os.remove(self.path)
        except Exception:
            pass


def _alive(pid):
    try:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return code.value == 259  # STILL_ACTIVE
    except Exception:
        return False
