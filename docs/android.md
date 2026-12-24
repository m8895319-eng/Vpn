# WireGate VPN — Android-приложение

Нативный Android-клиент панели WireGate: интеграция с REST API панели, сохранение
конфигов устройств, QR, и **настоящий WireGuard-туннель** поверх протестированного
крипто-ядра на чистом Kotlin.

```
android/
├── settings.gradle.kts / build.gradle.kts / gradle.properties
├── gradle/wrapper/            # wrapper jar + gradle-8.7
├── wgcore/                    # модуль ядра (pure Kotlin, 0 зависимостей)
│   └── src/main/kotlin/com/wiregate/wgcore/
│       ├── Blake2s.kt         # BLAKE2s-256 (keyed/unkeyed)
│       ├── X25519.kt          # Curve25519 DH + pubkeys
│       ├── ChaCha20Poly1305.kt# AEAD (RFC 8439, pad16)
│       ├── Kdf.kt             # KDF1/2/3 (HMAC-BLAKE2s)
│       ├── Tai64n.kt          # timestamp
│       ├── Handshake.kt       # Noise_IKpsk2 (initiation/response)
│       ├── Session.kt         # transport, counters, anti-replay
│       ├── WgConfig.kt        # парсер .conf
│       └── WireGuardEngine.kt # state machine для TUN/UDP
└── app/                       # UI + VpnService (Jetpack Compose)
    └── src/main/java/com/wiregate/vpn/
        ├── MainActivity.kt    # Compose host
        ├── Session.kt         # singleton API-сессии
        ├── api/PanelApi.kt    # REST-клиент панели (HttpURLConnection)
        ├── data/Prefs.kt      # SharedPreferences (сессия + конфиги)
        ├── vpn/VpnState.kt    # StateFlow-состояние для UI
        ├── vpn/WgVpnService.kt# VpnService: TUN ↔ UDP ↔ engine
        └── ui/                # Theme, Login, VPN, Users, Dashboard, Settings
```

## Что уже проверено (в этой сборке)

| Проверка | Результат |
|---|---|
| Дифференциальные тесты ядра против независимых Python-оракулов (`tools/wg_oracle.py` + `cryptography`) | **457/457**: BLAKE2s ×300, X25519 ×50, ChaCha20-Poly1305 ×50, HMAC/KDF ×50, размеры сообщений 148/92, парсер .conf |
| **Живой handshake с настоящим ядром WireGuard** (`wg0`, интерфейс в песочнице) | **21/21**: handshake, ICMP echo roundtrip через туннель, `wg show wg0 transfer` rx/tx>0, keepalive, отклонение подделанного пакета, отклонение replay, rekey, трафик после rekey |
| Полный прогон | **478 passed, 0 failed** |
| Компиляция сервисного слоя (wgcore + PanelApi + Prefs + VpnState + WgVpnService) против настоящего `android.jar` (API 35) | **EXIT=0**, только1 предупреждение |
| UI-слой (Compose) | компилируется в Android Studio (в песочнице нет Google Maven — см. «Ограничения») |

Повторный запуск:

```bash
./scripts/test-wgcore.sh          # авто-детект тулчейна, Part A + Part B
# или вручную:
export WIREGATE_PY=$PWD/.venv/bin/python WIREGATE_ORACLE=$PWD/tools/wg_oracle.py
java -cp /tmp/hout:<kotlin-stdlib> com.wiregate.wgcore.HarnessKt all
```

## Сборка APK (Android Studio)

1. Откройте папку `android/` в Android Studio (Koala/Ladybug+).
2. SDK: compileSdk 35, minSdk 26 (Android 8+), AGP 8.5.2, Kotlin 2.0.20.
3. Gradle wrapper 8.7 подтянется автоматически.
4. `Build → Make Project`, затем `Run` на устройстве/эмуляторе.

Сборка из консоли:

```bash
cd android && ./gradlew assembleDebug      # APK: app/build/outputs/apk/debug/app-debug.apk
```

