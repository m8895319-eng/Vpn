"""Xray (VLESS + REALITY) sidecar for Happ-compatible clients.

WireGuard stays the primary tunnel; this package renders an Xray
REALITY inbound next to it so proxy clients (Happ, v2rayN, sing-box…)
can connect with a ``vless://`` link or a plain-text subscription.
"""
from .config import RealityServer, render_server_config
from .keys import device_uuid, load_reality_secrets, public_from_private
from .link import build_subscription, build_vless_link
from .manager import XrayError, xray_manager

__all__ = [
    "RealityServer",
    "render_server_config",
    "device_uuid",
    "load_reality_secrets",
    "public_from_private",
    "build_subscription",
    "build_vless_link",
    "XrayError",
    "xray_manager",
]
