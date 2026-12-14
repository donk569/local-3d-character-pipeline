"""创建桌面/开始菜单快捷方式（把本工具钉成一个独立"软件"）"""
import os
import subprocess

import win32com.client

WSCRIPT = os.path.join(  # pythonw 启动（无控制台）
    r"D:\pipeline\py\Scripts", "pythonw.exe")
VBS = r"D:\pipeline\launcher\app_launcher.py"
ICON = r"D:\pipeline\assets\app.ico"
NAME = "出模流水线.lnk"

targets = [
    os.path.join(r"D://桌面", NAME),          # 本机桌面实际重定向到这里
    os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs", NAME),
]
stale = os.path.join(os.path.expanduser("~"), "Desktop", NAME)

shell = win32com.client.Dispatch("WScript.Shell")
for t in targets:
    os.makedirs(os.path.dirname(t), exist_ok=True)
    sc = shell.CreateShortcut(t)
    sc.TargetPath = WSCRIPT
    sc.Arguments = f'"{VBS}"'
    sc.WorkingDirectory = r"D:\pipeline"
    sc.IconLocation = ICON + ",0"
    sc.Description = "本地出模流水线：ComfyUI → 混元3D → Blender"
    sc.WindowStyle = 1
    sc.Save()
    print("created:", t, os.path.exists(t))

# 顺带把旧的 bat 快捷方式换成新的（bat 本身保留备用）
old = r"D:\桌面\Pipeline.bat"
if os.path.exists(old):
    try:
        os.remove(old)
        print("removed old shortcut:", old)
    except Exception as e:
        print("skip old:", e)

# 清掉误建在 C 盘桌面的那份
if os.path.exists(stale):
    try:
        os.remove(stale); print("removed stale:", stale)
    except Exception as e:
        print("skip stale:", e)

# 校验快捷方式指向
for t in targets:
    if os.path.exists(t):
        chk = shell.CreateShortcut(t)
        print("verify:", os.path.basename(t), "->", chk.TargetPath, chk.Arguments, "| icon:", chk.IconLocation)
