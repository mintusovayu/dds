"""
Модуль безопасности веб-интерфейса DDS.

Этот модуль содержит централизованные функции безопасности,
используемые в веб-слое (presentation layer) DDS. Модуль
объединяет ранее дублировавшиеся функции из ``lifespan.py``
и ``pages.py``.

Функции:

+-------------------------------+--------------------------------------+
| Функция                       | Назначение                         |
+===============================+======================================+
| ``is_safe_redirect_path()``   | Проверка безопасности пути для      |
|                               | редиректа. Предотвращает           |
|                               | open redirect-атаки.               |
+-------------------------------+--------------------------------------+
| ``should_use_secure_cookie()``| Определение необходимости флага     |
|                               | ``secure`` у cookie.              |
+-------------------------------+--------------------------------------+

Принципы:

- Модуль находится в presentation layer и не содержит бизнес-логики.
- Модуль не зависит от конкретных компонентов приложения
  (``SearchEngine``, ``ScanOrchestrator`` и т.д.).
- Функции модуля являются чистыми: не имеют побочных эффектов,
  не изменяют входные данные.
- Модуль использует только стандартные библиотеки.

Безопасность редиректов:

Функция ``is_safe_redirect_path`` предотвращает open redirect-атаки,
принимая только относительные пути, начинающиеся с ``/`` и не
содержащие схемы URL. Это единая точка проверки, используемая
всеми компонентами веб-слоя.

Использование:

.. code-block:: python

    from dds_web.security import (
        is_safe_redirect_path,
        should_use_secure_cookie,
    )

    # Проверка пути редиректа
    if is_safe_redirect_path(next_path):
        redirect(next_path)

    # Определение флага secure cookie
    secure = should_use_secure_cookie(request)
"""

from __future__ import annotations

