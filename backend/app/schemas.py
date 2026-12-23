"""Pydantic request/response schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ------------------------------------------------------------------ auth
class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    username: str


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


# ------------------------------------------------------------------ users
class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    email: str | None = Field(default=None, max_length=256)
    device_limit: int = Field(default=3, ge=1, le=64)
    note: str | None = Field(default=None, max_length=2000)
    # optionally create the first device immediately
    device_name: str | None = Field(default=None, max_length=128)
    platform: str = Field(default="generic", max_length=32)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be empty")
        return v


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    email: str | None = None
    device_limit: int | None = Field(default=None, ge=1, le=64)
    note: str | None = None
    status: str | None = None

    @field_validator("status")
    @classmethod
    def valid_status(cls, v: str | None) -> str | None:
        if v is not None and v not in ("active", "blocked"):
            raise ValueError("status must be active or blocked")
        return v


class DeviceOut(ORMModel):
    id: int
    user_id: int
    name: str
    platform: str
    public_key: str
    assigned_ip: str
    status: str
    created_at: datetime
    last_handshake: datetime | None
    rx_bytes: int
    tx_bytes: int


class UserOut(ORMModel):
    id: int
    name: str
    email: str | None
    status: str
    device_limit: int
    note: str | None
    created_at: datetime
    devices: list[DeviceOut] = []


class UserWithDevices(UserOut):
    pass


class DeviceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    platform: str = Field(default="generic", max_length=32)


# ---------------------------------------------------------------- servers
class ServerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    host: str = Field(min_length=1, max_length=256)
    port: int = Field(default=51820, ge=1, le=65535)
    country: str | None = None
    city: str | None = None
    is_primary: bool = False


class ServerUpdate(BaseModel):
    name: str | None = None
    host: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    country: str | None = None
    city: str | None = None
    is_primary: bool | None = None


class ServerOut(ORMModel):
    id: int
    name: str
    host: str
    port: int
    country: str | None
    city: str | None
    is_primary: bool
    created_at: datetime


# --------------------------------------------------------------- settings
class SettingsUpdate(BaseModel):
    wg_port: int | None = Field(default=None, ge=1, le=65535)
    wg_dns: str | None = Field(default=None, max_length=256)
    wg_mtu: int | None = Field(default=None, ge=576, le=9000)
    wg_subnet: str | None = Field(default=None, max_length=64)
    public_endpoint: str | None = Field(default=None, max_length=256)
    device_keepalive: int | None = Field(default=None, ge=0, le=3600)


class PasswordPolicy(BaseModel):
    min_length: int = 8


# ---------------------------------------------------------------- metrics
class DashboardOut(BaseModel):
    system: dict[str, Any]
    vpn: dict[str, Any]
