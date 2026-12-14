/**
 * Логика полнотекстового поиска веб-приложения DDS.
 *
 * Модуль реализует клиентскую сторону поиска: выполнение запросов
 * к REST API, рендеринг сгруппированных результатов в таблицу
 * и пагинацию по документам.
 *
 * Серверная группировка результатов:
 * API ``/api/search`` возвращает по одной записи на документ
 * с вложенным массивом страниц ``pages``. Каждый элемент
 * ``pages`` содержит ``page_number`` (0-based), ``snippet`` и
 * ``terms`` — уникальные термины подсветки, извлечённые сервером
 * (см. ADR-006). Поле ``total`` — количество уникальных документов.
 *
 * Рендеринг свёрнутой строки документа:
 * - Столбец «Документ» — имя файла с расширением (ссылка).
 *   Полный путь — в подсказке (``title``).
 * - Столбец «Страницы» — количество страниц документа, на которых
 *   найдены совпадения, в формате ``N шт.`` (например, ``13 шт.``).
 *   Для документа с одной страницей — ``1 шт.`` (кнопка раскрытия
 *   не создаётся).
 *   При пустом запросе (режим «показать все») документ содержит
 *   одну виртуальную страницу ``page_number=0``, которая не имеет
 *   смысла для пользователя. В этом случае в столбце «Страницы»
 *   отображается прочерк «—».
 * - Столбец «Фрагмент» — сниппет страницы с наименьшим номером
 *   (``pages[0].snippet``). При раскрытии группы сниппет
 *   родительской строки скрывается через ``visibility: hidden``
 *   (сохраняет layout таблицы).
 *
 * Рендеринг раскрытой группы:
 * - Дополнительная строка ``<tr class="search-children-row">``
 *   с ``<td colspan="3">`` содержит контейнер
 *   ``.search-children-container``.
 * - Внутри контейнера — по одной строке ``.search-page-row``
 *   для каждой страницы: номер (``Стр. N``) и сниппет.
 * - Анимация раскрытия/сворачивания — через ``max-height``
 *   и ``opacity``.
 *
 * Пакетная загрузка первых страниц при пустом запросе
 * (скорректированный план, шаг 3.3):
 *
 * Ранее при пустом поисковом запросе (режим «показать все»)
 * каждый документ вызывал ``GET /api/documents/{id}/pages/0``
 * отдельно — до 16 HTTP-запросов на одну страницу результатов.
 * Теперь используется единый эндпоинт
 * ``POST /api/documents/pages/batch`` с телом
 * ``{doc_ids: [...], page_number: 0}``, возвращающий
 * ``{pages: {doc_id: текст}, errors: {doc_id: сообщение}}``.
 * Один HTTP-запрос вместо N.
 *
 * Отображение текста:
 * - Успешно загруженный текст устанавливается через
 *   ``textContent`` (защита от XSS).
 * - Для документов из ``errors`` отображается сообщение об
 *   ошибке (например, «Документ не найден», «Таймаут загрузки»).
 * - При сетевой ошибке — «Ошибка загрузки» для всех документов.
 *
 * Взаимодействие с пользователем:
 * - **Левый клик** по имени файла в столбце «Документ» запускает
 *   скачивание PDF-файла (``downloadDocument``).
 * - **Правый клик** по имени файла открывает вкладку свойств
 *   документа (метаданные + текст страницы с навигацией) через
 *   ``window.DDSApp.openDocumentTab``. Системное контекстное меню
 *   подавляется (``preventDefault``). Вкладка открывается на
 *   странице с наименьшим номером (``pages[0].page_number``),
 *   то есть на странице, чей сниппет показан в столбце
 *   «Фрагмент».
 * - Клик в любом другом месте строки документа (если у документа
 *   более одной страницы) раскрывает или сворачивает группу
 *   страниц. Обработка клика делегирована на ``tbody``.
 * - Раскрытая строка документа помечается классом ``active``
 *   и подсвечивается фоном (см. ``base.css``).
 * - У документа с одной страницей строка не кликабельна для
 *   раскрытия (раскрывать нечего), но клики (левый и правый)
 *   по имени файла работают.
 *
 * Передача терминов для подсветки в вкладку документа
 * (Фаза 6, ADR-006):
 *
 * При правом клике по имени файла модуль формирует карту
 * ``termsByPage`` (номер страницы → список терминов) из поля
 * ``result.pages[i].terms``, подготовленного сервером, и передаёт
 * её в ``window.DDSApp.openDocumentTab`` через параметр ``options``.
 *
 * До Фазы 6 термины извлекались на клиенте из сниппетов FTS5
 * через регулярные выражения по маркерам
 * ``[[DDS_HIGHLIGHT_START]]`` / ``[[DDS_HIGHLIGHT_END]]``.
 * Теперь сервер — единственная точка контроля формата терминов
 * (модуль ``dds_core/application/snippet_builder.py``),
 * а клиент получает готовый список. Это устраняет протечку
 * FTS5-специфики в presentation layer и делает логику подсветки
 * устойчивой к изменению формата маркеров.
 *
 * Разбиение ``renderResults`` (Фаза 7, ADR-007):
 *
 * Ранее ``SearchRenderer.renderResults`` (~40 строк) смешивал
 * пять независимых ответственностей: сохранение состояния,
 * обновление статус-бара, визуализацию фильтров, управление
 * контейнерами, рендеринг таблицы и пагинации.
 *
 * В Фазе 7 функция разбита на оркестратор и 4 module-private
 * хелпера:
 *
 * +----------------------------------+----------------------------------+
 * | Компонент                        | Ответственность                  |
 * +==================================+==================================+
 * | ``renderSearchStatus``           | Обновление статус-бара и         |
 * |                                  | визуализации фильтров.           |
 * +----------------------------------+----------------------------------+
 * | ``renderResultsTable``           | Делегирование в                  |
 * |                                  | ``SearchRenderer.renderTable``.  |
 * +----------------------------------+----------------------------------+
 * | ``renderPaginationControls``     | Вычисление ``totalPages`` и      |
 * |                                  | делегирование в                  |
 * |                                  | ``SearchRenderer.renderPagination``.|
 * +----------------------------------+----------------------------------+
 * | ``renderEmptyState``             | Показ сообщения «Ничего не       |
 * |                                  | найдено», скрытие таблицы.       |
 * +----------------------------------+----------------------------------+
 * | ``SearchRenderer.renderResults`` | Оркестратор: вызывает хелперы    |
 * |                                  | в фиксированном порядке.         |
 * +----------------------------------+----------------------------------+
 *
 * Оркестратор сохраняет **идентичный** порядок DOM-операций, что
 * и монолитная версия. Наблюдаемое поведение не меняется.
 *
 * Использование ``<template>`` (Фаза 7, ADR-007):
 *
 * ``SearchRenderer.renderTable`` строит строки таблицы через
 * клонирование HTML5-``<template>``-элементов, объявленных в
 * ``main.html``:
 *
 * +----------------------------------+----------------------------------+
 * | Шаблон                           | Назначение                       |
 * +==================================+==================================+
 * | ``tmpl-search-doc-row``          | Строка документа в таблице       |
 * |                                  | результатов.                     |
 * +----------------------------------+----------------------------------+
 * | ``tmpl-search-page-row``         | Дочерняя строка страницы         |
 * |                                  | (внутри раскрытой группы).       |
 * +----------------------------------+----------------------------------+
 *
 * Преимущества перед ``createElement`` + ``innerHTML``:
 * - разметка в HTML, а не в JS;
 * - ``textContent`` вместо ``escapeHtml`` — автоматическое
 *   экранирование для ``fileName``, ``pagesListText``, номеров
 *   страниц;
 * - ``innerHTML`` остаётся только для сниппетов, где
 *   ``escapeAndHighlight`` возвращает безопасную разметку с
 *   ``<b>`` (результат ``escapeHtml`` + замена маркеров).
 *
 * Оборачивание ``<tr>`` в ``<table><tbody>``:
 *
 *   Шаблон ``tmpl-search-doc-row`` содержит ``<tr>``, обёрнутый в
 *   ``<table><tbody>``. Это необходимо: ``<tr>`` — table-элемент,
 *   и HTML5-парсер игнорирует его в контексте ``<div>`` (in body
 *   insertion mode). Обёртка переводит парсер в «in table body»
 *   mode, где ``<tr>`` разрешён. При клонировании из fragment'а
 *   извлекается **только** ``<tr>`` через
 *   ``querySelector("tr.search-doc-row")``; обёртка
 *   ``<table><tbody>`` не попадает в целевой ``<tbody>``.
 *
 * Ограничение ``<template>``: он не поддерживает условную логику.
 * Ветвления (``hasMultiplePages``) выполняются в JS: показать или
 * удалить кнопку раскрытия через ``style.display`` / ``remove()``.
 *
 * Пасхалка («большой белый самолет»):
 * Если в поле поиска введена фраза «большой белый самолет»,
 * а в поле объекта — слово «домой», при отправке формы поиска
 * запускается визуальная анимация пролетающего слева направо
 * самолёта.
 *
 * Порядок документов:
 * Порядок документов задаётся сервером (по ``best_rank``, затем
 * по ``doc_id``) и не должен изменяться на клиенте.
 *
 * Архитектура модуля:
 *
 * +----------------------------------+----------------------------------+
 * | Компонент                        | Ответственность                  |
 * +==================================+==================================+
 * | ``SearchState``                  | Управление состоянием поиска:    |
 * |                                  | текущий запрос, страница,        |
 * |                                  | последние результаты.            |
 * +----------------------------------+----------------------------------+
 * | ``SearchRenderer``               | Рендеринг сгруппированных        |
 * |                                  | результатов, пагинация,          |
 * |                                  | раскрытие групп страниц,         |
 * |                                  | пакетная загрузка первых страниц.|
 * +----------------------------------+----------------------------------+
 * | ``renderSearchStatus``           | Хелпер: статус-бар + фильтры.    |
 * +----------------------------------+----------------------------------+
 * | ``renderResultsTable``           | Хелпер: делегат в renderTable.   |
 * +----------------------------------+----------------------------------+
 * | ``renderPaginationControls``     | Хелпер: вычисление totalPages +  |
 * |                                  | делегат в renderPagination.      |
 * +----------------------------------+----------------------------------+
 * | ``renderEmptyState``             | Хелпер: показ «Ничего не         |
 * |                                  | найдено».                        |
 * +----------------------------------+----------------------------------+
 * | ``SearchAPI``                    | Взаимодействие с REST API        |
 * |                                  | ``/api/search`` через Fetch.     |
 * +----------------------------------+----------------------------------+
 *
 * Принципы:
 * - Модуль не содержит бизнес-логики — только отображение
 *   и координация запросов.
 * - Данные загружаются через REST API.
 * - Обработка ошибок на уровне пользовательского интерфейса.
 * - Рендеринг выполняется через DOM API без внешних библиотек.
 * - Таблица результатов НЕ содержит столбец «Релевантность».
 * - Кнопка раскрытия доступна с клавиатуры (``<button>``),
 *   имеет ``aria-expanded`` и ``aria-controls``.
 * - Термины подсветки приходят с сервера (``pages[i].terms``),
 *   а не извлекаются из сниппетов на клиенте (см. ADR-006).
 * - ``renderResults`` — оркестратор; хелперы не имеют побочных
 *   эффектов вне своей зоны ответственности.
 * - Строки таблицы строятся из ``<template>`` (``main.html``);
 *   ``textContent`` используется для всех текстовых данных.
 *
 * Зависимости:
 * - ``document.js`` — предоставляет ``DocumentUtils``.
 * - ``filter_coordinator.js`` — предоставляет ``FilterCoordinator``.
 * - ``app.js`` — предоставляет глобальный объект ``DDSApp``.
 * - ``main.html`` — DOM-структура с идентификаторами элементов
 *   и ``<template>``-элементы (``tmpl-search-doc-row``,
 *   ``tmpl-search-page-row``).
 * - ``base.css`` — стили ``.snippet``, ``.table``, ``.pagination``,
 *   ``.search-pages-cell``, ``.search-expand-btn``,
 *   ``.search-expand-icon``, ``.search-children-row``,
 *   ``.search-children-container``, ``.search-page-row``,
 *   ``.search-page-number``, ``.download-progress``,
 *   ``.dds-airplane-easter-egg``.
 */
