#!/usr/bin/env bash
# ============================================================================
# xray-selftest.sh — prove (or disprove) that VLESS + REALITY works, server side
#
# It answers the question "why does Happ say connected but nothing loads?"
# by checking every link in the chain, in order:
#
#   1. Xray is running and listening on the configured port
#   2. the inbound really is VLESS + REALITY (not the empty placeholder)
#   3. the public key derived from the server's privateKey == the pbk in the
#      panel's vless:// links (the #1 cause of "connected, no traffic")
#   4. the panel's links match the server (uuid / sid / sni / flow / port)
#   5. end-to-end: a real Xray client connects through REALITY, opens a local
#      SOCKS proxy and fetches the public IP through the tunnel
#
# Usage (as root, on the server):
#   bash scripts/xray-selftest.sh
#
# Env overrides: XRAY_CONFIG_PATH, XRAY_BIN, PANEL_URL, PANEL_USER, PANEL_PASS
# Exit code: 0 = everything works, 1 = at least one check failed.
# ============================================================================
set -uo pipefail

CFG="${XRAY_CONFIG_PATH:-}"
if [ -z "$CFG" ]; then
  if [ -f "$(dirname "$0")/../.env" ] && grep -q '^XRAY_CONFIG_PATH=' "$(dirname "$0")/../.env"; then
    CFG=$(grep -m1 '^XRAY_CONFIG_PATH=' "$(dirname "$0")/../.env" | cut -d= -f2-)
  fi
fi
CFG="${CFG:-/usr/local/etc/xray/config.json}"
XRAY_BIN="${XRAY_BIN:-$(command -v xray || true)}"
XRAY_BIN="${XRAY_BIN:-/usr/local/bin/xray}"
PANEL_URL="${PANEL_URL:-http://127.0.0.1:8080}"
PANEL_USER="${PANEL_USER:-admin}"
if [ -z "${PANEL_PASS:-}" ]; then
  PANEL_PASS=$(grep -m1 '^ADMIN_PASSWORD=' "$(dirname "$0")/../.env" 2>/dev/null | cut -d= -f2- || true)
fi
SELFTEST_PORT="${SELFTEST_PORT:-10819}"

# The key derivation needs `cryptography`; the panel venv is the safest bet.
PY_CRYPTO=""
for candidate in "$(dirname "$0")/../.venv/bin/python" "$(command -v python3 || true)"; do
  [ -n "$candidate" ] && [ -x "$candidate" ] || continue
  if "$candidate" -c 'import cryptography' >/dev/null 2>&1; then
    PY_CRYPTO="$candidate"
    break
  fi
done
PY_CRYPTO="${PY_CRYPTO:-python3}"

FAILED=0
PANEL_MISMATCH=0
ok()   { printf '✅ %s\n' "$*"; }
bad()  { printf '❌ %s\n' "$*"; FAILED=$((FAILED + 1)); }
warn() { printf '⚠️  %s\n' "$*"; }
hdr()  { printf '\n──── %s\n' "$*"; }

hdr "1. Xray service & listening socket"
if systemctl is-active --quiet xray 2>/dev/null; then
  ok "xray.service is active"
else
  bad "xray.service is not active — run: systemctl status xray --no-pager"
fi

if [ ! -f "$CFG" ]; then
  bad "config not found: $CFG (set XRAY_CONFIG_PATH to the file Xray reads)"
  echo
  echo "RESULT: cannot continue without a config file."
  exit 1
fi
ok "config found: $CFG"

if [ ! -x "$XRAY_BIN" ]; then
  bad "xray binary not found at $XRAY_BIN (set XRAY_BIN=/usr/local/bin/xray)"
fi

# --------------------------------------------------------------- parse config
while IFS='=' read -r key value; do
  [ -z "${key:-}" ] && continue
  printf -v "$key" '%s' "$value"
