#!/usr/bin/env python3
"""
独立抓包进程 — 由 uvicorn 启动。
启动: sudo python capture/capture_daemon.py
停止: kill PID
"""

import os
import sys
import socket
import threading
import time
from datetime import datetime

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'settings')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import django
django.setup()

from fastapi import FastAPI
import uvicorn
from scapy.all import sniff, IP, TCP, UDP, ICMP, IPv6, DNS, DNSQR, conf
from django.db import connection, transaction
from capture.models import Packet, Session, DnsMap, SystemStat
from django.db.models import Q

conf.bufsize = 2 ** 20

local_ips = set()
dns_map_cache = {}
capture_enabled = True
physical_iface_count = 0
start_time = datetime.now()
_db_lock = threading.RLock()


def collect_local_ips():
    global local_ips
    local_ips = {'127.0.0.1', '::1'}
    try:
        import subprocess
        result = subprocess.run(['hostname', '-I'], capture_output=True, text=True)
        for ip in result.stdout.strip().split():
            local_ips.add(ip)
    except Exception as e:
        print(f"[IP] hostname 解析失败: {e}", flush=True)
    try:
        result = subprocess.run(['ip', '-o', 'addr', 'show'], capture_output=True, text=True)
        for line in result.stdout.splitlines():
            parts = line.split()
            for i, p in enumerate(parts):
                if p == 'inet' and i + 1 < len(parts):
                    local_ips.add(parts[i + 1].split('/')[0])
                elif p == 'inet6' and i + 1 < len(parts):
                    local_ips.add(parts[i + 1].split('/')[0])
    except Exception as e:
        print(f"[IP] ip addr 解析失败: {e}", flush=True)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ips.add(s.getsockname()[0])
        s.close()
    except Exception as e:
        print(f"[IP] socket 获取IP失败: {e}", flush=True)
    return local_ips


_LINUX_VIRTUAL_PREFIXES = ('docker', 'br-', 'veth', 'virbr', 'tun', 'tap',
                            'dummy', 'bond', 'team', 'vlan', 'vxlan', 'gre', 'sit',
                            'bridge', 'wg', 'ppp')

_WIN_VIRTUAL_KEYWORDS = ('miniport', 'hyper-v', 'virtual ethernet', 'wi-fi direct virtual',
                          'virtualbox', 'vmware', 'vmnet', 'tap-windows', 'tap adapter',
                          'tun', 'tunnel', 'bluetooth', 'wfp')

_WIN_LOOPBACK_KEYWORDS = ('loopback', 'pseudo-interface')


def _classify_interfaces():
    import platform
    physical = []
    loopback = []
    if platform.system() == 'Windows':
        try:
            from scapy.all import conf
            conf.use_pcap = True
            for npf_name, iface in conf.ifaces.items():
                desc = (getattr(iface, 'description', '') or '')
                name = (getattr(iface, 'name', '') or '')
                text = (desc + ' ' + name).lower()
                if any(k in text for k in _WIN_LOOPBACK_KEYWORDS):
                    loopback.append(npf_name)
                elif any(k in text for k in _WIN_VIRTUAL_KEYWORDS):
                    continue
                else:
                    physical.append(npf_name)
        except ImportError:
            pass
    else:
        try:
            from scapy.arch import get_if_list
            for iface in get_if_list():
                if iface.startswith('lo'):
                    loopback.append(iface)
                elif not any(iface.startswith(p) for p in _LINUX_VIRTUAL_PREFIXES):
                    physical.append(iface)
        except ImportError:
            pass
    return physical, loopback


def count_physical_interfaces():
    global physical_iface_count
    try:
        physical, loopback = _classify_interfaces()
        physical_iface_count = len(physical) + len(loopback)
    except Exception as e:
        print(f"[IFACE] 网卡分类失败: {e}", flush=True)
        physical_iface_count = 0
    return physical_iface_count


