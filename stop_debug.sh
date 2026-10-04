#!/bin/bash
cd "$(dirname "$0")"
echo "停止报文关系可视化系统 (调试模式)..."

# 1. 停止 Django
echo "[1/2] 停止 Django..."
if [ -f django.pid ] && kill -0 $(cat django.pid) 2>/dev/null; then
    sudo kill $(cat django.pid) 2>/dev/null
    sleep 1
    kill -0 $(cat django.pid) 2>/dev/null && sudo kill -9 $(cat django.pid) 2>/dev/null
    rm -f django.pid
    echo "  已停止"
else
    pkill -f "manage.py runserver" 2>/dev/null
    echo "  已停止 (通过 pkill)"
fi

# 2. 停止抓包 daemon (uvicorn)
echo "[2/2] 停止抓包进程..."
if [ -f daemon.pid ] && kill -0 $(cat daemon.pid) 2>/dev/null; then
    sudo kill $(cat daemon.pid) 2>/dev/null
    sleep 1
    kill -0 $(cat daemon.pid) 2>/dev/null && sudo kill -9 $(cat daemon.pid) 2>/dev/null
    rm -f daemon.pid
    echo "  已停止"
else
    sudo pkill -f "capture_daemon" 2>/dev/null
    echo "  已停止 (通过 pkill)"
fi

# 清理
rm -f daemon.pid django.pid uwsgi.pid 2>/dev/null
echo "全部已停止"
