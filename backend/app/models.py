"""ORM models."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Admin(Base):
    __tablename__ = "admins"

    id = Column(Integer, primary_key=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(256), nullable=False)
    token_version = Column(Integer, default=1, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_login = Column(DateTime(timezone=True), nullable=True)


class VpnUser(Base):
    __tablename__ = "vpn_users"

    id = Column(Integer, primary_key=True)
    name = Column(String(128), nullable=False)
    email = Column(String(256), nullable=True)
    status = Column(String(16), default="active", nullable=False)  # active | blocked
    device_limit = Column(Integer, default=3, nullable=False)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    devices = relationship(
        "Device",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Device(Base):
    __tablename__ = "devices"
    __table_args__ = (UniqueConstraint("public_key", name="uq_device_public_key"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer, ForeignKey("vpn_users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = Column(String(128), nullable=False)
    platform = Column(String(32), default="generic", nullable=False)
    private_key = Column(String(64), nullable=False)   # base64 X25519 private key
    public_key = Column(String(64), nullable=False, index=True)
    assigned_ip = Column(String(45), nullable=False, unique=True)
    status = Column(String(16), default="active", nullable=False)  # active | blocked
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_handshake = Column(DateTime(timezone=True), nullable=True)
    rx_bytes = Column(BigInteger, default=0, nullable=False)
    tx_bytes = Column(BigInteger, default=0, nullable=False)

    user = relationship("VpnUser", back_populates="devices")


class ServerNode(Base):
    __tablename__ = "server_nodes"

    id = Column(Integer, primary_key=True)
    name = Column(String(128), nullable=False)
    host = Column(String(256), nullable=False)   # public endpoint (IP or DNS)
    port = Column(Integer, default=51820, nullable=False)
    country = Column(String(64), nullable=True)
    city = Column(String(64), nullable=True)
    is_primary = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Setting(Base):
    __tablename__ = "settings"

    key = Column(String(64), primary_key=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True)
    actor = Column(String(64), nullable=False, default="system")
    action = Column(String(64), nullable=False, index=True)
    target = Column(String(128), nullable=True)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