def determine_direction(src_ip, dst_ip):
    if src_ip.startswith('127.') or dst_ip.startswith('127.'):
        return 'local'
    if src_ip == '::1' or dst_ip == '::1':
        return 'local'
    if src_ip.startswith('fe80::') or dst_ip.startswith('fe80::'):
        return 'local'
    src_local = src_ip in local_ips
    dst_local = dst_ip in local_ips
    if src_local and dst_local:
        return 'local'
    if src_local and not dst_local:
        return 'outbound'
    elif not src_local and dst_local:
        return 'inbound'
    return 'unknown'


def parse_dns_packet(pkt):
    try:
        if not pkt.haslayer(DNS):
            return None
        dns = pkt[DNS]
        domain = ''
        if dns.haslayer(DNSQR):
            domain = dns[DNSQR].qname.decode().rstrip('.')
        if dns.qr == 0:
            return {'type': 'query', 'domain': domain}
        ips = []
        cname = ''
        if dns.ancount > 0:
            an = dns.an
            for _ in range(dns.ancount):
                if an and hasattr(an, 'rdata'):
                    rdata = an.rdata
                    rtype = an.type
                    if rtype == 5:
                        cname = str(rdata).rstrip('.')
                    elif rtype == 1:
                        try:
                            ips.append(rdata if isinstance(rdata, str) else socket.inet_ntoa(bytes(rdata)))
                        except Exception as e:
                            print(f"[DNS] A记录解析失败: {e}", flush=True)
                    elif rtype == 28:
                        try:
                            ips.append(rdata if isinstance(rdata, str) else socket.inet_ntop(socket.AF_INET6, bytes(rdata)))
                        except Exception as e:
                            print(f"[DNS] AAAA记录解析失败: {e}", flush=True)
                    elif isinstance(rdata, (str, bytes)):
                        ips.append(str(rdata).rstrip('.'))
                if hasattr(an, 'payload'):
                    an = an.payload
                else:
                    break
        return {'type': 'response', 'domain': domain, 'ips': ips}
    except Exception as e:
        print(f"[DNS] 解析异常: {e}", flush=True)
    return None


def resolve_domain_ips(domain):
    ips = []
    try:
        infos = socket.getaddrinfo(domain, None)
        for info in infos:
            ip = info[4][0]
            if ip not in ips:
                ips.append(ip)
    except Exception as e:
        print(f"[DNS] getaddrinfo 失败: {e}", flush=True)
    return ips


def update_dns_map(ip, domain):
    dns_map_cache[ip] = domain
    with _db_lock:
        DnsMap.objects.update_or_create(ip=ip, defaults={'domain': domain})
        Packet.objects.filter(Q(src_ip=ip) | Q(dst_ip=ip)).update(domain=domain)
        Session.objects.filter(Q(session_ip=ip)).update(domain=domain)


def _ensure_db():
    try:
        connection.ensure_connection()
    except Exception as e:
        print(f"[DB] 连接检查失败: {e}", flush=True)
        connection.close()


