#!/bin/bash
cd "$(dirname "$0")"
echo "启动报文关系可视化系统..."

# 1. 启动抓包 daemon (uvicorn)
echo "[1/2] 启动抓包进程..."
if [ -f daemon.pid ] && kill -0 $(cat daemon.pid) 2>/dev/null; then
    echo "  已在运行 (PID: $(cat daemon.pid))"
elif ss -tlnp 2>/dev/null | grep -q ':9998 '; then
    echo "  端口 9998 已被占用"
else
    sudo nohup venv/bin/python capture/capture_daemon.py > daemon.log 2>&1 &
    echo $! > daemon.pid
    sleep 2
    if kill -0 $(cat daemon.pid) 2>/dev/null; then
        echo "  已启动 (PID: $(cat daemon.pid))"
    else
        echo "  启动失败，查看 daemon.log"
        rm -f daemon.pid
    fi
fi

# 2. 启动 Django
echo "[2/2] 启动 Django..."
if venv/bin/uwsgi --version >/dev/null 2>&1; then
    if [ -f uwsgi.pid ] && kill -0 $(cat uwsgi.pid) 2>/dev/null; then
        echo "  已在运行 (uwsgi)"
    else
        sudo venv/bin/uwsgi --ini uwsgi.ini
        echo "  已启动 (uwsgi)"
    fi
else
    sudo nohup venv/bin/python manage.py runserver 0.0.0.0:9999 > server.log 2>&1 &
    echo $! > django.pid
    echo "  已启动 (runserver, PID: $(cat django.pid))"
fi

echo ""
echo "访问: http://localhost:9999 | 默认密码: admin123"
