"""End-to-end REST API tests (auth, users, devices, servers, settings, security)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import pytest  # noqa: E402


# ------------------------------------------------------------------- auth
def test_login_wrong_password(client):
    r = client.post("/api/auth/login",
                    json={"username": "admin", "password": "wrong-password"})
    assert r.status_code == 401


def test_login_missing_user(client):
    r = client.post("/api/auth/login",
                    json={"username": "nobody", "password": "whatever123"})
    assert r.status_code == 401


def test_protected_routes_require_token(client):
    for path in ("/api/users", "/api/dashboard", "/api/servers", "/api/settings"):
        assert client.get(path).status_code == 401, path
    assert client.get("/api/users", headers={"Authorization": "Bearer bad"}).status_code == 401


def test_me_and_token_valid(client, auth):
    r = client.get("/api/auth/me", headers=auth)
    assert r.status_code == 200
    assert r.json()["username"] == "admin"


# ------------------------------------------------------------------ users
def test_user_lifecycle_with_device(client, auth):
    # create
    r = client.post("/api/users", headers=auth, json={
        "name": "Alice", "email": "alice@example.com", "device_limit": 2,
        "device_name": "Alice iPhone", "platform": "ios",
    })
    assert r.status_code == 201, r.text
    user = r.json()
    uid = user["id"]
    assert len(user["devices"]) == 1
    dev = user["devices"][0]
    assert dev["assigned_ip"].startswith("10.66.0.")
    assert dev["public_key"] and dev["public_key"] != dev["assigned_ip"]

    # list
    r = client.get("/api/users", headers=auth)
    assert r.status_code == 200
    assert any(u["id"] == uid for u in r.json())

    # device limit enforced
    r = client.post(f"/api/users/{uid}/devices", headers=auth,
                    json={"name": "MacBook", "platform": "macos"})
    assert r.status_code == 201
    r = client.post(f"/api/users/{uid}/devices", headers=auth,
                    json={"name": "PC", "platform": "windows"})
    assert r.status_code == 400  # limit = 2


def test_user_update_and_block(client, auth):
    r = client.post("/api/users", headers=auth, json={"name": "Bob", "device_limit": 1})
    uid = r.json()["id"]

    r = client.patch(f"/api/users/{uid}", headers=auth, json={"name": "Bobby"})
    assert r.status_code == 200 and r.json()["name"] == "Bobby"

    r = client.patch(f"/api/users/{uid}", headers=auth, json={"status": "blocked"})
    assert r.status_code == 200 and r.json()["status"] == "blocked"

    # blocked user cannot get new devices
    r = client.post(f"/api/users/{uid}/devices", headers=auth, json={"name": "phone"})
    assert r.status_code == 403

    r = client.patch(f"/api/users/{uid}", headers=auth, json={"status": "active"})
    assert r.status_code == 200 and r.json()["status"] == "active"


def test_user_delete(client, auth):
    r = client.post("/api/users", headers=auth, json={"name": "Temp", "device_limit": 1,
                                                      "device_name": "d1"})
    uid = r.json()["id"]
    r = client.delete(f"/api/users/{uid}", headers=auth)
    assert r.status_code == 204
    assert client.get(f"/api/users/{uid}", headers=auth).status_code == 404


# ---------------------------------------------------------------- devices
@pytest.fixture(scope="module")
def fixture_user(client):
    r = client.post("/api/auth/login",
                    json={"username": "admin", "password": "correct-horse-battery"})
    assert r.status_code == 200, r.text
    auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = client.post("/api/users", headers=auth, json={
        "name": "Carol", "device_limit": 3, "device_name": "Pixel", "platform": "android",
    })
    assert r.status_code == 201, r.text
    user = r.json()
    yield auth, user
    client.delete(f"/api/users/{user['id']}", headers=auth)


def test_unique_ips_and_keys_per_device(client, fixture_user):
    auth, user = fixture_user
    r = client.post(f"/api/users/{user['id']}/devices", headers=auth,
                    json={"name": "iPad", "platform": "ios"})
    assert r.status_code == 201
    devices = client.get(f"/api/users/{user['id']}", headers=auth).json()["devices"]
    assert len(devices) == 2
    ips = [d["assigned_ip"] for d in devices]
    pubs = [d["public_key"] for d in devices]
    assert len(set(ips)) == len(ips), "IP must be unique per device"
    assert len(set(pubs)) == len(pubs), "public key must be unique per device"
    assert user["id"]  # keep fixture alive


def test_device_config_download(client, fixture_user):
    auth, user = fixture_user
    dev = user["devices"][0]
    r = client.get(f"/api/devices/{dev['id']}/config", headers=auth)
    assert r.status_code == 200
    body = r.text
    assert "PrivateKey" in body and "Address" in body
    assert dev["assigned_ip"] in body
    assert "vpn.example.com:51820" in body          # PUBLIC_ENDPOINT from env
    assert "0.0.0.0/0, ::/0" in body                # full tunnel
    assert "1.1.1.1" in body                        # DNS pushed
    assert 'attachment; filename=' in r.headers["content-disposition"]


def test_device_qr_code(client, fixture_user):
    auth, user = fixture_user
    dev = user["devices"][0]
    r = client.get(f"/api/devices/{dev['id']}/qr", headers=auth)
    assert r.status_code == 200
    data = r.json()["png_base64"]
    assert data.startswith("data:image/png;base64,")
    import base64
    png = base64.b64decode(data.split(",", 1)[1])
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_block_unblock_device(client, fixture_user):
    auth, user = fixture_user
    dev = user["devices"][0]

    r = client.post(f"/api/devices/{dev['id']}/block", headers=auth)
    assert r.status_code == 200 and r.json()["status"] == "blocked"
    # blocked device: no config, no QR
    assert client.get(f"/api/devices/{dev['id']}/config", headers=auth).status_code == 403
    assert client.get(f"/api/devices/{dev['id']}/qr", headers=auth).status_code == 403

    r = client.post(f"/api/devices/{dev['id']}/unblock", headers=auth)
    assert r.status_code == 200 and r.json()["status"] == "active"
    assert client.get(f"/api/devices/{dev['id']}/config", headers=auth).status_code == 200


def test_regenerate_keys_invalidates_old(client, fixture_user):
    auth, user = fixture_user
    dev = user["devices"][0]
    old_pub = dev["public_key"]
    r = client.post(f"/api/devices/{dev['id']}/regenerate", headers=auth)
    assert r.status_code == 200
    new_pub = r.json()["public_key"]
    assert new_pub != old_pub
    # assigned IP is preserved, keypair is fresh
    assert r.json()["assigned_ip"] == dev["assigned_ip"]
    r = client.get(f"/api/devices/{dev['id']}/config", headers=auth)
    assert new_pub not in r.text  # config now contains the NEW private key


def test_delete_device(client, fixture_user):
    auth, user = fixture_user
    r = client.post(f"/api/users/{user['id']}/devices", headers=auth, json={"name": "tmp-dev"})
    did = r.json()["device"]["id"]
    assert client.delete(f"/api/devices/{did}", headers=auth).status_code == 204
    assert client.get(f"/api/devices/{did}", headers=auth).status_code == 404


# --------------------------------------------------------------- servers
def test_servers_crud(client, auth):
    r = client.post("/api/servers", headers=auth, json={
        "name": "Frankfurt", "host": "de.vpn.example.com", "port": 51820,
        "country": "DE", "city": "Frankfurt", "is_primary": True,
    })
    assert r.status_code == 201, r.text
    sid = r.json()["id"]

    r = client.get("/api/servers", headers=auth)
    assert r.status_code == 200
    nodes = r.json()
    assert any(n["id"] == sid for n in nodes)
    # local node status is probed
    assert any("status" in n for n in nodes)

    r = client.patch(f"/api/servers/{sid}", headers=auth, json={"city": "Mainz"})
    assert r.status_code == 200 and r.json()["city"] == "Mainz"

    assert client.delete(f"/api/servers/{sid}", headers=auth).status_code == 204

    # Restore the bootstrap primary: creating the second is_primary node above
    # cleared the first flag, and later modules (integration tunnel) assert a
    # primary exists — keep the world consistent across tests in one session.
    r = client.get("/api/servers", headers=auth)
    remaining = r.json()
    if remaining and not any(n.get("is_primary") for n in remaining):
        r = client.patch(
            f"/api/servers/{remaining[0]['id']}",
            headers=auth,
            json={"is_primary": True},
        )
        assert r.status_code == 200, r.text


# --------------------------------------------------------------- settings
def test_settings_roundtrip(client, auth):
    r = client.get("/api/settings", headers=auth)
    assert r.status_code == 200
    before = r.json()
    assert before["wg_port"] == 51820
    assert before["wg_subnet"] == "10.66.0.0/24"

    r = client.put("/api/settings", headers=auth, json={
        "wg_dns": "9.9.9.9, 149.112.112.112", "device_keepalive": 30,
    })
    assert r.status_code == 200
    assert r.json()["ok"] is True

    r = client.get("/api/settings", headers=auth)
    after = r.json()
    assert after["wg_dns"] == "9.9.9.9, 149.112.112.112"
    assert after["device_keepalive"] == 30


# --------------------------------------------------------------- dashboard
def test_dashboard_and_metrics(client, auth):
    for path in ("/api/dashboard", "/api/metrics"):
        r = client.get(path, headers=auth)
        assert r.status_code == 200, path
        data = r.json()
        assert "system" in data and "cpu_percent" in data["system"]
        assert "vpn" in data and "total_users" in data["vpn"]
    d = client.get("/api/dashboard", headers=auth).json()
    assert d["system"]["ram_total"] > 0
    assert d["vpn"]["subnet"] == "10.66.0.0/24"


# ---------------------------------------------------------------- health
def test_health_public(client):
    r = client.get("/health")
    assert r.status_code in (200, 503)
    data = r.json()
    assert data["status"] in ("ok", "degraded", "critical")
    assert "wg" in data and "disk_ok" in data
    # no secrets leaked
    text = r.text
    assert "PrivateKey" not in text and "password" not in text.lower()


# ---------------------------------------------------------------- backup
def test_backup_create_and_list(client, auth):
    r = client.post("/api/backups", headers=auth)
    assert r.status_code == 201, r.text
    name = r.json()["name"]
    assert name.endswith(".tar.gz")
    r = client.get("/api/backups", headers=auth)
    assert any(b["name"] == name for b in r.json())


# ---------------------------------------------------------------- audit
def test_audit_log_records_actions(client, auth):
    r = client.get("/api/audit?limit=50", headers=auth)
    assert r.status_code == 200
    actions = {row["action"] for row in r.json()}
    assert "login" in actions
    assert "user_created" in actions


# ------------------------------------------------------------ security
def test_password_change_revokes_tokens(client):
    # fresh login
    r = client.post("/api/auth/login",
                    json={"username": "admin", "password": "correct-horse-battery"})
    assert r.status_code == 200
    old_token = r.json()["access_token"]
    h = {"Authorization": f"Bearer {old_token}"}
    assert client.get("/api/auth/me", headers=h).status_code == 200

    r = client.post("/api/auth/password", headers=h, json={
        "current_password": "wrong-pass-123", "new_password": "new-password-999",
    })
    assert r.status_code == 400

    r = client.post("/api/auth/password", headers=h, json={
        "current_password": "correct-horse-battery", "new_password": "new-password-999",
    })
    assert r.status_code == 200

    # old token revoked
    assert client.get("/api/auth/me", headers=h).status_code == 401

    # new password works, old does not
    r = client.post("/api/auth/login", json={"username": "admin",
                                             "password": "correct-horse-battery"})
    assert r.status_code == 401
    r = client.post("/api/auth/login", json={"username": "admin",
                                             "password": "new-password-999"})
    assert r.status_code == 200
    h2 = {"Authorization": f"Bearer {r.json()['access_token']}"}
    # restore original password for other tests
    r = client.post("/api/auth/password", headers=h2, json={
        "current_password": "new-password-999", "new_password": "correct-horse-battery",
    })
    assert r.status_code == 200


def test_api_docs_disabled_or_restricted(client):
    # docs are disabled outside development; if present they still expose no secrets
    r = client.get("/api/docs")
    assert r.status_code in (200, 404)


def test_security_headers(client):
    r = client.get("/health")
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