def process_packet(pkt):
    global capture_enabled
    if not capture_enabled:
        return
    if not pkt.haslayer(IP) and not pkt.haslayer(IPv6):
        return

    _ensure_db()

    try:
        is_ipv6 = pkt.haslayer(IPv6)
        if is_ipv6:
            ip_layer = pkt[IPv6]
            src_ip = ip_layer.src
            dst_ip = ip_layer.dst
            proto_num = ip_layer.nh
        else:
            ip_layer = pkt[IP]
            src_ip = ip_layer.src
            dst_ip = ip_layer.dst
            proto_num = ip_layer.proto

        src_port = None
        dst_port = None
        flags = ''
        length = len(pkt)
        domain = ''
        direction = None

        dns_info = parse_dns_packet(pkt)
        if dns_info:
            protocol = 'DNS'
            domain = dns_info.get('domain', '')
            ips = dns_info.get('ips', [])
            if dns_info['type'] == 'response' and not ips and domain:
                ips = resolve_domain_ips(domain)
            for ip in ips:
                if ip not in dns_map_cache or dns_map_cache[ip] != domain:
                    update_dns_map(ip, domain)
            if pkt.haslayer(UDP):
                src_port = pkt[UDP].sport
                dst_port = pkt[UDP].dport
            elif pkt.haslayer(TCP):
                src_port = pkt[TCP].sport
                dst_port = pkt[TCP].dport
            elif pkt.haslayer(IPv6):
                raw = bytes(pkt)
                if len(raw) >= 44:
                    src_port = int.from_bytes(raw[40:42], 'big')
                    dst_port = int.from_bytes(raw[42:44], 'big')
            if dst_port == 53:
                direction = 'outbound'
            elif src_port == 53:
                direction = 'inbound'
            else:
                direction = determine_direction(src_ip, dst_ip)
                if direction == 'unknown':
                    direction = 'outbound' if src_ip in local_ips else 'inbound'
            if src_ip.startswith('127.') and dst_ip.startswith('127.'):
                direction = 'local'
            elif src_ip == '::1' and dst_ip == '::1':
                direction = 'local'
        elif pkt.haslayer(TCP):
            protocol = 'TCP'
            tcp = pkt[TCP]
            src_port = tcp.sport
            dst_port = tcp.dport
            flag_bits = int(tcp.flags)
            flag_map = {0x02: 'SYN', 0x10: 'ACK', 0x08: 'PUSH', 0x01: 'FIN', 0x04: 'RST', 0x20: 'URG', 0x40: 'ECE', 0x80: 'CWR'}
            flags = '-'.join(name for val, name in sorted(flag_map.items()) if flag_bits & val)
        elif pkt.haslayer(UDP):
            protocol = 'UDP'
            udp = pkt[UDP]
            src_port = udp.sport
            dst_port = udp.dport
        elif pkt.haslayer(ICMP) and not pkt.haslayer(IPv6):
            protocol = 'ICMP'
            if pkt[ICMP].type == 8:
                direction = 'outbound'
            elif pkt[ICMP].type == 0:
                direction = 'inbound'
        elif proto_num == 58 or (pkt.haslayer(ICMP) and pkt.haslayer(IPv6)):
            protocol = 'ICMPv6'
            from scapy.layers.inet6 import ICMPv6EchoRequest, ICMPv6EchoReply
            if pkt.haslayer(ICMPv6EchoRequest):
                direction = 'outbound'
            elif pkt.haslayer(ICMPv6EchoReply):
                direction = 'inbound'
            elif pkt.haslayer(ICMP) and pkt[ICMP].type in (128, 129):
                direction = 'outbound' if pkt[ICMP].type == 128 else 'inbound'
        else:
            if proto_num == 6:
                protocol = 'TCP'
            elif proto_num == 17:
                protocol = 'UDP'
            elif proto_num == 1:
                protocol = 'ICMP'
            elif proto_num == 58:
                protocol = 'ICMPv6'
            else:
                protocol = f'IP-{proto_num}'

        if direction is None:
            direction = determine_direction(src_ip, dst_ip)
            if direction == 'unknown':
                direction = 'outbound' if src_ip in local_ips else 'inbound'

        if not domain:
            domain = dns_map_cache.get(src_ip, '') or dns_map_cache.get(dst_ip, '')

        ts = datetime.now()

        if protocol == 'DNS':
            if dst_port == 53:
                session_ip = dst_ip
                session_port = 53
            elif src_port == 53:
                session_ip = src_ip
                session_port = 53
            else:
                session_ip = dst_ip if direction == 'outbound' else src_ip
                session_port = dst_port or 53
            session_dir = direction
        elif direction == 'outbound':
            session_ip = dst_ip
            session_port = dst_port or 0
            session_dir = direction
        elif direction == 'inbound':
            session_ip = src_ip
            session_port = dst_port or 0
            session_dir = direction
        else:
            if protocol in ('ICMP', 'ICMPv6'):
                session_ip = src_ip
                session_port = 0
            else:
                session_ip = src_ip if (src_port or 0) < (dst_port or 0) else dst_ip
                session_port = min(src_port or 0, dst_port or 0)
            session_dir = direction

        with _db_lock:
            pkt_record = Packet(
                timestamp=ts, src_ip=src_ip, dst_ip=dst_ip, protocol=protocol,
                src_port=src_port, dst_port=dst_port, length=length, flags=flags,
                direction=direction, domain=domain,
            )
            pkt_record.save()

            session, created = Session.objects.get_or_create(
                session_ip=session_ip, dst_port=session_port, protocol=protocol,
                direction=session_dir,
                defaults={'first_seen': ts, 'last_seen': ts, 'packet_count': 1, 'total_bytes': length, 'domain': domain}
            )
            if not created:
                session.last_seen = ts
                session.packet_count += 1
                session.total_bytes += length
                if domain:
                    session.domain = domain or session.domain
                session.save()

            transaction.commit()
    except Exception as e:
        print(f"[PKT] 写入失败 {src_ip}->{dst_ip} {protocol}: {e}", flush=True)