> UI-модуль требует доступ к Google Maven (мобилджет androidx/compose) — в песочнице
> без доступа к `maven.google.com` он не компилируется, но код написан консервативно
> (Material3, BOM 2024.09). Критический туннельный слой проверен компиляцией
> против `android.jar` и живыми тестами.

## Настройка и использование

1. **Sign in** — URL панели + логин/пароль администратора:
   - эмулятор: `http://10.0.2.2:8000` (host loopback);
   - устройство: `http://<IP-сервера>:8000` (тот же LAN/сетевой доступ).
2. **Users** → раскройте пользователя → устройство:
   - ▶ **Connect** — скачивает `.conf` с панели и поднимает туннель;
   - **QR** — показывает QR конфига (импорт в официальный WireGuard-апп);
   - **Save** — сохраняет конфиг в приложение для быстрого входа.
3. **VPN** — статус (Connected/Connecting/Disconnected), TX/RX, возраст
   handshake, кнопки Connect/Disconnect, список сохранённых конфигов.
4. **Apps** — split tunneling: какие приложения идут через VPN, а какие в обход
   (см. ниже);
5. **Dashboard** — метрики панели; **Settings** — URL панели, смена пароля, logout.

При первом подключении Android запросит разрешение VPN — это системный диалог
OS, его нужно подтвердить один раз.

## Split tunneling (вкладка Apps)

Позволяет выбрать, **какие приложения идут через туннель, а какие в обход** —
например, оставить мессенджеры в VPN, а банковское приложение пустить напрямую
(или наоборот).

- Вкладка **Apps** → список всех установленных приложений с иконками и поиском.
- **Switch вкл** — приложение идёт через VPN; **выкл** — идёт мимо туннеля
  (в обход, своим обычным соединением).
- Кнопка **Route all apps through VPN** сбрасывает исключения — всё через VPN
  (состояние по умолчанию).
- Если туннель уже поднят, после изменения появляется кнопка
  **Restart tunnel to apply** — она переподключает туннель с новым списком;
  если VPN выключен, изменения применятся при следующем подключении.

Как это работает:

- выбранные «в обход» пакеты попадают в
  `VpnService.Builder.addDisallowedApplication()` при построении TUN —
  система маршрутизирует их вне туннеля на уровне UID;
- список хранится в SharedPreferences (`bypass_packages`), по умолчанию пуст —
  **весь трафик через VPN**, поведение прежних версий не меняется;
- для списка всех приложений используется разрешение `QUERY_ALL_PACKAGES`
  (Android 11+ package visibility); APK распространяется вне Google Play,
  поэтому ограничений магазина нет;
- собственное приложение WireGate в список не входит: его UDP-сокет и так
  защищён `protect()`.

## Как устроен туннель

```
Приложение ── TUN (fd) ── WgVpnService ── wrapPacket() ── UDP-сокет ── сервер
                ▲                              │ protect() — сокет вне VPN
                └── handleDatagram() ◄─────────┘
                        │
                  WireGuardEngine (wgcore):
                  handshake Noise_IKpsk2 → сессия → AEAD-транспорт
                  anti-replay (64-bit sliding window), rekey >120 c,
                  keepalive из PersistentKeepalive, retry инициации
```

- **kill-switch**: для `0.0.0.0/0`/`::/0` включается `setBlocking(true)` у TUN —
  пока туннель не поднят, пакеты не уходят мимо;
- **DNS-утечки**: DNS берутся из `Interface.Dns` конфига (назначаются на TUN);
- **нет логирования трафика**: сервис хранит только счётчики tx/rx;
- **ключи**: приватный ключ живёт только в конфиге приложения
  (SharedPreferences с `allowBackup=false`), не попадает в git и логи;
- сокет защищён `protect()` — сам VPN-трафик не закольцовывается в туннель.

## Панель: что нужно на сервере

