chcp 65001 >nul
@echo off
cd /d "%~dp0"
echo 停止报文关系可视化系统...

REM 1. 停止 Django (按命令行特征匹配 serve.py)
echo [1/2] 停止 Django...
set FOUND_DJANGO=0
for /f "tokens=2 delims=," %%p in ('tasklist /FI "IMAGENAME eq python.exe" /FO CSV /NH 2^>NUL') do (
    for /f "tokens=*" %%c in ('wmic process where "ProcessId=%%~p" get CommandLine /value 2^>NUL ^| findstr /I "serve.py"') do (
        taskkill /F /PID %%~p >nul 2>&1
        set FOUND_DJANGO=1
    )
)
if "%FOUND_DJANGO%"=="1" (
    echo   Django 已停止
) else (
    echo   Django 未运行
)

REM 2. 停止抓包 daemon (按窗口标题)
echo [2/2] 停止抓包进程...
taskkill /F /FI "WINDOWTITLE eq capture_daemon" >nul 2>&1
if errorlevel 1 (
    echo   未运行 (尝试命令行匹配...)
    wmic process where "commandline like '%%capture_daemon%%'" delete >nul 2>&1
    echo   已停止 (通过命令行匹配)
) else (
    echo   已停止
)

REM 清理 pid 文件（如果有）
del /f /q daemon.pid django.pid uwsgi.pid >nul 2>&1

echo 全部已停止
pause