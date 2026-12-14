@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."

if not exist "%~dp0..\_logs" mkdir "%~dp0..\_logs" >nul 2>&1
set "PYTHONIOENCODING=utf-8"

rem 启动前清扫隔离区与过期任务（外部进程权限完整，能真正删掉）
".\py\Scripts\python.exe" ".\tools\purge.py" >> "%~dp0..\_logs\purge.log" 2>&1

".\py\Scripts\python.exe" -m uvicorn app:app --host 127.0.0.1 --port 8199 >> "%~dp0..\_logs\pipeline.log" 2>&1