done < <(python3 - "$CFG" <<'PY'
import json, sys

path = sys.argv[1]
try:
    cfg = json.load(open(path, encoding="utf-8"))
except Exception as exc:  # noqa: BLE001
    print(f"PARSE_ERROR={exc}")
    raise SystemExit(0)

inbounds = cfg.get("inbounds") or []
vl = next((i for i in inbounds if i.get("protocol") == "vless"), None)
if vl is None:
    print("INBOUND_COUNT=%d" % len(inbounds))
    print("PORT=0")
    raise SystemExit(0)

ss = vl.get("streamSettings") or {}
reality = ss.get("realitySettings") or {}
clients = ((vl.get("settings") or {}).get("clients") or [])
first = clients[0] if clients else {}

print("INBOUND_COUNT=%d" % len(inbounds))
print("PORT=%s" % vl.get("port", 0))
print("LISTEN=%s" % (vl.get("listen") or "0.0.0.0"))
print("SECURITY=%s" % ss.get("security", ""))
print("NETWORK=%s" % ss.get("network", ""))
print("UUID=%s" % first.get("id", ""))
print("FLOW=%s" % first.get("flow", ""))
print("CLIENTS=%d" % len(clients))
print("PRIV=%s" % reality.get("privateKey", ""))
print("SNI=%s" % ((reality.get("serverNames") or [""])[0]))
print("SID=%s" % ((reality.get("shortIds") or [""])[0]))
print("DEST=%s" % (reality.get("dest") or reality.get("target") or ""))
PY
)

if [ "${PORT:-0}" = "0" ]; then
  bad "no VLESS inbound in the config (inbounds: ${INBOUND_COUNT:-?}) — the panel never wrote a real config"
  echo
  echo "RESULT: Xray is serving nothing. Check: journalctl -u wiregate | grep -i xray"
  exit 1
fi

hdr "2. Inbound"
ok "VLESS inbound on ${LISTEN}:${PORT}, transport ${NETWORK}, security ${SECURITY}"
[ "$SECURITY" = "reality" ] || bad "security is '${SECURITY}', expected 'reality'"
ok "REALITY dest ${DEST}, serverName ${SNI}, shortId ${SID}, clients ${CLIENTS}"

if ss -ltn 2>/dev/null | grep -qE "[:.]${PORT}[[:space:]]"; then
  ok "socket is listening on port ${PORT}"
else
  bad "nothing is listening on port ${PORT} — xray failed to bind (journalctl -u xray -n 30)"
fi

if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
  if ufw status 2>/dev/null | grep -qE "^${PORT}/tcp[[:space:]]+ALLOW"; then
    ok "ufw allows ${PORT}/tcp"
  else
    bad "ufw is active but has no ALLOW rule for ${PORT}/tcp — run: ufw allow ${PORT}/tcp"
  fi
fi

# ------------------------------------------------------------- key derivation
hdr "3. REALITY keypair (server privateKey → publicKey)"
PUB=""
if [ -x "$XRAY_BIN" ] && [ -n "$PRIV" ]; then
  # Xray >= 1.8: `xray x25519 -i <private key>`
  PUB=$("$XRAY_BIN" x25519 -i "$PRIV" 2>/dev/null | awk '/[Pp]ublic/{print $NF; exit}')
fi
if [ -z "$PUB" ]; then
  PUB=$("$PY_CRYPTO" - "$PRIV" <<'PY' 2>/dev/null
import base64, sys
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

raw = sys.argv[1]
raw += "=" * (-len(raw) % 4)
priv = X25519PrivateKey.from_private_bytes(base64.urlsafe_b64decode(raw))
pub = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
print(base64.urlsafe_b64encode(pub).decode().rstrip("="))
PY
)
fi
if [ -n "$PUB" ]; then
  ok "publicKey (pbk) = ${PUB}"
else
  bad "could not derive the public key from privateKey (xray x25519 / cryptography both failed)"
fi

# ------------------------------------------------- canonical link (from config)
# Built from the file Xray actually reads, so it stays correct even when the
# panel's stored secrets drifted. This is the link to paste into Happ.
HOST_ADDR="${PUBLIC_ENDPOINT:-}"
if [ -z "$HOST_ADDR" ] && [ -f "$(dirname "$0")/../.env" ]; then
  HOST_ADDR=$(grep -m1 '^PUBLIC_ENDPOINT=' "$(dirname "$0")/../.env" 2>/dev/null | cut -d= -f2- || true)
fi
if [ -z "$HOST_ADDR" ]; then
  HOST_ADDR=$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") {print $(i + 1); exit}}')
