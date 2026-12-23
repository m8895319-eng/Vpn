"""Render the Xray server configuration (VLESS + REALITY inbound)."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RealityServer:
    """Everything needed to render the inbound JSON."""

    port: int
    private_key: str          # url-safe base64 X25519 private key
    short_id: str             # hex, even length
    sni: str                  # camouflage host (serverNames[0])
    client_ids: list[str] = field(default_factory=list)

    @property
    def dest(self) -> str:
        """REALITY fallback destination — a real TLS site to mimic."""
        return f"{self.sni}:443"


def render_server_config(rc: RealityServer) -> dict:
    """Full ``config.json`` for xray: one REALITY inbound + direct outbound."""
    return {
        "log": {"loglevel": "warning"},
        "inbounds": [
            {
                "listen": "0.0.0.0",
                "port": rc.port,
                "protocol": "vless",
                "settings": {
                    "clients": [
                        {"id": client_id, "flow": "xtls-rprx-vision"}
                        for client_id in rc.client_ids
                    ],
                    "decryption": "none",
                },
                "streamSettings": {
                    "network": "tcp",
                    "security": "reality",
                    "realitySettings": {
                        "show": False,
                        "dest": rc.dest,
                        "xver": 0,
                        "serverNames": [rc.sni],
                        "privateKey": rc.private_key,
                        "shortIds": [rc.short_id],
                    },
                },
            }
        ],
        "outbounds": [{"protocol": "freedom", "tag": "direct"}],
    }
