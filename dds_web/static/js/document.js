/**
 * Логика просмотра документов веб-приложения DDS.
 *
 * Модуль реализует клиентскую сторону просмотра документов:
 * загрузку метаданных и текста страниц через REST API,
 * растровый рендер страницы PDF с подсветкой совпадений,
 * навигацию по страницам, переключение режимов просмотра
 * и масштабирование.
 *
 * Архитектура модуля:
 *
 * +----------------------------------+----------------------------------+
 * | Компонент                        | Ответственность                  |
 * +==================================+==================================+
 * | ``DocumentLoader``               | Загрузка метаданных и текста     |
 * |                                  | документа через REST API.        |
 * +----------------------------------+----------------------------------+
 * | ``DocumentRenderer``             | Рендеринг метаданных, текста     |
 * |                                  | страницы и навигации по          |
 * |                                  | страницам.                       |
 * +----------------------------------+----------------------------------+
 * | ``createPageRenderer(docId)``    | Фабрика per-tab объекта          |
 * |                                  | рендера страницы PDF. Хранит      |
 * |                                  | ``_blobUrl``, ``_zoom``,          |
 * |                                  | ``_transformByPage`` и методы     |
 * |                                  | управления ими. Публичный метод   |
 * |                                  | ``refreshHighlights`` —           |
 * |                                  | пересчёт подсветки из внешних     |
 * |                                  | модулей (``app.js``).             |
 * +----------------------------------+----------------------------------+
 * | ``_updateTransformCheckboxState``| Синхронизация визуального        |
 * |                                  | состояния чекбокса «Ротация      |
 * |                                  | координат» с per-page флагом     |
 * |                                  | перед запросом подсветки.        |
 * +----------------------------------+----------------------------------+
 * | ``_syncTransformCheckbox``       | Синхронизация чекбокса после     |
 * |                                  | ответа сервера на ``/highlights``.|
 * +----------------------------------+----------------------------------+
 * | ``ViewModeManager``              | Управление режимом просмотра     |
 * |                                  | («рендер» / «текст»),            |
 * |                                  | рендеринг переключателя.         |
 * |                                  | Публичный метод                  |
 * |                                  | ``applyTextFallbackState`` —     |
 * |                                  | применение fallback-состояния    |
 * |                                  | из ``PageRenderer``.              |
 * +----------------------------------+----------------------------------+
 * | ``DocumentUtils``                | Вспомогательные функции:         |
 * |                                  | форматирование размера файла,    |
 * |                                  | экранирование HTML,              |
 * |                                  | извлечение имени файла.          |
 * +----------------------------------+----------------------------------+
 *
 * Режимы просмотра:
 *
 * - **Рендер** — растровое изображение страницы PDF, полученное
 *   через ``GET /api/documents/{id}/pages/{n}/render?dpi=150``.
 *   Поверх изображения накладывается слой подсветки совпадений
 *   (результат ``POST .../highlights``).
 * - **Текст** — текстовый слой страницы, полученный через
 *   ``GET /api/documents/{id}/pages/{n}``.
 *
 * Состояние режима хранится per-tab в ``AppState.openDocuments[i].viewMode``.
 * Глобальный дефолт для новых вкладок — в ``localStorage`` под
 * ключом ``"dds-doc-view-mode"``. Fallback при недоступности рендера
 * (HTTP 500 / 504) переключает вкладку на текстовый режим **без**
 * сохранения этого выбора в ``localStorage``.
 *
 * Per-tab состояние и фасад ``window.DDSApp``:
 *
 * Модуль не имеет прямого доступа к ``AppState`` (он в IIFE-скоупе
 * ``app.js``). Все обращения к состоянию вкладки выполняются через
 * фасад ``window.DDSApp``:
 *
 * - ``getDocumentRecord(docId)`` — получить запись вкладки.
 * - ``updateDocumentRecord(docId, updates)`` — обновить поля записи.
 * - ``ensureRenderer(docId)`` — гарантировать наличие renderer.
 * - ``getAbortController(docId)`` / ``resetAbortController(docId)`` —
 *   ``AbortController`` вкладки (Фаза 7, ADR-007).
 *
 * Защита от race condition (Фаза 7, ADR-007, шаг 4b):
 *
 *   Единственный механизм — ``AbortController`` вкладки. Все
 *   ``fetch`` в рамках одной загрузки получают ``signal`` от
 *   свежего контроллера (создаётся в ``loadDocument`` через
 *   ``resetAbortController``). При смене страницы/режима
 *   ``resetAbortController`` прерывает pending fetch через
 *   ``abort()`` — они отклоняются с ``AbortError``.
 *
 *   До Фазы 7 защита обеспечивалась счётчиком ``_seq``
 *   (инкрементировался при каждой загрузке, все async-ответы
 *   проверяли ``seq === window.DDSApp.getLoadSeq(docId)``). В
 *   Фазе 7 (шаг 4a) ``AbortController`` добавлен **параллельно**
 *   с ``_seq``; на шаге 4b ``_seq`` **полностью удалён** (методы
 *   ``incrementLoadSeq``/``getLoadSeq`` и поле ``_seq`` в
 *   ``app.js``).
 *
 * Обработка ``AbortError``:
 *
 *   Если ``fetch`` прерван через ``controller.abort()``, промис
 *   отклоняется с ``DOMException``, у которого ``.name === "AbortError"``.
 *   Это **не ошибка** — прерывание запрошено сознательно (смена
 *   страницы/режима). В каждом ``.catch`` первая строка:
 *   ``if (error.name === "AbortError") return;`` — тихий выход без
 *   показа ошибки пользователю.
 *
 * Дополнительная защита для ``refreshHighlights``:
 *
 *   Публичный метод ``refreshHighlights`` (пересчёт подсветки
 *   при переключении чекбокса «Ротация координат») **не передаёт**
 *   ``signal`` в ``_fetchAndApplyHighlights``. Обоснование:
 *   пересчёт подсветки не должен прерывать активный PNG-рендер.
 *
 *   Без ``_seq`` и без ``signal`` единственная защита от применения
 *   устаревшего ответа подсветки к overlay сменившейся страницы —
 *   проверка ``rec.page !== pageNumber`` в ``_fetchAndApplyHighlights``
 *   (перед ``_applyHighlights``). Эта проверка выполняется всегда,
 *   независимо от наличия ``signal``.
 *
 * Инкапсуляция публичного API:
 *
 * Ранее ``app.js`` вызывал приватные методы ``renderer._fetchAndApplyHighlights``
 * и ``ViewModeManager._setActive`` напрямую, что нарушало инкапсуляцию.
 * Введены публичные методы ``PageRenderer.refreshHighlights`` и
 * ``ViewModeManager.applyTextFallbackState``, инкапсулирующие
 * детали. Внутренние методы остаются приватными.
 *
 * Подсветка совпадений:
 *
 * Термины для подсветки извлекаются из сниппетов FTS5 в ``search.js``
 * и передаются в ``openDocumentTab`` через параметр ``options``
 * (карта ``termsByPage``: номер страницы → список терминов). При
 * рендере страницы, для которой есть термины, выполняется запрос
 * ``POST .../highlights`` с телом ``{terms: [...]}``. Сервер
 * возвращает координаты прямоугольников в нормализованных единицах
 * ``[0..1]``; клиент умножает их на 100 и применяет как CSS-проценты
 * для элементов подсветки. Цвет прямоугольников — бирюзовый
 * (``--page-render-highlight-bg`` в ``base.css``).
 *
 * Диагностика и коррекция системы координат:
 *
 * Для страниц PDF с аномальной системой координат (bottom-left
 * с перепутанными осями) координаты слов из
 * ``page.get_text("words")`` не соответствуют их визуальному
 * положению. Поиск, индексация и рендер PNG работают корректно,
 * но подсветка совпадений отображается в неправильных местах.
 *
 * На вкладке документа предусмотрен чекбокс «Ротация координат»
 * (``#doc-transform-{docId}``), который управляет применением
 * трансформации координат к bbox-ам подсветки:
 *
 * - Чекбокс устанавливается автоматически по результату
 *   авто-диагностики на сервере при первом запросе подсветки
 *   страницы.
 * - Пользователь может переключить чекбокс вручную; при
 *   переключении подсветка пересчитывается **без перезагрузки**
 *   PNG-рендера.
 *
 * Состояние чекбокса хранится per-page в
 * ``PageRenderer._transformByPage``. Отсутствие ключа для страницы
 * означает, что сервер ещё не отвечал (авто-диагностика не
 * выполнена).
 *
 * При формировании запроса ``POST /highlights`` клиент передаёт
 * поле ``apply_transform`` только если для страницы уже установлено
 * явное значение (пользователь переключил или сервер ответил
 * ранее). При отсутствии поля сервер выполняет авто-диагностику
 * и возвращает фактически применённый флаг в поле
 * ``applied_transform`` ответа, а также уровень уверенности в
 * поле ``transform_confidence`` (``"high"`` / ``"medium"`` /
 * ``"none"`` / ``"manual"``).
 *
 * Масштабирование:
 *
 * - При первом рендере страницы zoom автоматически устанавливается
 *   так, чтобы изображение полностью помещалось в контейнер по ширине
 *   и высоте (fit-page) и было центрировано.
 * - ``колесо мыши`` — изменение zoom в диапазоне ``[0.05, 4.0]``;
 *   точка под курсором остаётся на месте.
 * - Кнопки ``+``/``−`` — zoom вокруг центра контейнера.
 * - ``Ctrl + 0`` — сброс zoom: если пользователь ещё не менял zoom,
 *   применяется fit-page; иначе — ``1.0``.
 *
 * Реализация fit-page:
 * Размеры изображения задаются через явные ``style.width`` и
 * ``style.height`` на ``<img>`` (не через ``transform: scale``).
 * Это синхронизирует layout контейнера с визуальным отображением
 * и обеспечивает корректную работу скроллбара и панорамирования.
 * До применения fit-page (до события ``load``) на ``<img>``
 * временно устанавливается ``style.maxWidth = "100%"`` — защита
 * от flash гигантского изображения при первой отрисовке.
 *
 * Навигация по рендеру:
 *
 * - Колесо мыши — zoom вокруг точки под курсором.
 * - Панорамирование — перетаскивание левой или правой кнопкой.
 * - Перетаскивание правой кнопкой мыши (drag) — панорамирование
 *   контейнера. Системное контекстное меню на рендере подавляется.
 *   Курсор: ``grab`` → ``grabbing`` при перетаскивании.
 *
 * Управление ресурсами:
 *
 * Каждая вкладка владеет собственным ``PageRenderer`` с полем
 * ``_blobUrl``. При смене страницы, переходе в текстовый режим
 * или закрытии вкладки blob URL освобождается через
 * ``URL.revokeObjectURL``. Это предотвращает утечки памяти
 * при интенсивной навигации. Обработчики панорамирования на
 * ``document`` снимаются в ``cleanup()``. Карта
 * ``_transformByPage`` обнуляется в ``cleanup()``.
 *
 * Принципы:
 * - Модуль не содержит бизнес-логики — только отображение
 *   и координация запросов к API.
 * - Данные загружаются через REST API.
 * - Обработка ошибок на уровне пользовательского интерфейса.
 * - Рендеринг через DOM API без внешних библиотек.
 * - Per-tab состояние изолировано: несколько открытых документов
 *   не влияют друг на друга.
 * - ``AbortError`` — не ошибка; прерывание fetch сознательное.
 *
 * Зависимости:
 * - ``app.js`` — фасад ``window.DDSApp`` для доступа к per-tab
 *   состоянию и управления ``AbortController``.
 * - ``main.html`` — DOM-структура с контейнерами для документов.
 * - ``base.css`` — стили ``.table``, ``.card``, ``.page-text``,
 *   ``.pagination``, ``.alert``, ``.page-render-*``,
 *   ``.page-view-switch``, ``.doc-nav-*``, ``.doc-checkbox-label``,
 *   ``.doc-render-controls``.
 */

