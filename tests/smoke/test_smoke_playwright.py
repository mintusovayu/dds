"""
Smoke-тесты Deep Doc Search через Playwright.

Назначение
----------
End-to-end проверка UI DDS на изолированном окружении (см.
``tests/smoke/conftest.py``): реальное приложение запускается как
subprocess, headless Chromium эмулирует пользовательские сценарии,
результаты валидируются по видимому состоянию DOM.

Покрываемые сценарии (по классам)
---------------------------------

+--------------------------------+----------------------------------------+
| Раздел                         | Сценарии                               |
+================================+========================================+
| Аутентификация                 | Рендер формы входа, неверные учётные   |
|                                | данные, успешный вход, выход.          |
+--------------------------------+----------------------------------------+
| Главная страница               | Наличие формы поиска, статус-бара,     |
|                                | корректная разметка layout.            |
+--------------------------------+----------------------------------------+
| Поиск                          | Пустой запрос (0 результатов),         |
|                                | ввод текста в форму, отправка формы.   |
+--------------------------------+----------------------------------------+
| Просмотр документа             | Открытие вкладки по правому клику,     |
|                                | переключение режима «Рендер / Текст»,  |
|                                | отображение подсветки совпадений.      |
+--------------------------------+----------------------------------------+
| Панель настроек                | Открытие/закрытие панели, переключение |
|                                | разделов, смена темы оформления.       |
+--------------------------------+----------------------------------------+

Проверки Фазы 7 (ADR-007):
--------------------------

- ``test_theme_switch_adds_cache_busting`` — после смены темы
  ``href`` активного stylesheet содержит ``?v=<buildHash>``.
  Cache-busting реализован в ``ThemeManager.applyTheme``; значение
  ``buildHash`` передаётся из ``#main-init-data.dataset.buildHash``
  через ``window.DDSApp``.
- ``test_rapid_page_switch_no_errors`` — быстрое переключение
  режимов «Рендер ↔ Текст» не оставляет JS-ошибок в консоли.
  Проверяет стабильность ``AbortController`` (Фаза 7, ADR-007):
  pending fetch прерываются с ``AbortError``, который тихо
  игнорируется в ``.catch``.
- ``test_document_highlight_visible`` — расширен явной проверкой
  количества элементов подсветки (``.page-render-highlight``).

Методология
-----------
- **Sync Playwright API.** Smoke-тесты последовательны (не требуют
  параллельных операций); sync API проще async и не конфликтует с
  ``pytest-asyncio``.
- **Авто-ожидания.** Никаких ``time.sleep`` — только Playwright
  locators с автоматическим ожиданием готовности элемента
  (``expect(...).to_be_visible()``, ``page.wait_for_selector``).
- **Валидация через user-visible состояния.** Проверяется то, что
  видит пользователь (видимость элементов, текст, ``href``), а не
  внутренние JS-переменные.
- **Изоляция тестов.** Каждый тест получает свежий ``page`` в
  изолированном ``context`` (свои cookies и localStorage).
- **Бирюзовая подсветка.** Проверяется через наличие элементов
  ``.page-render-highlight`` в overlay-слое (см. ``base.css``).
- **HTTP-запросы к приложению — через** :class:`~tests.smoke.conftest.LocalHTTP`.
  Прямые запросы к ``127.0.0.1`` не должны идти через системный
  прокси (``ALL_PROXY`` и др.); клиент ``local_http`` игнорирует
  переменные окружения и делает seeding/ожидание результата
  герметичным.

Запуск
------
::

    pytest tests/smoke/ -v

Для отладки с видимым браузером::

    DDS_SMOKE_HEADLESS=0 pytest tests/smoke/ -v

Зависимости
-----------
- ``playwright>=1.40.0``;
- ``pymupdf>=1.23.0`` — для генерации PDF-документа в fixture
  ``seeded_document``.

Границы
-------
Тесты проверяют **UI-поток**, а не бизнес-логику. Глубокая проверка
подсветки (точность координат), качества рендера, корректности
поиска по FTS5 — задача unit- и integration-тестов.

Сценарии с реальным сканированием каталога и производительностью —
вне области smoke (см. ``tests/benchmarks/bench_slow.py``).

Принципы:
    - Модуль не выполняет логирования;
    - не имеет побочных эффектов при импорте;
    - не читает и не пишет production-файлы (только
      изолированное окружение, подготовленное conftest);
    - каждый тест — независимый сценарий.
"""

from __future__ import annotations

import json
import time
import urllib.parse
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from playwright.sync_api import Page

# =====================================================================
# Константы
# =====================================================================

_PDF_FILE_NAME = "smoke_test_doc.pdf"
"""Имя PDF-файла, создаваемого fixture ``seeded_document``."""

_PDF_SEARCH_TERM = "corpus"
_PAGINATION_SEARCH_TERM = "paginationcorpus"
"""Термин, гарантированно присутствующий в PDF-документе.

Поиск по нему возвращает непустой результат; используется для
проверки подсветки совпадений.
"""

_PDF_BODY_TEXT = f"{_PDF_SEARCH_TERM} hydroseal foundation documentation test"
"""Текст, встраиваемый в PDF-документ."""

_EXTRA_DOCS = (
    ("smoke_test_doc_2.pdf", "sealant", "sealant secondary documentation fixture"),
    ("smoke_test_doc_3.pdf", "fastener", "fastener third documentation fixture"),
    (
        "1800-1410-214-DTL-001-3-AS001-0-очень_важный_документ.pdf",
        "suffixcase",
        "suffixcase long standard document name fixture",
    ),
)
"""Дополнительные документы для проверки вкладок fullscreen."""

_SCAN_READY_TIMEOUT_SECONDS = 60.0
"""Таймаут ожидания готовности документа после seeding."""

_DOC_RENDER_TIMEOUT_MS = 15000
"""Таймаут ожидания рендера страницы в браузере (мс)."""

_HIGHLIGHT_TIMEOUT_MS = 15000
"""Таймаут ожидания появления подсветки совпадений (мс)."""

_RAPID_SWITCH_ITERATIONS = 8
"""Количество быстрых переключений режима в тесте устойчивости
к race condition (``test_rapid_page_switch_no_errors``).

Значение 8 выбрано как компромисс: достаточно для воспроизведения
конкурентных fetch (AbortController прерывает pending-запросы),
но не настолько большое, чтобы тест занимал много времени.
"""

_RAPID_SWITCH_SETTLE_MS = 1500
"""Таймаут ожидания завершения всех pending-операций после
последнего переключения (мс).

После серии быстрых кликов приложение должно дождаться
завершения последнего fetch (или его отмены) до проверки
консольных ошибок.
"""

_RAPID_SWITCH_CLICK_DELAY_MS = 80
"""Пауза между кликами при быстром переключении режимов (мс).

Небольшая пауза нужна, чтобы клики регистрировались как отдельные
события (без неё Playwright может «схлопнуть» их в один).
Значение 80 мс достаточно: оно меньше типичного времени ответа
``/render`` (~200–500 мс), поэтому переключения остаются
«быстрыми» с точки зрения race condition.
"""


# =====================================================================
# Приватные helpers
# =====================================================================


def _generate_smoke_pdf(path: Path, body_text: str = _PDF_BODY_TEXT) -> None:
    """Генерирует минимальный PDF-документ для smoke-тестов.

    Содержимое — латиница (встроенный шрифт Helvetica). Термин
    :data:`_PDF_SEARCH_TERM` присутствует в тексте; поиск по нему
    даёт непустой результат, что позволяет проверить подсветку.

    Операции:

    +---+-----------------------------------------------------+
    | № | Описание                                            |
    +===+=====================================================+
    | 1 | Создание нового PDF-документа.                      |
    +---+-----------------------------------------------------+
    | 2 | Добавление страницы A4.                             |
    +---+-----------------------------------------------------+
    | 3 | Вставка текста с :data:`_PDF_BODY_TEXT`.            |
    +---+-----------------------------------------------------+
    | 4 | Сохранение файла на диск.                           |
    +---+-----------------------------------------------------+
    | 5 | Закрытие документа (в ``finally``).                 |
    +---+-----------------------------------------------------+

    Args:
        path: Путь для сохранения PDF.
    """
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595.0, height=842.0)
        page.insert_text((50.0, 100.0), body_text, fontsize=12)
        doc.save(str(path))
    finally:
        doc.close()


def _wait_for_search_hit(
    http: Any,
    base_url: str,
    query: str,
    timeout: float = _SCAN_READY_TIMEOUT_SECONDS,
) -> None:
    """Ожидает появления документа в результатах поиска.

    Polling ``GET /api/search?q=<query>`` до ``total > 0``. Если
    за отведённое время документ не появился — падение с
    диагностическим сообщением.

    HTTP-запросы выполняются через ``http`` — экземпляр
    :class:`~tests.smoke.conftest.LocalHTTP`, который игнорирует
    системные прокси. Параметр типизирован как ``Any``, чтобы
    избежать импорта ``LocalHTTP`` из ``conftest`` (относительные
    импорты в пакете smoke могут быть проблематичны).

    Args:
        http: HTTP-клиент без прокси (``LocalHTTP``).
        base_url: Базовый URL приложения.
        query: Поисковый запрос.
        timeout: Таймаут в секундах.

    Raises:
        RuntimeError: Если за timeout документ не появился.
    """
    encoded = urllib.parse.quote(query)
    url = f"{base_url}/api/search?q={encoded}"
    deadline = time.monotonic() + timeout
    last_error: str = "нет попыток"
    while time.monotonic() < deadline:
        try:
            data = http.get_json(url)
            if int(data.get("total", 0)) > 0:
                return
        except (OSError, ValueError) as exc:
            last_error = str(exc)
        time.sleep(0.5)
    raise RuntimeError(
        f"Документ не появился в поиске по {query!r} за {timeout}s. Последняя ошибка: {last_error}"
    )


def _get_build_hash(page: Page) -> str:
    """Возвращает ``buildHash`` из фасада ``window.DDSApp``.

    Значение инициализируется в ``AppInit`` (``app.js``) из атрибута
    ``data-build-hash`` элемента ``#main-init-data``. Используется
    ``ThemeManager.applyTheme`` для cache-busting тем.

    Операции:

    +---+-----------------------------------------------------+
    | № | Описание                                            |
    +===+=====================================================+
    | 1 | Вызов ``page.evaluate`` для чтения                  |
    |   | ``window.DDSApp.buildHash``.                        |
    +---+-----------------------------------------------------+
    | 2 | Возврат строки (пустая, если поле недоступно).      |
    +---+-----------------------------------------------------+

    Args:
        page: Playwright-страница с загруженным ``app.js``.

    Returns:
        Строка ``buildHash`` или пустая строка, если
        ``window.DDSApp`` ещё не инициализирован.
    """
    return page.evaluate("() => (window.DDSApp && window.DDSApp.buildHash) || ''")


# =====================================================================
# Fixtures
# =====================================================================


@pytest.fixture(scope="session")
def smoke_config_file(_smoke_config_file: Path) -> Path:
    """Публичный псевдоним для ``_smoke_config_file`` из conftest.

    Приватная fixture из conftest не предназначена для прямого
    использования в тестах; этот псевдоним явно документирует
    намерение.

    Args:
        _smoke_config_file: Приватная fixture conftest.

    Returns:
        Путь к ``smoke-config.json``.
    """
    return _smoke_config_file


@pytest.fixture(scope="session")
def seeded_document(
    dds_app_server: str,
    smoke_config_file: Path,
    local_http: Any,
) -> dict[str, str]:
    """Создаёт PDF, сканирует его через API, возвращает метаданные.

    Последовательность:

    +---+-----------------------------------------------------+
    | № | Описание                                            |
    +===+=====================================================+
    | 1 | Чтение ``rd_directory`` из smoke-config.            |
    +---+-----------------------------------------------------+
    | 2 | Генерация PDF в ``rd_directory``.                   |
    +---+-----------------------------------------------------+
    | 3 | Запуск сканирования через ``POST /api/scan/start``. |
    +---+-----------------------------------------------------+
    | 4 | Polling ``GET /api/search?q=<term>`` до появления   |
    |   | документа.                                          |
    +---+-----------------------------------------------------+
    | 5 | Получение ``doc_id`` из результатов поиска.         |
    +---+-----------------------------------------------------+

    Session-scoped: PDF генерируется один раз, сканирование
    выполняется один раз, документ переиспользуется всеми тестами,
    которым он нужен.

    HTTP-запросы выполняются через ``local_http`` — клиент без
    прокси (см. :class:`~tests.smoke.conftest.LocalHTTP`). Это
    устраняет падение с ``unknown url type: socks5h`` при наличии
    переменной ``ALL_PROXY`` в окружении.

    Args:
        dds_app_server: Базовый URL приложения.
        smoke_config_file: Путь к smoke-конфигу.
        local_http: HTTP-клиент без прокси (``LocalHTTP`` из conftest).

    Returns:
        Словарь с ключами ``doc_id``, ``file_name``, ``search_term``.

    Raises:
        RuntimeError: Если документ не появился в поиске за timeout.
    """
    # 1. Чтение rd_directory.
    config = json.loads(smoke_config_file.read_text(encoding="utf-8"))
    rd_dir = Path(config["dds"]["rd_directory"])
    rd_dir.mkdir(parents=True, exist_ok=True)

    # 2. Генерация PDF.
    pdf_path = rd_dir / _PDF_FILE_NAME
    _generate_smoke_pdf(pdf_path)

    # 3. Запуск сканирования.
    local_http.post_json(f"{dds_app_server}/api/scan/start", {})

    # 4. Ожидание готовности документа в поиске.
    _wait_for_search_hit(local_http, dds_app_server, _PDF_SEARCH_TERM)

    # 5. Получение doc_id.
    data = local_http.get_json(
        f"{dds_app_server}/api/search?q={urllib.parse.quote(_PDF_SEARCH_TERM)}"
    )
    results = data.get("results", [])
    assert results, "Результаты поиска пусты после успешного seeding"
    doc = results[0]

    return {
        "doc_id": str(doc["doc_id"]),
        "file_name": _PDF_FILE_NAME,
        "search_term": _PDF_SEARCH_TERM,
    }


@pytest.fixture(scope="session")
def seeded_documents(
    seeded_document: dict[str, str],
    dds_app_server: str,
    smoke_config_file: Path,
    local_http: Any,
) -> list[dict[str, str]]:
    """Добавляет ещё два документа для проверки вкладок fullscreen.

    Документы создаются в том же временном каталоге РД, что и
    ``seeded_document``; после сканирования возвращаются их метаданные.
    """
    config = json.loads(smoke_config_file.read_text(encoding="utf-8"))
    rd_dir = Path(config["dds"]["rd_directory"])

    for file_name, _term, body_text in _EXTRA_DOCS:
        _generate_smoke_pdf(rd_dir / file_name, body_text)

    local_http.post_json(f"{dds_app_server}/api/scan/start", {})

    documents = [seeded_document]
    for file_name, term, _body_text in _EXTRA_DOCS:
        _wait_for_search_hit(local_http, dds_app_server, term)
        data = local_http.get_json(f"{dds_app_server}/api/search?q={urllib.parse.quote(term)}")
        results = data.get("results", [])
        assert results, f"Нет результата для дополнительного документа {file_name}"
        documents.append(
            {
                "doc_id": str(results[0]["doc_id"]),
                "file_name": file_name,
                "search_term": term,
            }
        )
    return documents


# =====================================================================
# Раздел 1. Аутентификация
# =====================================================================


def test_login_page_renders(page: Page) -> None:
    """Страница входа отдаётся и содержит форму с полями.

    Проверяет:
        - заголовок страницы (title) не пустой;
        - присутствуют поля ``#username`` и ``#password``;
        - присутствует кнопка submit.

    Args:
        page: Чистая Playwright-страница.
    """
    page.goto("/login")
    page.wait_for_selector("form", timeout=5000)

    assert page.locator("#username").is_visible()
    assert page.locator("#password").is_visible()
    assert page.locator("button[type=submit]").is_visible()


def test_login_invalid_credentials(page: Page) -> None:
    """Неверные учётные данные → остаёмся на /login с сообщением.

    Проверяет:
        - поле ``#username`` доступно (форма перерисована);
        - присутствует элемент ``.alert--error`` с сообщением.

    Args:
        page: Чистая Playwright-страница.
    """
    page.goto("/login")
    page.fill("#username", "nonexistent_user")
    page.fill("#password", "wrong_password_1")
    page.click("button[type=submit]")

    page.wait_for_selector(".alert--error", timeout=5000)
    assert "login" in page.url


def test_login_success_redirects_to_main(
    page: Page,
    smoke_credentials: dict[str, str],
) -> None:
    """Успешный вход → редирект на главную, форма поиска видна.

    Проверяет:
        - после логина URL больше не содержит ``/login``;
        - присутствует элемент ``#search-form`` (главная страница).

    Args:
        page: Чистая Playwright-страница.
        smoke_credentials: Учётные данные администратора.
    """
    page.goto("/login")
    page.fill("#username", smoke_credentials["username"])
    page.fill("#password", smoke_credentials["password"])
    page.click("button[type=submit]")

    page.wait_for_selector("#search-form", timeout=5000)
    assert "/login" not in page.url


def test_logout_returns_to_login(admin_page: Page) -> None:
    """Выход через форму в статус-баре → редирект на /login.

    Проверяет:
        - кнопка выхода присутствует (``.status-bar__logout-btn``);
        - после клика URL содержит ``/login``.

    Args:
        admin_page: Страница, уже авторизованная как администратор.
    """
    admin_page.click(".status-bar__logout-btn")
    admin_page.wait_for_url("**/login**", timeout=5000)
    assert "/login" in admin_page.url


# =====================================================================
# Раздел 2. Главная страница
# =====================================================================


def test_main_page_layout(admin_page: Page) -> None:
    """Главная страница содержит ключевые элементы layout.

    Проверяет:
        - форму поиска (``#search-form``);
        - поле ввода (``#search-input``);
        - фиксированная кнопка настроек (``#activity-settings``);
        - Sidebar с фильтрами (``.sidebar``), сдвинутый влево;
        - поля фильтров (``#filter-object``, ``#filter-discipline``,
          ``#filter-document-type``).

    Args:
        admin_page: Авторизованная страница.
    """
    assert admin_page.locator("#search-form").is_visible()
    assert admin_page.locator("#search-input").is_visible()
    assert admin_page.locator(".activity-bar").count() == 0
    assert admin_page.locator("#activity-settings").is_visible()
    assert admin_page.locator(".sidebar").is_visible()
    assert admin_page.locator("#filter-object").is_visible()
    assert admin_page.locator("#filter-discipline").is_visible()
    assert admin_page.locator("#filter-document-type").is_visible()


def test_main_page_status_bar_visible(admin_page: Page) -> None:
    """Статус-бар присутствует и содержит поля состояния.

    Проверяет:
        - контейнер ``.status-bar``;
        - индикатор сканирования (``#statusbar-scan``);
        - поле запроса (``#statusbar-query``);
        - сводка фильтров (``#statusbar-filters``);
        - счётчик результатов (``#statusbar-results-count``);
        - имя пользователя в правой части.

    Args:
        admin_page: Авторизованная страница.
    """
    assert admin_page.locator(".status-bar").is_visible()
    assert admin_page.locator("#statusbar-scan").is_visible()
    assert admin_page.locator("#statusbar-query").is_visible()
    assert admin_page.locator("#statusbar-filters").is_visible()
    assert admin_page.locator("#statusbar-results-count").is_visible()


