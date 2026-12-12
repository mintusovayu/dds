# Безопасность

## Аутентификация

- пароли: PBKDF2-HMAC-SHA256, 100 000 итераций, random salt;
- сравнение `secrets.compare_digest`;
- слабые пароли отклоняются;
- сессии: random token, TTL, in-memory/shared auth store;
- cookies: `HttpOnly`, `SameSite=Lax`, `Secure` при HTTPS;
- logout удаляет все токены клиента и ставит auto-login opt-out.

## IP auto-login

Предназначен только для ordinary users в доверенной сети.

- IP map + allowed networks;
- admin **никогда** не получает сессию только по IP;
- admin требует пароль/step-up;
- `X-DDS-Client-IP` принимается только от supervisor с
  `X-DDS-Client-IP-Secret`; secret генерируется supervisor на процесс;
- `X-Real-IP` — только от `security.trusted_proxies`; для nginx/supervisor
  на loopback шаблон содержит `127.0.0.1/32`, иначе `Secure` cookie не ставится;
- `X-Forwarded-For` не используется для IP.

## Rate limiting

- ключ `username + client_ip`;
- `login_max_attempts` по умолчанию 5;
- `0` не отключает защиту, а поднимается до 5;
- отключение — только `DDS_ALLOW_INSECURE_LOGIN=1` для изолированной
  разработки;
- окно 900s; успешный вход сбрасывает счётчик.

## Авторизация

- `/api/*` — сессия;
- admin routes — `AdminSessionDep`;
- supervisor mutations — action token (`hmac.compare_digest`);
- fail-closed: без токена/сессии — 403/401;
- recovery UI скрыт для non-admin.

## Headers / CSRF

`SecurityHeadersMiddleware`:

- `X-Content-Type-Options: nosniff`;
- `X-Frame-Options: DENY`;
- `Referrer-Policy: same-origin`;
- `Permissions-Policy`;
- `COOP`;
- CSP (inline разрешён для текущего UI);
- HSTS при HTTPS;
- `Cache-Control: no-store`, `Vary: Cookie` для dynamic responses.

CSRF: SameSite=Lax + `OriginGuardMiddleware`; requests без Origin/Referer
не блокируются — остаточный риск, токен-механизма нет.

Supervisor direct responses дублируют nosniff/XFO/CSP/referrer.

## Ввод и пути

- document paths: realpath + commonpath + `..` check;
- archive: zip-slip protection;
- supervisor static: whitelist;
- uploads: size limit, basename, temp file;
- HTML: `escapeHtml` экранирует `& < > " '`; использовать для текста
  и атрибутов;
- никаких секретов в публичных ошибках/статусах.

## Секреты

- `config.json` ignored; не включать в release;
- installer пишет `password_hash` + `salt`, не plaintext;
- env `DDS_USER_<NAME>_PASSWORD_HASH/SALT`;
- supervisor token и client-IP secret — env/private file;
- `reports/cookies-*.txt` не публиковать.

## Проверки

`tests/test_security.py`, `tests/test_api_auth.py`,
`tests/test_supervisor_auth.py`, `tests/test_auto_login_security.py`,
`tests/test_admin_auto_login_step_up.py`.
