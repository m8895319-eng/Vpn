# REST API WireGate VPN

Базовый адрес: `/api`. Все эндпоинты, кроме `POST /api/auth/login` и `GET /health`,
требуют заголовок `Authorization: Bearer <JWT>`.

Полная интерактивная схема (в dev-режиме): `GET /api/docs` (Swagger UI).

## Auth

| Метод | Путь | Описание |
|---|---|---|
| POST | `/api/auth/login` | `{username,password}` → `{access_token,expires_in}` (rate-limited) |
| GET | `/api/auth/me` | профиль администратора |
| POST | `/api/auth/password` | `{current_password,new_password}` — смена, ревокация всех токенов |
| POST | `/api/auth/logout` | аудит-запись выхода |

## Users

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/users` | список с устройствами |
| POST | `/api/users` | `{name,email?,device_limit,device_name?,platform?}` → 201 |
| GET | `/api/users/{id}` | детали |
| PATCH | `/api/users/{id}` | `{name?,email?,device_limit?,note?,status?}` |
| DELETE | `/api/users/{id}` | 204 — каскадно удаляет устройства и пиров |
| POST | `/api/users/{id}/devices` | `{name,platform}` → 201 (проверка лимита) |

## Devices

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/devices` | все устройства |
| GET | `/api/devices/{id}` | детали (IP, handshake, трафик) |
| DELETE | `/api/devices/{id}` | 204 |
| POST | `/api/devices/{id}/block` | пир удаляется из интерфейса |
| POST | `/api/devices/{id}/unblock` | пир возвращается (409, если пользователь заблокирован) |
| POST | `/api/devices/{id}/regenerate` | новый ключевая пара, IP сохраняется |
| GET | `/api/devices/{id}/config` | скачивание `.conf` (text/plain, attachment) |
| GET | `/api/devices/{id}/qr` | `{png_base64: "data:image/png;base64,…"}` |

## Servers

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/servers` | список + живой статус локальной ноды |
| POST | `/api/servers` | регистрация ноды (`is_primary` — эндпоинт для конфигов) |
| PATCH | `/api/servers/{id}` | обновление |
| DELETE | `/api/servers/{id}` | удаление |

## System / settings

| Метод | Путь | Описание |
|---|---|---|
| GET | `/health` | **публичный**: `{status: ok|degraded|critical, wg, disk_ok,…}` (503 при деградации) |
| GET | `/api/dashboard` | `{system:{cpu_percent,ram…,uptime},vpn:{wg_up,users,devices,traffic…}}` |
| GET | `/api/metrics` | то же без агрегации |
| POST | `/api/system/sync` | принудительно восстановить пиров из БД |
| GET/PUT | `/api/settings` | DNS, порт, MTU, endpoint, keepalive; PUT применяет изменения к интерфейсу |
| GET/POST | `/api/backups` | список / создание бэкапа |
| GET | `/api/audit` | журнал действий (`?limit=`) |

## Коды ошибок

`400` валидация · `401` нет/истёк токен · `403` запрет (blocked) · `404` не найден ·
`409` конфликт состояния · `429` rate limit · `507` пул IP исчерпан
