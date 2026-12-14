"""一键启动器：带「正在启动」等待页 → 就绪后同一个窗口切到应用界面

由快捷方式调用（无控制台）：
    D:\\pipeline\\py\\Scripts\\pythonw.exe D:\\pipeline\\launcher\\app_launcher.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import splash  # noqa: E402

URL = "http://127.0.0.1:8199/"
COMFY_URL = "http://127.0.0.1:8188/"
COMFY_DIR = common.COMFY_DIR


def main():
    lock = common.SingleInstance("pipeline")
    if not lock.acquire():
        # 已有常驻实例在跑：有窗口就聚焦，没窗口就把界面重新打开
        hits = (common.find_windows("本地出模流水线") + common.find_windows("正在启动")
                + common.find_windows("127.0.0.1:8199") + common.find_windows("8199"))
        if hits:
            common.focus(hits[0])
            return 0
        common.log("已有实例在跑但没有窗口，重新打开界面")
        for _ in range(20):
            if common.up(URL):
                common.open_window(URL, title="本地出模流水线")
                return 0
            time.sleep(1)
        url, _, _ = splash.start("正在启动本地出模环境…", "服务正在恢复，请稍候")
        common.open_window(url, title="正在启动")
        return 0
    common.log("=== launcher start ===")
    try:
        if common.up(URL) and common.up(COMFY_URL):
            common.log("两个服务都在运行，直接开窗口")
            hits = common.find_windows("本地出模流水线")
            if hits:
                common.log("窗口已存在，提到前面")
                common.focus(hits[0])
            else:
                common.open_window(URL, title="本地出模流水线")
            common.supervise([
                (URL, common.start_pipeline, "流水线"),
                (COMFY_URL, common.start_comfy, "ComfyUI"),
            ], window_title="本地出模流水线")
            return 0

        url, set_ready, stop_splash = splash.start(
            "正在启动本地出模环境…", "首次启动要加载模型，请稍候")
        # 清掉上次残留的等待窗口，避免叠出多个
        for h in common.find_windows("正在启动"):
            common.close(h)
        common.open_window(url, title="正在启动")
        common.log("已显示等待页")

        # 1) ComfyUI
        if not common.up(COMFY_URL):
            set_ready(False, "正在启动 ComfyUI（约 40~60 秒）…")
            common.log("启动 ComfyUI")
            bat = os.path.join(COMFY_DIR, "start_comfyui_hidden.bat")
            if os.path.exists(bat):
                common.spawn_bat(bat, COMFY_DIR)
                for i in range(1, 181):
                    time.sleep(1)
                    if common.up(COMFY_URL, 1.2):
                        common.log(f"ComfyUI 就绪（{i}s）")
                        break
                else:
                    common.log("ComfyUI 超时，继续尝试启动流水线")
        else:
            common.log("ComfyUI 已在运行")

        # 2) 流水线（直接起进程，避免 cmd 中间层偶发不生效）
        set_ready(False, "正在启动流水线服务…")
        if not common.up(URL):
            common.log("启动流水线服务")
            try:
                common.start_pipeline()
            except Exception as e:
                common.log(f"启动异常：{e!r}")
            for i in range(1, 61):
                time.sleep(1)
                if common.up(URL, 1.2):
                    common.log(f"流水线就绪（{i}s）")
                    break
            else:
                common.log("流水线超时")
                set_ready(False, "启动超时，请查看 _logs\\pipeline.log")
                time.sleep(20)
                return 1

        set_ready(True, "就绪，正在进入…")
        common.log("全部就绪，等待页切到应用")
        # 给页面留出跳转时间，然后关掉临时服务
        time.sleep(20)
        stop_splash()
        # 常驻守护：子进程随本进程退出会被带走，所以这里不能退出
        common.log("进入常驻守护（掉线会自动拉起）")
        common.supervise([
            (URL, common.start_pipeline, "流水线"),
            (COMFY_URL, common.start_comfy, "ComfyUI"),
        ], window_title="本地出模流水线")
        return 0
    finally:
        lock.release()


if __name__ == "__main__":
    sys.exit(main())
