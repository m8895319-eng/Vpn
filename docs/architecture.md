# Архитектура WireGate VPN

## Компоненты

| Компонент | Технология | Роль |
|---|---|---|
| `backend/app` | FastAPI + Uvicorn | REST API, бизнес-логика, генерация ключей/конфигов, метрики |
| `backend/app/wireguard` | subprocess → `ip`, `wg` | единственный модуль, выполняющий привилегированные операции |
| `frontend` | React 18 + Vite | SPA-панель администратора (статика) |
| БД | SQLite (по умолч.) / PostgreSQL | пользователи, устройства (приватные ключи!), настройки, аудит |
| Ядро Linux | модуль `wireguard` | шифрование/дешифрование, handshake, роутинг пиров |
| `iptables` | NAT MASQUERADE | доступ клиентов в интернет через интерфейс выхода |
| systemd | юниты | автозапуск, healthcheck-таймер, ночной бэкап |

## Потоки данных

**Создание устройства:**
```
POST /api/users/{id}/devices
  → allocate_ip()            (первый свободный адрес 10.66.0.0/24, кроме .1)
  → generate_keypair()       (cryptography.X25519, 32 байта, base64)
  → INSERT devices
  → wg set wg0 peer <pub> allowed-ips <ip>/32
```

**Скачивание конфига:**
```
GET /api/devices/{id}/config  [JWT]
  → endpoint  = primary ServerNode (host:port)
  → DNS/MTU/keepalive = settings (БД → env fallback)
  → server pubkey = configs/wireguard/wg0.server.key (pub)
  → рендер .conf → Content-Disposition: attachment
```

**Блокировка:**
```
POST /api/devices/{id}/block  → status=blocked → wg set wg0 peer <pub> remove
POST /api/devices/{id}/unblock → status=active  → wg set wg0 peer <pub> allowed-ips …
POST /api/users/{id} {status:blocked} → remove всех пиров пользователя
```

**Статус подключения:** `wg show wg0 dump` → поля last_handshake / rx / tx
копируются в БД при каждом запросе дашборда (`refresh_handshake_stats`),
«подключён» = handshake < 180 с назад.

**Восстановление после перезагрузки:**
```
boot → systemd starts wiregate.service
     → lifespan: ensure_interface() (создать wg0, addr, port, ключи)
     → sync_active_peers()  (добавить всех active-устройств из БД)
healthcheck.timer (1 мин): /health + wg show → при сбое restart service
```

## Модель IP-адресации

```
10.66.0.0/24
├── 10.66.0.1   — сервер (wg0)
├── 10.66.0.2+  — устройства (уникальный /32 на пир)
└── пул задаётся WG_SUBNET в .env (поддержка /16…/22 при масштабировании)
```

## Масштабирование

- **Горизонтально (пиковая нагрузка):** вынести БД в PostgreSQL
  (`DATABASE_URL=postgresql+psycopg2://…`), панель за nginx, туннели — на
  выделенные WireGuard-ноды; в панели регистрируются удалённые ноды (Servers).
- **Вертикально:** до ~500–1000 одновременных пиров на 2 vCPU — WireGuard
  аппаратно ускоряется (AES-NI/ChaCha20-Poly1305), панель почти не нагружает CPU.
- API-слои (users/devices/servers) уже разделены — легко выносить в отдельные сервисы.
