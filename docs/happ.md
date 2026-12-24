# Подключение через Happ (VLESS + REALITY)

Панель WireGate выдаёт конфиги не только для официального WireGuard-клиента,
но и для **Happ** и любых других Xray-клиентов (v2rayN, NekoRay/Throne,
sing-box, Streisand). Работает второй inbound — **VLESS + REALITY** —
рядом с WireGuard, на отдельном TCP-порту.

> **Почему не готовый WireGuard-конфиг в Happ?** Happ построен на ядре
> Xray и официально принимает только `vless://`, `vmess://`, `trojan://`,
> `ss://`, `socks://`, `hysteria2://` и подписки. Файл `.conf` WireGuard он
> не импортирует (в iOS 6.5.0 WireGuard заявлен, но формат не
> документирован, на Android/ПК — нет). Поэтому для Happ мы поднимаем
> полноценный VLESS-сервер: для клиента это выглядит и работает так же,
> как обычный Xray-подписной сервер.

## Что даёт панель

Способ 1 — **ссылка на устройство** (один сервер, один ключ):

- в карточке устройства → вкладка **Happ / VLESS** → QR-код для сканирования
  или кнопка **Copy Happ link**;
- API: `GET /api/devices/{id}/vless` (текст `vless://…`),
  `GET /api/devices/{id}/vless-qr` (QR + ссылка в JSON).

Способ 2 — **подписка** (все активные устройства сразу, обновляется сама):

- в панели: **Settings → Happ subscription → Copy URL**;
- API: `GET /api/subscription/{token}` — токен генерируется один раз и
  хранится в настройках; без токена маршрут отвечает 404.

Формат подписки — обычный текст, одна ссылка `vless://` на строку.

## Как импортировать в Happ

1. Установите Happ: [happ.su](https://www.happ.su) (Android — APK с сайта,
   в Google Play с 02.11.2026 недоступен; iOS — App Store; есть сборки для
   Windows/macOS/Linux и ТВ).
2. В приложении нажмите **+**:
   - **Импорт из буфера обмена** — вставьте скопированную `vless://`-ссылку
     или адрес подписки;
   - **Сканировать QR** — наведите камеру на QR из карточки устройства;
   - **Добавить подписку** — вставьте URL из Settings.
3. Выберите сервер в списке и нажмите кнопку подключения. При первом
   запуске согласитесь на создание VPN-профиля.

Проверка: после подключения внешний IP должен стать адресом вашего сервера.

## Параметры ссылки

| Параметр | Значение в WireGate |
|---|---|
| Протокол | `vless://`, `security=reality`, `flow=xtls-rprx-vision` |
| Порт | `XRAY_PORT` (по умолчанию **443/tcp**) |
| `sni` / camouflage | `XRAY_SNI` (по умолчанию `www.microsoft.com`) |
| `pbk` | публичный ключ REALITY сервера (из `backend/data/xray_reality.json`) |
| `sid` | shortId сервера (тот же файл) |
| `fp` | `chrome` |
| id (UUID) | уникален для каждого устройства |

## Как это устроено на сервере

- UUID устройства **выводится детерминированно** из его WireGuard
  *приватного* ключа (uuid5) — дополнительная колонка в БД не нужна, а
  «New keys»/блокировка/удаление устройства автоматически отзывает и
  VLESS-идентичность.
- Панель рендерит `/usr/local/etc/xray/config.json` (атомарно), проверяет
  его через `xray run -test` и перезапускает юнит `xray`, если он запущен.
  Без установленного Xray всё деградирует мягко: обычный WireGuard
  продолжает работать, в лог пишется предупреждение.
- Секреты REALITY (приватный ключ, shortId) создаются при первом запуске
  в `backend/data/xray_reality.json` (права 0600, не в Git).
- Ключи сервера и трафик **не пересекаются** с WireGuard: независимый
  inbound, независимые ключи, общий только список устройств.

## Настройки (`.env`)

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `XRAY_PORT` | `443` | TCP-порт REALITY (должен быть свободен) |
| `XRAY_SNI` | `www.microsoft.com` | камуфляжный хост (SNI + fallback dest) |
| `XRAY_BIN` | `xray` | путь к бинарнику |
| `XRAY_CONFIG_PATH` | `/usr/local/etc/xray/config.json` | куда панель пишет конфиг |
| `XRAY_USE_SUDO` | `auto` | эскалация привилегий (как `WG_USE_SUDO`) |

После смены `XRAY_PORT`/`XRAY_SNI` обновите файрвол
(`ufw allow <порт>/tcp`) и перезапустите панель — конфиг и ссылки
пересоберутся сами.

## Troubleshooting

