# WireGate VPN 🛡

**Полноценный VPN-сервис на WireGuard с веб-панелью управления, системой пользователей/устройств, мониторингом и автоматизацией эксплуатации.**

> Статус: рабочий продукт. API, генерация конфигураций, блокировки и **реальный туннель WireGuard** проверены автотестами (31 unit/API-тест + 8 интеграционных тестов поверх настоящего ядра WireGuard).

---

## 1. Возможности

| Область | Что реализовано |
|---|---|
| **Протокол** | WireGuard (kernel), полное шифрование трафика, X25519-ключи |
| **Пользователи** | создание / удаление / блокировка, лимит устройств, история создания |
| **Устройства** | уникальная пара ключей и IP на каждое устройство, генерация/регенерация конфигов, QR-код, скачивание `.conf`, статус handshake и трафик |
| **Панель** | Dashboard (CPU/RAM/диск/трафик/аптайм/статус VPN), Users, Servers, Settings, аудит-лог — **вся админка под авторизацией (JWT)** |
| **Серверы** | список нод, IP/домен, статус online/offline, число подключённых пиров |
| **Клиенты** | конфиги для Windows / macOS / Linux / Android / iOS (официальные WireGuard-клиенты) |
| **Безопасность** | PBKDF2-SHA256 (600k), JWT + ревокация при смене пароля, rate limiting, security headers, входные валидации, ключи не в Git |
| **Эксплуатация** | systemd (автозапуск), healthcheck-таймер с авто-recovery, ночные бэкапы, logrotate |
| **Тесты** | pytest: API + **живой туннель** (ICMP, TCP+TLS через NAT, DNS без утечек, блок/разблок, удаление, восстановление пиров) |

---

## 2. Архитектура

```
                        ┌──────────────────────────────────────────────┐
   Браузер админа ──────▶│  Frontend (React + Vite)  static dist       │
   (JWT-вход)           │  раздаётся backend'ом или nginx             │
                        └───────────────────┬──────────────────────────┘
                                            │ REST /api/*  (JWT)
                        ┌───────────────────▼──────────────────────────┐
                        │  Backend (FastAPI, Python 3.11+)            │
                        │  • auth (JWT, rate-limit)                   │
                        │  • users / devices / servers / settings     │
                        │  • генерация X25519-ключей и .conf / QR     │
                        │  • метрики (psutil), бэкапы, аудит          │
                        │  • менеджер WireGuard (ip / wg)             │
                        └───────────────────┬──────────────────────────┘
                                            │ wg set / ip link / sysctl
                        ┌───────────────────▼──────────────────────────┐
                        │  Ядро Linux: интерфейс wg0 (10.66.0.1/24)   │
                        │  iptables NAT (MASQUERADE) → eth0           │
                        │  SQLite (или PostgreSQL) — backend/data     │
                        └───────────────────┬──────────────────────────┘
                                            │ UDP 51820 (WireGuard)
             ┌──────────────────────────────┼──────────────────────────┐
             ▼                              ▼                          ▼
      Windows / macOS                Android / iOS                  Linux
      (официальный                 (официальный                (wg-quick /
       WireGuard-клиент)            WireGuard-приложение)        NetworkManager)
```

**Принципы:**
- каждое устройство = отдельный WireGuard-пир со своей парой ключей и `/32`-адресом; ключи никогда не переиспользуются;
- блокировка пользователя/устройства мгновенно удаляет пир из интерфейса (`wg set … remove`);
- панель — единственная точка управления; все админ-API закрыты токеном;
- после перезагрузки systemd поднимает сервис, а `sync` восстанавливает пиров из БД.

---

## 3. Требования к серверу

| | Минимум | Рекомендация |
|---|---|---|
| ОС | Ubuntu 22.04/24.04 LTS, Debian 12 | Ubuntu 24.04 LTS |
| CPU / RAM | 1 vCPU / 512 МБ | 2+ vCPU / 2 ГБ (до ~500 клиентов) |
| Диск | 10 ГБ | 20+ ГБ SSD |
| Сеть | 1 статический IP, открытый UDP-порт WireGuard | канал ≥100 Мбит |
| Права | root (для установки) | — |

Клиенты: Windows 10+, macOS 11+, Android 8+, iOS 14+, любая Linux с `wireguard-tools`.

---

## 4. Установка

### Вариант A — на чистый VPS (рекомендуется)

```bash
git clone https://github.com/<you>/Vpn.git && cd Vpn
sudo bash scripts/setup-server.sh
```

Скрипт установит пакеты, включит IP forwarding, настроит firewall, создаст venv,
соберёт панель, сгенерирует `.env` со случайным `SECRET_KEY` и паролем админа,
установит и запустит systemd-сервисы (автозапуск + healthcheck + ночные бэкапы).

