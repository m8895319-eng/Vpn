"""Client/server WireGuard config rendering tests."""
from __future__ import annotations

import configparser
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.wireguard import config as wgconf  # noqa: E402
from app.wireguard.keys import generate_keypair  # noqa: E402


def _render_client(**over):
    priv, _ = generate_keypair()
    _, server_pub = generate_keypair()
    kwargs = dict(
        private_key=priv,
        address="10.66.0.5",
        prefix=24,
        dns="1.1.1.1, 9.9.9.9",
        mtu=1420,
        server_public_key=server_pub,
        endpoint="203.0.113.10",
        port=51820,
        allowed_ips="0.0.0.0/0, ::/0",
    )
    kwargs.update(over)
    return wgconf.ClientConfig(**kwargs).render(), priv, server_pub


def test_client_config_valid_ini():
    text, priv, server_pub = _render_client()
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(text)
    assert parser.has_section("Interface")
    assert parser.has_section("Peer")
    assert parser["Interface"]["PrivateKey"] == priv
    assert parser["Interface"]["Address"] == "10.66.0.5/24"
    assert parser["Interface"]["DNS"] == "1.1.1.1, 9.9.9.9"
    assert parser["Peer"]["PublicKey"] == server_pub
    assert parser["Peer"]["Endpoint"] == "203.0.113.10:51820"
    assert parser["Peer"]["AllowedIPs"] == "0.0.0.0/0, ::/0"
    assert int(parser["Peer"]["PersistentKeepalive"]) == 25


def test_client_config_full_tunnel_split_note():
    text, _, _ = _render_client(allowed_ips="0.0.0.0/0, ::/0")
    assert "0.0.0.0/0" in text


def test_server_config_valid_ini():
    priv, _ = generate_keypair()
    srv = wgconf.ServerConfig(
        private_key=priv,
        server_address="10.66.0.1",
        prefix=24,
        port=51820,
        mtu=1420,
        post_up=wgconf.default_post_up("10.66.0.0/24"),
        post_down=wgconf.default_post_down("10.66.0.0/24"),
    ).render()
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(srv)
    assert parser["Interface"]["PrivateKey"] == priv
    assert parser["Interface"]["Address"] == "10.66.0.1/24"
    assert parser["Interface"]["ListenPort"] == "51820"
    assert "MASQUERADE" in parser["Interface"]["PostUp"]
    assert "ip_forward" not in srv  # sysctl handled separately


def test_post_up_rules_include_nat_and_forward():
    up = wgconf.default_post_up("10.66.0.0/24", "eth0")
    assert "-t nat -A POSTROUTING -s 10.66.0.0/24 -o eth0 -j MASQUERADE" in up
    assert "-A FORWARD -i %i -j ACCEPT" in up
    down = wgconf.default_post_down("10.66.0.0/24", "eth0")
    assert "-t nat -D POSTROUTING" in down
