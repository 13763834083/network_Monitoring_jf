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

> 说明：Django 侧存在两处写库操作（首次登录写入密码、`api_reset` 清空数据），
> 已通过 `settings.py` 的 `DATABASES.OPTIONS` 为所有连接统一设置 WAL 与 30 秒
> busy_timeout，避免与 daemon 写并发时超时。详见下方「数据库并发配置」。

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
├── VERSION                           # 版本号
├── requirements.txt                  # Python 依赖
├── settings.py                       # Django 配置
├── urls.py                           # 路由配置
├── wsgi.py                           # WSGI 入口
├── uwsgi.ini                         # uwsgi 配置（Linux 生产）
├── serve.py                          # waitress 入口（Windows 生产）
├── capture/
│   ├── capture_daemon.py             # 独立抓包进程（FastAPI + Scapy）
│   ├── daemon_client.py              # Django 端 HTTP 控制客户端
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
- 新架构已解决此问题。daemon 是唯一写入者，Django 日常只读。
- WAL 模式下读不阻塞写、写不阻塞读，daemon 写与 Django 读不会互相加锁。
- 唯一并发写场景是 Django 的 `api_reset`（清空数据）与 daemon 写并发，
  已由 `DATABASES.OPTIONS` 的 `timeout: 30` 统一兜底。

### 7. daemon 日志刷 `[DNS] getaddrinfo 失败`
- 含义：该域名在系统 DNS 中解析不到（`EAI_NONAME`），属正常网络现象。
  - 抓 `any` 网卡会收到大量过期域名、内网专属域名、CDN 探测流量。
  - 解析失败不影响抓包与写库，该 IP 的域名列显示为 `-`。
  - 解析成功的域名会写入 `dns_map` 表，并回填历史 `packets`/`sessions` 的
    `domain` 字段，因此页面上的域名可能「先空后补」。
- 首页关系图的域名标签直接查 `dns_map` 表，与 `packets.domain` 字段来源不同。

## 数据库并发配置

SQLite 的 `busy_timeout` 是**连接级**属性，`journal_mode=WAL` 是**数据库文件级**属性。
两者都必须在 `settings.py` 中统一配置，才能让每个进程的每个新连接都继承，
而不是只在 daemon 启动时给单个连接打一次 `PRAGMA`。

```python
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'data' / 'app.db',
        'OPTIONS': {
            'transaction_mode': 'IMMEDIATE',  # 写事务立即拿 RESERVED 锁，串行排队
            'timeout': 30,                    # 连接级 busy_timeout=30000ms
            'init_command': 'PRAGMA journal_mode=WAL;',  # WAL 模式作为基础
        },
    }
}
```

- `timeout` 是 Python `sqlite3.connect()` 的原生参数，Django 透传，等效 `PRAGMA busy_timeout`。
- `init_command` 由 Django 对**每个新连接**执行，`daemon` 无需再手动设置 `PRAGMA`。
- `transaction_mode: IMMEDIATE` 让 Django 侧写操作一开始就拿写锁，避免升级锁时失败。
- 生效范围覆盖 uwsgi（多进程多线程）、waitress、runserver 及 capture daemon。

## 更新日志

### v0.1.1
- **数据库并发**：WAL 与 busy_timeout 改由 `settings.py` 的 `DATABASES.OPTIONS`
  统一配置（`transaction_mode=IMMEDIATE`、`timeout=30`、`init_command=PRAGMA journal_mode=WAL`），
  覆盖 uwsgi / waitress / runserver / daemon 的所有新连接；
  移除 `capture_daemon.py` 中重复的单连接 `PRAGMA` 设置。
- **文档**：修正「Django 只读不写」的不准确表述，补充 `api_reset` 写路径说明；
  新增「数据库并发配置」章节；补充 `[DNS] getaddrinfo 失败` 常见问题。

### v0.1
- 首个版本。

## 技术栈
- **后端**：Python 3.10+ / Django 6.x
- **抓包**：Scapy 2.7+ → SQLite（daemon 独立进程）
- **控制 API**：FastAPI + uvicorn（daemon 内置）
- **数据库**：SQLite（WAL 模式，单写多读，全连接 30s busy_timeout）
- **前端**：Django 模板 + jQuery + 自定义 CSS
- **Linux 服务**：uwsgi（Django）+ uvicorn（daemon）
- **Windows 服务**：waitress（Django）+ uvicorn（daemon）
