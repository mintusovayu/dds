# Безопасность и сеть

## Security config

```json
{
  "security": {
    "headers_enabled": true,
    "trusted_proxies": ["127.0.0.1/32", "10.0.0.0/8"],
    "login_max_attempts": 5,
    "login_window_seconds": 900,
    "hsts_seconds": 31536000
  }
}
```

- `trusted_proxies` — CIDR, от которых принимаются
  `X-Real-IP`/`X-Forwarded-Proto`; `X-Forwarded-For` не
  используется для определения IP;
- `login_max_attempts=0` не отключает защиту по умолчанию: значение
  поднимается до 5. Явное отключение — только
  `DDS_ALLOW_INSECURE_LOGIN=1` для изолированной разработки;
- `headers_enabled=false` отключает CSP (остальные заголовки
  остаются).

## Security headers

Все HTTP-ответы получают:

```text
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
Referrer-Policy: same-origin
Permissions-Policy: geolocation=(), microphone=(), camera=()
Cross-Origin-Opener-Policy: same-origin
Content-Security-Policy: default-src 'self'; ...
```

При HTTPS (напрямую) добавляется:

```text
Strict-Transport-Security: max-age=31536000
```

## Auto-login by IP

IP auto-login is intended for ordinary users on trusted, static
DHCP-bound networks.  Admin accounts are never auto-authenticated:
even when an admin is present in `ip_user_map`, the middleware skips
the auto-login and redirects to the password form.  Admin actions
require an explicit password/step-up session.

This prevents a host that receives a former admin IP from inheriting
destructive maintenance/database rights.

## Canonical client IP

Приложение не доверяет клиентскому `X-Forwarded-For`.
Единственный источник IP:

1. `X-DDS-Client-IP` от локального supervisor;
2. `X-Real-IP` от доверенного reverse proxy
   (`security.trusted_proxies`);
3. иначе TCP peer.

nginx обязан:

```nginx
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For "";
```

Supervisor перезаписывает IP-заголовки; доверяет `X-Real-IP` только
от `DDS_TRUSTED_PROXY_CIDRS` (default loopback). Rate-limit,
auto-login и аудит используют один canonical IP.

## Reverse proxy

Рекомендуемая production-схема:

```text
client → nginx TLS :443 → DDS supervisor 127.0.0.1:8000
```

Пример:

```text
deploy/nginx/dds.conf
```

Важно:

- supervisor слушает `127.0.0.1` по умолчанию;
  не-loopback host принудительно заменяется, пока не задан
  `DDS_SUPERVISOR_ALLOW_REMOTE=1`;
- nginx передаёт `X-Forwarded-For` и `X-Forwarded-Proto`;
- `trusted_proxies` должен содержать адрес nginx;
- TLS завершается на nginx; DDS остаётся HTTP внутри.

## API authentication

Все маршруты `/api/*`, кроме probe-эндпоинтов `/api/healthz` и
`/api/readyz`, требуют валидную сессию (cookie или Bearer token).
Это касается поиска, документов, тегов, статусов, SSE и скачивания
файлов. Автологин по IP создаёт сессию до вызова API, поэтому
штатный браузерный сценарий не меняется.

Публичные probe-эндпоинты оставлены для балансировщика и мониторинга.

## Login rate limit

In-memory limiter по IP:

- по умолчанию **0 — ограничение отключено** (по явному требованию
  локального интерфейса);
- при `login_max_attempts > 0` — N неудачных попыток за 15 минут;
- успешный вход сбрасывает счётчик;
- при превышении — редирект на `/login` без проверки пароля.

Ограничение действует в рамках одного worker-процесса.

## Cookies

```text
HttpOnly
SameSite=Lax
Secure — при HTTPS/доверенном X-Forwarded-Proto
```

## Секреты

- `config.json` не включать в release;
- установщики записывают `password_hash` + `salt`, а не открытый
  `password`; ручной `password` допустим только для локальной разработки;
- пароли — через env `DDS_USER_<NAME>_PASSWORD` или
  `_PASSWORD_HASH`/`_PASSWORD_SALT`;
- `config.json` и `dds_base` — права только сервисной учётки;
- supervisor action token:

```bash
DDS_SUPERVISOR_ACTION_TOKEN=...
```

Токен обязателен для всех изменяющих `/api/bootstrap/*`, для
`/api/bootstrap/telemetry` и для полного `/api/bootstrap/status`
(log_tail, пути, backups). Публичный status отдаёт только
`ready/phase/worker_alive`.
Без токена supervisor работает, но admin-действия отвечают 403
(fail closed). Localhost не считается аутентификацией, потому что
nginx проксирует внешние запросы с `127.0.0.1`. В maintenance UI
токен вводится в поле «action token». Файл токена должен быть
доступен только сервисной учётке (`0600`/ограниченный ACL).

## Firewall

Открывать только:

```text
443/tcp  — HTTPS через reverse proxy
8000/tcp — только если DDS слушает локально/для пилота
```

RDP/SSH — отдельно, по политике.

## Проверка

```bash
python run.py --validate-config --config config.json
curl -I https://dds.example.local/
```

Ожидаемые заголовки:

```text
x-content-type-options: nosniff
x-frame-options: DENY
content-security-policy: ...
strict-transport-security: ...
```
