"""REAL WireGuard tunnel integration test.

Requires: root/sudo (passwordless), WireGuard kernel support, iptables.
Run with:  RUN_WG_TESTS=1 .venv/bin/python -m pytest tests/test_integration_tunnel.py -v

Topology exercised:

    [pytest process]
         |  REST API (TestClient)
         v
    backend  ── manages ──>  wg0 (10.66.0.1/24, root netns)
                              │  encrypted tunnel
    netns "wgtest":  wg1 (client, 10.66.0.X/24) ── NAT masquerade ──> eth0
"""
from __future__ import annotations

import configparser
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("RUN_WG_TESTS") != "1",
        reason="set RUN_WG_TESTS=1 to run real-tunnel tests (needs sudo + kernel WG)",
    ),
]

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

NETNS = "wgtest"
CLIENT_IFACE = "wg1"


# ------------------------------------------------------------------ helpers
def sh(args: list[str], *, check: bool = True, timeout: int = 30) -> subprocess.CompletedProcess:
    cmd = (["sudo", "-n"] if os.geteuid() != 0 else []) + args
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and proc.returncode != 0:
        raise AssertionError(
            f"command failed: {' '.join(cmd)}\nstdout={proc.stdout}\n{proc.stderr}"
        )
    return proc


def ns_sh(args: list[str], **kw) -> subprocess.CompletedProcess:
    return sh(["ip", "netns", "exec", NETNS] + args, **kw)


def wg_bin() -> str:
    return shutil.which("wg") or "/usr/local/bin/wg"


def dns_query_script() -> str:
    """Python snippet executed INSIDE the client netns: real DNS A-query via UDP."""
    return r"""
import socket, struct, os, sys
server, name = sys.argv[1], sys.argv[2]
tid = int.from_bytes(os.urandom(2), "big")
header = struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0)
q = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\x00"
q += struct.pack(">HH", 1, 1)
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(6)
s.sendto(header + q, (server, 53))
data, _ = s.recvfrom(512)
ancount = struct.unpack(">H", data[6:8])[0]
print("DNS_ANSWER", ancount)
sys.exit(0 if ancount > 0 else 2)
"""


