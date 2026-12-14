"""ComfyUI 一键启动：带等待页 → 就绪后同一个窗口切到 ComfyUI 界面

由快捷方式调用（无控制台）：
    D:\\pipeline\\py\\Scripts\\pythonw.exe D:\\pipeline\\launcher\\comfy_launcher.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import splash  # noqa: E402

HOME = r"D:\comfuUI"
URL = "http://127.0.0.1:8188/"
BAT = os.path.join(HOME, "start_comfyui_hidden.bat")
LOGN = "launcher_comfy"


def main():
    lock = common.SingleInstance("comfy")
    if not lock.acquire():
        hits = (common.find_windows("ComfyUI") + common.find_windows("正在启动")
                + common.find_windows("127.0.0.1:8188") + common.find_windows("8188"))
        if hits:
            common.focus(hits[0])
            return 0
        common.log("已有实例在跑但没有窗口，重新打开界面", LOGN)
        for _ in range(20):
            if common.up(URL):
                common.open_window(URL, title="ComfyUI")
                return 0
            time.sleep(1)
        url, _, _ = splash.start("正在启动 ComfyUI…", "服务正在恢复，请稍候")
        common.open_window(url, title="正在启动")
        return 0
    common.log("=== comfy launcher start ===", LOGN)
    try:
        if common.up(URL):
            common.log("已在运行，直接开窗口", LOGN)
            hits = common.find_windows("ComfyUI")
            if hits:
                common.focus(hits[0])
            else:
                common.open_window(URL, title="ComfyUI")
            common.supervise([(URL, common.start_comfy, "ComfyUI")], LOGN, window_title="ComfyUI")
            return 0

        url, set_ready, stop_splash = splash.start(
            "正在启动 ComfyUI…", "加载模型中，约 40~60 秒")
        common.open_window(url, title="正在启动")
        common.log("已显示等待页", LOGN)

        if not os.path.exists(BAT):
            common.log("找不到 start_comfyui_hidden.bat", LOGN)
            set_ready(False, "找不到启动脚本 start_comfyui_hidden.bat")
            time.sleep(20)
            return 1

        common.log("后台启动 ComfyUI", LOGN)
        common.spawn_bat(BAT, HOME)

        ok = False
        for i in range(1, 181):
            time.sleep(1)
            if common.up(URL, 1.2):
                common.log(f"就绪（{i}s）", LOGN)
                set_ready(True, "就绪，正在进入…")
                ok = True
                break
            if i == 20:
                set_ready(False, "还在加载模型，再等一下…")
            elif i == 60:
                set_ready(False, "加载较慢，首次启动会更久一些")

        if not ok:
            common.log("启动超时（180s）", LOGN)
            set_ready(False, "启动超时，请查看 ComfyUI\\_cache\\server.log")
            time.sleep(25)
            return 1

        # 给页面留出跳转时间，然后关掉临时服务
        time.sleep(20)
        stop_splash()
        # 常驻守护：子进程随本进程退出会被带走，所以这里不能退出
        common.log("进入常驻守护", LOGN)
        common.supervise([(URL, common.start_comfy, "ComfyUI")], LOGN, window_title="ComfyUI")
        return 0
    finally:
        lock.release()


if __name__ == "__main__":
    sys.exit(main())