# =====================================================================
# Раздел 3. Поиск
# =====================================================================


def test_search_empty_query_before_seed_returns_no_results(
    page: Page,
    smoke_credentials: dict[str, str],
) -> None:
    """Пустой поиск до seeding → 0 документов.

    Проверяет сценарий «чистое окружение»: до seeding каталога
    результат поиска пуст. Это гарантирует, что последующие тесты
    с ``seeded_document`` действительно видят эффект seeding'а.

    Примечание: используется ``page`` (не ``admin_page``), чтобы
    избежать неявной зависимости от seeding'а через shared fixture.

    Особенность порядка тестов:
    pytest может выполнять тесты в произвольном порядке. Если
    seeding уже произошёл (``test_document_tab_opens_by_right_click``
    или аналогичный выполнился раньше), тест увидит результаты.
    Проверка адаптивная: она принимает либо блок «no results»
    (ожидаемое поведение в чистом окружении), либо непустую
    таблицу результатов (seed уже выполнен).

    Args:
        page: Чистая страница.
        smoke_credentials: Учётные данные администратора.
    """
    page.goto("/login")
    page.fill("#username", smoke_credentials["username"])
    page.fill("#password", smoke_credentials["password"])
    page.click("button[type=submit]")
    page.wait_for_selector("#search-form", timeout=5000)

    # Пустой поиск.
    page.click("#search-form button[type=submit]")

    # Ожидаем блок "no results" или таблицу с 0 строками.
    page.wait_for_selector(
        "#search-no-results:not(.hidden), #search-results-wrapper:not(.hidden)",
        timeout=5000,
    )

    # В чистом окружении должен показаться блок "no results".
    # Если уже проведён seeding (порядок тестов pytest не гарантирован),
    # этот тест может видеть результат — тогда пропускаем проверку.
    #
    # Проверка устойчива к ``None``: ``get_attribute`` возвращает
    # ``str | None``, если атрибут отсутствует. Явное промежуточное
    # присваивание в переменную устраняет ошибку Pylance
    # ``reportOperatorIssue`` — иначе итератор не может сузить тип
    # через ``and``-цепочку при повторном вызове ``get_attribute``.
    wrapper = page.locator("#search-results-wrapper")
    wrapper_class = wrapper.get_attribute("class")
    if wrapper_class is not None and "hidden" in wrapper_class:
        return  # no results — ожидаемое поведение

    # Иначе — seeding уже произошёл; проверяем хотя бы, что поиск вернул результаты.
    assert page.locator("#search-results-body tr").count() > 0


def test_search_input_accepts_text(admin_page: Page) -> None:
    """Поле поиска принимает текст и возвращает его при чтении.

    Проверяет корректность работы поля как HTML-элемента:
    значение устанавливается и читается без искажений.

    Args:
        admin_page: Авторизованная страница.
    """
    admin_page.fill("#search-input", "test query")
    assert admin_page.input_value("#search-input") == "test query"


