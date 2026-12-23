"""Public Happ subscription endpoint (secret-token protected).

Happ fetches this URL without credentials, so the random token *is* the
auth: one ``vless://`` link per line for every active device.
"""
from __future__ import annotations

import secrets as pysecrets

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models import Device, VpnUser
from ..services import appsettings
from ..xray.link import build_subscription
from .devices import build_vless_config

router = APIRouter(tags=["subscription"])


@router.get("/api/subscription/{token}")
def happ_subscription(token: str):
    expected = appsettings.get_subscription_token()
    if not pysecrets.compare_digest(token.encode(), expected.encode()):
        # indistinguishable from a missing route — do not leak token validity
        raise HTTPException(status_code=404, detail="not found")

    db: Session = SessionLocal()
    try:
        devices = (
            db.query(Device)
            .join(VpnUser, VpnUser.id == Device.user_id)
            .filter(Device.status == "active", VpnUser.status == "active")
            .order_by(Device.id)
            .all()
        )
        links = [build_vless_config(db, d) for d in devices]
    finally:
        db.close()

    return Response(
        content=build_subscription(links),
        media_type="text/plain; charset=utf-8",
        headers={
            "Cache-Control": "no-store",
            "profile-update-interval": "12",
        },
    )
