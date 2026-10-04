import json
import hashlib
from datetime import datetime, timedelta
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.contrib.auth.hashers import make_password, check_password
from django.views.decorators.http import require_POST, require_GET
from django.db.models import Count, Sum, Q
from .models import Packet, Session, User, DnsMap, SystemStat
from django.conf import settings
from . import daemon_client


def get_password_hash():
    user = User.objects.first()
    if user:
        return user.password_hash
    return None


def set_password_hash(password):
    import hashlib
    hashed = hashlib.sha256(password.encode()).hexdigest()
    User.objects.all().delete()
    User.objects.create(password_hash=hashed)


def check_auth(request):
    return request.session.get('authenticated', False)


def login_view(request):
    if request.method == 'POST':
        password = request.POST.get('password', '')
        stored_hash = get_password_hash()
        if not stored_hash:
            set_password_hash(settings.CAPTURE_CONFIG['password'])
            stored_hash = get_password_hash()
        import hashlib
        input_hash = hashlib.sha256(password.encode()).hexdigest()
        if stored_hash and stored_hash == input_hash:
            request.session['authenticated'] = True
            request.session.set_expiry(settings.CAPTURE_CONFIG['session_timeout_minutes'] * 60)
            return redirect('/')
        return render(request, 'login.html', {'error': '密码错误'})
    return render(request, 'login.html')


def logout_view(request):
    request.session.flush()
    return redirect('/login')


@require_GET
def index(request):
    if not check_auth(request):
        return redirect('/login')
    return render(request, 'index.html')


@require_GET
def api_stats(request):
    if not check_auth(request):
        return JsonResponse({'error': 'unauthorized'}, status=401)
    total_packets = Packet.objects.count()
    total_sessions = Session.objects.count()
    inbound_count = Packet.objects.filter(direction='inbound').values('src_ip').distinct().count()
    outbound_count = Packet.objects.filter(direction='outbound').values('dst_ip').distinct().count()
    try:
        local_count = int(SystemStat.objects.filter(key='physical_iface_count').first().value or 0)
    except Exception:
        local_count = 0
    protocols = Packet.objects.values('protocol').distinct().count()

    top_inbound = list(Packet.objects.filter(direction='inbound').values('src_ip').annotate(
        count=Count('id'), total_bytes=Sum('length')).order_by('-count')[:15])
    top_outbound = list(Packet.objects.filter(direction='outbound').values('dst_ip').annotate(
        count=Count('id'), total_bytes=Sum('length')).order_by('-count')[:15])

    inbound_ips = [i['src_ip'] for i in top_inbound]
    outbound_ips = [i['dst_ip'] for i in top_outbound]
    all_ips = set(inbound_ips + outbound_ips)
    dns_map = {d.ip: d.domain for d in DnsMap.objects.filter(ip__in=all_ips)}
    for item in top_inbound:
        ip = item['src_ip']
        if ip in dns_map:
            item['domains'] = dns_map[ip]
    for item in top_outbound:
        ip = item['dst_ip']
        if ip in dns_map:
            item['domains'] = dns_map[ip]
    protocol_dist = list(Packet.objects.values('protocol').annotate(
        count=Count('id')).order_by('-count'))
    port_dist = list(Packet.objects.values('dst_port').annotate(
        count=Count('id')).order_by('-count')[:15])

    trend_48h = []
    now = datetime.now()
    for i in range(47, -1, -1):
        start = now - timedelta(hours=i + 1)
        end = now - timedelta(hours=i)
        count = Packet.objects.filter(timestamp__gte=start, timestamp__lt=end).count()
        trend_48h.append({'hour': start.strftime('%m-%d %H:00'), 'count': count})

    return JsonResponse({
        'total_packets': total_packets,
        'total_sessions': total_sessions,
        'inbound_ips': inbound_count,
        'outbound_ips': outbound_count,
        'local_ips': local_count,
        'protocols': protocols,
        'top_inbound': top_inbound,
        'top_outbound': top_outbound,
        'protocol_dist': protocol_dist,
        'port_dist': port_dist,
        'trend_48h': trend_48h,
    })


