#!/usr/bin/env bash
# Create a backup archive (DB + WireGuard keys + JWT secret).
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"
exec .venv/bin/python -c "
import sys
sys.path.insert(0, 'backend')
from app.cli import main
raise SystemExit(main(['backup']))
"