def test_search_snippet_highlights_query(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    """Поисковый сниппет содержит реальную подсветку найденного термина.

    Регресс-защита: сервер обязан вернуть сниппет с маркерами, а
    SearchRenderer — превратить их в ``<b>`` в основной строке
    результата.
    """
    term = seeded_document["search_term"]
    admin_page.fill("#search-input", term)
    admin_page.click("#search-form button[type=submit]")
    admin_page.wait_for_selector(".search-result-link", timeout=15000)
    highlighted = admin_page.locator(".search-snippet-cell .snippet b").first
    highlighted.wait_for(state="visible", timeout=10000)
    assert term.casefold() in highlighted.inner_text().casefold()


def test_search_form_submits_with_empty_query(admin_page: Page) -> None:
    """Отправка формы с пустым запросом не приводит к ошибке UI.

    Проверяет, что при пустом запросе форма отправляется
    (переходит в состояние загрузки или отображает результаты),
    а не падает и не показывает необработанную ошибку.

    Ожидание завершения запроса:
    ``wait_for_selector`` со ``state="hidden"`` — индикатор
    ``#search-loading`` изначально имеет класс ``.hidden``
    (``display: none !important`` в ``base.css``). Использование
    ``state="hidden"`` ожидает перехода элемента в это состояние
    (то есть вызова ``SearchRenderer.hideLoading()``), а не его
    видимости. Селектор ``#search-loading.hidden`` без ``state``
    концептуально не может сработать: элемент, соответствующий
    такому селектору, обязан быть невидимым.

    Args:
        admin_page: Авторизованная страница.
    """
    admin_page.fill("#search-input", "")
    admin_page.click("#search-form button[type=submit]")

    # Приложение не должно показывать error-alert.
    # Ждём завершения запроса: индикатор загрузки скрывается.
    admin_page.wait_for_selector(
        "#search-loading",
        state="hidden",
        timeout=5000,
    )
    error = admin_page.locator("#search-error")
    error_class = error.get_attribute("class")
    # ``error_class`` может быть ``None``, если атрибут отсутствует
    # (обычно присутствует — Locator находит элемент по id).
    assert error_class is None or "hidden" in error_class


# =====================================================================
# Раздел 4. Просмотр документа
# =====================================================================


def test_document_tab_opens_by_right_click(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    """Правый клик по имени файла открывает вкладку документа.

    Проверяет:
        - поиск по seeded-термину возвращает документ;
        - ссылка ``.search-result-link`` кликабельна;
        - правый клик открывает вкладку (``.tab-panel`` с
          ``data-panel-id`` для документа);
        - вкладка содержит метаданные и контейнер текста/рендера.

    Args:
        admin_page: Авторизованная страница.
        seeded_document: Метаданные seeded-документа.
    """
    # 1. Поиск.
    admin_page.fill("#search-input", seeded_document["search_term"])
    admin_page.click("#search-form button[type=submit]")
    admin_page.wait_for_selector(".search-result-link", timeout=5000)

    # 2. Правый клик.
    link = admin_page.locator(".search-result-link").first
    link.click(button="right")

    # 3. Ожидаем появления вкладки документа.
    panel_id = f"doc-{seeded_document['doc_id']}"
    admin_page.wait_for_selector(
        f"[data-panel-id='{panel_id}']",
        timeout=5000,
    )

    # 4. Проверка содержимого панели.
    panel = admin_page.locator(f"[data-panel-id='{panel_id}']")
    assert panel.locator(".card__title").is_visible()
    # Навигация по всем страницам по умолчанию выключена.
    assert not panel.locator("input[id^='doc-nav-all-']").is_checked()
    # Контейнер рендера или текста (в зависимости от режима).
    assert (
        panel.locator("[id^='doc-text-']").is_visible()
        or panel.locator(".page-render-container").is_visible()
    )


def test_document_view_mode_switch(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    """Переключатель режима «Рендер / Текст» переключает активную кнопку.

    Проверяет:
        - по умолчанию активна кнопка «Рендер» (при отсутствии
          сохранённого выбора в localStorage);
        - после клика по «Текст» активна кнопка «Текст»;
        - при активной кнопке «Рендер» используется
          ``.page-render-container``; при активной «Текст» —
          ``.page-text`` с моноширинным шрифтом.

    Args:
        admin_page: Авторизованная страница.
        seeded_document: Метаданные seeded-документа.
    """
    # 1. Открытие документа.
    admin_page.fill("#search-input", seeded_document["search_term"])
    admin_page.click("#search-form button[type=submit]")
    admin_page.wait_for_selector(".search-result-link", timeout=5000)
    admin_page.locator(".search-result-link").first.click(button="right")

    panel_id = f"doc-{seeded_document['doc_id']}"
    panel = admin_page.locator(f"[data-panel-id='{panel_id}']")
    panel.wait_for(state="visible", timeout=5000)

    # 2. Локатор переключателя.
    switch = panel.locator(".page-view-switch")
    switch.wait_for(state="visible", timeout=5000)

    render_btn = switch.locator('button[data-view-mode="render"]')
    text_btn = switch.locator('button[data-view-mode="text"]')

    # 3. Ожидаем рендер (кнопка «Рендер» активна после загрузки).
    admin_page.wait_for_function(
        f"""() => {{
            const b = document.querySelector(
                "[data-panel-id='{panel_id}'] .page-view-switch button[data-view-mode='render']"
            );
            return b && b.classList.contains('active');
        }}""",
        timeout=5000,
    )
    render_class = render_btn.get_attribute("class") or ""
    assert "active" in render_class
    assert not render_btn.is_disabled()

    # 4. Переключение в текстовый режим.
    text_btn.click()
    admin_page.wait_for_function(
        f"""() => {{
            const b = document.querySelector(
                "[data-panel-id='{panel_id}'] .page-view-switch button[data-view-mode='text']"
            );
            return b && b.classList.contains('active');
        }}""",
        timeout=5000,
    )
    text_class = text_btn.get_attribute("class") or ""
    assert "active" in text_class


def test_document_highlight_visible(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    """Подсветка совпадений появляется на рендере документа.

    Проверяет:
        - overlay-слой ``.page-render-overlay`` присутствует;
        - внутри overlay есть хотя бы один прямоугольник
          ``.page-render-highlight`` (бирюзовый, см. ``base.css``);
        - количество элементов подсветки больше нуля (явная
          проверка после ожидания видимости — регресс-защита
          от изменений в рендере, см. Фаза 7, ADR-007).

    Термин для подсветки берётся из сниппета FTS5 при открытии
    вкладки; для seeded-документа это :data:`_PDF_SEARCH_TERM`.

    Args:
        admin_page: Авторизованная страница.
        seeded_document: Метаданные seeded-документа.
    """
    # 1. Поиск с явным термином.
    admin_page.fill("#search-input", seeded_document["search_term"])
    admin_page.click("#search-form button[type=submit]")
    admin_page.wait_for_selector(".search-result-link", timeout=5000)

    # 2. Открытие вкладки.
    admin_page.locator(".search-result-link").first.click(button="right")
    panel_id = f"doc-{seeded_document['doc_id']}"
    panel = admin_page.locator(f"[data-panel-id='{panel_id}']")
    panel.wait_for(state="visible", timeout=5000)

    # 3. Ожидание overlay.
    panel.locator(".page-render-overlay").wait_for(
        state="visible",
        timeout=_DOC_RENDER_TIMEOUT_MS,
    )

    # 4. Ожидание подсветки.
    highlight = panel.locator(".page-render-highlight").first
    highlight.wait_for(state="visible", timeout=_HIGHLIGHT_TIMEOUT_MS)

    # 5. Явная проверка количества элементов подсветки.
    #    После wait_for(state="visible") минимум один элемент уже
    #    виден, но явный count делает тест самодокументированным
    #    и защищает от возможных регрессий в рендере (например,
    #    если логика видимости будет изменена).
    highlight_count = panel.locator(".page-render-highlight").count()
    assert highlight_count > 0, f"Подсветка не отображается (найдено элементов: {highlight_count})"


def test_rapid_page_switch_no_errors(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    """Быстрое переключение режимов не оставляет JS-ошибок.

    Проверяет стабильность ``AbortController`` (Фаза 7, ADR-007):
    при быстрой смене режима «Рендер ↔ Текст» каждый
    ``DocumentLoader.loadDocument`` вызывает
    ``resetAbortController`` и прерывает pending fetch предыдущей
    загрузки. ``AbortError`` обрабатывается тихо (в ``.catch``
    первая строка — ``if (error.name === "AbortError") return;``)
    и не попадает ни в ``console`` (``type=error``), ни в
    uncaught exceptions (``pageerror``).

    Сценарий:

    +---+-----------------------------------------------------+
    | № | Описание                                            |
    +===+=====================================================+
    | 1 | Открытие вкладки документа через правый клик.       |
    +---+-----------------------------------------------------+
    | 2 | Подписка на ``console`` и ``pageerror`` события.    |
    +---+-----------------------------------------------------+
    | 3 | Серия быстрых переключений режима                    |
    |   | (``_RAPID_SWITCH_ITERATIONS`` раз).                  |
    +---+-----------------------------------------------------+
    | 4 | Пауза ``_RAPID_SWITCH_SETTLE_MS`` — завершение      |
    |   | всех pending-операций (успех или отмена).           |
    +---+-----------------------------------------------------+
    | 5 | Проверка: список console-ошибок и uncaught          |
    |   | exceptions пуст.                                     |
    +---+-----------------------------------------------------+

    Примечание о выборе сценария:
        ``seeded_document`` содержит одну страницу PDF, поэтому
        пагинация недоступна. Быстрое переключение режимов даёт
        тот же эффект с точки зрения race condition: каждый клик
        инициирует новый ``loadDocument`` → новый
        ``resetAbortController`` → прерывание pending fetch.

    Args:
        admin_page: Авторизованная страница.
        seeded_document: Метаданные seeded-документа.
    """
    # 1. Открытие вкладки документа.
    admin_page.fill("#search-input", seeded_document["search_term"])
    admin_page.click("#search-form button[type=submit]")
    admin_page.wait_for_selector(".search-result-link", timeout=5000)
    admin_page.locator(".search-result-link").first.click(button="right")

    panel_id = f"doc-{seeded_document['doc_id']}"
    panel = admin_page.locator(f"[data-panel-id='{panel_id}']")
    panel.wait_for(state="visible", timeout=5000)

    switch = panel.locator(".page-view-switch")
    switch.wait_for(state="visible", timeout=5000)

    render_btn = switch.locator('button[data-view-mode="render"]')
    text_btn = switch.locator('button[data-view-mode="text"]')

    # 2. Подписки на ошибки. Собираются в локальные списки.
    #
    # ``console`` — сообщения с ``type="error"`` (JS-ошибки,
    # логируемые через ``console.error``). ``pageerror`` —
    # uncaught exceptions (необработанные промисы, синтаксические
    # ошибки в обработчиках).
    console_errors: list[str] = []
    page_errors: list[str] = []

    def _on_console(msg: Any) -> None:
        if msg.type == "error":
            console_errors.append(msg.text)

    def _on_pageerror(exc: Any) -> None:
        page_errors.append(str(exc))

    admin_page.on("console", _on_console)
    admin_page.on("pageerror", _on_pageerror)

    # 3. Серия быстрых переключений.
    for i in range(_RAPID_SWITCH_ITERATIONS):
        # Альтернируем: рендер → текст → рендер → текст ...
        if i % 2 == 0:
            text_btn.click()
        else:
            render_btn.click()
        admin_page.wait_for_timeout(_RAPID_SWITCH_CLICK_DELAY_MS)

    # 4. Пауза — дать всем pending-операциям завершиться
    #    (успех или отмена через AbortError).
    admin_page.wait_for_timeout(_RAPID_SWITCH_SETTLE_MS)

    # 5. Проверка отсутствия ошибок.
    assert not page_errors, f"Обнаружены необработанные исключения: {page_errors}"
    assert not console_errors, f"Обнаружены JS-ошибки в консоли: {console_errors}"


# =====================================================================
# Раздел 5. Панель настроек
# =====================================================================


def test_settings_panel_opens(admin_page: Page) -> None:
    """Клик по иконке настроек открывает модальную панель.

    Проверяет:
        - до клика overlay ``#settings-overlay`` отсутствует;
        - после клика по ``#activity-settings`` overlay появляется;
        - в панели присутствует навигация ``.settings-nav-item``.

    Args:
        admin_page: Авторизованная страница.
    """
    assert admin_page.locator("#settings-overlay").count() == 0

    admin_page.click("#activity-settings")
    admin_page.wait_for_selector("#settings-overlay", timeout=5000)

    assert admin_page.locator(".settings-modal").is_visible()
    assert admin_page.locator(".settings-nav-item").count() > 0


def test_settings_panel_closes(admin_page: Page) -> None:
    """Клик по кнопке закрытия скрывает панель настроек.

    Проверяет:
        - после открытия overlay присутствует;
        - после клика по ``#settings-close-btn`` overlay удаляется.

    Args:
        admin_page: Авторизованная страница.
    """
    admin_page.click("#activity-settings")
    admin_page.wait_for_selector("#settings-overlay", timeout=5000)

    admin_page.click("#settings-close-btn")
    admin_page.wait_for_selector(
        "#settings-overlay",
        state="detached",
        timeout=5000,
    )


def test_theme_switch_changes_stylesheet(admin_page: Page) -> None:
    """Смена темы в настройках меняет ``href`` активного stylesheet.

    Проверяет:
        - открытие панели настроек;
        - переход в раздел «Интерфейс»;
        - выбор темы из ``#settings-theme``;
        - изменение ``href`` у ``<link id="theme-stylesheet">``.

    Темы загружаются через ``GET /api/themes`` из каталога
    ``static/css/``; селект заполняется асинхронно.

    Args:
        admin_page: Авторизованная страница.
    """
    admin_page.click("#activity-settings")
    admin_page.wait_for_selector("#settings-overlay", timeout=5000)

    # Переход в раздел «Интерфейс».
    admin_page.click(".settings-nav-item[data-section='interface']")
    admin_page.wait_for_selector("#settings-theme", timeout=5000)

    # Ожидание заполнения селекта (опции загружаются через fetch).
    admin_page.wait_for_function(
        """() => {
            const sel = document.getElementById('settings-theme');
            return sel && sel.options.length > 0
                   && sel.options[0].value !== '';
        }""",
        timeout=5000,
    )

    # Сохранение текущего href stylesheet.
    original_href = admin_page.get_attribute("#theme-stylesheet", "href")

    # Выбор темы, отличной от текущей.
    options = admin_page.eval_on_selector(
        "#settings-theme",
        "sel => Array.from(sel.options).map(o => o.value)",
    )
    assert options, "Список тем пуст"

    # Ищем тему, отличную от текущей.
    target_value: str | None = None
    for opt in options:
        if opt and opt not in (original_href or ""):
            target_value = opt
            break
    assert target_value, "Не найдена тема, отличная от текущей"

    admin_page.select_option("#settings-theme", target_value)

    # Ожидание изменения href stylesheet.
    admin_page.wait_for_function(
        """(orig) => {
            const link = document.getElementById('theme-stylesheet');
            return link && link.href !== orig;
        }""",
        arg=original_href,
        timeout=5000,
    )


def test_theme_switch_adds_cache_busting(admin_page: Page) -> None:
    """Смена темы добавляет ``?v=<buildHash>`` к ``href`` stylesheet.

    Проверяет Фазу 7 (ADR-007): cache-busting тем реализован в
    ``ThemeManager.applyTheme`` — к ``href`` активного stylesheet
    добавляется query-параметр ``?v=<buildHash>``, если
    ``window.DDSApp.buildHash`` содержит непустую строку.

    Сценарий:

    +---+-----------------------------------------------------+
    | № | Описание                                            |
    +===+=====================================================+
    | 1 | Открытие панели настроек.                           |
    +---+-----------------------------------------------------+
    | 2 | Переход в раздел «Интерфейс».                       |
    +---+-----------------------------------------------------+
    | 3 | Ожидание готовности ``#theme-stylesheet`` и         |
    |   | ``window.DDSApp.buildHash``.                        |
    +---+-----------------------------------------------------+
    | 4 | Смена темы на отличную от текущей.                  |
    +---+-----------------------------------------------------+
    | 5 | Проверка: ``href`` содержит ``?v=<buildHash>``.     |
    +---+-----------------------------------------------------+

    Примечание:
        Если ``window.DDSApp.buildHash`` пуст (например, при
        запуске без git-репозитория, когда fallback — ``"dev"``),
        параметр ``?v=dev`` всё равно добавляется. Проверка
        требует непустого ``buildHash``: в smoke-окружении
        ``build_hash`` гарантированно устанавливается
        (fallback ``"dev"``).

    Args:
        admin_page: Авторизованная страница.
    """
    # 1. Открытие панели настроек.
    admin_page.click("#activity-settings")
    admin_page.wait_for_selector("#settings-overlay", timeout=5000)

    # 2. Переход в раздел «Интерфейс».
    admin_page.click(".settings-nav-item[data-section='interface']")
    admin_page.wait_for_selector("#settings-theme", timeout=5000)

    # 3. Ожидание готовности: buildHash доступен через фасад.
    build_hash = _get_build_hash(admin_page)
    assert build_hash, (
        "window.DDSApp.buildHash пуст — cache-busting тем не может "
        "быть проверен. Проверьте регистрацию build_hash в "
        "templates.env.globals и передачу data-build-hash на "
        "#main-init-data."
    )

    # 4. Выбор темы, отличной от текущей.
    options = admin_page.eval_on_selector(
        "#settings-theme",
        "sel => Array.from(sel.options).map(o => o.value)",
    )
    assert options, "Список тем пуст"

    current_theme = admin_page.evaluate(
        """() => {
            const link = document.getElementById('theme-stylesheet');
            if (!link) return '';
            const m = link.href.match(/theme-([a-zA-Z0-9-]+)\\.css/);
            return m ? m[1] : '';
        }"""
    )

    target_value: str | None = None
    for opt in options:
        if opt and opt != current_theme:
            target_value = opt
            break
    assert target_value, "Не найдена тема, отличная от текущей"

    admin_page.select_option("#settings-theme", target_value)

    # 5. Ожидание: href содержит ?v=<buildHash>.
    admin_page.wait_for_function(
        """(expected_hash) => {
            const link = document.getElementById('theme-stylesheet');
            if (!link) return false;
            return link.href.indexOf('?v=' + expected_hash) !== -1;
        }""",
        arg=build_hash,
        timeout=15000,
    )

    # Дополнительная проверка на Python-стороне.
    final_href = admin_page.get_attribute("#theme-stylesheet", "href")
    assert final_href is not None
    assert f"?v={build_hash}" in final_href, (
        f"Ожидался ?v={build_hash} в href, получено: {final_href}"
    )
    assert f"theme-{target_value}.css" in final_href, (
        f"Ожидалась тема theme-{target_value}.css в href, получено: {final_href}"
    )


def test_settings_scan_errors_section(admin_page: Page) -> None:
    """Секция «Ошибки сканирования» загружается в панели настроек.

    Проверяет:
        - переход в раздел «Сканирование»;
        - появление блока ``#settings-scan-errors``;
        - загрузку статистики (``Всего записей: …``);
        - пустое состояние (в smoke-БД ошибок нет).
    """
    admin_page.click("#activity-settings")
    admin_page.wait_for_selector("#settings-overlay", timeout=5000)
    admin_page.click(".settings-nav-item[data-section='scan']")

    admin_page.wait_for_function(
        "() => {"
        "  const el = document.querySelector('#settings-scan-errors-summary');"
        "  return el && el.textContent.includes('Всего записей');"
        "}",
        timeout=5000,
    )

    assert admin_page.locator("#settings-scan-errors").is_visible()
    summary = admin_page.locator("#settings-scan-errors-summary").text_content()
    assert "сканирований: 0" in (summary or "")
    assert "Ошибок нет." in (admin_page.locator("#settings-scan-errors-list").text_content() or "")


def test_document_card_engineer_metadata(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    """Карточка показывает инженерные поля, а не технический контур.

    Проверяет:
        - заголовок содержит код документа без расширения, а не doc_id;
        - нет идентификатора, хеша и даты индексирования;
        - дата изменения — ДД.ММ.ГГГГ без времени;
        - фон карточки прозрачный (не белая «заплатка»).
    """
    admin_page.fill("#search-input", seeded_document["search_term"])
    admin_page.click("#search-form button[type=submit]")
    admin_page.wait_for_selector(".search-result-link", timeout=5000)
    admin_page.locator(".search-result-link").first.click(button="right")

    doc_id = seeded_document["doc_id"]
    panel_id = f"doc-{doc_id}"
    panel = admin_page.locator(f"[data-panel-id='{panel_id}']")
    panel.wait_for(state="visible", timeout=5000)

    meta = panel.locator(f"#doc-meta-{doc_id}")
    meta.wait_for(state="visible", timeout=5000)
    text = meta.inner_text()
    lower = text.lower()
    assert "идентификатор" not in lower
    assert "хеш файла" not in lower
    assert "дата индексирования" not in lower
    assert "дата изменения" in lower
    assert __import__("re").search(r"\d{2}\.\d{2}\.\d{4}", text)

    path_meta = meta.locator(".doc-file-meta__path-value")
    assert path_meta.evaluate("el => getComputedStyle(el).whiteSpace") == "nowrap"

    title = panel.locator(".card__title").inner_text()
    expected_title = seeded_document["file_name"].rsplit(".", 1)[0]
    assert expected_title in title
    assert doc_id not in title

    card = panel.locator(f"#doc-card-{doc_id}")
    card.wait_for(state="visible", timeout=5000)
    background = card.evaluate("el => getComputedStyle(el).backgroundColor")
    assert background in ("rgba(0, 0, 0, 0)", "transparent")


def test_search_file_actions_and_click_opens_card(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    """Иконки PDF/native есть, а клик по имени открывает карточку."""
    admin_page.fill("#search-input", seeded_document["search_term"])
    admin_page.click("#search-form button[type=submit]")
    admin_page.wait_for_selector(".search-result-link", timeout=5000)

    assert admin_page.locator("thead th.search-pages-col").text_content().strip() == "Стр."
    row = admin_page.locator("tr.search-doc-row").first
    actions = row.locator(".file-action")
    assert actions.count() == 2
    assert not actions.nth(0).is_disabled()
    assert actions.nth(1).is_disabled()

    row.locator(".search-result-link").click()
    panel_id = "doc-" + seeded_document["doc_id"]
    admin_page.wait_for_selector(
        f"[data-panel-id='{panel_id}']",
        timeout=5000,
    )
    meta = admin_page.locator(f"#doc-meta-{seeded_document['doc_id']}")
    assert meta.locator(".doc-file-meta__row").count() == 2


def test_filter_keyboard_navigation_and_unconfirmed_clear(admin_page: Page) -> None:
    """Enter ведёт вниз, а невыбранный ввод очищается при уходе фокуса."""
    page = admin_page
    page.wait_for_function(
        "document.getElementById('filter-object')?.getAttribute('role') === 'combobox'"
    )
    obj = page.locator("#filter-object")
    discipline = page.locator("#filter-discipline")
    search = page.locator("#search-input")

    obj.focus()
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "filter-discipline"

    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "filter-document-type"

    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "search-input"

    obj.focus()
    page.keyboard.type("1800")
    discipline.click()
    assert obj.input_value() == ""
    assert page.evaluate("document.activeElement.id") == "filter-discipline"
    search.click()


def _active_element_id(page: Page) -> str:
    return str(page.evaluate("document.activeElement && document.activeElement.id"))


def test_filter_keyboard_enter_empty_and_tab_chain(admin_page: Page) -> None:
    page = admin_page
    page.wait_for_function(
        "document.getElementById('filter-object')?.getAttribute('role') === 'combobox'"
    )
    obj = page.locator("#filter-object")
    obj.focus()

    # Tab / Shift+Tab.
    page.keyboard.press("Tab")
    assert _active_element_id(page) == "filter-discipline"
    page.keyboard.press("Shift+Tab")
    assert _active_element_id(page) == "filter-object"

    # Enter на пустых полях.
    page.keyboard.press("Enter")
    assert _active_element_id(page) == "filter-discipline"
    page.keyboard.press("Enter")
    assert _active_element_id(page) == "filter-document-type"
    page.keyboard.press("Enter")
    assert _active_element_id(page) == "search-input"


def test_filter_escape_clears_unconfirmed_input(admin_page: Page) -> None:
    page = admin_page
    obj = page.locator("#filter-object")
    obj.focus()
    obj.fill("999999")
    page.keyboard.press("Escape")
    assert obj.input_value() == ""


def test_filter_blur_clears_only_unconfirmed_input(admin_page: Page) -> None:
    page = admin_page
    obj = page.locator("#filter-object")
    obj.focus()
    obj.fill("999999")
    page.locator("#filter-discipline").click()
    assert obj.input_value() == ""


def test_autocomplete_component_keyboard_contract(admin_page: Page) -> None:
    """Компонент: стрелки, Enter, подтверждение, blur, Escape."""
    page = admin_page
    page.evaluate(
        """
        () => {
            const input = document.createElement('input');
            input.id = 'ac-test-input';
            const dropdown = document.createElement('div');
            dropdown.id = 'ac-test-dropdown';
            const next = document.createElement('input');
            next.id = 'ac-test-next';
            document.body.append(input, dropdown, next);
            window.__acSelected = null;
            window.__ac = new window.AutocompleteField({
                input: input,
                dropdown: dropdown,
                getSuggestions: (query) => query === 'unconfirmed' ? [] : [
                    {code: 'AAA', displayValue: 'AAA'},
                    {code: 'BBB', displayValue: 'BBB'}
                ],
                renderItem: (item) => '<div>' + item.displayValue + '</div>',
                onSelect: (item) => { window.__acSelected = item.code; },
                onConfirm: () => { next.focus(); },
                onEnter: () => { next.focus(); }
            });
        }
        """
    )
    inp = page.locator("#ac-test-input")
    inp.focus()
    inp.fill("A")
    page.wait_for_selector("#ac-test-dropdown .autocomplete-item")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowUp")
    page.keyboard.press("Enter")
    assert page.evaluate("window.__acSelected") == "AAA"
    assert page.evaluate("document.activeElement.id") == "ac-test-next"

    # Подтверждённое значение переживает blur.
    assert inp.input_value() == "AAA"
    inp.focus()
    page.locator("#ac-test-next").click()
    assert inp.input_value() == "AAA"

    # Enter без выпадающего списка — только переход.
    inp.focus()
    inp.fill("unconfirmed")
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "ac-test-next"
    assert inp.input_value() == ""

    # Escape очищает неподтверждённый ввод.
    inp.focus()
    inp.fill("unconfirmed")
    page.keyboard.press("Escape")
    assert inp.input_value() == ""


def test_document_preview_fullscreen_controls(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    page = admin_page
    doc_id = seeded_document["doc_id"]
    page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {})",
        [doc_id, seeded_document["file_name"]],
    )
    page.wait_for_selector(f"#doc-page-fullscreen-{doc_id}")
    page.locator(f"#doc-page-fullscreen-{doc_id}").click()
    panel = page.locator(".tab-panel.is-fullscreen")
    page.wait_for_selector(".tab-panel.is-fullscreen")
    assert panel.locator(".doc-fullscreen-actions").is_visible()
    assert page.locator(f"#doc-card-{doc_id}").is_visible() is False
    assert panel.locator(".doc-header").is_visible() is False
    assert panel.locator(".doc-nav-controls").is_visible() is True
    assert panel.locator(".doc-fullscreen-card svg").count() == 1
    assert panel.locator(".doc-fullscreen-exit svg").count() == 1

    # Esc выходит из fullscreen.
    page.keyboard.press("Escape")
    page.wait_for_timeout(100)
    assert page.locator(".tab-panel.is-fullscreen").count() == 0
    assert page.locator(f"#doc-card-{doc_id}").is_visible()

    # Повторный вход — проверка кнопок «Карточка» и «Выйти».
    page.locator(f"#doc-page-fullscreen-{doc_id}").click()
    panel = page.locator(".tab-panel.is-fullscreen")
    page.wait_for_selector(".tab-panel.is-fullscreen")
    panel.locator(".doc-fullscreen-card").click()
    assert panel.locator(".doc-fullscreen-hint").is_visible()
    panel.locator(".doc-fullscreen-exit").click()
    page.wait_for_timeout(100)
    assert page.locator(".tab-panel.is-fullscreen").count() == 0
    assert page.locator(f"#doc-card-{doc_id}").is_visible()


def test_filter_arrow_field_navigation(admin_page: Page) -> None:
    page = admin_page
    page.wait_for_function(
        "document.getElementById('filter-object')?.getAttribute('role') === 'combobox'"
    )
    obj = page.locator("#filter-object")
    obj.focus()

    def active() -> str:
        return str(page.evaluate("document.activeElement && document.activeElement.id"))

    page.keyboard.press("ArrowDown")
    assert active() == "filter-discipline"
    page.keyboard.press("ArrowDown")
    assert active() == "filter-document-type"
    page.keyboard.press("ArrowDown")
    assert active() == "filter-file-name"
    page.keyboard.press("ArrowDown")
    assert active() == "search-input"
    page.keyboard.press("ArrowDown")
    assert active() == "filter-object"

    page.keyboard.press("ArrowUp")
    assert active() == "search-input"
    page.keyboard.press("ArrowUp")
    assert active() == "filter-file-name"
    page.keyboard.press("ArrowUp")
    assert active() == "filter-document-type"
    page.keyboard.press("ArrowUp")
    assert active() == "filter-discipline"
    page.keyboard.press("ArrowUp")
    assert active() == "filter-object"
    page.keyboard.press("ArrowUp")
    assert active() == "search-input"


def test_fullscreen_keeps_initial_last_and_pinned_tabs(
    admin_page: Page,
    seeded_documents: list[dict[str, str]],
) -> None:
    page = admin_page
    docs = seeded_documents
    assert len(docs) >= 3

    def open_doc(doc: dict[str, str]) -> None:
        page.evaluate(
            "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {})",
            [doc["doc_id"], doc["file_name"]],
        )
        page.wait_for_selector(f'[data-tab-id="doc-{doc["doc_id"]}"]')

    def tabs() -> list[str]:
        return page.evaluate(
            "Array.from(document.querySelectorAll('.tab[data-tab-id^=\"doc-\"]'))"
            ".map(t => t.dataset.tabId)"
        )

    open_doc(docs[0])
    page.locator(f"#doc-page-fullscreen-{docs[0]['doc_id']}").click()
    page.wait_for_selector(".tab-panel.is-fullscreen")

    open_doc(docs[1])
    assert tabs() == [f"doc-{docs[0]['doc_id']}", f"doc-{docs[1]['doc_id']}"]

    # Временная карточка B закрывается при переходе к C.
    open_doc(docs[2])
    assert tabs() == [f"doc-{docs[0]['doc_id']}", f"doc-{docs[2]['doc_id']}"]

    # Закрепление B сохраняет её при следующем переходе.
    open_doc(docs[1])
    page.locator(".tab-panel.is-fullscreen .doc-fullscreen-card").click()
    open_doc(docs[2])
    assert tabs() == [
        f"doc-{docs[0]['doc_id']}",
        f"doc-{docs[1]['doc_id']}",
        f"doc-{docs[2]['doc_id']}",
    ]

    page.locator(".tab-panel.is-fullscreen .doc-fullscreen-exit").click()
    assert tabs() == [
        f"doc-{docs[0]['doc_id']}",
        f"doc-{docs[1]['doc_id']}",
        f"doc-{docs[2]['doc_id']}",
    ]


def test_name_search_filter_and_persistence(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    """Поле имени: наличие текста само включает поиск по имени."""
    page = admin_page
    name = page.locator("#filter-file-name")
    assert page.locator("#filter-name-only").count() == 0
    name.fill("smoke_test_doc")
    assert page.evaluate("FilterCoordinator.isNameSearchMode()")
    assert page.locator(".sidebar").evaluate(
        "e => e.classList.contains('sidebar--filters-inactive')"
    )
    assert page.locator("#filter-object").is_disabled()

    # Значение не очищается при уходе из поля.
    page.locator("#search-input").click()
    assert name.input_value() == "smoke_test_doc"

    # Очистка текста автоматически возвращает обычные фильтры.
    name.fill("")
    assert not page.evaluate("FilterCoordinator.isNameSearchMode()")
    assert not page.locator("#filter-object").is_disabled()

    # Интеграция с API: имя файла действительно фильтрует результаты.
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=5000)

    name.fill("file-that-does-not-exist")
    page.click("#search-form button[type=submit]")
    page.wait_for_selector("#search-no-results:not(.hidden)", timeout=5000)

    name.fill("")
    assert not page.locator("#filter-object").is_disabled()

    # «Только содержание» даёт такой же визуальный акцент.
    page.locator("#search-content-only").check()
    assert page.locator(".sidebar").evaluate(
        "e => e.classList.contains('sidebar--filters-inactive')"
    )
    assert name.is_disabled()
    page.locator("#search-content-only").uncheck()
    assert not name.is_disabled()

    # Сброс через чип очищает и отдельный поиск по имени.
    name.fill("temporary")
    page.click("#reset-filters-inline")
    assert name.input_value() == ""


def test_name_search_enter_and_arrow_cycle(admin_page: Page) -> None:
    """Enter из имени → поиск; стрелки в name-mode только name↔search."""
    page = admin_page
    page.wait_for_function(
        "document.getElementById('filter-object')?.getAttribute('role') === 'combobox'"
    )
    name = page.locator("#filter-file-name")
    name.fill("TQR")
    name.focus()

    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "search-input"

    page.keyboard.press("ArrowDown")
    assert page.evaluate("document.activeElement.id") == "filter-file-name"
    page.keyboard.press("ArrowDown")
    assert page.evaluate("document.activeElement.id") == "search-input"
    page.keyboard.press("ArrowUp")
    assert page.evaluate("document.activeElement.id") == "filter-file-name"
    page.keyboard.press("ArrowUp")
    assert page.evaluate("document.activeElement.id") == "search-input"

    # После снятия режима Enter из имени всё равно ведёт в поиск.
    name.fill("")
    name.focus()
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "search-input"


def test_filter_applied_section_accent(admin_page: Page) -> None:
    """Выбранный стандартный фильтр получает левую акцентную полосу."""
    page = admin_page
    page.wait_for_function(
        "document.getElementById('filter-object')?.getAttribute('role') === 'combobox'"
    )
    page.evaluate(
        "window.FilterCoordinator.applyVisualState({"
        "object_code: '7350', discipline_code: null, document_type_code: null"
        "})"
    )
    section = page.locator(".filter-standard-section").first
    assert section.evaluate("e => e.classList.contains('filter-section--applied')")
    page.wait_for_function(
        "() => getComputedStyle("
        "document.querySelector('.filter-standard-section')"
        ").borderLeftColor !== 'rgba(0, 0, 0, 0)'"
    )

    page.evaluate(
        "window.FilterCoordinator.applyVisualState({"
        "object_code: null, discipline_code: null, document_type_code: null"
        "})"
    )
    assert not section.evaluate("e => e.classList.contains('filter-section--applied')")


@pytest.mark.parametrize(
    "theme_name",
    ["coffee", "dark", "green", "nord", "ocean", "paper", "contrast"],
)
def test_every_theme_can_be_selected(admin_page: Page, theme_name: str) -> None:
    """Каждая тема из /api/themes переключается и применяется."""
    admin_page.click("#activity-settings")
    admin_page.wait_for_selector("#settings-overlay", timeout=5000)
    admin_page.click(".settings-nav-item[data-section='interface']")
    admin_page.wait_for_selector("#settings-theme", timeout=5000)
    admin_page.wait_for_function(
        """() => {
            const sel = document.getElementById('settings-theme');
            return sel && sel.options.length >= 5;
        }""",
        timeout=5000,
    )
    admin_page.select_option("#settings-theme", theme_name)
    admin_page.wait_for_function(
        """(theme) => {
            const link = document.getElementById('theme-stylesheet');
            return link && link.href.indexOf('theme-' + theme + '.css') !== -1;
        }""",
        arg=theme_name,
        timeout=5000,
    )
    href = admin_page.get_attribute("#theme-stylesheet", "href")
    assert href is not None and f"theme-{theme_name}.css" in href
    assert admin_page.evaluate("localStorage.getItem('dds-theme')") == theme_name
    bg = admin_page.evaluate(
        "getComputedStyle(document.documentElement).getPropertyValue('--bg-editor').trim()"
    )
    assert bg, f"Тема {theme_name} не задала --bg-editor"


def test_system_settings_has_tqr_upload(admin_page: Page) -> None:
    """В системных настройках есть загрузка XLSX-реестра TQR."""
    admin_page.click("#activity-settings")
    admin_page.wait_for_selector("#settings-overlay", timeout=5000)
    admin_page.click(".settings-nav-item[data-section='system']")
    admin_page.wait_for_selector("#settings-tqr-registry-file", timeout=5000)
    assert admin_page.locator("#settings-tqr-registry-file").get_attribute("accept") == ".xlsx"
    assert admin_page.locator("#settings-tqr-upload").is_visible()
    assert (
        "docs/" in admin_page.locator(".settings-hint").filter(has_text="docs/").first.inner_text()
    )


def test_scan_settings_updates_elapsed_time(admin_page: Page) -> None:
    """Время в Настройки → Сканирование обновляется без переоткрытия."""
    first = admin_page.evaluate(
        """() => {
            const host = document.createElement('div');
            host.id = 'settings-content';
            document.body.appendChild(host);
            host.innerHTML = SettingsRenderer.renderScanSection({
                status: 'running', progress_percent: 10,
                processed_files: 10, total_files: 100,
                current_file: 'a.pdf', stage: 'extracting',
                elapsed_seconds: 5, eta_seconds: 45,
                rate_files_per_second: 2,
                indexed_files: 10, duplicate_files: 0,
                skipped_files: 0, error_files: 0
            });
            SettingsRenderer.updateScanSection({
                status: 'running', progress_percent: 20,
                processed_files: 20, total_files: 100,
                current_file: 'b.pdf', stage: 'extracting',
                elapsed_seconds: 65, eta_seconds: 30,
                rate_files_per_second: 2,
                indexed_files: 20, duplicate_files: 0,
                skipped_files: 0, error_files: 0
            });
            return document.getElementById('settings-scan-time').textContent;
        }"""
    )
    assert "1:05" in first
    assert "осталось" in first


def test_system_settings_has_log_directory(admin_page: Page) -> None:
    """В системных настройках есть папка логов по умолчанию dds_logs."""
    admin_page.click("#activity-settings")
    admin_page.wait_for_selector("#settings-overlay", timeout=5000)
    admin_page.click(".settings-nav-item[data-section='system']")
    admin_page.wait_for_selector("#settings-log-directory", timeout=5000)
    assert admin_page.locator("#settings-log-directory").input_value() == "dds_logs"


def test_connection_quality_indicator(admin_page: Page) -> None:
    """Индикатор качества соединения присутствует и инициализируется."""
    admin_page.wait_for_timeout(1500)
    indicator = admin_page.locator("#statusbar-connection")
    assert indicator.is_visible()
    text = indicator.inner_text()
    assert "Связь:" in text
    state = admin_page.evaluate("() => window.ConnectionMonitor.getState()")
    assert state["quality"] in {"unknown", "excellent", "good", "slow", "poor", "offline"}
    assert isinstance(state["samples"], list)


def test_search_sort_and_latest_controls(admin_page: Page) -> None:
    """Сортировка и фильтр последних ревизий отправляются в API."""
    form = admin_page.locator("#search-form")
    sort = admin_page.locator("#search-sort-trigger")
    native_sort = admin_page.locator("#search-sort")
    latest = admin_page.locator("#search-latest-only")
    assert sort.is_visible()
    assert latest.is_visible()
    assert "Сортировка" not in form.inner_text()
    latest_text = admin_page.locator(".search-latest-text").inner_text()
    assert latest_text == "только новые\nревизии"
    assert latest_text == latest_text.lower()
    options = native_sort.locator("option").evaluate_all("els => els.map(e => e.value)")
    assert {"relevance", "date_desc", "date_asc", "name_asc", "name_desc"} <= set(options)
    sort_box = sort.bounding_box()
    latest_box = latest.bounding_box()
    assert sort_box and latest_box
    assert latest_box["x"] > sort_box["x"]
    assert (
        abs((latest_box["y"] + latest_box["height"] / 2) - (sort_box["y"] + sort_box["height"] / 2))
        < 8
    )
    assert 120 <= sort_box["width"] <= 190
    sort.click()
    colors = admin_page.evaluate(
        """() => ({
            trigger: getComputedStyle(document.getElementById('search-sort-trigger')).backgroundColor,
            menu: getComputedStyle(document.getElementById('search-sort-menu')).backgroundColor,
            filter: getComputedStyle(document.getElementById('filter-object')).backgroundColor
        })"""
    )
    assert colors["trigger"] == colors["filter"]
    assert colors["menu"] == colors["filter"]
    admin_page.keyboard.press("Escape")
    sort.click()
    admin_page.locator("#search-sort-menu [data-value='date_desc']").click()
    latest.check()
    admin_page.fill("#search-input", "alpha")
    with admin_page.expect_request(lambda request: "/api/search?" in request.url) as info:
        admin_page.click("#search-form button[type=submit]")
    url = info.value.url
    assert "sort=date_desc" in url
    assert "latest_only=true" in url


def test_document_viewer_navigation_controls(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    """Панель страницы/масштаба и Ctrl+G работают как в Acrobat."""
    page = admin_page
    doc_id = seeded_document["doc_id"]
    page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {})",
        [doc_id, seeded_document["file_name"]],
    )
    page.wait_for_selector(f"#doc-page-input-{doc_id}", timeout=5000)
    assert page.locator(f"#doc-page-input-{doc_id}").input_value() == "1"
    assert page.locator("[data-doc-zoom='out']").is_visible()
    label = page.locator(f"#doc-zoom-label-{doc_id}")
    assert label.is_visible()
    before = label.text_content()
    page.locator("[data-doc-zoom='in']").click()
    page.wait_for_timeout(100)
    assert label.text_content() != before

    page.keyboard.press("Control+g")
    assert (
        page.evaluate("document.activeElement && document.activeElement.id")
        == f"doc-page-input-{doc_id}"
    )


def test_document_pan_both_buttons(admin_page: Page, seeded_document: dict[str, str]) -> None:
    """Левая и правая кнопки панорамируют документ по X/Y."""
    page = admin_page
    doc_id = seeded_document["doc_id"]
    page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {})",
        [doc_id, seeded_document["file_name"]],
    )
    page.wait_for_selector(f"#doc-page-input-{doc_id}", timeout=5000)
    page.wait_for_timeout(1000)
    # Убедимся, что есть renderer и достаточный zoom для обоих осей.
    page.evaluate(
        "id => { const r=window.DDSApp.getDocumentRecord(id);"
        "if (r && r.renderer) r.renderer.setZoom(2.5); }",
        doc_id,
    )
    page.wait_for_timeout(300)
    page.evaluate(
        """() => {
            const s = document.querySelector('.page-render-container');
            if (s) { s.scrollLeft = 0; s.scrollTop = 0; }
        }"""
    )
    box = page.locator(".doc-page-area").bounding_box()
    assert box
    start_x = box["x"] + box["width"] / 2
    # Точка должна быть реально видна в viewport, иначе mouse-события
    # уходят за пределы страницы.
    start_y = min(850, box["y"] + 80)

    def positions() -> dict[str, float]:
        return page.evaluate(
            """() => {
                const a = document.querySelector('.page-render-container');
                const b = document.querySelector('.editor-content');
                const w = document.querySelector('.page-render-wrapper');
                const m = new DOMMatrixReadOnly(w
                    ? getComputedStyle(w).transform : 'none');
                return {
                    aLeft: a ? a.scrollLeft : 0,
                    aTop: a ? a.scrollTop : 0,
                    panX: m.m41,
                    panY: m.m42,
                    bLeft: b ? b.scrollLeft : 0,
                    bTop: b ? b.scrollTop : 0
                };
            }"""
        )

    before = positions()
    page.mouse.move(start_x, start_y)
    page.mouse.down(button="left")
    page.mouse.move(start_x - 100, start_y - 100, steps=5)
    page.mouse.up(button="left")
    page.wait_for_timeout(100)
    after_left = positions()
    assert after_left["panX"] != before["panX"]
    assert after_left["panY"] != before["panY"]

    page.evaluate(
        "() => { const b=document.querySelector('.editor-content'); if (b) b.scrollTop=0; }"
    )
    before_right = positions()
    page.mouse.move(start_x, start_y)
    page.mouse.down(button="right")
    page.mouse.move(start_x - 80, start_y - 80, steps=5)
    page.mouse.up(button="right")
    page.wait_for_timeout(100)
    after_right = positions()
    assert after_right["panX"] != before_right["panX"]
    assert after_right["panY"] != before_right["panY"]


def test_search_result_document_column_wide_and_centered(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    """Колонка документа широкая, имя центрировано по вертикали."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-doc-row", timeout=10000)
    row = page.locator(".search-doc-row").first
    cell = row.locator(".search-document-cell")
    link = row.locator(".search-result-link")
    row_box = row.bounding_box()
    cell_box = cell.bounding_box()
    link_box = link.bounding_box()
    assert row_box and cell_box and link_box
    assert 250 <= cell_box["width"] <= 350
    assert cell_box["width"] > 0.20 * row_box["width"]
    style = link.evaluate(
        "el => ({whiteSpace: getComputedStyle(el).whiteSpace,"
        " textOverflow: getComputedStyle(el).textOverflow})"
    )
    assert style["whiteSpace"] == "normal"
    assert style["textOverflow"] == "clip"


def test_search_standard_name_is_truncated_to_ellipsis(
    admin_page: Page,
    seeded_documents: list[dict[str, str]],
) -> None:
    """Хвост имени скрыт, полное имя остаётся в title."""
    page = admin_page
    target = seeded_documents[3]
    page.fill("#search-input", target["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=10000)
    link = page.locator(".search-result-link").first
    assert link.inner_text() == "1800-1410-214-DTL-001-3-AS001-0..."
    assert target["file_name"] in (link.get_attribute("title") or "")
    cell = page.locator(".search-document-cell").first
    width = cell.bounding_box()["width"]
    assert width >= 290


def test_statusbar_does_not_auto_refresh_heavy_index(admin_page: Page) -> None:
    """Статус-бар не запускает тяжёлый refresh индекса при загрузке."""
    page = admin_page
    requests: list[str] = []
    page.on("request", lambda request: requests.append(request.url))
    page.reload()
    page.wait_for_selector("#search-form", timeout=10000)
    page.wait_for_timeout(2000)
    assert not any("/api/index/status?refresh=true" in url for url in requests)
    bar = page.locator("#statusbar-index").inner_text()
    assert "нет связи" not in bar.lower()
    assert page.locator("#statusbar-job").is_hidden()


def test_theme_stale_alias_and_unknown_fallbacks(admin_page: Page) -> None:
    """Старые и неизвестные значения localStorage не оставляют base-тему."""
    page = admin_page
    try:
        page.evaluate("localStorage.setItem('dds-theme', 'coffe')")
        page.reload()
        page.wait_for_selector("#theme-stylesheet", state="attached", timeout=5000)
        page.wait_for_function(
            """() => (document.getElementById('theme-stylesheet')?.href || '')
                .includes('theme-coffee.css')""",
            timeout=5000,
        )
        assert "theme-coffe.css" not in page.get_attribute("#theme-stylesheet", "href")

        page.evaluate("localStorage.setItem('dds-theme', 'legacy-unknown')")
        page.reload()
        page.wait_for_selector("#theme-stylesheet", state="attached", timeout=5000)
        page.wait_for_function(
            """() => (document.getElementById('theme-stylesheet')?.href || '')
                .includes('theme-dark.css')""",
            timeout=5000,
        )
    finally:
        page.evaluate("localStorage.setItem('dds-theme', 'dark')")
        page.reload()
        page.wait_for_selector("#search-form", timeout=5000)


def test_theme_uses_cookie_when_local_storage_is_empty(admin_page: Page) -> None:
    """Тема сохраняется в cookie для клиентов без localStorage."""
    page = admin_page
    try:
        page.evaluate("""() => {
            localStorage.removeItem('dds-theme');
            document.cookie = 'dds-theme=coffee; Path=/; SameSite=Lax';
        }""")
        page.reload()
        page.wait_for_selector("#theme-stylesheet", state="attached", timeout=5000)
        page.wait_for_function(
            """() => (document.getElementById('theme-stylesheet')?.href || '')
                .includes('theme-coffee.css')""",
            timeout=5000,
        )
    finally:
        page.evaluate("""() => {
            localStorage.setItem('dds-theme', 'dark');
            document.cookie = 'dds-theme=; Path=/; Max-Age=0';
        }""")
        page.reload()
        page.wait_for_selector("#search-form", timeout=5000)


def test_theme_switch_changes_visual_palette(admin_page: Page) -> None:
    """Разные темы дают разные вычисленные цвета, а не только href."""
    page = admin_page
    page.click("#activity-settings")
    page.wait_for_selector("#settings-overlay", timeout=5000)
    page.click(".settings-nav-item[data-section='interface']")
    page.wait_for_selector("#settings-theme", timeout=5000)
    page.wait_for_function(
        """() => document.getElementById('settings-theme')?.options.length > 1""",
        timeout=5000,
    )
    backgrounds = page.evaluate(
        """async () => {
            const out = {};
            for (const name of ['dark', 'coffee', 'green', 'nord', 'ocean']) {
                ThemeManager.applyTheme(name);
                await new Promise((resolve) => {
                    const link = document.getElementById('theme-stylesheet');
                    if (link && link.sheet) {
                        setTimeout(resolve, 50);
                        return;
                    }
                    const done = () => setTimeout(resolve, 50);
                    if (link) link.addEventListener('load', done, { once: true });
                    setTimeout(done, 500);
                });
                out[name] = getComputedStyle(document.body).backgroundColor;
            }
            return out;
        }"""
    )
    assert len(set(backgrounds.values())) >= 3
    page.evaluate("ThemeManager.applyTheme('dark')")
    page.click("#settings-close-btn")


def test_theme_api_failure_is_retried(admin_page: Page) -> None:
    """Временный сбой /api/themes не закрепляет клиент на dark навсегда."""
    page = admin_page
    page.route(
        "**/api/themes",
        lambda route: route.fulfill(
            status=500,
            content_type="application/json",
            body='{"detail":"temporary"}',
        ),
    )
    try:
        page.reload()
        page.wait_for_selector("#search-form", timeout=5000)
        page.click("#activity-settings")
        page.wait_for_selector("#settings-overlay", timeout=5000)
        page.click(".settings-nav-item[data-section='interface']")
        page.wait_for_selector("#settings-theme", timeout=5000)
        page.wait_for_function(
            """() => document.getElementById('settings-theme')?.options.length === 1""",
            timeout=5000,
        )
        page.unroute("**/api/themes")
        page.click("#settings-close-btn")
        page.click("#activity-settings")
        page.wait_for_selector("#settings-overlay", timeout=5000)
        page.click(".settings-nav-item[data-section='interface']")
        page.wait_for_function(
            """() => document.getElementById('settings-theme')?.options.length > 1""",
            timeout=5000,
        )
    finally:
        page.unroute("**/api/themes")
        page.reload()
        page.wait_for_selector("#search-form", timeout=5000)


def test_search_lazy_page_loading(admin_page: Page) -> None:
    """Первый ответ содержит страницы_total; раскрытие догружает страницы."""
    page = admin_page
    calls: list[str] = []

    def handler(route) -> None:
        url = route.request.url
        calls.append(url)
        data = {
            "query": "alpha",
            "total": 1,
            "sort": "relevance",
            "latest_only": False,
            "results": [
                {
                    "doc_id": "lazy-doc",
                    "file_path": "TDM/lazy-doc.pdf",
                    "relevance_score": 1.0,
                    "last_modified": "2026-01-01T00:00:00+00:00",
                    "standard_name": "lazy-doc",
                    "pages_total": 3,
                    "pages": [
                        {
                            "page_number": 0,
                            "snippet": "alpha first",
                            "terms": ["alpha"],
                        }
                    ],
                    "has_tqr": False,
                    "has_as": False,
                    "is_fd": False,
                    "has_native": False,
                    "native_file_name": None,
                    "native_extension": None,
                }
            ],
        }
        if "doc_id=lazy-doc" in url:
            data["results"][0]["pages"] = [
                {"page_number": i, "snippet": f"alpha page {i}", "terms": ["alpha"]}
                for i in range(3)
            ]
        route.fulfill(
            status=200,
            content_type="application/json",
            body=__import__("json").dumps(data),
        )

    page.route("**/api/search?*", handler)
    try:
        page.fill("#search-input", "alpha")
        page.click("#search-form button[type=submit]")
        page.wait_for_selector(".search-doc-row", timeout=10000)
        assert "3 шт." in page.locator(".search-pages-cell").inner_text()
        assert any("page_limit=1" in url for url in calls)
        page.locator(".search-expand-btn").click()
        page.wait_for_function(
            """() => document.querySelectorAll('.search-page-row').length === 3""",
            timeout=5000,
        )
        assert any("doc_id=lazy-doc" in url for url in calls)
    finally:
        page.unroute("**/api/search?*")
        page.fill("#search-input", "")


# =====================================================================
# Мобильные сценарии (viewport 390x844)
# =====================================================================


def _assert_mobile_no_horizontal_overflow(page: Page) -> None:
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")


def test_mobile_login_search_and_filters(
    page: Page,
    smoke_credentials: dict[str, str],
    seeded_document: dict[str, Any],
) -> None:
    """Мобильный вход, открытие фильтров и карточки результатов."""
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto("/login")
    _assert_mobile_no_horizontal_overflow(page)
    page.fill("#username", smoke_credentials["username"])
    page.fill("#password", smoke_credentials["password"])
    page.click("button[type=submit]")
    page.wait_for_selector("#search-form", timeout=10000)

    _assert_mobile_no_horizontal_overflow(page)
    assert page.locator("#mobile-filters-toggle").is_visible()
    assert page.locator("#filters-sidebar").bounding_box()["x"] < 0

    page.click("#mobile-filters-toggle")
    assert page.evaluate("document.body.classList.contains('mobile-filters-open')")
    page.wait_for_timeout(350)
    assert page.locator("#filters-sidebar").bounding_box()["x"] >= 0
    page.click("#mobile-filters-close")
    assert not page.evaluate("document.body.classList.contains('mobile-filters-open')")

    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-doc-row", timeout=15000)
    _assert_mobile_no_horizontal_overflow(page)
    row = page.locator(".search-doc-row").first
    assert row.bounding_box()["width"] <= 390
    assert page.locator("#search-results-wrapper thead").is_hidden()


def test_mobile_document_and_set_panel(
    admin_page: Page,
    seeded_document: dict[str, Any],
) -> None:
    """Мобильный документ: комплект скрыт и открывается кнопкой."""
    page = admin_page
    page.set_viewport_size({"width": 390, "height": 844})
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".doc-title-block", timeout=15000)

    _assert_mobile_no_horizontal_overflow(page)
    assert page.locator(".doc-mobile-set-toggle").first.is_visible()
    panel = page.locator(".doc-set-panel").first
    assert not panel.is_visible()
    page.locator(".doc-mobile-set-toggle").first.click()
    page.wait_for_timeout(200)
    assert panel.is_visible()
    set_head = page.locator("[data-rail-section='set'] .doc-rail__head").first
    if set_head.get_attribute("aria-expanded") == "false":
        set_head.click()
        page.wait_for_timeout(100)
    assert "комплект не обнаружен" in panel.inner_text().lower()
    _assert_mobile_no_horizontal_overflow(page)


def test_mobile_settings_modal_fits_viewport(admin_page: Page) -> None:
    """Настройки на телефоне занимают экран и не создают overflow."""
    admin_page.set_viewport_size({"width": 390, "height": 844})
    admin_page.click("#activity-settings")
    admin_page.wait_for_selector("#settings-overlay", timeout=5000)
    modal = admin_page.locator("#settings-overlay .settings-modal")
    box = modal.bounding_box()
    assert box is not None
    assert box["width"] <= 390
    assert box["height"] <= 844
    admin_page.click(".settings-nav-item[data-section='logs']")
    admin_page.wait_for_selector("#settings-logs-refresh", timeout=10000)
    _assert_mobile_no_horizontal_overflow(admin_page)
    admin_page.click("#settings-close-btn")


def test_settings_logs_section_renders(admin_page: Page) -> None:
    """Администратор видит список логов и кнопку скачивания."""
    admin_page.click("#activity-settings")
    admin_page.wait_for_selector("#settings-overlay", timeout=5000)
    admin_page.click(".settings-nav-item[data-section='logs']")
    admin_page.wait_for_selector("#settings-logs-refresh", timeout=10000)
    assert admin_page.locator("#settings-logs-download-all").is_visible()
    # Smoke-конфиг может не иметь лог-файлов; проверяем оба состояния.
    assert (
        admin_page.locator(".settings-logs-table").count() >= 1
        or "Файлы логов не найдены" in admin_page.locator("#settings-content").inner_text()
    )
    _assert_mobile_no_horizontal_overflow(admin_page)
    admin_page.click("#settings-close-btn")


def test_settings_rb_doc_card_section_renders(admin_page: Page) -> None:
    """Администратор видит импорт RB_DocCard с выбором файла."""
    admin_page.click("#activity-settings")
    admin_page.wait_for_selector("#settings-overlay", timeout=5000)
    admin_page.click(".settings-nav-item[data-section='rb-doc-card']")
    admin_page.wait_for_selector("#settings-rb-file", timeout=5000)
    assert admin_page.locator("#settings-rb-preview").is_visible()
    assert admin_page.locator("#settings-rb-apply").is_disabled()
    admin_page.click("#settings-close-btn")


def test_search_results_card_fills_to_status_bar(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    """Карточка результатов заканчивается у статус-бара, без пустого низа."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-doc-row", timeout=10000)
    card = page.locator("#search-results-container .card").bounding_box()
    status = page.locator(".status-bar").bounding_box()
    assert card is not None and status is not None
    assert card["width"] > 0
    assert card["y"] + card["height"] <= status["y"] + 2
    assert page.locator("#search-pagination").count() == 1
    assert page.locator("#search-results-wrapper").evaluate(
        "(el) => el.scrollHeight <= el.clientHeight + 2"
    )


def test_search_panel_frame_has_two_states(admin_page: Page) -> None:
    """Без чипов — компактная рамка; с чипами рамка содержит строку чипов."""
    page = admin_page
    row = page.locator("#active-filters")
    assert row.is_hidden()
    assert page.locator("#save-search").is_visible()

    page.evaluate("FilterCoordinator.applySaved({object_code: '2840'})")
    page.wait_for_timeout(150)
    assert row.is_visible()
    assert page.locator("#save-search").is_visible()
    card = page.locator("#search-panel-card").bounding_box()
    row_box = row.bounding_box()
    assert card and row_box
    assert card["y"] + card["height"] >= row_box["y"] + row_box["height"] - 2

    page.locator("#active-filters-clear").click()
    page.wait_for_timeout(100)
    assert row.is_hidden()
    assert page.locator("#save-search").is_visible()

    page.locator("#search-latest-only").check()
    page.wait_for_timeout(100)
    assert page.locator("#active-filters-list .active-filter-chip").count() == 0
    assert row.is_hidden()
    assert page.locator("#reset-filters-inline").is_visible()
    page.locator("#reset-filters-inline").click()
    page.wait_for_timeout(100)
    assert page.locator("#search-latest-only").is_checked() is False


def test_search_panel_values_roles_and_titles(admin_page: Page) -> None:
    """В чипах только значения; роли нейтральны; полные названия в title."""
    page = admin_page
    page.evaluate("""FilterCoordinator.applySaved({
        object_code: '2840',
        discipline_code: '270',
        document_type_code: 'BKD',
        only_fd: true,
        only_as: true,
        only_tqr: true
    })""")
    page.wait_for_timeout(150)
    chips = page.locator("#active-filters-list .active-filter-chip")
    assert chips.count() == 6
    texts = [text.replace("\n", " ").strip() for text in chips.all_inner_texts()]
    assert texts == ["2840 ×", "270 ×", "BKD ×", "FD ×", "AS ×", "TQR ×"]
    assert "WBS" not in " ".join(texts)
    assert "Дисциплина" not in " ".join(texts)
    assert chips.nth(0).get_attribute("title") == "WBS 2840"
    assert chips.nth(1).get_attribute("title") == "Дисциплина 270"
    assert chips.nth(2).get_attribute("title") == "Тип документа BKD"
    assert chips.nth(3).evaluate("e => e.classList.contains('search-filter-chip--role')")
    page.evaluate("FilterCoordinator.reset(); SearchPanel.render()")


def test_saved_chip_x_is_visible_and_deletes(admin_page: Page) -> None:
    page = admin_page
    username = page.locator("#main-init-data").get_attribute("data-username")
    key = "dds_saved_searches:" + username
    page.evaluate(
        """([key, item]) => localStorage.setItem(key, JSON.stringify([item]))""",
        [key, {"query": "saved-x", "filters": {}, "label": "saved-x"}],
    )
    page.evaluate("SearchPanel.render()")
    page.wait_for_timeout(100)
    remove = page.locator(".saved-searches-inline__remove")
    assert remove.count() == 1
    assert remove.is_visible()
    remove.click()
    page.wait_for_timeout(100)
    assert page.evaluate("(k) => JSON.parse(localStorage.getItem(k) || '[]').length", key) == 0


def test_saved_chips_refit_after_filter_change(admin_page: Page) -> None:
    """При снятии фильтров в строку возвращается больше сохранённых."""
    page = admin_page
    username = page.locator("#main-init-data").get_attribute("data-username")
    key = "dds_saved_searches:" + username
    names = [
        "Насосное оборудование",
        "Гидрошпонка",
        "Насосы",
        "Раздел 5",
        "TQR июль",
        "Объект 3140",
        "Гидроизоляция",
        "Раздел 7",
        "TQR август",
        "Объект 2510",
        "Насосная станция",
        "Приложение Г",
    ]
    items = [{"query": name, "filters": {}, "label": name, "latest_only": False} for name in names]
    page.evaluate(
        """([key, items]) => localStorage.setItem(key, JSON.stringify(items))""",
        [key, items],
    )
    page.evaluate("""FilterCoordinator.applySaved({
        object_code: '2840', discipline_code: '270', document_type_code: 'BKD',
        only_fd: true, only_as: true, only_tqr: true
    })""")
    page.wait_for_timeout(150)
    heavy = page.evaluate(
        "Array.from(document.querySelectorAll('.search-saved-chip')).filter(e => e.offsetParent !== null).length"
    )
    page.evaluate("FilterCoordinator.applySaved({object_code: '2840'})")
    page.wait_for_timeout(150)
    light = page.evaluate(
        "Array.from(document.querySelectorAll('.search-saved-chip')).filter(e => e.offsetParent !== null).length"
    )
    assert light > heavy
    assert heavy >= 1


def test_filter_only_disables_search_and_skips_tab(admin_page: Page) -> None:
    page = admin_page
    page.fill("#search-input", "saved query")
    page.locator("#search-filter-only").check()
    page.wait_for_timeout(100)
    assert page.locator("#search-input").is_disabled()
    assert page.locator("#search-filter-only").is_checked()
    page.locator("#search-submit").focus()
    page.keyboard.press("Tab")
    # ★ остаётся в строке поиска; отключённое поле запроса пропускается.
    assert page.evaluate("document.activeElement.id") == "save-search"
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.id") == "search-sort-trigger"
    page.locator("#search-filter-only").uncheck()
    assert page.locator("#search-input").is_enabled()
    assert page.input_value("#search-input") == "saved query"


def test_palette_saved_tab_lists_and_applies(admin_page: Page) -> None:
    page = admin_page
    username = page.locator("#main-init-data").get_attribute("data-username")
    key = "dds_saved_searches:" + username
    page.evaluate(
        """([key, item]) => localStorage.setItem(key, JSON.stringify([item]))""",
        [key, {"query": "palette-saved", "filters": {}, "label": "palette-saved"}],
    )
    page.keyboard.press("F2")
    page.wait_for_timeout(150)
    page.locator('[data-palette-tab="saved"]').click()
    page.wait_for_timeout(100)
    rows = page.locator(".command-palette__saved")
    assert rows.count() == 1
    page.locator(".command-palette__saved-apply").click()
    page.wait_for_timeout(150)
    assert page.input_value("#search-input") == "palette-saved"

    page.keyboard.press("F2")
    page.wait_for_timeout(100)
    page.locator('[data-palette-tab="saved"]').click()
    page.locator(".command-palette__saved-remove").click()
    page.wait_for_timeout(100)
    assert page.evaluate("(k) => JSON.parse(localStorage.getItem(k) || '[]').length", key) == 0
    assert page.locator("#save-search").get_attribute("data-save-state") == "unsaved"
    assert not page.locator("#save-search").evaluate("e => e.classList.contains('is-saved')")


def test_save_button_is_after_search_and_before_input(admin_page: Page) -> None:
    page = admin_page
    submit = page.locator("#search-submit").bounding_box()
    save = page.locator("#save-search").bounding_box()
    field = page.locator("#search-input").bounding_box()
    assert submit and save and field
    assert submit["x"] + submit["width"] <= save["x"]
    assert save["x"] + save["width"] <= field["x"]
    assert page.locator("#search-form #save-search").count() == 1
    assert page.locator("#save-search-inline").count() == 0


def test_palette_history_command_opens_saved_tab(admin_page: Page) -> None:
    page = admin_page
    username = page.locator("#main-init-data").get_attribute("data-username")
    key = "dds_saved_searches:" + username
    page.evaluate(
        """([key, item]) => localStorage.setItem(key, JSON.stringify([item]))""",
        [key, {"query": "history", "filters": {}, "label": "history"}],
    )
    page.keyboard.press("F2")
    page.wait_for_timeout(100)
    command = page.locator(".command-palette__item", has_text="История запросов")
    assert command.count() == 1
    command.click()
    page.wait_for_timeout(150)
    assert page.locator('.command-palette__tab.is-active[data-palette-tab="saved"]').count() == 1
    assert page.locator(".command-palette__saved").count() == 1


def test_filter_only_empty_query_fits_viewport(
    admin_page: Page,
    seeded_documents: list[dict[str, str]],
) -> None:
    """Пустой запрос (фильтры) должен заполнять экран, а не оставлять пустоту."""
    page = admin_page
    page.fill("#search-input", seeded_documents[0]["search_term"])
    page.click("#search-submit")
    page.wait_for_selector(".search-doc-row", timeout=10000)
    page.wait_for_timeout(500)
    text_rows = page.locator(".search-doc-row").count()

    page.fill("#search-input", "")
    page.locator("#search-filter-only").check()
    page.wait_for_timeout(100)
    page.click("#search-submit")
    page.wait_for_timeout(800)
    filter_rows = page.locator(".search-doc-row").count()
    assert filter_rows > text_rows

    metrics = page.evaluate(
        """() => {
            const wrapper = document.getElementById('search-results-wrapper');
            const card = document.querySelector('#search-results-container .card');
            const status = document.querySelector('.status-bar');
            return {
                overflow: wrapper.scrollHeight - wrapper.clientHeight,
                cardBottom: card.getBoundingClientRect().bottom,
                statusTop: status.getBoundingClientRect().top
            };
        }"""
    )
    assert metrics["overflow"] <= 2
    assert metrics["cardBottom"] <= metrics["statusTop"] + 2
    page.locator("#search-filter-only").uncheck()


def test_save_star_state_machine(admin_page: Page) -> None:
    """★: empty → unsaved → saved → unsaved → empty, включая удаление чипа."""
    page = admin_page
    username = page.locator("#main-init-data").get_attribute("data-username")
    key = "dds_saved_searches:" + username
    page.evaluate("(k) => localStorage.removeItem(k)", key)
    star = page.locator("#save-search")

    def state() -> str:
        return star.get_attribute("data-save-state") or ""

    page.fill("#search-input", "state-machine")
    page.wait_for_timeout(100)
    assert state() == "unsaved"
    assert not star.is_disabled()
    assert not star.evaluate("e => e.classList.contains('is-saved')")

    star.click()
    page.wait_for_timeout(150)
    assert state() == "saved"
    assert star.evaluate("e => e.classList.contains('is-saved')")

    page.fill("#search-input", "state-machine-2")
    page.wait_for_timeout(100)
    assert state() == "unsaved"
    assert not star.evaluate("e => e.classList.contains('is-saved')")

    # Удаление единственного сохранённого чипа скрывает строку, но ★
    # обязана перейти в unsaved, а не остаться «сохранённой».
    page.locator(".search-saved-chip__remove").first.click()
    page.wait_for_timeout(100)
    assert page.locator("#active-filters").is_hidden()
    assert state() == "unsaved"
    assert not star.evaluate("e => e.classList.contains('is-saved')")

    star.click()
    page.wait_for_timeout(100)
    assert state() == "saved"
    page.locator(".search-saved-chip__remove").first.click()
    page.wait_for_timeout(100)
    assert state() == "unsaved"

    page.fill("#search-input", "")
    page.wait_for_timeout(100)
    assert state() == "empty"
    assert star.is_disabled()

    page.fill("#search-input", "again")
    page.wait_for_timeout(100)
    assert state() == "unsaved"
    assert not star.is_disabled()


def test_filter_role_tiles_two_centered_rows_without_checkboxes(
    admin_page: Page,
) -> None:
    page = admin_page
    tiles = page.locator(".filter-role-tile")
    assert tiles.count() == 6
    assert page.locator(".filter-role-symbol").count() == 3
    assert page.locator(".filter-role-code").all_inner_texts() == ["TQR", "FD", "AS"]
    assert page.locator(".sidebar__header").is_hidden()
    assert page.locator(".filter-mode-title").count() == 0
    assert [tile.get_attribute("title") for tile in tiles.all()] == [
        "Только TQR",
        "Только FD",
        "Только AS",
        "Только фильтр",
        "Только содержание",
        "Только теги",
    ]
    boxes = tiles.evaluate_all(
        "els => els.map(e => ({x: e.getBoundingClientRect().x,"
        " right: e.getBoundingClientRect().right,"
        " y: Math.round(e.getBoundingClientRect().y),"
        " w: e.getBoundingClientRect().width}))"
    )
    assert len({box["y"] for box in boxes[:3]}) == 1
    assert len({box["y"] for box in boxes[3:]}) == 1
    assert boxes[0]["y"] < boxes[3]["y"]
    assert max(box["w"] for box in boxes) - min(box["w"] for box in boxes) <= 1
    field = page.locator("#filter-object").bounding_box()
    assert field
    assert min(box["x"] for box in boxes) >= field["x"]
    assert page.locator("#search-content-only").evaluate("e => getComputedStyle(e).opacity") == "0"
    before = page.locator(".filter-role-tile.filter-content-only").evaluate(
        "e => getComputedStyle(e).backgroundColor"
    )
    page.locator(".filter-role-tile.filter-content-only").click()
    page.wait_for_timeout(100)
    assert page.locator("#search-content-only").is_checked()
    after = page.locator(".filter-role-tile.filter-content-only").evaluate(
        "e => getComputedStyle(e).backgroundColor"
    )
    assert after != before
    page.locator(".filter-role-tile.filter-content-only").click()


def test_inline_reset_tracks_modes_and_disappears(admin_page: Page) -> None:
    """Сброс не должен «залипать» после снятия режима/очистки имени."""
    page = admin_page
    reset = page.locator("#reset-filters-inline")
    assert reset.is_hidden()

    content = page.locator(".filter-role-tile.filter-content-only")
    content.click()
    page.wait_for_timeout(100)
    assert reset.is_visible()
    content.click()
    page.wait_for_timeout(100)
    assert reset.is_hidden()

    filter_mode = page.locator('.filter-role-tile[title="Только фильтр"]')
    filter_mode.click()
    page.wait_for_timeout(100)
    assert reset.is_visible()
    filter_mode.click()
    page.wait_for_timeout(100)
    assert reset.is_hidden()

    page.fill("#filter-file-name", "temporary-name")
    page.wait_for_timeout(100)
    assert reset.is_visible()
    page.fill("#filter-file-name", "")
    page.wait_for_timeout(100)
    assert reset.is_hidden()

    page.locator("#search-latest-only").check()
    page.wait_for_timeout(100)
    assert reset.is_visible()
    page.locator("#search-latest-only").uncheck()
    page.wait_for_timeout(100)
    assert reset.is_hidden()


def test_role_and_filter_dot_colors_follow_theme(admin_page: Page) -> None:
    page = admin_page

    def theme_colors() -> dict[str, str]:
        return page.evaluate(
            """() => {
                const read = (name) => {
                    const probe = document.createElement('div');
                    probe.style.color = `var(${name})`;
                    document.body.appendChild(probe);
                    const value = getComputedStyle(probe).color;
                    probe.remove();
                    return value;
                };
                const dot = document.querySelector(
                    '.filter-standard-section[data-filter-accent="object"] '
                    + '.sidebar__section-title'
                );
                const tile = document.querySelectorAll('.filter-role-tile')[1];
                return {
                    accent: read('--fg-accent'),
                    input: read('--bg-input'),
                    border: read('--border-color'),
                    selected: read('--bg-selected'),
                    dot: getComputedStyle(dot, '::before').backgroundColor,
                    tileBg: getComputedStyle(tile).backgroundColor,
                    tileBorder: getComputedStyle(tile).borderTopColor
                };
            }"""
        )

    page.evaluate("ThemeManager.applyTheme('green')")
    page.wait_for_timeout(300)
    green = theme_colors()
    assert green["dot"] == green["accent"]
    assert green["tileBg"] == green["input"]
    assert green["tileBorder"] == green["border"]

    page.locator(".filter-role-tile").first.click()
    page.wait_for_timeout(250)
    selected = page.locator(".filter-role-tile").first.evaluate(
        """e => ({
            border: getComputedStyle(e).borderTopColor,
            bg: getComputedStyle(e).backgroundColor,
            color: getComputedStyle(e).color
        })"""
    )
    assert selected["border"] == green["accent"]
    assert selected["bg"] == green["selected"]
    page.locator(".filter-role-tile").first.click()

    page.evaluate("ThemeManager.applyTheme('nord')")
    page.wait_for_timeout(300)
    nord = theme_colors()
    assert nord["dot"] == nord["accent"]
    assert nord["accent"] != green["accent"]
    assert nord["dot"] != green["dot"]
    assert nord["tileBg"] == nord["input"]
    assert nord["tileBorder"] == nord["border"]
    page.evaluate("ThemeManager.applyTheme('dark')")


def test_filter_chips_follow_theme(admin_page: Page) -> None:
    page = admin_page
    page.evaluate("FilterCoordinator.applySaved({object_code: '2840'})")
    page.locator("#save-search").click()
    page.locator("#filter-fd-only").check()
    page.wait_for_timeout(200)
    assert page.locator(".search-filter-chip--object").count() == 1
    assert page.locator(".search-filter-chip--role").count() == 1
    assert page.locator(".search-saved-chip").count() == 1

    def colors() -> dict[str, str]:
        return page.evaluate(
            """() => {
                const read = (name) => {
                    const probe = document.createElement('div');
                    probe.style.color = `var(${name})`;
                    document.body.appendChild(probe);
                    const value = getComputedStyle(probe).color;
                    probe.remove();
                    return value;
                };
                const style = (selector) => {
                    const el = document.querySelector(selector);
                    const cs = getComputedStyle(el);
                    return {
                        border: cs.borderTopColor,
                        bg: cs.backgroundColor,
                        color: cs.color
                    };
                };
                return {
                    accent: read('--fg-accent'),
                    input: read('--bg-input'),
                    hover: read('--bg-hover'),
                    border: read('--border-color'),
                    primary: read('--fg-primary'),
                    secondary: read('--fg-secondary'),
                    standard: style('.search-filter-chip--object'),
                    role: style('.search-filter-chip--role'),
                    saved: style('.search-saved-chip')
                };
            }"""
        )

    page.evaluate("ThemeManager.applyTheme('green')")
    page.wait_for_timeout(300)
    green = colors()
    assert green["standard"]["border"] == green["accent"]
    assert green["standard"]["bg"] == green["input"]
    assert green["standard"]["color"] == green["primary"]
    assert green["role"]["border"] == green["border"]
    assert green["role"]["bg"] == green["hover"]
    assert green["role"]["color"] == green["secondary"]
    assert green["saved"]["border"] == green["accent"]
    assert green["saved"]["bg"] == green["input"]
    assert green["saved"]["color"] == green["primary"]

    page.evaluate("ThemeManager.applyTheme('nord')")
    page.wait_for_timeout(300)
    nord = colors()
    assert nord["accent"] != green["accent"]
    assert nord["standard"]["border"] == nord["accent"]
    assert nord["standard"]["bg"] == nord["input"]
    assert nord["saved"]["border"] == nord["accent"]
    assert nord["saved"]["bg"] == nord["input"]
    assert nord["role"]["border"] == nord["border"]
    assert nord["role"]["bg"] == nord["hover"]
    page.evaluate("ThemeManager.applyTheme('dark')")


def test_search_controls_follow_theme(admin_page: Page) -> None:
    page = admin_page
    page.evaluate("ThemeManager.applyTheme('green')")
    page.wait_for_timeout(300)
    page.evaluate("FilterCoordinator.applySaved({object_code: '2840'})")
    page.locator("#save-search").click()
    page.wait_for_timeout(200)
    page.mouse.move(700, 700)

    def values() -> dict[str, str]:
        return page.evaluate(
            """() => {
                const read = (name) => {
                    const probe = document.createElement('div');
                    probe.style.color = `var(${name})`;
                    document.body.appendChild(probe);
                    const value = getComputedStyle(probe).color;
                    probe.remove();
                    return value;
                };
                const style = (selector) => {
                    const cs = getComputedStyle(document.querySelector(selector));
                    return {
                        color: cs.color,
                        border: cs.borderTopColor,
                        bg: cs.backgroundColor
                    };
                };
                return {
                    accent: read('--fg-accent'),
                    primary: read('--fg-primary'),
                    secondary: read('--fg-secondary'),
                    border: read('--border-color'),
                    input: read('--bg-input'),
                    selected: read('--bg-selected'),
                    star: style('#save-search'),
                    reset: style('#active-filters-clear'),
                    applied: style('#filter-object'),
                    latestAccent: getComputedStyle(
                        document.querySelector('#search-latest-only')
                    ).accentColor
                };
            }"""
        )

    green = values()
    assert page.locator("#save-search").evaluate("e => e.classList.contains('is-saved')")
    assert green["star"]["color"] == green["accent"]
    assert green["star"]["border"] == green["accent"]
    assert green["star"]["bg"] == green["selected"]
    assert green["reset"]["color"] == green["secondary"]
    assert green["reset"]["border"] == green["border"]
    assert green["reset"]["bg"] == green["input"]
    assert green["applied"]["color"] == green["accent"]
    assert green["latestAccent"] == green["accent"]

    page.keyboard.press("F2")
    page.wait_for_timeout(100)
    page.locator('[data-palette-tab="saved"]').click()
    page.wait_for_timeout(100)
    tab = page.locator('[data-palette-tab="saved"]').evaluate(
        "e => ({color: getComputedStyle(e).color, border: getComputedStyle(e).borderBottomColor})"
    )
    badge = page.locator('[data-palette-tab="saved"] span').evaluate(
        "e => ({bg: getComputedStyle(e).backgroundColor, color: getComputedStyle(e).color})"
    )
    assert tab["border"] == green["accent"]
    assert tab["color"] == green["primary"]
    assert badge["bg"] == green["input"]
    assert badge["color"] == green["secondary"]
    page.keyboard.press("Escape")

    page.evaluate("ThemeManager.applyTheme('nord')")
    page.wait_for_timeout(300)
    nord = values()
    assert nord["accent"] != green["accent"]
    assert nord["star"]["color"] == nord["accent"]
    assert nord["star"]["bg"] == nord["selected"]
    assert nord["reset"]["border"] == nord["border"]
    assert nord["reset"]["bg"] == nord["input"]
    assert nord["applied"]["color"] == nord["accent"]
    assert nord["latestAccent"] == nord["accent"]
    page.evaluate("ThemeManager.applyTheme('dark')")


def test_query_history_autocomplete_keyboard_and_clear(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    page = admin_page
    page.evaluate("DDSQueryHistory.clear()")
    term = seeded_document["search_term"]
    page.fill("#search-input", term)
    page.click("#search-submit")
    page.wait_for_selector(".search-doc-row", timeout=10000)
    page.wait_for_timeout(400)
    assert page.evaluate("DDSQueryHistory.getAll()[0].query") == term

    page.fill("#search-input", "")
    page.locator("#search-input").focus()
    page.wait_for_timeout(150)
    suggestions = page.locator("#search-suggestions")
    assert suggestions.is_visible()
    assert page.locator("#search-input").get_attribute("aria-expanded") == "true"
    assert page.locator(".search-suggestions__group-title", has_text="История").count() == 1
    assert term in page.locator(".search-suggestions__item").first.inner_text()

    page.keyboard.press("ArrowDown")
    page.wait_for_timeout(50)
    assert page.evaluate("document.activeElement.id") == "search-input"
    assert (
        page.locator("#search-input")
        .get_attribute("aria-activedescendant")
        .startswith("search-suggestion-")
    )
    page.keyboard.press("Enter")
    page.wait_for_timeout(100)
    assert page.locator("#search-input").input_value() == term
    assert suggestions.is_hidden()

    page.fill("#search-input", "")
    page.locator("#search-input").focus()
    page.wait_for_timeout(100)
    page.locator(".search-suggestions__clear").click()
    page.wait_for_timeout(100)
    assert page.evaluate("DDSQueryHistory.getAll().length") == 0

    # An unsuccessful query must not enter the history.
    page.fill("#search-input", "definitely-no-such-document-424242")
    page.click("#search-submit")
    page.wait_for_selector("#search-no-results:not(.hidden)", timeout=10000)
    assert page.evaluate("DDSQueryHistory.getAll().length") == 0


def test_autocomplete_saved_search_applies(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    page = admin_page
    page.evaluate("DDSQueryHistory.clear()")
    term = seeded_document["search_term"]
    page.fill("#search-input", term)
    page.locator("#save-search").click()
    page.wait_for_timeout(150)
    page.fill("#search-input", "")
    page.locator("#search-input").focus()
    page.wait_for_timeout(150)
    assert page.locator(".search-suggestions__group-title", has_text="Сохранённые").count() == 1
    page.locator(".search-suggestions__item").first.click()
    page.wait_for_timeout(300)
    assert page.locator("#search-input").input_value() == term
    assert page.locator("#search-suggestions").is_hidden()


def test_autocomplete_reference_applies_filter(admin_page: Page) -> None:
    page = admin_page
    payload = {
        "objects": {
            "codes": ["2840"],
            "aliases_en": [{"alias": "Hydro object", "code": "2840"}],
            "aliases_ru": [{"alias": "Гидроузел", "code": "2840"}],
        },
        "disciplines": {"codes": [], "aliases_en": [], "aliases_ru": []},
        "documentTypes": {"codes": [], "aliases_en": [], "aliases_ru": []},
    }
    page.route(
        "**/api/filters/metadata",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(payload),
        ),
    )
    page.reload()
    page.wait_for_selector("#search-form")
    page.wait_for_function("() => FilterCoordinator.getReferences().objects.codes.length > 0")
    page.fill("#search-input", "2840")
    page.wait_for_timeout(100)
    assert page.locator(".search-suggestions__group-title", has_text="Объекты").count() == 1
    page.locator(".search-suggestions__item").first.click()
    page.wait_for_timeout(150)
    assert page.locator("#filter-object").input_value() == "2840"
    assert page.evaluate("FilterCoordinator.getFilterValues().object_code") == "2840"


def test_query_history_is_capped_and_deduplicated(admin_page: Page) -> None:
    page = admin_page
    page.evaluate("DDSQueryHistory.clear()")
    page.evaluate(
        """() => {
            for (let i = 0; i < 25; i += 1) {
                DDSQueryHistory.record({query: `query-${i}`, filters: {}, total: 1});
            }
            DDSQueryHistory.record({query: 'query-10', filters: {}, total: 2});
        }"""
    )
    items = page.evaluate("DDSQueryHistory.getAll()")
    assert len(items) == 20
    assert items[0]["query"] == "query-10"
    assert sum(1 for item in items if item["query"] == "query-10") == 1
    page.evaluate("DDSQueryHistory.clear()")


def test_async_document_suggestions(admin_page: Page) -> None:
    page = admin_page
    requests: list[str] = []

    def fulfill(route):
        requests.append(route.request.url)
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "query": "hyd",
                    "items": [
                        {
                            "id": "doc:d1",
                            "kind": "document",
                            "text": "Hydraulic calculation report",
                            "label": "Hydraulic calculation report",
                            "hint": "hydraulic.pdf",
                            "score": 0.9,
                        },
                        {
                            "id": "term:hydraulic",
                            "kind": "term",
                            "text": "hydraulic",
                            "label": "hydraulic",
                            "hint": "термин",
                            "score": 0.6,
                        },
                        {
                            "id": "popular:p1",
                            "kind": "popular",
                            "text": "hydraulic calculation",
                            "label": "hydraulic calculation",
                            "hint": "популярный запрос",
                            "score": 5.0,
                        },
                    ],
                }
            ),
        )

    page.route("**/api/search/suggest?*", fulfill)
    page.fill("#search-input", "h")
    page.wait_for_timeout(300)
    assert requests == []
    page.fill("#search-input", "hyd")
    page.wait_for_timeout(800)
    assert len(requests) == 1
    assert "q=hyd" in requests[0]
    assert page.locator(".search-suggestions__group-title", has_text="Документы").count() == 1
    assert page.locator(".search-suggestions__group-title", has_text="Термины").count() == 1
    assert page.locator(".search-suggestions__group-title", has_text="Популярные").count() == 1
    page.locator(".search-suggestions__item", has_text="Hydraulic calculation report").click()
    page.wait_for_timeout(100)
    assert page.locator("#search-input").input_value() == ("Hydraulic calculation report")


def test_tags_only_mode_tile_toggles_exclusively(admin_page: Page) -> None:
    page = admin_page
    tags_tile = page.locator(".filter-role-tile.filter-tags-only")
    assert tags_tile.count() == 1
    tags_tile.click()
    page.wait_for_timeout(100)
    assert page.locator("#search-tags-only").is_checked()
    page.locator(".filter-role-tile.filter-content-only").click()
    page.wait_for_timeout(100)
    assert page.locator("#search-content-only").is_checked()
    assert not page.locator("#search-tags-only").is_checked()
    page.locator(".filter-role-tile.filter-tags-only").click()
    page.wait_for_timeout(100)
    assert page.locator("#search-tags-only").is_checked()
    assert not page.locator("#search-content-only").is_checked()
    page.locator(".filter-role-tile.filter-tags-only").click()
    page.wait_for_timeout(100)
    assert not page.locator("#search-tags-only").is_checked()


def test_search_file_type_badge_and_extension_hidden(
    admin_page: Page,
    seeded_document: dict[str, str],
) -> None:
    """File extension is shown by a theme-aware SVG badge, not in the name."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-doc-row", timeout=10000)
    row = page.locator(".search-doc-row").first
    badge = row.locator(".search-file-type")
    assert badge.is_visible()
    assert badge.inner_text().strip() == "PDF"
    assert badge.evaluate("e => getComputedStyle(e).color") != "rgba(0, 0, 0, 0)"
    badge_box = badge.bounding_box()
    link = row.locator(".search-result-link")
    link_box = link.bounding_box()
    assert badge_box and link_box
    assert badge_box["height"] <= link_box["height"] + 1
    assert badge_box["width"] <= 40
    assert not link.inner_text().endswith(".pdf")
    assert seeded_document["file_name"] in (link.get_attribute("title") or "")
    assert all(
        not text.endswith(".pdf") for text in page.locator(".search-result-link").all_inner_texts()
    )


def test_search_filters_are_compact_and_search_only(admin_page: Page) -> None:
    """Фильтры живут внутри вкладки поиска и не занимают колонку у документа."""
    page = admin_page
    assert page.locator("#panel-search #filters-sidebar").count() == 1
    assert page.locator("body > .app-container > #filters-sidebar").count() == 0
    rail = page.locator("#filters-sidebar").bounding_box()
    editor = page.locator(".editor-content").bounding_box()
    assert rail is not None and editor is not None
    assert rail["width"] <= 200
    assert page.locator("#filters-sidebar").is_visible()
    assert page.locator("#search-input").bounding_box()["width"] > editor["width"] * 0.45


def test_document_tab_hides_filters_and_uses_full_width(
    admin_page: Page, seeded_document: dict[str, Any]
) -> None:
    """При открытии документа панель фильтров скрыта, документ шире search-rail."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".doc-title-block", timeout=15000)
    assert page.locator("#panel-search").is_hidden()
    assert page.locator("#filters-sidebar").is_hidden()
    doc_panel = page.locator(".tab-panel.active:not(#panel-search)").bounding_box()
    editor = page.locator(".editor-content").bounding_box()
    assert doc_panel is not None and editor is not None
    assert doc_panel["width"] >= editor["width"] - 40


def test_search_layout_stable_across_themes_and_keyboard(admin_page: Page) -> None:
    """Компактные фильтры и широкий поиск сохраняют геометрию во всех темах."""
    page = admin_page
    results = []
    for theme in ("dark", "coffee", "green", "nord", "ocean", "paper", "contrast"):
        page.evaluate("(t) => window.ThemeManager.applyTheme(t)", theme)
        page.wait_for_timeout(60)
        values = page.evaluate(
            """() => {
                const rail = document.querySelector('#filters-sidebar').getBoundingClientRect();
                const input = document.querySelector('#search-input').getBoundingClientRect();
                const editor = document.querySelector('.editor-content').getBoundingClientRect();
                return {rail: rail.width, input: input.width, editor: editor.width,
                        overflow: document.documentElement.scrollWidth > window.innerWidth + 1};
            }"""
        )
        assert values["rail"] <= 200, (theme, values)
        assert values["input"] > values["editor"] * 0.45, (theme, values)
        assert not values["overflow"], theme
        results.append(values["rail"])
    page.evaluate("window.ThemeManager.applyTheme('dark')")
    assert max(results) - min(results) <= 1

    page.locator("#filter-object").focus()
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.closest('#filters-sidebar') !== null")


def test_search_layout_screenshot(admin_page: Page, tmp_path) -> None:
    """Автоматический screenshot нового search layout."""
    page = admin_page
    target = tmp_path / "search-layout.png"
    page.screenshot(path=str(target), full_page=False)
    assert target.stat().st_size > 10_000


def test_monitor_page_renders_for_admin(admin_page: Page) -> None:
    """Отдельный экран мониторинга: карточки и timeline."""
    page = admin_page
    page.goto("/monitor")
    page.wait_for_selector("#monitor-root", timeout=10000)
    assert page.locator("h1").inner_text() == "Мониторинг"
    page.wait_for_timeout(800)
    assert page.locator("#monitor-cards .monitor-card").count() >= 5
    assert "SSE" in page.locator("#monitor-connection").inner_text()


def test_search_filters_align_results_bottom(admin_page: Page) -> None:
    """R-UI-01: фильтры заканчиваются на нижней границе результатов."""
    page = admin_page
    page.click("#search-submit")
    page.wait_for_timeout(900)
    rail = page.locator("#filters-sidebar").bounding_box()
    card = page.locator("#search-results-container .card").bounding_box()
    status = page.locator(".status-bar").bounding_box()
    assert rail and card and status
    assert abs((rail["y"] + rail["height"]) - (card["y"] + card["height"])) <= 2
    assert rail["y"] + rail["height"] <= status["y"] + 1


@pytest.fixture(scope="session")
def pagination_corpus(
    seeded_document: dict[str, str],
    dds_app_server: str,
    smoke_config_file: Path,
    local_http: Any,
) -> dict[str, str]:
    """Добавляет документы, чтобы поиск дал больше одной страницы."""
    config = json.loads(smoke_config_file.read_text(encoding="utf-8"))
    rd_dir = Path(config["dds"]["rd_directory"])
    for index in range(30):
        _generate_smoke_pdf(
            rd_dir / f"pagination_{index:02d}.pdf",
            f"{_PAGINATION_SEARCH_TERM} fixture {index}",
        )
    local_http.post_json(f"{dds_app_server}/api/scan/start", {})
    deadline = time.monotonic() + _SCAN_READY_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        data = local_http.get_json(
            f"{dds_app_server}/api/search?q={urllib.parse.quote(_PAGINATION_SEARCH_TERM)}"
        )
        if int(data.get("total", 0)) >= 30:
            return seeded_document
        time.sleep(0.5)
    raise AssertionError("pagination corpus was not indexed")


def test_page_size_keeps_pagination_visible(
    admin_page: Page, pagination_corpus: dict[str, str]
) -> None:
    """R-UI-04: смена количества строк не прячет пагинацию."""
    page = admin_page
    page.fill("#search-input", _PAGINATION_SEARCH_TERM)
    page.click("#search-submit")
    page.wait_for_timeout(900)
    page.select_option("#search-page-size", "25")
    page.wait_for_timeout(1000)
    pager = page.locator("#search-pagination")
    assert pager.is_visible()
    assert page.locator(".search-doc-row").count() == 25
    box = pager.bounding_box()
    status = page.locator(".status-bar").bounding_box()
    assert box and status
    assert box["y"] + box["height"] <= status["y"] + 1


def test_render_mode_is_labelled_pdf(admin_page: Page, seeded_document: dict[str, Any]) -> None:
    """R-UI-05: кнопка режима рендера называется PDF."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".doc-title-block", timeout=15000)
    label = page.locator('.doc-view-row [data-view-mode="render"]').first
    assert label.inner_text().strip() == "PDF"


def test_open_set_marks_target_section_open(admin_page: Page) -> None:
    """R-UI-02: openSet открывает секцию комплекта для целевой карточки."""
    page = admin_page
    result = page.evaluate(
        """() => {
            const docId = 'unit-set-open';
            window.DdsDocumentRail.openSet(docId);
            const panel = document.createElement('div');
            document.body.appendChild(panel);
            window.DdsDocumentRail.render(panel, {
                docId: docId, setHtml: '<div>set</div>', setCount: 1
            });
            const open = panel.querySelector('[data-rail-section="set"]')
                .classList.contains('is-open');
            panel.remove();
            window.DdsDocumentRail.clearState(docId);
            return open;
        }"""
    )
    assert result is True


def test_search_gutters_use_one_token(admin_page: Page) -> None:
    """R-UI-06: все зазоры поиска равны 10px."""
    page = admin_page
    page.click("#search-submit")
    page.wait_for_timeout(900)
    values = page.evaluate(
        """() => {
            const f = document.querySelector('#filters-sidebar').getBoundingClientRect();
            const card = document.querySelector('#search-results-container .card').getBoundingClientRect();
            const status = document.querySelector('.status-bar').getBoundingClientRect();
            return {
                left: f.x,
                gap: card.x - f.right,
                right: window.innerWidth - card.right,
                bottom: status.y - card.bottom,
                filterBottom: f.bottom,
                cardBottom: card.bottom
            };
        }"""
    )
    for key in ("left", "gap", "right"):
        assert abs(values[key] - 10) <= 1, (key, values)
    assert values["bottom"] >= 9
    assert abs(values["filterBottom"] - values["cardBottom"]) <= 1


def test_filter_labels_match_result_name_font(
    admin_page: Page, seeded_document: dict[str, Any]
) -> None:
    """R-UI-07: подписи фильтров используют шрифт имени результата."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    values = page.evaluate(
        """() => {
            const title = document.querySelector('.filter-standard-section .sidebar__section-title');
            const result = document.querySelector('.search-result-link');
            const a = getComputedStyle(title), b = getComputedStyle(result);
            return [a.fontFamily, a.fontSize, a.fontWeight, b.fontFamily, b.fontSize, b.fontWeight];
        }"""
    )
    assert values[0:3] == values[3:6], values