@pytest.fixture(scope="module")
def tunnel_env(client):
    """Bring up the server, NAT and the client netns; create a device via API."""
    from app.config import settings
    from app.wireguard.manager import wg_manager

    r = client.post("/api/auth/login",
                    json={"username": "admin", "password": "correct-horse-battery"})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]

    if shutil.which("wg") is None or shutil.which("ip") is None:
        pytest.skip("wireguard-tools / iproute2 not installed")
    if subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode != 0:
        pytest.skip("passwordless sudo unavailable")

    # unit tests run unprivileged: allow escalation for this module
    settings.WG_USE_SUDO = "1"
    try:
        wg_manager.ensure_interface()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"cannot create wireguard interface: {exc}")

    egress = "eth0"
    default = sh(["ip", "route", "show", "default"], check=False).stdout
    m = re.search(r"dev\s+(\S+)", default)
    if m:
        egress = m.group(1)

    # forwarding + NAT (idempotent)
    sh(["sysctl", "-w", "net.ipv4.ip_forward=1"], check=False)
    subnet = str(settings.network())
    if sh(["iptables", "-t", "nat", "-C", "POSTROUTING",
           "-s", subnet, "-o", egress, "-j", "MASQUERADE"], check=False).returncode != 0:
        sh(["iptables", "-t", "nat", "-A", "POSTROUTING",
            "-s", subnet, "-o", egress, "-j", "MASQUERADE"])
    if sh(["iptables", "-C", "FORWARD", "-i", settings.WG_INTERFACE, "-j", "ACCEPT"],
          check=False).returncode != 0:
        sh(["iptables", "-A", "FORWARD", "-i", settings.WG_INTERFACE, "-j", "ACCEPT"])
    if sh(["iptables", "-C", "FORWARD", "-o", settings.WG_INTERFACE,
           "-m", "state", "--state", "RELATED,ESTABLISHED", "-j", "ACCEPT"],
          check=False).returncode != 0:
        sh(["iptables", "-A", "FORWARD", "-o", settings.WG_INTERFACE,
            "-m", "state", "--state", "RELATED,ESTABLISHED", "-j", "ACCEPT"])

    auth = {"Authorization": f"Bearer {token}"}

    # DNS resolver reachable under this sandbox's egress policy
    client.put("/api/settings", headers=auth, json={"wg_dns": "8.8.8.8"})

    # endpoint must be reachable from inside the client netns: use the real eth0 IP
    addr = sh(["ip", "-4", "-o", "addr", "show", "dev", egress], check=False).stdout
    m_ip = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", addr)
    assert m_ip, f"cannot determine egress IP: {addr}"
    from app.config import settings as _s
    r = client.get("/api/servers", headers=auth)
    assert r.status_code == 200
    primary = next((n for n in r.json() if n["is_primary"]), None)
    assert primary, "bootstrap must create a primary server node"
    r = client.patch(f"/api/servers/{primary['id']}", headers=auth,
                     json={"host": m_ip.group(1)})
    assert r.status_code == 200, r.text

    # create user + device through the real API
    r = client.post("/api/users", headers=auth, json={
        "name": "Tunnel Test", "device_limit": 2, "device_name": "pytest-client",
        "platform": "linux",
    })
    assert r.status_code == 201, r.text
    user = r.json()
    device = user["devices"][0]

    # download the exact same .conf file a real user would download
    r = client.get(f"/api/devices/{device['id']}/config", headers=auth)
    assert r.status_code == 200, r.text
    conf_text = r.text

    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(conf_text)
    client_priv = parser["Interface"]["PrivateKey"]
    dns = parser["Interface"]["DNS"]
    server_pub = parser["Peer"]["PublicKey"]
    endpoint = parser["Peer"]["Endpoint"]
    allowed = parser["Peer"]["AllowedIPs"]
    assigned_ip = device["assigned_ip"]

    # --- client side: dedicated netns + wg1 configured from the .conf ---
    # The endpoint must be reachable OUTSIDE the tunnel (as on a real network),
    # so the netns gets a veth link to the host and a /32 route to the endpoint.
    eth0_ip = m_ip.group(1)
    sh(["ip", "netns", "del", NETNS], check=False)
    sh(["ip", "link", "del", "veth-host"], check=False)
    sh(["ip", "netns", "add", NETNS])
    sh(["ip", "link", "add", "veth-host", "type", "veth", "peer", "name", "veth-ns"])
    sh(["ip", "link", "set", "veth-ns", "netns", NETNS])
    sh(["ip", "addr", "add", "192.168.254.1/30", "dev", "veth-host"])
    sh(["ip", "link", "set", "veth-host", "up"])
    ns_sh(["ip", "addr", "add", "192.168.254.2/30", "dev", "veth-ns"])
    ns_sh(["ip", "link", "set", "veth-ns", "up"])
    ns_sh(["ip", "link", "set", "lo", "up"])
    ns_sh(["ip", "route", "add", f"{eth0_ip}/32", "via", "192.168.254.1"])

    ns_sh(["ip", "link", "add", "dev", CLIENT_IFACE, "type", "wireguard"])

    wg_conf = (
        "[Interface]\n"
        f"PrivateKey = {client_priv}\n"
        "\n[Peer]\n"
        f"PublicKey = {server_pub}\n"
        f"Endpoint = {endpoint}\n"
        f"AllowedIPs = {allowed}\n"
        "PersistentKeepalive = 25\n"
    )
    conf_path = Path("/tmp") / f"{NETNS}-client.conf"
    conf_path.write_text(wg_conf, encoding="utf-8")
    os.chmod(conf_path, 0o600)
    ns_sh([wg_bin(), "setconf", CLIENT_IFACE, str(conf_path)])
    ns_sh(["ip", "addr", "add", f"{assigned_ip}/24", "dev", CLIENT_IFACE])
    ns_sh(["ip", "link", "set", "dev", CLIENT_IFACE, "up"])
    ns_sh(["ip", "route", "add", "default", "dev", CLIENT_IFACE])

    yield {
        "auth": auth,
        "user": user,
        "device": device,
        "assigned_ip": assigned_ip,
        "server_pub": server_pub,
        "dns": dns,
        "conf_text": conf_text,
        "egress": egress,
        "subnet": subnet,
        "settings": settings,
        "server_ip": str(settings.server_ip()),
    }

    # --- teardown ---
    sh(["ip", "netns", "del", NETNS], check=False)
    sh(["ip", "link", "del", "veth-host"], check=False)
    conf_path.unlink(missing_ok=True)
    settings.WG_USE_SUDO = "0"


def _server_peers() -> set[str]:
    from app.config import settings
    out = sh(["wg", "show", settings.WG_INTERFACE, "peers"], check=False).stdout
    return {line.strip() for line in out.splitlines() if line.strip()}


# ------------------------------------------------------------------- tests
def test_01_server_interface_up_and_peer_pushed(tunnel_env):
    from app.wireguard.manager import wg_manager
    health = wg_manager.health()
    assert health["up"] is True
    assert health["listen_port"] > 0
    assert tunnel_env["device"]["public_key"] in _server_peers(), \
        "device peer must be pushed to the interface on creation"


def test_02_tunnel_icmp_connectivity(tunnel_env):
    """Ping the VPN server through the encrypted tunnel from the client netns."""
    r = ns_sh(["ping", "-c", "3", "-W", "2", tunnel_env["server_ip"]], check=False)
    assert r.returncode == 0, f"ping through tunnel failed:\n{r.stdout}\n{r.stderr}"
    assert " 0% packet loss" in r.stdout


def test_03_handshake_recorded_on_server(tunnel_env):
    pub = tunnel_env["device"]["public_key"]
    out = sh(["wg", "show", tunnel_env["settings"].WG_INTERFACE,
              "latest-handshakes"], check=False).stdout
    ts = None
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == pub:
            ts = int(parts[1])
    assert ts and ts > 0, "server recorded no handshake for the peer"


