"""System + VPN metrics collection."""
from __future__ import annotations

import os
import time
from datetime import datetime, timezone

import psutil

from ..config import settings
from ..database import SessionLocal
from ..models import Device, VpnUser
from ..wireguard.manager import WireGuardError, wg_manager

_BOOT = psutil.boot_time()


def _iface_bytes(name: str) -> tuple[int, int] | None:
    try:
        with open("/proc/net/dev", "r", encoding="utf-8") as fh:
            for line in fh:
                if line.split(":")[0].strip().endswith(name):
                    parts = line.split(":")[1].split()
                    return int(parts[0]), int(parts[8])  # rx, tx
    except OSError:
        pass
    return None


def system_metrics() -> dict:
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    try:
        load1, load5, load15 = os.getloadavg()
    except OSError:
        load1 = load5 = load15 = 0.0
    eth = _iface_bytes("eth0") or (0, 0)
    return {
        "cpu_percent": psutil.cpu_percent(interval=0.1),
        "cpu_count": psutil.cpu_count(),
        "load_avg": [round(load1, 2), round(load5, 2), round(load15, 2)],
        "ram_total": vm.total,
        "ram_available": vm.available,
        "ram_used_percent": vm.percent,
        "disk_total": disk.total,
        "disk_free": disk.free,
        "disk_used_percent": disk.percent,
        "uptime_seconds": int(time.time() - _BOOT),
        "uptime_human": _humanize(int(time.time() - _BOOT)),
        "iface_rx": eth[0],
        "iface_tx": eth[1],
        "now": datetime.now(timezone.utc).isoformat(),
    }


def vpn_metrics() -> dict:
    db = SessionLocal()
    try:
        total_users = db.query(VpnUser).count()
        active_users = db.query(VpnUser).filter(VpnUser.status == "active").count()
        total_devices = db.query(Device).count()
        active_devices = db.query(Device).filter(Device.status == "active").count()
    finally:
        db.close()

    try:
        status = wg_manager.show_dump()
        wg_up = wg_manager.is_up()
        connected = sum(1 for p in status.peers if p.is_connected)
        rx = sum(p.rx_bytes for p in status.peers)
        tx = sum(p.tx_bytes for p in status.peers)
        listen_port = status.listening_port
    except WireGuardError:
        wg_up, connected, rx, tx, listen_port, status = False, 0, 0, 0, 0, None

    return {
        "wg_up": wg_up,
        "listen_port": listen_port,
        "interface": settings.WG_INTERFACE,
        "endpoint": settings.PUBLIC_ENDPOINT or "",
        "server_ip": str(settings.server_ip()),
        "subnet": str(settings.network()),
        "dns": settings.WG_DNS,
        "total_users": total_users,
        "active_users": active_users,
        "total_devices": total_devices,
        "active_devices": active_devices,
        "connected_devices": connected,
        "wg_rx_bytes": rx,
        "wg_tx_bytes": tx,
        "peer_count": len(status.peers) if status else 0,
    }


def dashboard() -> dict:
    return {"system": system_metrics(), "vpn": vpn_metrics()}


def _humanize(seconds: int) -> str:
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, _ = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    return " ".join(parts)
