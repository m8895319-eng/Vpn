# Подключение устройств к WireGate VPN

Панель создаёт **отдельный конфиг на каждое устройство** (Users → пользователь →
**Config / QR**). Формат — стандартный WireGuard `.conf`, поэтому подходят
**официальные клиенты WireGuard** для всех платформ.

Общие данные для всех устройств одного аккаунта: адрес сервера (`Endpoint`),
DNS и «полный туннель» (`AllowedIPs = 0.0.0.0/0, ::/0`).

---

## 📱 Android

1. Установите **WireGuard** из Google Play / F-Droid.
2. В панели: пользователь → устройство → **Config / QR** → покажите QR-код.
3. В приложении: `+` → **Scan QR code** → разрешите камеру.
4. Включите переключатель туннеля (при первом запросе Android спросит VPN-разрешение).
5. Проверка: откройте браузер — внешний IP = IP вашего VPN-сервера.

> Альтернатива без камеры: *Import from file* → передайте скачанный `.conf` на телефон.

## 🍎 iOS (iPhone / iPad)

1. Установите **WireGuard** из App Store.
2. `+` → **Create from QR code** → отсканируйте QR из панели.
3. Включите туннель в списке конфигов (разрешение «Add VPN Config»).
4. Проверка: [2ip.ru](https://2ip.ru) показывает IP сервера.

## 🪟 Windows

1. Скачайте **WireGuard for Windows** с wireguard.com.
2. В панели скачайте `.conf` (**Download**).
3. Клиент → **Import tunnel from file…** → выберите файл.
4. Нажмите **Activate**. Значок в трее = состояние туннеля.
5. Для автозапуска: в настройках клиента включите *Run at startup*.

## 🍎 macOS

1. Установите **WireGuard** из App Store (или `brew install wireguard-wg`).
2. Скачайте `.conf` → в клиенте **Import tunnel(s) from file**.
3. **Activate** — в меню-баре появится盾-иконка.

## 🐧 Linux

```bash
# скачайте конфиг, затем:
sudo wg-quick up ./wiregate-10.66.0.2-laptop.conf   # поднять
sudo wg-quick down ./wiregate-10.66.0.2-laptop.conf # опустить
# или вручную:
sudo ip link add dev wg0 type wireguard
sudo wg set wg0 private-key ./client.key peer <SERVER_PUB> \
    endpoint <SERVER>:51820 allowed-ips 0.0.0.0/0,::/0 persistent-keepalive 25
sudo ip addr add 10.66.0.x/24 dev wg0 && sudo ip link set wg0 up
sudo ip route add default dev wg0
```

NetworkManager (GNOME/KDE): *VPN → WireGuard → Import* → выберите `.conf`.

---

## ⚡ Happ и Xray-клиенты (VLESS)

Альтернативный вход для клиентов на ядре Xray — **Happ** (Android, iOS, ПК, ТВ),
v2rayN, NekoRay/Throne, sing-box:

1. В панели: карточка устройства → вкладка **Happ / VLESS** → QR или
   **Copy Happ link**; либо **Settings → Happ subscription → Copy URL**
   (сразу все активные устройства).
2. В Happ: **+** → *Импорт из буфера* / *Сканировать QR* / *Добавить подписку*.
3. Подключиться → проверить внешний IP.

Это отдельный VLESS+REALITY-туннель на TCP (по умолчанию 443), работающий
параллельно с WireGuard, — подробности и настройки: [docs/happ.md](happ.md).

---

## Проверка после подключения

| Проверка | Как |
|---|---|
| Внешний IP | открыть 2ip.ru — должен быть IP VPN-сервера |
| Трафик идёт в туннель | `wg show` на клиенте: растёт `transfer` |
| DNS-утечки | dnsleaktest.com — DNS-серверы должны совпадать с провайдером VPN |
| Работа при обрыве | выключите/включите Wi-Fi — туннель переподключается сам (keepalive 25 c) |

## Частые вопросы

**Q: Можно ли одновременно несколько устройств?**
Да — лимит задаётся при создании пользователя (`device_limit`), для каждого
устройства панель создаёт свою пару ключей и свой IP.

**Q: Конфиг перестал работать после «New keys»?**
Ожидаемо: перевыпуск ключей отзывает старый. Скачайте/отсканируйте конфиг заново.

**Q: Что значит «Endpoint unreachable»?**
Сервер недоступен из вашей сети: проверьте порт (UDP 51820) и адрес в конфиге
(он указан в Servers → primary node).

**Q: Кнопка Block vs Delete?**
Block — временная блокировка (пир удаляется из интерфейса, данные сохраняются);
Delete — полное удаление пользователя/устройства и его ключей.