def test_04_full_tunnel_nat_traffic(tunnel_env):
    """TCP+TLS traffic from the client netns reaches the Internet via NAT masquerade."""
    ip = socket.gethostbyname("pypi.org")
    script = (
        "import socket, ssl, sys\n"
        "ip = sys.argv[1]\n"
        "ctx = ssl.create_default_context()\n"
        "raw = socket.create_connection((ip, 443), timeout=10)\n"
        "s = ctx.wrap_socket(raw, server_hostname='pypi.org')\n"
        "s.sendall(b'GET / HTTP/1.0\\r\\nHost: pypi.org\\r\\n\\r\\n')\n"
        "d = s.recv(64)\n"
        "print('OK' if d.startswith(b'HTTP') else 'BAD', d[:30])\n"
    )
    r = ns_sh(["python3", "-c", script, ip], check=False, timeout=60)
    assert "OK" in r.stdout, f"full-tunnel TCP+TLS failed:\n{r.stdout}\n{r.stderr}"


def test_05_dns_resolves_through_tunnel(tunnel_env):
    """DNS queries from the client netns traverse the tunnel (no leak path)."""
    # routing proof: packets to the resolver leave via the tunnel device
    r = ns_sh(["ip", "route", "get", "8.8.8.8"], check=False)
    assert f"dev {CLIENT_IFACE}" in r.stdout, f"DNS route escapes tunnel: {r.stdout}"
    # functional proof: real DNS answer obtained through the tunnel
    r = ns_sh(["python3", "-c", dns_query_script(), "8.8.8.8", "example.com"],
              check=False, timeout=20)
    assert "DNS_ANSWER" in r.stdout and "DNS_ANSWER 0" not in r.stdout, \
        f"DNS query through tunnel failed:\n{r.stdout}\n{r.stderr}"
    # the delivered .conf itself pushes tunnel DNS
    assert "8.8.8.8" in tunnel_env["dns"]


def test_06_block_device_kills_connectivity(client, tunnel_env, token):
    auth = {"Authorization": f"Bearer {token}"}
    did = tunnel_env["device"]["id"]
    pub = tunnel_env["device"]["public_key"]

    r = client.post(f"/api/devices/{did}/block", headers=auth)
    assert r.status_code == 200
    time.sleep(0.3)
    assert pub not in _server_peers(), "blocked peer must be removed from interface"

    r = ns_sh(["ping", "-c", "2", "-W", "2", tunnel_env["server_ip"]], check=False)
    assert r.returncode != 0, "blocked device must NOT reach the tunnel"

    # unblock restores the peer
    r = client.post(f"/api/devices/{did}/unblock", headers=auth)
    assert r.status_code == 200
    deadline = time.time() + 5
    while time.time() < deadline and pub not in _server_peers():
        time.sleep(0.2)
    assert pub in _server_peers(), "unblocked peer must be re-added"

    # WireGuard clients re-handshake on reconnect (or within the rekey window);
    # bounce the client interface as a user's device would after waking up.
    ns_sh(["ip", "link", "set", "dev", CLIENT_IFACE, "down"])
    ns_sh(["ip", "link", "set", "dev", CLIENT_IFACE, "up"])
    ok = False
    deadline = time.time() + 15
    while time.time() < deadline:
        r = ns_sh(["ping", "-c", "1", "-W", "2", tunnel_env["server_ip"]], check=False)
        if r.returncode == 0:
            ok = True
            break
        time.sleep(1)
    assert ok, "connectivity must return after unblock + client reconnect"


def test_07_delete_user_removes_peer(client, tunnel_env, token):
    auth = {"Authorization": f"Bearer {token}"}
    uid = tunnel_env["user"]["id"]
    pub = tunnel_env["device"]["public_key"]
    assert client.delete(f"/api/users/{uid}", headers=auth).status_code == 204
    time.sleep(0.3)
    assert pub not in _server_peers(), "peer must be removed when user is deleted"
    r = ns_sh(["ping", "-c", "2", "-W", "2", tunnel_env["server_ip"]], check=False)
    assert r.returncode != 0, "deleted user must not be able to connect"


def test_08_sync_recovers_lost_peers(client, tunnel_env, token):
    """Simulates peer loss after reboot: /api/system/sync re-adds active peers."""
    auth = {"Authorization": f"Bearer {token}"}
    r = client.post("/api/users", headers=auth, json={
        "name": "Recovery", "device_limit": 1, "device_name": "dev-recovery",
    })
    assert r.status_code == 201
    user = r.json()
    pub = user["devices"][0]["public_key"]

    # wipe every peer from the interface (simulated reboot / interface rebuild)
    for peer in list(_server_peers()):
        sh(["wg", "set", tunnel_env["settings"].WG_INTERFACE, "peer", peer, "remove"],
           check=False)

    r = client.post("/api/system/sync", headers=auth)
    assert r.status_code == 200
    deadline = time.time() + 5
    while time.time() < deadline and pub not in _server_peers():
        time.sleep(0.2)
    assert pub in _server_peers(), "sync must restore active peers after interface loss"

    client.delete(f"/api/users/{user['id']}", headers=auth)
