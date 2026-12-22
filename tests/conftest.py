"""Shared pytest fixtures.

The test environment is fully isolated: temp SQLite DB, temp WireGuard config
dir, and WG_USE_SUDO=0 so tests never touch the real network interfaces.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

# --- environment MUST be configured before importing the app ---
_TMP = Path(tempfile.mkdtemp(prefix="wiregate-test-"))
os.environ["ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP / 'test.db'}"
os.environ["DATA_DIR"] = str(_TMP / "data")
os.environ["WG_CONFIG_DIR"] = str(_TMP / "wg")
os.environ["BACKUP_DIR"] = str(_TMP / "backups")
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "correct-horse-battery"
os.environ["WG_USE_SUDO"] = "0"   # never escalate in tests
os.environ["XRAY_CONFIG_PATH"] = str(_TMP / "xray" / "config.json")
os.environ["XRAY_USE_SUDO"] = "0"
os.environ["PUBLIC_ENDPOINT"] = "vpn.example.com"
os.environ["LOG_LEVEL"] = "WARNING"

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from app.main import app
    from app.deps import login_limiter

    with TestClient(app) as c:
        login_limiter.reset("login:testclient")
        login_limiter.reset("login:127.0.0.1")
        yield c
    login_limiter.reset("login:testclient")


def login_token(client) -> str:
    resp = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "correct-horse-battery"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


@pytest.fixture()
def token(client) -> str:
    """Fresh token per test — password-change tests rotate token_version."""
    return login_token(client)


@pytest.fixture()
def auth(client, token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def _reset_login_limiter():
    from app.deps import login_limiter
    login_limiter.reset("login:testclient")
    login_limiter.reset("login:127.0.0.1")
    yield
    login_limiter.reset("login:testclient")
    login_limiter.reset("login:127.0.0.1")
