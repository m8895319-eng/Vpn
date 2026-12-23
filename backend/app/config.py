"""Application settings loaded from environment variables."""
from __future__ import annotations

import ipaddress
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]          # repository root
BACKEND_DIR = BASE_DIR / "backend"


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def _int_env(key: str, default: int) -> int:
    try:
        return int(os.environ.get(key, "") or default)
    except ValueError:
        return default


class Settings:
    APP_NAME = _env("APP_NAME", "WireGate VPN")
    ENV = _env("ENV", "development")

    # --- paths ---
    DATA_DIR = Path(_env("DATA_DIR", str(BACKEND_DIR / "data")))
    LOG_DIR = Path(_env("LOG_DIR", str(BASE_DIR / "logs")))
    BACKUP_DIR = Path(_env("BACKUP_DIR", str(BASE_DIR / "backups")))
    FRONTEND_DIST = Path(_env("FRONTEND_DIST", str(BASE_DIR / "frontend" / "dist")))

    # --- database ---
    DATABASE_URL = _env("DATABASE_URL") or f"sqlite:///{BACKEND_DIR / 'data' / 'vpn.db'}"

    # --- auth ---
    SECRET_KEY = _env("SECRET_KEY")
    ACCESS_TOKEN_TTL = _int_env("ACCESS_TOKEN_TTL", 7200)
    ADMIN_USERNAME = _env("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = _env("ADMIN_PASSWORD")
    LOGIN_RATE_LIMIT = _int_env("LOGIN_RATE_LIMIT", 10)
    API_RATE_LIMIT = _int_env("API_RATE_LIMIT", 300)

    # --- wireguard ---
    WG_INTERFACE = _env("WG_INTERFACE", "wg0")
    WG_PORT = _int_env("WG_PORT", 51820)
    WG_SUBNET = _env("WG_SUBNET", "10.66.0.0/24")
    WG_MTU = _int_env("WG_MTU", 1420)
    WG_DNS = _env("WG_DNS", "1.1.1.1, 9.9.9.9")
    WG_CONFIG_DIR = Path(
        _env("WG_CONFIG_DIR", str(BASE_DIR / "configs" / "wireguard"))
    )
    WG_USE_SUDO = _env("WG_USE_SUDO", "auto")  # auto | 1 | 0
    PUBLIC_ENDPOINT = _env("PUBLIC_ENDPOINT")

    # --- xray (VLESS+REALITY sidecar for Happ / proxy clients) ---
    XRAY_PORT = _int_env("XRAY_PORT", 443)
    XRAY_SNI = _env("XRAY_SNI", "www.microsoft.com")
    XRAY_BIN = _env("XRAY_BIN", "xray")
    XRAY_CONFIG_PATH = Path(
        _env("XRAY_CONFIG_PATH", "/usr/local/etc/xray/config.json")
    )
    XRAY_USE_SUDO = _env("XRAY_USE_SUDO", "auto")  # auto | 1 | 0

    # --- http ---
    CORS_ORIGINS = [o.strip() for o in _env("CORS_ORIGINS", "").split(",") if o.strip()]
    LOG_LEVEL = _env("LOG_LEVEL", "INFO")
    # Allow the UI to be embedded in an iframe (preview environments only!).
    # Production keeps the default DENY — clickjacking protection stays on.
    ALLOW_EMBED = _env("ALLOW_EMBED", "0").lower() in {"1", "true", "yes"}

    # ------------------------------------------------------------------
    @classmethod
    def network(cls) -> ipaddress.IPv4Network:
        return ipaddress.ip_network(cls.WG_SUBNET, strict=False)

    @classmethod
    def server_ip(cls) -> ipaddress.IPv4Address:
        """First host address of the VPN subnet, e.g. 10.66.0.1."""
        net = cls.network()
        # Allow explicit override via WG_SERVER_IP
        override = _env("WG_SERVER_IP")
        if override:
            return ipaddress.ip_address(override)
        return net.network_address + 1

    @classmethod
    def client_ip_range(cls) -> tuple[ipaddress.IPv4Address, ipaddress.IPv4Address]:
        net = cls.network()
        hosts = list(net.hosts())
        return hosts[1], hosts[-1]  # first host is the server

    # ------------------------------------------------------------------
    @classmethod
    def ensure_dirs(cls) -> None:
        cls.DATA_DIR.mkdir(parents=True, exist_ok=True)
        cls.LOG_DIR.mkdir(parents=True, exist_ok=True)
        cls.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        cls.WG_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(cls.DATA_DIR, 0o700)
        except OSError:
            pass

    @classmethod
    def secret_key(cls) -> str:
        """Return the JWT signing key, generating + persisting one if needed."""
        if cls.SECRET_KEY:
            return cls.SECRET_KEY
        key_file = cls.DATA_DIR / "secret_key"
        if key_file.exists():
            key = key_file.read_text(encoding="utf-8").strip()
            if key:
                return key
        cls.ensure_dirs()
        key = secrets.token_urlsafe(48)
        key_file.write_text(key, encoding="utf-8")
        try:
            os.chmod(key_file, 0o600)
        except OSError:
            pass
        return key


settings = Settings()
