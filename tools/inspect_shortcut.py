import os
import sys

import win32com.client

shell = win32com.client.Dispatch("WScript.Shell")
for t in sys.argv[1:]:
    if not os.path.exists(t):
        print("missing:", t)
        continue
    c = shell.CreateShortcut(t)
    print("FILE   :", t)
    print("Target :", c.TargetPath)
    print("Args   :", c.Arguments)
    print("WorkDir:", c.WorkingDirectory)
    print("Icon   :", c.IconLocation)
    print("-" * 50)
