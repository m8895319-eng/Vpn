"""Keep the WireGuard interface in sync with the database."""
from __future__ import annotations

import logging

from ..database import SessionLocal
from ..models import Device, VpnUser
from ..wireguard.manager import WireGuardError, wg_manager

log = logging.getLogger("sync")


def sync_active_peers() -> dict:
    """Push active devices to the WireGuard interface; remove blocked/deleted ones.

    Returns a summary dict. Safe to call repeatedly (idempotent).
    """
    db = SessionLocal()
    try:
        devices = (
            db.query(Device)
            .join(VpnUser, VpnUser.id == Device.user_id)
            .filter(Device.status == "active", VpnUser.status == "active")
            .all()
        )
        wanted = [(d.public_key, d.assigned_ip) for d in devices]
        try:
            wg_manager.sync_peers(wanted)
        except WireGuardError as exc:
            log.warning("peer sync deferred: %s", exc)
            return {"ok": False, "error": str(exc), "peers": len(wanted)}
        return {"ok": True, "peers": len(wanted)}
    finally:
        db.close()


def push_device(device_public_key: str, ip: str) -> None:
    try:
        wg_manager.set_peer(device_public_key, ip)
    except WireGuardError as exc:
        log.warning("set_peer failed for %.8s…: %s", device_public_key, exc)


def pull_device(device_public_key: str) -> None:
    try:
        wg_manager.remove_peer(device_public_key)
    except WireGuardError as exc:
        log.warning("remove_peer failed for %.8s…: %s", device_public_key, exc)


def refresh_handshake_stats() -> None:
    """Copy handshake/traffic counters from `wg show dump` into the DB."""
    try:
        status = wg_manager.show_dump()
    except WireGuardError:
        return
    peers = {p.public_key: p for p in status.peers}
    if not peers:
        return
    db = SessionLocal()
    try:
        changed = False
        for device in db.query(Device).filter(Device.status == "active").all():
            info = peers.get(device.public_key)
            if not info:
                continue
            if info.last_handshake_dt:
                device.last_handshake = info.last_handshake_dt
            device.rx_bytes = info.rx_bytes
            device.tx_bytes = info.tx_bytes
            changed = True
        if changed:
            db.commit()
    finally:
        db.close()