import hmac
import ipaddress
import os
import threading
import time
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SecuritySettings:
    """Настройки безопасности из секции ``security`` config.json."""

    headers_enabled: bool = True
    trusted_proxies: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...] = ()
    login_max_attempts: int = 5
    login_window_seconds: int = 900
    hsts_seconds: int = 31536000
    csp: str = (
        "default-src 'self'; "
        "img-src 'self' data: blob:; "
        "style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline'; "
        "connect-src 'self' ws: wss:; "
        "object-src 'none'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )


def parse_security_settings(config: dict[str, Any]) -> SecuritySettings:
    """Парсит и валидирует секцию ``security``."""
    raw = config.get("security") or {}
    if not isinstance(raw, dict):
        raise ValueError("security должен быть объектом.")
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    values = raw.get("trusted_proxies", [])
    if not isinstance(values, list):
        raise ValueError("security.trusted_proxies должен быть списком CIDR.")
    for value in values:
        try:
            networks.append(ipaddress.ip_network(str(value), strict=False))
        except ValueError as exc:
            raise ValueError(f"Некорректный trusted proxy CIDR: {value}") from exc
    try:
        max_attempts = int(raw.get("login_max_attempts", 5))
        window = int(raw.get("login_window_seconds", 900))
        hsts = int(raw.get("hsts_seconds", 31536000))
    except (TypeError, ValueError) as exc:
        raise ValueError("security login/hsts значения должны быть целыми.") from exc
    if max_attempts < 0 or window <= 0 or hsts < 0:
        raise ValueError("security login/hsts значения вне допустимого диапазона.")
    if max_attempts == 0 and os.environ.get("DDS_ALLOW_INSECURE_LOGIN") != "1":
        # Never disable brute-force protection by accident. An explicit
        # opt-in is required for isolated local development.
        max_attempts = 5
    return SecuritySettings(
        headers_enabled=bool(raw.get("headers_enabled", True)),
        trusted_proxies=tuple(networks),
        login_max_attempts=max_attempts,
        login_window_seconds=window,
        hsts_seconds=hsts,
        csp=str(raw.get("csp") or SecuritySettings.csp),
    )


def _client_host(request: Any) -> str:
    return str(getattr(getattr(request, "client", None), "host", "") or "")


def is_trusted_proxy(host: str, settings: SecuritySettings | None) -> bool:
    if settings is None or not host:
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(address in network for network in settings.trusted_proxies)


_LOOPBACK_HOSTS = {"127.0.0.1", "::1"}
_INTERNAL_CLIENT_IP_HEADER = "X-DDS-Client-IP"


def _valid_ip(value: str) -> str:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return ""


def client_ip(request: Any, settings: SecuritySettings | None = None) -> str:
    """Returns a canonical client IP.

    The application never trusts client-supplied ``X-Forwarded-For``.
    It accepts only:

    - ``X-DDS-Client-IP`` from the local supervisor/loopback;
    - ``X-Real-IP`` from a configured trusted reverse proxy;
    - otherwise the direct peer address.
    """
    direct = _client_host(request)
    headers = getattr(request, "headers", {}) or {}
    if direct in _LOOPBACK_HOSTS:
        expected = os.environ.get("DDS_SUPERVISOR_CLIENT_IP_SECRET", "")
        supplied = str(headers.get("X-DDS-Client-IP-Secret", "") or "")
        if os.environ.get("DDS_SUPERVISOR_CHILD") == "1" and not expected:
            return direct
        if expected and not hmac.compare_digest(supplied, expected):
            return direct
        internal = _valid_ip(str(headers.get(_INTERNAL_CLIENT_IP_HEADER, "") or ""))
        if internal:
            return internal
    if is_trusted_proxy(direct, settings):
        real = _valid_ip(str(headers.get("X-Real-IP", "") or ""))
        if real:
            return real
    return direct


def request_is_https(request: Any, settings: SecuritySettings | None = None) -> bool:
    """HTTPS напрямую или X-Forwarded-Proto от trusted proxy."""
    scheme = str(getattr(getattr(request, "url", None), "scheme", "") or "")
    if scheme == "https":
        return True
    direct = _client_host(request)
    if not is_trusted_proxy(direct, settings):
        return False
    forwarded = str(getattr(request, "headers", {}).get("X-Forwarded-Proto", "") or "")
    return forwarded.lower() == "https"


class LoginRateLimiter:
    """Потокобезопасный in-memory limiter попыток входа."""

    def __init__(self, max_attempts: int = 5, window_seconds: int = 900) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> list[float]:
        values = [
            stamp for stamp in self._failures.get(key, []) if now - stamp < self.window_seconds
        ]
        if values:
            self._failures[key] = values
        else:
            self._failures.pop(key, None)
        return values

    def allowed(self, key: str) -> bool:
        if self.max_attempts <= 0:
            return True
        now = time.monotonic()
        with self._lock:
            return len(self._prune(key, now)) < self.max_attempts

    def record_failure(self, key: str) -> None:
        if self.max_attempts <= 0:
            return
        now = time.monotonic()
        with self._lock:
            values = self._prune(key, now)
            values.append(now)
            self._failures[key] = values

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


def _scope_is_https(scope: Any, settings: SecuritySettings) -> bool:
    """HTTPS directly or X-Forwarded-Proto from a trusted proxy."""
    if str(scope.get("scheme", "")) == "https":
        return True
    client = scope.get("client")
    peer = str(client[0]) if client else ""
    if not is_trusted_proxy(peer, settings):
        return False
    headers = {
        key.decode("latin-1").lower(): value.decode("latin-1")
        for key, value in scope.get("headers", [])
    }
    return headers.get("x-forwarded-proto", "").lower() == "https"


class SecurityHeadersMiddleware:
    """Добавляет базовые security headers к HTTP-ответам."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        app_state = getattr(scope.get("app"), "state", None)
        settings = getattr(app_state, "security_settings", None) or SecuritySettings()

        async def send_with_headers(message: Any) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                values = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"same-origin"),
                    (b"permissions-policy", b"geolocation=(), microphone=(), camera=()"),
                    (b"cross-origin-opener-policy", b"same-origin"),
                ]
                if settings.headers_enabled:
                    values.extend(
                        [
                            (b"content-security-policy", settings.csp.encode("utf-8")),
                        ]
                    )
                if _scope_is_https(scope, settings) and settings.hsts_seconds > 0:
                    values.append(
                        (
                            b"strict-transport-security",
                            f"max-age={settings.hsts_seconds}".encode("ascii"),
                        )
                    )
                if not str(scope.get("path", "")).startswith("/static"):
                    values.extend(
                        [
                            (b"cache-control", b"no-store"),
                            (b"vary", b"Cookie"),
                        ]
                    )
                existing = {key.lower() for key, _ in headers}
                headers.extend((key, value) for key, value in values if key not in existing)
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


# ----------------------------------------------------------------------
# Безопасность редиректов
# ----------------------------------------------------------------------


def is_safe_redirect_path(path: str) -> bool:
    """Проверяет, что путь безопасен для редиректа.

    Предотвращает open redirect-атаки, принимая только относительные
    пути, начинающиеся с ``/`` и не содержащие схемы URL.

    Операции:

    +----+-----------------------------------------------------+
    | №  | Описание                                            |
    +====+=====================================================+
    | 1  | Проверка типа: ``path`` должен быть строкой.        |
    +----+-----------------------------------------------------+
    | 2  | Проверка непустоты: ``path`` не должен быть         |
    |    | пустой строкой.                                     |
    +----+-----------------------------------------------------+
    | 3  | Проверка начала с ``/``: путь должен начинаться     |
    |    | с символа ``/`` (относительный путь).               |
    +----+-----------------------------------------------------+
    | 4  | Проверка отсутствия ``//``: путь не должен          |
    |    | начинаться с ``//`` (protocol-relative URL).        |
    +----+-----------------------------------------------------+
    | 5  | Проверка отсутствия ``/\\``: путь не должен         |
    |    | начинаться с ``/\\`` (обход в Windows).             |
    +----+-----------------------------------------------------+
    | 6  | Проверка первого сегмента: первый сегмент пути      |
    |    | (между первым и вторым ``/``) не должен             |
    |    | содержать символ ``:`` (схема URL).                |
    +----+-----------------------------------------------------+
    | 7  | Возврат ``True``, если все проверки пройдены.       |
    +----+-----------------------------------------------------+

    Безопасные пути:

    +--------------------------------------+-------------------------+
    | Путь                                 | Результат               |
    +======================================+=========================+
    | ``/``                                | ``True`` (безопасный)   |
    +--------------------------------------+-------------------------+
    | ``/admin``                           | ``True`` (безопасный)   |
    +--------------------------------------+-------------------------+
    | ``/search?q=test``                   | ``True`` (безопасный)   |
    +--------------------------------------+-------------------------+
    | ``/document/abc123``                 | ``True`` (безопасный)   |
    +--------------------------------------+-------------------------+

    Небезопасные пути:

    +--------------------------------------+-------------------------+
    | Путь                                 | Результат               |
    +======================================+=========================+
    | ``https://evil.com``                 | ``False``               |
    +--------------------------------------+-------------------------+
    | ``//evil.com``                       | ``False``               |
    +--------------------------------------+-------------------------+
    | ``http://evil.com/path``             | ``False``               |
    +--------------------------------------+-------------------------+
    | ``/\\evil.com``                      | ``False``               |
    +--------------------------------------+-------------------------+
    | ``javascript:alert(1)``              | ``False``               |
    +--------------------------------------+-------------------------+
    | ``""`` (пустая строка)               | ``False``               |
    +--------------------------------------+-------------------------+
    | ``None``                             | ``False``               |
    +--------------------------------------+-------------------------+

    Примечание:
        Функция является централизованной точкой проверки путей
        редиректа. Все компоненты веб-слоя (``lifespan.py``,
        ``pages.py``, ``api.py``) должны использовать эту функцию
        вместо собственных реализаций.

        Функция заменяет приватные функции ``_is_safe_redirect_path``,
        которые ранее были определены в ``lifespan.py`` и ``pages.py``.

    Args:
        path: Путь для проверки. Может быть строкой или ``None``.

    Returns:
        ``True``, если путь безопасен для редиректа.
        ``False`` в противном случае.
    """
    # Проверка типа и непустоты
    if not path or not isinstance(path, str):
        return False

    # Путь должен начинаться с "/" (относительный путь)
    if not path.startswith("/"):
        return False

    # Путь не должен начинаться с "//" (protocol-relative URL)
    if path.startswith("//"):
        return False

    # Путь не должен начинаться с "/\" (обход в Windows)
    if path.startswith("/\\"):
        return False

    # Первый сегмент пути не должен содержать ":" (схема URL)
    first_segment = path.split("/", 2)[1] if len(path) > 1 else ""
    return ":" not in first_segment


# ----------------------------------------------------------------------
# Безопасность cookie
# ----------------------------------------------------------------------


def should_use_secure_cookie(request: Any, settings: SecuritySettings | None = None) -> bool:
    """Определяет, нужно ли устанавливать флаг ``secure`` у cookie.

    Флаг ``secure`` гарантирует, что cookie передаётся только
    по защищённому соединению (HTTPS). Это предотвращает перехват
    сессионного токена при передаче по незашифрованному каналу.

    Операции:

    +----+-----------------------------------------------------+
    | №  | Описание                                            |
    +====+=====================================================+
    | 1  | Проверка заголовка ``X-Forwarded-Proto``. Если      |
    |    | значение равно ``"https"`` (без учёта регистра)     |
    |    | → возврат ``True``. Это покрывает случай,           |
    |    | когда приложение работает за обратным прокси         |
    |    | (nginx, Caddy, AWS ALB), и прокси передаёт          |
    |    | оригинальный протокол через заголовок.              |
    +----+-----------------------------------------------------+
    | 2  | Проверка схемы запроса: если ``request.url.scheme`` |
    |    | равно ``"https"`` → возврат ``True``.               |
    |    | Это покрывает случай, когда приложение работает     |
    |    | напрямую за HTTPS без прокси.                       |
    +----+-----------------------------------------------------+
    | 3  | Если ни одна проверка не сработала → возврат        |
    |    | ``False``. Приложение работает за HTTP,             |
    |    | и флаг ``secure`` не устанавливается.               |
    +----+-----------------------------------------------------+

    Примечание:
        Функция принимает объект запроса как ``Any``, чтобы не
        создавать жёсткую зависимость от конкретного фреймворка.
        Ожидается, что объект имеет:

        +-------------------------------+----------------------------------+
        | Атрибут                       | Описание                         |
        +===============================+==================================+
        | ``headers``                   | Словарь заголовков запроса.      |
        +-------------------------------+----------------------------------+
        | ``url.scheme``                | Схема запроса (``"http"``        |
        |                               | или ``"https"``).                |
        +-------------------------------+----------------------------------+

        В FastAPI этим требованиям удовлетворяет объект
        ``fastapi.Request``.

        Порядок проверок: сначала проверяется заголовок
        ``X-Forwarded-Proto``, так как он наиболее точно отражает
        оригинальный протокол клиента при работе за прокси.
        Если заголовок отсутствует или не равен ``"https"``,
        проверяется схема запроса напрямую.

    Пример использования:

    .. code-block:: python

        secure = should_use_secure_cookie(request)
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            httponly=True,
            samesite="lax",
            secure=secure,
            max_age=session_ttl,
            path="/",
        )

    Args:
        request: HTTP-запрос. Ожидается объект с атрибутами
            ``headers`` и ``url.scheme``. В FastAPI это
            ``fastapi.Request``.

    Returns:
        ``True``, если соединение защищено (HTTPS).
        ``False`` в противном случае.
    """
    if settings is None:
        # Совместимость со старыми вызовами без конфигурации:
        # доверяем X-Forwarded-Proto (так было до trusted proxies).
        forwarded = str(getattr(request, "headers", {}).get("X-Forwarded-Proto", "") or "")
        if forwarded.lower() == "https":
            return True
        return str(getattr(getattr(request, "url", None), "scheme", "")) == "https"
    return request_is_https(request, settings)