(function () {
    "use strict";

    /* ==============================================================
       1. Вспомогательные функции
       ============================================================== */

    /**
     * Вспомогательные функции для работы с документами.
     *
     * Операции:
     * +----------------------------------+----------------------------------+
     * | Метод                            | Описание                         |
     * +==================================+==================================+
     * | ``formatFileSize(bytes)``        | Форматирует размер файла         |
     * |                                  | в человекочитаемый вид.          |
     * +----------------------------------+----------------------------------+
     * | ``escapeHtml(text)``             | Экранирует HTML-специальные      |
     * |                                  | символы для предотвращения XSS.  |
     * +----------------------------------+----------------------------------+
     * | ``getBaseName(filePath,          | Универсальная функция извлечения |
     * | withExtension)``                 | имени файла: с расширением или   |
     * |                                  | без него.                        |
     * +----------------------------------+----------------------------------+
     */
    // Утилиты выделены в document_utils.js и загружаются раньше.
    // 150 dpi — компромисс для интерактивного просмотра: PNG в ~4 раза
    // меньше 300 dpi, а при zoom браузер интерполирует изображение.
    var DEFAULT_RENDER_DPI = 150;

    var DocumentUtils = window.DocumentUtils;

    /* ==============================================================
       2. Рендеринг содержимого документа
       ============================================================== */

    /**
     * Рендерер содержимого документа.
     *
     * Отвечает за рендеринг метаданных, текста страницы
     * и навигации по страницам внутри вкладки документа.
     *
     * Операции:
     * +----------------------------------+----------------------------------+
     * | Метод                            | Описание                         |
     * +==================================+==================================+
     * | ``renderMetadata(container,      | Рендеринг таблицы метаданных     |
     * | doc)``                           | документа.                       |
     * +----------------------------------+----------------------------------+
     * | ``renderPageNavigation(          | Рендеринг навигации по           |
     * | container, docId, fileName,      | страницам документа.             |
     * | currentPage, totalPages)``       |                                  |
     * +----------------------------------+----------------------------------+
     * | ``renderPageText(container,      | Рендеринг текста страницы.       |
     * | text)``                          |                                  |
     * +----------------------------------+----------------------------------+
     */
    var DocumentRenderer = {

        /**
         * Рендерит таблицу метаданных документа.
         *
         * Операции:
         * +----+-----------------------------------------------------+
         * | №  | Описание                                            |
         * +====+=====================================================+
         * | 1  | Формирование HTML-таблицы с полями:                 |
         * |    | a. Путь файла (``doc.file_path``).                  |
         * |    | b. Размер файла (через ``formatFileSize``).         |
         * |    | c. Количество страниц (``doc.page_count``).         |
         * |    | d. Дата изменения (``doc.last_modified``) в       |
         * |    |    формате ``ДД.ММ.ГГГГ`` без времени.              |
         * +----+-----------------------------------------------------+
         * | 2  | Экранирование текстовых значений через              |
         * |    | ``escapeHtml()`` для предотвращения XSS.            |
         * +----+-----------------------------------------------------+
         * | 3  | Установка ``innerHTML`` контейнера.                 |
         * +----+-----------------------------------------------------+
         *
         * @param {Element} container — DOM-контейнер для метаданных.
         * @param {Object} doc — Объект метаданных документа из API.
         */
        renderMetadata: function (container, doc) {
            if (!container) return;

            var fileSize = DocumentUtils.formatFileSize(doc.file_size || 0);
            var modified = DocumentUtils.formatDateOnly(doc.last_modified);

            var path = DocumentUtils.escapeHtml(doc.file_path || "");
            var html =
                '<div class="doc-file-meta">' +
                '<div class="doc-file-meta__row doc-file-meta__row--path">' +
                '<span class="doc-file-meta__label">Путь:</span>' +
                '<span class="doc-file-meta__value doc-file-meta__path-value" title="' +
                path + '">' + path + "</span></div>" +
                '<div class="doc-file-meta__row doc-file-meta__row--facts">' +
                '<span class="doc-file-meta__fact">' +
                '<span class="doc-file-meta__label">Размер:</span>' +
                '<span class="doc-file-meta__value">' + fileSize + "</span></span>" +
                '<span class="doc-file-meta__fact">' +
                '<span class="doc-file-meta__label">Страниц:</span>' +
                '<span class="doc-file-meta__value" data-doc-page-count ' +
                'data-pdf-page-count="' + (doc.page_count || 0) + '">' +
                (doc.page_count || 0) + "</span></span>" +
                '<span class="doc-file-meta__fact">' +
                '<span class="doc-file-meta__label">Дата изменения:</span>' +
                '<span class="doc-file-meta__value">' +
                DocumentUtils.escapeHtml(modified) + "</span></span></div>" +
                "</div>";

            container.innerHTML = html;
        },

        /**
         * Рендерит навигацию по страницам документа.
         *
         * Режимы навигации (определяются чекбоксом
         * «Навигация по всем страницам» в записи вкладки):
         *
         * - **Все страницы** — навигация по ``[0, totalPages)``.
         *   «Стр. X из Y» = ``currentPage + 1`` и ``totalPages``.
         * - **Только совпадения** — навигация по страницам,
         *   которые присутствуют в ``options.termsByPage``.
         *   «Стр. X из Y» — X = позиция текущей страницы среди
         *   совпадений (1-based), Y = количество совпадений.
         *   Если текущей страницы нет среди совпадений —
         *   отображается «Стр. — из Y», Prev скрыт, Next →
         *   первая совпавшая страница.
         *
         * Операции:
         * +----+-----------------------------------------------------+
         * | №  | Описание                                            |
         * +====+=====================================================+
         * | 1  | Получение записи вкладки через фасад ``window.DDSApp``.|
         * +----+-----------------------------------------------------+
         * | 2  | Определение режима навигации (``navAllPages``).     |
         * +----+-----------------------------------------------------+
         * | 3  | Формирование отсортированного списка ``matchedPages``|
         * |    | из ключей ``options.termsByPage`` (явный           |
         * |    | числовой компаратор).                               |
         * +----+-----------------------------------------------------+
         * | 4  | Ранние выходы: нет страниц вообще; одна страница    |
         * |    | в режиме «все страницы».                            |
         * +----+-----------------------------------------------------+
         * | 5  | Вычисление ``displayTotal``, ``displayCurrent``,    |
         * |    | ``prevPage``, ``nextPage``.                          |
         * +----+-----------------------------------------------------+
         * | 6  | Формирование HTML: Prev (если есть), индикатор      |
         * |    | «Стр. X из Y», Next (если есть).                    |
         * +----+-----------------------------------------------------+
         * | 7  | Установка ``innerHTML`` контейнера.                 |
         * +----+-----------------------------------------------------+
         * | 8  | Привязка обработчиков клика: получение записи       |
         * |    | вкладки через ``window.DDSApp.getDocumentRecord``,  |
         * |    | сохранение существующего ``renderer`` и ``options``,|
         * |    | вызов ``DocumentLoader.loadDocument`` с новым       |
         * |    | номером страницы.                                    |
         * +----+-----------------------------------------------------+
         *
         * Примечание:
         * Нумерация страниц в API — 0-based. В интерфейсе
         * отображается 1-based (``currentPage + 1``).
         *
         * @param {Element} container — DOM-контейнер для навигации.
         * @param {string} docId — Идентификатор документа.
         * @param {string} fileName — Имя файла для вкладки.
         * @param {number} currentPage — Текущая страница (0-based).
         * @param {number} totalPages — Общее количество страниц.
         */
        renderPageNavigation: function (
            container,
            docId,
            fileName,
            currentPage,
            totalPages
        ) {
            if (!container) return;

            // Получаем запись вкладки через фасад.
            var rec = window.DDSApp.getDocumentRecord(docId);
            var navAll = (!rec) || (rec.navAllPages !== false);

            // Собираем страницы с совпадениями.
            var termsByPage = (rec && rec.options && rec.options.termsByPage) || {};
            var matchedPages = Object.keys(termsByPage)
                .map(Number)
                .filter(function (n) { return !isNaN(n); })
                .sort(function (a, b) { return a - b; });

            // Фильтр применяется только если чекбокс снят и есть
            // хотя бы одно совпадение. При отсутствии совпадений
            // fallback на «все страницы» (защита от пустой навигации).
            var filtered = (!navAll) && (matchedPages.length > 0);

            // Ранние выходы.
            if (totalPages <= 0) {
                container.innerHTML = "";
                return;
            }
            // Вычисление параметров навигации.
            var displayTotal;
            var displayCurrent;
            var prevPage;
            var nextPage;
            var firstPage;
            var lastPage;

            if (filtered) {
                var idx = matchedPages.indexOf(currentPage);
                displayTotal = matchedPages.length;
                firstPage = matchedPages[0];
                lastPage = matchedPages[matchedPages.length - 1];
                if (idx >= 0) {
                    displayCurrent = idx + 1;
                    prevPage = (idx > 0) ? matchedPages[idx - 1] : null;
                    nextPage = (idx < matchedPages.length - 1)
                        ? matchedPages[idx + 1]
                        : null;
                } else {
                    // Текущей страницы нет среди совпадений.
                    displayCurrent = null;
                    prevPage = null;
                    nextPage = matchedPages[0];
                }
            } else {
                displayTotal = totalPages;
                displayCurrent = currentPage + 1;
                firstPage = 0;
                lastPage = totalPages - 1;
                prevPage = (currentPage > 0) ? currentPage - 1 : null;
                nextPage = (currentPage < totalPages - 1)
                    ? currentPage + 1
                    : null;
            }

            var recForNav = window.DDSApp.getDocumentRecord(docId);
            var isTextMode = recForNav && recForNav.viewMode === "text";
            var pageInputId = "doc-page-input-" + docId;
            var zoomLabelId = "doc-zoom-label-" + docId;

            function pageButton(value, label, title, disabled) {
                return '<button type="button" class="doc-nav-btn"' +
                    ' data-doc-page="' + value + '" title="' + title + '"' +
                    ' aria-label="' + title + '"' + (disabled ? " disabled" : "") +
                    ">" + label + "</button>";
            }

            var html = '<div class="viewer-toolbar"><div class="doc-pager" role="toolbar" aria-label="Навигация по страницам">' +
                pageButton(firstPage, "|‹", "Первая страница", firstPage === null || firstPage === currentPage) +
                pageButton(prevPage === null ? currentPage : prevPage, "‹", "Предыдущая страница", prevPage === null) +
                '<span class="doc-page-jump">Стр. ' +
                '<input id="' + pageInputId + '" class="doc-page-input" type="number" ' +
                'min="1" max="' + totalPages + '" value="' + (currentPage + 1) + '" ' +
                'aria-label="Номер страницы"> из ' + totalPages + '</span>' +
                pageButton(nextPage === null ? currentPage : nextPage, "›", "Следующая страница", nextPage === null) +
                pageButton(lastPage, "›|", "Последняя страница", lastPage === null || lastPage === currentPage) +
                "</div>";

            if (!isTextMode) {
                html += '<div class="doc-zoom-controls" role="toolbar" aria-label="Масштаб">' +
                    '<button type="button" class="doc-nav-btn" data-doc-zoom="out" title="Уменьшить" aria-label="Уменьшить">−</button>' +
                    '<button type="button" class="doc-nav-btn doc-zoom-value" data-doc-zoom="reset" title="Сбросить масштаб">' +
                    '<span id="' + zoomLabelId + '">100%</span></button>' +
                    '<button type="button" class="doc-nav-btn" data-doc-zoom="in" title="Увеличить" aria-label="Увеличить">+</button>' +
                    '<span class="doc-zoom-sep" aria-hidden="true"></span>' +
                    '<button type="button" class="doc-nav-btn doc-zoom-fit" data-doc-zoom="fit-width" title="По ширине окна">По ширине</button>' +
                    '<button type="button" class="doc-nav-btn doc-zoom-fit" data-doc-zoom="fit-page" title="Вся страница">Страница</button>' +
                    "</div>";
            }
            html += "</div>";
            container.innerHTML = html;

            function navigate(page) {
                if (page === null || isNaN(page)) return;
                page = Math.max(0, Math.min(totalPages - 1, page));
                var r = window.DDSApp.getDocumentRecord(docId);
                if (r) {
                    DocumentLoader.loadDocument(
                        r.docId, r.fileName, page, r.options,
                        r.renderer || window.DDSApp.ensureRenderer(docId)
                    );
                } else {
                    DocumentLoader.loadDocument(docId, fileName, page);
                }
            }

            var links = container.querySelectorAll("[data-doc-page]");
            for (var i = 0; i < links.length; i++) {
                links[i].addEventListener("click", function (e) {
                    e.preventDefault();
                    if (this.disabled) return;
                    navigate(parseInt(this.dataset.docPage, 10));
                });
            }

            var pageInput = document.getElementById(pageInputId);
            if (pageInput) {
                pageInput.addEventListener("keydown", function (e) {
                    if (e.key === "Enter") {
                        e.preventDefault();
                        navigate(parseInt(this.value, 10) - 1);
                        this.blur();
                    } else if (e.key === "Escape") {
                        this.value = String(currentPage + 1);
                        this.blur();
                    }
                });
                pageInput.addEventListener("change", function () {
                    var page = parseInt(this.value, 10);
                    if (!isNaN(page) && page !== currentPage + 1) {
                        navigate(page - 1);
                    }
                });
            }

            if (isTextMode) return;

            var rZoom = window.DDSApp.getDocumentRecord(docId);
            var renderer = rZoom && rZoom.renderer;
            var label = document.getElementById(zoomLabelId);
            function updateZoomLabel(value) {
                if (label) label.textContent = Math.round(value * 100) + "%";
            }
            if (renderer && typeof renderer.setZoomChangeHandler === "function") {
                renderer.setZoomChangeHandler(updateZoomLabel);
                updateZoomLabel(renderer.getZoom());
            }
            var zoomButtons = container.querySelectorAll("[data-doc-zoom]");
            for (var zi = 0; zi < zoomButtons.length; zi++) {
                zoomButtons[zi].addEventListener("click", function () {
                    if (!renderer) return;
                    var action = this.dataset.docZoom;
                    if (action === "out") renderer.setZoom(renderer.getZoom() - 0.1);
                    else if (action === "in") renderer.setZoom(renderer.getZoom() + 0.1);
                    else if (action === "reset") renderer.resetZoom();
                    else if (action === "fit-width" && typeof renderer.fitWidth === "function") renderer.fitWidth();
                    else if (action === "fit-page" && typeof renderer.fitPage === "function") renderer.fitPage();
                    if (label) label.textContent = Math.round(renderer.getZoom() * 100) + "%";
                });
            }
        },

        /**
         * Рендерит текст страницы документа.
         *
         * Операции:
         * +---+-----------------------------------------------------+
         * | № | Описание                                            |
         * +===+=====================================================+
         * | 1 | Если текст пуст или ``null`` — отображение          |
         * |   | сообщения «Текст на этой странице не найден».       |
         * +---+-----------------------------------------------------+
         * | 2 | Иначе — установка ``textContent`` контейнера.       |
         * |   | Использование ``textContent`` вместо ``innerHTML``  |
         * |   | для предотвращения XSS.                             |
         * +---+-----------------------------------------------------+
         *
         * @param {Element} container — DOM-контейнер для текста.
         * @param {string|null} text — Текст страницы из API.
         */
        renderPageText: function (container, text) {
            if (!container) return;

            if (!text || text.trim() === "") {
                container.innerHTML =
                    '<div class="alert alert--info">' +
                    "Текст на этой странице не найден. " +
                    "Страница может содержать только изображения." +
                    "</div>";
                return;
            }

            // Использование textContent для предотвращения XSS
            container.textContent = text;
        }
    };

    /* ==============================================================
       3. Фабрика PageRenderer (per-tab)
       ============================================================== */

    /**
     * Создаёт объект ``PageRenderer`` для одной вкладки документа.
     *
     * Объект инкапсулирует per-tab состояние:
     * - ``_blobUrl`` — текущий blob URL отрисованного PNG-рендера.
     * - ``_zoom`` — текущий zoom (``0.05..4.0``). Всегда число;
     *   инициализируется ``1.0``.
     * - ``_fitPagePending`` — флаг «нужно применить fit-page
     *   после загрузки изображения». Устанавливается в ``renderPage``
     *   при ``!self._userZoomed``.
     * - ``_userZoomed`` — ``true`` после первого ручного изменения
     *   zoom (через ``setZoom`` или колесо мыши).
     * - ``_container`` — внешний DOM-контейнер вкладки
     *   (``doc-text-{docId}``).
     * - ``_wrapper`` — обёртка ``.page-render-wrapper`` для ``<img>``
     *   и overlay.
     * - ``_overlay`` — слой подсветки.
     * - ``_img`` — ссылка на текущий ``<img>``.
     * - ``_scroll`` — ссылка на ``.page-render-container`` (для
     *   пересчёта fit-page в ``resetZoom``).
     * - ``_panMoveHandler``, ``_panUpHandler`` — сохранённые ссылки
     *   на обработчики панорамирования для снятия в ``cleanup``.
     * - ``_transformByPage`` — карта «номер страницы → флаг
     *   трансформации координат». Ключ — номер страницы (0-based),
     *   значение — ``true`` (трансформация применена) или ``false``
     *   (не применена). Отсутствие ключа означает, что для страницы
     *   ещё не было ответа сервера: трансформация определяется
     *   авто-диагностикой.
     *
     * Изоляция состояния:
     * Каждая вкладка получает собственный экземпляр ``PageRenderer``
     * (см. ``app.js::openDocumentTab``). Это гарантирует, что
     * открытие/закрытие нескольких документов не влияет на blob URL,
     * zoom и флаги трансформации друг друга.
     *
     * Защита от race condition (Фаза 7, ADR-007, шаг 4b):
     *
     *   Единственный механизм — ``signal`` от ``AbortController``
     *   вкладки. Передаётся во все ``fetch`` в рамках одной загрузки
     *   страницы. При смене страницы/режима ``loadDocument`` вызывает
     *   ``resetAbortController``, pending fetch прерываются с
     *   ``AbortError``.
     *
     * Публичный API для внешних модулей:
     * Метод ``refreshHighlights(pageNumber, terms)`` — единственный
     * публичный способ пересчитать подсветку страницы извне
     * (``app.js`` вызывает его при переключении чекбокса
     * «Ротация координат»). Он вызывает приватный
     * ``_fetchAndApplyHighlights`` без ``signal``: пересчёт подсветки
     * не должен прерывать активный PNG-рендер.
     *
     * @param {string} docId — идентификатор документа.
     * @returns {Object} Объект с методами ``renderPage``, ``setZoom``,
     *   ``resetZoom``, ``releaseBlob``, ``refreshHighlights``,
     *   ``cleanup``, ``getZoom``, ``getTransformForPage``,
     *   ``setTransformForPage``.
     */
    function createRasterPageRenderer(docId) {
        var self = {
            _docId: docId,
            _blobUrl: null,
            _zoom: 1.0,
            _fitMode: "width",
            _fitPagePending: false,
            _fitWidthPending: false,
            _userZoomed: false,
            _page: null,
            _readingMode: false,
            _container: null,
            _wrapper: null,
            _overlay: null,
            _img: null,
            _scroll: null,
            _panMoveHandler: null,
            _panUpHandler: null,
            _panX: 0,
            _panY: 0,
            _transformByPage: {},
            _onZoomChange: null,
        };

        /**
         * Возвращает текущий zoom (для диагностики и внешних запросов).
         *
         * @returns {number}
         */
        self.getZoom = function () {
            return self._zoom;
        };

        self._saveViewState = function () {
            if (!window.DdsViewerState || self._page === null) return;
            window.DdsViewerState.save(docId, "pdf", "", {
                fitMode: self._fitMode,
                zoom: self._zoom,
                panX: self._panX,
                panY: self._panY,
                page: self._page,
                readingMode: self._readingMode
            });
        };

        self.setZoomChangeHandler = function (handler) {
            self._onZoomChange = typeof handler === "function" ? handler : null;
            self._notifyZoom();
        };

        self._notifyZoom = function () {
            if (self._onZoomChange) {
                try {
                    self._onZoomChange(self._zoom);
                } catch (e) {
                    console.warn("Zoom UI update failed:", e);
                }
            }
        };

        self.fitWidth = function () {
            if (!self._img || !self._scroll) return;
            var next = self._computeFitWidthZoom(self._scroll, self._img);
            self._userZoomed = true;
            self._fitMode = "width";
            self._fitPagePending = false;
            self._fitWidthPending = false;
            self._zoom = next;
            // Fit-width overrides any previous pan/scroll state: the page
            // must start at the left content edge and end at the right one.
            self._panX = 0;
            self._panY = 0;
            self._applyPanOffset();
            self._scroll.scrollLeft = 0;
            self._scroll.scrollTop = 0;
            self._applyZoom();
            self._saveViewState();
        };

        self.fitPage = function () {
            if (!self._img || !self._scroll) return;
            self._userZoomed = true;
            self._fitMode = "page";
            self._fitPagePending = false;
            self._fitWidthPending = false;
            self._zoom = self._computeFitPageZoom(self._scroll, self._img);
            self._panX = 0;
            self._panY = 0;
            self._applyPanOffset();
            self._applyZoom();
            self._saveViewState();
        };

        /**
         * Возвращает сохранённый флаг трансформации для страницы.
         *
         * @param {number} pageNumber — номер страницы (0-based).
         * @returns {boolean|undefined} — ``true``/``false``, если для
         *   страницы установлено явное значение; ``undefined``, если
         *   сервер ещё не отвечал и авто-диагностика не выполнялась.
         */
        self.getTransformForPage = function (pageNumber) {
            return self._transformByPage[pageNumber];
        };

        /**
         * Устанавливает флаг трансформации для страницы.
         *
         * Вызывается из обработчика изменения чекбокса «Ротация
         * координат» (см. ``app.js``) при ручном переключении
         * пользователем.
         *
         * @param {number} pageNumber — номер страницы (0-based).
         * @param {boolean} value — новое значение флага.
         */
        self.setTransformForPage = function (pageNumber, value) {
            self._transformByPage[pageNumber] = value;
        };

        /**
         * Публичное освобождение текущего blob URL.
         *
         * Используется вызывающим кодом (в частности,
         * ``DocumentLoader.loadDocument`` при переходе в текстовый
         * режим), чтобы явно освободить ресурс без запуска нового
         * рендера.
         */
        self.releaseBlob = function () {
            self._releaseBlob();
        };

        /**
         * Пересчитывает подсветку страницы (публичный метод).
         *
         * Единственная публичная точка пересчёта подсветки извне
         * (``app.js`` использует её при переключении чекбокса
         * «Ротация координат»). Прямой вызов
         * ``_fetchAndApplyHighlights`` из внешних модулей не
         * допускается: инкапсуляция деталей обеспечена этим методом.
         *
         * Примечание (Фаза 7, ADR-007, шаг 4b):
         *
         *   ``signal`` **не передаётся** в ``_fetchAndApplyHighlights``
         *   (передаётся ``undefined``). Обоснование: пересчёт
         *   подсветки не должен прерывать активный PNG-рендер.
         *   Защита от применения устаревшего ответа к overlay
         *   сменившейся страницы — проверка ``rec.page !== pageNumber``
         *   в ``_fetchAndApplyHighlights`` (перед ``_applyHighlights``).
         *
         * Если ``window.DDSApp`` недоступен (например, из-за
         * нарушения порядка загрузки скриптов), метод не выполняет
         * действий и выводит предупреждение в консоль.
         *
         * @param {number} pageNumber — номер страницы (0-based).
         * @param {Array<string>} terms — термины для подсветки.
         */
        self.refreshHighlights = function (pageNumber, terms) {
            if (!window.DDSApp ||
                typeof window.DDSApp.getDocumentRecord !== "function") {
                console.warn(
                    "refreshHighlights: window.DDSApp.getDocumentRecord " +
                    "недоступен, пересчёт подсветки пропущен."
                );
                return;
            }
            self._fetchAndApplyHighlights(pageNumber, terms, undefined);
        };

        /**
         * Вычисляет zoom для fit-page: страница целиком помещается
         * в видимую область скролл-контейнера по ширине и высоте.
         *
         * @param {HTMLElement} scroll — ``.page-render-container``.
         * @param {HTMLImageElement} img — элемент изображения.
         * @returns {number} Значение zoom в диапазоне ``[0.05, 4.0]``.
         * @private
         */
        self._computeFitPageZoom = function (scroll, img) {
            var naturalW = img.naturalWidth;
            var naturalH = img.naturalHeight;
            if (naturalW <= 0 || naturalH <= 0) return 1.0;
            var cs = window.getComputedStyle(scroll);
            var padX = (parseFloat(cs.paddingLeft) || 0) +
                (parseFloat(cs.paddingRight) || 0);
            var padY = (parseFloat(cs.paddingTop) || 0) +
                (parseFloat(cs.paddingBottom) || 0);
            var availableW = scroll.clientWidth - padX;
            var availableH = scroll.clientHeight - padY;
            if (availableW <= 0 || availableH <= 0) return 1.0;
            var fit = Math.min(
                availableW / naturalW,
                availableH / naturalH
            ) * 0.9;
            return Math.max(0.05, Math.min(4.0, fit));
        };

        /**
         * Вычисляет zoom для fit-width: страница помещается по ширине
         * видимой области, но может не помещаться по высоте.
         *
         * @param {HTMLElement} scroll — ``.page-render-container``.
         * @param {HTMLImageElement} img — элемент изображения.
         * @returns {number} Значение zoom в диапазоне ``[0.25, 4.0]``.
         * @private
         */
        self._computeFitWidthZoom = function (scroll, img) {
            var naturalW = img.naturalWidth;
            if (naturalW <= 0) return 1.0;

            var cs = window.getComputedStyle(scroll);
            var padLeft = parseFloat(cs.paddingLeft) || 0;
            var padRight = parseFloat(cs.paddingRight) || 0;
            var availableW = scroll.clientWidth - padLeft - padRight;
            if (availableW <= 0) return 1.0;

            // Exact edge-to-edge fit: do not cap at 100%, otherwise a
            // small page leaves unexplained margins on the right.
            var fit = availableW / naturalW;
            return Math.max(0.05, fit);
        };

        /**
         * Отрисовывает страницу в режиме рендера.
         *
         * Последовательность:
         * 1. Сброс ``_zoom`` в ``1.0`` и установка ``_fitPagePending``,
         *    если пользователь ещё не менял zoom вручную. Это
         *    гарантирует, что при переключении страницы без ручного
         *    zoom fit-page применяется заново, а при ручном zoom
         *    сохраняется пользовательское значение.
         * 2. Освобождение предыдущего blob URL.
         * 3. Показ скелетона в контейнере.
         * 4. Синхронизация состояния чекбокса «Ротация координат»
         *    с per-page флагом текущей страницы.
         * 5. Fetch PNG (с защитой от race через ``signal``).
         * 6. Создание DOM-структуры: wrapper, img, overlay,
         *    scroll-container.
         * 7. Установка ``img.style.maxWidth = "100%"`` и
         *    ``img.style.height = "auto"`` — защита от flash
         *    гигантского изображения до применения fit-page.
         * 8. Планирование fit-page (при ``img.complete`` — сразу;
         *    иначе — по событию ``load``).
         * 9. Навешивание обработчиков zoom и panning.
         * 10. Опциональный fetch подсветки.
         *
         * Защита от race condition (Фаза 7, ADR-007, шаг 4b):
         *   Все ``fetch`` получают ``signal`` вкладки. При смене
         *   страницы/режима ``resetAbortController`` прерывает
         *   pending fetch; ``signal.aborted`` — единый guard.
         *
         * @param {number} pageNumber — номер страницы (0-based).
         * @param {Object} options — параметры вкладки
         *   (``{termsByPage: {pageNumber: [terms]}}``).
         * @param {AbortSignal} signal — сигнал ``AbortController``
         *   вкладки. Может быть ``undefined`` (fallback без отмены).
         */
        self.renderPage = function (pageNumber, options, signal) {
            var record = window.DDSApp && window.DDSApp.getDocumentRecord
                ? window.DDSApp.getDocumentRecord(docId) : null;
            self._readingMode = !!(record && record.readingMode);
            var saved = window.DdsViewerState
                ? window.DdsViewerState.get(docId, "pdf", "") : null;
            var samePage = !!(saved && saved.page === pageNumber);
            self._fitMode = saved && saved.fitMode ? saved.fitMode : "width";
            if (samePage) {
                self._zoom = Number.isFinite(saved.zoom) ? saved.zoom : self._zoom;
                self._panX = Number.isFinite(saved.panX) ? saved.panX : 0;
                self._panY = Number.isFinite(saved.panY) ? saved.panY : 0;
            } else {
                self._panX = 0;
                self._panY = 0;
                if (saved && saved.fitMode === "custom" && Number.isFinite(saved.zoom)) {
                    self._zoom = saved.zoom;
                } else {
                    self._zoom = 1.0;
                }
            }
            self._page = pageNumber;
            self._userZoomed = self._fitMode === "custom";
            self._fitWidthPending = self._fitMode === "width";
            self._fitPagePending = self._fitMode === "page";

            self._releaseBlob();

            var container = document.getElementById("doc-text-" + docId);
            if (!container) return;
            self._container = container;
            container.innerHTML = '<div class="page-render-skeleton"></div>';

            // Синхронизация чекбокса «Ротация координат» с per-page
            // состоянием до запроса подсветки. Чекбокс создаётся
            // в app.js::openDocumentTab.
            _updateTransformCheckboxState(docId, pageNumber, options);

            var url = "/api/documents/" + encodeURIComponent(docId) +
                "/pages/" + pageNumber + "/render?dpi=" + DEFAULT_RENDER_DPI +
                "&render_rev=2";

            fetch(url, { signal: signal })
                .then(function (response) {
                    // Прерывание через AbortController — тихий выход.
                    if (signal && signal.aborted) return null;
                    if (!response.ok) {
                        var err = new Error("render_error");
                        err.status = response.status;
                        throw err;
                    }
                    return response.blob();
                })
                .then(function (blob) {
                    if (blob === null) return;
                    if (signal && signal.aborted) return;

                    self._blobUrl = URL.createObjectURL(blob);

                    var rec = window.DDSApp.getDocumentRecord(docId);
                    var fname = rec ? rec.fileName : docId;

                    var wrapper = document.createElement("div");
                    wrapper.className = "page-render-wrapper";

                    var img = document.createElement("img");
                    img.className = "page-render-image";
                    img.src = self._blobUrl;
                    img.alt = "Страница " + (pageNumber + 1) +
                        " документа " + fname;
                    // Асинхронное декодирование: большие PNG (A0 @ 300 dpi)
                    // не блокируют главный поток браузера при декодировании.
                    img.decoding = "async";
                    img.draggable = false;
                    // Защита от flash гигантского изображения до применения
                    // fit-page. Снимается в _applyZoom.
                    img.style.maxWidth = "100%";
                    img.style.height = "auto";

                    var overlay = document.createElement("div");
                    overlay.className = "page-render-overlay";

                    wrapper.appendChild(img);
                    wrapper.appendChild(overlay);

                    var scroll = document.createElement("div");
                    scroll.className = "page-render-container";
                    scroll.tabIndex = 0;
                    scroll.appendChild(wrapper);

                    container.innerHTML = "";
                    container.appendChild(scroll);

                    self._img = img;
                    self._wrapper = wrapper;
                    self._overlay = overlay;
                    self._scroll = scroll;
                    scroll.classList.toggle("is-reading", !!self._readingMode);

                    // Планирование fit-page.
                    var applyInitialZoomOnce = function () {
                        if (img.naturalWidth <= 0) return;
                        if (self._fitMode === "width" && self._fitWidthPending) {
                            self._zoom = self._computeFitWidthZoom(scroll, img);
                            self._fitWidthPending = false;
                        } else if (self._fitMode === "page" && self._fitPagePending) {
                            self._zoom = self._computeFitPageZoom(scroll, img);
                            self._fitPagePending = false;
                        } else if (self._fitMode === "custom") {
                            self._userZoomed = true;
                        } else {
                            return;
                        }
                        self._applyPanOffset();
                        self._applyZoom();
                        self._saveViewState();
                    };

                    if (img.complete && img.naturalWidth > 0) {
                        // Изображение уже декодировано (редкий случай для
                        // blob URL, но защищаемся).
                        applyInitialZoomOnce();
                    } else {
                        img.addEventListener(
                            "load", applyInitialZoomOnce, { once: true }
                        );
                    }

                    self._installWheelHandler(scroll);
                    self._installPanHandler(scroll);
                    self._installResizeObserver(scroll);

                    var terms = (options && options.termsByPage &&
                        options.termsByPage[pageNumber]) || [];
                    if (terms.length > 0) {
                        self._fetchAndApplyHighlights(pageNumber, terms, signal);
                    }
                })
                .catch(function (error) {
                    // Прерывание через AbortController — тихий выход.
                    if (error.name === "AbortError") return;
                    if (signal && signal.aborted) return;
                    if (error.status === 503) {
                        self._fallbackToThumbnail(pageNumber, signal);
                    } else if (error.status === 500 || error.status === 504) {
                        self._fallbackToText(pageNumber, signal);
                    } else if (error.status === 413 || error.status === 422) {
                        self._fallbackToText(pageNumber, signal);
                    } else {
                        container.innerHTML =
                            '<div class="alert alert--error">' +
                            "Не удалось отрисовать страницу." +
                            "</div>";
                    }
                });
        };

        /**
         * Загружает подсветку и применяет её к overlay.
         *
         * Формирует тело запроса, включая опциональное поле
         * ``apply_transform`` на основе per-page флага трансформации:
         *
         * - Если для страницы установлено явное значение
         *   (``self._transformByPage[pageNumber]`` — boolean),
         *   оно передаётся как ``apply_transform``.
         * - Если значение не установлено (сервер ещё не отвечал),
         *   поле не передаётся — сервер выполнит авто-диагностику.
         *
         * После получения ответа:
         * - Проверяет актуальность: если вкладка уже показывает
         *   другую страницу (``rec.page !== pageNumber``) — выход
         *   без применения. Это единственная защита от применения
         *   устаревшего ответа для случая ``refreshHighlights``,
         *   где ``signal`` не передаётся.
         * - Сохраняет фактическое значение ``data.applied_transform``
         *   в ``self._transformByPage[pageNumber]``.
         * - Синхронизирует чекбокс «Ротация координат» с фактическим
         *   состоянием и уровнем уверенности.
         * - Применяет прямоугольники подсветки к overlay.
         *
         * Параметр ``signal`` (Фаза 7, ADR-007):
         *   Опциональный ``AbortSignal`` вкладки. Если передан —
         *   добавляется в ``fetch`` для отмены запроса при смене
         *   страницы/режима. Если ``undefined`` (например, вызов
         *   из ``refreshHighlights``) — fetch без отмены,
         *   защита от race обеспечивается проверкой
         *   ``rec.page !== pageNumber``.
         *
         * Примечание:
         *     Метод приватный. Для вызова из внешних модулей
         *     (например, ``app.js``) следует использовать публичный
         *     ``refreshHighlights(pageNumber, terms)``.
         *
         * @param {number} pageNumber — номер страницы.
         * @param {Array<string>} terms — термины для поиска.
         * @param {AbortSignal} [signal] — сигнал ``AbortController``
         *   вкладки. Может быть ``undefined`` (fetch без отмены).
         * @private
         */
        self._fetchAndApplyHighlights = function (pageNumber, terms, signal) {
            var body = { terms: terms };
            var saved = self._transformByPage[pageNumber];
            if (typeof saved === "boolean") {
                body.apply_transform = saved;
            }

            fetch(
                "/api/documents/" + encodeURIComponent(docId) +
                "/pages/" + pageNumber + "/highlights",
                {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(body),
                    signal: signal,
                }
            )
                .then(function (r) {
                    // Прерывание через AbortController — тихий выход.
                    if (signal && signal.aborted) return null;
                    if (!r.ok) return null;
                    return r.json();
                })
                .then(function (data) {
                    if (data === null) return;
                    if (signal && signal.aborted) return;

                    // Проверка актуальности: если вкладка уже
                    // показывает другую страницу — результат устарел.
                    // Критично для случая refreshHighlights, где
                    // signal не передаётся (нет отмены fetch).
                    var rec = window.DDSApp.getDocumentRecord(docId);
                    if (rec && rec.page !== pageNumber) return;

                    // Сохраняем фактическое значение трансформации
                    // для страницы (для последующих запросов и
                    // переключения режима).
                    self._transformByPage[pageNumber] = data.applied_transform;

                    // Синхронизируем чекбокс с фактическим состоянием.
                    _syncTransformCheckbox(
                        docId,
                        pageNumber,
                        data.applied_transform,
                        data.transform_confidence
                    );

                    self._applyHighlights(data.highlights || []);
                })
                .catch(function (err) {
                    // Прерывание через AbortController — тихий выход.
                    if (err.name === "AbortError") return;
                    console.warn("Highlights fetch failed:", err);
                });
        };

        /**
         * Применяет список прямоугольников подсветки к overlay.
         *
         * @param {Array<Object>} highlights — массив
         *   ``{x, y, w, h, term}`` в нормализованных координатах.
         * @private
         */
        self._applyHighlights = function (highlights) {
            if (!self._overlay) return;
            self._overlay.innerHTML = "";
            for (var i = 0; i < highlights.length; i++) {
                var h = highlights[i];
                var div = document.createElement("div");
                div.className = "page-render-highlight";
                div.style.left = (h.x * 100).toFixed(4) + "%";
                div.style.top = (h.y * 100).toFixed(4) + "%";
                div.style.width = (h.w * 100).toFixed(4) + "%";
                div.style.height = (h.h * 100).toFixed(4) + "%";
                if (h.term) div.title = h.term;
                self._overlay.appendChild(div);
            }
        };

        /**
         * Устанавливает обработчик ``wheel`` для zoom через
         * ``колесо мыши``.
         *
         * Опция ``{passive: false}`` обязательна: без неё
         * ``e.preventDefault()`` не остановит нативный browser zoom.
         *
         * @param {HTMLElement} scroll — контейнер прокрутки рендера.
         * @private
         */
        self._installWheelHandler = function (scroll) {
            scroll.addEventListener("wheel", function (e) {
                if (self._readingMode && !e.ctrlKey) return;
                e.preventDefault();
                var factor = e.deltaY > 0 ? 0.9 : 1.1;
                self.setZoomAt(self._zoom * factor, e.clientX, e.clientY);
            }, { passive: false });
        };

        /**
         * Устанавливает обработчики панорамирования правой кнопкой
         * мыши.
         *
         * Операции:
         * +---+-----------------------------------------------------+
         * | № | Описание                                            |
         * +===+=====================================================+
         * | 1 | ``contextmenu`` на ``scroll`` — подавляет системное |
         * |   | контекстное меню на области рендера.                |
         * +---+-----------------------------------------------------+
         * | 2 | ``mousedown`` (button === 2) — старт drag;          |
         * |   | сохранение начальных координат и позиции скролла;   |
         * |   | добавление ``.is-panning``; подписка на             |
         * |   | ``mousemove``/``mouseup`` на ``document``.          |
         * +---+-----------------------------------------------------+
         * | 3 | ``mousemove`` — обновление ``scrollLeft``/          |
         * |   | ``scrollTop`` инкрементально относительно           |
         * |   | начальной позиции.                                  |
         * +---+-----------------------------------------------------+
         * | 4 | ``mouseup`` (button === 2) — завершение drag;       |
         * |   | снятие класса и слушателей.                         |
         * +---+-----------------------------------------------------+
         *
         * Слушатели ``mousemove``/``mouseup`` навешиваются на
         * ``document``, чтобы панорамирование продолжалось при
         * выходе курсора за пределы контейнера. Ссылки на функции
         * сохраняются в ``self._panMoveHandler`` и
         * ``self._panUpHandler`` для снятия в ``cleanup``.
         *
         * @param {HTMLElement} scroll — контейнер прокрутки рендера.
         * @private
         */
        self._installPanHandler = function (scroll) {
            var isPanning = false;
            var startX = 0;
            var startY = 0;
            var scrollTargets = [];

            function findScrollableTargets() {
                // PDF has a fixed opaque viewport; no scrollbar is visible.
                // Panning must always move this viewport, not an ancestor.
                return [{
                    element: scroll,
                    left: scroll.scrollLeft,
                    top: scroll.scrollTop
                }];
            }

            var onMouseMove = function (e) {
                if (!isPanning) return;
                var dx = e.clientX - startX;
                var dy = e.clientY - startY;
                for (var i = 0; i < scrollTargets.length; i++) {
                    var target = scrollTargets[i];
                    if (self._readingMode) {
                        target.element.scrollLeft = target.left - dx;
                        target.element.scrollTop = target.top - dy;
                        continue;
                    }
                    // Canvas mode always uses the same transform-based free
                    // pan as DWG, including when the page is larger than the
                    // viewport. Native scroll clamps at an edge and makes the
                    // opposite side stick to the canvas border.
                    self._panX = self._panStartX + dx;
                    self._panY = self._panStartY + dy;
                }
                if (!self._readingMode) {
                    self._fitMode = "custom";
                    self._userZoomed = true;
                    self._applyPanOffset();
                    self._saveViewState();
                }
            };

            var onMouseUp = function (e) {
                if (e.type !== "pointercancel" && e.button !== 0 && e.button !== 2) return;
                if (!isPanning) return;
                isPanning = false;
                scrollTargets = [];
                scroll.classList.remove("is-panning");
                if (scroll.hasPointerCapture && scroll.hasPointerCapture(
                    self._panPointerId)) {
                    scroll.releasePointerCapture(self._panPointerId);
                }
                self._panPointerId = null;
                window.removeEventListener("pointermove", onMouseMove, true);
                window.removeEventListener("pointerup", onMouseUp, true);
                window.removeEventListener("pointercancel", onMouseUp, true);
                // Снимаем выделение, которое могло начаться до drag.
                window.getSelection && window.getSelection().removeAllRanges();
            };

            // Подавление системного контекстного меню на рендере.
            scroll.addEventListener("contextmenu", function (e) {
                e.preventDefault();
            });

            // Pointer capture keeps the drag alive even when the page is
            // moved under the cursor or the cursor leaves the viewport.
            scroll.addEventListener("pointerdown", function (e) {
                if (e.button !== 0 && e.button !== 2) return;
                if (e.target && e.target.closest("button, a, input, select")) return;
                e.preventDefault();
                isPanning = true;
                startX = e.clientX;
                startY = e.clientY;
                self._panStartX = self._panX;
                self._panStartY = self._panY;
                self._panPointerId = e.pointerId;
                scrollTargets = findScrollableTargets(scroll);
                scroll.classList.add("is-panning");
                if (window.getSelection) window.getSelection().removeAllRanges();
                window.addEventListener("pointermove", onMouseMove, true);
                window.addEventListener("pointerup", onMouseUp, true);
                window.addEventListener("pointercancel", onMouseUp, true);
            });

            // Запрет drag-and-drop изображения, который мешает pan.
            scroll.addEventListener("dragstart", function (e) {
                e.preventDefault();
            });

            // Сохраняем ссылки для снятия в cleanup.
            self._panMoveHandler = onMouseMove;
            self._panUpHandler = onMouseUp;
        };

        /**
         * Applies the canvas free-pan offset for both axes.
         * Canvas mode never falls back to native scroll: scrolling clamps at
         * an edge and makes the opposite side of the page stick to the border.
         *
         * @private
         */
        self._applyPanOffset = function () {
            if (!self._wrapper) return;
            self._wrapper.style.transform =
                "translate(" + self._panX + "px, " + self._panY + "px)";
            self._wrapper.dataset.pdfPanX = String(self._panX);
            self._wrapper.dataset.pdfPanY = String(self._panY);
        };

        /**
         * Returns a stable, testable snapshot of the PDF viewport.
         *
         * The values describe state after CSS layout, not intermediate
         * drag/zoom values. Tests use this instead of inferring the view
         * from scroll offsets, which are not used in canvas mode.
         */
        self.getViewState = function () {
            if (!self._img || !self._scroll) return null;
            var ir = self._img.getBoundingClientRect();
            var sr = self._scroll.getBoundingClientRect();
            return {
                zoom: self._zoom,
                panX: self._panX,
                panY: self._panY,
                imageWidth: self._img.offsetWidth,
                imageHeight: self._img.offsetHeight,
                viewportWidth: self._scroll.clientWidth,
                viewportHeight: self._scroll.clientHeight,
                imageLeft: ir.left,
                imageTop: ir.top,
                viewportLeft: sr.left,
                viewportTop: sr.top,
            };
        };

        /**
         * Captures the document point currently at the viewport centre.
         * Coordinates are natural image pixels, independent of pan/scroll.
         *
         * @returns {{x: number, y: number}|null}
         * @private
         */
        self._viewportCenterPoint = function () {
            if (!self._img || !self._scroll) return null;
            var ir = self._img.getBoundingClientRect();
            var sr = self._scroll.getBoundingClientRect();
            if (!isFinite(self._zoom) || self._zoom <= 0) return null;
            return {
                x: (sr.left + sr.width / 2 - ir.left) / self._zoom,
                y: (sr.top + sr.height / 2 - ir.top) / self._zoom,
            };
        };

        /**
         * Places a natural image point at the viewport centre in the current
         * mode (transform in canvas mode, native scroll in reading mode).
         *
         * @param {{x: number, y: number}|null} point
         * @private
         */
        self._placeViewportCenterPoint = function (point) {
            if (!point || !self._img || !self._scroll) return;
            var ir = self._img.getBoundingClientRect();
            var sr = self._scroll.getBoundingClientRect();
            var px = ir.left + point.x * self._zoom;
            var py = ir.top + point.y * self._zoom;
            if (self._readingMode) {
                var scroll = self._scroll;
                scroll.scrollLeft += px - (sr.left + sr.width / 2);
                scroll.scrollTop += py - (sr.top + sr.height / 2);
                return;
            }
            self._panX += (sr.left + sr.width / 2) - px;
            self._panY += (sr.top + sr.height / 2) - py;
            self._applyPanOffset();
        };

        /**
         * Switches the PDF viewport between canvas and reading control.
         *
         * The zoom and the document point at the viewport centre are preserved.
         * Reading mode exposes native vertical scrolling and moves wheel zoom
         * behind Ctrl; canvas mode uses the free-pan transform.
         *
         * @param {boolean} enabled — reading mode state.
         */
        self.setReadingMode = function (enabled) {
            if (self._readingMode === !!enabled) return;
            var point = self._viewportCenterPoint();
            self._readingMode = !!enabled;
            var rec = window.DDSApp && window.DDSApp.getDocumentRecord
                ? window.DDSApp.getDocumentRecord(docId) : null;
            if (rec) rec.readingMode = self._readingMode;
            if (!self._scroll) return;
            var scroll = self._scroll;
            scroll.classList.toggle("is-reading", self._readingMode);
            // Reset the old coordinate system explicitly; leaving a canvas
            // transform in place made reading mode appear pinned to zero.
            self._panX = 0;
            self._panY = 0;
            self._applyPanOffset();
            scroll.scrollLeft = 0;
            scroll.scrollTop = 0;
            self._placeViewportCenterPoint(point);
            document.dispatchEvent(new CustomEvent("dds:reading-mode-change", {
                detail: { docId: docId, enabled: self._readingMode },
            }));
        };

        /**
         * Applies a zoom value without changing the viewport anchor.
         *
         * @param {number} value — target zoom.
         * @private
         */
        self._applyZoomValue = function (value) {
            self._userZoomed = true;
            self._fitMode = "custom";
            self._fitPagePending = false;
            self._fitWidthPending = false;
            self._zoom = Math.max(0.05, Math.min(4.0, value));
            self._applyZoom();
        };

        /**
         * Zooms around the center of the PDF viewport.
         *
         * The +/- controls and programmatic zoom use the viewport center,
         * matching the DWG viewer. Cursor-anchored wheel zoom uses
         * {@link setZoomAt} instead.
         *
         * @param {number} value — target zoom.
         */
        self.setZoom = function (value) {
            if (!self._img || !self._scroll) {
                self._applyZoomValue(value);
                return;
            }
            var rect = self._scroll.getBoundingClientRect();
            self.setZoomAt(
                value,
                rect.left + rect.width / 2,
                rect.top + rect.height / 2
            );
            self._centerScroll();
            self._saveViewState();
        };

        /**
         * Centers the image in the PDF viewport.
         *
         * Canvas mode uses the free-pan transform for both axes, so a page
         * larger than the viewport can still be centered and overscrolled.
         * Reading mode uses native scroll offsets.
         *
         * @private
         */
        self._centerScroll = function () {
            if (!self._img || !self._scroll) return;
            var scroll = self._scroll;
            var sr = scroll.getBoundingClientRect();
            var ir = self._img.getBoundingClientRect();
            if (self._readingMode) {
                var imageTop = ir.top - sr.top + scroll.scrollTop;
                var imageLeft = ir.left - sr.left + scroll.scrollLeft;
                scroll.scrollTop = imageTop + ir.height / 2 - scroll.clientHeight / 2;
                scroll.scrollLeft = imageLeft + ir.width / 2 - scroll.clientWidth / 2;
                return;
            }
            self._panX += (sr.left + sr.width / 2) - (ir.left + ir.width / 2);
            self._panY += (sr.top + sr.height / 2) - (ir.top + ir.height / 2);
            self._applyPanOffset();
        };

        /**
         * Zooms while keeping the document point under the cursor fixed.
         *
         * The image is sized explicitly (not transformed), so after the
         * resize the scroll offset must be corrected by the difference
         * between the requested and actual image origin.
         *
         * @param {number} value — target zoom.
         * @param {number} clientX — cursor viewport X.
         * @param {number} clientY — cursor viewport Y.
         */
        self.setZoomAt = function (value, clientX, clientY) {
            if (!self._img || !self._scroll) {
                self._applyZoomValue(value);
                return;
            }
            var oldZoom = self._zoom;
            if (!isFinite(oldZoom) || oldZoom <= 0) {
                self._applyZoomValue(value);
                return;
            }
            var oldRect = self._img.getBoundingClientRect();
            var anchorX = (clientX - oldRect.left) / oldZoom;
            var anchorY = (clientY - oldRect.top) / oldZoom;
            self._applyZoomValue(value);
            var newRect = self._img.getBoundingClientRect();
            var wantedLeft = clientX - anchorX * self._zoom;
            var wantedTop = clientY - anchorY * self._zoom;
            if (self._readingMode) {
                self._scroll.scrollLeft += newRect.left - wantedLeft;
                self._scroll.scrollTop += newRect.top - wantedTop;
                self._saveViewState();
                return;
            }
            // Transform moves the image with pan in the same direction:
            // positive pan shifts the image right/down. Move it by the
            // delta needed to put the anchor back under the cursor.
            self._panX += wantedLeft - newRect.left;
            self._panY += wantedTop - newRect.top;
            self._applyPanOffset();
            self._saveViewState();
        };

        /**
         * Сбрасывает zoom.
         *
         * Если пользователь ещё не менял zoom вручную
         * (``_userZoomed === false``), применяется fit-page:
         * zoom пересчитывается для текущего изображения и
         * скролл-контейнера. Иначе — сброс к ``1.0`` через
         * ``setZoom``.
         *
         * Примечание:
         * В текстовом режиме (``viewMode === "text"``) вызов не
         * производит видимых изменений: сохранённая ссылка
         * ``_scroll`` может указывать на отсоединённый контейнер,
         * ``clientWidth`` которого равен ``0``. Функция в этом
         * случае сходится к ``_zoom = 1.0`` без визуального
         * эффекта. Это ожидаемое поведение — масштабирование
         * применяется только в режиме рендера.
         */
        self.resetZoom = function () {
            self.fitWidth();
        };

        /**
         * Применяет текущий zoom к изображению через явные
         * пиксельные размеры.
         *
         * Операции:
         * +---+-----------------------------------------------------+
         * | № | Описание                                            |
         * +===+=====================================================+
         * | 1 | Guard: нет ``_img`` или ``_wrapper`` → выход.       |
         * +---+-----------------------------------------------------+
         * | 2 | Guard: ``_zoom`` не конечное число → выход.         |
         * +---+-----------------------------------------------------+
         * | 3 | Чтение ``naturalWidth``/``naturalHeight``.          |
         * |   | Если любое из них ``<= 0`` → выход.                 |
         * +---+-----------------------------------------------------+
         * | 4 | Сброс ``style.maxWidth`` в ``"none"`` — снимает     |
         * |   | защитное ограничение, установленное при создании    |
         * |   | ``<img>`` (использовалось для защиты от flash).     |
         * +---+-----------------------------------------------------+
         * | 5 | Установка ``style.width`` и ``style.height``        |
         * |   | в пикселях: ``natural * _zoom``.                    |
         * +---+-----------------------------------------------------+
         *
         * Примечание:
         * Размеры задаются явно на ``<img>``, а не через
         * ``transform: scale``. Это синхронизирует layout
         * контейнера с визуальным отображением: wrapper
         * (``display: inline-block``) принимает размеры img,
         * overlay (``position: absolute; inset: 0``) растягивается
         * по wrapper, скроллбар пересчитывается корректно.
         *
         * @private
         */
        self._applyZoom = function () {
            if (!self._img || !self._wrapper) return;
            if (!isFinite(self._zoom)) return;
            var naturalW = self._img.naturalWidth;
            var naturalH = self._img.naturalHeight;
            if (naturalW <= 0 || naturalH <= 0) return;

            self._img.style.maxWidth = "none";
            self._img.style.width = (naturalW * self._zoom) + "px";
            self._img.style.height = (naturalH * self._zoom) + "px";
            self._wrapper.dataset.pdfZoom = String(self._zoom);
            self._notifyZoom();
        };

        /**
         * Освобождает текущий blob URL, если он существует.
         * @private
         */
        self._releaseBlob = function () {
            if (self._blobUrl) {
                URL.revokeObjectURL(self._blobUrl);
                self._blobUrl = null;
            }
        };

        /**
         * Показывает 96-dpi thumbnail, если полноразмерный render
         * перегружен (HTTP 503).
         *
         * @param {number} pageNumber — номер страницы.
         * @param {AbortSignal} [signal] — сигнал вкладки.
         * @private
         */
        self._fallbackToThumbnail = function (pageNumber, signal) {
            if (!self._container) return;
            var url = "/api/documents/" + encodeURIComponent(docId) +
                "/pages/" + pageNumber + "/thumbnail";
            fetch(url, { signal: signal })
                .then(function (response) {
                    if (signal && signal.aborted) return null;
                    if (!response.ok) throw new Error("thumbnail_error");
                    return response.blob();
                })
                .then(function (blob) {
                    if (!blob || (signal && signal.aborted) || !self._container) return;
                    self._releaseBlob();
                    self._blobUrl = URL.createObjectURL(blob);
                    var img = document.createElement("img");
                    img.className = "page-render-image";
                    img.src = self._blobUrl;
                    img.alt = "Страница " + (pageNumber + 1) + " (thumbnail)";
                    img.decoding = "async";
                    img.style.maxWidth = "100%";
                    img.style.height = "auto";
                    self._container.innerHTML = "";
                    self._container.appendChild(img);
                    self._img = null;
                    self._wrapper = null;
                    self._overlay = null;
                    self._scroll = null;
                })
                .catch(function () {
                    if (signal && signal.aborted) return;
                    self._fallbackToText(pageNumber, signal);
                });
        };

        /**
         * Переключает вкладку в текстовый режим.
         *
         * Вызывается из ``renderPage`` при получении HTTP 500 или
         * 504. Освобождает blob URL, загружает текстовый слой и
         * обновляет UI переключателя режимов. Значение режима
         * **не** сохраняется в ``localStorage``.
         *
         * Ранний выход при закрытой вкладке:
         * Если пользователь закрыл вкладку до того, как рендер
         * завершился (или упал), ``self._container`` будет ``null``.
         * В этом случае вызов ``_loadPageText`` бессмысленен и
         * приводит к тихому no-op. Явный ранний выход делает
         * это поведение очевидным.
         *
         * Обновление UI делегируется публичному методу
         * ``ViewModeManager.applyTextFallbackState(docId)``, который
         * инкапсулирует переключение активной кнопки и блокировку
         * кнопки «Рендер».
         *
         * Параметр ``signal`` (Фаза 7, ADR-007):
         *   Передаётся в ``_loadPageText`` для отмены fetch текста
         *   при смене страницы/режима. Может быть ``undefined``,
         *   если исходный fetch был без ``AbortController``.
         *
         * @param {number} pageNumber — номер страницы.
         * @param {AbortSignal} [signal] — сигнал ``AbortController``
         *   вкладки. Может быть ``undefined``.
         * @private
         */
        self._fallbackToText = function (pageNumber, signal) {
            // Вкладка закрыта — нечего отрисовывать.
            if (!self._container) return;

            self._releaseBlob();
            DocumentLoader._loadPageText(
                docId, pageNumber, self._container, signal
            );
            ViewModeManager.setMode(docId, "text", { persist: false });
            ViewModeManager.applyTextFallbackState(docId);
        };

        /**
         * Re-fits the page when the PDF viewport changes size.
         *
         * The DWG viewer observes its canvas and refits on resize. The PDF
         * viewport follows the same rule until the user changes zoom.
         *
         * @param {HTMLElement} scroll — ``.page-render-container``.
         * @private
         */
        self._installResizeObserver = function (scroll) {
            if (typeof ResizeObserver !== "function") return;
            if (self._resizeObserver) self._resizeObserver.disconnect();
            self._resizeObserver = new ResizeObserver(function () {
                if (!self._img || !self._scroll) return;
                if (self._fitMode === "width") {
                    self._zoom = self._computeFitWidthZoom(self._scroll, self._img);
                } else if (self._fitMode === "page") {
                    self._zoom = self._computeFitPageZoom(self._scroll, self._img);
                } else {
                    return;
                }
                self._applyZoom();
                self._saveViewState();
            });
            self._resizeObserver.observe(scroll);
        };

        /**
         * Освобождает все ресурсы renderer. Вызывается при
         * закрытии вкладки (``app.js::closeDocumentTab``).
         *
         * Операции:
         * +---+-----------------------------------------------------+
         * | № | Описание                                            |
         * +===+=====================================================+
         * | 1 | Освобождение blob URL.                              |
         * +---+-----------------------------------------------------+
         * | 2 | Снятие обработчиков ``mousemove``/``mouseup`` с     |
         * |   | ``document`` (если drag был активен в момент       |
         * |   | закрытия вкладки).                                  |
         * +---+-----------------------------------------------------+
         * | 3 | Обнуление ссылок на DOM-элементы.                   |
         * +---+-----------------------------------------------------+
         * | 4 | Обнуление карты ``_transformByPage``.               |
         * +---+-----------------------------------------------------+
         *
         * Примечание:
         * Сброс числовых полей (``_zoom``, ``_fitPagePending``,
         * ``_userZoomed``) не производится: renderer удаляется из
         * ``AppState`` сразу после ``cleanup``, и объект становится
         * недостижимым. Обнуление ``_transformByPage`` — симметричная
         * операция: если renderer по какой-то причине переиспользуется,
         * карта трансформаций не должна сохранять устаревшие флаги.
         */
        self.cleanup = function () {
            self._releaseBlob();
            if (self._resizeObserver) {
                self._resizeObserver.disconnect();
                self._resizeObserver = null;
            }

            if (self._panMoveHandler) {
                window.removeEventListener(
                    "pointermove", self._panMoveHandler, true);
                document.removeEventListener("mousemove", self._panMoveHandler);
                self._panMoveHandler = null;
            }
            if (self._panUpHandler) {
                window.removeEventListener(
                    "pointerup", self._panUpHandler, true);
                window.removeEventListener(
                    "pointercancel", self._panUpHandler, true);
                document.removeEventListener("mouseup", self._panUpHandler);
                self._panUpHandler = null;
            }

            self._container = null;
            self._wrapper = null;
            self._overlay = null;
            self._img = null;
            self._scroll = null;
            self._transformByPage = {};
        };

        return self;
    }

    /* ==============================================================
       4. Синхронизация чекбокса «Ротация координат»
       ============================================================== */

    /**
     * Синхронизирует визуальное состояние чекбокса «Ротация координат»
     * с per-page флагом трансформации.
     *
     * Вызывается в ``renderPage`` **до** запроса подсветки. Это
     * гарантирует, что при переходе на новую страницу чекбокс:
     *
     * - отражает сохранённое значение ``_transformByPage[page]``,
     *   если оно установлено (пользователь уже переключал или
     *   сервер отвечал ранее);
     * - сброшен в состояние «Определяется…» (``disabled``), если
     *   значение ещё не установлено;
     * - отключён (``disabled``), если у страницы нет терминов для
     *   подсветки — в этом случае запрос ``/highlights`` не будет
     *   отправлен.
     *
     * Операции:
     * +----+----------------------------------------------------+
     * | №  | Описание                                           |
     * +====+====================================================+
     * | 1  | Поиск чекбокса по id ``doc-transform-{docId}``.    |
     * |    | Если не найден — выход.                            |
     * +----+----------------------------------------------------+
     * | 2  | Получение списка терминов для страницы через       |
     * |    | ``options.termsByPage[pageNumber]``.               |
     * +----+----------------------------------------------------+
     * | 3  | Если терминов нет:                                 |
     * |    | a. ``disabled = true``, ``checked = false``;       |
     * |    | b. ``title`` — пояснение;                          |
     * |    | c. выход.                                          |
     * +----+----------------------------------------------------+
     * | 4  | Получение сохранённого значения через              |
     * |    | ``renderer.getTransformForPage(pageNumber)``.      |
     * +----+----------------------------------------------------+
     * | 5  | Если значение — boolean:                           |
     * |    | a. ``checked = saved``, ``disabled = false``;      |
     * |    | b. ``title`` — «Ручное управление».                |
     * +----+----------------------------------------------------+
     * | 6  | Иначе (сервер ещё не отвечал):                     |
     * |    | a. ``checked = false``, ``disabled = true``;       |
     * |    | b. ``title`` — «Определяется…».                    |
     * +----+----------------------------------------------------+
     *
     * @param {string} docId — идентификатор документа.
     * @param {number} pageNumber — номер страницы (0-based).
     * @param {Object} options — параметры вкладки
     *   (``{termsByPage: {pageNumber: [terms]}}``).
     * @private
     */
    function _updateTransformCheckboxState(docId, pageNumber, options) {
        var cb = document.getElementById("doc-transform-" + docId);
        if (!cb) return;

        var terms = (options && options.termsByPage &&
            options.termsByPage[pageNumber]) || [];
        if (terms.length === 0) {
            window.DdsControlState.setChecked(cb, false, {
                disabled: true,
                title: "Подсветка не запрашивалась для этой страницы — нет совпадений.",
            });
            return;
        }

        var rec = window.DDSApp.getDocumentRecord(docId);
        var saved = rec && rec.renderer &&
            rec.renderer.getTransformForPage(pageNumber);

        if (typeof saved === "boolean") {
            window.DdsControlState.setChecked(cb, saved, {
                disabled: false,
                title: "Ручное управление коррекцией координат.",
            });
        } else {
            window.DdsControlState.setChecked(cb, false, {
                disabled: true,
                title: "Определяется…",
            });
        }
    }

    /**
     * Синхронизирует чекбокс «Ротация координат» с фактическим
     * состоянием, возвращённым сервером в ответе ``/highlights``.
     *
     * Вызывается из ``PageRenderer._fetchAndApplyHighlights`` после
     * получения ответа. Устанавливает флаг и уровень уверенности,
     * а также формирует всплывающую подсказку с пояснением.
     *
     * Операции:
     * +----+----------------------------------------------------+
     * | №  | Описание                                           |
     * +====+====================================================+
     * | 1  | Проверка, что ответ относится к текущей странице    |
     * |    | вкладки (``rec.page === pageNumber``). Если нет —   |
     * |    | выход.                                              |
     * +----+----------------------------------------------------+
     * | 2  | Поиск чекбокса по id. Если не найден — выход.       |
     * +----+----------------------------------------------------+
     * | 3  | Установка ``disabled = false`` и                    |
     * |    | ``checked = !!applied``.                            |
     * +----+----------------------------------------------------+
     * | 4  | Установка ``title`` в зависимости от ``confidence``:|
     * |    | a. ``"high"`` — высокая уверенность;                |
     * |    | b. ``"medium"`` — средняя уверенность;              |
     * |    | c. ``"manual"`` — ручное управление;                |
     * |    | d. ``"rotation"`` — автоповорот страницы;           |
     * |    | e. иначе — аномалия не обнаружена.                  |
     * +----+----------------------------------------------------+
     *
     * Примечание (Фаза 7, ADR-007, шаг 4b):
     *   Ранее проверка включала ``seq !== window.DDSApp.getLoadSeq(docId)``.
     *   После удаления ``_seq`` актуальность ответа для текущей
     *   страницы проверяется через ``rec.page !== pageNumber``.
     *
     * @param {string} docId — идентификатор документа.
     * @param {number} pageNumber — номер страницы (0-based).
     * @param {boolean} applied — фактически применённая трансформация.
     * @param {string} confidence — уровень уверенности диагностики
     *   (``"high"`` / ``"medium"`` / ``"none"`` / ``"manual"`` /
     *   ``"rotation"``).
     * @private
     */
    function _syncTransformCheckbox(docId, pageNumber, applied, confidence) {
        // Проверка, что ответ относится к текущей странице.
        var rec = window.DDSApp.getDocumentRecord(docId);
        if (rec && rec.page !== pageNumber) return;

        var cb = document.getElementById("doc-transform-" + docId);
        if (!cb) return;

        var title;
        if (confidence === "high") {
            title = "Аномалия системы координат (высокая уверенность). " +
                "Коррекция включена автоматически.";
        } else if (confidence === "medium") {
            title = "Возможна аномалия системы координат (средняя уверенность). " +
                "Автокоррекция не применена; включите вручную при необходимости.";
        } else if (confidence === "manual") {
            title = "Ручное управление коррекцией координат.";
        } else if (confidence === "rotation") {
            title = "Страница повёрнута (90/180/270°); " +
                "координаты подсветки пересчитаны автоматически.";
        } else {
            title = "Аномалия системы координат не обнаружена.";
        }
        window.DdsControlState.setChecked(cb, !!applied, {
            disabled: false,
            title: title,
        });
    }

    /* ==============================================================
       5. Управление режимом просмотра (рендер ↔ текст)
       ============================================================== */

    /**
     * Менеджер режима просмотра документа.
     *
     * Режимы:
     * - ``"render"`` — растровый рендер страницы с подсветкой.
     * - ``"text"`` — текстовый слой страницы.
     *
     * Per-tab состояние режима хранится в
     * ``AppState.openDocuments[i].viewMode`` (доступ через
     * ``window.DDSApp``). Глобальный дефолт для новых вкладок — в
     * ``localStorage`` под ключом ``dds-doc-view-mode``.
     *
     * Переключатель UI:
     * Каждая вкладка документа содержит контейнер
     * ``#doc-view-switch-{docId}``, в который через
     * ``installSwitcher`` вставляются кнопки «Рендер» и «Текст».
     * Активная кнопка помечается классом ``active``, заблокированная
     * (после fallback) — атрибутом ``disabled`` и классом
     * ``page-render-switch-disabled``.
     *
     * Публичный API для внешних модулей:
     * ``applyTextFallbackState(docId)`` — применяет состояние
     * fallback: активна кнопка «Текст», кнопка «Рендер»
     * заблокирована. Инкапсулирует вызов приватного ``_setActive``
     * и установку ``disabled`` на кнопку «Рендер». Вызывается из
     * ``PageRenderer._fallbackToText``.
     *
     * Операции:
     * +----------------------------------+----------------------------------+
     * | Метод                            | Описание                         |
     * +==================================+==================================+
     * | ``getDefault()``                 | Дефолт из localStorage.          |
     * +----------------------------------+----------------------------------+
     * | ``getMode(docId)``               | Режим активной вкладки.          |
     * +----------------------------------+----------------------------------+
     * | ``setMode(docId, mode, opts)``   | Установка режима.                |
     * +----------------------------------+----------------------------------+
     * | ``installSwitcher(el, docId)``   | Рендеринг переключателя.         |
     * +----------------------------------+----------------------------------+
     * | ``applyTextFallbackState(docId)``| Fallback-состояние UI (публичный).|
     * +----------------------------------+----------------------------------+
     * | ``_setActive(el, mode)``         | Активная кнопка (приватный).     |
     * +----------------------------------+----------------------------------+
     */
    // ViewModeManager выделен в document_view_mode.js.
    var ViewModeManager = window.ViewModeManager;

    /* ==============================================================
       6. Загрузка данных документа
       ============================================================== */

    /**
     * Загрузчик данных документа.
     *
     * Загружает метаданные и содержимое страницы документа через
     * REST API и рендерит содержимое во вкладке документа. Режим
     * рендеринга определяется ``ViewModeManager.getMode(docId)``.
     *
     * Координация асинхронных операций (Фаза 7, ADR-007, шаг 4b):
     *
     *   Единственный механизм защиты от race condition —
     *   ``AbortController`` вкладки. Перед началом загрузки
     *   вызывается ``resetAbortController(docId)``: предыдущий
     *   контроллер прерывается (``abort()``), pending fetch
     *   отменяются с ``AbortError``. Создаётся свежий контроллер,
     *   его ``signal`` передаётся во все ``fetch`` текущей загрузки.
     *
     *   ``AbortError`` в ``.catch`` — тихий выход (прерывание
     *   сознательное, не ошибка).
     *
     *   До Фазы 7 защита обеспечивалась счётчиком ``_seq``.
     *   Удалён в шаге 4b после подтверждения стабильности
     *   ``AbortController``.
     *
     * Окно ``pageCount === undefined``:
     * Между первым и вторым вызовом ``updateDocumentRecord``
     * в ``loadDocument`` есть окно (~100–500 мс), когда
     * ``rec.pageCount`` ещё не установлен. Если в этом окне
     * пользователь кликнет по чекбоксу «Навигация по всем страницам»,
     * ``refreshNavigation`` тихо выйдет (нет ``pageCount``).
     * Навигация отрисуется автоматически по завершении
     * ``loadDocument`` с актуальным значением ``navAllPages``.
     *
     * Операции:
     * +----------------------------------+----------------------------------+
     * | Метод                            | Описание                         |
     * +==================================+==================================+
     * | ``loadDocument(docId, fileName,  | Загрузка метаданных и содержимого|
     * | pageNumber, options, renderer)`` | страницы, рендеринг.             |
     * +----------------------------------+----------------------------------+
     * | ``_loadPageText(docId, pageNumber,| Загрузка текста страницы и его  |
     * | textContainer, signal)``         | рендеринг.                       |
     * +----------------------------------+----------------------------------+
     * | ``refreshNavigation(docId)``     | Перерисовка пагинации без        |
     * |                                  | перезагрузки содержимого.        |
     * +----------------------------------+----------------------------------+
     */
    // DocumentLoader выделен в document_loader.js.
    var DocumentLoader = window.DocumentLoader;

    /* ==============================================================
       7. Экспорт для внешних модулей
       ============================================================== */

    function createPageRenderer(docId) {
        if (window.DdsPdfViewport && window.DdsPdfViewport.isEnabled()) {
            return window.DdsPdfViewport.createRenderer(
                docId, function () { return createRasterPageRenderer(docId); }
            );
        }
        return createRasterPageRenderer(docId);
    }

    if (typeof window !== "undefined") {
        window.DocumentRenderer = DocumentRenderer;
        window.createPageRenderer = createPageRenderer;
        window.DdsDocumentTransform = {
            update: _updateTransformCheckboxState,
            sync: _syncTransformCheckbox,
        };
    }
})();