def test_pdf_and_dwg_switch_fonts_match(admin_page: Page, seeded_document: dict[str, Any]) -> None:
    """R-UI-08: кнопки pdf/DWG/Текст имеют одинаковый шрифт."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-view-switch", timeout=15000)
    values = page.evaluate(
        """() => Array.from(document.querySelectorAll('.page-view-switch button')).map(el => {
            const c = getComputedStyle(el);
            return [c.fontFamily, c.fontSize, c.fontWeight, c.lineHeight];
        })"""
    )
    assert len(values) >= 2
    assert all(value == values[0] for value in values), values


def test_settings_fab_has_uniform_gap(admin_page: Page) -> None:
    """R-UI-06: кнопка настроек не пересекает линии панели."""
    page = admin_page
    page.click("#search-submit")
    page.wait_for_timeout(800)
    values = page.evaluate(
        """() => {
            const f = document.querySelector('#filters-sidebar').getBoundingClientRect();
            const b = document.querySelector('.settings-fab').getBoundingClientRect();
            return {left: b.x - f.x, bottom: f.bottom - b.bottom};
        }"""
    )
    assert abs(values["left"] - 10) <= 1, values
    if values["bottom"] >= 0:
        assert abs(values["bottom"] - 10) <= 1, values


def test_document_card_gutters_are_10px(admin_page: Page, seeded_document: dict[str, Any]) -> None:
    """R-UI-06: все зазоры карточки документа равны 10px."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".doc-title-block", timeout=15000)
    values = page.evaluate(
        """() => {
            const panel = document.querySelector('.tab-panel.active:not(#panel-search)');
            const pick = (sel, prop) => {
                const el = panel.querySelector(sel);
                return el ? getComputedStyle(el)[prop] : null;
            };
            return {
                cardPadding: pick(':scope > .card', 'paddingTop'),
                bodyGap: pick('.doc-body', 'gap'),
                headerGap: pick('.doc-header', 'gap'),
                headerMargin: pick('.doc-header', 'marginBottom'),
                docCardPadding: pick('.doc-card', 'paddingTop'),
                docCardMargin: pick('.doc-card', 'marginTop'),
                navGap: pick('.doc-nav-controls', 'gap'),
                navMargin: pick('.doc-nav-controls', 'marginBottom'),
                viewGap: pick('.doc-view-row', 'gap'),
                setPadding: pick('.doc-set-panel', 'paddingTop'),
                pagePadding: pick('.page-text', 'paddingTop'),
            };
        }"""
    )
    for key, value in values.items():
        assert value == "10px", (key, values)


