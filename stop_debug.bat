chcp 65001 >nul
@echo off
cd /d "%~dp0"
echo 停止报文关系可视化系统 (调试模式)...

echo [1/2] 停止抓包进程...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":9998" ^| findstr "LISTENING"') do taskkill /F /PID %%a /T 2>NUL
echo  已停止

echo [2/2] 停止 Django...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":9999" ^| findstr "LISTENING"') do taskkill /F /PID %%a /T 2>NUL
echo  已停止

echo 全部已停止
timeout /t 2 >nul
