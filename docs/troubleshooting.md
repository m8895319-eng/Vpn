# Решение распространённых проблем

## Панель

| Проблема | Решение |
|---|---|
| Не открывается страница | `systemctl status wiregate`; `curl localhost:8000/health`; порт в `.env` (`PANEL_PORT`) |
| «Invalid credentials» | пароль из `.env` (`ADMIN_PASSWORD`); сброс: `main(['reset-admin','NEWPASS'])` |
| Вылетает после старта | `journalctl -u wiregate -n 50` — обычно занят порт или нет прав на `configs/wireguard` |
| Ошибка «rate limit exceeded» | 429 по дизайну: подождите окно или увеличьте `LOGIN_RATE_LIMIT` / `API_RATE_LIMIT` в `.env` |
| Белый экран (404 на JS) | пересоберите фронт: `cd frontend && npm ci && npm run build` |

## WireGuard / туннель

| Проблема | Решение |
|---|---|
| Клиент пишет «Handshake did not complete» | открыт ли UDP-порт? (`ufw allow 51820/udp`); верен ли `Endpoint` в конфиге (Servers → primary) |
| Подключён, но нет интернета | `sysctl net.ipv4.ip_forward=1`; NAT-правило: `iptables -t nat -A POSTROUTING -s 10.66.0.0/24 -o eth0 -j MASQUERADE`; `systemctl restart wiregate` |
| Нет DNS | в Settings панели заданы DNS-серверы — проверьте их доступность: `dig @1.1.1.1 example.com` |
| «IP pool exhausted» | увеличьте `WG_SUBNET` в `.env`, перезапустите, выполните `POST /api/system/sync` |
| Interface MISSING после ребута | `systemctl enable wiregate`; `python -c …main(['sync'])` |
| Клиент подключается «через раз» | MTU: попробуйте 1280–1420 в Settings; проверьте потери: `ping -M do -s 1400 <server>` |
| Пир пропал после Block | это ожидаемо; Unblock возвращает его (клиент переподключится ≤2 мин или сразу после переподключения сети) |

## Диагностика за 30 секунд

```bash
curl -s localhost:8000/health          # общий статус
sudo wg show                           # интерфейс, порт, пиров, handshake, трафик
sudo wg show wg0 latest-handshakes     # время рукопожатий (0 = нет подключения)
ip addr show wg0                       # адрес сервера
iptables -t nat -L POSTROUTING -n      # правило MASQUERADE
sysctl net.ipv4.ip_forward             # должно быть 1
journalctl -u wiregate -n 100          # логи
```

## Безопасность

| Проблема | Решение |
|---|---|
| Ключи попали в Git | перевыпустите устройства (New keys), удалите серверный `.key`, очистите историю (`git filter-repo`), ротируйте `SECRET_KEY` |
| Панель на весь интернет | закрыть порт файрволом / поставить nginx с HTTPS и basic/IP allow |
| Подозрительные записи | Settings → Recent activity; таблица `audit_logs` (login_failed, …) |
