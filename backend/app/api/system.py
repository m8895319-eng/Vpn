"""Dashboard, health, settings, backups, audit endpoints."""
from __future__ import annotations

import shutil

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import enforce_api_rate_limit, get_current_admin
from ..models import Admin, AuditLog, Setting
from ..schemas import SettingsUpdate
from ..services import appsettings
from ..services.audit import audit
from ..services.backup import create_backup, list_backups
from ..services.stats import dashboard as dashboard_stats
from ..services.stats import system_metrics, vpn_metrics
from ..services.sync import sync_active_peers
from ..wireguard.manager import WireGuardError, wg_manager

router = APIRouter(tags=["system"])


# ------------------------------------------------------------ health (public)
@router.get("/health")
def health(response: Response):
    """Public liveness/readiness probe (no secrets). Returns 503 when degraded."""
    wg_ok = False
    wg_info: dict = {}
    try:
        wg_ok = wg_manager.is_up()
        h = wg_manager.health()
        wg_info = {"interface": h["interface"], "listen_port": h["listen_port"],
                   "connected_peers": h["connected_peers"]}
    except WireGuardError as exc:
        wg_info = {"error": str(exc)}
    disk = shutil.disk_usage("/")
    disk_ok = disk.free > 100 * 1024 * 1024  # >100MB free
    status_word = "ok" if (wg_ok and disk_ok) else ("degraded" if disk_ok else "critical")
    if status_word != "ok":
        response.status_code = 503
    return {"status": status_word, "wg": wg_ok, "disk_ok": disk_ok, **wg_info}


# --------------------------------------------------------------- dashboard
@router.get("/api/dashboard")
def dashboard(_admin: Admin = Depends(get_current_admin),
              _rl: None = Depends(enforce_api_rate_limit)):
    return dashboard_stats()


@router.get("/api/metrics")
def metrics(_admin: Admin = Depends(get_current_admin),
            _rl: None = Depends(enforce_api_rate_limit)):
    return {"system": system_metrics(), "vpn": vpn_metrics()}


@router.post("/api/system/sync")
def force_sync(admin: Admin = Depends(get_current_admin)):
    result = sync_active_peers()
    audit("peer_sync", actor=admin.username, details=str(result))
    return result


# --------------------------------------------------------------- settings
def _settings_dict(db: Session) -> dict:
    rows = db.query(Setting).all()
    stored = {r.key: r.value for r in rows}
    return {
        "wg_port": int(stored.get("wg_port", settings.WG_PORT)),
        "wg_dns": stored.get("wg_dns", settings.WG_DNS),
        "wg_mtu": int(stored.get("wg_mtu", settings.WG_MTU)),
        "wg_subnet": stored.get("wg_subnet", settings.WG_SUBNET),
        "public_endpoint": stored.get("public_endpoint", settings.PUBLIC_ENDPOINT),
        "device_keepalive": int(stored.get("device_keepalive", "25")),
        "wg_interface": settings.WG_INTERFACE,
        "server_ip": str(settings.server_ip()),
        "admin_panel": "protected by JWT + rate limiting",
        "api_rate_limit": settings.API_RATE_LIMIT,
        "login_rate_limit": settings.LOGIN_RATE_LIMIT,
        # Happ / VLESS sidecar
        "xray_port": settings.XRAY_PORT,
        "xray_sni": settings.XRAY_SNI,
        "happ_subscription_token": appsettings.get_subscription_token(),
    }


@router.get("/api/settings")
def get_settings(db: Session = Depends(get_db),
                 _admin: Admin = Depends(get_current_admin)):
    return _settings_dict(db)


@router.put("/api/settings")
def put_settings(
    body: SettingsUpdate,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    data = body.model_dump(exclude_unset=True)
    for key, value in data.items():
        row = db.get(Setting, key)
        sval = str(value)
        if row:
            row.value = sval
        else:
            db.add(Setting(key=key, value=sval))
    db.commit()

    applied = []
    # apply live changes where safe
    try:
        if "wg_port" in data:
            wg_manager.ensure_interface()
            import subprocess, os as _os
            wg_bin = shutil.which("wg") or "wg"
            prefix = [] if (settings.WG_USE_SUDO == "0" or _os.geteuid() == 0) else ["sudo", "-n"]
            subprocess.run(prefix + [wg_bin, "set", settings.WG_INTERFACE,
                                     "listen-port", str(data["wg_port"])],
                           capture_output=True, check=True)
            applied.append("listen-port")
        if "wg_mtu" in data:
            import subprocess, os as _os
            ip_bin = shutil.which("ip") or "ip"
            prefix = [] if (settings.WG_USE_SUDO == "0" or _os.geteuid() == 0) else ["sudo", "-n"]
            subprocess.run(prefix + [ip_bin, "link", "set", "dev", settings.WG_INTERFACE,
                                     "mtu", str(data["wg_mtu"])],
                           capture_output=True, check=True)
            applied.append("mtu")
        if "public_endpoint" in data and data["public_endpoint"]:
            from ..models import ServerNode
            node = db.query(ServerNode).filter(ServerNode.is_primary.is_(True)).first()
            if node:
                node.host = data["public_endpoint"]
                db.commit()
                applied.append("endpoint")
    except (WireGuardError, Exception) as exc:  # noqa: BLE001
        audit("settings_apply_error", actor=admin.username, details=str(exc))
        return {"ok": False, "stored": True, "applied": applied, "error": str(exc),
                "settings": _settings_dict(db)}

    audit("settings_updated", actor=admin.username, details=str(data))
    return {"ok": True, "stored": True, "applied": applied, "settings": _settings_dict(db)}


# ---------------------------------------------------------------- backups
@router.get("/api/backups")
def get_backups(_admin: Admin = Depends(get_current_admin)):
    return list_backups()


@router.post("/api/backups", status_code=status.HTTP_201_CREATED)
def post_backup(admin: Admin = Depends(get_current_admin)):
    path = create_backup()
    if not path:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "backup failed")
    audit("backup_created", actor=admin.username, target=path.name)
    return {"name": path.name, "size": path.stat().st_size}


# ------------------------------------------------------------------ audit
@router.get("/api/audit")
def get_audit(limit: int = 100, _admin: Admin = Depends(get_current_admin),
              db: Session = Depends(get_db)):
    limit = max(1, min(limit, 500))
    rows = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
    return [
        {
            "id": r.id,
            "actor": r.actor,
            "action": r.action,
            "target": r.target,
            "details": r.details,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
