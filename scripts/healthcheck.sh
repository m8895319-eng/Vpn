#!/usr/bin/env bash
# WireGate VPN health check — used by systemd timer / cron / external monitors.
# Exit 0 = healthy, 1 = degraded (attempts automatic recovery).
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PANEL_PORT="${PANEL_PORT:-8000}"
LOG="$REPO_DIR/logs/healthcheck.log"
mkdir -p "$REPO_DIR/logs"

ts() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
say() { echo "[$(ts)] $*" >>"$LOG"; }

FAIL=0

# 1) panel responds
if curl -fsS -m 5 "http://127.0.0.1:${PANEL_PORT}/health" >/tmp/wg-health.json 2>/dev/null; then
  if grep -qE '"status": ?"ok"' /tmp/wg-health.json; then
    say "panel: ok"
  else
    say "panel: degraded -> $(cat /tmp/wg-health.json)"
    FAIL=1
  fi
else
  say "panel: UNREACHABLE"
  FAIL=1
fi

# 2) wireguard interface exists and listens
# `wg show` needs CAP_NET_ADMIN — escalate with passwordless sudo when not root
if command -v wg >/dev/null 2>&1; then
  WG_SUDO=()
  if [[ $EUID -ne 0 ]]; then
    if sudo -n true 2>/dev/null; then WG_SUDO=(sudo -n); else WG_SUDO=(); fi
  fi
  if "${WG_SUDO[@]}" wg show interfaces 2>/dev/null | grep -qw "${WG_INTERFACE:-wg0}"; then
    port="$("${WG_SUDO[@]}" wg show "${WG_INTERFACE:-wg0}" listen-port 2>/dev/null || echo 0)"
    if [[ "${port:-0}" != "0" && "${port:-0}" != "Operation"* ]]; then
      say "wireguard: up (port $port)"
    else
      say "wireguard: interface present but NOT listening"
      FAIL=1
    fi
  else
    say "wireguard: interface ${WG_INTERFACE:-wg0} MISSING"
    FAIL=1
  fi
fi

# 3) disk space
disk_free_pct="$(df -P "$REPO_DIR" | awk 'NR==2 {gsub("%","",$5); print 100-$5}')"
if [[ "${disk_free_pct:-0}" -lt 10 ]]; then
  say "disk: only ${disk_free_pct}% free"
  FAIL=1
fi

# 4) automatic recovery
if [[ $FAIL -ne 0 ]]; then
  if command -v systemctl >/dev/null 2>&1; then
    say "attempting recovery: systemctl restart wiregate"
    systemctl restart wiregate.service >/dev/null 2>&1 || true
    sleep 3
    if curl -fsS -m 5 "http://127.0.0.1:${PANEL_PORT}/health" | grep -qE '"status": ?"ok"'; then
      say "recovery: SUCCESS"
      FAIL=0
    else
      say "recovery: FAILED — manual intervention required"
    fi
  fi
fi

[[ $FAIL -eq 0 ]] || exit 1
