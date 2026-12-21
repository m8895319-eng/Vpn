"""Render WireGuard server/client configuration files."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from ipaddress import IPv4Address

CLIENT_CONF_TEMPLATE = """\
[Interface]
# {comment}
PrivateKey = {private_key}
Address = {address}/{prefix}
DNS = {dns}
MTU = {mtu}

[Peer]
PublicKey = {server_public_key}
Endpoint = {endpoint}:{port}
AllowedIPs = {allowed_ips}
PersistentKeepalive = {keepalive}
"""

SERVER_CONF_TEMPLATE = """\
# WireGuard server configuration — managed by WireGate VPN. Do not edit manually.
[Interface]
PrivateKey = {private_key}
Address = {server_address}/{prefix}
ListenPort = {port}
MTU = {mtu}
# Enable IP forwarding + NAT are handled by scripts/sysctl & iptables rules.
PostUp = {post_up}
PostDown = {post_down}
"""


@dataclass
class ClientConfig:
    private_key: str
    address: str
    prefix: int
    dns: str
    mtu: int
    server_public_key: str
    endpoint: str
    port: int
    allowed_ips: str
    keepalive: int = 25
    comment: str = "WireGate VPN client"

    def render(self) -> str:
        return CLIENT_CONF_TEMPLATE.format(
            comment=self.comment,
            private_key=self.private_key,
            address=self.address,
            prefix=self.prefix,
            dns=self.dns,
            mtu=self.mtu,
            server_public_key=self.server_public_key,
            endpoint=self.endpoint,
            port=self.port,
            allowed_ips=self.allowed_ips,
            keepalive=self.keepalive,
        )


@dataclass
class ServerConfig:
    private_key: str
    server_address: str
    prefix: int
    port: int
    mtu: int
    post_up: str
    post_down: str

    def render(self) -> str:
        return SERVER_CONF_TEMPLATE.format(
            private_key=self.private_key,
            server_address=self.server_address,
            prefix=self.prefix,
            port=self.port,
            mtu=self.mtu,
            post_up=self.post_up,
            post_down=self.post_down,
        )


def default_post_up(subnet: str, egress_iface: str = "eth0") -> str:
    """NAT + forwarding rules for the VPN subnet."""
    return (
        f"iptables -t nat -A POSTROUTING -s {subnet} -o {egress_iface} -j MASQUERADE; "
        f"iptables -A INPUT -i %i -j ACCEPT; "
        f"iptables -A FORWARD -i %i -j ACCEPT; "
        f"iptables -A FORWARD -o %i -m state --state RELATED,ESTABLISHED -j ACCEPT"
    )


def default_post_down(subnet: str, egress_iface: str = "eth0") -> str:
    return (
        f"iptables -t nat -D POSTROUTING -s {subnet} -o {egress_iface} -j MASQUERADE; "
        f"iptables -D INPUT -i %i -j ACCEPT; "
        f"iptables -D FORWARD -i %i -j ACCEPT; "
        f"iptables -D FORWARD -o %i -m state --state RELATED,ESTABLISHED -j ACCEPT"
    )


def config_generation_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
