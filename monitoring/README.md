# Мониторинг

Состав:

1. **`GET /health`** (публичный) — аптайм-пробер: `200 {status:"ok"}` или `503`.
   Подключайте во внешние мониторы (Uptime Kuma, blackbox-exporter…).
2. **`GET /api/dashboard`** (JWT) — CPU, RAM, диск, аптайм, трафик WG,
   число подключённых устройств; панель опрашивает каждые 5 с.
3. **`scripts/healthcheck.sh`** + `systemd/wiregate-health.timer` — локальная
   проверка каждую минуту: панель отвечает, интерфейс wg слушает порт, диск
   не закончился; при сбое — **автоматический рестарт** `wiregate.service`
   и запись в `logs/healthcheck.log`.
4. **Аудит-события** — `audit_logs` (входы, блокировки, изменения настроек),
   видны в панели: Settings → Recent activity.
5. **Логrotate** — `/etc/logrotate.d/wiregate` (создаёт setup-server.sh).

Юниты systemd лежат в `monitoring/systemd/` (эталонные копии).