fi
HOST_ADDR="${HOST_ADDR:-127.0.0.1}"
CANON_LINK=""
if [ -n "$PUB" ] && [ -n "$UUID" ]; then
  CANON_LINK=$(ST_UUID="$UUID" ST_HOST="$HOST_ADDR" ST_PORT="$PORT" ST_PUB="$PUB" \
    ST_SID="$SID" ST_SNI="$SNI" ST_FLOW="$FLOW" python3 - <<'PY'
import os
from urllib.parse import quote

params = [
    ("encryption", "none"),
    ("flow", os.environ.get("ST_FLOW", "")),
    ("security", "reality"),
    ("sni", os.environ["ST_SNI"]),
    ("fp", "chrome"),
    ("pbk", os.environ["ST_PUB"]),
    ("sid", os.environ["ST_SID"]),
    ("type", "tcp"),
]
query = "&".join(f"{k}={quote(v, safe='')}" for k, v in params if v)
print(f"vless://{os.environ['ST_UUID']}@{os.environ['ST_HOST']}:{os.environ['ST_PORT']}?{query}#WireGate")
PY
)
fi

# ------------------------------------------------------- panel links vs server
hdr "4. Panel links vs server config"
LINK=""
TOKEN=""
if [ -n "$PANEL_PASS" ]; then
  TOKEN=$(curl -s --max-time 8 -X POST "${PANEL_URL}/api/auth/login" \
    -H 'Content-Type: application/json' \
    -d "{\"username\":\"${PANEL_USER}\",\"password\":\"${PANEL_PASS}\"}" \
    | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("access_token",""))
except Exception: print("")' 2>/dev/null)
fi

if [ -z "$TOKEN" ]; then
  warn "could not log into the panel (${PANEL_URL}) — skipping the link comparison"
  warn "set PANEL_PASS if ADMIN_PASSWORD is not in .env"
else
  DEV_JSON=$(curl -s --max-time 8 -H "Authorization: Bearer $TOKEN" "${PANEL_URL}/api/devices")
  FOUND=$(ST_PANEL="$PANEL_URL" ST_TOKEN="$TOKEN" ST_PORT="$PORT" ST_SID="$SID" \
    ST_SNI="$SNI" ST_FLOW="$FLOW" ST_PUB="$PUB" python3 - <<PY 2>/dev/null
import json, sys, urllib.request
from urllib.parse import urlparse, parse_qs

import os
panel = os.environ["ST_PANEL"]; token = os.environ["ST_TOKEN"]
port = os.environ["ST_PORT"]; sid = os.environ["ST_SID"]
sni = os.environ["ST_SNI"]; flow = os.environ["ST_FLOW"]; pub = os.environ["ST_PUB"]

def get(path):
    req = urllib.request.Request(panel + path, headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=8) as r:
        return r.read().decode("utf-8", "replace")

try:
    devices = json.loads(get("/api/devices"))
except Exception as exc:  # noqa: BLE001
    print("ERR|cannot list devices: %s" % exc)
    raise SystemExit(0)

if not devices:
    print("ERR|no devices in the panel — create one for the phone")
    raise SystemExit(0)

problems = 0
for dev in devices:
    try:
        link = get("/api/devices/%d/vless" % dev["id"]).strip()
    except Exception as exc:  # noqa: BLE001
        print("BAD|%s|link fetch failed: %s" % (dev.get("name"), exc))
        problems += 1
        continue
    u = urlparse(link)
    q = parse_qs(u.query)
    issues = []
    if q.get("pbk", [""])[0] != pub:
        issues.append("pbk mismatch (link %s…)" % q.get("pbk", ["?"])[0][:12])
    if q.get("sid", [""])[0] != sid:
        issues.append("sid mismatch (link %s, server %s)" % (q.get("sid", ["?"])[0], sid))
    if q.get("sni", [""])[0] != sni:
        issues.append("sni mismatch (link %s, server %s)" % (q.get("sni", ["?"])[0], sni))
    if q.get("security", [""])[0] != "reality":
        issues.append("security=%s (expected reality)" % q.get("security", ["?"])[0])
    if q.get("flow", [""])[0] != flow:
        issues.append("flow=%s (server %s)" % (q.get("flow", ["?"])[0], flow or "none"))
    if str(u.port) != str(port):
        issues.append("port %s (server %s)" % (u.port, port))
    if issues:
        problems += 1
        print("BAD|%s|%s" % (dev.get("name"), "; ".join(issues)))
    else:
        print("GOOD|%s|%s" % (dev.get("name"), link))
print("PROBLEMS=%d" % problems)
PY
)
  while IFS='|' read -r tag name rest; do
    case "$tag" in
      GOOD) ok "device ${name}: link matches the server config" ;;
      BAD)  bad "device ${name}: ${rest}"; PANEL_MISMATCH=1 ;;
      PROBLEMS=*|"") : ;;
      ERR)  warn "${name}" ;;
    esac
    if [ "$tag" = "GOOD" ] && [ -z "$LINK" ]; then
      LINK="$rest"
    fi
  done <<< "$FOUND"