def test_filter_name_gap_and_label_color(admin_page: Page) -> None:
    """R-UI-06: имя файла начинается через 10px; подписи белые как вкладка."""
    page = admin_page
    page.click("#search-submit")
    page.wait_for_timeout(800)
    values = page.evaluate(
        """() => {
            const name = document.querySelector('.filter-name-section').getBoundingClientRect();
            const all = Array.from(document.querySelectorAll('#filters-sidebar .sidebar__section'));
            const previous = all[all.indexOf(document.querySelector('.filter-name-section')) - 1]
                .getBoundingClientRect();
            const title = getComputedStyle(document.querySelector('.filter-standard-section .sidebar__section-title')).color;
            const tab = getComputedStyle(document.querySelector('.tab.active .tab__label')).color;
            return {gap: name.y - previous.bottom, title, tab};
        }"""
    )
    assert abs(values["gap"] - 10) <= 1, values
    assert values["title"] == values["tab"], values


def test_fullscreen_settings_keeps_10px_gap(
    admin_page: Page, seeded_document: dict[str, Any]
) -> None:
    """R-UI-06: в fullscreen кнопка настроек имеет зазор 10px."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".doc-title-block", timeout=15000)
    normal = page.evaluate(
        """() => {
            const p = document.querySelector('.tab-panel.active:not(#panel-search)').getBoundingClientRect();
            const g = document.querySelector('.settings-fab').getBoundingClientRect();
            const s = document.querySelector('.status-bar').getBoundingClientRect();
            return {panelBottom: s.y - p.bottom, gearLeft: g.x - p.x,
                    gearBottom: p.bottom - g.bottom};
        }"""
    )
    assert abs(normal["panelBottom"] - 10) <= 1, normal
    assert abs(normal["gearLeft"] - 10) <= 1, normal
    assert abs(normal["gearBottom"] - 10) <= 1, normal
    panel_id = (
        page.locator(".tab-panel.active:not(#panel-search)")
        .get_attribute("data-panel-id")
        .replace("doc-", "")
    )
    page.locator("#doc-page-fullscreen-" + panel_id).click()
    page.wait_for_timeout(500)
    values = page.evaluate(
        """() => {
            const f = document.querySelector('.tab-panel.is-fullscreen').getBoundingClientRect();
            const g = document.querySelector('.settings-fab').getBoundingClientRect();
            const s = document.querySelector('.status-bar').getBoundingClientRect();
            return {
                left: g.x - f.x,
                bottom: f.bottom - g.bottom,
                statusGap: s.y - f.bottom,
                z: getComputedStyle(document.querySelector('.settings-fab')).zIndex
            };
        }"""
    )
    assert abs(values["left"] - 10) <= 1, values
    assert abs(values["bottom"] - 10) <= 1, values
    assert abs(values["statusGap"] - 10) <= 1, values
    assert int(values["z"]) >= 2000


def test_pdf_vector_viewport_selects_text_and_zooms(
    admin_page: Page, seeded_document: dict[str, str]
) -> None:
    """Stage 1: PDF.js renders vector canvas + selectable text layer."""
    page = admin_page
    page.evaluate("window.DDS_VECTOR_VIEWPORT = true")
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-render-container canvas.page-render-canvas", timeout=20000)
    page.wait_for_selector(".dds-pdf-text-layer span", timeout=20000)
    page.wait_for_function(
        """() => {
            const c = document.querySelector('.page-render-canvas');
            return !!(c && c.width > 1 && c.height > 1);
        }""",
        timeout=20000,
    )
    page.wait_for_selector(".page-render-highlight", timeout=15000)
    assert page.locator(".page-render-highlight").count() > 0
    text = page.evaluate(
        """() => {
            const span = document.querySelector('.dds-pdf-text-layer span');
            if (!span) return '';
            const range = document.createRange();
            range.selectNodeContents(span);
            const selection = window.getSelection();
            if (selection) {
                selection.removeAllRanges();
                selection.addRange(range);
            }
            return selection ? selection.toString() : '';
        }"""
    )
    assert text.strip(), "PDF vector text layer must be selectable"
    page.evaluate("window.getSelection().removeAllRanges()")
    span_box = page.locator(".dds-pdf-text-layer span").first.bounding_box()
    assert span_box
    page.mouse.move(span_box["x"] + 1, span_box["y"] + span_box["height"] / 2)
    page.mouse.down()
    page.mouse.move(
        span_box["x"] + span_box["width"] - 1,
        span_box["y"] + span_box["height"] / 2,
        steps=4,
    )
    page.mouse.up()
    mouse_selection = page.evaluate("() => window.getSelection().toString()")
    assert mouse_selection.strip(), "mouse drag on text layer must select text"
    width_before = page.locator(".page-render-canvas").evaluate("el => el.style.width")
    page.locator('[data-doc-zoom="in"]').click()
    page.wait_for_timeout(500)
    width_after = page.locator(".page-render-canvas").evaluate("el => el.style.width")
    assert width_after != width_before
    state = page.evaluate(
        "id => window.DdsViewerState.get(id, 'pdf', '')", seeded_document["doc_id"]
    )
    assert state and state["fitMode"] == "custom", state
    box = page.locator(".page-render-canvas").bounding_box()
    assert box
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down(button="right")
    page.mouse.move(
        box["x"] + box["width"] / 2 + 40,
        box["y"] + box["height"] / 2 + 30,
        steps=4,
    )
    page.mouse.up(button="right")
    page.wait_for_timeout(100)
    transform = page.locator(".page-render-wrapper").evaluate(
        "el => getComputedStyle(el).transform"
    )
    assert transform != "none"
    page.locator("[data-doc-reading]").first.click()
    page.wait_for_timeout(200)
    assert page.locator(".page-render-container").evaluate(
        "el => el.classList.contains('is-reading')"
    )
    page.locator("[data-doc-reading]").first.click()
    page.locator('[data-doc-zoom="fit-width"]').click()
    page.wait_for_timeout(400)
    state = page.evaluate(
        "id => window.DdsViewerState.get(id, 'pdf', '')", seeded_document["doc_id"]
    )
    assert state and state["fitMode"] == "width", state
    page.locator(f"#doc-page-fullscreen-{seeded_document['doc_id']}").click()
    page.wait_for_selector(".tab-panel.is-fullscreen", timeout=5000)
    assert page.locator(".tab-panel.is-fullscreen .doc-nav .viewer-toolbar").is_visible()
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)


def test_pdf_vector_viewport_falls_back_to_raster(
    admin_page: Page, seeded_document: dict[str, str]
) -> None:
    """If the PDF source fails, the existing raster renderer remains usable."""
    page = admin_page
    page.evaluate("window.DDS_VECTOR_VIEWPORT = true")
    page.route(
        "**/api/documents/" + seeded_document["doc_id"] + "/preview.pdf*",
        lambda route: route.fulfill(status=500, content_type="application/json", body="{}"),
    )
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-render-container img", timeout=20000)


def test_pdf_free_pan_does_not_stick_at_canvas_edge(
    admin_page: Page, seeded_document: dict[str, str]
) -> None:
    """R-UI-17: a panned PDF must be recoverable from bottom/right edge."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-render-container img", timeout=15000)
    page.wait_for_timeout(500)
    box = page.locator(".page-render-container").bounding_box()
    assert box
    x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down(button="left")
    page.mouse.move(x + 300, y + 300, steps=10)
    page.mouse.up(button="left")
    page.wait_for_timeout(100)
    edge = page.evaluate(
        """() => {
            const m = new DOMMatrixReadOnly(
                getComputedStyle(document.querySelector('.page-render-wrapper')).transform);
            return {x: m.m41, y: m.m42};
        }"""
    )
    assert edge["x"] > 100 and edge["y"] > 100, edge
    page.mouse.move(x, y)
    page.mouse.down(button="left")
    page.mouse.move(x - 300, y - 300, steps=10)
    page.mouse.up(button="left")
    page.wait_for_timeout(100)
    recovered = page.evaluate(
        """() => {
            const m = new DOMMatrixReadOnly(
                getComputedStyle(document.querySelector('.page-render-wrapper')).transform);
            return {x: m.m41, y: m.m42};
        }"""
    )
    assert recovered["x"] < edge["x"] and recovered["y"] < edge["y"], recovered


