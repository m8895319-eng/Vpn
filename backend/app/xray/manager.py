"""Write / validate / apply the Xray configuration (best-effort).

Privilege escalation mirrors the WireGuard manager (XRAY_USE_SUDO =
auto|1|0). Everything degrades gracefully: on machines without xray the
config file is still written when possible, and the service is only
restarted when its systemd unit is already active.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import threading
from pathlib import Path

from ..config import settings

log = logging.getLogger("xray")


class XrayError(RuntimeError):
    pass


def _sudo_prefix() -> list[str]:
    mode = settings.XRAY_USE_SUDO
    if mode == "0" or (mode == "auto" and os.geteuid() == 0):
        return []
    return ["sudo", "-n"]


def _run(args: list[str], *, check: bool = True, timeout: int = 20) -> subprocess.CompletedProcess:
    cmd = _sudo_prefix() + args
    log.debug("exec: %s", " ".join(cmd))
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        raise XrayError(f"command not found: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise XrayError(f"timeout running: {' '.join(args)}") from exc
    if check and proc.returncode != 0:
        raise XrayError(
            f"command failed ({proc.returncode}): {' '.join(args)}: {proc.stderr.strip()}"
        )
    return proc


class XrayManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()

    @property
    def config_path(self) -> Path:
        return settings.XRAY_CONFIG_PATH

    def is_installed(self) -> bool:
        return shutil.which(settings.XRAY_BIN) is not None

    def push_config(self, config: dict) -> None:
        """Atomically write config.json, test it, restart xray if it runs."""
        with self._lock:
            path = self.config_path
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(path.name + ".tmp")
                # A leftover *directory* may squat the temp name (seen on
                # installs where other tooling touched the xray config dir);
                # that used to make every push fail with EISDIR.
                if tmp.is_dir() and not tmp.is_symlink():
                    shutil.rmtree(tmp)
                tmp.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
                os.replace(tmp, path)
            except OSError as exc:
                raise XrayError(f"cannot write {path}: {exc}") from exc

            xray_bin = shutil.which(settings.XRAY_BIN)
            if xray_bin:
                proc = _run([xray_bin, "run", "-test", "-c", str(path)], check=False)
                if proc.returncode != 0:
                    raise XrayError(
                        f"xray config test failed: {(proc.stderr or proc.stdout).strip()[:400]}"
                    )

            # Restart only when the unit is already running (production).
            # Fresh installs get the config on the panel's next start; dev
            # boxes without systemd/xray simply skip this step.
            if shutil.which("systemctl"):
                active = _run(
                    ["systemctl", "is-active", "--quiet", "xray"], check=False
                )
                if active.returncode == 0:
                    _run(["systemctl", "restart", "xray"])


xray_manager = XrayManager()
