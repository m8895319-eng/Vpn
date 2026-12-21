"""Server node management endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import enforce_api_rate_limit, get_current_admin
from ..models import Admin, ServerNode
from ..schemas import ServerCreate, ServerOut, ServerUpdate
from ..services.audit import audit
from ..wireguard.manager import WireGuardError, wg_manager

router = APIRouter(
    prefix="/api/servers",
    tags=["servers"],
    dependencies=[Depends(enforce_api_rate_limit), Depends(get_current_admin)],
)


def _enrich(node: ServerNode, live: dict) -> dict:
    data = ServerOut.model_validate(node).model_dump()
    data.update(live)
    return data


def _live_status(node: ServerNode) -> dict:
    """Only the local node can be probed directly; remote nodes are 'registered'."""
    local = node.host in (
        settings.PUBLIC_ENDPOINT, "127.0.0.1", "localhost",
        settings.server_ip().__str__(),
    ) or node.is_primary
    if not local:
        return {"status": "registered", "local": False, "connected_peers": None}
    try:
        health = wg_manager.health()
    except WireGuardError as exc:
        return {"status": "error", "local": True, "error": str(exc), "connected_peers": 0}
    return {
        "status": "online" if health["up"] else "offline",
        "local": True,
        "connected_peers": health["connected_peers"],
        "peer_count": health["peer_count"],
        "interface": health["interface"],
        "server_ip": str(settings.server_ip()),
    }


@router.get("")
def list_servers(db: Session = Depends(get_db)):
    nodes = db.query(ServerNode).order_by(ServerNode.is_primary.desc(), ServerNode.id).all()
    return [_enrich(n, _live_status(n)) for n in nodes]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_server(
    body: ServerCreate,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    if body.is_primary:
        db.query(ServerNode).update({"is_primary": False})
    node = ServerNode(**body.model_dump())
    db.add(node)
    db.commit()
    db.refresh(node)
    audit("server_created", actor=admin.username, target=f"server:{node.id}:{node.name}")
    return node


@router.patch("/{node_id}")
def update_server(
    node_id: int,
    body: ServerUpdate,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    node = db.get(ServerNode, node_id)
    if not node:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "server not found")
    data = body.model_dump(exclude_unset=True)
    if data.get("is_primary"):
        db.query(ServerNode).filter(ServerNode.id != node_id).update({"is_primary": False})
    for k, v in data.items():
        setattr(node, k, v)
    db.commit()
    db.refresh(node)
    audit("server_updated", actor=admin.username, target=f"server:{node.id}", details=str(data))
    return node


@router.delete("/{node_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_server(
    node_id: int,
    admin: Admin = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    node = db.get(ServerNode, node_id)
    if not node:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "server not found")
    db.delete(node)
    db.commit()
    audit("server_deleted", actor=admin.username, target=f"server:{node_id}")