def test_pdf_free_pan_when_page_overflows_canvas(
    admin_page: Page, seeded_document: dict[str, str]
) -> None:
    """R-UI-17: canvas mode pans freely even when the page is larger."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-render-container img", timeout=15000)
    page.wait_for_timeout(400)
    page.evaluate(
        """() => {
            const rec = window.DDSApp.getActiveDocumentRecord();
            rec.renderer.setZoom(2.5);
        }"""
    )
    page.wait_for_timeout(200)
    layout = page.evaluate(
        """() => {
            const img = document.querySelector('.page-render-container img');
            const scroll = document.querySelector('.page-render-container');
            return {iw: img.offsetWidth, ih: img.offsetHeight,
                    cw: scroll.clientWidth, ch: scroll.clientHeight};
        }"""
    )
    assert layout["iw"] > layout["cw"] and layout["ih"] > layout["ch"], layout
    box = page.locator(".page-render-container").bounding_box()
    assert box
    x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2

    def transform() -> dict[str, float]:
        return page.evaluate(
            """() => {
                const m = new DOMMatrixReadOnly(
                    getComputedStyle(document.querySelector('.page-render-wrapper')).transform);
                return {x: m.m41, y: m.m42};
            }"""
        )

    before = transform()
    page.mouse.move(x, y)
    page.mouse.down(button="left")
    page.mouse.move(x + 200, y + 200, steps=8)
    page.mouse.up(button="left")
    page.wait_for_timeout(100)
    panned = transform()
    assert abs((panned["x"] - before["x"]) - 200) < 8, (before, panned)
    assert abs((panned["y"] - before["y"]) - 200) < 8, (before, panned)

    page.mouse.move(x, y)
    page.mouse.down(button="left")
    page.mouse.move(x - 200, y - 200, steps=8)
    page.mouse.up(button="left")
    page.wait_for_timeout(100)
    recovered = transform()
    assert abs(recovered["x"] - before["x"]) < 8, (before, recovered)
    assert abs(recovered["y"] - before["y"]) < 8, (before, recovered)


def test_document_dual_state_icon_controls(
    admin_page: Page, seeded_document: dict[str, str]
) -> None:
    """R-UI-17: PDF controls are dual-state icon toggles with tooltips."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".doc-title-block", timeout=15000)
    panel = page.locator(".tab-panel.active:not(#panel-search)")
    toggles = panel.locator(".doc-nav-checks .doc-state-toggle")
    assert toggles.count() == 3
    for index in range(toggles.count()):
        toggle = toggles.nth(index)
        assert toggle.locator(".doc-toggle__icon").count() == 2
        assert toggle.get_attribute("title")
    reading = panel.locator("[data-doc-reading]")
    assert reading.count() == 1
    assert reading.get_attribute("aria-pressed") == "false"
    assert reading.locator(".doc-toggle__icon").count() == 2
    assert reading.evaluate(
        "(el, id) => !!(el.compareDocumentPosition(document.getElementById(id)) & "
        "Node.DOCUMENT_POSITION_FOLLOWING)",
        "doc-transform-label-" + seeded_document["doc_id"],
    )


