"""
Маршруты страниц веб-интерфейса DDS.

Этот модуль содержит маршруты для серверного рендеринга HTML-страниц
веб-интерфейса. Используется Jinja2 для шаблонизации и минимальный
JavaScript для интерактивности.

Рефакторинг интерфейса:
Все ранее отдельные страницы (``/search``, ``/document/{doc_id}``,
``/scan``, ``/modules``, ``/admin``) объединены в единый интерфейс
``main.html``, реализованный в стиле Visual Studio Code.
Роут ``/`` рендерит ``main.html`` — единую страницу с вкладками,
фильтрами, панелью настроек и панелью статуса.

Асинхронная модель (Фаза 4):
Все обработчики являются асинхронными (``async def``). Блокирующие
операции (чтение из БД, чтение из файловой системы, хеширование
пароля) выполняются через ``run_in_executor`` с ``api_executor``
для предотвращения блокировки event loop и обеспечения
обработки нескольких запросов параллельно.

Разделение пулов потоков (скорректированный план):
Все блокирующие операции веб-запросов выполняются через
``deps.api_executor`` вместо дефолтного пула потоков. Это
предотвращает конкуренцию между веб-запросами и фоновым
сканированием за потоки.

Таймауты блокирующих операций (скорректированный план):
Критичные блокирующие операции обёрнуты в ``run_with_timeout``
из ``dds_core.application.timeout_guard``. При срабатывании
таймаута публикуется событие ``OperationTimedOut`` на уровне
WARNING, а клиенту возвращается HTTP 504.

+-------------------------------+--------------------------------------+
| Операция                      | Дескриптор таймаута                  |
+===============================+======================================+
| Хеширование пароля при входе  | ``auth.login``                       |
+-------------------------------+--------------------------------------+

Опциональная шина событий в ``APIContext``
(скорректированный план по типизации):

``APIContext.event_bus`` имеет тип ``IEventBus | None``: в тестах
и сценариях, где шина не требуется, допускается ``None``. В
production-пути ``lifespan.py`` всегда передаёт полноценную шину.
Обработчики, использующие ``run_with_timeout(event_bus=...)``,
обязаны проверить наличие шины явно и вернуть HTTP 503 при её
отсутствии — это устраняет неконтролируемый ``AttributeError``
и корректно сужает тип для статического анализа.

Аутентификация:
Все страницы, кроме /login, защищены зависимостью LoginRequiredDep.
При отсутствии валидной сессии пользователь перенаправляется на
/login с параметром next для возврата на исходную страницу.

Автологин по IP-адресу (расширение):
Для развёртывания в сети с доверенным доступом (MAC-whitelist на
роутере, статический DHCP binding) поддерживается автологин по
IP-адресу через middleware ``auto_login_middleware``
(см. ``dds_web/auto_login.py``). Модуль ``pages.py`` обеспечивает
opt-out механизм:

- ``logout_submit`` устанавливает cookie
  ``AUTO_LOGIN_OPT_OUT_COOKIE_NAME`` с TTL из
  ``core_config.AUTO_LOGIN_OPT_OUT_TTL_SECONDS`` (8 часов).
  Наличие этой cookie заставляет middleware пропускать автологин:
  пользователь, нажавший «Выйти», остаётся неавторизованным
  в течение указанного интервала.
- ``login_submit`` удаляет opt-out cookie после успешного
  ручного входа. Это возвращает автологин в активное состояние
  и позволяет пользователю работать под своим аккаунтом на
  общем устройстве, даже если оно привязано к другому IP.

Подробности см. в docstring ``dds_web/auth.py`` и
``dds_web/auto_login.py``.

Скрытие навигации:
Страница входа ``/login`` передаёт в контекст шаблона флаг
``hide_nav=True``. Это сигнализирует базовому шаблону ``base.html``
не рендерить элементы навигации (Activity Bar, Sidebar, Tab Bar).
Остальные страницы флаг не передают — базовый шаблон трактует
отсутствие переменной как falsy и рендерит навигацию.

Build hash для cache-busting (Фаза 6, ADR-006):
Короткий идентификатор сборки передаётся во все шаблоны через
``templates.env.globals["build_hash"]`` — это устраняет
необходимость явной передачи ``build_hash`` в ``context={...}``
каждого вызова ``TemplateResponse``. Значение используется
в шаблонах для cache-busting статических ресурсов
(``?v={{ build_hash }}`` у ``<script>`` и ``<link rel="stylesheet">``).
Приоритет источников: env-переменная ``DDS_BUILD_HASH`` → короткий
git-хеш ``HEAD`` → ``"dev"``. Регистрация выполняется один раз
при импорте модуля.

Безопасность:
- Защита от open redirect: параметр next проверяется функцией
  ``is_safe_redirect_path`` из ``dds_web/security.py`` перед
  использованием в редиректе.
- Cookie устанавливаются с флагами ``httponly=True``,
  ``samesite=lax`` и ``secure`` (определяется через
  ``should_use_secure_cookie`` из ``dds_web/security.py``).

Принципы:
- Модуль находится в presentation layer и не содержит бизнес-логики.
- Модуль зависит от application layer через dependency injection.
- Серверный рендеринг: HTML генерируется на сервере через Jinja2.
- Минимальный JavaScript только для динамических элементов.
- Сессия передаётся в контекст всех шаблонов для отображения
  информации о пользователе в шапке.
- Проверка безопасности редиректов выполняется через единую
  функцию из ``dds_web/security.py``.
- Флаг ``secure`` у cookie определяется через
  ``should_use_secure_cookie`` из ``dds_web/security.py``.
- Критичные блокирующие операции обёрнуты в ``run_with_timeout``
  для предотвращения зависания.
- ``build_hash`` доступен во всех шаблонах через
  ``templates.env.globals`` (единая точка регистрации).

Страницы:

/                  — единый интерфейс (``main.html``). Требует входа.
/login             — вход. Доступна без входа.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from typing import Annotated

from .api_errors import ApiError

try:
    from fastapi import APIRouter, Depends, Form, Query, Request
    from fastapi.responses import HTMLResponse, RedirectResponse
    from fastapi.templating import Jinja2Templates
except ImportError:
    raise ImportError(
        "Для запуска веб-интерфейса DDS необходимо установить "
        "fastapi и jinja2: pip install fastapi jinja2"
    ) from None

from dds_core.application.timeout_guard import run_with_timeout
from dds_core.domain import config as core_config

from .auth import (
    AUTO_LOGIN_OPT_OUT_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    AdminSessionDep,
    AuthServiceProtocol,
    LoginRequiredDep,
    extract_all_tokens,
    get_auth_service,
)
from .context import PageDepsDep
from .security import (
    client_ip,
    is_safe_redirect_path,
    request_is_https,
    should_use_secure_cookie,
)

# ----------------------------------------------------------------------
# Build hash для cache-busting статических ресурсов
# ----------------------------------------------------------------------

_BUILD_HASH_MAX_LENGTH: int = 16
"""Максимальная длина возвращаемого значения :func:`_compute_build_hash`.