### Вариант B — Docker Compose

```bash
cp .env.example .env && nano .env      # SECRET_KEY, ADMIN_PASSWORD, WG_PORT
docker compose up -d --build
# с nginx (нужны сертификаты в configs/tls/):
docker compose --profile nginx up -d
```

### Вариант C — вручную (как в этом репозитории)

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cd frontend && npm ci && npm run build && cd ..
cp .env.example .env                   # заполнить!
.venv/bin/python backend/run.py --host 0.0.0.0 --port 8000
```

> Если дистрибутив не поставляет `wg` — `sudo bash scripts/install-wireguard-tools.sh`
> (сборка официального wireguard-tools из исходников).

---

## 5. Запуск и проверка

```bash
systemctl status wiregate              # вариант A
curl http://127.0.0.1:8000/health      # {"status":"ok","wg":true,...}
```

Панель: `http://<IP-сервера>:8000/` — логин/пароль из `.env` (`ADMIN_USERNAME` / `ADMIN_PASSWORD`).

---

## 6. Управление пользователями

1. **Users → + Add user** — имя, email, лимит устройств, имя первого устройства.
2. Откройте пользователя → **+ Add device** (лимит devices ограничивает количество).
3. У устройства: **Config / QR** — скачать `.conf` или отсканировать QR;
   **New keys** — перевыпуск ключей (старый конфиг перестаёт работать);
   **Block/Unblock** — мгновенное отключение/включение туннеля; **Delete**.
4. Блокировка всего пользователя (`Block user`) отключает все его устройства сразу.

Конфиги также доступны через API: `GET /api/devices/{id}/config`, `GET /api/devices/{id}/qr`,
`GET /api/devices/{id}/vless` (+ `/vless-qr`), подписка для Happ — `GET /api/subscription/{token}`
(см. [docs/happ.md](docs/happ.md)).

---

## 7. Подключение устройств

Подробная инструкция по каждой ОС: **[docs/connection-guide.md](docs/connection-guide.md)**.

Кратко:
- **Android** — **нативное приложение WireGate VPN** в репозитории (`android/`,
  см. [docs/android.md](docs/android.md)): вход в панель, список устройств,
  QR/скачивание конфигов и настоящий WireGuard-туннель на собственном
  крипто-ядре (Kotlin); либо официальный «WireGuard» → `+` → *Scan QR*;
- **iOS** — официальный WireGuard-клиент → `+` → *Scan QR* → включить туннель;
- **Windows / macOS** — официальный WireGuard-клиент → *Import tunnel from file* → выбрать скачанный `.conf`;
- **Linux** — `sudo wg-quick up ./my.conf` или импорт в NetworkManager/KDE;
- **Happ / Xray-клиенты** (v2rayN, sing-box, Throne…) — вкладка
  **Happ / VLESS** в карточке устройства или подписка из **Settings**:
  `vless://`-ссылка, QR и подписка; подробности — [docs/happ.md](docs/happ.md).

