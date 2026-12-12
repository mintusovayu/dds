"""
Управление жизненным циклом приложения DDS.

Этот модуль содержит функцию ``create_app_with_lifespan``, которая
создаёт экземпляр FastAPI с настроенным lifespan-обработчиком.
Lifespan выполняет инициализацию компонентов при старте и
корректное завершение при остановке.

Удаление Service Locator (скорректированный план, Фаза 2):

Модульные глобалы ``dds_web.api._context`` и
``dds_web.auth._auth_service`` и функции ``set_context()`` /
``set_auth_service()`` удалены. Все зависимости передаются
через ``app.state``:

- ``app.state.api_context`` — :class:`~dds_web.api.APIContext`;
- ``app.state.auth_service`` — :class:`~dds_web.auth.AuthService`.

FastAPI dependency-функции :func:`dds_web.api.get_context` и
:func:`dds_web.auth.get_auth_service` читают значения из
``request.app.state`` в момент обработки запроса. Это устраняет
скрытую глобальную связь между эндпоинтами и делает зависимости
явными через ``Depends(...)``. Тесты могут подменять контекст
через ``app.dependency_overrides[get_context]`` и
``app.dependency_overrides[get_auth_service]``.

Асинхронная модель (Фаза 4, вариант A):
Lifespan-обработчики позволяют выполнять асинхронную
инициализацию и завершение в том же event loop, что и
веб-обработчики. Это обеспечивает корректное управление
ресурсами, включая ожидание завершения активной задачи
сканирования перед закрытием БД.

Разделение пулов и subprocess-задач (Фаза 4):
При инициализации создаются:
- ``api_executor`` — ``ThreadPoolExecutor`` для веб-запросов
  (чтение из БД, файловой системы);
- ``scan_executor`` — ``ThreadPoolExecutor`` для операций
  сканирования и рендера PDF;
- ``process_runner`` — ``ProcessTaskRunner`` (process-per-task
  на контексте forkserver) для формирования планов индексации
  PDF в изолированных subprocess.

``ProcessTaskRunner`` заменяет прежний ``ProcessPoolExecutor`` для
``extract_executor``. Преимущества: изоляция состояния (forkserver),
устойчивость к сегфолтам PyMuPDF (процесс-per-task), автоматическое
освобождение ресурсов. Worker-функция
``build_index_plan_in_subprocess`` передаётся в ``create_components``
как ``Callable`` — это единственная точка импорта
``dds_core.subprocess_tasks`` во всём проекте (контракт
``subprocess-tasks-isolation``). Метод ``close()`` runner'а
вызывается в shutdown до закрытия БД.

DocumentIndexPlan (Фаза 5, ADR-005):
Запись планов индексации в БД делегируется ``SqliteIndexWriter``
(реализация ``IIndexWriter``). ``SqliteIndexWriter`` создаётся
в ``create_components`` и передаётся в ``TextIndexer``. Ранее
SQL-строки формировались в ``application/query_builder.py``;
теперь SQL-специфика сосредоточена в infrastructure-слое.

Read-side SQL cleanup (Фаза 8, ADR-008):
Read-side доступ к документам (поиск по хешу и пути, чтение
метаданных и текста страниц) делегируется
``SqliteDocumentRepository`` (реализация
``IDocumentRepository``). ``SqliteDocumentRepository`` создаётся
в ``create_components`` и передаётся в ``TextIndexer``,
``SearchEngine`` и ``DocumentCache``. До Фазы 8 SQL-строки для
чтения находились в application-слое; теперь application-слой
не содержит SQL ни на запись (ADR-005), ни на чтение (ADR-008).

Фильтрация по метаданным:
При старте приложения создаются репозитории справочников
(объектов, дисциплин, типов документов) и сервис обновления
метаданных документов. Они передаются в ``ScanOrchestrator``
и ``APIContext``, обеспечивая работу новых фильтров и
эндпоинтов ``/api/filters/metadata`` и ``/api/scan/refresh-metadata``.

Инициализация справочников из JSON:
Если справочные таблицы пусты, при старте выполняется загрузка
эталонных данных из JSON-файла (``reference_data_path`` в
``config.json`` или ``core_config.DEFAULT_REFERENCES_JSON_PATH``).
Это позволяет автоматически заполнять справочники при первом
развёртывании без ручных действий.

Файловое логирование:
При старте настраивается файловое логирование с ротацией.

Сброс зависших записей:
При старте вызывается ``ScanOrchestrator.reset_stale_running_scans()``.

Событийная модель (Фаза 5):
При старте создаётся и запускается асинхронная шина событий
``AsyncEventBus``, а также подписчик логирования ``LoggingSubscriber``.

Фоновая очистка сессий:
При старте создаётся асинхронная задача очистки сессий.

Упрощённое ожидание задачи сканирования при остановке:
Используется прямое ожидание с таймаутом. Таймаут берётся из
``core_config.OPERATION_TIMEOUTS["scan.cancel_grace"]``.

Монтирование статических файлов:
Каталог ``dds_web/static/`` монтируется по пути ``/static``.

Предпросмотр документа (рендер и подсветка):
При старте создаются ``HighlightsService`` и ``WordIndexCache``.
Оба сервиса передаются в ``APIContext``. Кэш сохраняется в
``app.state`` для очистки в shutdown.

Автологин по IP-адресу:
При старте выполняется парсинг и валидация конфигурации
``auth.auto_login``. Невалидный CIDR приводит к остановке
приложения (fail-fast); несуществующие пользователи и пустые
коллекции — к WARNING в stdout. Валидированный
``AutoLoginConfig`` сохраняется в ``app.state.auto_login_config``.

Middleware ``auto_login_middleware`` регистрируется в
``create_app_with_lifespan`` (не в startup). Порядок регистрации:
``events_middleware`` добавляется первым (становится innermost),
``auto_login_middleware`` — вторым (становится outermost и
выполняется первым на каждом запросе).

Middleware читает ``auto_login_config``, ``auth_service`` и
``event_bus`` из ``request.app.state`` в момент обработки запроса,
что позволяет обойти ограничение FastAPI «middleware нельзя
добавить после старта приложения».

Управление паролями через env (скорректированный план):
``create_auth_service`` поддерживает три источника паролей
(в порядке приоритета):

1. ``DDS_USER_<NAME>_PASSWORD`` — пароль в открытом виде.
2. ``DDS_USER_<NAME>_PASSWORD_HASH`` + ``DDS_USER_<NAME>_PASSWORD_SALT``
   — готовый хеш и соль (PBKDF2-HMAC-SHA256, 64 hex-символа).
3. Поле ``password`` в ``config.json`` — только для локальной
   разработки.

``<NAME>`` формируется функцией ``_env_var_name``: ``username``
приводится к верхнему регистру, все символы кроме ``[A-Z0-9_]``
заменяются на ``_``. При обнаружении коллизии (два username дают
одно env-имя) выводится WARNING в stdout.

Graceful shutdown (Фаза 4):
При остановке:
- ``ProcessTaskRunner.close(shutdown_timeout)`` завершает активные
  subprocess-задачи (SIGTERM → grace → SIGKILL); метод
  асинхронный, вызывается в event loop lifespan;
- ``ThreadPoolExecutor.shutdown(wait=True, cancel_futures=True)``
  гарантирует, что активные задачи в ``api_executor`` и
  ``scan_executor`` завершатся до закрытия БД, а ещё не начатые
  будут отменены.

Порядок операций предотвращает обращение к закрытой БД из
фоновых потоков и subprocess-задач.

Принципы:
- Модуль находится в presentation layer и не содержит бизнес-логики.
- Компоненты создаются через dependency injection.
- Зависимости сохраняются в ``app.state`` и читаются FastAPI
  dependency-функциями в момент обработки запроса. Модульные
  глобалы (Service Locator) не используются.
- Все блокирующие операции выполняются через ``run_in_executor``.
- Graceful shutdown гарантирует корректное завершение всех компонентов.
- Пулы потоков и subprocess-задачи разделяются для предотвращения
  конкуренции.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dds_core.domain import config as core_config
from dds_core.subprocess_tasks.pdf_workers import build_index_plan_in_subprocess
from fastapi import FastAPI

from .api import router as api_router
from .bootstrap.config_runtime import (
    configure_dds_logging,
    load_config,
    resolve_log_file_path,
    resolve_log_level,
)
from .bootstrap.shutdown import shutdown_runtime
from .bootstrap.startup import startup_runtime
from .database_operations import DatabaseOperationRegistry
from .http_observability import configure_http_app
from .openapi_contract import install_openapi_contract
from .pages import pages_router

__all__ = [
    "configure_dds_logging",
    "create_app_with_lifespan",
    "load_config",
    "resolve_log_file_path",
    "resolve_log_level",
]

# ----------------------------------------------------------------------
# Создание приложения с lifespan
# ----------------------------------------------------------------------


def create_app_with_lifespan(config_path: str) -> FastAPI:
    """Создаёт экземпляр FastAPI с настроенным lifespan.

    Операции:

    +----+----------------------------------------------------+
    | №  | Описание                                           |
    +====+====================================================+
    | 1  | Определить асинхронный контекстный менеджер        |
    |    | ``lifespan``.                                      |
    +----+----------------------------------------------------+
    | 2  | В startup:                                        |
    |    | a. Загрузить конфигурацию.                        |
    |    | b. Настроить файловое логирование.                |
    |    | c. Создать и запустить шину событий.             |
    |    | d. Создать и запустить подписчика логирования.    |
    |    | e. Создать пулы потоков и ``ProcessTaskRunner``.  |
    |    | f. Создать компоненты через ``create_components``|
    |    |    (передача ``process_runner`` и                  |
    |    |    ``index_plan_worker``).                          |
    |    | g. Инициализировать модули.                        |
    |    | h. Создать сервис аутентификации.                 |
    |    | i. Парсинг и валидация конфигурации                |
    |    |    ``auth.auto_login``; WARNING в stdout;          |
    |    |    сохранение в ``app.state.auto_login_config``.   |
    |    | j. Запустить фоновую очистку сессий.              |
    |    | k. Вызвать сброс зависших записей сканирования.   |
    |    | l. Создать ``HighlightsService`` и                 |
    |    |    ``WordIndexCache`` для предпросмотра.           |
    |    | m. Создать ``APIContext``.                        |
    |    | n. Сохранить ссылки в ``app.state``:              |
    |    |    ``api_context``, ``auth_service``,             |
    |    |    ``event_bus``, ``components``,                 |
    |    |    ``logging_subscriber``, пулы,                  |
    |    |    ``process_runner``,                            |
    |    |    ``word_index_cache``, ``auto_login_config``.    |
    |    | o. Публикация ``ApplicationStarted``.             |
    +----+----------------------------------------------------+
    | 3  | В shutdown:                                       |
    |    | a. Получить компоненты из ``app.state``.          |
    |    | b. Публикация ``ApplicationStopping``.            |
    |    | c. Отменить фоновую задачу очистки сессий.        |
    |    | d. Отменить сканирование.                         |
    |    | e. Дождаться завершения задачи сканирования.      |
    |    | f. Остановить модули.                             |
    |    | g. Очистить ``word_index_cache``.                 |
    |    | h. ``await process_runner.close(shutdown_timeout)``|
    |    |    → завершение subprocess-задач.                 |
    |    | i. Завершить ``api_executor`` и ``scan_executor`` |
    |    |    через ``shutdown(wait=True, cancel_futures=True)``.|
    |    | j. Закрыть БД.                                    |
    |    | k. Остановить подписчик логирования и шину.       |
    |    | l. Публикация ``ApplicationStopped``.             |
    +----+----------------------------------------------------+
    | 4  | Создать ``FastAPI`` с lifespan.                    |
    +----+----------------------------------------------------+
    | 5  | Смонтировать статические файлы.                   |
    +----+----------------------------------------------------+
    | 6  | Добавить middleware для условной публикации HTTP. |
    +----+----------------------------------------------------+
    | 7  | Зарегистрировать ``auto_login_middleware``         |
    |    | (из ``dds_web/auto_login.py``) вторым — после     |
    |    | ``events_middleware``. Становится outermost.       |
    +----+----------------------------------------------------+
    | 8  | Подключить роутеры API и страниц.                 |
    +----+----------------------------------------------------+
    | 9  | Зарегистрировать обработчик LoginRequiredException.|
    +----+----------------------------------------------------+
    | 10 | Вернуть приложение.                               |
    +----+----------------------------------------------------+

    Примечание:
        Порядок middleware определён правилами Starlette:
        последний добавленный middleware становится outermost
        и выполняется первым. ``events_middleware`` добавляется
        первым (становится innermost), ``auto_login_middleware``
        — вторым (становится outermost). Таким образом, на
        каждом запросе сначала выполняется автологин (инжектит
        токен в ``scope["state"]``), затем логирование
        HTTP-запросов, затем route handler.

    Примечание (Фаза 2):
        Зависимости передаются через ``app.state`` и читаются
        FastAPI dependency-функциями
        (:func:`dds_web.api.get_context`,
        :func:`dds_web.auth.get_auth_service`) в момент обработки
        запроса. Модульные глобалы (``_context``, ``_auth_service``)
        не используются: их установка и сброс из ``lifespan``
        удалены. Тесты могут подменять зависимости через
        ``app.dependency_overrides``.

    Примечание (Фаза 4):
        ``ProcessTaskRunner`` создаётся в startup и закрывается
        в shutdown через ``await process_runner.close(...)``.
        Worker-функция ``build_index_plan_in_subprocess``
        импортируется из ``dds_core.subprocess_tasks.pdf_workers``
        — это единственная точка импорта ``subprocess_tasks``
        во всём проекте (контракт ``subprocess-tasks-isolation``).

    Args:
        config_path: Путь к файлу ``config.json``.

    Returns:
        Экземпляр ``FastAPI``.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await startup_runtime(app, config_path, build_index_plan_in_subprocess)
        yield
        await shutdown_runtime(app)

    app = FastAPI(
        title="Deep Doc Search",
        description="Система поиска и анализа рабочей документации",
        version=core_config.APP_VERSION,
        lifespan=lifespan,
    )

    configure_http_app(app, api_router, pages_router)
    install_openapi_contract(app)
    app.state.shutdown_event = asyncio.Event()
    app.state.database_operations = DatabaseOperationRegistry()

    return app
