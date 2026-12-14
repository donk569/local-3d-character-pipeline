@echo off
title Model Pipeline Launcher
setlocal
set "CURL=%SystemRoot%\System32\curl.exe"
set "PING=%SystemRoot%\System32\ping.exe"
set "URL=http://127.0.0.1:8199/"
rem 想换目录就设这两个环境变量，默认 D:\comfuUI 与脚本所在目录
if not defined COMFY_DIR set "COMFY_DIR=D:\comfuUI"
set "ROOT=%~dp0.."

rem ---- pipeline already running? open the browser ----
"%CURL%" -s -o NUL --max-time 2 "%URL%" >NUL 2>&1
if not errorlevel 1 goto ready

rem ---- make sure ComfyUI is up (stage 1 needs it) ----
"%CURL%" -s -o NUL --max-time 2 http://127.0.0.1:8188/ >NUL 2>&1
if errorlevel 1 (
    echo Starting ComfyUI ...
    if exist "%COMFY_DIR%\start_hidden.vbs" wscript "%COMFY_DIR%\start_hidden.vbs"
)

echo Starting model pipeline (no window) ...
wscript "%~dp0start_pipeline.vbs"

set /a n=0
:wait
"%PING%" -n 4 127.0.0.1 >NUL
"%CURL%" -s -o NUL --max-time 2 "%URL%" >NUL 2>&1
if not errorlevel 1 goto ready
set /a n+=1
if %n% geq 30 goto timeout
goto wait

:ready
start "" "%URL%"
exit /b 0

:timeout
echo.
echo Pipeline did not answer in about 90 seconds.
echo Log file: %ROOT%\_logs\pipeline.log
echo.
pause
exit /b 1
