"""VLESS+REALITY (Happ) tests: keys, links, server config, API, subscription."""
from __future__ import annotations

import json
import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import pytest  # noqa: E402

from app.xray.config import RealityServer, render_server_config  # noqa: E402
from app.xray.keys import (  # noqa: E402
    device_uuid,
    generate_reality_keypair,
    load_reality_secrets,
    public_from_private,
    unb64url,
)
from app.xray.link import build_subscription, build_vless_link  # noqa: E402


# ------------------------------------------------------------------- keys
def test_reality_keypair_roundtrip():
    priv, pub = generate_reality_keypair()
    assert public_from_private(priv) == pub
    assert len(unb64url(priv)) == 32 and len(unb64url(pub)) == 32
    assert "=" not in priv and "=" not in pub  # url-safe, unpadded


def test_device_uuid_deterministic():
    a = device_uuid("PRIVATEKEY_A")
    assert a == device_uuid("PRIVATEKEY_A")
    assert a != device_uuid("PRIVATEKEY_B")
    uuid.UUID(a)  # valid UUID format


def test_load_reality_secrets_cached():
    s1 = load_reality_secrets()
    s2 = load_reality_secrets()
    assert s1 == s2
    assert public_from_private(s1["private_key"]) == s1["public_key"]
    assert re.fullmatch(r"[0-9a-f]{8}", s1["short_id"])


# ------------------------------------------------------------------- links
def test_vless_link_shape():
    link = build_vless_link(
        client_id="11111111-2222-3333-4444-555555555555",
        host="vpn.example.com",
        port=443,
        public_key="PBK",
        short_id="abcd1234",
        sni="www.microsoft.com",
        name="WireGate — Oleg / Pixel",
    )
    assert link.startswith("vless://11111111-2222-3333-4444-555555555555@")
    assert "@vpn.example.com:443?" in link
    for part in (
        "encryption=none",
        "flow=xtls-rprx-vision",
        "security=reality",
        "sni=www.microsoft.com",
        "fp=chrome",
        "pbk=PBK",
        "sid=abcd1234",
        "type=tcp",
    ):
        assert part in link, part
    tag = link.split("#", 1)[1]
    assert tag  # fragment present
    # non-ASCII name must be percent-encoded
    assert "%" in tag


def test_vless_link_ipv6_brackets():
    link = build_vless_link(
        client_id="id", host="2001:db8::1", port=443,
        public_key="p", short_id="s", sni="sni",
    )
    assert "@[2001:db8::1]:443?" in link


def test_subscription_format():
    assert build_subscription(["vless://a", "vless://b"]) == "vless://a\nvless://b\n"
    assert build_subscription([]) == ""


# ------------------------------------------------------------- server config
def test_render_server_config():
    rc = RealityServer(
        port=443, private_key="PRIV", short_id="deadbeef",
        sni="www.microsoft.com", client_ids=["id-1", "id-2"],
    )
    cfg = render_server_config(rc)
    inbound = cfg["inbounds"][0]
    assert inbound["port"] == 443
    assert inbound["protocol"] == "vless"
    settings_ = inbound["settings"]
    assert settings_["decryption"] == "none"
    rs = inbound["streamSettings"]["realitySettings"]
    assert rs["privateKey"] == "PRIV"
    assert rs["serverNames"] == ["www.microsoft.com"]
    assert rs["dest"] == "www.microsoft.com:443"
    assert rs["shortIds"] == ["deadbeef"]
    clients = settings_["clients"]
    assert [c["id"] for c in clients] == ["id-1", "id-2"]
    assert all(c["flow"] == "xtls-rprx-vision" for c in clients)
    json.loads(json.dumps(cfg))  # JSON-serialisable


# --------------------------------------------------------------------- API
@pytest.fixture()
def happ_device(client):
    r = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "correct-horse-battery"},
    )
    assert r.status_code == 200, r.text
    auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = client.post("/api/users", headers=auth, json={
        "name": "Happ user", "device_limit": 3,
        "device_name": "Phone", "platform": "android",
    })
    assert r.status_code == 201, r.text
    user = r.json()
    yield auth, user
    client.delete(f"/api/users/{user['id']}", headers=auth)


def test_vless_endpoint(client, happ_device):
    auth, user = happ_device
    dev = user["devices"][0]
    r = client.get(f"/api/devices/{dev['id']}/vless", headers=auth)
    assert r.status_code == 200
    link = r.text
    assert link.startswith("vless://")
    assert "vpn.example.com:443?" in link
    assert "security=reality" in link
    client_id = link.split("://", 1)[1].split("@", 1)[0]
    uuid.UUID(client_id)
    # blocked device gets no Happ config either
    assert client.post(
        f"/api/devices/{dev['id']}/block", headers=auth
    ).status_code == 200
    assert client.get(f"/api/devices/{dev['id']}/vless", headers=auth).status_code == 403
    assert client.post(
        f"/api/devices/{dev['id']}/unblock", headers=auth
    ).status_code == 200


def test_vless_qr(client, happ_device):
    auth, user = happ_device
    dev = user["devices"][0]
    r = client.get(f"/api/devices/{dev['id']}/vless-qr", headers=auth)
    assert r.status_code == 200
    data = r.json()
    assert data["png_base64"].startswith("data:image/png;base64,")
    assert data["link"].startswith("vless://")


def test_xray_config_written_for_device(client, happ_device):
    """Creating a device must add its VLESS id to the rendered xray config."""
    from app.config import settings

    auth, user = happ_device
    dev = user["devices"][0]
    link = client.get(f"/api/devices/{dev['id']}/vless", headers=auth).text
    client_id = link.split("://", 1)[1].split("@", 1)[0]

    path = settings.XRAY_CONFIG_PATH
    assert path.exists(), "sync_xray_clients must render the config file"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    ids = [
        c["id"]
        for c in cfg["inbounds"][0]["settings"]["clients"]
    ]
    assert client_id in ids
    rs = cfg["inbounds"][0]["streamSettings"]["realitySettings"]
    assert rs["privateKey"] == load_reality_secrets()["private_key"]


def test_subscription_endpoint(client, happ_device):
    auth, user = happ_device
    settings_ = client.get("/api/settings", headers=auth).json()
    token = settings_["happ_subscription_token"]
    assert token and len(token) > 20

    r = client.get(f"/api/subscription/{token}")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    assert "vless://" in r.text
    assert "vpn.example.com" in r.text
    # one link per line, every line a vless link
    lines = [ln for ln in r.text.splitlines() if ln]
    assert lines and all(ln.startswith("vless://") for ln in lines)

    # wrong token → 404 (no oracle)
    assert client.get("/api/subscription/wrong-token").status_code == 404


def test_push_config_cleans_leftover_tmp_directory(tmp_path, monkeypatch):
    """A leftover <config>.tmp *directory* must not break pushes (EISDIR)."""
    from app.xray import manager as xm

    cfg_dir = tmp_path / "xray"
    cfg_dir.mkdir()
    target = cfg_dir / "config.json"
    target.write_text('{"inbounds": []}\n')
    (cfg_dir / "config.json.tmp").mkdir()  # the squatter

    monkeypatch.setattr(xm.settings, "XRAY_CONFIG_PATH", target, raising=False)
    monkeypatch.setattr(xm.shutil, "which", lambda name: None)  # no xray binary
    monkeypatch.setattr(xm.shutil, "which", lambda name: None if name == "systemctl" else None)

    xm.xray_manager.push_config({"inbounds": [{"port": 8443}]})

    assert '"port": 8443' in target.read_text()
    assert not (cfg_dir / "config.json.tmp").exists()
