chcp 65001 >nul
@echo off
cd /d "%~dp0"
echo 启动报文关系可视化系统 (调试模式)...

if not exist "venv\Scripts\python.exe" (
    echo [错误] 未找到虚拟环境
    pause
    exit /b 1
)

REM 1. 启动抓包 daemon (uvicorn)
echo [1/2] 启动抓包进程...
    start "capture_daemon" /B "venv\Scripts\python.exe" capture/capture_daemon.py
timeout /t 2 /nobreak >nul
echo  已启动

REM 2. 启动 Django (runserver)
echo [2/2] 启动 Django (调试模式)...
start "django_runserver" "venv\Scripts\python.exe" manage.py runserver --noreload --skip-checks 0.0.0.0:9999
echo  已启动

echo.
echo 访问: http://localhost:9999
echo 默认密码: admin123
echo.
pause
