@echo off
title Stop Pipeline
setlocal
set "FOUND=0"

for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8199" ^| findstr "LISTENING"') do (
    echo Stopping pipeline process PID %%p ...
    taskkill /F /PID %%p >nul 2>&1
    set "FOUND=1"
)

if "%FOUND%"=="1" (
    echo Pipeline stopped.
) else (
    echo Pipeline is not running on port 8199.
)
"%SystemRoot%\System32\ping.exe" -n 3 127.0.0.1 >nul
