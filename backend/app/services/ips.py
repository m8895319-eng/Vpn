"""VPN client IP address allocation."""
from __future__ import annotations

import ipaddress

from sqlalchemy.orm import Session

from ..config import settings
from ..models import Device


class NoFreeAddressError(RuntimeError):
    pass


def allocated_ips(db: Session) -> set[str]:
    rows = db.query(Device.assigned_ip).all()
    return {r[0] for r in rows}


def allocate_ip(db: Session) -> str:
    """Return the first free host address in the VPN subnet."""
    net = settings.network()
    used = allocated_ips(db)
    server = str(settings.server_ip())
    for host in net.hosts():
        candidate = str(host)
        if candidate == server or candidate in used:
            continue
        # keep .255 style broadcast-looking addresses out for /24s (net.hosts already excludes)
        return candidate
    raise NoFreeAddressError(f"no free addresses left in {net}")


def ip_in_subnet(value: str) -> bool:
    try:
        return ipaddress.ip_address(value) in settings.network()
    except ValueError:
        return False