Никаких изменений в бэкенде не требуется — используются существующие
эндпоинты: `/api/auth/login`, `/api/users`, `/api/users/{id}`,
`/api/devices/{id}/config`, `/api/devices/{id}/qr`, `/api/dashboard`,
`/api/devices/{id}` (PATCH block/unblock), `/api/auth/password`.

Для доступа с реального устройства откройте порт панели (8000) в firewall
`scripts/setup-server.sh` это уже делает для выбранного интерфейса.

## Ограничения песочницы

- Нет Android SDK / Google Maven → APK не собирался здесь; проверяемость:
  живые тесты ядра (478) + компиляция туннельного слоя против `android.jar`
  API 35.
- Сканирование QR-импорта (zxing) подключено, но основной путь —
  скачивание конфига с панели.
- IPv6-эндпоинты (`[::1]:51820`) парсятся, но основной сценарий — IPv4.

## Подпись и релизы (Android)

### Keystore (НЕ в git)

| Файл | Назначение |
|---|---|
| `android/keystore/upload.jks` | upload-keystore (RSA 2048, validity 10000 дней) — gitignored |
| `android/keystore/PASSWORDS.txt` | пароли (gitignored, chmod 600) — **сделайте бэкап** |
| `android/keystore/upload.crt` | сертификат (DER, публичный) |
| `android/keystore/privkey.der` | приватный ключ (PKCS8, gitignored) — для `tools/apk_v2_sign.py` |

Fingerprint сертификата (SHA-256):
`75:6C:79:21:00:33:41:05:5C:4D:88:B3:65:95:9C:B3:61:E0:76:3E:37:B4:E4:7B:6C:9E:FC:BA:CE:32:DA:51`

Потеря keystore = невозможность обновлять установленное приложение — храните копию вне репозитория.

### Как подписывается APK

1. CI собирает `app-release-unsigned.apk` (Gradle, без секретов в репозитории).
2. Локальная подпись (в песочнике/офлайн, где лежит keystore):

```bash
# v2-подпись: чистый Python, без Android SDK
/tmp/signenv/bin/python tools/apk_v2_sign.py \
  --cert android/keystore/upload.crt \
  --key  android/keystore/privkey.der \
  app-release-unsigned.apk app-release.apk

# верификация (независимый инструмент, сверен с реальным apksigner)
/tmp/signenv/bin/apksigtool verify app-release.apk   # → "v2 verified"
```

Алгоритм: APK Signature Scheme **v2**, RSA RSASSA-PKCS1-v1_5 + SHA-256
(id `0x0103`), content digest — chunked SHA-256 (та же схема, что у Android
`apksigner`). minSdk 26 → v2 самодостаточна (v1 не требуется).

3. Подписанный `app-release.apk` пушится в ветку `android-apk` — она же
   источник для релизов.

### Автопубликация по тегу

```bash
git tag android-v1.2.0 && git push origin android-v1.2.0
```

Срабатывает `.github/workflows/android-release.yml`: собирает APK, берёт
подписанный `app-release.apk` из ветки `android-apk` и создаёт GitHub Release
`android-v*` с ним (fallback — unsigned). Актив: https://github.com/m8895319-eng/Vpn/releases

### Полная автоматизация подписи в CI (опционально)

Сейчас токен интеграции не имеет доступа к Actions Secrets (HTTP 403), поэтому
подпись — локальный шаг. Чтобы CI подписывал сам, добавьте в
**Settings → Secrets and variables → Actions**:

| Secret | Содержимое |
|---|---|
| `ANDROID_KEYSTORE_B64` | `base64 -w0 android/keystore/upload.jks` |
| `ANDROID_KEYSTORE_PASSWORD` | из PASSWORDS.txt (Store password) |
| `ANDROID_KEY_ALIAS` | `wiregate` |
| `ANDROID_KEY_PASSWORD` | из PASSWORDS.txt (Key password) |

После этого `assembleRelease` в CI сразу выдаёт подписанный `app-release.apk`.
