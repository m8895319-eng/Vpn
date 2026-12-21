"""Backup & restore of database + WireGuard keys/configs."""
from __future__ import annotations

import logging
import shutil
import sqlite3
import tarfile
from datetime import datetime, timezone
from pathlib import Path

from ..config import settings

log = logging.getLogger("backup")


def create_backup() -> Path | None:
    """Create a timestamped tar.gz with the DB (consistent snapshot) + WG configs.

    Returns the backup path, or None when there is nothing to back up.
    """
    settings.ensure_dirs()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = settings.BACKUP_DIR / f"wiregate-backup-{stamp}.tar.gz"

    tmp_dir = settings.BACKUP_DIR / f".tmp-{stamp}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        # 1) consistent SQLite snapshot
        db_url = settings.DATABASE_URL
        if db_url.startswith("sqlite"):
            db_path = db_url.replace("sqlite:///", "")
            if Path(db_path).exists():
                dest = tmp_dir / "vpn.db"
                src = sqlite3.connect(db_path)
                try:
                    target = sqlite3.connect(dest)
                    with target:
                        src.backup(target)
                    target.close()
                finally:
                    src.close()

        # 2) WireGuard server key + rendered config (private material!)
        if settings.WG_CONFIG_DIR.exists():
            shutil.copytree(
                settings.WG_CONFIG_DIR,
                tmp_dir / "wireguard",
                ignore=shutil.ignore_patterns(".tmpkey"),
            )

        # 3) secret key
        secret = settings.DATA_DIR / "secret_key"
        if secret.exists():
            shutil.copy2(secret, tmp_dir / "secret_key")

        with tarfile.open(out, "w:gz") as tar:
            for item in tmp_dir.iterdir():
                tar.add(item, arcname=item.name)

        try:
            out.chmod(0o600)
        except OSError:
            pass
        return out
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def list_backups() -> list[dict]:
    settings.ensure_dirs()
    items = []
    for f in sorted(settings.BACKUP_DIR.glob("wiregate-backup-*.tar.gz"), reverse=True):
        items.append({"name": f.name, "size": f.stat().st_size, "created": f.stat().st_mtime})
    return items