@require_GET
def api_sessions(request):
    if not check_auth(request):
        return JsonResponse({'error': 'unauthorized'}, status=401)
    limit = int(request.GET.get('limit', 50))
    offset = int(request.GET.get('offset', 0))
    src_ip = request.GET.get('srcIp', '')
    protocol = request.GET.get('protocol', '')
    direction = request.GET.get('direction', '')
    dst_port = request.GET.get('dstPort', '')
    domain = request.GET.get('domain', '')

    qs = Session.objects.all()
    if src_ip:
        qs = qs.filter(session_ip__icontains=src_ip)
    if protocol:
        qs = qs.filter(protocol__iexact=protocol)
    if direction:
        qs = qs.filter(direction=direction)
    if dst_port:
        qs = qs.filter(dst_port=int(dst_port))
    if domain:
        qs = qs.filter(domain__icontains=domain)

    total = qs.count()
    sessions = qs.order_by('-last_seen')[offset:offset + limit]
    data = []
    for s in sessions:
        data.append({
            'id': s.id,
            'session_ip': s.session_ip,
            'dst_port': s.dst_port,
            'protocol': s.protocol,
            'direction': s.direction,
            'domain': s.domain,
            'first_seen': s.first_seen.strftime('%Y-%m-%d %H:%M:%S'),
            'last_seen': s.last_seen.strftime('%Y-%m-%d %H:%M:%S'),
            'packet_count': s.packet_count,
            'total_bytes': s.total_bytes,
            'duration_seconds': s.duration_seconds,
        })
    return JsonResponse({'total': total, 'data': data})


@require_GET
def api_packets(request):
    if not check_auth(request):
        return JsonResponse({'error': 'unauthorized'}, status=401)
    limit = int(request.GET.get('limit', 50))
    offset = int(request.GET.get('offset', 0))
    src_ip = request.GET.get('srcIp', '')
    protocol = request.GET.get('protocol', '')
    direction = request.GET.get('direction', '')
    dst_port = request.GET.get('dstPort', '')
    domain = request.GET.get('domain', '')
    start_time = request.GET.get('startTime', '')
    end_time = request.GET.get('endTime', '')

    qs = Packet.objects.all()
    if src_ip:
        qs = qs.filter(Q(src_ip__icontains=src_ip) | Q(dst_ip__icontains=src_ip))
    if protocol:
        qs = qs.filter(protocol__iexact=protocol)
    if direction:
        qs = qs.filter(direction=direction)
    if dst_port:
        qs = qs.filter(Q(dst_port=int(dst_port)) | Q(src_port=int(dst_port)))
    if domain:
        qs = qs.filter(domain__icontains=domain)
    if start_time:
        qs = qs.filter(timestamp__gte=start_time)
    if end_time:
        qs = qs.filter(timestamp__lte=end_time)

    total = qs.count()
    packets = qs.order_by('-timestamp')[offset:offset + limit]
    data = []
    for p in packets:
        data.append({
            'id': p.id,
            'timestamp': p.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
            'src_ip': p.src_ip,
            'dst_ip': p.dst_ip,
            'protocol': p.protocol,
            'src_port': p.src_port,
            'dst_port': p.dst_port,
            'length': p.length,
            'flags': p.flags,
            'direction': p.direction,
            'domain': p.domain,
        })
    return JsonResponse({'total': total, 'data': data})


@require_GET
def api_recent(request):
    if not check_auth(request):
        return JsonResponse({'error': 'unauthorized'}, status=401)
    limit = int(request.GET.get('limit', 80))
    packets = Packet.objects.order_by('-timestamp')[:limit]
    data = []
    for p in packets:
        data.append({
            'id': p.id,
            'timestamp': p.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
            'src_ip': p.src_ip,
            'dst_ip': p.dst_ip,
            'protocol': p.protocol,
            'src_port': p.src_port,
            'dst_port': p.dst_port,
            'length': p.length,
            'flags': p.flags,
            'direction': p.direction,
            'domain': p.domain,
        })
    return JsonResponse({'data': data})


@require_GET
def api_status(request):
    if not check_auth(request):
        return JsonResponse({'error': 'unauthorized'}, status=401)
    status = daemon_client.status()
    if status is None:
        return JsonResponse({
            'daemon_alive': False,
            'running': False,
            'total_packets': Packet.objects.count(),
            'total_sessions': Session.objects.count(),
        })
    status['daemon_alive'] = True
    return JsonResponse(status)


@require_POST
def api_capture_toggle(request):
    if not check_auth(request):
        return JsonResponse({'error': 'unauthorized'}, status=401)
    action = request.POST.get('action', '')
    if action == 'start':
        result = daemon_client.start()
    elif action == 'stop':
        result = daemon_client.stop()
    else:
        result = daemon_client.status()
    if result is None:
        return JsonResponse({'error': 'daemon unreachable', 'daemon_alive': False})
    result['daemon_alive'] = True
    return JsonResponse(result)


@require_POST
def api_reset(request):
    if not check_auth(request):
        return JsonResponse({'error': 'unauthorized'}, status=401)
    confirm = request.POST.get('confirm', '')
    if confirm == 'reset':
        Packet.objects.all().delete()
        Session.objects.all().delete()
        return JsonResponse({'success': True})
    return JsonResponse({'success': False, 'error': 'confirm required'})
