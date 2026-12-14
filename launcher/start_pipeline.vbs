' Start the model pipeline web app with no console window
' 目录由脚本自身位置推导，换盘/换用户都不用改
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = root
sh.Run """" & root & "\launcher\start_pipeline_hidden.bat""", 0, False
