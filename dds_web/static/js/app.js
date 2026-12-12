/**
 * Главный скрипт веб-приложения DDS.
 *
 * Управляет системой вкладок в центральной области интерфейса
 * (референс — Visual Studio Code), загрузкой и отображением
 * документов, а также координацией между компонентами.
 *
 * Рефакторинг статус-бара:
 *
 * +----------------------------------+----------------------------------+
 * | Изменение                        | Описание                         |
 * +==================================+==================================+
 * | Удалён элемент индекса           | Из статус-бара убран индикатор   |
 * |                                  | состояния индекса.               |
 * +----------------------------------+----------------------------------+
 * | Добавлены поля поиска            | В статус-бар добавлены элементы  |
 * |                                  | ``#statusbar-query``,             |
 * |                                  | ``#statusbar-filters`` и          |
 * |                                  | ``#statusbar-results-count``.     |
 * +----------------------------------+----------------------------------+
 * | Новая логика статуса сканирования| Статус сканирования формируется  |
 * |                                  | на основе состояния индекса.     |
 * +----------------------------------+----------------------------------+
 * | Управление сообщением о          | После завершения сканирования    |
 * | завершении                       | сообщение сбрасывается через     |
 * |                                  | таймер.                          |
 * +----------------------------------+----------------------------------+
 * | Инициализация UIStateManager     | Глобальное состояние приложения  |
 * | и SettingsModule                 | инициализируется в ``AppInit()``.|
 * +----------------------------------+----------------------------------+
 * | Централизованное управление SSE  | Функция ``startScanMonitoring``  |
 * |                                  | регистрирует обработчики один раз|
 * |                                  | и управляет подключением.        |
 * +----------------------------------+----------------------------------+
 * | Актуальный статус сканирования   | При инициализации статус-бара    |
 * |                                  | выполняется запрос                |
 * |                                  | ``GET /api/scan/status``.         |
 * +----------------------------------+----------------------------------+
 * | Автоматическая проверка индекса  | Если сканирование не активно,    |
 * | при запуске                      | вызывается принудительный         |
 * |                                  | пересчёт состояния индекса.      |
 * +----------------------------------+----------------------------------+
 * | Условная панель прокрутки        | Добавлена функция                |
 * |                                  | ``setupConditionalScrollbar``.    |
 * +----------------------------------+----------------------------------+
 * | Инициализация фильтров           | Добавлен вызов                    |
 * |                                  | ``FilterCoordinator.init()``.     |
 * +----------------------------------+----------------------------------+
 * | Индикация вторичного сканирования| Добавлены обработчики событий    |
 * |                                  | ``onSecondaryStarted``,           |
 * |                                  | ``onSecondaryProgress``,          |
 * |                                  | ``onSecondaryCompleted``.         |
 * +----------------------------------+----------------------------------+
 * | Расширенный статус поиска        | Функция ``updateSearchStatus``    |
 * |                                  | принимает информацию о фильтрах.  |
 * +----------------------------------+----------------------------------+
 * | Индикация активности             | При переключении вкладки          |
 * | Activity Bar                     | устанавливается класс ``active``  |
 * |                                  | на соответствующей иконке        |
 * |                                  | Activity Bar.                     |
 * +----------------------------------+----------------------------------+
 * | Плоские SVG-иконки вкладок       | Emoji ``📄`` заменён на          |
 * |                                  | инлайновый SVG документ. SVG      |
 * |                                  | помечен ``aria-hidden="true"``.   |
 * +----------------------------------+----------------------------------+
 * | API для управления иконкой поиска| Экспортированы методы            |
 * |                                  | ``setSearchIconActive(bool)`` и   |
 * |                                  | ``getSearchIconActive()`` для     |
 * |                                  | координации с ``settings.js``.    |
 * +----------------------------------+----------------------------------+
 * | Унификация управления иконкой    | Применение активного состояния   |
 * | поиска                           | иконки поиска централизовано     |
 * |                                  | в приватном методе                |
 * |                                  | ``TabManager._applySearchIconState``.|
 * |                                  | Публичный ``setSearchIconActive`` |
 * |                                  | делегирует в него.               |
 * +----------------------------------+----------------------------------+
 * | Защита от конфликта с панелью    | ``TabManager._updateActivityBarState``|
 * | настроек                         | пропускает обновление иконки      |
 * |                                  | поиска, если панель настроек     |
 * |                                  | открыта (``SettingsModule.isOpen()``).|
 * +----------------------------------+----------------------------------+
 * | Подпись счётчика результатов     | В ``updateSearchStatus`` подпись  |
 * |                                  | изменена с «Результатов: N» на   |
 * |                                  | «Документов: N», так как поиск   |
 * |                                  | возвращает одну запись на        |
 * |                                  | документ (серверная группировка).|
 * +----------------------------------+----------------------------------+
 * | Экспорт ``openDocumentTab``      | В ``window.DDSApp`` добавлен      |
 * |                                  | публичный метод                   |
 * |                                  | ``openDocumentTab(docId,          |
 * |                                  | fileName, pageNumber, options)``, |
 * |                                  | делегирующий в                    |
 * |                                  | ``TabManager.openDocumentTab``.   |
 * |                                  | Используется из ``search.js``     |
 * |                                  | при правом клике по имени файла  |
 * |                                  | в результатах поиска для         |
 * |                                  | открытия вкладки свойств         |
 * |                                  | документа.                        |
 * +----------------------------------+----------------------------------+
 *
 * Расширение для предпросмотра документа (Фаза 4):
 *
 * +----------------------------------+----------------------------------+
 * | Изменение                        | Описание                         |
 * +==================================+==================================+
 * | Расширение ``AppState``          | В записи ``openDocuments``       |
 * |                                  | добавлены поля ``options``,      |
 * |                                  | ``renderer``, ``viewMode``,      |
 * |                                  | ``navAllPages`` и ``pageCount``. |
 * |                                  | Поле ``_seq`` (защита от race)   |
 * |                                  | было добавлено в Фазе 4 и        |
 * |                                  | удалено в Фазе 7 (ADR-007) при   |
 * |                                  | переходе на ``AbortController``. |
 * +----------------------------------+----------------------------------+
 * | Фасад ``window.DDSApp``          | Добавлены методы                  |
 * |                                  | ``getDocumentRecord``,            |
 * |                                  | ``updateDocumentRecord``,         |
 * |                                  | ``getActiveDocumentRecord`` и     |
 * |                                  | ``ensureRenderer``.               |
 * |                                  | Обеспечивают доступ к per-tab    |
 * |                                  | состоянию из ``document.js``     |
 * |                                  | без прямого доступа к ``AppState``|
 * |                                  | (IIFE-скоуп).                    |
 * +----------------------------------+----------------------------------+
 * | Создание ``PageRenderer``        | В ``openDocumentTab`` создаётся  |
 * |                                  | ``createPageRenderer(docId)`` —  |
 * |                                  | изолированный per-tab объект     |
 * |                                  | с собственным ``_blobUrl``,      |
 * |                                  | ``_zoom`` и флагом fit-width.    |
 * +----------------------------------+----------------------------------+
 * | Переключатель режима             | В panel вставляется контейнер    |
 * |                                  | ``doc-view-switch-{docId}``;      |
 * |                                  | ``ViewModeManager.installSwitcher``|
 * |                                  | создаёт кнопки «Рендер» /        |
 * |                                  | «Текст».                          |
 * +----------------------------------+----------------------------------+
 * | Чекбокс «Ротация координат»      | В panel добавлен блок            |
 * |                                  | ``.doc-render-controls`` с        |
 * |                                  | чекбоксом                         |
 * |                                  | ``doc-transform-{docId}`` между   |
 * |                                  | ``doc-view-switch`` и             |
 * |                                  | ``doc-meta``. Чекбокс изначально  |
 * |                                  | ``disabled`` и устанавливается    |
 * |                                  | по результату авто-диагностики    |
 * |                                  | сервера (см. ``document.js``).    |
 * +----------------------------------+----------------------------------+
 * | Унификация чекбокс-метки         | Класс ``.doc-nav-filter``         |
 * |                                  | переименован в                    |
 * |                                  | ``.doc-checkbox-label`` (общий    |
 * |                                  | для навигации и трансформации).   |
 * |                                  | Состояние ``is-disabled``         |
 * |                                  | сохраняется как модификатор.      |
 * +----------------------------------+----------------------------------+
 * | Панель навигации и чекбокс       | В panel добавлен контейнер       |
 * | «Навигация по всем страницам»    | ``.doc-nav-controls`` с          |
 * |                                  | пагинацией слева и чекбоксом     |
 * |                                  | справа. При снятом чекбоксе      |
 * |                                  | навигация идёт только по         |
 * |                                  | страницам с совпадениями         |
 * |                                  | (``options.termsByPage``).       |
 * |                                  | Чекбокс disabled, если у         |
 * |                                  | документа нет совпадений         |
 * |                                  | (открыт без ``termsByPage``).    |
 * +----------------------------------+----------------------------------+
 * | Обработчик ``Ctrl+0``            | В ``AppInit`` регистрируется     |
 * |                                  | единственный обработчик          |
 * |                                  | ``keydown`` для сброса zoom      |
 * |                                  | активной вкладки документа       |
 * |                                  | через ``renderer.resetZoom()``.  |
 * +----------------------------------+----------------------------------+
 * | ``closeDocumentTab`` с cleanup   | При закрытии вкладки вызывается  |
 * |                                  | ``renderer.cleanup()`` для       |
 * |                                  | освобождения blob URL и          |
 * |                                  | pan-обработчиков.                |
 * +----------------------------------+----------------------------------+
 *
 * Инкапсуляция публичного API предпросмотра (скорректированный план):
 *
 * +----------------------------------+----------------------------------+
 * | Изменение                        | Описание                         |
 * +==================================+==================================+
 * | ``refreshHighlights`` вместо     | Обработчик чекбокса «Ротация     |
 * | ``_fetchAndApplyHighlights``     | координат» вызывает публичный    |
 * |                                  | ``renderer.refreshHighlights(    |
 * |                                  | page, terms)`` вместо приватного |
 * |                                  | ``_fetchAndApplyHighlights``.    |
 * +----------------------------------+----------------------------------+
 *
 * Cache-busting тем (Фаза 7, ADR-007):
 *
 * +----------------------------------+----------------------------------+
 * | Изменение                        | Описание                         |
 * +==================================+==================================+
 * | Чтение ``build_hash``            | В ``AppInit`` из                 |
 * |                                  | ``#main-init-data.dataset.buildHash``|
 * |                                  | читается строка build_hash.      |
 * +----------------------------------+----------------------------------+
 * | Экспорт ``window.DDSApp.buildHash``| Публичное поле обновляется     |
 * |                                  | в ``AppInit`` после чтения.      |
 * +----------------------------------+----------------------------------+
 * | Использование в ``ThemeManager``  | ``applyTheme`` добавляет        |
 * |                                  | ``?v=<buildHash>`` к href темы.  |
 * +----------------------------------+----------------------------------+
 *
 * ``AbortController`` для отмены fetch (Фаза 7, ADR-007):
 *
 * +----------------------------------+----------------------------------+
 * | Изменение                        | Описание                         |
 * +==================================+==================================+
 * | Поле ``_abortController``        | Добавлено в каждую запись        |
 * | в записи вкладки                 | ``AppState.openDocuments``.      |
 * |                                  | Один контроллер на вкладку.      |
 * +----------------------------------+----------------------------------+
 * | ``getAbortController(docId)``    | Возвращает существующий          |
 * |                                  | контроллер или создаёт новый,    |
 * |                                  | если запись не имела его.        |
 * +----------------------------------+----------------------------------+
 * | ``resetAbortController(docId)``  | Прерывает все pending fetch      |
 * |                                  | вкладки, создаёт свежий          |
 * |                                  | контроллер, возвращает его.      |
 * |                                  | Вызывается в ``loadDocument``    |
 * |                                  | при смене страницы/режима.       |
 * +----------------------------------+----------------------------------+
 * | ``abort()`` при закрытии         | В ``closeDocumentTab`` перед     |
 * | вкладки                          | ``renderer.cleanup()``           |
 * |                                  | вызывается ``abort()`` —         |
 * |                                  | устаревшие fetch прерываются.    |
 * +----------------------------------+----------------------------------+
 *
 * Удаление ``_seq`` (Фаза 7, ADR-007, шаг 4b):
 *
 *   До Фазы 7 защита от race condition обеспечивалась счётчиком
 *   ``_seq`` (инкрементировался при каждой загрузке, все async-ответы
 *   проверяли актуальность). В Фазе 7 (шаг 4a) ``AbortController``
 *   добавлен **параллельно** с ``_seq``: pending fetch прерываются
 *   через ``resetAbortController`` при смене страницы/режима.
 *
 *   На шаге 4b (текущий) ``_seq`` **полностью удалён** из ``app.js``
 *   и ``document.js``: удалены методы ``incrementLoadSeq`` /
 *   ``getLoadSeq`` и поле ``_seq`` из записи вкладки; все
 *   ``_seq``-проверки в ``document.js`` заменены на ``signal.aborted``.
 *
 *   Дополнительная защита для случая ``refreshHighlights``
 *   (пересчёт подсветки без передачи ``signal``) — проверка
 *   ``rec.page !== pageNumber`` в ``document.js``.
 *
 * Примечание:
 * Инициализация темы оформления выполняется на более раннем этапе
 * (в ``base.html`` через inline-скрипт), поэтому в ``AppInit()``
 * этот шаг отсутствует.
 *
 * Архитектура модуля:
 *
 * +----------------------------------+----------------------------------+
 * | Компонент                        | Ответственность                  |
 * +==================================+==================================+
 * | ``AppState``                     | Глобальное состояние приложения. |
 * +----------------------------------+----------------------------------+
 * | ``TabManager``                   | Управление вкладками и активным  |
 * |                                  | состоянием иконок Activity Bar.  |
 * +----------------------------------+----------------------------------+
 * | ``updateScanStatusHint``         | Формирует текст статуса          |
 * |                                  | сканирования.                    |
 * +----------------------------------+----------------------------------+
 * | ``updateSearchStatus``           | Обновляет информацию о поиске.   |
 * +----------------------------------+----------------------------------+
 * | ``startScanMonitoring``          | Запускает мониторинг SSE.        |
 * +----------------------------------+----------------------------------+
 * | ``initStatusBar``                | Инициализация статус-бара.       |
 * +----------------------------------+----------------------------------+
 * | ``setupConditionalScrollbar``    | Управление видимостью полосы     |
 * |                                  | прокрутки.                       |
 * +----------------------------------+----------------------------------+
 * | ``setSearchIconActive``          | Публичный API для управления     |
 * | ``getSearchIconActive``          | активным состоянием иконки поиска|
 * |                                  | (используется ``settings.js``).  |
 * +----------------------------------+----------------------------------+
 * | ``openDocumentTab``              | Публичный API для открытия       |
 * |                                  | вкладки свойств документа        |
 * |                                  | (используется ``search.js``).    |
 * +----------------------------------+----------------------------------+
 * | ``getDocumentRecord``            | Публичный API для доступа к      |
 * | ``updateDocumentRecord``         | per-tab состоянию из             |
 * | ``getActiveDocumentRecord``      | ``document.js`` (фасад над       |
 * | ``ensureRenderer``               | ``AppState``).                   |
 * | ``getAbortController``           |                                  |
 * | ``resetAbortController``         |                                  |
 * +----------------------------------+----------------------------------+
 * | ``AppInit``                      | Инициализация приложения.        |
 * +----------------------------------+----------------------------------+
 *
 * Принципы:
 * - Модуль не содержит бизнес-логики — только отображение
 *   и координация.
 * - Данные загружаются через REST API.
 * - Интеграция с ``UIStateManager``, ``SSEModule``,
 *   ``FilterCoordinator``, ``SettingsModule``, ``ThemeManager``
 *   (косвенно).
 * - Публичный API ``window.DDSApp`` служит фасадом для внешних
 *   модулей; внутренние детали (``TabManager``, ``AppState``)
 *   не экспортируются напрямую.
 * - Per-tab состояние (renderer, blob URL, zoom, viewMode, options,
 *   navAllPages, pageCount, ``AbortController``) хранится в записях
 *   ``AppState.openDocuments``; доступ из других модулей — только
 *   через фасад ``window.DDSApp``.
 * - ``AbortController`` — единственный механизм отмены pending
 *   fetch (Фаза 7, ADR-007, шаг 4b).
 *
 * Зависимости:
 * - ``ui_state_manager.js``, ``sse.js``, ``document.js``,
 *   ``filter_coordinator.js``, ``search.js``, ``settings.js``,
 *   ``theme_manager.js``.
 * - ``main.html`` — DOM-структура.
 *
 * Порядок загрузки скриптов в ``main.html`` (важно для фасада):
 * ``document.js`` подключается **до** ``app.js``, поэтому
 * ``window.createPageRenderer`` и ``window.ViewModeManager``
 * доступны на момент инициализации ``TabManager``.
 */
