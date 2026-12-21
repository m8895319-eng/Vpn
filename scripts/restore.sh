#!/usr/bin/env bash
# Restore from a backup archive. Usage: sudo bash scripts/restore.sh backups/wiregate-backup-....tar.gz
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"
ARCHIVE="${1:?usage: restore.sh <archive.tar.gz>}"
systemctl stop wiregate.service 2>/dev/null || true
.venv/bin/python -c "
import sys
sys.path.insert(0, 'backend')
from app.cli import main
raise SystemExit(main(['restore', '$ARCHIVE', '--yes']))
"
.venv/bin/python -c "
import sys
sys.path.insert(0, 'backend')
from app.cli import main
raise SystemExit(main(['sync']))
" || true
systemctl start wiregate.service 2>/dev/null || true
echo "restore complete"
