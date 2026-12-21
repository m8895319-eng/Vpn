# Эксплуатация WireGate VPN

## Службы systemd (создаёт setup-server.sh, копии в monitoring/systemd/)

| Юнит | Назначение |
|---|---|
| `wiregate.service` | панель + API (автозапуск, `Restart=always`) |
| `wiregate-health.timer` | раз в минуту `scripts/healthcheck.sh`, авто-recovery |
| `wiregate-backup.timer` | ежедневный бэкап в `backups/` |

```bash
systemctl status wiregate wiregate-health.timer wiregate-backup.timer
journalctl -u wiregate -f            # логи в реальном времени
```

## Мониторинг

1. **Внешний:** периодически `GET /health` (200 ok / 503 degraded) — удобно
   для Uptime Kuma, Pingdom, Prometheus blackbox.
2. **Внутренний:** `GET /api/dashboard` под JWT — CPU, RAM, диск, аптайм,
   трафик WG, число handshake'ов.
3. **Логи:** `logs/healthcheck.log` + `journalctl`; ротация — `/etc/logrotate.d/wiregate`.
4. **Аудит:** Settings → Recent activity (таблица `audit_logs`).

## Бэкапы

```bash
scripts/backup.sh                                  # вручную
ls -la backups/                                    # архивы 0600
sudo bash scripts/restore.sh backups/<file>.tar.gz # восстановление
```

Архив содержит: БД (консистентный SQLite-snapshot), ключи WireGuard, JWT-секрет.
Скрипт restore сначала делает safety-backup текущего состояния.

## Обновление

```bash
git pull
.venv/bin/pip install -r backend/requirements.txt
(cd frontend && npm ci && npm run build)
sudo systemctl restart wiregate
curl -fsS localhost:8000/health
```
Миграции БД — идемпотентный `create_all` при старте (новые колонки/таблицы
появляются автоматически; для серьёзных миграций подключите Alembic).

## Ротация admin-пароля / потеря доступа

```bash
.venv/bin/python -c "import sys;sys.path.insert(0,'backend');from app.cli import main;main(['reset-admin','NEW_STRONG_PASSWORD'])"
```

## Масштабирование

- пул адресов: `WG_SUBNET=10.66.0.0/22` (до ~1000 клиентов) в `.env`;
- БД → PostgreSQL: `DATABASE_URL=postgresql+psycopg2://user:pass@host/vpn`;
- больше нод: Servers → Add server (зарегистрируйте удалённую ноду, свой
  wiregate-инстанс запустите отдельно — см. docs/architecture.md);
- ресурсы: до ~500 пиров достаточно 2 vCPU / 1 ГБ; панель потребляет <50 МБ RAM.

## Чек-лист после инцидента

1. `curl localhost:8000/health` — статус.
2. `wg show` — интерфейс, порт, пиров, handshake.
3. `journalctl -u wiregate --since "-1h"`.
4. При потере пиров: `POST /api/system/sync` (или `scripts/healthcheck.sh` перезапустит сервис).
5. Восстановить бэкап при повреждении БД: `scripts/restore.sh`.
