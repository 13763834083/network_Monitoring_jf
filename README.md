# 报文关系可视化系统 - 部署说明

## 功能简介
- 实时抓取网络数据包（TCP/UDP/ICMP/ICMPv6/DNS）
- 解析 DNS 响应，自动关联 IP 与域名
- Web 界面展示实时流量、会话记录、历史查询、统计分析
- 支持 Linux 和 Windows 跨平台部署

## 架构说明

系统由两个独立进程组成：

```
进程1: capture_daemon (uvicorn + FastAPI, root权限)
  ├── Scapy 抓包 → 写入 SQLite
  └── FastAPI 服务 (:9998) → 接收启停控制命令

进程2: Django (uwsgi/waitress/runserver)
  ├── 读取 SQLite 展示数据
  ├── 前端页面渲染
  └── HTTP 调用 daemon API 控制抓包启停
```

抓包和控制完全解耦，daemon 是唯一写入 SQLite 的进程，Django 多 worker 只读不写，无 `database is locked`。

## 系统要求

### Linux
- **Python 3.13**（推荐）
- **python3-venv** 包：`sudo apt install python3.13-venv` 或 `sudo apt install python3-venv`
- root 权限（抓包需要）

### Windows
- **Python 3.13**（推荐）
- **Npcap 驱动**（必须安装）：https://npcap.com/#download
  - 安装时勾选 "WinPcap API-compatible Mode"
- 管理员权限运行

## 安装

### 1. 创建虚拟环境

**Linux:**
```bash
# 安装 python3-venv（如果未安装）
sudo apt install python3.13-venv

# 创建虚拟环境（推荐 Python 3.13）
python3.13 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

**Windows (PowerShell 管理员):**
```bat
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. 安装依赖

虚拟环境已包含 pip，`pip install -r requirements.txt` 会自动安装所有依赖。

### 2. 数据库初始化

```bash
# Linux
sudo venv/bin/python manage.py migrate

# Windows
venv\Scripts\python manage.py migrate
```

## 启动服务

### 快速启动（一键启动两个进程）

**Linux 生产环境 (uwsgi):**
```bash
sudo ./start.sh
```

**Linux 调试模式:**
```bash
sudo ./start_debug.sh
```

**Windows (管理员 PowerShell):**
```bat
start.bat
```

**Windows 调试模式:**
```bat
start_debug.bat
```

### 手动启动（分别控制两个进程）

**Linux:**
```bash
# 终端1：启动抓包 daemon
sudo python capture/capture_daemon.py

# 终端2：启动 Django
sudo venv/bin/uwsgi --ini uwsgi.ini
# 或调试模式：sudo venv/bin/python manage.py runserver 0.0.0.0:9999
```

**Windows (管理员):**
```bat
REM 终端1：启动抓包 daemon
venv\Scripts\python capture/capture_daemon.py

REM 终端2：启动 Django
venv\Scripts\python serve.py
```

## 停止服务

```bash
# Linux
./stop.sh          # 生产环境
./stop_debug.sh    # 调试模式

# Windows
stop.bat           # 生产环境
stop_debug.bat     # 调试模式
```

## 访问页面

浏览器打开：http://localhost:9999/
默认密码：`admin123`

## 目录结构

```
报文关系可视化_python/
├── manage.py                         # Django 管理脚本
├── requirements.txt                  # Python 依赖
├── settings.py                       # Django 配置
├── urls.py                           # 路由配置
├── wsgi.py                           # WSGI 入口
├── uwsgi.ini                         # uwsgi 配置（Linux 生产）
├── serve.py                          # waitress 入口（Windows 生产）
├── capture/
│   ├── capture_daemon.py             # 独立抓包进程（FastAPI + Scapy）
│   ├── daemon_client.py              # Django 端 HTTP 控制客户端
│   ├── capture_engine.py             # 纯工具函数（兼容旧引用）
│   ├── models.py                     # 数据模型
│   ├── views.py                      # Web 视图
│   └── apps.py                       # App 配置
├── templates/                        # HTML 模板
├── static/                           # 静态文件
├── data/                             # SQLite 数据库
├── start.sh / stop.sh                # Linux 生产环境脚本
├── start_debug.sh / stop_debug.sh    # Linux 调试脚本
├── start.bat / stop.bat              # Windows 生产脚本
├── start_debug.bat / stop_debug.bat  # Windows 调试脚本
├── daemon.pid                        # 抓包进程 PID
├── daemon.log                        # 抓包进程日志
├── uwsgi.pid / uwsgi.log             # uwsgi PID 和日志
└── server.log                        # Django 调试日志
```

## 脚本说明

| 脚本 | 平台 | 模式 | 说明 |
|------|------|------|------|
| `start.sh` | Linux | 生产 | daemon + uwsgi |
| `start_debug.sh` | Linux | 调试 | daemon + runserver |
| `start.bat` | Windows | 生产 | daemon + waitress |
| `start_debug.bat` | Windows | 调试 | daemon + runserver |
| `stop.sh` / `stop_debug.sh` | Linux | - | 停止所有进程 |
| `stop.bat` / `stop_debug.bat` | Windows | - | 停止所有进程 |

## Daemon API 控制接口

| 方法 | 路径 | 作用 |
|------|------|------|
| GET | `/health` | 健康检查 |
| GET | `/status` | 查询抓包状态/包数/会话数/网卡数/运行时间 |
| POST | `/capture/start` | 启动抓包 |
| POST | `/capture/stop` | 停止抓包 |

前端页面抓包开关通过此接口控制 daemon 启停。

## 常见问题

### 1. 抓不到数据包
- **Linux**：需要 root 权限运行
- **Windows**：需要安装 Npcap 并以管理员权限运行

### 2. daemon 启动失败
- 检查端口 9998 是否被占用：`ss -tlnp | grep 9998` / `netstat -ano | findstr 9998`
- 查看日志：`daemon.log`
- 启动命令：`sudo python capture/capture_daemon.py`

### 3. 前端显示"抓包进程未运行"
- daemon 未启动，执行 `start.sh` 或手动启动 daemon
- Django 无法连接 daemon：确认 daemon 监听 `127.0.0.1:9998`

### 4. 密码修改
- 默认密码 `admin123` 存储在 SQLite 的 `users` 表中（SHA-256 哈希）

### 5. 时区
- 系统时区设置为 `Asia/Shanghai`（UTC+8）
- 数据库存储本地时间

### 6. database is locked 错误
- 新架构已解决此问题是。daemon 是唯一写入者，Django 只读不写。

## 技术栈
- **后端**：Python 3.10+ / Django 6.x
- **抓包**：Scapy 2.7+ → SQLite（daemon 独立进程）
- **控制 API**：FastAPI + uvicorn（daemon 内置）
- **数据库**：SQLite（WAL 模式，单写多读）
- **前端**：Django 模板 + jQuery + 自定义 CSS
- **Linux 服务**：uwsgi（Django）+ uvicorn（daemon）
- **Windows 服务**：waitress（Django）+ uvicorn（daemon）