fi

# --------------------------------------------------------------- end-to-end
hdr "5. End-to-end tunnel test (this server as a REALITY client)"
if [ ! -x "$XRAY_BIN" ] || [ -z "$PUB" ] || [ -z "$UUID" ]; then
  warn "skipped — needs the xray binary, a public key and a client uuid"
else
  TMPDIR_TEST=$(mktemp -d)
  CLIENT_CFG="$TMPDIR_TEST/client.json"
  ST_PORT="$PORT" ST_UUID="$UUID" ST_FLOW="$FLOW" ST_SNI="$SNI" ST_PUB="$PUB" \
  ST_SID="$SID" ST_NET="${NETWORK:-tcp}" ST_SOCKS="$SELFTEST_PORT" \
  python3 - "$CLIENT_CFG" <<'PY'
import json, os, sys

user = {"id": os.environ["ST_UUID"], "encryption": "none"}
if os.environ.get("ST_FLOW"):
    user["flow"] = os.environ["ST_FLOW"]

cfg = {
    "log": {"loglevel": "warning"},
    "inbounds": [{
        "listen": "127.0.0.1",
        "port": int(os.environ["ST_SOCKS"]),
        "protocol": "socks",
        "settings": {"udp": False},
    }],
    "outbounds": [{
        "protocol": "vless",
        "settings": {"vnext": [{
            "address": "127.0.0.1",
            "port": int(os.environ["ST_PORT"]),
            "users": [user],
        }]},
        "streamSettings": {
            "network": os.environ.get("ST_NET") or "tcp",
            "security": "reality",
            "realitySettings": {
                "serverName": os.environ["ST_SNI"],
                "fingerprint": "chrome",
                "publicKey": os.environ["ST_PUB"],
                "shortId": os.environ["ST_SID"],
                "spiderX": "/",
            },
        },
    }],
}
json.dump(cfg, open(sys.argv[1], "w"), indent=2)
PY
  "$XRAY_BIN" run -c "$CLIENT_CFG" >"$TMPDIR_TEST/client.log" 2>&1 &
  CLIENT_PID=$!
  sleep 3
  GOT_IP=$(curl -s --max-time 15 --socks5-hostname "127.0.0.1:${SELFTEST_PORT}" https://api.ipify.org 2>/dev/null || true)
  kill "$CLIENT_PID" 2>/dev/null
  wait "$CLIENT_PID" 2>/dev/null

  SERVER_IP=$(curl -s --max-time 8 https://api.ipify.org 2>/dev/null || true)
  if [ -n "$GOT_IP" ] && [ "$GOT_IP" = "$SERVER_IP" ]; then
    ok "tunnel works: traffic exited through this server (${GOT_IP})"
    ok "VLESS + REALITY is fully functional — the problem is on the phone side"
  else
    bad "tunnel test failed (through tunnel: '${GOT_IP:-nothing}', direct: '${SERVER_IP:-unknown}')"
    if [ -s "$TMPDIR_TEST/client.log" ]; then
      echo "   client log:"
      sed 's/^/   | /' "$TMPDIR_TEST/client.log" | tail -8
    fi
    warn "if only the phone fails, compare its profile with the link printed below"
  fi
  rm -rf "$TMPDIR_TEST"
fi

# ------------------------------------------------------------------- verdict
hdr "Verdict"
if [ -n "$CANON_LINK" ]; then
  echo "Canonical link built from the running config"
  echo "(Happ → + → «Import from clipboard»; this bypasses the panel):"
  echo
  echo "  ${CANON_LINK}"
  echo
fi
if [ "$PANEL_MISMATCH" -eq 1 ] || { [ -n "$LINK" ] && [ "$LINK" != "$CANON_LINK" ]; }; then
  warn "the panel serves a different link than the running config."
  warn "fix: systemctl restart wiregate  (it re-pushes config from the stored secrets), then re-run."
fi
if [ "$FAILED" -eq 0 ]; then
  echo "RESULT: server side is healthy ✅"
  echo "Next: re-import the link above on the phone and test 2ip.ru."
  exit 0
fi
echo "RESULT: ${FAILED} check(s) failed ❌ — fix those first, then re-run this script."
exit 1