(function () {
    "use strict";

    /* ==============================================================
       1. Константы и утилиты
       ============================================================== */

    /**
     * Максимальное количество символов, сохраняемых в идентификаторе.
     */
    var MAX_SANITIZED_ID_LENGTH = 64;

    /**
     * Фраза-триггер для пасхалки в поле поиска.
     */
    var EASTER_EGG_SEARCH_PHRASE = "большой белый самолет";

    /**
     * Слово-триггер для пасхалки в поле объекта.
     */
    var EASTER_EGG_OBJECT_VALUE = "домой";

    /**
     * Длительность анимации пролёта самолёта в миллисекундах.
     */
    var EASTER_EGG_ANIMATION_MS = 4000;

    /** Минимальное время показа полосы загрузки, мс. */
    var MIN_LOADING_VISIBLE_MS = 260;
    var loadingShownAt = 0;
    var loadingHideTimer = null;

    /**
     * Приводит строку к безопасному HTML id.
     *
     * @param {string} s — исходная строка (например, ``doc_id``).
     * @returns {string} — безопасный идентификатор.
     */
    function sanitizeId(s) {
        var result = String(s).replace(/[^a-zA-Z0-9_-]/g, "_");
        return result.length > MAX_SANITIZED_ID_LENGTH
            ? result.substring(0, MAX_SANITIZED_ID_LENGTH)
            : result;
    }

    /**
     * Нормализует значение поля: приводит к нижнему регистру,
     * обрезает пробелы по краям, схлопывает множественные пробелы
     * внутри строки в один.
     *
     * @param {string} value — исходное значение поля.
     * @returns {string} — нормализованное значение.
     */
    function normalizeFieldValue(value) {
        if (!value) return "";
        return String(value)
            .toLowerCase()
            .replace(/\s+/g, " ")
            .trim();
    }

    /* ==============================================================
       2. Импорт внешних модулей
       ============================================================== */

    var DocumentUtils = window.DocumentUtils;
    var escapeHtml = DocumentUtils.escapeHtml;
    var FilterCoordinator = window.FilterCoordinator;

    /* ==============================================================
       3. Состояние поиска
       ============================================================== */

    var SearchState = {
        currentQuery: "",
        currentPage: 1,
        resultsPerPage: 16,
        requestId: 0,
        lastResults: [],
        sortBy: "relevance",
        latestOnly: false,
        hasSearched: false,
        // Фильтры последнего запроса — нужны для lazy-загрузки страниц.
        lastApiFilters: null,
        lastTotal: 0,
        autoReflowPending: false,
        // Keyset cursors by page; page 1 is always offset-based.
        cursors: {},
        // Данные дочерних строк, которые ещё не построены.
        pendingChildren: new Map(),
        // Отмена предыдущего поиска при новом запросе.
        searchController: null
    };

    // Page size is calculated from the real results viewport: the table
    // must fill the space above the status bar without a vertical scrollbar.
    var MIN_PAGE_SIZE = 6;
    var MAX_PAGE_SIZE = 30;
    var FALLBACK_ROW_HEIGHT = 56;
    var FALLBACK_HEADER_HEIGHT = 30;

    function computeResultsPageSize() {
        var form = document.querySelector(".search-form");
        var formBottom = form ? form.getBoundingClientRect().bottom : 120;
        // The results card starts below the form and its chip row.
        var resultsTop = formBottom + 38;
        var pagination = document.getElementById("search-pagination");
        var paginationHeight = pagination && pagination.offsetHeight ? pagination.offsetHeight : 34;
        var statusbar = document.querySelector(".status-bar");
        var statusbarHeight = statusbar ? statusbar.offsetHeight : 24;
        var viewportHeight = window.innerHeight || 900;
        var available = viewportHeight - resultsTop - paginationHeight - statusbarHeight - 24;
        var tagMode = Boolean(
            window.FilterCoordinator &&
            typeof window.FilterCoordinator.isTagsOnlyMode === "function" &&
            window.FilterCoordinator.isTagsOnlyMode()
        );
        var row = document.querySelector(tagMode ? ".tag-result-row" : ".search-doc-row");
        var fallbackRow = tagMode ? 56 : FALLBACK_ROW_HEIGHT;
        var rowHeight = row ? row.getBoundingClientRect().height : fallbackRow;
        if (!rowHeight || rowHeight < 20) rowHeight = fallbackRow;
        var headerHeight = FALLBACK_HEADER_HEIGHT;
        var bodyHeight = Math.max(0, available - headerHeight);
        var size = Math.floor(bodyHeight / rowHeight);
        return Math.max(MIN_PAGE_SIZE, Math.min(MAX_PAGE_SIZE, size || MIN_PAGE_SIZE));
    }

    var PAGE_SIZE = computeResultsPageSize();

    // Empty = automatic viewport-based sizing (current behavior).
    // A positive integer = fixed user-selected page size.
    var pageSizeOverride = null;

    function effectiveResultsPageSize() {
        return pageSizeOverride || computeResultsPageSize();
    }

    function pageSizeOverrideValue() {
        return pageSizeOverride;
    }

    function pageSizeControlMarkup(inputId) {
        var value = pageSizeOverride ? String(pageSizeOverride) : "";
        var applied = value ? " filter-applied" : "";
        var options = [
            ["", "авто"],
            ["10", "10"],
            ["25", "25"],
            ["50", "50"],
            ["100", "100"],
            ["200", "200"],
            ["500", "500"]
        ];
        if (value && !options.some(function (item) { return item[0] === value; })) {
            options.push([value, value]);
        }
        var optionHtml = options.map(function (item) {
            return '<option value="' + item[0] + '"' +
                (item[0] === value ? " selected" : "") + ">" +
                item[1] + "</option>";
        }).join("");
        return (
            '<label class="page-size-field" title="Элементов на страницу">' +
            '<select id="' + inputId + '" class="input page-size-input' + applied + '" ' +
            'aria-label="Элементов на страницу">' + optionHtml + '</select>' +
            '</label>'
        );
    }

    function pagerMarkup(currentPage, totalPages, inputId, sizeId) {
        currentPage = Math.max(1, Math.min(currentPage, totalPages));
        return (
            '<div class="pager" role="navigation" aria-label="Постраничная навигация">' +
            '<button type="button" class="pager__btn" data-page-target="first" ' +
            'aria-label="Первая страница"' + (currentPage <= 1 ? " disabled" : "") + '>«</button>' +
            '<button type="button" class="pager__btn" data-page-target="prev" ' +
            'aria-label="Предыдущая страница"' + (currentPage <= 1 ? " disabled" : "") + '>‹</button>' +
            '<label class="pager__position">Стр. ' +
            '<input id="' + inputId + '" class="input pager__page" type="number" ' +
            'min="1" max="' + totalPages + '" step="1" value="' + currentPage + '" ' +
            'aria-label="Номер страницы">' +
            '<span>из ' + totalPages + '</span></label>' +
            '<button type="button" class="pager__btn" data-page-target="next" ' +
            'aria-label="Следующая страница"' + (currentPage >= totalPages ? " disabled" : "") + '>›</button>' +
            '<button type="button" class="pager__btn" data-page-target="last" ' +
            'aria-label="Последняя страница"' + (currentPage >= totalPages ? " disabled" : "") + '>»</button>' +
            pageSizeControlMarkup(sizeId) +
            '</div>'
        );
    }

    function bindPager(container, currentPage, totalPages, inputId, onPage) {
        if (!container) return;
        var buttons = container.querySelectorAll("[data-page-target]");
        for (var i = 0; i < buttons.length; i += 1) {
            buttons[i].addEventListener("click", function () {
                var target = this.dataset.pageTarget;
                var page = currentPage;
                if (target === "first") page = 1;
                else if (target === "prev") page = currentPage - 1;
                else if (target === "next") page = currentPage + 1;
                else if (target === "last") page = totalPages;
                page = Math.max(1, Math.min(page, totalPages));
                if (page !== currentPage) onPage(page);
            });
        }
        var input = document.getElementById(inputId);
        if (input) {
            input.addEventListener("keydown", function (event) {
                if (event.key === "Enter") {
                    event.preventDefault();
                    this.blur();
                }
            });
            input.addEventListener("change", function () {
                var page = parseInt(this.value, 10);
                if (!Number.isFinite(page)) return;
                page = Math.max(1, Math.min(page, totalPages));
                this.value = String(page);
                if (page !== currentPage) onPage(page);
            });
        }
    }

    function bindPageSizeInput(inputId) {
        var input = document.getElementById(inputId);
        if (!input) return;
        input.value = pageSizeOverride ? String(pageSizeOverride) : "";
        input.classList.toggle("filter-applied", Boolean(pageSizeOverride));
        input.addEventListener("input", function () {
            input.classList.toggle("filter-applied", String(input.value).trim() !== "");
        });
        input.addEventListener("change", function () {
            applyPageSize(input.value);
        });
    }

    function syncPageSizeInputs() {
        var inputs = document.querySelectorAll(".page-size-input");
        for (var i = 0; i < inputs.length; i += 1) {
            inputs[i].value = pageSizeOverride ? String(pageSizeOverride) : "";
            inputs[i].classList.toggle("filter-applied", Boolean(pageSizeOverride));
        }
    }

    function applyPageSize(rawValue) {
        var text = String(rawValue == null ? "" : rawValue).trim();
        var next = null;
        if (text !== "") {
            var parsed = Number(text);
            if (!Number.isFinite(parsed)) {
                syncPageSizeInputs();
                return;
            }
            next = Math.max(1, Math.min(500, Math.round(parsed)));
        }
        pageSizeOverride = next;
        syncPageSizeInputs();
        SearchState.resultsPerPage = effectiveResultsPageSize();
        SearchRequestState.pageSize = SearchState.resultsPerPage;
        if (SearchState.hasSearched) {
            if (window.TagSearchModule &&
                typeof window.TagSearchModule.isActive === "function" &&
                window.TagSearchModule.isActive()) {
                window.TagSearchModule.performSearch(SearchState.currentQuery, 1);
            } else {
                performSearch(SearchState.currentQuery, 1);
            }
        }
    }

    var SearchRequestState = {
        query: "",
        filters: null,
        page: 1,
        pageSize: PAGE_SIZE,
        requestId: 0,
        sort: "relevance",
        cursor: null
    };

    function autoFetchLimit() {
        return effectiveResultsPageSize();
    }

    /**
     * Shared viewport sizing for document and tag result tables.
     * TagSearchModule uses the same value, so both modes paginate alike.
     */
    if (typeof window !== "undefined") {
        window.DDSResultsLayout = {
            pageSize: effectiveResultsPageSize,
            pageSizeOverride: pageSizeOverrideValue,
            setPageSize: applyPageSize,
            pageSizeControlMarkup: pageSizeControlMarkup,
            pagerMarkup: pagerMarkup,
            bindPager: bindPager,
            bindPageSizeInput: bindPageSizeInput
        };
    }

    /* ==============================================================
       4. Взаимодействие с REST API
       ============================================================== */

    var SearchAPI = {
        /**
         * Выполняет поиск через REST API.
         *
         * @param {string} query — поисковый запрос (может быть пустым).
         * @param {Object} filters — объект с фильтрами.
         * @param {number} limit — максимальное количество документов.
         * @param {number} offset — смещение по документам.
         * @returns {Promise<Object>} Promise с ответом
         *   ``{query, total, results}``.
         */
        search: function (query, filters, limit, offset, options) {
            options = options || {};
            var params = new URLSearchParams();
            params.append("q", query);
            params.append("limit", String(limit));
            params.append("offset", String(offset));
            params.append("sort", filters.sort || "relevance");
            if (options.page_limit !== undefined) {
                params.append("page_limit", String(options.page_limit));
            }
            if (options.doc_id) {
                params.append("doc_id", options.doc_id);
            }
            if (options.cursor) {
                params.append("cursor", options.cursor);
            }
            if (filters.latest_only) {
                params.append("latest_only", "true");
            }

            if (filters.object_code) {
                params.append("object_code", filters.object_code);
            }
            if (filters.discipline_code) {
                params.append("discipline_code", filters.discipline_code);
            }
            if (filters.document_type_code) {
                params.append("document_type_code", filters.document_type_code);
            }
            if (filters.file_name) {
                params.append("file_name", filters.file_name);
            }
            if (filters.unmatched_only) {
                params.append("unmatched_only", "true");
            }
            if (filters.only_fd) {
                params.append("only_fd", "true");
            }
            if (filters.only_as) {
                params.append("only_as", "true");
            }
            if (filters.only_tqr) {
                params.append("only_tqr", "true");
            }
            if (filters.tags_only) {
                params.append("tags_only", "true");
            }

            var url = "/api/search?" + params.toString();
            var fetchOptions = {};
            if (options.signal) fetchOptions.signal = options.signal;
            return fetch(url, fetchOptions).then(function (response) {
                if (!response.ok) {
                    return response.json().then(function (data) {
                        throw new Error(
                            data.detail || "Ошибка поиска"
                        );
                    });
                }
                return response.json();
            });
        },

    };

    /* ==============================================================
       5. Пасхалка «большой белый самолет»
       ============================================================== */

    /**
     * Проверяет условия срабатывания пасхалки и, если они выполнены,
     * запускает анимацию пролёта самолёта.
     *
     * @private
     */
    function checkAirplaneEasterEgg() {
        var searchInput = document.getElementById("search-input");
        var objectInput = document.getElementById("filter-object");
        if (!searchInput || !objectInput) return;

        var searchValue = normalizeFieldValue(searchInput.value);
        var objectValue = normalizeFieldValue(objectInput.value);

        if (
            searchValue === EASTER_EGG_SEARCH_PHRASE &&
            objectValue === EASTER_EGG_OBJECT_VALUE
        ) {
            triggerAirplaneAnimation();
        }
    }

    /**
     * Запускает анимацию пролёта самолёта слева направо.
     *
     * @private
     */
    function triggerAirplaneAnimation() {
        // Если анимация уже идёт — не создаём второй самолёт.
        if (document.querySelector(".dds-airplane-easter-egg")) {
            return;
        }

        var airplane = document.createElement("div");
        airplane.className = "dds-airplane-easter-egg";
        airplane.setAttribute("aria-hidden", "true");
        airplane.innerHTML =
            '<svg xmlns="http://www.w3.org/2000/svg" ' +
            '     viewBox="0 0 24 24" ' +
            '     class="icon dds-airplane-easter-egg__icon" ' +
            '     aria-hidden="true">' +
            '  <path d="M17.8 19.2 16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2z"></path>' +
            '  </svg>';

        document.body.appendChild(airplane);

        // Удаляем элемент после завершения анимации.
        window.setTimeout(function () {
            if (airplane.parentNode) {
                airplane.parentNode.removeChild(airplane);
            }
        }, EASTER_EGG_ANIMATION_MS);
    }

    /* ==============================================================
       6. Хелперы для SearchRenderer.renderResults
       ============================================================== */

    // Функции вызываются из SearchRenderer.renderResults, который
    // объявлен ниже. К моменту фактического вызова (через
    // performSearch, также определённый ниже) SearchRenderer уже
    // инициализирован. Прямых top-level вызовов нет.

    /**
     * Обновляет статус-бар поиска и визуализацию применённых фильтров.
     *
     * Единая точка для двух независимых побочных эффектов:
     * - запись текущего запроса/фильтров/счётчика документов
     *   в статус-бар (через ``window.DDSApp.updateSearchStatus``);
     * - подсветка полей фильтров с применёнными кодами
     *   (через ``FilterCoordinator.applyVisualState``).
     *
     * Оба вызова обёрнуты в ``typeof``-проверки: если модуль
     * не загружен (например, на странице без соответствующего
     * скрипта) — просто пропускаем.
     *
     * @param {Object} data — ответ API: ``{query, total, results}``.
     * @param {string} actualQuery — фактически использованный
     *   поисковый запрос.
     * @param {Object} appliedFilters — фактически применённые
     *   фильтры: ``{object_code, discipline_code,
     *   document_type_code, unmatched_only}``.
     * @private
     */
    function renderSearchStatus(data, actualQuery, appliedFilters) {
        if (typeof window.DDSApp !== "undefined" &&
            window.DDSApp.updateSearchStatus) {
            window.DDSApp.updateSearchStatus(
                actualQuery,
                data.total,
                appliedFilters
            );
        }

        if (typeof FilterCoordinator !== "undefined" &&
            typeof FilterCoordinator.applyVisualState === "function") {
            FilterCoordinator.applyVisualState(appliedFilters);
        }
    }

    /**
     * Делегирует рендеринг таблицы результатов в
     * ``SearchRenderer.renderTable``.
     *
     * Тривиальная обёртка сохранена для симметрии с остальными
     * хелперами (единый префикс ``render``) и на случай будущих
     * промежуточных операций (например, показа/скрытия индикатора
     * загрузки перед заполнением тела таблицы).
     *
     * @param {Array} results — массив документов.
     * @param {boolean} isQueryEmpty — признак пустого запроса.
     * @private
     */
    function renderResultsTable(results, isQueryEmpty) {
        SearchRenderer.renderTable(results, isQueryEmpty);
    }

    /**
     * Вычисляет количество страниц пагинации и делегирует
     * рендеринг в ``SearchRenderer.renderPagination``.
     *
     * Вычисление ``totalPages`` находится здесь, а не в
     * ``SearchRenderer.renderPagination``: контракт последнего
     * остаётся прежним (принимает уже готовое число страниц).
     *
     * @param {number} total — общее количество документов
     *   (``data.total``).
     * @param {number} currentPage — текущая страница (1-based,
     *   из ``SearchState.currentPage``).
     * @private
     */
    function renderPaginationControls(total, currentPage) {
        var totalPages = Math.ceil(total / SearchState.resultsPerPage);
        SearchRenderer.renderPagination(currentPage, totalPages);
    }

    /**
     * Показывает сообщение «Ничего не найдено» и скрывает таблицу
     * результатов.
     *
     * Вызывается только из оркестратора при ``data.total === 0``.
     * Обратная операция (показать таблицу, скрыть сообщение)
     * выполняется инлайн в оркестраторе: симметричная функция
     * ``renderNonEmptyState`` не вводится — это две строки, ради
     * которых отдельная абстракция была бы избыточной.
     *
     * @private
     */
    var RECENT_DOCS_KEY = "dds_recent_docs";
    var SAVED_SEARCHES_KEY = "dds_saved_searches";

    function _storageSuffix() {
        var initData = document.getElementById("main-init-data");
        var username = initData ? (initData.dataset.username || "") : "";
        return username ? ":" + encodeURIComponent(username) : "";
    }

    function _storageKey(key) {
        return key + _storageSuffix();
    }

    function _readStored(key) {
        try {
            var raw = window.localStorage.getItem(_storageKey(key));
            var value = raw ? JSON.parse(raw) : [];
            return Array.isArray(value) ? value : [];
        } catch (e) {
            return [];
        }
    }

    function _writeStored(key, value, limit) {
        try {
            var payload = limit ? value.slice(0, limit) : value;
            window.localStorage.setItem(
                _storageKey(key), JSON.stringify(payload)
            );
        } catch (e) { /* storage может быть отключён */ }
    }

    function rememberDocument(docId, fileName) {
        if (!docId || !fileName) return;
        var items = _readStored(RECENT_DOCS_KEY).filter(function (item) {
            return item.doc_id !== docId;
        });
        items.unshift({ doc_id: docId, file_name: fileName });
        _writeStored(RECENT_DOCS_KEY, items, 8);
    }

    function _savedLabel(query, filters) {
        var parts = [];
        if (query) parts.push(query);
        filters = filters || {};
        if (filters.object_code) parts.push(filters.object_code);
        if (filters.discipline_code) parts.push(filters.discipline_code);
        if (filters.document_type_code) parts.push(filters.document_type_code);
        if (filters.file_name) parts.push("файл " + filters.file_name);
        if (filters.only_fd) parts.push("FD");
        if (filters.only_as) parts.push("AS");
        if (filters.only_tqr) parts.push("TQR");
        return parts.join(" · ") || "Без запроса";
    }

    function _applySavedSearch(item) {
        if (item.filters && typeof FilterCoordinator !== "undefined" &&
            typeof FilterCoordinator.applySaved === "function") {
            FilterCoordinator.applySaved(item.filters);
        }
        var input = document.getElementById("search-input");
        if (input) input.value = item.query || "";
        var latest = document.getElementById("search-latest-only");
        if (latest) latest.checked = Boolean(item.latest_only);
        performSearch(item.query || "", 1);
        if (window.SearchPanel) window.SearchPanel.render();
    }

    function _currentSavedKey(query, filters, latestOnly) {
        filters = filters || {};
        return JSON.stringify({
            query: query || "",
            object_code: filters.object_code || null,
            discipline_code: filters.discipline_code || null,
            document_type_code: filters.document_type_code || null,
            file_name: filters.file_name || null,
            only_fd: Boolean(filters.only_fd),
            only_as: Boolean(filters.only_as),
            only_tqr: Boolean(filters.only_tqr),
            latest_only: Boolean(latestOnly)
        });
    }

    function _savedKey(item) {
        return _currentSavedKey(
            item.query || "",
            item.filters || {},
            Boolean(item.latest_only)
        );
    }

    function getSavedSearches() {
        return _readStored(SAVED_SEARCHES_KEY);
    }

    function isCurrentSearchSaved() {
        var input = document.getElementById("search-input");
        var query = input ? input.value.trim() : "";
        var filters = (typeof FilterCoordinator !== "undefined" &&
            FilterCoordinator.getFilterValues)
            ? FilterCoordinator.getFilterValues() : {};
        var latest = document.getElementById("search-latest-only");
        var key = _currentSavedKey(
            query, filters, latest ? latest.checked : false
        );
        return getSavedSearches().some(function (item) {
            return _savedKey(item) === key;
        });
    }

    function hasCurrentSearchState() {
        var input = document.getElementById("search-input");
        var query = input ? input.value.trim() : "";
        var filters = (typeof FilterCoordinator !== "undefined" &&
            FilterCoordinator.getFilterValues)
            ? FilterCoordinator.getFilterValues() : {};
        var latest = document.getElementById("search-latest-only");
        return Boolean(
            query ||
            filters.object_code || filters.discipline_code ||
            filters.document_type_code || filters.file_name ||
            filters.only_fd || filters.only_as || filters.only_tqr ||
            (latest && latest.checked)
        );
    }

    function getSaveState() {
        if (!hasCurrentSearchState()) return "empty";
        return isCurrentSearchSaved() ? "saved" : "unsaved";
    }

    function saveCurrentSearch() {
        var input = document.getElementById("search-input");
        var query = input ? input.value.trim() : "";
        var filters = (typeof FilterCoordinator !== "undefined" &&
            FilterCoordinator.getFilterValues)
            ? FilterCoordinator.getFilterValues() : {};
        if (!hasCurrentSearchState()) return false;
        var latest = document.getElementById("search-latest-only");
        var latestOnly = latest ? latest.checked : false;
        var label = _savedLabel(query, filters);
        var key = _currentSavedKey(query, filters, latestOnly);
        var items = getSavedSearches().filter(function (item) {
            return _savedKey(item) !== key;
        });
        items.unshift({
            query: query,
            filters: filters,
            latest_only: latestOnly,
            label: label,
            key: key
        });
        _writeStored(SAVED_SEARCHES_KEY, items);
        if (window.SearchPanel) window.SearchPanel.render();
        return true;
    }

    function deleteSavedSearch(item) {
        var key = _savedKey(item);
        var items = getSavedSearches().filter(function (candidate) {
            return _savedKey(candidate) !== key;
        });
        _writeStored(SAVED_SEARCHES_KEY, items);
        if (window.SearchPanel) window.SearchPanel.render();
        if (document.getElementById("search-empty-state") &&
            !document.getElementById("search-empty-state").classList.contains("hidden")) {
            renderEmptyExtras();
        }
    }

    function clearSavedSearches() {
        _writeStored(SAVED_SEARCHES_KEY, []);
        if (window.SearchPanel) window.SearchPanel.render();
        if (document.getElementById("search-empty-state") &&
            !document.getElementById("search-empty-state").classList.contains("hidden")) {
            renderEmptyExtras();
        }
    }

    function applySavedSearch(item) {
        _applySavedSearch(item);
    }

    // Backward-compatible alias used by empty-state renderer.
    function _removeSavedSearch(item) { deleteSavedSearch(item); }

    function renderEmptyExtras() {
        var panel = document.getElementById("search-empty-state");
        var recentList = document.getElementById("recent-docs-list");
        var savedList = document.getElementById("saved-searches-list");
        if (!panel || !recentList || !savedList) return;
        var recent = _readStored(RECENT_DOCS_KEY);
        var saved = _readStored(SAVED_SEARCHES_KEY);
        recentList.innerHTML = "";
        savedList.innerHTML = "";
        recent.forEach(function (item) {
            var button = document.createElement("button");
            button.type = "button";
            button.className = "search-empty-state__item";
            button.textContent = item.file_name;
            button.title = item.file_name;
            button.addEventListener("click", function () {
                var input = document.getElementById("search-input");
                if (input) input.value = item.file_name;
                performSearch(item.file_name, 1);
            });
            recentList.appendChild(button);
        });
        if (!recent.length) recentList.textContent = "Пока нет открытых документов.";
        saved.forEach(function (item) {
            var row = document.createElement("div");
            row.className = "search-empty-state__row";
            var button = document.createElement("button");
            button.type = "button";
            button.className = "search-empty-state__item";
            button.textContent = _savedKey(item);
            button.title = button.textContent;
            button.addEventListener("click", function () {
                _applySavedSearch(item);
            });
            var remove = document.createElement("button");
            remove.type = "button";
            remove.className = "search-empty-state__remove";
            remove.textContent = "×";
            remove.title = "Удалить сохранённый поиск";
            remove.setAttribute("aria-label", "Удалить сохранённый поиск");
            remove.addEventListener("click", function () {
                _removeSavedSearch(item);
            });
            row.appendChild(button);
            row.appendChild(remove);
            savedList.appendChild(row);
        });
        if (!saved.length) savedList.textContent = "Пока нет сохранённых поисков.";
        panel.classList.remove("hidden");
    }

    function renderEmptyState() {
        var noResults = document.getElementById("search-no-results");
        var wrapper = document.getElementById("search-results-wrapper");
        if (noResults) noResults.classList.remove("hidden");
        if (wrapper) wrapper.classList.add("hidden");
        renderEmptyExtras();
    }

    /* ==============================================================
       7. Рендеринг результатов
       ============================================================== */

    /**
     * Отображаемое имя: стандартная часть, хвост скрыт «...».
     * Полное имя остаётся в dataset/title.
     */
    var FILE_TYPE_TONES = {
        pdf: "pdf",
        doc: "doc",
        docx: "doc",
        xls: "xls",
        xlsx: "xls",
        dwg: "dwg",
        dxf: "dwg",
        txt: "txt",
        md: "txt",
        zip: "zip",
        rar: "zip",
        "7z": "zip"
    };

    function displayFileName(fileName) {
        return String(fileName || "").replace(/\.[^.]+$/, "");
    }

    function fileTypeInfo(fileName) {
        var name = String(fileName || "");
        var dot = name.lastIndexOf(".");
        var ext = dot >= 0 ? name.slice(dot + 1).toLowerCase() : "";
        return {
            ext: ext ? ext.slice(0, 4).toUpperCase() : "FILE",
            tone: FILE_TYPE_TONES[ext] || "generic"
        };
    }

    function setFileTypeBadge(row, fileName) {
        var badge = row.querySelector(".search-file-type");
        if (!badge) return;
        var info = fileTypeInfo(fileName);
        badge.dataset.fileExt = info.ext;
        badge.dataset.fileTone = info.tone;
        badge.title = "Тип файла: " + info.ext;
        var label = badge.querySelector(".search-file-type__label");
        if (label) label.textContent = info.ext;
    }

    function alignDateToFileName(row) {
        var cell = row.querySelector(".search-document-cell");
        var link = row.querySelector(".search-result-link");
        var date = row.querySelector(".search-result-date");
        if (!cell || !link || !date) return;
        var cellRect = cell.getBoundingClientRect();
        var linkRect = link.getBoundingClientRect();
        date.style.left = Math.max(0, linkRect.left - cellRect.left) + "px";
    }

    function standardDisplayName(result, fileName) {
        var standard = displayFileName(String(result.standard_name || ""));
        var shownName = displayFileName(fileName);
        var stem = shownName;
        if (!standard) return shownName;
        if (standard.length < stem.length) return standard + "...";
        return shownName;
    }

    /**
     * Ширина колонки документа по самой длинной стандартной части
     * имён на текущей странице результатов.
     */
    function updateDocumentColumnWidth(results) {
        var th = document.querySelector("#search-results-wrapper th:first-child");
        var tbody = document.getElementById("search-results-body");
        if (!th || !tbody) return;
        var sampleLink = tbody.querySelector(".search-result-link");
        var canvas = document.createElement("canvas");
        var ctx = canvas.getContext("2d");
        if (!ctx) return;
        var font = sampleLink ? getComputedStyle(sampleLink).font : "14px sans-serif";
        ctx.font = font;
        var maxText = 0;
        for (var i = 0; i < results.length; i++) {
            var text = standardDisplayName(
                results[i],
                DocumentUtils.getBaseName(results[i].file_path || "", true) ||
                    results[i].doc_id || ""
            );
            maxText = Math.max(maxText, ctx.measureText(text).width);
        }
        var actions = tbody.querySelector(".search-file-actions");
        var actionsWidth = actions ? actions.getBoundingClientRect().width : 50;
        var typeBadge = tbody.querySelector(".search-file-type");
        var typeWidth = typeBadge ? typeBadge.getBoundingClientRect().width + 5 : 34;
        var cell = tbody.querySelector(".search-document-cell");
        var padding = 20;
        if (cell) {
            var cs = getComputedStyle(cell);
            padding = (parseFloat(cs.paddingLeft) || 0) +
                (parseFloat(cs.paddingRight) || 0);
        }
        var table = document.getElementById("search-results-wrapper");
        var maxWidth = table ? table.clientWidth * 0.55 : 600;
        var width = Math.ceil(maxText + actionsWidth + typeWidth + padding + 10);
        width = Math.max(320, Math.min(width || 320, maxWidth));
        th.style.width = width + "px";
        var cells = tbody.querySelectorAll(".search-document-cell");
        for (var j = 0; j < cells.length; j++) {
            cells[j].style.width = width + "px";
        }
    }

    var SearchRenderer = {
        /**
         * Оркестратор рендеринга результатов поиска.
         *
         * Последовательность операций (порядок сохранён идентично
         * монолитной версии до Фазы 7):
         *
         * +----+----------------------------------------------------+
         * | №  | Описание                                           |
         * +====+====================================================+
         * | 1  | Сохранить ``data.results`` в                       |
         * |    | ``SearchState.lastResults`` (для контекстного      |
         * |    | меню).                                             |
         * +----+----------------------------------------------------+
         * | 2  | ``renderSearchStatus`` — статус-бар и фильтры.     |
         * +----+----------------------------------------------------+
         * | 3  | Снять ``hidden`` с ``#search-results-container``.  |
         * +----+----------------------------------------------------+
         * | 4  | При ``data.total === 0`` — ``renderEmptyState()``  |
         * |    | и выход.                                           |
         * +----+----------------------------------------------------+
         * | 5  | Скрыть ``#search-no-results``, показать            |
         * |    | ``#search-results-wrapper``.                       |
         * +----+----------------------------------------------------+
         * | 6  | ``renderResultsTable`` — заполнение таблицы.       |
         * +----+----------------------------------------------------+
         * | 7  | ``renderPaginationControls`` — пагинация.          |
         * +----+----------------------------------------------------+
         *
         * @param {Object} data — ответ API: ``{query, total, results}``.
         * @param {string} actualQuery — фактически использованный
         *   запрос.
         * @param {Object} appliedFilters — фактически применённые
         *   фильтры.
         */
        renderResults: function (data, actualQuery, appliedFilters) {
            // 1. Сохранить результаты для последующей обработки
            // правого клика (формирование termsByPage из готовых
            // terms, подготовленных сервером).
            SearchState.lastResults = data.results || [];
            SearchState.lastTotal = data.total || 0;
            if (data.next_cursor) {
                SearchState.cursors[SearchState.currentPage + 1] = data.next_cursor;
            } else {
                delete SearchState.cursors[SearchState.currentPage + 1];
            }

            if (SearchState.currentPage === 1 &&
                data.total > 0 &&
                actualQuery.trim() &&
                window.DDSQueryHistory) {
                var latestInput = document.getElementById("search-latest-only");
                window.DDSQueryHistory.record({
                    query: actualQuery,
                    filters: appliedFilters,
                    latest_only: Boolean(latestInput && latestInput.checked),
                    total: data.total
                });
            }

            // 2. Обновляем статус-бар и визуализацию фильтров.
            renderSearchStatus(data, actualQuery, appliedFilters);

            // 3. Показать контейнер результатов.
            var container = document.getElementById(
                "search-results-container"
            );
            if (!container) return;
            container.classList.remove("hidden");

            // 4. Пустое состояние — отдельная ветка с early return.
            if (data.total === 0) {
                renderEmptyState();
                return;
            }

            // 5. Непустое состояние: скрыть сообщение, показать
            // контейнер таблицы.
            var noResults = document.getElementById("search-no-results");
            var wrapper = document.getElementById("search-results-wrapper");
            var emptyState = document.getElementById("search-empty-state");
            if (noResults) noResults.classList.add("hidden");
            if (emptyState) emptyState.classList.add("hidden");
            if (wrapper) wrapper.classList.remove("hidden");

            // 6. Заполнить таблицу результатов.
            renderResultsTable(data.results, actualQuery === "");

            // 6a. Auto sizing must use the first real row height, not
            // the empty-table fallback. Re-run page 1 once if it grew.
            var measuredSize = computeResultsPageSize();
            if (!pageSizeOverride && SearchState.currentPage === 1 &&
                measuredSize > SearchState.resultsPerPage &&
                !SearchState.autoReflowPending) {
                SearchState.autoReflowPending = true;
                SearchState.resultsPerPage = measuredSize;
                SearchRequestState.pageSize = measuredSize;
                performSearch(actualQuery, 1);
                return;
            }
            SearchState.autoReflowPending = false;

            // 7. Отрисовать пагинацию и подогнать число строк под экран.
            renderPaginationControls(data.total, SearchState.currentPage);
        },

        /**
         * Заполняет тело таблицы сгруппированными по документам строками.
         *
         * Использование ``<template>`` (Фаза 7, ADR-007):
         *   Строки строятся через ``docRowTmpl.content.cloneNode(true)``.
         *   Шаблон ``tmpl-search-doc-row`` оборачивает ``<tr>`` в
         *   ``<table><tbody>``, чтобы парсер HTML5 корректно распознал
         *   table-элемент в контексте ``<template>``; из полученного
         *   fragment'а извлекается **только** ``<tr>`` через
         *   ``querySelector("tr.search-doc-row")``. Обёртка
         *   ``<table><tbody>`` не попадает в целевой ``<tbody>``.
         *
         *   Текст заполняется через ``textContent`` (автоматическое
         *   экранирование). Сниппеты заполняются через ``innerHTML``
         *   с ``escapeAndHighlight`` (безопасная разметка с ``<b>``).
         *
         *   Если шаблоны не найдены (рассинхронизация HTML и JS),
         *   выводится предупреждение в консоль, функция
         *   завершается без изменений в DOM.
         *
         * @param {Array} results — массив документов.
         * @param {boolean} isQueryEmpty — признак пустого запроса.
         */
        renderTable: function (results, isQueryEmpty) {
            var tbody = document.getElementById("search-results-body");
            if (!tbody) return;
            tbody.innerHTML = "";
            SearchState.pendingChildren.clear();

            // Получить шаблоны строк. При отсутствии — early return
            // (защита от рассинхронизации main.html и search.js).
            var docRowTmpl = document.getElementById("tmpl-search-doc-row");
            var pageRowTmpl = document.getElementById("tmpl-search-page-row");
            if (!docRowTmpl || !pageRowTmpl) {
                console.warn(
                    "Шаблоны tmpl-search-doc-row / tmpl-search-page-row " +
                    "не найдены в DOM. Таблица результатов не построена."
                );
                return;
            }

            for (var i = 0; i < results.length; i++) {
                var result = results[i];
                var filePath = result.file_path || "";
                var fileName = filePath
                    ? DocumentUtils.getBaseName(filePath, true)
                    : (result.doc_id || "Без имени");

                // Страницы: сортировка по возрастанию (страховка, сервер
                // уже сортирует).
                var pages = (result.pages || []).slice().sort(function (a, b) {
                    return a.page_number - b.page_number;
                });

                if (pages.length === 0) {
                    // Это не должно происходить на сервере, но защищаемся.
                    console.warn("Документ без страниц в результатах поиска:", result);
                }

                var pagesTotal = Number(result.pages_total) || pages.length;
                var hasMultiplePages = pagesTotal > 1;
                var minSnippet = pages.length > 0 ? (pages[0].snippet || "") : "";
                // Номер страницы с наименьшим номером. Используется
                // для открытия вкладки свойств документа по правому
                // клику — согласовано со сниппетом, показанным в
                // столбце «Фрагмент».
                var minPageNumber = pages.length > 0 ? pages[0].page_number : 0;

                // Для пустого запроса документ не привязан к конкретной
                // странице: на сервере создаётся виртуальная страница
                // page_number=0. Пользователю показываем прочерк.
                // Иначе — количество страниц формата «N шт.».
                var pagesListText;
                if (isQueryEmpty) {
                    pagesListText = "—";
                } else {
                    pagesListText = pagesTotal + " шт.";
                }

                var sanitizedDocId = sanitizeId(result.doc_id);
                var childrenContainerId = "search-children-" + sanitizedDocId;

                // ---------- Родительская строка документа ----------
                // Клонируем шаблон. В шаблоне <tr> обёрнут в
                // <table><tbody> (см. main.html); извлекаем только
                // <tr>, обёртку не вставляем в целевой tbody.
                var wrapper = docRowTmpl.content.cloneNode(true);
                var tr = wrapper.querySelector("tr.search-doc-row");
                if (!tr) {
                    console.warn(
                        "Шаблон tmpl-search-doc-row не содержит " +
                        "<tr class='search-doc-row'>. Пропуск документа."
                    );
                    continue;
                }

                if (hasMultiplePages) {
                    // Класс для курсора-указателя и подсветки.
                    tr.classList.add("expandable");
                }
                tr.dataset.docId = result.doc_id;
                // data-expanded="false" и aria-expanded="false" уже
                // присутствуют в шаблоне.

                // Ячейка 1: имя документа (ссылка).
                // href="#" и class="search-result-link" — из шаблона.
                var link = tr.querySelector(".search-result-link");
                link.dataset.docId = result.doc_id;
                link.dataset.fileName = fileName;
                // Номер страницы для открытия вкладки свойств
                // по правому клику.
                link.dataset.pageNumber = String(minPageNumber);
                link.textContent = standardDisplayName(result, fileName);
                link.title = filePath || fileName || result.doc_id || "";
                setFileTypeBadge(tr, fileName);
                var dateEl = tr.querySelector(".search-result-date");
                if (dateEl) {
                    dateEl.textContent = DocumentUtils.formatDateOnly(
                        result.last_modified
                    );
                }

                // Кнопки скачивания: PDF всегда, native — только если
                // для документа нашлась редактируемая копия.
                var pdfButton = tr.querySelector('.file-action[data-download-kind="pdf"]');
                if (pdfButton) {
                    pdfButton.dataset.downloadDocId = result.doc_id;
                    pdfButton.dataset.downloadName = fileName;
                }
                var nativeButton = tr.querySelector(
                    '.file-action[data-download-kind="native"]'
                );
                if (nativeButton) {
                    nativeButton.dataset.downloadDocId = result.doc_id;
                    nativeButton.dataset.downloadName = result.native_file_name || "";
                    if (result.has_native) {
                        nativeButton.disabled = false;
                        nativeButton.title = "Скачать редактируемую копию" +
                            (result.native_file_name
                                ? ": " + result.native_file_name
                                : "");
                        nativeButton.setAttribute(
                            "aria-label",
                            "Скачать редактируемую копию"
                        );
                    }
                }

                // ObjectCode (строительный объект) — отдельный
                // столбец O слева от T/A/F.
                var objectCell = tr.querySelector(
                    ".search-object-cell .search-object-code"
                );
                if (objectCell) {
                    objectCell.textContent = result.building_object_code || "—";
                    objectCell.classList.toggle("is-empty", !result.building_object_code);
                    objectCell.parentElement.setAttribute(
                        "title",
                        result.building_object_code
                            ? "ObjectCode: " + result.building_object_code
                            : "ObjectCode не указан"
                    );
                }

                // Ячейки T/A/F: влияющие TQR, AS и полевой лист.
                [
                    ["tqr", result.has_tqr, "T"],
                    ["as", result.has_as, "A"],
                    ["fd", result.is_fd, "F"]
                ].forEach(function (flag) {
                    var cell = tr.querySelector(
                        '.search-flag-cell[data-flag="' + flag[0] + '"] .search-flag'
                    );
                    if (cell) {
                        cell.textContent = flag[1] ? flag[2] : "—";
                        cell.classList.toggle("is-empty", !flag[1]);
                        cell.parentElement.setAttribute(
                            "title",
                            flag[0].toUpperCase() + ": " + (flag[1] ? "да" : "нет")
                        );
                    }
                });

                // Ячейка 2: количество страниц (кнопка раскрытия,
                // если > 1). Кнопка в шаблоне изначально
                // style="display: none".
                var tdPages = tr.querySelector(".search-pages-cell");
                var expandBtn = tr.querySelector(".search-expand-btn");
                if (hasMultiplePages) {
                    // Показать кнопку и заполнить текст.
                    expandBtn.style.display = "";
                    expandBtn.setAttribute("aria-controls", childrenContainerId);
                    expandBtn.setAttribute(
                        "aria-label",
                        "Раскрыть страницы документа " + fileName
                    );
                    // aria-expanded="false" — из шаблона.
                    var pagesList = tr.querySelector(".search-pages-list");
                    pagesList.textContent = pagesListText;
                } else {
                    // Кнопка не нужна — удалить; заменить содержимое
                    // ячейки на простой текст.
                    expandBtn.remove();
                    tdPages.textContent = pagesListText;
                }

                // Ячейка 3: сниппет страницы с наименьшим номером.
                var snippetDiv = tr.querySelector(
                    ".search-snippet-cell .snippet"
                );
                if (isQueryEmpty) {
                    // Без текстового запроса вместо фрагмента
                    // показываем DocTitle из RB_DocCard.
                    snippetDiv.textContent = result.doc_title || "";
                } else if (minSnippet) {
                    snippetDiv.innerHTML = this.escapeAndHighlight(
                        minSnippet,
                        result.pages && result.pages[0] ? result.pages[0].terms : []
                    );
                }

                // Вставить готовую строку в тело таблицы.
                tbody.appendChild(tr);
                alignDateToFileName(tr);

                // ---------- Дочерняя строка-контейнер ----------
                // Контейнер <tr class="search-children-row"> создаётся
                // программно (не через <template>), так как его
                // <td colspan="3"> и id динамические.
                if (hasMultiplePages) {
                    var trChild = document.createElement("tr");
                    trChild.className = "search-children-row";
                    trChild.dataset.docId = result.doc_id;
                    trChild.dataset.expanded = "false";

                    var tdChild = document.createElement("td");
                    tdChild.colSpan = 7;
                    tdChild.className = "search-children-cell";

                    var childContainer = document.createElement("div");
                    childContainer.id = childrenContainerId;
                    childContainer.className = "search-children-container";

                    // Строки страниц строятся лениво при первом
                    // раскрытии: для свёрнутых результатов не
                    // создаём сотни DOM-узлов.
                    childContainer.dataset.built = "false";
                    SearchState.pendingChildren.set(result.doc_id, {
                        pages: pages,
                        pagesTotal: pagesTotal,
                        isQueryEmpty: isQueryEmpty
                    });

                    tdChild.appendChild(childContainer);
                    trChild.appendChild(tdChild);
                    tbody.appendChild(trChild);
                }
            }

            updateDocumentColumnWidth(results);
            this.bindResultLinks(tbody);
        },

        /**
         * Открывает вкладку документа для строки результата поиска.
         *
         * @param {HTMLElement} link — ссылка имени файла.
         */
        openResultTab: function (link) {
            var docId = link.dataset.docId;
            if (!docId) return;
            var fileName = link.dataset.fileName || docId;
            var pageNumber = parseInt(link.dataset.pageNumber, 10);
            if (isNaN(pageNumber) || pageNumber < 0) pageNumber = 0;

            function termsFromResult(result) {
                var termsByPage = {};
                if (result && result.pages) {
                    result.pages.forEach(function (page) {
                        if (page.terms && page.terms.length > 0) {
                            termsByPage[page.page_number] = page.terms.slice();
                        }
                    });
                }
                return termsByPage;
            }

            function open(termsByPage) {
                rememberDocument(docId, fileName);
                if (window.DDSApp &&
                        typeof window.DDSApp.openDocumentTab === "function") {
                    window.DDSApp.openDocumentTab(
                        docId, fileName, pageNumber,
                        { termsByPage: termsByPage, previewMode: "render" }
                    );
                }
            }

            var initialResult = null;
            for (var i = 0; i < SearchState.lastResults.length; i++) {
                if (SearchState.lastResults[i].doc_id === docId) {
                    initialResult = SearchState.lastResults[i];
                    break;
                }
            }
            var initialTerms = termsFromResult(initialResult);
            var pages = (initialResult && initialResult.pages) || [];
            var pagesTotal = Number(initialResult && initialResult.pages_total) || pages.length;

            // The first search response only contains the current/first
            // page. Fetch the complete page list before opening the tab:
            // otherwise filtered navigation sees one page and disables
            // previous/next.
            if (!initialResult || pagesTotal <= pages.length) {
                open(initialTerms);
                return;
            }
            SearchAPI.search(
                SearchState.currentQuery,
                SearchState.lastApiFilters || {},
                1,
                0,
                { doc_id: docId, page_limit: 0 }
            ).then(function (data) {
                var full = null;
                (data.results || []).forEach(function (item) {
                    if (item.doc_id === docId) full = item;
                });
                if (!full) {
                    open(initialTerms);
                    return;
                }
                initialResult.pages = full.pages || [];
                initialResult.pages_total = full.pages_total || initialResult.pages.length;
                open(termsFromResult(initialResult));
            }).catch(function () {
                // Keep the result usable if the detail request fails.
                open(initialTerms);
            });
        },

        /**
         * Привязывает делегированные обработчики к tbody.
         *
         * @param {HTMLElement} tbody — тело таблицы результатов.
         */
        bindResultLinks: function (tbody) {
            // ---------- click (левый клик) ----------
            if (tbody.dataset.listenerAttached !== "true") {
                tbody.dataset.listenerAttached = "true";

                tbody.addEventListener("click", function (e) {
                    // 1. Клик по иконке скачивания — скачивание
                    //    соответствующего формата.
                    var downloadBtn = e.target.closest(".file-action");
                    if (downloadBtn) {
                        e.preventDefault();
                        e.stopPropagation();
                        if (downloadBtn.disabled) return;
                        var progressContainer = downloadBtn.closest("td")
                            .querySelector(".download-progress");
                        SearchRenderer.downloadDocument(
                            downloadBtn.dataset.downloadDocId,
                            downloadBtn.dataset.downloadName,
                            downloadBtn,
                            progressContainer,
                            downloadBtn.dataset.downloadKind
                        );
                        return;
                    }

                    // 2. Клик по имени файла — открыть карточку.
                    var link = e.target.closest(".search-result-link");
                    if (link) {
                        e.preventDefault();
                        e.stopPropagation();
                        SearchRenderer.openResultTab(link);
                        return;
                    }

                    // 3. Клик по кнопке раскрытия — toggle.
                    var btn = e.target.closest(".search-expand-btn");
                    if (btn) {
                        e.preventDefault();
                        e.stopPropagation();
                        var btnDocRow = btn.closest("tr.search-doc-row");
                        if (btnDocRow) {
                            SearchRenderer.toggleDocumentGroup(btnDocRow);
                        }
                        return;
                    }

                    // 3. Клик в любом месте строки документа
                    //    (кроме ссылки и кнопки раскрытия) — toggle.
                    var docRow = e.target.closest("tr.search-doc-row");
                    if (docRow && docRow.classList.contains("expandable")) {
                        e.preventDefault();
                        e.stopPropagation();
                        SearchRenderer.toggleDocumentGroup(docRow);
                        return;
                    }
                });
            }

            // ---------- contextmenu (правый клик) ----------
            if (tbody.dataset.contextListenerAttached !== "true") {
                tbody.dataset.contextListenerAttached = "true";

                tbody.addEventListener("contextmenu", function (e) {
                    var link = e.target.closest(".search-result-link");
                    if (!link) return;

                    // Подавляем системное контекстное меню только
                    // над именем файла.
                    e.preventDefault();
                    e.stopPropagation();

                    if (!link.dataset.docId) return;

                    // Use the shared opener so the full page list is
                    // fetched before the tab is rendered.
                    SearchRenderer.openResultTab(link);
                });
            }
        },

        /**
         * Догружает все страницы документа при первом раскрытии.
         *
         * Первый ответ search API содержит только pages_total и
         * первый сниппет. Полный список страниц запрашивается
         * только для документа, который пользователь раскрыл.
         *
         * @param {HTMLTableRowElement} docRow — родительская строка.
         * @param {HTMLElement} container — контейнер страниц.
         * @param {Object} pending — запись pendingChildren.
         * @private
         */
        _loadDocumentPages: function (docRow, container, pending) {
            var self = this;
            var docId = docRow.dataset.docId;
            var queryAtStart = SearchState.currentQuery;
            var filtersAtStart = SearchState.lastApiFilters || {};
            container.dataset.built = "loading";
            container.textContent = "Загрузка страниц…";
            SearchAPI.search(
                SearchState.currentQuery,
                SearchState.lastApiFilters || {},
                1,
                0,
                { doc_id: docId, page_limit: 0 }
            )
                .then(function (data) {
                    if (SearchState.currentQuery !== queryAtStart ||
                            (SearchState.lastApiFilters || {}) !== filtersAtStart) {
                        return;
                    }
                    var full = null;
                    var rows = data.results || [];
                    for (var i = 0; i < rows.length; i++) {
                        if (rows[i].doc_id === docId) {
                            full = rows[i];
                            break;
                        }
                    }
                    if (!full) throw new Error("Документ не найден в результатах");
                    pending.pages = full.pages || [];
                    pending.pagesTotal = full.pages_total || pending.pages.length;
                    // Обновляем модель для последующего открытия вкладки
                    // (termsByPage должен включать все страницы).
                    for (var j = 0; j < SearchState.lastResults.length; j++) {
                        if (SearchState.lastResults[j].doc_id === docId) {
                            SearchState.lastResults[j].pages = pending.pages;
                            SearchState.lastResults[j].pages_total = pending.pagesTotal;
                            break;
                        }
                    }
                    container.innerHTML = "";
                    self.buildChildRows(container, pending);
                    container.style.maxHeight = "none";
                    container.classList.add("is-expanded");
                })
                .catch(function () {
                    container.textContent = "Не удалось загрузить страницы";
                    container.dataset.built = "error";
                });
        },

        /**
         * Строит дочерние строки страниц при первом раскрытии.
         *
         * @param {HTMLElement} container — контейнер страниц.
         * @param {Object} entry — ``{pages, isQueryEmpty}``.
         */
        buildChildRows: function (container, entry) {
            var pageRowTmpl = document.getElementById("tmpl-search-page-row");
            if (!pageRowTmpl) return;
            var pages = entry.pages || [];
            for (var i = 0; i < pages.length; i++) {
                var page = pages[i];
                var pageFragment = pageRowTmpl.content.cloneNode(true);
                var pageRow = pageFragment.querySelector(".search-page-row");
                pageRow.dataset.pageNumber = String(page.page_number);
                var pageNum = pageFragment.querySelector(".search-page-number");
                if (page.source === "dwg") {
                    pageNum.textContent = "DWG" +
                        (page.layout ? " · " + page.layout : "") +
                        (page.handle ? " · " + page.handle : "");
                } else {
                    pageNum.textContent = "Стр. " + (page.page_number + 1);
                }
                var pageSnippet = pageFragment.querySelector(".snippet");
                if (!entry.isQueryEmpty) {
                    pageSnippet.innerHTML = this.escapeAndHighlight(
                        page.snippet || "",
                        page.terms || []
                    );
                }
                container.appendChild(pageFragment);
            }
            container.dataset.built = "true";
        },

        /**
         * Переключает раскрытие/сворачивание группы страниц документа.
         *
         * @param {HTMLTableRowElement} docRow — родительская строка.
         */
        toggleDocumentGroup: function (docRow) {
            var docId = docRow.dataset.docId;
            var childRow = docRow.parentNode.querySelector(
                'tr.search-children-row[data-doc-id="' + docId + '"]'
            );
            if (!childRow) return;

            var container = childRow.querySelector(".search-children-container");
            if (!container) return;

            var isExpanded = docRow.dataset.expanded === "true";
            var next = !isExpanded;

            docRow.dataset.expanded = String(next);
            childRow.dataset.expanded = String(next);
            docRow.setAttribute("aria-expanded", String(next));

            if (next) {
                docRow.classList.add("active");
            } else {
                docRow.classList.remove("active");
            }

            var btn = docRow.querySelector(".search-expand-btn");
            if (btn) {
                btn.setAttribute("aria-expanded", String(next));
            }

            var snippetCell = docRow.querySelector(".search-snippet-cell");
            if (snippetCell) {
                if (next) {
                    snippetCell.setAttribute("aria-hidden", "true");
                } else {
                    snippetCell.removeAttribute("aria-hidden");
                }
            }

            if (next) {
                if (container.dataset.built !== "true" &&
                    container.dataset.built !== "loading") {
                    var pending = SearchState.pendingChildren.get(docId);
                    if (pending) {
                        if (pending.pagesTotal > pending.pages.length &&
                            !pending.isQueryEmpty) {
                            // Первый ответ содержал только первую страницу.
                            this._loadDocumentPages(docRow, container, pending);
                            return;
                        }
                        this.buildChildRows(container, pending);
                    }
                }
                // Раскрытие: maxHeight из scrollHeight, затем "none".
                container.style.maxHeight = container.scrollHeight + "px";
                void container.offsetHeight;

                var onExpandEnd = function (e) {
                    if (e.propertyName !== "max-height") return;
                    container.removeEventListener("transitionend", onExpandEnd);
                    if (docRow.dataset.expanded === "true") {
                        container.style.maxHeight = "none";
                    }
                };
                container.addEventListener("transitionend", onExpandEnd);

                container.classList.add("is-expanded");
            } else {
                if (
                    container.style.maxHeight === "none" ||
                    container.style.maxHeight === ""
                ) {
                    container.style.maxHeight =
                        container.scrollHeight + "px";
                    void container.offsetHeight;
                }

                var onCollapseEnd = function (e) {
                    if (e.propertyName !== "max-height") return;
                    container.removeEventListener("transitionend", onCollapseEnd);
                    if (docRow.dataset.expanded === "false") {
                        container.style.maxHeight = "";
                    }
                };
                container.addEventListener("transitionend", onCollapseEnd);

                container.classList.remove("is-expanded");
                container.style.maxHeight = "0";
            }
        },

        /**
         * Скачивает документ с отображением прогресса.
         *
         * @param {string} docId — идентификатор документа.
         * @param {string} fileName — имя файла (с расширением).
         * @param {HTMLElement} linkElement — ссылка, по которой кликнули.
         * @param {HTMLElement} progressContainer — контейнер полосы
         *   прогресса.
         */
        downloadDocument: function (
            docId, fileName, linkElement, progressContainer, downloadKind
        ) {
            linkElement.style.pointerEvents = "none";
            linkElement.style.opacity = "0.6";

            if (linkElement._downloadHideTimer) {
                clearTimeout(linkElement._downloadHideTimer);
                linkElement._downloadHideTimer = null;
            }
            if (linkElement._downloadRevokeTimer) {
                clearTimeout(linkElement._downloadRevokeTimer);
                linkElement._downloadRevokeTimer = null;
            }

            if (progressContainer) {
                progressContainer.style.display = "block";
                var bar = progressContainer.querySelector(".download-progress-bar");
                if (bar) {
                    bar.classList.remove("download-progress-bar--pending");
                    bar.style.width = "0%";
                }
            }

            var xhr = new XMLHttpRequest();
            var suffix = downloadKind === "native" ? "/native" : "/download";
            xhr.open(
                "GET",
                "/api/documents/" + encodeURIComponent(docId) + suffix,
                true
            );
            xhr.responseType = "blob";

            xhr.onprogress = function (event) {
                if (event.lengthComputable && progressContainer) {
                    var percent = (event.loaded / event.total) * 100;
                    var progressBar = progressContainer.querySelector(
                        ".download-progress-bar"
                    );
                    if (progressBar) {
                        progressBar.style.width = percent + "%";
                    }
                }
            };

            xhr.onload = function () {
                linkElement.style.pointerEvents = "";
                linkElement.style.opacity = "";

                if (xhr.status === 200) {
                    var blob = xhr.response;
                    var url = URL.createObjectURL(blob);
                    var a = document.createElement("a");
                    a.href = url;
                    a.download = fileName || "document.pdf";
                    document.body.appendChild(a);
                    a.click();
                    document.body.removeChild(a);

                    linkElement._downloadRevokeTimer = setTimeout(function () {
                        URL.revokeObjectURL(url);
                        linkElement._downloadRevokeTimer = null;
                    }, 60000);

                    var pendingBar = progressContainer
                        ? progressContainer.querySelector(
                            ".download-progress-bar"
                        )
                        : null;
                    if (pendingBar) {
                        pendingBar.classList.add(
                            "download-progress-bar--pending"
                        );
                    }

                    linkElement._downloadHideTimer = setTimeout(function () {
                        if (progressContainer) {
                            progressContainer.style.display = "none";
                            var hideBar = progressContainer.querySelector(
                                ".download-progress-bar"
                            );
                            if (hideBar) {
                                hideBar.classList.remove(
                                    "download-progress-bar--pending"
                                );
                                hideBar.style.width = "0%";
                            }
                        }
                        linkElement._downloadHideTimer = null;
                    }, 5000);
                } else {
                    if (progressContainer) {
                        progressContainer.style.display = "none";
                    }
                    SearchRenderer.showError("Ошибка при скачивании файла");
                }
            };

            xhr.onerror = function () {
                linkElement.style.pointerEvents = "";
                linkElement.style.opacity = "";
                if (linkElement._downloadHideTimer) {
                    clearTimeout(linkElement._downloadHideTimer);
                    linkElement._downloadHideTimer = null;
                }
                if (linkElement._downloadRevokeTimer) {
                    clearTimeout(linkElement._downloadRevokeTimer);
                    linkElement._downloadRevokeTimer = null;
                }
                if (progressContainer) {
                    progressContainer.style.display = "none";
                }
                SearchRenderer.showError("Ошибка сети при скачивании файла");
            };

            xhr.send();
        },

        /**
         * Рендерит элементы пагинации.
         *
         * @param {number} currentPage — текущая страница (1-based).
         * @param {number} totalPages — общее количество страниц.
         */
        renderPagination: function (currentPage, totalPages) {
            var container = document.getElementById("search-pagination");
            if (!container) return;
            if (totalPages <= 1 && !pageSizeOverride) {
                container.innerHTML = "";
                container.classList.add("hidden");
                return;
            }
            container.classList.remove("hidden");
            container.innerHTML = pagerMarkup(
                currentPage,
                totalPages,
                "search-page-jump",
                "search-page-size"
            );
            bindPageSizeInput("search-page-size");
            bindPager(container, currentPage, totalPages, "search-page-jump", function (page) {
                performSearch(SearchState.currentQuery, page, SearchState.cursors[page]);
            });
        },

        showLoading: function (preserveResults) {
            var loading = document.getElementById("search-loading");
            var error = document.getElementById("search-error");
            var noResults = document.getElementById("search-no-results");
            var resultsContainer = document.getElementById("search-results-container");
            var wrapper = document.getElementById("search-results-wrapper");
            var body = document.getElementById("search-results-body");
            var hasResults = Boolean(
                preserveResults && body && body.children.length > 0
            );
            if (loadingHideTimer) {
                window.clearTimeout(loadingHideTimer);
                loadingHideTimer = null;
            }
            if (resultsContainer) {
                // При первом поиске контейнер ещё скрыт: без этого
                // полоса загрузки/скелетон находятся в hidden-родителе
                // и анимация никогда не отрисовывается.
                resultsContainer.classList.remove("hidden");
            }
            if (loading) {
                loading.classList.remove("hidden");
                loadingShownAt = (window.performance && performance.now)
                    ? performance.now()
                    : Date.now();
            }
            if (error) error.classList.add("hidden");
            if (noResults) noResults.classList.add("hidden");
            if (wrapper) {
                wrapper.classList.toggle("hidden", !hasResults);
                wrapper.classList.toggle("is-stale", hasResults);
            }
        },

        hideLoading: function (force) {
            var loading = document.getElementById("search-loading");
            if (!loading) return;
            var now = (window.performance && performance.now)
                ? performance.now()
                : Date.now();
            var remaining = MIN_LOADING_VISIBLE_MS - (now - loadingShownAt);
            if (!force && loadingShownAt && remaining > 0) {
                if (loadingHideTimer) window.clearTimeout(loadingHideTimer);
                loadingHideTimer = window.setTimeout(function () {
                    loadingHideTimer = null;
                    loading.classList.add("hidden");
                    loadingShownAt = 0;
                }, remaining);
            } else {
                if (loadingHideTimer) {
                    window.clearTimeout(loadingHideTimer);
                    loadingHideTimer = null;
                }
                loading.classList.add("hidden");
                loadingShownAt = 0;
            }
            var wrapper = document.getElementById("search-results-wrapper");
            if (wrapper) wrapper.classList.remove("is-stale");
        },

        showError: function (message) {
            this.hideLoading();
            var error = document.getElementById("search-error");
            if (error) {
                error.textContent = message;
                error.classList.remove("hidden");
            }
        },

        showEmpty: function () {
            this.hideLoading();
            var noResults = document.getElementById("search-no-results");
            if (noResults) noResults.classList.remove("hidden");
        },

        /**
         * Экранирует HTML и заменяет нейтральные маркеры подсветки
         * на теги ``<b>``.
         *
         * Маркеры подсветки совпадений остаются частью сниппета
         * (сервер передаёт сниппет с ними), но клиент использует
         * их только для визуального выделения совпадений. Сами
         * термины подсветки приходят отдельно, в поле
         * ``pages[i].terms`` (см. ADR-006), и не извлекаются
         * из сниппета.
         *
         * @param {string} text — текст сниппета с маркерами.
         * @returns {string} — HTML-строка с тегами ``<b>`` вместо
         *   маркеров и экранированными спецсимволами.
         */
        escapeAndHighlight: function (text, terms) {
            if (!text) return "";
            var escaped = escapeHtml(text);
            var START_MARKER = "[[DDS_HIGHLIGHT_START]]";
            var END_MARKER = "[[DDS_HIGHLIGHT_END]]";
            var hadMarkers = escaped.indexOf(START_MARKER) !== -1;
            escaped = escaped.split(START_MARKER).join("<b>");
            escaped = escaped.split(END_MARKER).join("</b>");
            if (hadMarkers || !terms || !terms.length) return escaped;

            // Fallback for responses where the server supplied terms but
            // no marker (e.g. a plan term normalized differently from
            // the page). Keep this strictly text-safe.
            function escapedRegex(value) {
                return String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
            }
            var seen = {};
            terms.slice().sort(function (a, b) {
                return String(b).length - String(a).length;
            }).forEach(function (term) {
                var value = String(term || "").trim();
                if (value.length < 2 || seen[value]) return;
                seen[value] = true;
                var pattern = new RegExp(escapedRegex(escapeHtml(value)), "gi");
                escaped = escaped.replace(pattern, "<b>$&</b>");
            });
            return escaped;
        }
    };

    /* ==============================================================
       8. Контроллер поиска
       ============================================================== */

    /**
     * Выполняет поиск с учётом режимов и фильтра несоответствующих.
     *
     * @param {string} query — текст из основного поля поиска.
     * @param {number} page — номер страницы (1-based).
     */
    function performSearch(query, page, cursor) {
        query = query || "";
        page = page || 1;
        if (page === 1 && !cursor) {
            SearchState.cursors = {1: null};
        }
        var sortSelect = document.getElementById("search-sort");
        var latestCheckbox = document.getElementById("search-latest-only");
        SearchState.sortBy = sortSelect ? sortSelect.value : "relevance";
        SearchState.latestOnly = latestCheckbox ? latestCheckbox.checked : false;
        SearchState.hasSearched = true;
        var welcome = document.getElementById("search-welcome");
        if (welcome) welcome.hidden = true;
        SearchState.currentQuery = query;
        SearchState.resultsPerPage = effectiveResultsPageSize();
        SearchRequestState.pageSize = SearchState.resultsPerPage;
        SearchState.currentPage = page || 1;
        SearchState.requestId += 1;
        SearchRequestState.query = query;
        SearchRequestState.page = SearchState.currentPage;
        SearchRequestState.cursor = cursor || null;
        SearchRequestState.requestId = SearchState.requestId;
        var requestId = SearchState.requestId;
        SearchRequestState.sort = SearchState.sortBy;
        var previousResults = SearchState.lastResults.length > 0;
        if (SearchState.searchController) {
            SearchState.searchController.abort();
        }
        var searchController = typeof AbortController !== "undefined"
            ? new AbortController()
            : null;
        SearchState.searchController = searchController;
        SearchRenderer.showLoading(previousResults);

        var filterOnly = FilterCoordinator
            ? FilterCoordinator.isFilterOnlyMode()
            : false;
        var contentOnly = FilterCoordinator
            ? FilterCoordinator.isContentOnlyMode()
            : false;
        var nameOnly = FilterCoordinator && typeof FilterCoordinator.isNameSearchMode === "function"
            ? FilterCoordinator.isNameSearchMode()
            : false;
        var tagsOnly = FilterCoordinator && typeof FilterCoordinator.isTagsOnlyMode === "function"
            ? FilterCoordinator.isTagsOnlyMode()
            : false;

        if (tagsOnly && window.TagSearchModule) {
            if (SearchState.searchController) {
                SearchState.searchController.abort();
                SearchState.searchController = null;
            }
            SearchRenderer.hideLoading(true);
            window.TagSearchModule.performSearch(query, page || 1);
            return;
        }
        if (window.TagSearchModule) {
            window.TagSearchModule.hide();
        }

        // Фактический запрос. В режиме поиска по имени текстовый
        // запрос сохраняется, чтобы отфильтровать найденные файлы.
        var actualQuery = (filterOnly && !nameOnly) ? "" : query.trim();
        // Keyset-cursor поддерживается только для непустого FTS-запроса.
        // Для пустого запроса документы выбираются через OFFSET; иначе
        // вторая страница повторяет первую.
        var effectiveCursor = actualQuery ? cursor : null;
        SearchRequestState.cursor = effectiveCursor;
        // Получаем значения фильтров (с учётом режима contentOnly)
        var filterValues = FilterCoordinator
            ? FilterCoordinator.getFilterValues()
            : {
                file_name: null,
                object_code: null,
                discipline_code: null,
                document_type_code: null,
                unmatched_only: false,
                only_fd: false,
                only_as: false,
                only_tqr: false
            };

        // Формируем фактические фильтры для статус-бара и API
        var appliedFilters = contentOnly
            ? {
                file_name: null,
                object_code: null,
                discipline_code: null,
                document_type_code: null,
                unmatched_only: false,
                only_fd: filterValues.only_fd,
                only_as: filterValues.only_as,
                only_tqr: filterValues.only_tqr
            }
            : {
                file_name: filterValues.file_name,
                object_code: filterValues.object_code,
                discipline_code: filterValues.discipline_code,
                document_type_code: filterValues.document_type_code,
                unmatched_only: filterValues.unmatched_only,
                only_fd: filterValues.only_fd,
                only_as: filterValues.only_as,
                only_tqr: filterValues.only_tqr
            };

        appliedFilters.sort = SearchState.sortBy;
        appliedFilters.latest_only = SearchState.latestOnly;
        appliedFilters.tags_only = tagsOnly;
        SearchRequestState.filters = appliedFilters;
        var apiFilters = appliedFilters;
        SearchState.lastApiFilters = apiFilters;

        var offset = effectiveCursor
            ? 0
            : (SearchState.currentPage - 1) * SearchState.resultsPerPage;

        SearchAPI.search(
            actualQuery,
            apiFilters,
            SearchRequestState.pageSize,
            offset,
            {
                page_limit: 1,
                cursor: effectiveCursor || undefined,
                signal: searchController ? searchController.signal : undefined
            }
        )
            .then(function (data) {
                if (SearchState.searchController !== searchController) return;
                if (SearchState.requestId !== requestId) return;
                SearchRenderer.hideLoading();
                SearchRenderer.renderResults(
                    data,
                    actualQuery,
                    appliedFilters
                );
            })
            .catch(function (error) {
                if (error && error.name === "AbortError") return;
                if (SearchState.searchController !== searchController) return;
                SearchRenderer.showError(error.message);
                if (typeof window.DDSApp !== "undefined" &&
                    window.DDSApp.updateSearchStatus) {
                    window.DDSApp.updateSearchStatus(query, null, appliedFilters);
                }
            })
            .finally(function () {
                if (SearchState.searchController === searchController) {
                    SearchState.searchController = null;
                    SearchRenderer.hideLoading();
                }
            });
    }

    /* ==============================================================
       9. Инициализация и привязка обработчиков
       ============================================================== */

    function initSortControl() {
        var native = document.getElementById("search-sort");
        var trigger = document.getElementById("search-sort-trigger");
        var menu = document.getElementById("search-sort-menu");
        var label = document.getElementById("search-sort-label");
        if (!native || !trigger || !menu || !label) return;

        var options = menu.querySelectorAll("[data-value]");
        function selectedLabel(value) {
            for (var i = 0; i < options.length; i++) {
                if (options[i].dataset.value === value) {
                    return options[i].textContent;
                }
            }
            return "По релевантности";
        }
        function sync() {
            label.textContent = selectedLabel(native.value);
            for (var i = 0; i < options.length; i++) {
                options[i].setAttribute(
                    "aria-selected",
                    options[i].dataset.value === native.value ? "true" : "false"
                );
            }
        }
        function open() {
            menu.hidden = false;
            trigger.setAttribute("aria-expanded", "true");
        }
        function close() {
            menu.hidden = true;
            trigger.setAttribute("aria-expanded", "false");
        }
        function choose(value) {
            native.value = value;
            sync();
            close();
            native.dispatchEvent(new Event("change", { bubbles: true }));
            trigger.focus();
        }

        trigger.addEventListener("click", function (e) {
            e.preventDefault();
            if (menu.hidden) open(); else close();
        });
        for (var i = 0; i < options.length; i++) {
            options[i].addEventListener("click", function (e) {
                e.preventDefault();
                choose(this.dataset.value);
            });
        }
        trigger.addEventListener("keydown", function (e) {
            if (e.key === "Escape") { close(); return; }
            if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
            e.preventDefault();
            var index = -1;
            for (var j = 0; j < options.length; j++) {
                if (options[j].dataset.value === native.value) index = j;
            }
            index = e.key === "ArrowDown"
                ? (index + 1) % options.length
                : (index - 1 + options.length) % options.length;
            choose(options[index].dataset.value);
        });
        document.addEventListener("click", function (e) {
            if (!document.getElementById("search-sort-widget").contains(e.target)) {
                close();
            }
        });
        sync();
    }

    function initSearch() {
        initSortControl();
        var resizeTimer = null;
        window.addEventListener("resize", function () {
            window.clearTimeout(resizeTimer);
            resizeTimer = window.setTimeout(function () {
                var nextSize = effectiveResultsPageSize();
                if (nextSize === SearchState.resultsPerPage) return;
                SearchState.resultsPerPage = nextSize;
                SearchRequestState.pageSize = nextSize;
                if (window.TagSearchModule &&
                    typeof window.TagSearchModule.isActive === "function" &&
                    window.TagSearchModule.isActive()) {
                    return;
                }
                if (SearchState.hasSearched) {
                    performSearch(SearchState.currentQuery, 1);
                }
            }, 160);
        });
        var sortSelect = document.getElementById("search-sort");
        var latestCheckbox = document.getElementById("search-latest-only");
        function refreshSort() {
            if (SearchState.hasSearched) {
                performSearch(SearchState.currentQuery, 1);
            }
        }
        if (sortSelect) sortSelect.addEventListener("change", refreshSort);
        if (latestCheckbox) latestCheckbox.addEventListener("change", refreshSort);

        // ★ в строке поиска/чипов обрабатывается SearchPanel.
        if (window.SearchPanel) window.SearchPanel.render();

        var cancelSearch = document.getElementById("search-cancel");
        if (cancelSearch) {
            cancelSearch.addEventListener("click", function () {
                if (SearchState.searchController) {
                    SearchState.searchController.abort();
                    SearchState.searchController = null;
                }
                SearchRenderer.hideLoading();
            });
        }

        var searchForm = document.getElementById("search-form");
        if (searchForm) {
            searchForm.addEventListener("submit", function (e) {
                e.preventDefault();

                // Пасхалка: проверяем условия до запуска поиска.
                checkAirplaneEasterEgg();

                var searchInput = document.getElementById("search-input");
                var query = searchInput ? searchInput.value : "";
                // Разрешаем пустой запрос
                performSearch(query, 1);
            });
        }
    }

    /* ==============================================================
       10. Экспорт для внешних модулей
       ============================================================== */

    if (typeof window !== "undefined") {
        window.SearchModule = {
            performSearch: performSearch,
            getSavedSearches: getSavedSearches,
            saveCurrentSearch: saveCurrentSearch,
            deleteSavedSearch: deleteSavedSearch,
            applySavedSearch: applySavedSearch,
            clearSavedSearches: clearSavedSearches,
            isCurrentSearchSaved: isCurrentSearchSaved,
            hasCurrentSearchState: hasCurrentSearchState,
            getSaveState: getSaveState,
            savedLabel: _savedLabel
        };
    }

    /* ==============================================================
       11. Запуск инициализации
       ============================================================== */

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initSearch);
    } else {
        initSearch();
    }
})();