| Симптом | Причина / решение |
|---|---|
| Порт 443 занят (nginx/caddy с TLS) | задайте другой `XRAY_PORT` в `.env`, откройте его в файрволе |
| Ссылка не импортируется | скопирована не полностью; в Happ ошибка вида `vless configuration is not valid` |
| Конфиг не применяется | `xray run -test -c /usr/local/etc/xray/config.json`; `systemctl status xray`; логи панели (`logs/`) |
| Подключено, но трафик не идёт | проверьте, что `XRAY_SNI` доступен с сервера и не блокируется провайдером; смените камуфляж на другой крупный HTTPS-сайт |
| Не работает на Wi-Fi гостиницы/офиса | REALITY идёт по TCP:443 — как раз для сетей, где режут UDP; если режут и это — пробуйте другой `XRAY_SNI` |
| Хочу только WireGuard | ничего настраивать не нужно: Xray в фоне не мешает, а `.conf`/QR из панели работают как раньше |

## Ограничения

- На одном устройстве одновременно активен только один VPN: если включён
  Happ — выключите туннель WireGuard и наоборот.
- REALITY камуфлирует соединение под обычный HTTPS, но это не «невидимость»:
  для серьёзных сценариев комбинируйте с маршрутизацией по правилам в самом
  Happ.
- Подписка отдаёт UUIDs всех активных устройств — treats URL как пароль:
  не публикуйте его и при утечке сгенерируйте новый токен (пересоздайте
  БД-настройку `happ_subscription_token` или замените значение вручную).

## Troubleshooting: Xray has no inbound / VLESS link does not work

Symptom: `xray.service` is `active`, but `ss -ltnp | grep ':443'` shows nginx (or
nothing) and `/api/devices/<id>/vless` has no working link.

1. Port 443 already taken (e.g. provider nginx): set another port and open it —
   `sed -i 's|^XRAY_PORT=.*|XRAY_PORT=8443|' .env`, `ufw allow 8443/tcp`,
   `systemctl restart wiregate`. The panel rewrites the inbound on start.
2. Panel log shows `xray sync deferred: ... [Errno 30] Read-only file system`:
   `wiregate.service` runs with `ProtectSystem=full`, so `/usr/local/etc/xray`
   is read-only for the panel. Fix either way:
   * keep the stock path and grant write access:
     `sed -i '/^ProtectSystem=/a ReadWritePaths=/usr/local/etc/xray' /etc/systemd/system/wiregate.service`
   * or move the config: `XRAY_CONFIG_PATH=/root/Vpn/configs/xray/config.json`
     and point the xray unit at it.
   Then `systemctl daemon-reload && systemctl restart wiregate` and check
   `grep -m1 '"port"' "$XRAY_CONFIG_PATH"`.
3. `xray run -test` failures are logged before the panel refuses to restart Xray,
   so the previous (working) config keeps serving.

## Self-test: "Happ says connected but nothing loads"

One command checks the whole chain on the server and prints a verdict:

```bash
bash scripts/xray-selftest.sh
```

It verifies, in order:

1. `xray.service` is active and the socket is listening (`ss -ltn`);
2. the inbound really is VLESS + REALITY (a fresh install ships
   `{"inbounds": []}`, which serves nothing);
3. the public key derived from the server's `privateKey` — and that value is
   what every client must have in `pbk`; a mismatch is the classic
   "connected, no traffic" (the handshake falls back to the camouflage site,
   which is why `https://<ip>:<port>` in a browser shows, e.g., a Microsoft or
   Akamai page even when nothing else works);
4. the links the panel serves (`/api/devices/<id>/vless`) vs the running config:
   `pbk`, `sid`, `sni`, `security`, `flow`, port per device;
5. end to end: it starts a second Xray as a REALITY client on
   `127.0.0.1:10819`, opens a SOCKS proxy and fetches `api.ipify.org` through
   the tunnel. The public IP coming back proves the server + keys + link are
   all valid, i.e. the remaining problem is on the phone.

The verdict always prints a canonical `vless://` link built from the *running*
config, so it can be pasted into Happ even if the panel's copy has drifted.
If the panel link differs from it, `systemctl restart wiregate` re-pushes the
config from the stored secrets and the two agree again.

### Phone-side checklist (when the server self-test is green)

* In Happ the **selected** server must be the WireGate one. Happ happily keeps
  other subscriptions (e.g. "Auto select", "Germany – Frankfurt") and will
  route through whichever entry is highlighted — traffic then dies with the
  server being fine.
* Profile must show: port = `XRAY_PORT`, flow `xtls-rprx-vision`, TLS
  `reality`, SNI = `XRAY_SNI`, non-empty `PublicKey`, 8-hex `shortId`.
* Another VPN app / private DNS (`*.dns.google`, AdGuard) on the phone can
  break the tunnel: disable private DNS while testing.
* Test with `https://2ip.ru` — it must show the server IP.