(function () {
    "use strict";

    /* ==============================================================
       1. Константы
       ============================================================== */

    var MAX_OPEN_TABS = 10;

    /**
     * Короткий идентификатор сборки для cache-busting статических
     * ресурсов (Фаза 7, ADR-007).
     *
     * Инициализируется в :func:`AppInit` из атрибута
     * ``data-build-hash`` элемента ``#main-init-data``
     * (передаётся из ``main.html``, где доступен через
     * ``templates.env.globals``).
     *
     * Используется ``ThemeManager.applyTheme`` для добавления
     * query-параметра ``?v=<buildHash>`` к ``href`` активной
     * темы. Это устраняет использование устаревшей версии CSS
     * из браузерного кеша после пересборки.
     *
     * Начальное значение — пустая строка. После ``AppInit``
     * содержит либо hash (``"dev"`` в не-git окружении, либо
     * короткий git-хеш), либо пустую строку, если атрибут
     * отсутствует.
     *
     * @type {string}
     */
    var _buildHash = "";

    /* ==============================================================
       2. Импорт внешних модулей
       ============================================================== */

    var DocumentLoader = window.DocumentLoader;
    var DocumentUtils = window.DocumentUtils;
    var escapeHtml = DocumentUtils.escapeHtml;
    var FilterCoordinator = window.FilterCoordinator;

    /* ==============================================================
       3. Состояние приложения
       ============================================================== */

    /**
     * Глобальное состояние приложения.
     *
     * Хранит активную вкладку и список открытых документов.
     * Каждая запись в ``openDocuments`` — отдельный документ
     * со своим per-tab состоянием:
     *
     * - ``docId`` — идентификатор документа.
     * - ``fileName`` — отображаемое имя файла.
     * - ``page`` — текущая страница (0-based).
     * - ``options`` — настройки вкладки, включая карту терминов
     *   для подсветки ``termsByPage`` (или ``null``).
     * - ``renderer`` — объект ``PageRenderer``, созданный через
     *   ``createPageRenderer(docId)``. Хранит ``_blobUrl``,
     *   ``_zoom``, флаг fit-width и др.
     * - ``viewMode`` — текущий режим: ``"render"`` или ``"text"``.
     * - ``_abortController`` — ``AbortController`` вкладки
     *   (Фаза 7, ADR-007). Прерывает pending fetch при смене
     *   страницы/режима/закрытии вкладки. Единственный механизм
     *   отмены pending fetch (шаг 4b: ``_seq`` удалён).
     * - ``navAllPages`` — режим навигации: ``true`` = все
     *   страницы; ``false`` = только страницы с совпадениями.
     * - ``pageCount`` — общее количество страниц документа.
     *   Заполняется в ``DocumentLoader.loadDocument`` после
     *   получения метаданных; используется
     *   ``DocumentLoader.refreshNavigation`` для перерисовки
     *   пагинации без повторного запроса метаданных.
     */
    var AppState = {
        activeTabId: "search",
        openDocuments: [],
        fullscreenDocId: null,
        backgroundCardDocId: null,
        fullscreenSession: null
    };

    /* ==============================================================
       4. Управление вкладками
       ============================================================== */

    var _docBaseName = window.DocumentCard.baseName;
    var _downloadFile = window.DocumentCard.downloadFile;

    function _syncReadingControl(docId) {
        var rec = window.DDSApp && window.DDSApp.getDocumentRecord
            ? window.DDSApp.getDocumentRecord(docId) : null;
        var button = document.getElementById("doc-reading-mode-" + docId);
        if (!button) return;
        var active = !!(rec && rec.readingMode);
        window.DdsControlState.setPressed(button, active, {
            onTitle: "Режим чтения включён: колесо прокручивает, Ctrl+колесо зумит",
            offTitle: "Режим чтения выключен: колесо зумит, перетаскивание панорамирует",
            onLabel: "Режим чтения: включён",
            offLabel: "Режим чтения: выключен",
        });
    }

    function _toggleIcons(onPath, offPath) {
        return '<span class="doc-toggle__icon doc-toggle__icon--on">' +
            '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + onPath +
            '"></path></svg></span>' +
            '<span class="doc-toggle__icon doc-toggle__icon--off">' +
            '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + offPath +
            '"></path></svg></span>';
    }

    var TabManager = {
        /**
         * Переключает активную вкладку и обновляет состояние
         * иконок Activity Bar.
         *
         * @param {string} tabId — идентификатор вкладки.
         */
        switchTab: function (tabId) {
            var tabs = document.querySelectorAll(".tab");
            for (var i = 0; i < tabs.length; i++) {
                tabs[i].classList.remove("active");
            }
            var panels = document.querySelectorAll(".tab-panel");
            for (var j = 0; j < panels.length; j++) {
                panels[j].style.display = "none";
            }
            var targetTab = this.getTabElement(tabId);
            if (targetTab) {
                targetTab.classList.add("active");
                targetTab.setAttribute("aria-selected", "true");
                targetTab.setAttribute("tabindex", "0");
            }
            for (var k = 0; k < tabs.length; k++) {
                if (tabs[k] !== targetTab) {
                    tabs[k].setAttribute("aria-selected", "false");
                    tabs[k].setAttribute("tabindex", "-1");
                }
            }
            var targetPanel = this.getPanelElement(tabId);
            if (targetPanel) {
                targetPanel.style.display = "block";
                targetPanel.classList.add("active");
            }
            AppState.activeTabId = tabId;
            if (document.body) {
                document.body.classList.toggle(
                    "search-panel-active", tabId === "search"
                );
            }
        },

        /**
         * Открывает вкладку документа.
         *
         * Если вкладка уже открыта — обновляет ``options`` и ``page``
         * в записи ``AppState.openDocuments``, синхронизирует
         * состояние чекбокса «Навигация по всем страницам» и
         * переключается на неё. Иначе создаёт новую вкладку и панель,
         * добавляет их в DOM, создаёт ``PageRenderer`` через
         * ``createPageRenderer``, устанавливает переключатель
         * режимов, чекбокс «Ротация координат» и чекбокс навигации,
         * запускает загрузку через ``DocumentLoader.loadDocument``.
         *
         * При превышении лимита ``MAX_OPEN_TABS`` закрывает
         * самую старую вкладку документа.
         *
         * Проверка `hasMatches`:
         * `hasMatches` вычисляется один раз в начале метода
         * по входному `options`. В ветке `existingTab` оно
         * пересчитывается по актуальным `newOptions`
         * (могут отличаться от входных, если `options`
         * не передан и используются сохранённые опции вкладки).
         *
         * Метод экспортируется через ``window.DDSApp.openDocumentTab``
         * и вызывается из ``search.js`` при правом клике по имени
         * файла в результатах поиска. Также может вызываться из
         * других модулей через публичный API.
         *
         * @param {string} docId — идентификатор документа.
         * @param {string} fileName — отображаемое имя файла.
         * @param {number} pageNumber — номер страницы (0-based),
         *   с которой начинается просмотр.
         * @param {Object} [options] — дополнительные параметры:
         *   - ``termsByPage`` — карта «номер страницы → термины»
         *     для подсветки на рендере. Формируется в ``search.js``
         *     из сниппетов FTS5.
         */
        downloadFile: _downloadFile,
        openDocumentTab: function (docId, fileName, pageNumber, options) {
            // Инженеру нужно видеть имя файла, а не технический id
            // и не полный путь в заголовке вкладки/карточки.
            fileName = _docBaseName(fileName) || fileName || docId;
            var tabId = "doc-" + docId;
            var existingTab = this.getTabElement(tabId);
            var wasOpen = !!existingTab;
            this._closeTransientFullscreenTab(docId);
            if (existingTab) {
                // Обновление существующей вкладки.
                var rec = window.DDSApp.getDocumentRecord(docId);
                var newOptions = options || (rec ? rec.options : null);

                // Пересчёт hasMatches для новых options.
                var hasMatchesExisting = !!(newOptions
                    && newOptions.termsByPage
                    && Object.keys(newOptions.termsByPage).length > 0);

                var updates = {
                    page: pageNumber,
                    options: newOptions,
                };
                if (newOptions && (newOptions.previewMode === "render" ||
                    newOptions.previewMode === "text" ||
                    newOptions.previewMode === "dwg")) {
                    updates.viewMode = newOptions.previewMode;
                }

                // A search result must start in filtered mode even for
                // an already-open tab. Without matches, fall back to all
                // pages so navigation is never empty.
                if (hasMatchesExisting) {
                    updates.navAllPages = false;
                } else {
                    updates.navAllPages = true;
                }

                window.DDSApp.updateDocumentRecord(docId, updates);

                // Синхронизация UI чекбокса с новым состоянием.
                var navAllCheckbox = document.getElementById("doc-nav-all-" + docId);
                if (navAllCheckbox) {
                    var label = navAllCheckbox.closest(".doc-checkbox-label");
                    if (!hasMatchesExisting) {
                        navAllCheckbox.disabled = true;
                        window.DdsControlState.setChecked(
                            navAllCheckbox, true, {
                                onTitle: "Навигация по всем страницам: включена",
                                offTitle: "Навигация по всем страницам: выключена",
                            });
                        if (label) label.classList.add("is-disabled");
                    } else {
                        navAllCheckbox.disabled = false;
                        window.DdsControlState.setChecked(
                            navAllCheckbox, rec.navAllPages === true, {
                                onTitle: "Навигация по всем страницам: включена",
                                offTitle: "Навигация по всем страницам: выключена",
                            });
                        if (label) label.classList.remove("is-disabled");
                    }
                }

                this._bindFullscreenControls(docId);
                this.switchTab(tabId);
                var renderer = window.DDSApp.ensureRenderer(docId);
                DocumentLoader.loadDocument(
                    docId, fileName, pageNumber, newOptions, renderer
                );
                this._trackFullscreenTab(docId, wasOpen);
                if (AppState.fullscreenDocId !== null) {
                    this.enterFullscreen(docId);
                }
                return;
            }

            if (AppState.openDocuments.length >= MAX_OPEN_TABS) {
                var oldestDoc = AppState.openDocuments[0];
                var oldestTabId = "doc-" + oldestDoc.docId;
                this.closeDocumentTab(oldestTabId);
            }

            // Вычисляем hasMatches один раз для разметки и записи.
            var hasMatches = !!(options
                && options.termsByPage
                && Object.keys(options.termsByPage).length > 0);

            var tab = document.createElement("div");
            tab.className = "tab";
            tab.dataset.tabId = tabId;
            tab.setAttribute("role", "tab");
            tab.setAttribute("tabindex", "0");
            tab.setAttribute("aria-selected", "false");
            // Плоская SVG-иконка документа (стиль Feather/VSCode).
            // SVG помечен aria-hidden="true" — вкладка озвучивается по тексту.
            tab.innerHTML =
                '<span class="tab__icon">' +
                '  <svg xmlns="http://www.w3.org/2000/svg" ' +
                '       viewBox="0 0 24 24" ' +
                '       class="icon icon--xs" ' +
                '       aria-hidden="true">' +
                '    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>' +
                '    <polyline points="14 2 14 8 20 8"></polyline>' +
                '  </svg>' +
                '</span>' +
                '<span class="tab__label">' + escapeHtml(fileName) + "</span>" +
                '<span class="tab__close" role="button" tabindex="0" ' +
                'aria-label="Закрыть вкладку" data-close-tab="' + tabId + '">✕</span>';

            var tabBar = document.querySelector(".tab-bar");
            if (tabBar) {
                tabBar.appendChild(tab);
            }

            // Разметка panel: view-switch, чекбокс «Ротация координат»,
            // метаданные, панель навигации с чекбоксом «Навигация по
            // всем страницам», контейнер содержимого страницы.
            //
            // Чекбокс «Ротация координат» создаётся в состоянии
            // disabled (авто-диагностика ещё не выполнялась). После
            // первого запроса подсветки чекбокс будет активирован и
            // установлен по фактическому флагу трансформации
            // (см. ``document.js::_syncTransformCheckbox``).
            //
            // Чекбокс «Навигация по всем страницам» находится в
            // обёртке ``.doc-checkbox-label`` (общий класс для
            // чекбокс-меток вкладки) внутри ``.doc-nav-controls``;
            // при отсутствии совпадений он отключается и помечается
            // классом ``is-disabled``. ``<label>`` не содержит
            // атрибута ``for`` — связь с ``<input>`` обеспечивается
            // вложенностью.
            var navAllDisabledAttr = hasMatches ? "" : " disabled";
            var navAllCheckedAttr = hasMatches ? "" : " checked";
            var filterLabelClass = hasMatches
                ? "doc-checkbox-label"
                : "doc-checkbox-label is-disabled";

            var panel = document.createElement("div");
            panel.className = "tab-panel";
            panel.dataset.panelId = tabId;
            panel.style.display = "none";
            panel.innerHTML =
                '<div class="card">' +
                '  <div class="doc-body no-set" id="doc-body-' + docId + '">' +
                '    <div class="doc-main">' +
                '      <div class="doc-header">' +
                '        <div class="doc-title-block">' +
                '          <div class="card__title" id="doc-title-' + docId + '">' +
                '            <span class="doc-title__label">Документ:</span>' +
                '            <span class="doc-title__code">' + escapeHtml(fileName) + "</span>" +
                '            <span class="doc-title__revs"></span>' +
                "          </div>" +
                '          <div class="doc-view-row">' +
                '            <div id="doc-view-switch-' + docId + '"></div>' +
                '            <span id="doc-header-downloads-' + docId + '" ' +
                '                  class="doc-header-downloads"></span>' +
                '            <button type="button" class="doc-mobile-set-toggle" ' +
                '                    id="doc-mobile-set-' + docId + '" ' +
                '                    data-doc-id="' + docId + '" ' +
                '                    aria-controls="doc-set-' + docId + '" ' +
                '                    aria-expanded="false">Комплект</button>' +
                "          </div>" +
                "        </div>" +
                '        <div id="doc-meta-' + docId + '" class="doc-meta-inline"></div>' +
                "      </div>" +
                '      <div id="doc-card-' + docId + '" class="doc-card">' +
                '        <div class="doc-card__loading">Загрузка карточки…</div>' +
                "      </div>" +
                '      <div class="doc-nav-controls">' +
                '        <div id="doc-nav-' + docId + '" class="doc-nav"></div>' +
                '        <div class="doc-nav-checks">' +
                '          <button type="button" class="doc-state-toggle doc-reading-toggle" ' +
                '                  id="doc-reading-mode-' + docId + '" data-doc-reading="' + docId + '" aria-pressed="false" ' +
                '                  aria-label="Режим чтения" title="Режим чтения: выключен">' +
                _toggleIcons(
                    "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
                    "M5 9l-3 3 3 3M9 5l3-3 3 3M15 19l-3 3-3-3M19 9l3 3-3 3M2 12h20M12 2v20"
                ) +
                '          </button>' +
                '          <label class="doc-checkbox-label doc-state-toggle" ' +
                '                 id="doc-transform-label-' + docId + '" ' +
                '                 aria-label="Ротация координат" title="Ротация координат: выключена">' +
                '            <input type="checkbox" id="doc-transform-' + docId + '" disabled ' +
                '                   aria-label="Ротация координат">' +
                _toggleIcons(
                    "M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6",
                    "M3 12a9 9 0 0 0 15.36 6.36M3 21v-6h6"
                ) +
                '          </label>' +
                '          <label class="' + filterLabelClass + ' doc-state-toggle" ' +
                '                 aria-label="Навигация по всем страницам" ' +
                '                 title="Навигация по всем страницам: выключена">' +
                '            <input type="checkbox" id="doc-nav-all-' + docId + '"' +
                '                   ' + navAllCheckedAttr +
                navAllDisabledAttr + ' aria-label="Навигация по всем страницам">' +
                _toggleIcons(
                    "M4 19.5A2.5 2.5 0 0 1 6.5 17H20M4 19.5V4.5A2.5 2.5 0 0 1 6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5z",
                    "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"
                ) +
                '          </label>' +
                '        </div>' +
                '      </div>' +
                '      <div class="doc-page-area">' +
                '        <div id="doc-text-' + docId + '" class="page-text">' +
                "Загрузка…</div>" +
                '        <div id="doc-dwg-' + docId + '" class="doc-dwg-surface" hidden></div>' +
                '        <div id="doc-native-' + docId + '" class="doc-native-surface" hidden></div>' +
                '        <div class="doc-page-controls">' +
                '          <button type="button" class="doc-page-btn doc-page-fullscreen-btn" ' +
                '                  id="doc-page-fullscreen-' + docId + '" ' +
                '                  title="Полноэкранный просмотр" aria-label="Полноэкранный просмотр">' +
                '            <svg viewBox="0 0 24 24" class="doc-action-icon" aria-hidden="true">' +
                '              <path d="M8 3H3v5M16 3h5v5M21 16v5h-5M3 16v5h5"></path>' +
                '            </svg>' +
                '          </button>' +
                '          <span class="doc-fullscreen-actions">' +
                '            <button type="button" class="doc-page-btn doc-fullscreen-card" ' +
                '                    id="doc-card-open-' + docId + '" ' +
                '                    title="Открыть отдельной карточкой" ' +
                '                    aria-pressed="false" ' +
                '                    aria-label="Открыть отдельной карточкой">' +
                '              <svg viewBox="0 0 24 24" class="doc-action-icon" aria-hidden="true">' +
                '                <rect x="3" y="4" width="18" height="16" rx="2"></rect>' +
                '                <path d="M3 9h18M8 4v5"></path>' +
                '              </svg>' +
                '            </button>' +
                '            <button type="button" class="doc-page-btn doc-fullscreen-exit" ' +
                '                    id="doc-fullscreen-exit-' + docId + '" ' +
                '                    title="Вернуться в обычный режим" ' +
                '                    aria-label="Вернуться в обычный режим">' +
                '              <svg viewBox="0 0 24 24" class="doc-action-icon" aria-hidden="true">' +
                '                <path d="M9 3v6H3M15 3v6h6M21 15h-6v6M3 15h6v6"></path>' +
                '              </svg>' +
                '            </button>' +
                '          </span>' +
                '        </div>' +
                '        <span class="doc-fullscreen-hint" id="doc-fullscreen-hint-' + docId + '" hidden></span>' +
                '      </div>' +
                "    </div>" +
                '    <aside id="doc-set-' + docId + '" class="doc-set-panel" hidden></aside>' +
                "  </div>" +
                "</div>";

            var container = document.getElementById("document-panels-container");
            if (container) {
                container.appendChild(panel);
            }

            // Создать per-tab renderer и view mode.
            var renderer = window.createPageRenderer(docId);
            var viewMode = (options && options.previewMode) ||
                window.ViewModeManager.getDefault();

            AppState.openDocuments.push({
                docId: docId,
                fileName: fileName,
                page: pageNumber,
                options: options || null,
                renderer: renderer,
                viewMode: viewMode,
                readingMode: false,
                _abortController: new AbortController(),
                navAllPages: !hasMatches,
                pageCount: undefined,
            });

            window.DocumentCard.load(docId);

            // Установить переключатель режимов.
            var switchContainer = document.getElementById("doc-view-switch-" + docId);
            if (switchContainer) {
                window.ViewModeManager.installSwitcher(switchContainer, docId);
            }

            // Привязать обработчик изменения чекбокса
            // «Навигация по всем страницам». При переключении
            // обновляется флаг navAllPages в записи вкладки и
            // перерисовывается только пагинация (без перезагрузки
            // содержимого страницы).
            var navAllCheckbox = document.getElementById("doc-nav-all-" + docId);
            if (navAllCheckbox) {
                navAllCheckbox.addEventListener("change", function () {
                    window.DDSApp.updateDocumentRecord(docId, {
                        navAllPages: this.checked,
                    });
                    window.DdsControlState.setChecked(this, this.checked, {
                        onTitle: "Навигация по всем страницам: включена",
                        offTitle: "Навигация по всем страницам: выключена",
                    });
                    DocumentLoader.refreshNavigation(docId);
                });
                window.DdsControlState.setChecked(
                    navAllCheckbox, navAllCheckbox.checked, {
                        onTitle: "Навигация по всем страницам: включена",
                        offTitle: "Навигация по всем страницам: выключена",
                    });
            }

            // Привязать обработчик изменения чекбокса
            // «Ротация координат». При переключении:
            // 1. Сохраняется per-page флаг трансформации в renderer
            //    (``_transformByPage[page]``).
            // 2. Пересчитывается подсветка для текущей страницы
            //    через публичный ``renderer.refreshHighlights`` —
            //    без перезагрузки PNG-рендера. Публичный метод
            //    делегирует в приватный ``_fetchAndApplyHighlights``
            //    с ``signal = undefined`` (пересчёт подсветки не
            //    должен прерывать активный PNG-рендер).
            //
            // Если для страницы нет терминов, запрос не отправляется:
            // чекбокс в этом случае отключён (см. логику
            // ``_updateTransformCheckboxState`` в ``document.js``).
            var transformCheckbox = document.getElementById("doc-transform-" + docId);
            if (transformCheckbox) {
                transformCheckbox.addEventListener("change", function () {
                    var recTransform = window.DDSApp.getDocumentRecord(docId);
                    if (!recTransform || !recTransform.renderer) return;

                    var page = recTransform.page;
                    recTransform.renderer.setTransformForPage(page, this.checked);

                    var terms = (recTransform.options &&
                        recTransform.options.termsByPage &&
                        recTransform.options.termsByPage[page]) || [];
                    if (terms.length === 0) return;

                    // refreshHighlights — публичный метод renderer'а.
                    // Прямой вызов приватного _fetchAndApplyHighlights
                    // запрещён — нарушает инкапсуляцию document.js.
                    recTransform.renderer.refreshHighlights(page, terms);
                });
            }

            var readingButton = document.getElementById("doc-reading-mode-" + docId);
            if (readingButton) {
                var syncReadingButton = function () {
                    _syncReadingControl(docId);
                };
                readingButton.addEventListener("click", function () {
                    var rec = window.DDSApp.getDocumentRecord(docId);
                    if (!rec) return;
                    rec.readingMode = !rec.readingMode;
                    if (rec.renderer && typeof rec.renderer.setReadingMode === "function") {
                        rec.renderer.setReadingMode(rec.readingMode);
                    }
                    syncReadingButton();
                });
                syncReadingButton();
            }

            this._bindFullscreenControls(docId);
            this.switchTab(tabId);
            DocumentLoader.loadDocument(docId, fileName, pageNumber, options, renderer);
            this._trackFullscreenTab(docId, wasOpen);
            if (AppState.fullscreenDocId !== null) {
                this.enterFullscreen(docId);
            }
        },

        _closeTransientFullscreenTab: function (targetDocId) {
            var session = AppState.fullscreenSession;
            if (!session || !session.currentDocId) return;
            var current = session.currentDocId;
            if (current === targetDocId) return;
            if (current === session.initialDocId) return;
            if (session.pinned[current]) return;
            if (!session.temporary[current]) return;
            this.closeDocumentTab("doc-" + current, { keepFullscreen: true });
        },

        _trackFullscreenTab: function (docId, wasOpen) {
            var session = AppState.fullscreenSession;
            if (!session) return;
            session.currentDocId = docId;
            if (!wasOpen && docId !== session.initialDocId) {
                session.temporary[docId] = true;
            }
        },

        _refitDocumentPage: function (docId) {
            var self = this;
            // Ждём перерасчёт layout (fixed fullscreen / возврат),
            // затем применяем fit-width к уже отрисованной странице.
            requestAnimationFrame(function () {
                var rec = window.DDSApp.getDocumentRecord(docId);
                if (rec && rec.renderer &&
                    typeof rec.renderer.resetZoom === "function") {
                    rec.renderer.resetZoom();
                }
            });
        },

        _bindFullscreenControls: function (docId) {
            var self = this;
            var open = document.getElementById("doc-page-fullscreen-" + docId);
            if (open && open.dataset.bound !== "true") {
                open.dataset.bound = "true";
                open.addEventListener("click", function () {
                    self.enterFullscreen(docId);
                });
            }
            var exit = document.getElementById("doc-fullscreen-exit-" + docId);
            if (exit && exit.dataset.bound !== "true") {
                exit.dataset.bound = "true";
                exit.addEventListener("click", function () {
                    self.exitFullscreen();
                });
            }
            var card = document.getElementById("doc-card-open-" + docId);
            if (card && card.dataset.bound !== "true") {
                card.dataset.bound = "true";
                card.addEventListener("click", function () {
                    self.openCardFromFullscreen(docId);
                });
            }
        },

        enterFullscreen: function (docId) {
            var panel = this.getPanelElement("doc-" + docId);
            if (!panel) return;
            if (!AppState.fullscreenSession) {
                AppState.fullscreenSession = {
                    initialDocId: docId,
                    currentDocId: docId,
                    pinned: {},
                    temporary: {}
                };
            } else {
                AppState.fullscreenSession.currentDocId = docId;
            }
            var previous = document.querySelector(".tab-panel.is-fullscreen");
            if (previous && previous !== panel) {
                previous.classList.remove("is-fullscreen");
            }
            AppState.fullscreenDocId = docId;
            panel.classList.add("is-fullscreen");
            document.body.classList.add("doc-fullscreen-active");
            this.switchTab("doc-" + docId);
            this._refitDocumentPage(docId);
            document.dispatchEvent(new CustomEvent("dds:fullscreen-change", {
                detail: { docId: docId, fullscreen: true }
            }));
        },

        exitFullscreen: function () {
            var fullscreenDocId = AppState.fullscreenDocId;
            var session = AppState.fullscreenSession;
            var keep = {};
            if (session) {
                keep[session.initialDocId] = true;
                if (session.currentDocId) {
                    keep[session.currentDocId] = true;
                }
                Object.keys(session.pinned).forEach(function (docId) {
                    keep[docId] = true;
                });
            }
            var panel = document.querySelector(".tab-panel.is-fullscreen");
            if (panel) {
                panel.classList.remove("is-fullscreen");
            }
            document.body.classList.remove("doc-fullscreen-active");
            document.dispatchEvent(new CustomEvent("dds:fullscreen-change", {
                detail: { docId: fullscreenDocId, fullscreen: false }
            }));
            var currentDoc = AppState.activeTabId && AppState.activeTabId.indexOf("doc-") === 0
                ? AppState.activeTabId.substring(4)
                : null;
            AppState.fullscreenDocId = null;
            AppState.backgroundCardDocId = null;
            AppState.fullscreenSession = null;
            if (session) {
                Object.keys(session.temporary).forEach(function (docId) {
                    if (keep[docId]) return;
                    if (AppState.openDocuments.some(function (rec) {
                        return rec.docId === docId;
                    })) {
                        TabManager.closeDocumentTab("doc-" + docId, {
                            keepFullscreen: true
                        });
                    }
                });
            }
            if (currentDoc) {
                this._refitDocumentPage(currentDoc);
            }
            document.querySelectorAll(".doc-fullscreen-card.is-pinned").forEach(function (button) {
                button.classList.remove("is-pinned");
                button.setAttribute("aria-pressed", "false");
                button.title = "Открыть отдельной карточкой";
                button.innerHTML = '<svg viewBox="0 0 24 24" class="doc-action-icon" aria-hidden="true">' +
                    '<rect x="3" y="4" width="18" height="16" rx="2"></rect>' +
                    '<path d="M3 9h18M8 4v5"></path></svg>';
            });
            var hint = document.querySelectorAll(".doc-fullscreen-hint");
            for (var i = 0; i < hint.length; i++) {
                hint[i].hidden = true;
                hint[i].textContent = "";
            }
        },

        openCardFromFullscreen: function (docId) {
            var rec = window.DDSApp.getDocumentRecord(docId);
            if (!rec) return;
            AppState.backgroundCardDocId = docId;
            var session = AppState.fullscreenSession;
            if (session) {
                session.pinned[docId] = true;
            }
            var btn = document.getElementById("doc-card-open-" + docId);
            if (btn) {
                btn.classList.add("is-pinned");
                btn.setAttribute("aria-pressed", "true");
                btn.title = "Карточка закреплена";
                btn.innerHTML = '<svg viewBox="0 0 24 24" class="doc-action-icon" aria-hidden="true">' +
                    '<path d="M12 17v5M7 3h10l-1 5 3 3v2H5v-2l3-3z"></path></svg>';
            }
            // Карточка уже загружается вкладкой; при необходимости
            // обновляем её и оставляем скрытой до выхода из fullscreen.
            if (window.DocumentCard && typeof window.DocumentCard.load === "function") {
                window.DocumentCard.load(docId);
            }
            var hint = document.getElementById("doc-fullscreen-hint-" + docId);
            if (hint) {
                hint.textContent = "Карточка закреплена";
                hint.hidden = false;
                setTimeout(function () {
                    hint.hidden = true;
                }, 2500);
            }
        },

        /**
         * Закрывает вкладку документа.
         *
         * Удаляет tab и panel из DOM, вызывает ``renderer.cleanup()``
         * для освобождения blob URL и pan-обработчиков, удаляет
         * запись из ``AppState.openDocuments``. При закрытии
         * активной вкладки переключается на вкладку поиска.
         *
         * Перед ``cleanup()`` вызывается ``abort()`` активного
         * ``AbortController`` (Фаза 7, ADR-007): pending fetch
         * вкладки прерываются. Это предотвращает обработку
         * устаревших ответов в закрытой вкладке (например,
         * обновление несуществующих DOM-элементов в ``.then``
         * обработчиках).
         *
         * @param {string} tabId — идентификатор вкладки (``doc-{docId}``).
         */
        closeDocumentTab: function (tabId, closeOptions) {
            var closingDocId = tabId.replace("doc-", "");
            var keepFullscreen = !!(closeOptions && closeOptions.keepFullscreen);
            if (!keepFullscreen && AppState.fullscreenDocId === closingDocId) {
                this.exitFullscreen();
            }
            var tab = this.getTabElement(tabId);
            if (tab) {
                tab.remove();
            }
            var panel = this.getPanelElement(tabId);
            if (panel) {
                panel.remove();
            }

            var docId = tabId.replace("doc-", "");
            var rec = window.DDSApp.getDocumentRecord(docId);
            if (rec) {
                if (rec._abortController) {
                    rec._abortController.abort();
                }
                if (rec.renderer) {
                    rec.renderer.cleanup();
                }
                if (window.DdsWorkspace) {
                    window.DdsWorkspace.destroy(docId);
                }
                for (var i = 0; i < AppState.openDocuments.length; i++) {
                    if (AppState.openDocuments[i].docId === docId) {
                        AppState.openDocuments.splice(i, 1);
                        break;
                    }
                }
            }

            if (AppState.activeTabId === tabId) {
                this.switchTab("search");
            }
        },

        getTabElement: function (tabId) {
            return document.querySelector('[data-tab-id="' + tabId + '"]');
        },

        getPanelElement: function (tabId) {
            return document.querySelector('[data-panel-id="' + tabId + '"]');
        }
    };

    /* ==============================================================
       5. Обновление статуса сканирования
       ============================================================== */

    var updateSearchStatus = window.ScanMonitor.updateSearchStatus;
    var startScanMonitoring = window.ScanMonitor.start;

    /* ==============================================================
       8. Условная панель прокрутки
       ============================================================== */

    /* ==============================================================
       11. Публичный фасад window.DDSApp
       ============================================================== */

    /**
     * Публичный фасад для внешних модулей.
     *
     * Инкапсулирует IIFE-скоуп ``AppState`` и ``TabManager``,
     * предоставляя методы для:
     *
     * - Обновления статус-бара (``updateSearchStatus``).
     * - Управления SSE-мониторингом (``startScanMonitoring``).
     * - Управления иконкой поиска
     *   (``setSearchIconActive`` / ``getSearchIconActive``).
     * - Открытия вкладки документа (``openDocumentTab``).
     * - Доступа к per-tab состоянию
     *   (``getDocumentRecord`` / ``updateDocumentRecord`` /
     *   ``getActiveDocumentRecord``).
     * - Гарантированного наличия ``renderer`` у вкладки
     *   (``ensureRenderer``).
     * - Доступа к ``buildHash`` для cache-busting тем (Фаза 7).
     * - Управления ``AbortController`` вкладки
     *   (``getAbortController`` / ``resetAbortController``).
     *
     * Модуль ``document.js`` использует эти методы для доступа
     * к состоянию вкладки, не нарушая инкапсуляцию ``AppState``.
     */
    window.DDSApp = {
        /**
         * Короткий идентификатор сборки для cache-busting
         * статических ресурсов (Фаза 7, ADR-007).
         *
         * Начальное значение — пустая строка. Обновляется в
         * :func:`AppInit` из ``#main-init-data.dataset.buildHash``.
         * Используется ``ThemeManager.applyTheme`` для добавления
         * ``?v=<buildHash>`` к ``href`` активной темы.
         *
         * @type {string}
         */
        buildHash: _buildHash,

        updateSearchStatus: updateSearchStatus,
        startScanMonitoring: startScanMonitoring,

        /**
         * Открывает вкладку документа с опциональным набором
         * параметров (в частности, картой ``termsByPage`` для
         * подсветки).
         *
         * @param {string} docId — идентификатор документа.
         * @param {string} fileName — отображаемое имя файла.
         * @param {number} pageNumber — номер страницы (0-based).
         * @param {Object} [options] — дополнительные параметры
         *   (например, ``{termsByPage: {...}}``).
         */
        openDocumentTab: function (docId, fileName, pageNumber, options) {
            TabManager.openDocumentTab(docId, fileName, pageNumber, options);
        },

        enterFullscreen: function (docId) {
            TabManager.enterFullscreen(docId);
        },

        exitFullscreen: function () {
            TabManager.exitFullscreen();
        },

        /**
         * Возвращает запись о документе из ``AppState.openDocuments``
         * или ``null``, если документ не открыт.
         *
         * @param {string} docId — идентификатор документа.
         * @returns {Object|null}
         */
        getDocumentRecord: function (docId) {
            for (var i = 0; i < AppState.openDocuments.length; i++) {
                if (AppState.openDocuments[i].docId === docId) {
                    return AppState.openDocuments[i];
                }
            }
            return null;
        },

        /**
         * Обновляет поля записи о документе.
         *
         * @param {string} docId — идентификатор документа.
         * @param {Object} updates — объект с полями для обновления.
         * @returns {boolean} — ``true``, если запись найдена и обновлена.
         */
        updateDocumentRecord: function (docId, updates) {
            var rec = this.getDocumentRecord(docId);
            if (!rec) return false;
            for (var key in updates) {
                if (updates.hasOwnProperty(key)) {
                    rec[key] = updates[key];
                }
            }
            return true;
        },

        /**
         * Возвращает запись об активной вкладке документа
         * или ``null``, если активна вкладка поиска.
         *
         * @returns {Object|null}
         */
        getActiveDocumentRecord: function () {
            var tabId = AppState.activeTabId;
            if (!tabId || tabId.indexOf("doc-") !== 0) return null;
            return this.getDocumentRecord(tabId.substring(4));
        },

        /**
         * Гарантирует наличие ``renderer`` в записи о документе.
         * Если ``renderer`` отсутствует (например, запись создана
         * до правки или обходным путём), создаётся через
         * ``createPageRenderer(docId)``.
         *
         * @param {string} docId — идентификатор документа.
         * @returns {Object|null} — renderer или ``null``, если
         *   запись не найдена.
         */
        ensureRenderer: function (docId) {
            var rec = this.getDocumentRecord(docId);
            if (!rec) return null;
            if (!rec.renderer) {
                rec.renderer = window.createPageRenderer(docId);
            }
            return rec.renderer;
        },

        /**
         * Возвращает ``AbortController`` вкладки (Фаза 7, ADR-007).
         *
         * Если контроллер отсутствует в записи (например, запись
         * создана до правки или обходным путём) — создаётся новый.
         * Это обеспечивает обратную совместимость с кодом, который
         * ожидает наличие ``_abortController``.
         *
         * Используется ``document.js`` для передачи ``signal`` в
         * ``fetch`` без сброса контроллера (например,
         * ``refreshHighlights`` — пересчёт подсветки без
         * прерывания активного рендера).
         *
         * @param {string} docId — идентификатор документа.
         * @returns {AbortController|null} — контроллер вкладки или
         *   ``null``, если запись не найдена.
         */
        getAbortController: function (docId) {
            var rec = this.getDocumentRecord(docId);
            if (!rec) return null;
            if (!rec._abortController) {
                rec._abortController = new AbortController();
            }
            return rec._abortController;
        },

        /**
         * Сбрасывает ``AbortController`` вкладки (Фаза 7, ADR-007).
         *
         * Прерывает все pending fetch, связанные с текущим
         * контроллером (через ``abort()``), и создаёт свежий
         * контроллер. Возвращает новый контроллер.
         *
         * Вызывается в ``DocumentLoader.loadDocument`` при смене
         * страницы/режима: устаревшие fetch прерываются, а новые
         * получают ``signal`` от свежего контроллера.
         *
         * Если запись не найдена — возвращает ``null`` без побочных
         * эффектов.
         *
         * @param {string} docId — идентификатор документа.
         * @returns {AbortController|null} — свежий контроллер или
         *   ``null``, если запись не найдена.
         */
        resetAbortController: function (docId) {
            var rec = this.getDocumentRecord(docId);
            if (!rec) return null;
            if (rec._abortController) {
                rec._abortController.abort();
            }
            rec._abortController = new AbortController();
            return rec._abortController;
        },
    };

    /* ==============================================================
       12. Инициализация приложения
       ============================================================== */

    function AppInit() {
        document.addEventListener("dds:reading-mode-change", function (event) {
            var detail = event && event.detail;
            if (detail && detail.docId) _syncReadingControl(detail.docId);
        });
        // Шаг 1: Чтение начальных данных из DOM.
        var initData = document.getElementById("main-init-data");
        var scanStatus = initData ? initData.dataset.scanStatus : "idle";
        var username = initData ? initData.dataset.username : "";
        var userRole = initData ? initData.dataset.role : "user";

        // Шаг 1a: Чтение build_hash для cache-busting статических
        // ресурсов (Фаза 7, ADR-007).
        //
        // window.DDSApp создан в IIFE **до** вызова AppInit,
        // поэтому поле buildHash в объекте инициализировано пустой
        // строкой. Здесь обновляем его актуальным значением из DOM.
        //
        // Если атрибут data-build-hash отсутствует или пуст —
        // оставляем пустую строку: ThemeManager.applyTheme
        // в этом случае не добавляет ?v= к href темы.
        _buildHash = initData ? (initData.dataset.buildHash || "") : "";
        if (window.DDSApp) {
            window.DDSApp.buildHash = _buildHash;
        }

        // Шаг 2: Инициализация UIStateManager.
        if (typeof UIStateManager !== "undefined") {
            UIStateManager.init({
                scan_status: scanStatus,
                index_refresh: "idle",
                user_role: userRole
            });
        }

        // Шаг 3: Инициализация SettingsModule.
        if (typeof SettingsModule !== "undefined") {
            SettingsModule.init({
                username: username,
                role: userRole
            });
        }

        // Шаг 4: Инициализация FilterCoordinator (загрузка справочников).
        if (typeof FilterCoordinator !== "undefined") {
            FilterCoordinator.init().catch(function (error) {
                console.error("Не удалось инициализировать фильтры:", error);
            });
        }

        // Шаг 5: Обработчик клика на Tab Bar.
        var tabBar = document.querySelector(".tab-bar");
        if (tabBar) {
            tabBar.addEventListener("click", function (e) {
                var closeBtn = e.target.closest("[data-close-tab]");
                if (closeBtn) {
                    e.stopPropagation();
                    TabManager.closeDocumentTab(closeBtn.dataset.closeTab);
                    return;
                }
                var tab = e.target.closest(".tab");
                if (tab && tab.dataset.tabId) {
                    TabManager.switchTab(tab.dataset.tabId);
                }
            });
            tabBar.addEventListener("keydown", function (e) {
                var closeBtn = e.target.closest("[data-close-tab]");
                if (closeBtn && (e.key === "Enter" || e.key === " ")) {
                    e.preventDefault();
                    e.stopPropagation();
                    TabManager.closeDocumentTab(closeBtn.dataset.closeTab);
                    return;
                }
                if (e.key !== "Enter" && e.key !== " " && e.key !== "Delete") return;
                var tab = e.target.closest(".tab");
                if (!tab || !tab.dataset.tabId) return;
                if (e.key === "Delete" && tab.dataset.tabId !== "search") {
                    e.preventDefault();
                    TabManager.closeDocumentTab(tab.dataset.tabId);
                    return;
                }
                if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    TabManager.switchTab(tab.dataset.tabId);
                }
            });
        }

        // Шаг 6: Инициализация панели статуса.
        window.AppUI.initStatusBar();
        window.AppUI.setupDatabaseRecovery();

        // Шаг 7: Настройка условной панели прокрутки.
        window.AppUI.setupConditionalScrollbar();

        // Шаг 8: Начальное переключение на вкладку «Поиск».
        TabManager.switchTab("search");

        // Шаг 9: Единый обработчик Ctrl+0 — сброс zoom активной
        // вкладки документа. Регистрируется один раз в AppInit,
        // чтобы избежать накопления listener'ов при создании
        // новых вкладок.
        //
        // Вызывается `renderer.resetZoom()`, который учитывает
        // флаг `_userZoomed`: если пользователь ещё не менял zoom
        // вручную — возвращает fit-width; иначе — устанавливает
        // zoom 1.0.
        document.addEventListener("keydown", function (e) {
            if (!(e.ctrlKey || e.metaKey) || e.key !== "0") return;
            var rec = window.DDSApp.getActiveDocumentRecord();
            if (!rec) return;
            e.preventDefault();
            if (rec.renderer && typeof rec.renderer.resetZoom === "function") {
                rec.renderer.resetZoom();
            }
        });

        // Esc — единый выход из полноэкранного просмотра.
        document.addEventListener("keydown", function (e) {
            if (e.key !== "Escape" || !AppState.fullscreenSession) return;
            e.preventDefault();
            TabManager.exitFullscreen();
        });

        // Acrobat-like клавиатурная навигация активной вкладки.
        document.addEventListener("keydown", function (e) {
            var rec = window.DDSApp.getActiveDocumentRecord();
            if (!rec || !rec.pageCount) return;
            var tag = (e.target && e.target.tagName || "").toLowerCase();
            var editable = tag === "input" || tag === "textarea" ||
                tag === "select" || (e.target && e.target.isContentEditable);
            var key = e.key;
            var ctrl = e.ctrlKey || e.metaKey;

            if (ctrl && key.toLowerCase() === "g") {
                e.preventDefault();
                var pageInput = document.getElementById("doc-page-input-" + rec.docId);
                if (pageInput) {
                    pageInput.focus();
                    pageInput.select();
                }
                return;
            }
            if (editable) return;

            var go = function (page) {
                if (page < 0 || page >= rec.pageCount) return;
                e.preventDefault();
                DocumentLoader.loadDocument(
                    rec.docId, rec.fileName, page, rec.options, rec.renderer
                );
            };

            if (key === "PageDown" || key === "ArrowRight") {
                go(rec.page + 1);
                return;
            }
            if (key === "PageUp" || key === "ArrowLeft") {
                go(rec.page - 1);
                return;
            }
            if (key === "Home" && !ctrl) {
                go(0);
                return;
            }
            if (key === "End" && !ctrl) {
                go(rec.pageCount - 1);
                return;
            }
            if (ctrl && (key === "+" || key === "=")) {
                e.preventDefault();
                if (rec.renderer && typeof rec.renderer.setZoom === "function") {
                    rec.renderer.setZoom(rec.renderer.getZoom() + 0.1);
                }
                return;
            }
            if (ctrl && key === "-") {
                e.preventDefault();
                if (rec.renderer && typeof rec.renderer.setZoom === "function") {
                    rec.renderer.setZoom(rec.renderer.getZoom() - 0.1);
                }
            }
        });
    }

    /* ==============================================================
       13. Запуск инициализации
       ============================================================== */

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", AppInit);
    } else {
        AppInit();
    }
})();
