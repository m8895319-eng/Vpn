#!/usr/bin/env bash
# ============================================================================
# WireGate VPN — full server provisioning for Ubuntu 22.04/24.04 or Debian 12
# Run as root on a fresh VPS:   sudo bash scripts/setup-server.sh
# ============================================================================
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PANEL_PORT="${PANEL_PORT:-8000}"
WG_PORT="${WG_PORT:-51820}"
XRAY_PORT="${XRAY_PORT:-443}"
ADMIN_USER="${ADMIN_USER:-admin}"

log()  { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m[ok]\033[0m %s\n' "$*"; }

[[ $EUID -eq 0 ]] || { echo "Run as root: sudo bash $0"; exit 1; }

# ---------------------------------------------------------------- packages
log "Installing system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  wireguard-tools iptables iproute2 curl ca-certificates \
  python3 python3-venv python3-pip sqlite3 cron logrotate \
  >/dev/null
ok "packages installed ($(wg --version 2>/dev/null | head -1 || true))"

# ---------------------------------------------------------------- kernel
log "Enabling IP forwarding"
cat >/etc/sysctl.d/99-wiregate.conf <<'EOF'
net.ipv4.ip_forward = 1
net.ipv4.conf.all.forwarding = 1
# hardening
net.ipv4.conf.all.rp_filter = 1
net.ipv4.conf.default.rp_filter = 1
net.ipv4.icmp_echo_ignore_broadcasts = 1
net.ipv4.conf.all.accept_redirects = 0
net.ipv4.conf.all.send_redirects = 0
net.ipv6.conf.all.disable_ipv6 = 1
EOF
sysctl --system >/dev/null
ok "sysctl applied"

# ---------------------------------------------------------------- swap
# Cheap VPS ship with 1 GB RAM: swap guards the panel/xray against OOM.
if ! swapon --show 2>/dev/null | grep -q .; then
  log "Creating 1G swapfile"
  if [[ ! -f /swapfile ]]; then
    fallocate -l 1G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=1024 status=none
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
  fi
  swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  ok "swap enabled (1G)"
fi

# ---------------------------------------------------------------- backend
log "Preparing backend (venv + dependencies)"
cd "$REPO_DIR"
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r backend/requirements.txt
mkdir -p logs configs/wireguard backups backend/data
ok "python environment ready"

# ---------------------------------------------------------------- frontend
if [[ ! -f frontend/dist/index.html ]]; then
  if command -v npm >/dev/null 2>&1; then
    log "Building control panel"
    (cd frontend && npm ci --no-audit --no-fund && npm run build)
    ok "panel built"
  else
    echo "WARNING: frontend/dist missing and npm not found — install Node.js and run: cd frontend && npm ci && npm run build" >&2
  fi
fi

# ---------------------------------------------------------------- secrets
if [[ ! -f .env ]]; then
  log "Creating .env from template"
  cp .env.example .env
  SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))")
  PW=$(python3 -c "import secrets;print('Wg-' + secrets.token_urlsafe(12))")
  sed -i "s|^SECRET_KEY=.*|SECRET_KEY=${SECRET}|" .env
  sed -i "s|^ADMIN_PASSWORD=.*|ADMIN_PASSWORD=${PW}|" .env
  sed -i "s|^WG_PORT=.*|WG_PORT=${WG_PORT}|" .env
  echo ">>> PANEL ADMIN: ${ADMIN_USER} / ${PW}   (also stored in .env)"
fi
chmod 600 .env

# ---------------------------------------------------------------- firewall
log "Configuring firewall (ufw if present, else raw iptables)"
if command -v ufw >/dev/null 2>&1; then
  ufw allow OpenSSH >/dev/null 2>&1 || true
  ufw allow "${WG_PORT}/udp" comment 'WireGuard' >/dev/null
  ufw allow "${PANEL_PORT}/tcp" comment 'VPN panel' >/dev/null
  ufw allow "${XRAY_PORT}/tcp" comment 'Xray REALITY (Happ)' >/dev/null
  ufw --force enable >/dev/null
