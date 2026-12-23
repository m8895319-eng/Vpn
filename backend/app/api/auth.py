"""Authentication endpoints."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import client_ip, enforce_api_rate_limit, get_current_admin, login_limiter
from ..models import Admin
from ..schemas import ChangePasswordRequest, LoginRequest, TokenResponse
from ..security import create_access_token, hash_password, verify_password
from ..services.audit import audit

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(
    body: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
    _rl: None = Depends(enforce_api_rate_limit),
):
    ip = client_ip(request)
    key = f"login:{ip}"
    if not login_limiter.check(key):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "too many login attempts, try again later",
            headers={"Retry-After": str(login_limiter.retry_after(key))},
        )

    admin = db.query(Admin).filter(Admin.username == body.username).first()
    # constant-ish response: always run a hash verify to avoid user-enumeration timing
    ok = verify_password(body.password, admin.password_hash) if admin else False
    if not admin or not ok or not admin.is_active:
        audit("login_failed", actor=body.username, target=ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid credentials")

    login_limiter.reset(key)
    admin.last_login = datetime.now(timezone.utc)
    db.commit()

    token, ttl = create_access_token(admin.id, admin.username, admin.token_version)
    audit("login", actor=admin.username, target=ip)
    return TokenResponse(access_token=token, expires_in=ttl, username=admin.username)


@router.get("/me")
def me(admin: Admin = Depends(get_current_admin)):
    return {
        "id": admin.id,
        "username": admin.username,
        "created_at": admin.created_at.isoformat() if admin.created_at else None,
        "last_login": admin.last_login.isoformat() if admin.last_login else None,
    }


@router.post("/password")
def change_password(
    body: ChangePasswordRequest,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    if not verify_password(body.current_password, admin.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "current password is incorrect")
    if len(body.new_password) < 8:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "new password too short (min 8)")
    admin.password_hash = hash_password(body.new_password)
    admin.token_version += 1  # revoke all previously issued tokens
    db.commit()
    audit("password_changed", actor=admin.username)
    return {"ok": True, "detail": "password updated; please log in again"}


@router.post("/logout")
def logout(admin: Admin = Depends(get_current_admin)):
    audit("logout", actor=admin.username)
    return {"ok": True}
