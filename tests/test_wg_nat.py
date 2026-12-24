"""NAT/forwarding provisioning tests for the WireGuard interface manager.

The classic failure mode this guards against: the tunnel handshakes fine
("connected") but no packet can leave the server because nothing masquerades
the 10.66.0.0/24 subnet — the client sees "VPN is up, nothing loads".
"""
from __future__ import annotations

import sys
from pathlib import Path

import os

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.wireguard import manager as wgm  # noqa: E402


class FakeProc:
    def __init__(self, returncode: int = 0, stdout: str = ""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = ""


@pytest.fixture()
def recorded(monkeypatch):
    """Record every command; make `-C` checks fail so rules get added."""
    calls: list[list[str]] = []
    egress = {"value": "ens3"}

    def fake_run_cmd(args, *, check=True, timeout=20):
        calls.append([str(a) for a in args])
        binary = os.path.basename(str(args[0]))
        if binary == "ip" and "route" in args:
            return FakeProc(0, f"default via 191.101.175.1 dev {egress['value']} proto static")
        if binary == "iptables" and "-C" in args:
            return FakeProc(1)  # rule absent -> manager must add it
        return FakeProc(0)

    monkeypatch.setattr(wgm, "run_cmd", fake_run_cmd)
    monkeypatch.setattr(wgm.shutil, "which", lambda name: f"/sbin/{name}")
    return calls, egress


def test_ensure_nat_adds_masquerade_and_forward_rules(recorded):
    calls, _ = recorded
    applied = wgm.wg_manager.ensure_nat()

    assert set(applied) == {"masquerade", "forward-in", "forward-out", "input"}

    added = [
        " ".join(c[1:]) for c in calls
        if os.path.basename(c[0]) == "iptables" and "-A" in c
    ]
    joined = " | ".join(added)
    assert "nat -A POSTROUTING -s 10.66.0.0/24 -o ens3 -j MASQUERADE" in joined
    assert "-A FORWARD -i wg0 -j ACCEPT" in joined
    assert "-A FORWARD -o wg0 -m state --state RELATED,ESTABLISHED -j ACCEPT" in joined
    assert "-A INPUT -i wg0 -j ACCEPT" in joined


def test_ensure_nat_is_idempotent_when_rules_exist(monkeypatch):
    def fake_run_cmd(args, *, check=True, timeout=20):
        if os.path.basename(str(args[0])) == "ip":
            return FakeProc(0, "default via 10.0.0.1 dev eth0")
        return FakeProc(0)  # `-C` succeeds -> already present

    monkeypatch.setattr(wgm, "run_cmd", fake_run_cmd)
    monkeypatch.setattr(wgm.shutil, "which", lambda name: f"/sbin/{name}")

    assert wgm.wg_manager.ensure_nat() == []


def test_egress_interface_follows_default_route(recorded):
    _, egress = recorded
    assert wgm.wg_manager.egress_interface() == "ens3"
    egress["value"] = "enp1s0"
    assert wgm.wg_manager.egress_interface() == "enp1s0"