Отсечение защищает от попадания в шаблон аномально длинной
env-переменной (например, случайно вставленной полной git-хеш-строки
или JWT). Для cache-busting достаточно 8–16 символов.
"""

_GIT_REV_PARSE_TIMEOUT_SECONDS: float = 2.0
"""Таймаут вызова ``git rev-parse`` (в секундах).

Команда локальная, без сети; 2 секунды — с большим запасом.
При превышении таймаута ``subprocess.TimeoutExpired`` подавляется,
а ``build_hash`` падает в fallback ``"dev"``.
"""


def _static_content_hash() -> str:
    """Returns a short hash of shipped JS/CSS, so rebuilding assets busts cache."""
    import hashlib
    from pathlib import Path as _Path

    root = _Path(__file__).resolve().parent / "static"
    entries: list[_Path] = []
    for folder in (root / "js", root / "css"):
        if folder.is_dir():
            entries.extend(
                path
                for path in folder.iterdir()
                if path.is_file() and path.suffix in {".js", ".css"}
            )
    if not entries:
        return ""
    digest = hashlib.sha256()
    for path in sorted(entries, key=lambda item: item.as_posix()):
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()[:8]


def _compute_build_hash() -> str:
    """Возвращает короткий идентификатор сборки для cache-busting.

    Приоритет источников:

    +---+-----------------------------------------------------+
    | № | Описание                                            |
    +===+=====================================================+
    | 1 | Env-переменная ``DDS_BUILD_HASH``. Если задана      |
    |   | и непуста — возвращается её значение, обрезанное    |
    |   | до ``_BUILD_HASH_MAX_LENGTH``.                      |
    +---+-----------------------------------------------------+
    | 2 | SHA-256 содержимого собранных JS/CSS (8 символов).   |
    +---+-----------------------------------------------------+
    | 3 | Короткий git-хеш ``HEAD`` (``git rev-parse          |
    |   | --short=8 HEAD``). Если команда успешна и вернула   |
    |   | непустой stdout — возвращается результат.           |
    +---+-----------------------------------------------------+
    | 3 | Fallback: строка ``"dev"``.                         |
    +---+-----------------------------------------------------+

    Все ошибки (``FileNotFoundError``, если git не установлен;
    ``subprocess.TimeoutExpired`` при зависании; ``OSError``
    при проблемах с файловой системой; ненулевой код возврата
    git) подавляются — функция не выбрасывает исключений
    и всегда возвращает строку.

    Операции:

    +----+-----------------------------------------------------+
    | №  | Описание                                            |
    +====+=====================================================+
    | 1  | Чтение ``DDS_BUILD_HASH`` из env; при непустом      |
    |    | значении — возврат обрезанной строки.               |
    +----+-----------------------------------------------------+
    | 2  | Попытка ``subprocess.run([...], timeout=2.0,        |
    |    | check=False, capture_output=True, text=True)``.     |
    |    | a. Если ``returncode == 0`` и stdout непуст —       |
    |    |    возврат обрезанной строки.                       |
    |    | b. Любые исключения — подавляются.                  |
    +----+-----------------------------------------------------+
    | 3  | Возврат ``"dev"``.                                  |
    +----+-----------------------------------------------------+

    Потокобезопасность:
        Функция чистая (только чтение env и вызов subprocess);
        вызывается один раз при импорте модуля.

    Производительность:
        ``git rev-parse`` — локальная операция без сети;
        обычно < 10 мс. Регистрация в ``env.globals`` выполняется
        один раз при импорте, поэтому накладные расходы на
        каждый HTTP-запрос отсутствуют.

    Returns:
        Короткая строка (до ``_BUILD_HASH_MAX_LENGTH`` символов),
        пригодная для подстановки в query-параметр ``?v=...``.
    """
    env_value = os.environ.get("DDS_BUILD_HASH", "").strip()
    if env_value:
        return env_value[:_BUILD_HASH_MAX_LENGTH]

    content_hash = _static_content_hash()
    if content_hash:
        return content_hash

    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short=8", "HEAD"],
            timeout=_GIT_REV_PARSE_TIMEOUT_SECONDS,
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            sha = result.stdout.strip()
            if sha:
                return sha[:_BUILD_HASH_MAX_LENGTH]
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        # FileNotFoundError — git не установлен.
        # TimeoutExpired — git завис.
        # OSError — проблемы с окружением (например, fork).
        # Во всех случаях — fallback.
        pass

    return core_config.APP_VERSION


# ----------------------------------------------------------------------
# Шаблоны
# ----------------------------------------------------------------------

# Каталог шаблонов относительно данного файла
_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")

templates = Jinja2Templates(directory=_TEMPLATES_DIR)

# ``build_hash`` доступен во всех шаблонах как ``{{ build_hash }}``
# без явной передачи через ``context={...}``. Единая точка
# регистрации: при изменении источника данных для cache-busting
# правится только этот модуль. См. ADR-006.
templates.env.globals["build_hash"] = _compute_build_hash()
templates.env.globals["vector_viewport_disabled"] = os.environ.get(
    "DDS_VECTOR_VIEWPORT", "1"
).strip().lower() in {"0", "false", "no", "off"}

# Типизированная зависимость для страничных handler-ов

# Типизированная зависимость для сервиса аутентификации
AuthDep = Annotated[AuthServiceProtocol, Depends(get_auth_service)]

# ----------------------------------------------------------------------
# Router страниц
# ----------------------------------------------------------------------

pages_router = APIRouter(tags=["Страницы"])

# ----------------------------------------------------------------------
# Единый интерфейс (главная страница)
# ----------------------------------------------------------------------


@pages_router.get("/", response_class=HTMLResponse)
async def index_page(
    request: Request,
    *,
    session: LoginRequiredDep,
    deps: PageDepsDep,
) -> HTMLResponse:
    """Единый интерфейс с вкладками (референс — VS Code).

    Требует авторизации. При отсутствии сессии выполняется
    редирект на /login через LoginRequiredException.

    Рендерит шаблон ``main.html``, который содержит:

    +----------------------------------+----------------------------------+
    | Область                          | Содержимое                       |
    +==================================+==================================+
    | Вкладка «Поиск»                 | Форма поиска + таблица           |
    |                                  | результатов. Постоянная          |
    |                                  | вкладка, нельзя закрыть.         |
    +----------------------------------+----------------------------------+
    | Вкладки документов               | Метаданные + текст страницы.     |
    |                                  | Динамические вкладки,            |
    |                                  | открываются кликом по            |
    |                                  | результату поиска.               |
    +----------------------------------+----------------------------------+
    | Панель настроек                  | Профиль, сканирование,           |
    |                                  | модули, система (для             |
    |                                  | администратора).                 |
    +----------------------------------+----------------------------------+
    | Панель статуса                   | Статус индекса, сканирования,    |
    |                                  | пользователь.                    |
    +----------------------------------+----------------------------------+

    Блокирующая операция получения статуса сканирования
    выполняется через ``run_in_executor`` с ``api_executor``
    для предотвращения блокировки event loop (Фаза 4,
    скорректированный план).

    Флаг ``hide_nav`` **не передаётся** в контекст — базовый
    шаблон ``base.html`` рендерит Activity Bar и Sidebar (они
    необходимы для отображения фильтров и переключения вкладок).

    Операции:

    +---+-----------------------------------------------------+
    | № | Описание                                            |
    +===+=====================================================+
    | 1 | ``run_in_executor(api_executor, get_scan_status)``  |
    |   | → получение статуса сканирования в пуле потоков.    |
    +---+-----------------------------------------------------+
    | 2 | Рендеринг шаблона ``main.html`` с контекстом.       |
    +---+-----------------------------------------------------+

    Контекст, передаваемый в шаблон:

    +---------------------+------------------------------------------+
    | Ключ                | Описание                                 |
    +=====================+==========================================+
    | ``title``           | Заголовок страницы.                      |
    +---------------------+------------------------------------------+
    | ``session``         | Сессия текущего пользователя.            |
    +---------------------+------------------------------------------+
    | ``scan_status``     | Статус сканирования (``ScanProgress``).  |
    +---------------------+------------------------------------------+
    | ``user_role``       | Роль пользователя (строка:               |
    |                     | ``"admin"`` или ``"user"``).             |
    +---------------------+------------------------------------------+

    Примечание:
        ``build_hash`` не передаётся в контексте — он доступен
        во всех шаблонах через ``templates.env.globals`` (см.
        регистрацию выше и ADR-006).

    Args:
        request: HTTP-запрос (для Jinja2).
        session: Сессия текущего пользователя.
        ctx: Контейнер зависимостей.

    Returns:
        HTML-страница единого интерфейса.
    """
    loop = asyncio.get_running_loop()
    scan_status = await loop.run_in_executor(
        deps.api_executor,
        deps.scan_orchestrator.get_scan_status,
    )
    return templates.TemplateResponse(
        request=request,
        name="main.html",
        context={
            "title": "Deep Doc Search",
            "session": session,
            "scan_status": scan_status,
            "user_role": session.role.value,
            "database_mode": getattr(deps, "database_mode", "normal"),
            "database_warning": getattr(deps, "degraded_reason", ""),
        },
    )


@pages_router.get("/monitor", response_class=HTMLResponse)
async def monitor_page(
    request: Request,
    *,
    session: AdminSessionDep,
) -> HTMLResponse:
    """Отдельный экран мониторинга для администратора."""
    return templates.TemplateResponse(
        request=request,
        name="monitor.html",
        context={"title": "Мониторинг DDS", "session": session},
    )


# ----------------------------------------------------------------------
# Вход и выход
# ----------------------------------------------------------------------


@pages_router.get("/login", response_class=HTMLResponse)
async def login_page(
    request: Request,
    error: str = Query(default="", description="Сообщение об ошибке"),
    next: str = Query(
        default="/",
        description="Страница для возврата после входа",
    ),
) -> HTMLResponse:
    """Страница входа.

    Доступна без авторизации. Принимает параметр ``next`` для
    возврата на исходную страницу после успешного входа.

    Параметр ``next`` проверяется на безопасность для предотвращения
    open redirect-атак через ``is_safe_redirect_path`` из
    ``dds_web/security.py``. Если путь небезопасен, используется
    главная страница.

    Скрытие навигации:
    В контекст передаётся флаг ``hide_nav=True``. Базовый шаблон
    ``base.html`` интерпретирует его как указание не рендерить
    Activity Bar и Sidebar — на странице входа они не нужны,
    и без этого флага форма входа была бы сдвинута вправо
    пустым ``<aside class="sidebar">`` шириной 280 px.

    Операции:

    +---+-----------------------------------------------------+
    | № | Описание                                            |
    +===+=====================================================+
    | 1 | ``is_safe_redirect_path(next)`` → проверка          |
    |   | безопасности пути редиректа.                        |
    +---+-----------------------------------------------------+
    | 2 | Рендеринг шаблона ``login.html`` с контекстом,      |
    |   | включающим ``hide_nav=True``.                       |
    +---+-----------------------------------------------------+

    Контекст, передаваемый в шаблон:

    +---------------------+------------------------------------------+
    | Ключ                | Описание                                 |
    +=====================+==========================================+
    | ``title``           | Заголовок страницы.                      |
    +---------------------+------------------------------------------+
    | ``error``           | Сообщение об ошибке (пустая строка,      |
    |                     | если ошибок нет).                        |
    +---------------------+------------------------------------------+
    | ``next``            | Путь для возврата после входа            |
    |                     | (проверен на безопасность).              |
    +---------------------+------------------------------------------+
    | ``hide_nav``        | ``True`` — базовый шаблон не рендерит    |
    |                     | Activity Bar и Sidebar.                  |
    +---------------------+------------------------------------------+

    Примечание:
        ``build_hash`` не передаётся в контексте — он доступен
        во всех шаблонах через ``templates.env.globals``.

    Args:
        request: HTTP-запрос (для Jinja2).
        error: Сообщение об ошибке (при неудачном входе).
        next: Путь для возврата после входа.

    Returns:
        HTML-страница с формой входа.
    """
    # Проверка безопасности параметра next
    if not is_safe_redirect_path(next):
        next = "/"

    security_settings = getattr(request.app.state, "security_settings", None)
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "title": "Вход",
            "error": error,
            "next": next,
            "hide_nav": True,
            "app_version": core_config.APP_VERSION,
            "schema_version": getattr(request.app.state, "db_schema_version", 0),
            "secure_transport": request_is_https(request, security_settings),
        },
    )


@pages_router.post("/login")
async def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next: str = Form(default="/"),
    *,
    auth: AuthDep,
    deps: PageDepsDep,
) -> RedirectResponse:
    """Обрабатывает форму входа.

    При успешном входе устанавливает cookie с сессионным токеном
    и переносит на страницу, указанную в параметре ``next``.

    Удаление opt-out cookie автологина:
    При успешном входе удаляется cookie
    ``AUTO_LOGIN_OPT_OUT_COOKIE_NAME``. Это возвращает автологин
    по IP-адресу в активное состояние. Сценарий использования:
    на общем устройстве пользователь A нажал «Выйти» (установив
    opt-out), затем пользователь B вошёл под своим аккаунтом
    через форму. При следующем визите middleware
    ``auto_login_middleware`` снова сможет выполнить автологин
    для устройства.

    Таймаут (скорректированный план):
    Блокирующая операция хеширования пароля (100 000 итераций
    ``PBKDF2-HMAC-SHA256``) обёрнута в ``run_with_timeout``
    с дескриптором ``auth.login``. При срабатывании таймаута
    публикуется событие ``OperationTimedOut`` на уровне WARNING,
    а клиенту возвращается HTTP 504.

    Проверка ``deps.event_bus``
    (скорректированный план по типизации):
    ``APIContext.event_bus`` имеет тип ``IEventBus | None``:
    в тестах и сценариях без шины допускается ``None``. Обработчик
    проверяет наличие шины явно и возвращает HTTP 503 при её
    отсутствии — это устраняет неконтролируемый ``AttributeError``
    и сужает тип для статического анализа.

    Операции:

    +----+----------------------------------------------------+
    | №  | Описание                                           |
    +====+====================================================+
    | 1  | ``is_safe_redirect_path(next)`` → проверка         |
    |    | безопасности пути редиректа.                       |
    +----+----------------------------------------------------+
    | 2  | Проверка ``deps.event_bus is None`` → HTTP 503.    |
    +----+----------------------------------------------------+
    | 3  | ``run_with_timeout(run_in_executor(api_executor,   |
    |    | auth.login), operation="auth.login")``             |
    |    | → хеширование пароля в пуле потоков с таймаутом.   |
    +----+----------------------------------------------------+
    | 4  | При ``TimeoutError`` →                             |
    |    | ``HTTPException 504``.                             |
    +----+----------------------------------------------------+
    | 5  | ``should_use_secure_cookie(request)`` →            |
    |    | определение флага ``secure`` для cookie.           |
    +----+----------------------------------------------------+
    | 6  | Установка cookie с флагами ``httponly=True``,      |
    |    | ``samesite=lax``, ``secure``.                      |
    +----+----------------------------------------------------+
    | 7  | Удаление opt-out cookie автологина (при наличии).  |
    +----+----------------------------------------------------+
    | 8  | Редирект на ``next``.                              |
    +----+----------------------------------------------------+
    | 9  | При ``ValueError`` → редирект на ``/login``        |
    |    | с сообщением об ошибке.                            |
    +----+----------------------------------------------------+

    Примечание:
    Флаг ``secure`` у cookie определяется через
    ``should_use_secure_cookie(request)`` из
    ``dds_web/security.py``. Флаг устанавливается,
    если соединение защищено (HTTPS или за прокси
    с ``X-Forwarded-Proto: https``).

    Примечание:
    Операция хеширования пароля обёрнута в ``run_with_timeout``
    с дескриптором ``auth.login`` и таймаутом
    ``core_config.OPERATION_TIMEOUTS["auth.login"]`` (10 секунд).
    Это предотвращает зависание при некорректной работе
    пула потоков или чрезмерной нагрузке на CPU. При
    срабатывании таймаута публикуется событие
    ``OperationTimedOut`` на уровне WARNING.

    Args:
        request: HTTP-запрос (для определения флага ``secure``).
        username: Имя пользователя (из form data).
        password: Пароль (из form data).
        next: Путь для возврата после входа (из form data).
        auth: Сервис аутентификации.
        ctx: Контейнер зависимостей.

    Returns:
        Redirect на страницу ``next`` (при успехе) или на ``/login``
        с сообщением об ошибке (при неудаче).

    Raises:
        HTTPException 503: Если шина событий не инициализирована
            в контексте (не может быть опубликовано
            ``OperationTimedOut`` при таймауте).
        HTTPException 504: Если хеширование пароля не завершилось
            за отведённое время (таймаут ``auth.login``).
    """
    # Проверка безопасности параметра next
    if not is_safe_redirect_path(next):
        next = "/"

    security_settings = getattr(request.app.state, "security_settings", None)
    rate_limiter = getattr(request.app.state, "login_rate_limiter", None)
    login_client_ip = client_ip(request, security_settings)
    login_rate_key = f"{username}:{login_client_ip}"
    if rate_limiter is not None and not rate_limiter.allowed(login_rate_key):
        from urllib.parse import quote

        safe_next = quote(next, safe="/")
        return RedirectResponse(
            url=f"/login?error=Слишком+много+попыток&next={safe_next}",
            status_code=303,
        )

    # Явная проверка и сужение типа: ``APIContext.event_bus``
    # объявлен как ``IEventBus | None`` (опциональная зависимость
    # для тестов). В production-пути ``lifespan.py`` всегда
    # передаёт полноценную шину, но обработчик обязан проверить
    # её наличие — это устраняет неконтролируемый AttributeError
    # и обеспечивает корректный тип для run_with_timeout.
    if deps.event_bus is None:
        raise ApiError(status_code=503, detail="Шина событий не инициализирована.")
    event_bus = deps.event_bus

    try:
        # Блокирующая операция хеширования пароля.
        # Выполняется через run_with_timeout с api_executor
        # для предотвращения блокировки event loop и
        # предотвращения зависания (скорректированный план).
        loop = asyncio.get_running_loop()
        token = await run_with_timeout(
            loop.run_in_executor(
                deps.api_executor,
                auth.login,
                username,
                password,
            ),
            operation="auth.login",
            event_bus=event_bus,
            context=username,
            recovery_action="Вход прерван по таймауту.",
        )

        # Определить флаг secure для cookie
        secure_flag = should_use_secure_cookie(request, security_settings)
        if rate_limiter is not None:
            rate_limiter.reset(login_rate_key)

        # Создать redirect и установить cookie
        response = RedirectResponse(url=next, status_code=303)
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            httponly=True,  # Защита от XSS
            samesite="lax",  # Защита от CSRF
            secure=secure_flag,  # Защита от перехвата (скорректированный план)
            max_age=auth.session_ttl,  # Используем публичное свойство
            path="/",
        )

        # Удалить opt-out cookie автологина: успешный ручной вход
        # возвращает автологин в активное состояние.
        response.delete_cookie(
            key=AUTO_LOGIN_OPT_OUT_COOKIE_NAME,
            path="/",
        )

        return response
    except TimeoutError:
        raise ApiError(status_code=504, detail="Сервер перегружен. Попробуйте позже.") from None
    except ValueError:
        from urllib.parse import quote

        if rate_limiter is not None:
            rate_limiter.record_failure(login_rate_key)
        safe_next = quote(next, safe="/")
        return RedirectResponse(
            url=f"/login?error=Неверный+логин+или+пароль&next={safe_next}",
            status_code=303,
        )


@pages_router.post("/logout")
async def logout_submit(
    request: Request,
    *,
    auth: AuthDep,
) -> RedirectResponse:
    """Обрабатывает выход.

    Инвалидирует все возможные сессии клиента и удаляет cookie
    с сессионным токеном. Для инвалидации извлекаются все токены
    из запроса через ``extract_all_tokens`` — это покрывает случай
    одновременного наличия cookie и заголовка ``Authorization``
    (Bearer), при котором предыдущая реализация обрабатывала
    оба источника вручную.

    Opt-out автологина:
    При выходе устанавливается cookie
    ``AUTO_LOGIN_OPT_OUT_COOKIE_NAME`` с TTL из
    ``core_config.AUTO_LOGIN_OPT_OUT_TTL_SECONDS`` (8 часов).
    Наличие этой cookie заставляет middleware
    ``auto_login_middleware`` пропускать автологин по IP-адресу.
    Это решает проблему «кнопка Выйти не работает»: без opt-out
    middleware немедленно залогинила бы пользователя заново
    по IP.

    Opt-out автоматически снимается при успешном ручном входе
    через ``/login`` (см. ``login_submit``) и по истечении TTL.

    Операции:

    +----+----------------------------------------------------+
    | №  | Описание                                           |
    +====+====================================================+
    | 1  | ``extract_all_tokens(request)`` → получение всех   |
    |    | токенов запроса (Bearer-заголовок и cookie).       |
    +----+----------------------------------------------------+
    | 2  | Для каждого токена: ``auth.logout(token)``         |
    |    | → завершение соответствующей сессии.               |
    +----+----------------------------------------------------+
    | 3  | ``response.delete_cookie(SESSION_COOKIE_NAME)``    |
    |    | → удаление cookie.                                 |
    +----+----------------------------------------------------+
    | 4  | ``response.set_cookie(                            |
    |    | AUTO_LOGIN_OPT_OUT_COOKIE_NAME, "1", ...)``        |
    |    | → установка opt-out cookie с TTL 8 часов.          |
    +----+----------------------------------------------------+
    | 5  | Редирект на ``/login``.                            |
    +----+----------------------------------------------------+

    Args:
        request: HTTP-запрос.
        auth: Сервис аутентификации.

    Returns:
        Redirect на страницу входа.
    """
    # Инвалидировать все сессии клиента (Bearer-заголовок и cookie).
    for token in extract_all_tokens(request):
        auth.logout(token)

    # Создать redirect и удалить cookie сессии.
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")

    # Установить opt-out cookie автологина: пользователь явно
    # вышел и не должен быть залогинен автоматически по IP.
    response.set_cookie(
        key=AUTO_LOGIN_OPT_OUT_COOKIE_NAME,
        value="1",
        httponly=True,
        samesite="lax",
        secure=should_use_secure_cookie(
            request,
            getattr(getattr(request.app, "state", None), "security_settings", None),
        ),
        max_age=core_config.AUTO_LOGIN_OPT_OUT_TTL_SECONDS,
        path="/",
    )

    return response
