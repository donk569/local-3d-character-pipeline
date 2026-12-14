"""创建 ComfyUI 桌面快捷方式（先起服务再开窗口）"""
import os

import win32com.client

PYW = r"D:\pipeline\py\Scripts\pythonw.exe"
APP = r"D:\pipeline\launcher\comfy_launcher.py"
ICON = r"D:\pipeline\assets\comfy.ico"
NAME = "ComfyUI.lnk"

targets = [
    os.path.join(r"D:\桌面", NAME),
    os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs", NAME),
]

# 备份原来的 Edge 网页应用快捷方式，方便回退
old = targets[0]
if os.path.exists(old):
    bak = old + ".edge.bak"
    if not os.path.exists(bak):
        try:
            os.replace(old, bak)
            print("backup old:", bak)
        except Exception as e:
            print("backup failed:", e)

shell = win32com.client.Dispatch("WScript.Shell")
for t in targets:
    os.makedirs(os.path.dirname(t), exist_ok=True)
    sc = shell.CreateShortcut(t)
    sc.TargetPath = PYW
    sc.Arguments = f'"{APP}"'
    sc.WorkingDirectory = r"D:\pipeline"
    sc.IconLocation = ICON + ",0"
    sc.Description = "ComfyUI 一键启动（自动起服务 + 打开界面）"
    sc.WindowStyle = 1
    sc.Save()
    chk = shell.CreateShortcut(t)
    print("created:", t, "->", chk.TargetPath, chk.Arguments)
