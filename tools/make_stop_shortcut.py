"""创建「停止服务」快捷方式"""
import os

import win32com.client

PYW = r"D:\pipeline\py\Scripts\pythonw.exe"
APP = r"D:\pipeline\launcher\stop_all.py"
ICON = r"D:\pipeline\assets\stop.ico"
NAME = "停止本地服务.lnk"

targets = [
    os.path.join(r"D:\桌面", NAME),
    os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs", NAME),
]

shell = win32com.client.Dispatch("WScript.Shell")
for t in targets:
    os.makedirs(os.path.dirname(t), exist_ok=True)
    sc = shell.CreateShortcut(t)
    sc.TargetPath = PYW
    sc.Arguments = f'"{APP}"'
    sc.WorkingDirectory = r"D:\pipeline"
    sc.IconLocation = ICON + ",0"
    sc.Description = "停止流水线与 ComfyUI"
    sc.WindowStyle = 1
    sc.Save()
    print("created:", t)