else
  iptables -C INPUT -p udp --dport "${WG_PORT}" -j ACCEPT 2>/dev/null || \
    iptables -A INPUT -p udp --dport "${WG_PORT}" -j ACCEPT
  iptables -C INPUT -p tcp --dport "${PANEL_PORT}" -j ACCEPT 2>/dev/null || \
    iptables -A INPUT -p tcp --dport "${PANEL_PORT}" -j ACCEPT
  iptables -C INPUT -p tcp --dport "${XRAY_PORT}" -j ACCEPT 2>/dev/null || \
    iptables -A INPUT -p tcp --dport "${XRAY_PORT}" -j ACCEPT
fi
ok "firewall rules in place (WireGuard ${WG_PORT}/udp, panel ${PANEL_PORT}/tcp, Xray ${XRAY_PORT}/tcp)"

# ---------------------------------------------------------------- xray (Happ)
log "Installing Xray-core (VLESS+REALITY for Happ / proxy clients)"
if ! command -v xray >/dev/null 2>&1; then
  bash -c "$(curl -fsSL https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install
fi
mkdir -p /usr/local/etc/xray
# Placeholder config so the unit starts immediately; the panel rewrites this
# file with the real REALITY inbound (active devices) on every change.
if [[ ! -f /usr/local/etc/xray/config.json ]]; then
  cat >/usr/local/etc/xray/config.json <<'EOF'
{
  "log": { "loglevel": "warning" },
  "inbounds": [],
  "outbounds": [ { "protocol": "freedom", "tag": "direct" } ]
}
EOF
fi
systemctl enable --now xray >/dev/null 2>&1 || true
ok "xray ready ($(xray version 2>/dev/null | head -1 || echo 'service enabled'))"

# ------------------------------------------------------------ systemd unit
log "Installing systemd services"
cat >/etc/systemd/system/wiregate.service <<EOF
[Unit]
Description=WireGate VPN control panel
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=${REPO_DIR}
EnvironmentFile=-${REPO_DIR}/.env
ExecStart=${REPO_DIR}/.venv/bin/python backend/run.py --host 0.0.0.0 --port ${PANEL_PORT}
Restart=always
RestartSec=3
# minimal privileges
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
# Xray's REALITY config lives under /usr/local/etc/xray, which ProtectSystem=full
# would make read-only for this unit (every push then fails with EROFS).
ReadWritePaths=/usr/local/etc/xray
ProtectHome=true
# WireGuard management needs NET_ADMIN + sudo for ip/wg; keep sudoers tight:
#   Defaults:!visiblepw
#   wiregate ALL=(root) NOPASSWD: /usr/bin/wg, /usr/sbin/ip, /usr/bin/ip, /usr/sbin/sysctl

[Install]
WantedBy=multi-user.target
EOF

cat >/etc/systemd/system/wiregate-health.service <<EOF
[Unit]
Description=WireGate VPN health check

[Service]
Type=oneshot
ExecStart=${REPO_DIR}/scripts/healthcheck.sh
EOF

cat >/etc/systemd/system/wiregate-health.timer <<'EOF'
[Unit]
Description=WireGate VPN health check every minute

[Timer]
OnBootSec=1min
OnUnitActiveSec=1min

[Install]
WantedBy=timers.target
EOF

cat >/etc/systemd/system/wiregate-backup.service <<EOF
[Unit]
Description=WireGate VPN nightly backup

[Service]
Type=oneshot
WorkingDirectory=${REPO_DIR}
ExecStart=${REPO_DIR}/scripts/backup.sh
EnvironmentFile=-${REPO_DIR}/.env
EOF

cat >/etc/systemd/system/wiregate-backup.timer <<'EOF'
[Unit]
Description=WireGate VPN nightly backup

[Timer]
OnCalendar=daily
Persistent=true
RandomizedDelaySec=1h

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now wiregate.service wiregate-health.timer wiregate-backup.timer
ok "systemd: wiregate.service enabled (auto-start on boot), health timer, backup timer"

# ---------------------------------------------------------------- logrotate
cat >/etc/logrotate.d/wiregate <<EOF
${REPO_DIR}/logs/*.log {
    daily
    rotate 14
    compress
    missingok
    notifempty
    copytruncate
}
EOF

log "All done"
echo "Panel:    http://$(hostname -I | awk '{print $1}'):${PANEL_PORT}/"
echo "Health:   curl http://127.0.0.1:${PANEL_PORT}/health"
echo "Backups:  ${REPO_DIR}/backups/  (daily via systemd timer)"
echo "Service:  systemctl status wiregate"
