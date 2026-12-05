# Этап 6. Security и network

Дата: 2026-11-23

## 1. Результат

Реализовано:

- security headers для всех HTTP-ответов;
- CSP;
- HSTS при HTTPS;
- trusted proxies;
- X-Forwarded-For/Proto только от доверенных сетей;
- login rate limiting;
- secure cookies через trusted proxy;
- security-конфигурация и валидация;
- reverse proxy/TLS шаблон;
- документация.

## 2. Security headers

Добавлен middleware:

```text
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
Referrer-Policy: same-origin
Permissions-Policy: geolocation=(), microphone=(), camera=()
Cross-Origin-Opener-Policy: same-origin
Content-Security-Policy: default-src 'self'; ...
```

При HTTPS:

```text
Strict-Transport-Security: max-age=31536000
```

Проверка реального `/login`:

```text
x-content-type-options: nosniff
x-frame-options: DENY
referrer-policy: same-origin
permissions-policy: geolocation=(), microphone=(), camera=()
content-security-policy: default-src 'self'; ...
```

## 3. Trusted proxies

Секция:

```json
"security": {
  "trusted_proxies": ["127.0.0.1/32", "10.0.0.0/8"]
}
```

Правила:

- `X-Forwarded-For` учитывается только если непосредственный
  клиент входит в trusted proxies;
- `X-Forwarded-Proto` — так же;
- иначе используется прямой IP и схема запроса.

Это исправляет прежнее доверие произвольному
`X-Forwarded-Proto`.

## 4. Login rate limit

Добавлен `LoginRateLimiter`:

```json
"login_max_attempts": 5,
"login_window_seconds": 900
```

- 5 неудачных попыток за 15 минут;
- успешный вход сбрасывает счётчик;
- `0` отключает limiter;
- счётчик по IP клиента;
- in-memory (single worker).

## 5. Reverse proxy / TLS

Добавлено:

```text
deploy/nginx/dds.conf
docs/security.md
```

Схема:

```text
client → nginx :443 TLS → DDS supervisor 127.0.0.1:8000
```

Nginx:

- TLS 1.2/1.3;
- X-Forwarded-For;
- X-Forwarded-Proto;
- HSTS;
- `proxy_buffering off` для SSE;
- `client_max_body_size 110m`.

DDS остаётся HTTP внутри; TLS завершается на nginx.

## 6. Config

Добавлено:

```json
"security": {
  "headers_enabled": true,
  "trusted_proxies": [],
  "login_max_attempts": 5,
  "login_window_seconds": 900,
  "hsts_seconds": 31536000
}
```

Preflight проверяет CIDR, числа и диапазоны.

## 7. Тесты

Добавлены:

```text
test_security_settings_parse_and_trusted_proxy
test_login_rate_limiter
test_security_headers_middleware
test_security_config_rejects_bad_proxy
```

Результат:

```text
unit/API .................................. 996 passed, 2 warnings
smoke ..................................... 41 passed
ruff ...................................... passed
mypy ...................................... 196 files, strict
```

Smoke включает фактический запуск приложения и Chromium,
поэтому CSP/headers/UI проверены в реальном стеке.

## 8. Реальная проверка

DDS перезапущен:

```text
DDS_BUILD_HASH=phase6-security-2026-11-23
/healthz          200 ready
startup           26,9 с
login             200
search "гидро"    30 документов
```

## 9. Ограничения

- Native TLS в supervisor не реализован; production TLS —
  через nginx/reverse proxy (шаблон добавлен).
- Rate limiter in-memory: при multi-worker счётчики не общие.
- Auto-login за прокси требует корректного `trusted_proxies`.
- Windows firewall/ACL требует отдельного deployment-smoke.
- CSP использует `unsafe-inline` из-за inline-скриптов/стилей
  текущего UI; для строгого CSP нужен отдельный refactor.

## 10. Готовность к этапу 7

Этап 6 закрыт:

- security headers работают;
- CSP/HSTS;
- trusted proxy;
- rate limit;
- config validation;
- reverse proxy шаблон;
- документация;
- тесты и реальный smoke.

**К этапу 7 — observability — готов.**