def _sniff_all():
    while True:
        if capture_enabled:
            sniff(prn=process_packet, store=False, timeout=5,
                  stop_filter=lambda _: not capture_enabled)
        else:
            time.sleep(1)


def _sniff_lo():
    while True:
        if capture_enabled:
            sniff(iface='lo', prn=process_packet, store=False, timeout=5,
                  stop_filter=lambda _: not capture_enabled)
        else:
            time.sleep(1)


def _sniff_win():
    """Windows: 每个物理网卡 + 回环各开一个线程同时 sniff（npcap 必须指定 iface）"""
    physical, loopback = _classify_interfaces()
    for iface in physical + loopback:
        threading.Thread(target=_sniff_single, args=(iface,), daemon=True).start()


def _sniff_single(iface):
    while True:
        if capture_enabled:
            sniff(iface=iface, prn=process_packet, store=False, timeout=5,
                  stop_filter=lambda _: not capture_enabled)
        else:
            time.sleep(1)


from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    from asgiref.sync import sync_to_async
    await sync_to_async(_init_daemon)()
    yield

app = FastAPI(lifespan=lifespan)


def _init_daemon():
    global capture_enabled
    capture_enabled = True

    # WAL / busy_timeout 已由 settings.py 的 DATABASES OPTIONS 统一配置，
    # 每个新连接自动生效（timeout=30、init_command=PRAGMA journal_mode=WAL），
    # 无需在此重复设置。
    try:
        connection.ensure_connection()
    except Exception as e:
        print(f"[DB] 连接检查失败: {e}", flush=True)

    import platform
    if platform.system() != 'Windows':
        import subprocess
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for d in ['data', '__pycache__']:
            p = os.path.join(base_dir, d)
            if os.path.exists(p):
                subprocess.run(['chmod', '-R', '777', p], check=False, stderr=subprocess.DEVNULL)

    collect_local_ips()
    count_physical_interfaces()

    dns_map_cache.clear()
    for dns in DnsMap.objects.all():
        dns_map_cache[dns.ip] = dns.domain

    SystemStat.objects.update_or_create(key='physical_iface_count', defaults={'value': str(physical_iface_count)})

    if platform.system() == 'Windows':
        threading.Thread(target=_sniff_win, daemon=True).start()
    else:
        threading.Thread(target=_sniff_all, daemon=True).start()
        threading.Thread(target=_sniff_lo, daemon=True).start()


def _status():
    return {
        'running': capture_enabled,
        'packets': Packet.objects.count(),
        'sessions': Session.objects.count(),
        'interfaces': physical_iface_count,
        'uptime': int((datetime.now() - start_time).total_seconds()),
    }


@app.get("/health")
async def health():
    return {"alive": True}


@app.get("/status")
async def status():
    from asgiref.sync import sync_to_async
    return await sync_to_async(_status)()


@app.post("/capture/start")
async def start_capture():
    global capture_enabled
    capture_enabled = True
    from asgiref.sync import sync_to_async
    return await sync_to_async(_status)()


@app.post("/capture/stop")
async def stop_capture():
    global capture_enabled
    capture_enabled = False
    from asgiref.sync import sync_to_async
    return await sync_to_async(_status)()


if __name__ == '__main__':
    import signal
    # 仅 POSIX 平台设置 SIGHUP 忽略
    if hasattr(signal, 'SIGHUP'):
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
    uvicorn.run(app, host='127.0.0.1', port=9998, log_level='info')
