"""User management endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import enforce_api_rate_limit, get_current_admin
from ..models import Admin, Device, VpnUser
from ..schemas import DeviceCreate, UserCreate, UserOut, UserUpdate
from ..services.audit import audit
from ..services.ips import NoFreeAddressError, allocate_ip
from ..services.sync import pull_device, push_device
from ..wireguard.keys import generate_keypair

router = APIRouter(
    prefix="/api/users",
    tags=["users"],
    dependencies=[Depends(enforce_api_rate_limit), Depends(get_current_admin)],
)


def _get_user(db: Session, user_id: int) -> VpnUser:
    user = db.get(VpnUser, user_id)
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "user not found")
    return user


def _create_device_row(db: Session, user: VpnUser, name: str, platform: str) -> Device:
    active_count = sum(1 for d in user.devices if d.status != "deleted")
    if active_count >= user.device_limit:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"device limit reached ({user.device_limit})",
        )
    try:
        ip = allocate_ip(db)
    except NoFreeAddressError:
        raise HTTPException(status.HTTP_507_INSUFFICIENT_STORAGE, "IP pool exhausted")
    priv, pub = generate_keypair()  # unique keypair per device, never reused
    device = Device(
        user_id=user.id,
        name=name,
        platform=platform,
        private_key=priv,
        public_key=pub,
        assigned_ip=ip,
        status="active",
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    push_device(device.public_key, device.assigned_ip)
    return device


@router.get("", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db)):
    users = db.query(VpnUser).order_by(VpnUser.created_at.desc()).all()
    return users


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: UserCreate,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    user = VpnUser(
        name=body.name,
        email=body.email,
        device_limit=body.device_limit,
        note=body.note,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    if body.device_name:
        _create_device_row(db, user, body.device_name, body.platform)
        db.refresh(user)
    audit("user_created", actor=admin.username, target=f"user:{user.id}:{user.name}")
    return user


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, db: Session = Depends(get_db)):
    return _get_user(db, user_id)


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    body: UserUpdate,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    user = _get_user(db, user_id)
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(user, k, v)
    db.commit()
    if data.get("status") == "active":
        # re-push peers for active devices (sync drops peers of blocked users)
        for d in user.devices:
            if d.status == "active":
                push_device(d.public_key, d.assigned_ip)
    elif data.get("status") == "blocked":
        # pull every peer of this user immediately (do not touch device statuses)
        for d in user.devices:
            pull_device(d.public_key)
    db.refresh(user)
    audit("user_updated", actor=admin.username, target=f"user:{user.id}", details=str(data))
    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    user = _get_user(db, user_id)
    for d in user.devices:
        pull_device(d.public_key)
    db.delete(user)
    db.commit()
    audit("user_deleted", actor=admin.username, target=f"user:{user_id}")


@router.post("/{user_id}/devices", status_code=status.HTTP_201_CREATED)
def add_device(
    user_id: int,
    body: DeviceCreate,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    user = _get_user(db, user_id)
    if user.status == "blocked":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "user is blocked")
    device = _create_device_row(db, user, body.name, body.platform)
    audit("device_created", actor=admin.username,
          target=f"user:{user.id} device:{device.id}", details=device.name)
    return {"device": device, "device_count": len(user.devices)}
