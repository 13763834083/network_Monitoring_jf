from django.db import models


class Packet(models.Model):
    timestamp = models.DateTimeField(db_index=True)
    src_ip = models.CharField(max_length=45, db_index=True)
    dst_ip = models.CharField(max_length=45, db_index=True)
    protocol = models.CharField(max_length=10, db_index=True)
    src_port = models.IntegerField(null=True, blank=True)
    dst_port = models.IntegerField(null=True, blank=True, db_index=True)
    length = models.IntegerField(default=0)
    flags = models.CharField(max_length=20, blank=True)
    direction = models.CharField(max_length=10, db_index=True)
    domain = models.CharField(max_length=255, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'packets'
        indexes = [
            models.Index(fields=['src_ip', 'protocol', 'direction']),
            models.Index(fields=['dst_ip', 'direction']),
            models.Index(fields=['domain']),
        ]

    def __str__(self):
        return f"{self.timestamp} {self.src_ip}->{self.dst_ip} {self.protocol}"


class Session(models.Model):
    session_ip = models.CharField(max_length=45, db_index=True)
    dst_port = models.IntegerField()
    protocol = models.CharField(max_length=10)
    direction = models.CharField(max_length=10, db_index=True)
    domain = models.CharField(max_length=255, blank=True)
    first_seen = models.DateTimeField()
    last_seen = models.DateTimeField()
    packet_count = models.IntegerField(default=0)
    total_bytes = models.IntegerField(default=0)

    class Meta:
        db_table = 'sessions'
        unique_together = ('session_ip', 'dst_port', 'protocol', 'direction')
        indexes = [
            models.Index(fields=['session_ip', 'direction']),
            models.Index(fields=['last_seen']),
        ]

    def __str__(self):
        return f"{self.session_ip}:{self.dst_port} {self.protocol} {self.direction}"

    @property
    def duration_seconds(self):
        if self.first_seen and self.last_seen:
            return (self.last_seen - self.first_seen).total_seconds()
        return 0


class User(models.Model):
    password_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'users'

    def __str__(self):
        return f"User {self.id}"


class SystemStat(models.Model):
    key = models.CharField(max_length=50, primary_key=True)
    value = models.CharField(max_length=255, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'system_stat'

    def __str__(self):
        return f"{self.key}={self.value}"


class DnsMap(models.Model):
    ip = models.CharField(max_length=45, primary_key=True)
    domain = models.CharField(max_length=255, blank=True)
    last_seen = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'dns_map'

    def __str__(self):
        return f"{self.ip} -> {self.domain}"