def test_pdf_canvas_free_pan_with_tall_page(
    admin_page: Page, seeded_document: dict[str, str]
) -> None:
    """R-UI-17: canvas mode pans freely and reading mode clears the transform."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-render-container img", timeout=15000)
    page.wait_for_timeout(500)
    box = page.locator(".page-render-container").bounding_box()
    assert box
    x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    before = page.evaluate(
        "() => getComputedStyle(document.querySelector('.page-render-wrapper')).transform"
    )
    page.mouse.move(x, y)
    page.mouse.down(button="left")
    page.mouse.move(x - 100, y - 80, steps=5)
    page.mouse.up(button="left")
    page.wait_for_timeout(150)
    after = page.evaluate(
        "() => getComputedStyle(document.querySelector('.page-render-wrapper')).transform"
    )
    assert after != before, (before, after)
    values = page.evaluate(
        """() => {
            const m = new DOMMatrixReadOnly(
                getComputedStyle(document.querySelector('.page-render-wrapper')).transform);
            return {x: m.m41, y: m.m42};
        }"""
    )
    assert values["x"] < -20, values
    assert values["y"] < -20, values
    reading = page.locator("[data-doc-reading]").first
    reading.click()
    page.wait_for_timeout(150)
    after_toggle = page.evaluate(
        """() => {
            const w = document.querySelector('.page-render-wrapper');
            const s = document.querySelector('.page-render-container');
            const i = s.querySelector('img');
            const sr = s.getBoundingClientRect();
            const ir = i.getBoundingClientRect();
            return {
                pan: getComputedStyle(w).transform,
                dx: (sr.left + sr.width / 2) - (ir.left + ir.width / 2),
                dy: (sr.top + sr.height / 2) - (ir.top + ir.height / 2)
            };
        }"""
    )
    assert after_toggle["pan"] == "matrix(1, 0, 0, 1, 0, 0)", after_toggle
    assert abs(after_toggle["dx"]) < 1.5, after_toggle
    reading.click()


def test_pdf_wheel_speed_matches_dwg(admin_page: Page, seeded_document: dict[str, str]) -> None:
    """R-UI-16: PDF wheel uses the same multiplicative step as DWG."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-render-container img", timeout=15000)
    page.wait_for_timeout(400)
    box = page.locator(".page-render-container").bounding_box()
    assert box
    x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    before = page.evaluate(
        "() => { const i=document.querySelector('.page-render-container img');"
        " return i.width / i.naturalWidth; }"
    )
    page.mouse.move(x, y)
    page.mouse.wheel(0, -120)
    page.wait_for_timeout(150)
    after = page.evaluate(
        "() => { const i=document.querySelector('.page-render-container img');"
        " return i.width / i.naturalWidth; }"
    )
    assert 1.07 <= after / before <= 1.13, (before, after)
    page.mouse.wheel(0, 120)
    page.wait_for_timeout(150)
    after_down = page.evaluate(
        "() => { const i=document.querySelector('.page-render-container img');"
        " return i.width / i.naturalWidth; }"
    )
    assert 0.88 <= after_down / after <= 0.92, (after, after_down)


