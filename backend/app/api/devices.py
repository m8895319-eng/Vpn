"""Device endpoints: config download, QR, block/unblock, regenerate, delete."""
from __future__ import annotations

import base64
import io

import qrcode
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import enforce_api_rate_limit, get_current_admin
from ..models import Admin, Device, ServerNode, VpnUser
from ..schemas import DeviceOut
from ..services import appsettings
from ..services.audit import audit
from ..services.sync import pull_device, push_device
from ..wireguard import config as wgconf
from ..wireguard.keys import generate_keypair, public_from_private
from ..wireguard.manager import wg_manager
from ..xray.keys import device_uuid, load_reality_secrets
from ..xray.link import build_vless_link

router = APIRouter(
    prefix="/api/devices",
    tags=["devices"],
    dependencies=[Depends(enforce_api_rate_limit), Depends(get_current_admin)],
)


def _get_device(db: Session, device_id: int) -> Device:
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "device not found")
    return device


def _endpoint_info(db: Session) -> tuple[str, int]:
    """Endpoint (host, port) clients should connect to."""
    node = db.query(ServerNode).filter(ServerNode.is_primary.is_(True)).first()
    if not node:
        node = db.query(ServerNode).order_by(ServerNode.id).first()
    if node:
        return node.host, node.port
    host = settings.PUBLIC_ENDPOINT or "CHANGE_ME_PUBLIC_IP"
    return host, settings.WG_PORT


def build_client_config(db: Session, device: Device) -> str:
    user = db.get(VpnUser, device.user_id)
    host, port = _endpoint_info(db)
    prefix = settings.network().prefixlen
    return wgconf.ClientConfig(
        private_key=device.private_key,
        address=device.assigned_ip,
        prefix=prefix,
        dns=appsettings.get_dns(),
        mtu=appsettings.get_mtu(),
        server_public_key=wg_manager.server_public_key(),
        endpoint=host,
        port=port,
        allowed_ips="0.0.0.0/0, ::/0",
        keepalive=appsettings.get_keepalive(),
        comment=f"WireGate VPN — {user.name if user else 'user'} / {device.name}",
    ).render()


def build_vless_config(db: Session, device: Device) -> str:
    """Happ-compatible vless:// link for this device (VLESS + REALITY)."""
    user = db.get(VpnUser, device.user_id)
    host, _ = _endpoint_info(db)
    sec = load_reality_secrets()
    who = f"{user.name if user else 'user'} / {device.name}"
    return build_vless_link(
        client_id=device_uuid(device.private_key),
        host=host,
        port=settings.XRAY_PORT,
        public_key=sec["public_key"],
        short_id=sec["short_id"],
        sni=settings.XRAY_SNI,
        name=f"WireGate — {who}",
    )


def _qr_png_b64(text: str) -> str:
    img = qrcode.make(text, error_correction=qrcode.constants.ERROR_CORRECT_M)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


@router.get("", response_model=list[DeviceOut])
def list_devices(db: Session = Depends(get_db)):
    return db.query(Device).order_by(Device.created_at.desc()).all()


@router.get("/{device_id}", response_model=DeviceOut)
def get_device(device_id: int, db: Session = Depends(get_db)):
    return _get_device(db, device_id)


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_device(
    device_id: int,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    device = _get_device(db, device_id)
    pull_device(device.public_key)
    db.delete(device)
    db.commit()
    audit("device_deleted", actor=admin.username, target=f"device:{device_id}")


@router.post("/{device_id}/block", response_model=DeviceOut)
def block_device(
    device_id: int,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    device = _get_device(db, device_id)
    device.status = "blocked"
    db.commit()
    pull_device(device.public_key)
    audit("device_blocked", actor=admin.username, target=f"device:{device_id}")
    return device


@router.post("/{device_id}/unblock", response_model=DeviceOut)
def unblock_device(
    device_id: int,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    device = _get_device(db, device_id)
    if device.status == "blocked":
        user = db.get(VpnUser, device.user_id)
        if user and user.status == "blocked":
            raise HTTPException(status.HTTP_409_CONFLICT, "user is blocked")
        device.status = "active"
        db.commit()
        push_device(device.public_key, device.assigned_ip)
    audit("device_unblocked", actor=admin.username, target=f"device:{device_id}")
    return device


@router.post("/{device_id}/regenerate", response_model=DeviceOut)
def regenerate_keys(
    device_id: int,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Issue a brand-new keypair + keep the assigned IP (revokes the old key)."""
    device = _get_device(db, device_id)
    pull_device(device.public_key)  # revoke old key first
    priv, pub = generate_keypair()
    assert public_from_private(priv) == pub
    device.private_key = priv
    device.public_key = pub
    db.commit()
    if device.status == "active":
        push_device(device.public_key, device.assigned_ip)
    audit("device_keys_regenerated", actor=admin.username, target=f"device:{device_id}")
    return device


@router.get("/{device_id}/config")
def download_config(device_id: int, db: Session = Depends(get_db)):
    device = _get_device(db, device_id)
    if device.status == "blocked":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "device is blocked")
    content = build_client_config(db, device)
    filename = f"wiregate-{device.assigned_ip}-{device.name}.conf"
    filename = "".join(c if c.isalnum() or c in "-_." else "_" for c in filename)
    return Response(
        content=content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{device_id}/qr")
def device_qr(device_id: int, db: Session = Depends(get_db)):
    device = _get_device(db, device_id)
    if device.status == "blocked":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "device is blocked")
    conf = build_client_config(db, device)
    return {"png_base64": _qr_png_b64(conf), "device": device.name}


@router.get("/{device_id}/vless")
def device_vless(device_id: int, db: Session = Depends(get_db)):
    """Plain vless:// link for Happ / v2rayN / sing-box."""
    device = _get_device(db, device_id)
    if device.status == "blocked":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "device is blocked")
    return Response(
        content=build_vless_config(db, device),
        media_type="text/plain; charset=utf-8",
    )


@router.get("/{device_id}/vless-qr")
def device_vless_qr(device_id: int, db: Session = Depends(get_db)):
    """QR (data URL) + raw link for the Happ import screen."""
    device = _get_device(db, device_id)
    if device.status == "blocked":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "device is blocked")
    link = build_vless_config(db, device)
    return {"png_base64": _qr_png_b64(link), "device": device.name, "link": link}
