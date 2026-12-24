"""WireGuard interface manager.

All privileged operations go through `ip` / `wg` commands. Privilege escalation
is controlled by WG_USE_SUDO (auto|1|0):
  * auto -> sudo only when the process does not run as root
  * 1    -> always `sudo -n` (passwordless sudo required)
  * 0    -> never escalate (process must be root)
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ..config import settings
from . import config as wgconf
from .keys import generate_private_key, public_from_private

log = logging.getLogger("wireguard")

_WG_BIN = shutil.which("wg") or "wg"
_IP_BIN = shutil.which("ip") or "ip"


class WireGuardError(RuntimeError):
    pass


def _sudo_prefix() -> list[str]:
    mode = settings.WG_USE_SUDO
    if mode == "0" or (mode == "auto" and os.geteuid() == 0):
        return []
    return ["sudo", "-n"]


def run_cmd(args: list[str], *, check: bool = True, timeout: int = 20) -> subprocess.CompletedProcess:
    cmd = _sudo_prefix() + args
    log.debug("exec: %s", " ".join(cmd))
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError as exc:
        raise WireGuardError(f"command not found: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise WireGuardError(f"timeout running: {' '.join(args)}") from exc
    if check and proc.returncode != 0:
        raise WireGuardError(
            f"command failed ({proc.returncode}): {' '.join(args)}: {proc.stderr.strip()}"
        )
    return proc


@dataclass
class PeerInfo:
    public_key: str
    endpoint: str | None
    allowed_ips: str
    last_handshake: int      # unix ts, 0 = never
    rx_bytes: int
    tx_bytes: int
    keepalive: int

    @property
    def last_handshake_dt(self) -> datetime | None:
        if not self.last_handshake:
            return None
        return datetime.fromtimestamp(self.last_handshake, tz=timezone.utc)

    @property
    def is_connected(self) -> bool:
        if not self.last_handshake:
            return False
        # WireGuard handshakes rotate every ~2 minutes; 180s is a safe window
        return (datetime.now(timezone.utc).timestamp() - self.last_handshake) < 180


@dataclass
class InterfaceStatus:
    name: str
    listening_port: int
    private_key: str   # masked by caller
    peers: list[PeerInfo]


class WireGuardManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._server_private_key: str | None = None
        self._server_public_key: str | None = None

    # ------------------------------------------------------------ server keys
    @property
    def server_key_file(self) -> Path:
        return settings.WG_CONFIG_DIR / f"{settings.WG_INTERFACE}.server.key"

    @property
    def server_conf_file(self) -> Path:
        return settings.WG_CONFIG_DIR / f"{settings.WG_INTERFACE}.conf"

    def load_or_create_server_keys(self) -> tuple[str, str]:
        with self._lock:
            if self._server_private_key:
                return self._server_private_key, self._server_public_key  # type: ignore[return-value]
            settings.ensure_dirs()
            if self.server_key_file.exists():
                priv = self.server_key_file.read_text(encoding="utf-8").strip()
            else:
                priv = generate_private_key()
                self.server_key_file.write_text(priv + "\n", encoding="utf-8")
                try:
                    os.chmod(self.server_key_file, 0o600)
                except OSError:
                    pass
            self._server_private_key = priv
            self._server_public_key = public_from_private(priv)
            return priv, self._server_public_key

    def server_public_key(self) -> str:
        _, pub = self.load_or_create_server_keys()
        return pub

    # ------------------------------------------------------------- interface
    def interface_exists(self) -> bool:
        proc = run_cmd([_IP_BIN, "link", "show", settings.WG_INTERFACE], check=False)
        return proc.returncode == 0

    def ensure_interface(self) -> None:
        """Create wg interface, assign address, set MTU/port and bring it up."""
        with self._lock:
            iface = settings.WG_INTERFACE
            if not self.interface_exists():
                run_cmd([_IP_BIN, "link", "add", "dev", iface, "type", "wireguard"])
            server_ip = f"{settings.server_ip()}/{settings.network().prefixlen}"
            run_cmd([_IP_BIN, "addr", "replace", server_ip, "dev", iface])
            run_cmd([_IP_BIN, "link", "set", "dev", iface, "mtu", str(settings.WG_MTU)])
            run_cmd([_IP_BIN, "link", "set", "dev", iface, "up"])
            priv, _ = self.load_or_create_server_keys()
            key_file = settings.WG_CONFIG_DIR / ".tmpkey"
            key_file.write_text(priv + "\n", encoding="utf-8")
            try:
                os.chmod(key_file, 0o600)
                run_cmd([_WG_BIN, "set", iface, "private-key", str(key_file)])
                run_cmd([_WG_BIN, "set", iface, "listen-port", str(settings.WG_PORT)])
            finally:
                key_file.unlink(missing_ok=True)
            # runtime sysctls (best effort — provisioning script does it persistently)
            self._enable_forwarding()
            # NAT so tunnelled traffic can actually leave the box
            try:
                self.ensure_nat()
            except WireGuardError as exc:
                log.warning("NAT setup failed: %s", exc)
            log.info("interface %s is up on %s", iface, server_ip)

    def egress_interface(self) -> str:
        """Default-route interface (eth0/ens3/enp1s0/...), target of MASQUERADE."""
        proc = run_cmd([_IP_BIN, "route", "show", "default"], check=False)
        match = re.search(r"\bdev\s+(\S+)", proc.stdout or "")
        return match.group(1) if match else "eth0"

    def ensure_nat(self) -> list[str]:
        """Install NAT + FORWARD rules so clients can reach the internet.

        Without these the handshake succeeds (the tunnel is "connected") but no
        packet ever leaves the server — the classic "VPN up, nothing loads".
        Idempotent: every rule is checked with ``-C`` before being added.
        """
        iptables = shutil.which("iptables")
        if not iptables:
            log.warning(
                "iptables not found: clients will connect but cannot reach the internet"
            )
            return []
        iface = settings.WG_INTERFACE
        subnet = str(settings.network())
        egress = self.egress_interface()
        wanted = [
            (
                "masquerade",
                ["-t", "nat", "-C", "POSTROUTING", "-s", subnet, "-o", egress, "-j", "MASQUERADE"],
                ["-t", "nat", "-A", "POSTROUTING", "-s", subnet, "-o", egress, "-j", "MASQUERADE"],
            ),
            (
                "forward-in",
                ["-C", "FORWARD", "-i", iface, "-j", "ACCEPT"],
                ["-A", "FORWARD", "-i", iface, "-j", "ACCEPT"],
            ),
            (
                "forward-out",
                ["-C", "FORWARD", "-o", iface, "-m", "state", "--state",
                 "RELATED,ESTABLISHED", "-j", "ACCEPT"],
                ["-A", "FORWARD", "-o", iface, "-m", "state", "--state",
                 "RELATED,ESTABLISHED", "-j", "ACCEPT"],
            ),
            (
                "input",
                ["-C", "INPUT", "-i", iface, "-j", "ACCEPT"],
                ["-A", "INPUT", "-i", iface, "-j", "ACCEPT"],
            ),
        ]
        applied: list[str] = []
        for name, check_args, add_args in wanted:
            try:
                if run_cmd([iptables, *check_args], check=False).returncode != 0:
                    run_cmd([iptables, *add_args], check=False)
                    applied.append(name)
            except WireGuardError as exc:  # never block bring-up on one rule
                log.warning("could not apply NAT rule %s: %s", name, exc)
        if applied:
            log.info("NAT enabled on %s (%s) for %s", egress, ", ".join(applied), subnet)
        return applied

    def _enable_forwarding(self) -> None:
        for key in ("net.ipv4.ip_forward", "net.ipv4.conf.all.forwarding"):
            run_cmd(["sysctl", "-w", f"{key}=1"], check=False)

    def down(self) -> None:
        if self.interface_exists():
            run_cmd([_IP_BIN, "link", "set", "dev", settings.WG_INTERFACE, "down"], check=False)

    # ----------------------------------------------------------------- peers
    def set_peer(self, public_key: str, allowed_ip: str) -> None:
        with self._lock:
            run_cmd([
                _WG_BIN, "set", settings.WG_INTERFACE,
                "peer", public_key,
                "allowed-ips", f"{allowed_ip}/32",
            ])

    def remove_peer(self, public_key: str) -> None:
        with self._lock:
            run_cmd([
                _WG_BIN, "set", settings.WG_INTERFACE,
                "peer", public_key, "remove",
            ], check=False)  # peer may already be gone

    def sync_peers(self, peers: list[tuple[str, str]]) -> None:
        """Ensure interface contains exactly `peers` [(pubkey, ip), ...]."""
        with self._lock:
            wanted = dict(peers)
            current = {p.public_key: p.allowed_ips for p in self.show_dump().peers}
            for pub, ips in wanted.items():
                if current.get(pub) != f"{ips}/32":
                    self.set_peer(pub, ips)
            for pub in list(current):
                if pub not in wanted:
                    self.remove_peer(pub)

    # ------------------------------------------------------------- status
    def show_dump(self) -> InterfaceStatus:
        """Parse `wg show <iface> dump`.

        Device line : private-key \t public-key \t listen-port \t fwmark
        Peer line   : public-key \t preshared-key \t endpoint \t allowed-ips
                      \t last-handshake \t rx \t tx \t keepalive
        (A leading interface-name column appears only for `wg show all dump`.)
        """
        proc = run_cmd([_WG_BIN, "show", settings.WG_INTERFACE, "dump"], check=False)
        if proc.returncode != 0:
            return InterfaceStatus(settings.WG_INTERFACE, 0, "", [])
        lines = [l for l in proc.stdout.splitlines() if l.strip()]
        if not lines:
            return InterfaceStatus(settings.WG_INTERFACE, 0, "", [])

        def _shift(fields: list[str]) -> list[str]:
            # drop a leading interface-name column if present
            if len(fields) in (5, 9) and not _looks_like_key(fields[0]):
                return fields[1:]
            return fields

        def _looks_like_key(value: str) -> bool:
            import base64 as _b64
            try:
                return len(_b64.b64decode(value, validate=True)) == 32
            except Exception:
                return False

        def _int(value: str) -> int:
            try:
                return int(value)
            except ValueError:
                return 0

        head = _shift(lines[0].split("\t"))
        priv = head[0] if head else ""
        port = _int(head[2]) if len(head) >= 3 and head[2].isdigit() else (
            _int(head[1]) if len(head) >= 2 and head[1].isdigit() else 0
        )
        peers: list[PeerInfo] = []
        for line in lines[1:]:
            f = _shift(line.split("\t"))
            if len(f) < 8:
                continue
            endpoint = f[2] if f[2] not in ("(none)", "") else None
            peers.append(
                PeerInfo(
                    public_key=f[0],
                    endpoint=endpoint,
                    allowed_ips=f[3],
                    last_handshake=_int(f[4]),
                    rx_bytes=_int(f[5]),
                    tx_bytes=_int(f[6]),
                    keepalive=0 if f[7] == "off" else _int(f[7]),
                )
            )
        masked = "****" if priv and priv != "(none)" else ""
        return InterfaceStatus(settings.WG_INTERFACE, port, masked, peers)

    def is_up(self) -> bool:
        if not self.interface_exists():
            return False
        st = self.show_dump()
        return st.listening_port > 0

    def nat_enabled(self) -> bool:
        """True when the MASQUERADE rule for the VPN subnet is present."""
        iptables = shutil.which("iptables")
        if not iptables:
            return False
        args = [
            iptables, "-t", "nat", "-C", "POSTROUTING",
            "-s", str(settings.network()), "-o", self.egress_interface(),
            "-j", "MASQUERADE",
        ]
        try:
            return run_cmd(args, check=False).returncode == 0
        except WireGuardError:
            return False

    def health(self) -> dict:
        up = self.is_up()
        st = self.show_dump()
        return {
            "interface": settings.WG_INTERFACE,
            "up": up,
            "listen_port": st.listening_port,
            "peer_count": len(st.peers),
            "connected_peers": sum(1 for p in st.peers if p.is_connected),
            "nat": self.nat_enabled(),
            "egress": self.egress_interface(),
        }


wg_manager = WireGuardManager()
