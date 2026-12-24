"""The server-side self-test script must stay runnable and honest.

``scripts/xray-selftest.sh`` is what the operator runs when "Happ says
connected but nothing loads" — so it has to (a) parse a real rendered config,
(b) derive the REALITY public key that belongs to ``privateKey``, and (c) print
a canonical ``vless://`` link built from the running config. All three are
checked here without needing an Xray binary, a panel, or root.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.xray.config import RealityServer, render_server_config  # noqa: E402
from app.xray.keys import generate_reality_keypair, new_short_id  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "xray-selftest.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None, reason="bash is required to run the self-test"
)


def _render(tmp_path: Path) -> tuple[dict, str, str]:
    private_key, public_key = generate_reality_keypair()
    short_id = new_short_id()
    config = render_server_config(
        RealityServer(
            port=8443,
            private_key=private_key,
            short_id=short_id,
            sni="www.microsoft.com",
            client_ids=["dc77a827-b7a6-5422-a274-d234e9ff142d"],
        )
    )
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return config, public_key, short_id


def _run(tmp_path: Path, config_path: Path, *, panel_url: str = "http://127.0.0.1:1") -> str:
    env = {
        # the interpreter running the tests knows where `cryptography` lives
        "PATH": f"{Path(sys.executable).parent}:/usr/local/bin:/usr/bin:/bin",
        "XRAY_CONFIG_PATH": str(config_path),
        # No xray binary / no systemd in the test sandbox: the early checks are
        # expected to fail, the interesting output still has to be printed.
        "XRAY_BIN": str(tmp_path / "missing-xray"),
        "PANEL_URL": panel_url,
        "PANEL_PASS": "",
        "PUBLIC_ENDPOINT": "",
    }
    proc = subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        cwd=tmp_path,
    )
    return proc.stdout + proc.stderr


def test_selftest_reads_config_and_derives_public_key(tmp_path: Path) -> None:
    _config, public_key, short_id = _render(tmp_path)
    out = _run(tmp_path, tmp_path / "config.json")

    assert "VLESS inbound on 0.0.0.0:8443" in out
    assert "security reality" in out
    assert f"shortId {short_id}" in out
    # The derived pbk must be the mate of the server's privateKey, otherwise
    # every client handshake silently falls back to the camouflage site.
    assert f"publicKey (pbk) = {public_key}" in out


def test_selftest_prints_canonical_link_when_panel_is_unreachable(tmp_path: Path) -> None:
    _config, public_key, short_id = _render(tmp_path)
    out = _run(tmp_path, tmp_path / "config.json")

    assert "Canonical link built from the running config" in out
    assert "vless://dc77a827-b7a6-5422-a274-d234e9ff142d@" in out
    assert f"pbk={public_key}" in out
    assert f"sid={short_id}" in out
    assert "security=reality" in out
    assert "flow=xtls-rprx-vision" in out


def test_selftest_flags_an_empty_placeholder_config(tmp_path: Path) -> None:
    """A fresh install ships ``{"inbounds": []}`` — the script must say so."""
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"inbounds": []}), encoding="utf-8")
    out = _run(tmp_path, path)

    assert "no VLESS inbound" in out
    assert "RESULT: Xray is serving nothing" in out
