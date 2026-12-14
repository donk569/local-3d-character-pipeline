"""一键停止所有本地服务（流水线 8199 + ComfyUI 8188）"""
import os
import subprocess
import sys

PORTS = [(8199, "流水线"), (8188, "ComfyUI")]


def pids_on(port):
    out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True,
                         encoding="utf-8", errors="replace").stdout
    pids = set()
    for line in out.splitlines():
        if f":{port}" in line and "LISTENING" in line:
            parts = line.split()
            if parts:
                pids.add(parts[-1])
    return pids


def kill_launchers():
    """先干掉常驻启动器，否则它会自动把服务再拉起来"""
    n = 0
    try:
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | "
              "Where-Object { $_.CommandLine -like '*launcher*' } | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force; $_.ProcessId }")
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        for line in (r.stdout or "").splitlines():
            if line.strip().isdigit():
                n += 1
                print(f"已停止启动器 pid {line.strip()}")
    except Exception as e:
        print("停止启动器失败:", e)
    return n


def main():
    stopped = []
    kill_launchers()
    for port, name in PORTS:
        for pid in pids_on(port):
            r = subprocess.run(["taskkill", "/F", "/PID", pid],
                               capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            if r.returncode == 0:
                stopped.append(f"{name} (pid {pid})")
                print(f"已停止 {name} 端口 {port} pid {pid}")
    if not stopped:
        print("两个服务都没在运行")
    if "--silent" in sys.argv:
        return 0
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            0,
            ("已停止：\n" + "\n".join(stopped)) if stopped else "两个服务本来就没在运行。",
            "本地服务", 0x40)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
