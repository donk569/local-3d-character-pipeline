"""列出当前可见的顶层窗口（判断有没有多开窗口）"""
import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
EnumWindows = user32.EnumWindows
EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

rows = []


def cb(hwnd, _):
    if not user32.IsWindowVisible(hwnd):
        return True
    n = user32.GetWindowTextLengthW(hwnd)
    if n == 0:
        return True
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    title = buf.value
    cls = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, cls, 256)
    rows.append((cls.value, title))
    return True


EnumWindows(EnumWindowsProc(cb), 0)

print(f"可见窗口 {len(rows)} 个：")
for cls, title in rows:
    if any(k in cls for k in ("Chrome", "Mozilla")) or any(
            k in title for k in ("正在启动", "出模", "ComfyUI", "本地")):
        print(f"  [{cls}] {title}")

edge_like = [r for r in rows if "Chrome_WidgetWin" in r[0]]
print(f"\n其中浏览器窗口 {len(edge_like)} 个：")
for cls, title in edge_like:
    print(f"  {title}")