def test_pdf_reading_mode_controls(admin_page: Page, seeded_document: dict[str, str]) -> None:
    """R-UI-17: reading mode exposes native vertical scroll and Ctrl zoom."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-render-container img", timeout=15000)
    page.wait_for_timeout(400)
    page.evaluate(
        """() => {
            const r = window.DDSApp.getActiveDocumentRecord();
            r.renderer.setZoom(2.0);
            const s = document.querySelector('.page-render-container');
            s.scrollTop = 0; s.scrollLeft = 0;
        }"""
    )
    button = page.locator("[data-doc-reading]").first
    assert button.count() == 1
    zoom_before = page.evaluate(
        "() => { const i=document.querySelector('.page-render-container img');"
        " return i.width / i.naturalWidth; }"
    )
    button.click()
    page.wait_for_timeout(150)
    zoom_after_toggle = page.evaluate(
        "() => { const i=document.querySelector('.page-render-container img');"
        " return i.width / i.naturalWidth; }"
    )
    assert abs(zoom_after_toggle - zoom_before) < 0.001
    state = page.evaluate(
        """() => {
            const s=document.querySelector('.page-render-container');
            const b=document.querySelector('[data-doc-reading]');
            return {pressed:b.getAttribute('aria-pressed'),
                    overflow:getComputedStyle(s).overflowY,
                    scrollTop:s.scrollTop};
        }"""
    )
    assert state["pressed"] == "true", state
    assert state["overflow"] == "auto", state
    icon_state = page.evaluate(
        """() => {
            const on=document.querySelector('.doc-reading-toggle .doc-toggle__icon--on');
            const off=document.querySelector('.doc-reading-toggle .doc-toggle__icon--off');
            return {on:getComputedStyle(on).display, off:getComputedStyle(off).display};
        }"""
    )
    assert icon_state == {"on": "flex", "off": "none"}, icon_state
    page.mouse.move(600, 400)
    page.mouse.wheel(0, 300)
    page.wait_for_timeout(150)
    assert page.evaluate("() => document.querySelector('.page-render-container').scrollTop") > 0
    page.keyboard.down("Control")
    page.mouse.wheel(0, -120)
    page.keyboard.up("Control")
    page.wait_for_timeout(150)
    assert (
        page.evaluate(
            "() => { const i=document.querySelector('.page-render-container img');"
            " return i.width / i.naturalWidth; }"
        )
        > 2.0
    )
    center_before_off = page.evaluate(
        """() => window.DDSApp.getActiveDocumentRecord().renderer._viewportCenterPoint()"""
    )
    button.click()
    page.wait_for_timeout(150)
    center_after_off = page.evaluate(
        """() => window.DDSApp.getActiveDocumentRecord().renderer._viewportCenterPoint()"""
    )
    final = page.evaluate(
        """() => {
            const s=document.querySelector('.page-render-container');
            const b=document.querySelector('[data-doc-reading]');
            return {pressed:b.getAttribute('aria-pressed'),
                    overflow:getComputedStyle(s).overflowY,
                    scrollTop:s.scrollTop};
        }"""
    )
    assert abs(center_after_off["x"] - center_before_off["x"]) < 1.5, (
        center_before_off,
        center_after_off,
    )
    assert abs(center_after_off["y"] - center_before_off["y"]) < 1.5, (
        center_before_off,
        center_after_off,
    )
    assert final["pressed"] == "false", final
    assert final["overflow"] == "hidden", final
    assert (
        abs(
            page.evaluate(
                "() => { const i=document.querySelector('.page-render-container img');"
                " return i.width / i.naturalWidth; }"
            )
            - zoom_after_toggle
        )
        > 0
    )


def test_pdf_initial_fit_width_is_centered(
    admin_page: Page, seeded_document: dict[str, str]
) -> None:
    """R-UI-15: initial PDF render fits the page width and is centered."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-render-container img", timeout=15000)
    page.wait_for_timeout(500)
    values = page.evaluate(
        """() => {
            const s = document.querySelector('.page-render-container');
            const i = s.querySelector('img');
            const sr = s.getBoundingClientRect();
            const ir = i.getBoundingClientRect();
            const pt = document.querySelector('.page-text').getBoundingClientRect();
            const st = document.querySelector('.status-bar').getBoundingClientRect();
            return {
                imageW: ir.width, imageH: ir.height,
                clientW: s.clientWidth, clientH: s.clientHeight,
                dx: (ir.left + ir.width / 2) - (sr.left + sr.width / 2),
                dy: (ir.top + ir.height / 2) - (sr.top + sr.height / 2),
                overflowY: getComputedStyle(s).overflowY,
                pageBottomGap: st.top - pt.bottom
            };
        }"""
    )
    assert values["imageW"] <= values["clientW"] - 8, values
    assert values["imageH"] > values["clientH"], values
    assert abs(values["dx"]) <= 2, values
    assert values["overflowY"] == "hidden", values

    page.locator("[data-doc-zoom='in']").first.click()
    page.wait_for_timeout(200)
    centered = page.evaluate(
        """() => {
            const s = document.querySelector('.page-render-container');
            const i = s.querySelector('img');
            const sr = s.getBoundingClientRect();
            const ir = i.getBoundingClientRect();
            return {dx: (ir.left + ir.width / 2) - (sr.left + sr.width / 2),
                    dy: (ir.top + ir.height / 2) - (sr.top + sr.height / 2)};
        }"""
    )
    assert abs(centered["dx"]) <= 3, centered
    assert abs(centered["dy"]) <= 3, centered


def test_pdf_canvas_survives_one_column_breakpoint(
    admin_page: Page, seeded_document: dict[str, str]
) -> None:
    """R-UI-15: the set rail must not collapse the PDF viewport at 1100px."""
    page = admin_page
    page.set_viewport_size({"width": 1100, "height": 760})
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-render-container img", timeout=15000)
    page.wait_for_timeout(500)
    values = page.evaluate(
        """() => {
            const c = document.querySelector('.page-render-container');
            const m = document.querySelector('.doc-main');
            const s = document.querySelector('.doc-set-panel');
            return {canvas: c.clientHeight, main: m.getBoundingClientRect().height,
                    rail: s ? s.getBoundingClientRect().height : 0};
        }"""
    )
    assert values["canvas"] > 100, values
    assert values["main"] > 300, values
    assert values["rail"] > 0, values


def test_pdf_refits_after_viewport_resize(
    admin_page: Page, seeded_document: dict[str, str]
) -> None:
    """R-UI-15: non-zoomed PDF refits when the viewport changes."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-render-container img", timeout=15000)
    page.wait_for_timeout(500)
    before = page.evaluate(
        "() => document.querySelector('.page-render-container img').getBoundingClientRect().height"
    )
    page.set_viewport_size({"width": 1400, "height": 700})
    page.wait_for_timeout(500)
    after = page.evaluate(
        """() => {
            const s = document.querySelector('.page-render-container');
            const i = s.querySelector('img');
            return {height: i.getBoundingClientRect().height,
                    client: s.clientHeight,
                    width: i.getBoundingClientRect().width,
                    clientWidth: s.clientWidth};
        }"""
    )
    assert after["width"] <= after["clientWidth"], after
    assert after["width"] >= after["clientWidth"] - 24, after
    assert after["height"] != before, (before, after)


def test_pdf_wheel_zoom_keeps_cursor_anchor(
    admin_page: Page, seeded_document: dict[str, str]
) -> None:
    """R-UI-17: wheel zoom keeps the document point under the cursor fixed."""
    page = admin_page
    doc_id = seeded_document["doc_id"]
    page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {})",
        [doc_id, seeded_document["file_name"]],
    )
    page.wait_for_selector(".page-render-container img", timeout=10000)
    page.locator(".page-render-container").scroll_into_view_if_needed()
    page.wait_for_timeout(500)
    page.evaluate(
        """id => {
            const rec = window.DDSApp.getDocumentRecord(id);
            if (rec && rec.renderer) rec.renderer.setZoom(2.0);
        }""",
        doc_id,
    )
    page.wait_for_timeout(200)
    # Move the page so the anchor point is not at the transform origin.
    box = page.locator(".page-render-container").bounding_box()
    assert box
    cx = box["x"] + box["width"] / 2
    cy = box["y"] + box["height"] / 2
    page.mouse.move(cx, cy)
    page.mouse.down(button="left")
    page.mouse.move(cx - 170, cy - 110, steps=6)
    page.mouse.up(button="left")
    page.wait_for_timeout(100)

    def anchor_at(x: float, y: float) -> dict[str, float]:
        return page.evaluate(
            """([x, y]) => {
                const img = document.querySelector('.page-render-container img');
                const r = img.getBoundingClientRect();
                return {nx: (x - r.left) / r.width * img.naturalWidth,
                        ny: (y - r.top) / r.height * img.naturalHeight,
                        zoom: parseFloat(img.style.width) / img.naturalWidth};
            }""",
            [x, y],
        )

    # Off-centre cursor, not a scroll-derived position.
    x = box["x"] + box["width"] * 0.27
    y = box["y"] + box["height"] * 0.73
    before = anchor_at(x, y)
    page.mouse.move(x, y)
    page.mouse.wheel(0, -120)
    page.wait_for_timeout(250)
    zoomed = anchor_at(x, y)
    assert zoomed["zoom"] > before["zoom"], (before, zoomed)
    assert abs(zoomed["nx"] - before["nx"]) < 0.75, (before, zoomed)
    assert abs(zoomed["ny"] - before["ny"]) < 0.75, (before, zoomed)

    # The reverse zoom must return the same anchor, not drift.
    page.mouse.wheel(0, 120)
    page.wait_for_timeout(250)
    restored = anchor_at(x, y)
    assert abs(restored["nx"] - before["nx"]) < 0.75, (before, restored)
    assert abs(restored["ny"] - before["ny"]) < 0.75, (before, restored)


def test_pdf_zoom_anchor_has_no_accumulated_drift(
    admin_page: Page, seeded_document: dict[str, str]
) -> None:
    """R-UI-17: repeated wheel zoom must not accumulate cursor drift."""
    page = admin_page
    doc_id = seeded_document["doc_id"]
    page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {})",
        [doc_id, seeded_document["file_name"]],
    )
    page.wait_for_selector(".page-render-container img", timeout=10000)
    page.wait_for_timeout(500)
    page.evaluate(
        """id => {
            const rec = window.DDSApp.getDocumentRecord(id);
            if (rec && rec.renderer) rec.renderer.setZoom(2.0);
        }""",
        doc_id,
    )
    box = page.locator(".page-render-container").bounding_box()
    assert box
    x = box["x"] + box["width"] * 0.31
    y = box["y"] + box["height"] * 0.67

    def anchor() -> dict[str, float]:
        return page.evaluate(
            """([x, y]) => {
                const img = document.querySelector('.page-render-container img');
                const r = img.getBoundingClientRect();
                return {nx: (x - r.left) / r.width * img.naturalWidth,
                        ny: (y - r.top) / r.height * img.naturalHeight};
            }""",
            [x, y],
        )

    before = anchor()
    page.mouse.move(x, y)
    for _ in range(4):
        page.mouse.wheel(0, -120)
        page.wait_for_timeout(100)
    for _ in range(4):
        page.mouse.wheel(0, 120)
        page.wait_for_timeout(100)
    after = anchor()
    assert abs(after["nx"] - before["nx"]) < 1.0, (before, after)
    assert abs(after["ny"] - before["ny"]) < 1.0, (before, after)


def test_pdf_fit_width_spans_canvas(admin_page: Page, seeded_document: dict[str, str]) -> None:
    """R-UI-18: fit-width overrides pan and fills the canvas edge-to-edge."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-render-container img", timeout=15000)
    page.wait_for_timeout(500)
    # Create a deliberate non-default view before pressing fit-width.
    page.evaluate(
        """() => {
            const r = window.DDSApp.getActiveDocumentRecord().renderer;
            r.setZoom(2.0);
        }"""
    )
    box = page.locator(".page-render-container").bounding_box()
    assert box
    x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down(button="left")
    page.mouse.move(x + 170, y + 90, steps=6)
    page.mouse.up(button="left")
    page.wait_for_timeout(150)

    panel = page.locator(".tab-panel.active:not(#panel-search)")
    panel.locator('[data-doc-zoom="fit-width"]').click()
    page.wait_for_timeout(300)
    metrics = page.evaluate(
        """() => {
            const s = document.querySelector('.page-render-container');
            const w = document.querySelector('.page-render-wrapper');
            const i = s.querySelector('img');
            const sr = s.getBoundingClientRect();
            const ir = i.getBoundingClientRect();
            const cs = getComputedStyle(s);
            return {
                left: ir.left - (sr.left + parseFloat(cs.paddingLeft)),
                right: (sr.right - parseFloat(cs.paddingRight)) - ir.right,
                width: ir.width,
                contentWidth: s.clientWidth - parseFloat(cs.paddingLeft) -
                    parseFloat(cs.paddingRight),
                panX: w.dataset.pdfPanX,
                panY: w.dataset.pdfPanY,
                scrollLeft: s.scrollLeft,
                scrollTop: s.scrollTop,
                zoom: parseFloat(i.style.width) / i.naturalWidth,
            };
        }"""
    )
    assert abs(metrics["left"]) <= 1.5, metrics
    assert abs(metrics["right"]) <= 1.5, metrics
    assert abs(metrics["width"] - metrics["contentWidth"]) <= 1.5, metrics
    assert float(metrics["panX"]) == 0, metrics
    assert float(metrics["panY"]) == 0, metrics
    assert metrics["scrollLeft"] == 0 and metrics["scrollTop"] == 0, metrics

    # The same edge-to-edge geometry must hold in reading mode.
    page.locator("[data-doc-reading]").first.click()
    page.wait_for_timeout(200)
    panel.locator('[data-doc-zoom="fit-width"]').click()
    page.wait_for_timeout(250)
    reading = page.evaluate(
        """() => {
            const s = document.querySelector('.page-render-container');
            const i = s.querySelector('img');
            const sr = s.getBoundingClientRect();
            const ir = i.getBoundingClientRect();
            const cs = getComputedStyle(s);
            return {
                left: ir.left - (sr.left + parseFloat(cs.paddingLeft)),
                right: (sr.right - parseFloat(cs.paddingRight)) - ir.right,
                scrollLeft: s.scrollLeft
            };
        }"""
    )
    assert abs(reading["left"]) <= 1.5, reading
    assert abs(reading["right"]) <= 1.5, reading
    assert reading["scrollLeft"] == 0, reading

    # A small page must also upscale to the edges, not stop at 100%.
    page.set_viewport_size({"width": 2200, "height": 1000})
    page.wait_for_timeout(250)
    panel.locator('[data-doc-zoom="fit-width"]').click()
    page.wait_for_timeout(250)
    wide = page.evaluate(
        """() => {
            const s = document.querySelector('.page-render-container');
            const i = s.querySelector('img');
            const cs = getComputedStyle(s);
            return {width: i.getBoundingClientRect().width,
                    content: s.clientWidth - parseFloat(cs.paddingLeft) -
                        parseFloat(cs.paddingRight)};
        }"""
    )
    assert abs(wide["width"] - wide["content"]) <= 1.5, wide


def test_pdf_reading_mode_preserves_viewport_center(
    admin_page: Page, seeded_document: dict[str, str]
) -> None:
    """R-UI-18: reading toggle keeps the viewport-centre document point."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-render-container img", timeout=15000)
    page.wait_for_timeout(500)
    page.evaluate(
        """() => {
            const r = window.DDSApp.getActiveDocumentRecord().renderer;
            r.setZoom(2.0);
        }"""
    )
    box = page.locator(".page-render-container").bounding_box()
    assert box
    x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down(button="left")
    page.mouse.move(x + 140, y + 90, steps=6)
    page.mouse.up(button="left")
    page.wait_for_timeout(150)

    def center_point() -> dict[str, float]:
        return page.evaluate(
            """() => {
                const r = window.DDSApp.getActiveDocumentRecord().renderer;
                const p = r._viewportCenterPoint();
                const s = document.querySelector('.page-render-container');
                return {x: p.x, y: p.y, scrollTop: s.scrollTop};
            }"""
        )

    before = center_point()
    page.locator("[data-doc-reading]").first.click()
    page.wait_for_timeout(250)
    reading = center_point()
    assert abs(reading["x"] - before["x"]) < 1.5, (before, reading)
    assert abs(reading["y"] - before["y"]) < 1.5, (before, reading)
    assert reading["scrollTop"] > 0, reading

    scroll = page.locator(".page-render-container")
    scroll.evaluate("(node) => { node.scrollTop += 180; }")
    page.wait_for_timeout(150)
    reading_moved = center_point()
    assert abs(reading_moved["y"] - reading["y"]) > 20, (reading, reading_moved)

    page.locator("[data-doc-reading]").first.click()
    page.wait_for_timeout(250)
    canvas = center_point()
    assert abs(canvas["x"] - reading_moved["x"]) < 1.5, (reading_moved, canvas)
    assert abs(canvas["y"] - reading_moved["y"]) < 1.5, (reading_moved, canvas)


def test_pdf_reading_control_syncs_on_programmatic_change(
    admin_page: Page, seeded_document: dict[str, str]
) -> None:
    """R-UI-19: programmatic reading change updates button state."""
    page = admin_page
    page.fill("#search-input", seeded_document["search_term"])
    page.click("#search-form button[type=submit]")
    page.wait_for_selector(".search-result-link", timeout=15000)
    page.locator(".search-result-link").first.click()
    page.wait_for_selector(".page-render-container img", timeout=15000)
    page.wait_for_timeout(400)
    button = page.locator("[data-doc-reading]").first
    page.evaluate("() => window.DDSApp.getActiveDocumentRecord().renderer.setReadingMode(true)")
    page.wait_for_timeout(150)
    assert button.get_attribute("aria-pressed") == "true"
    assert "включён" in (button.get_attribute("title") or "")
    page.evaluate("() => window.DDSApp.getActiveDocumentRecord().renderer.setReadingMode(false)")
    page.wait_for_timeout(150)
    assert button.get_attribute("aria-pressed") == "false"
    assert "выключен" in (button.get_attribute("title") or "")