Проверка: включите туннель и откройте [2ip.ru](https://2ip.ru) — должен отображаться IP сервера VPN;
проверка DNS-утечек: [dnsleaktest.com](https://dnsleaktest.com).

---

## 8. Обновление

```bash
cd Vpn
git pull
.venv/bin/pip install -r backend/requirements.txt
cd frontend && npm ci && npm run build && cd ..
sudo systemctl restart wiregate
curl -fsS http://127.0.0.1:8000/health   # должно быть "ok"
```

---

## 9. Резервное копирование и восстановление

Автоматически: systemd-таймер `wiregate-backup.timer` (ежедневно) → `backups/wiregate-backup-*.tar.gz`
(БД + ключи WireGuard + JWT-секрет, права 0600).

```bash
# вручную
scripts/backup.sh
# список
.venv/bin/python -c "import sys;sys.path.insert(0,'backend');from app.cli import main;main(['list-backups'])"
# восстановление (создаёт safety-backup текущего состояния)
sudo bash scripts/restore.sh backups/wiregate-backup-YYYYmmdd-HHMMSS.tar.gz
```

Восстановление на чистый сервер: установить ПО этим же README → положить архив →
`restore.sh` → `systemctl start wiregate`.

---

## 10. Мониторинг

- `GET /health` — публичный пробник (статус VPN, диск); 503 при деградации;
- `GET /api/dashboard` — CPU/RAM/диск/аптайм/трафик/подключения (под JWT);
- `scripts/healthcheck.sh` — каждую минуту (systemd-таймер): панель, интерфейс wg, диск;
  при сбое **автоматически перезапускает** сервис и пишет `logs/healthcheck.log`;
- аудит-входы/действия — в панели (Settings → Recent activity) и таблице `audit_logs`;
- логи приложения — `logs/`, ротация через logrotate.

---

## 11. Тестирование

```bash
# unit + API (31 тест)
.venv/bin/python -m pytest tests/ -q --ignore=tests/test_integration_tunnel.py

# интеграционные тесты НАСТОЯЩЕГО туннеля (нужен sudo + ядро с WireGuard)
RUN_WG_TESTS=1 .venv/bin/python -m pytest tests/test_integration_tunnel.py -v
```

Интеграционные тесты поднимают клиентский WireGuard в изолированном network namespace,
прокидывают туннель через NAT и проверяют: ICMP внутри туннеля, handshake на сервере,
TCP+TLS до интернета, DNS через туннель (без маршрута мимо), мгновенную блокировку,
удаление пиров и восстановление после «перезагрузки интерфейса» (`/api/system/sync`).

```bash
# крипто-ядро Android-приложения: дифференциальные тесты + живой handshake с ядром WireGuard
./scripts/test-wgcore.sh        # Part A (Python-оракулы) + Part B (wg0): 478 проверок
```

Part A сверяет BLAKE2s/X25519/ChaCha20-Poly1305/KDF с независимыми Python-оракулами,
Part B выполняет настоящий handshake с интерфейсом `wg0` и прогоняет ICMP-эхо,
keepalive, anti-replay, подделку и rekey — те же кодовые пути, что работают в Android.

---

## 12. Структура проекта

```
Vpn/
├── backend/                # FastAPI-приложение
│   ├── app/
│   │   ├── main.py         # точка входа, bootstrap, SPA
│   │   ├── api/            # auth, users, devices, servers, system
│   │   ├── wireguard/      # ключи (X25519), конфиги, менеджер интерфейса
│   │   ├── services/       # IP-пул, sync пиров, метрики, бэкапы, аудит
│   │   ├── models.py       # SQLAlchemy: Admin, VpnUser, Device, ServerNode…
│   │   └── cli.py          # backup / restore / reset-admin / sync
│   ├── requirements.txt
│   └── run.py
├── frontend/               # React + Vite панель (→ frontend/dist)
├── android/                # нативный Android-клиент (Kotlin + Compose)
│   ├── wgcore/             # крипто/протокольное ядро (проверено тестами)
│   └── app/                # VpnService, UI, REST-клиент панели
├── tools/                  # wg_oracle.py — Python-оракул для тестов ядра
├── vpn/                    # sysctl, примеры конфигов
├── docker/                 # Dockerfile'ы, nginx.conf
├── scripts/                # setup-server, backup, restore, healthcheck…
├── configs/                # runtime-конфиги и ключи (НЕ в Git)
├── monitoring/systemd/     # копии юнитов systemd
├── tests/                  # pytest: unit, API, интеграционный туннель
├── docs/                   # подключение, архитектура, безопасность, API…
├── backups/                # архивы бэкапов (НЕ в Git)
├── .env.example            # все настройки с комментариями
├── docker-compose.yml
└── README.md
```

---

## 13. Частые проблемы

| Симптом | Причина / решение |
|---|---|
| Клиент не подключается | открыт UDP-порт на файрволе (`ufw allow 51820/udp`), Endpoint в `.conf` = реальный IP/домен |
| Нет интернета при подключении | `sysctl net.ipv4.ip_forward=1`, правило NAT (см. `vpn/sysctl.d/`), `systemctl restart wiregate` |
| Панель не открывается | `systemctl status wiregate`, порт в `.env`, `curl :8000/health` |
| 401 в панели | пароль менялся → войти заново; при потере — `python -c … main(['reset-admin','NEWPASS'])` |
| DNS не работает | в настройках панели указан DNS (по умолч. 1.1.1.1, 9.9.9.9) — проверьте их доступность с сервера |
| «IP pool exhausted» | расширьте `WG_SUBNET` (например `/22`) в `.env` и перезапустите |
| Ключи утекли в Git | перевыпустите: панель → **New keys** для устройств; серверный ключ — удалить `configs/wireguard/*.key` и перезапустить |

Больше: [docs/troubleshooting.md](docs/troubleshooting.md).

---

## 14. Лицензия / безопасность

- Приватные ключи и `.env` исключены из Git (`.gitignore`).
- Сервис не логирует и не хранит содержимое пользовательского трафика — только счётчики байтов и время handshake (стандарт WireGuard).
- Рекомендуется: HTTPS перед панелью (nginx + Let's Encrypt), `SECRET_KEY` из `.env`, регулярные `apt upgrade`.
