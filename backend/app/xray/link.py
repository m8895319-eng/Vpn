"""Build ``vless://`` share links and plain-text subscriptions for Happ."""
from __future__ import annotations

from urllib.parse import quote


def build_vless_link(
    *,
    client_id: str,
    host: str,
    port: int,
    public_key: str,
    short_id: str,
    sni: str,
    name: str = "WireGate VPN",
    fingerprint: str = "chrome",
) -> str:
    """One VLESS+REALITY link, importable by Happ / v2rayN / sing-box."""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"  # bare IPv6 literal
    params = [
        ("encryption", "none"),
        ("flow", "xtls-rprx-vision"),
        ("security", "reality"),
        ("sni", sni),
        ("fp", fingerprint),
        ("pbk", public_key),
        ("sid", short_id),
        ("type", "tcp"),
    ]
    query = "&".join(f"{k}={quote(str(v), safe='')}" for k, v in params)
    tag = quote(name or "WireGate VPN", safe="")
    return f"vless://{client_id}@{host}:{port}?{query}#{tag}"


def build_subscription(links: list[str]) -> str:
    """Plain-text subscription: one link per line (Happ / v2rayN format)."""
    if not links:
        return ""
    return "\n".join(links) + "\n"
