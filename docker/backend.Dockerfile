# WireGate VPN backend image
FROM python:3.12-slim AS base

RUN apt-get update && apt-get install -y --no-install-recommends \
      wireguard-tools iproute2 iptables sudo ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY frontend/dist ./frontend/dist
COPY vpn/ ./vpn/
COPY scripts/ ./scripts/

# non-root user; wireguard management via passwordless sudo for specific binaries
RUN useradd -m -u 10001 vpn \
    && echo 'vpn ALL=(root) NOPASSWD: /usr/bin/wg, /usr/bin/ip, /usr/sbin/ip, /usr/sbin/sysctl, /usr/sbin/iptables' \
       > /etc/sudoers.d/vpn \
    && chmod 0440 /etc/sudoers.d/vpn \
    && mkdir -p /app/configs/wireguard /app/logs /app/backups /app/backend/data \
    && chown -R vpn:vpn /app

USER vpn
ENV WG_USE_SUDO=1 \
    DATA_DIR=/app/backend/data \
    WG_CONFIG_DIR=/app/configs/wireguard \
    BACKUP_DIR=/app/backups \
    LOG_DIR=/app/logs \
    ENV=production

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=4)"

CMD ["python", "backend/run.py", "--host", "0.0.0.0", "--port", "8000"]
