"""Command-line utilities: backup / restore / admin password reset / sync.

Usage:
    python -m app.cli backup
    python -m app.cli restore <archive.tar.gz>
    python -m app.cli reset-admin <new-password>
    python -m app.cli sync
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tarfile
from pathlib import Path

from .config import settings
from .database import SessionLocal, init_db
from .models import Admin
from .security import hash_password
from .services.audit import audit
from .services.backup import create_backup, list_backups
from .services.sync import sync_active_peers


def cmd_backup(_args: argparse.Namespace) -> int:
    path = create_backup()
    if not path:
        print("ERROR: backup failed", file=sys.stderr)
        return 1
    print(f"OK {path} ({path.stat().st_size} bytes)")
    return 0


def cmd_list(_args: argparse.Namespace) -> int:
    for item in list_backups():
        print(f"{item['name']}  {item['size']} bytes")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    archive = Path(args.archive)
    if not archive.exists():
        print(f"ERROR: {archive} not found", file=sys.stderr)
        return 1
    if not args.yes:
        print("Refusing to overwrite live data without --yes")
        return 1

    # safety backup of the current state first
    safety = create_backup()
    if safety:
        print(f"pre-restore safety backup: {safety}")

    settings.ensure_dirs()
    with tarfile.open(archive, "r:gz") as tar:
        names = tar.getnames()
        allowed = {"vpn.db", "wireguard", "secret_key"}
        for n in names:
            top = n.split("/")[0]
            if top not in allowed or ".." in n:
                print(f"ERROR: unexpected entry in archive: {n}", file=sys.stderr)
                return 1
        tar.extractall(settings.DATA_DIR, filter="data")

    db_file = settings.DATA_DIR / "vpn.db"
    if db_file.exists() and settings.DATABASE_URL.startswith("sqlite"):
        target = settings.DATABASE_URL.replace("sqlite:///", "")
        shutil.copy2(db_file, target)
        print(f"database restored -> {target}")

    wg = settings.DATA_DIR / "wireguard"
    if wg.exists():
        shutil.copytree(wg, settings.WG_CONFIG_DIR, dirs_exist_ok=True)
        print(f"wireguard configs restored -> {settings.WG_CONFIG_DIR}")

    secret = settings.DATA_DIR / "secret_key"
    if secret.exists():
        shutil.copy2(secret, settings.DATA_DIR / "secret_key")
        print("JWT secret restored (all panel sessions may need to re-login)")

    print("DONE. Restart the service and run: python -m app.cli sync")
    return 0


def cmd_reset_admin(args: argparse.Namespace) -> int:
    init_db()
    db = SessionLocal()
    try:
        admin = db.query(Admin).first()
        if not admin:
            print("ERROR: no admin user", file=sys.stderr)
            return 1
        admin.password_hash = hash_password(args.password)
        admin.token_version += 1
        db.commit()
        audit("admin_password_reset", actor="cli")
        print("OK password reset, existing sessions revoked")
        return 0
    finally:
        db.close()


def cmd_sync(_args: argparse.Namespace) -> int:
    result = sync_active_peers()
    print(result)
    return 0 if result.get("ok") else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wiregate-cli")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("backup", help="create a backup archive").set_defaults(func=cmd_backup)
    sub.add_parser("list-backups", help="list backups").set_defaults(func=cmd_list)

    p = sub.add_parser("restore", help="restore from archive")
    p.add_argument("archive")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(func=cmd_restore)

    p = sub.add_parser("reset-admin", help="set a new admin password")
    p.add_argument("password")
    p.set_defaults(func=cmd_reset_admin)

    sub.add_parser("sync", help="re-push active peers to the interface").set_defaults(func=cmd_sync)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
