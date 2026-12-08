/**
 * Загрузчик данных документа DDS.
 *
 * Выделен из document.js; использует window.DDSApp и глобальные
 * DocumentRenderer/DocumentUtils/ViewModeManager, загружаемые
 * основным модулем.
 */
(function () {
    "use strict";

    var DocumentLoader = {

        _metadataCache: new Map(),

        /**
         * Загружает данные документа через API.
         *
         * Последовательность:
         * 1. Сброс ``AbortController`` вкладки: pending fetch
         *    предыдущей загрузки прерываются, создаётся свежий
         *    контроллер, его ``signal`` используется ниже.
         * 2. Обновление записи вкладки (page, options, renderer).
         * 3. Запрос метаданных.
         * 4. Установка ``pageCount`` в записи вкладки.
         * 5. Рендеринг метаданных.
         * 6. Рендеринг содержимого в зависимости от режима
         *    (``renderer.renderPage`` или ``_loadPageText``).
         * 7. Рендеринг навигации.
         *
         * Защита от race condition (Фаза 7, ADR-007, шаг 4b):
         *   Все ``fetch`` получают ``signal`` от свежего
         *   ``AbortController`` (шаг 1). При смене страницы или
         *   режима вызывается ``resetAbortController``, pending
         *   fetch прерываются. ``signal.aborted`` — единый guard.
         *
         * @param {string} docId — Идентификатор документа.
         * @param {string} fileName — Отображаемое имя файла.
         * @param {number} pageNumber — Номер страницы (0-based).
         * @param {Object} [options] — параметры вкладки
         *   (``{termsByPage: {...}}``).
         * @param {Object} [renderer] — существующий ``PageRenderer``
         *   вкладки. Если не передан — создаётся через
         *   ``window.createPageRenderer(docId)``.
         */
        loadDocument: function (docId, fileName, pageNumber, options, renderer) {
            options = options || {};
            renderer = renderer ||
                window.DDSApp.ensureRenderer(docId) ||
                window.createPageRenderer(docId);

            var metaContainer = document.getElementById("doc-meta-" + docId);
            var navContainer = document.getElementById("doc-nav-" + docId);
            var textContainer = document.getElementById("doc-text-" + docId);

            // Шаг 1: Сброс AbortController. Прерывает pending fetch
            // предыдущей загрузки (PNG, highlights, текст), создаёт
            // свежий контроллер. Сигнал от него передаётся во все
            // fetch текущей загрузки.
            var controller = window.DDSApp.resetAbortController(docId);
            var signal = controller ? controller.signal : undefined;

            // DWG mode is owned by the embedded workspace; do not fetch
            // PDF metadata or text for it.
            var requestedMode = window.ViewModeManager.getMode(docId);
            if (requestedMode === "dwg" && window.DdsWorkspace) {
                window.DdsWorkspace.activateDwg(docId);
                return;
            }
            if (requestedMode === "native" && window.DdsWorkspace) {
                window.DdsWorkspace.showNative(docId);
                return;
            }
            if (window.DdsWorkspace) window.DdsWorkspace.showPdf(docId);

            // Шаг 2: Обновление записи вкладки.
            window.DDSApp.updateDocumentRecord(docId, {
                page: pageNumber,
                options: options,
                renderer: renderer,
            });

            var cachedDoc = DocumentLoader._metadataCache.get(docId);
            var metadataRequest = cachedDoc
                ? Promise.resolve(cachedDoc)
                : fetch(
                    "/api/documents/" + encodeURIComponent(docId),
                    { signal: signal }
                ).then(function (r) {
                    // Прерывание через AbortController — тихий выход.
                    if (signal && signal.aborted) return null;
                    if (!r.ok) throw new Error("Документ не найден");
                    return r.json();
                });

            metadataRequest
                .then(function (doc) {
                    if (doc === null) return;
                    if (signal && signal.aborted) return;
                    DocumentLoader._metadataCache.set(docId, doc);
                    while (DocumentLoader._metadataCache.size > 200) {
                        DocumentLoader._metadataCache.delete(
                            DocumentLoader._metadataCache.keys().next().value
                        );
                    }

                    // Сохраняем pageCount для refreshNavigation.
                    window.DDSApp.updateDocumentRecord(docId, {
                        pageCount: doc.page_count,
                    });

                    DocumentRenderer.renderMetadata(metaContainer, doc);

                    var viewMode = ViewModeManager.getMode(docId);
                    if (viewMode === "dwg" && window.DdsWorkspace) {
                        window.DdsWorkspace.activateDwg(docId);
                        return;
                    }
                    if (viewMode === "native" && window.DdsWorkspace) {
                        window.DdsWorkspace.showNative(docId);
                        return;
                    }
                    if (viewMode === "render") {
                        renderer.renderPage(pageNumber, options, signal);
                    } else {
                        // Освобождаем blob URL от предыдущего рендера,
                        // если он был: при переключении render → text
                        // blob остаётся в памяти до следующего рендера.
                        if (renderer && typeof renderer.releaseBlob === "function") {
                            renderer.releaseBlob();
                        }
                        DocumentLoader._loadPageText(
                            docId, pageNumber, textContainer, signal
                        );
                    }

                    DocumentRenderer.renderPageNavigation(
                        navContainer, docId, fileName, pageNumber, doc.page_count
                    );
                })
                .catch(function (error) {
                    // Прерывание через AbortController — тихий выход.
                    if (error.name === "AbortError") return;
                    if (signal && signal.aborted) return;
                    if (textContainer) {
                        textContainer.innerHTML =
                            '<div class="alert alert--error">' +
                            "Ошибка загрузки: " +
                            DocumentUtils.escapeHtml(error.message) +
                            "</div>";
                    }
                });
        },

        /**
         * Перерисовывает пагинацию вкладки без перезагрузки
         * содержимого страницы.
         *
         * Вызывается из ``app.js`` при изменении чекбокса
         * «Навигация по всем страницам». Использует ``pageCount``
         * из записи вкладки; если ``pageCount`` ещё не установлен
         * (метаданные в полёте), метод выходит без ошибок —
         * навигация отрисуется автоматически по завершении
         * ``loadDocument``.
         *
         * Операции:
         * +---+-----------------------------------------------------+
         * | № | Описание                                            |
         * +===+=====================================================+
         * | 1 | Получение записи вкладки. Если нет — выход.         |
         * +---+-----------------------------------------------------+
         * | 2 | Проверка ``rec.pageCount``. Если не задан или       |
         * |   | ``<= 0`` — выход.                                   |
         * +---+-----------------------------------------------------+
         * | 3 | Получение контейнера ``doc-nav-{docId}``. Если нет  |
         * |   | — выход.                                            |
         * +---+-----------------------------------------------------+
         * | 4 | Вызов ``DocumentRenderer.renderPageNavigation``.    |
         * +---+-----------------------------------------------------+
         *
         * Примечание:
         * Метод публичный — вызывается из ``app.js`` (обработчик
         * чекбокса). Не имеет префикса ``_``.
         *
         * @param {string} docId — Идентификатор документа.
         */
        refreshNavigation: function (docId) {
            var rec = window.DDSApp.getDocumentRecord(docId);
            if (!rec) return;
            if (!rec.pageCount || rec.pageCount <= 0) return;

            var navContainer = document.getElementById("doc-nav-" + docId);
            if (!navContainer) return;

            DocumentRenderer.renderPageNavigation(
                navContainer, docId, rec.fileName, rec.page, rec.pageCount
            );
        },

        /**
         * Загружает текстовый слой страницы и рендерит его.
         *
         * Последовательность:
         * 1. Показ скелетона.
         * 2. Fetch ``GET /api/documents/{id}/pages/{n}``.
         * 3. Проверка ``signal`` (при наличии).
         * 4. Рендеринг текста через ``DocumentRenderer.renderPageText``.
         *
         * Защита от race condition (Фаза 7, ADR-007, шаг 4b):
         *   Проверка ``signal.aborted`` — единственный guard.
         *   Параметр ``signal`` опционален: если ``undefined``
         *   (например, вызвано из ``_fallbackToText`` при уже
         *   прерванной загрузке), fetch работает без отмены.
         *
         * @param {string} docId — Идентификатор документа.
         * @param {number} pageNumber — Номер страницы (0-based).
         * @param {HTMLElement} textContainer — Контейнер для текста.
         * @param {AbortSignal} [signal] — Сигнал ``AbortController``
         *   вкладки. Может быть ``undefined`` (fetch без отмены).
         */
        _loadPageText: function (docId, pageNumber, textContainer, signal) {
            if (!textContainer) return;
            textContainer.innerHTML = '<div class="page-render-skeleton"></div>';

            fetch(
                "/api/documents/" + encodeURIComponent(docId) +
                "/pages/" + pageNumber,
                { signal: signal }
            )
                .then(function (r) {
                    // Прерывание через AbortController — тихий выход.
                    if (signal && signal.aborted) return null;
                    if (!r.ok) throw new Error("Страница не найдена");
                    return r.json();
                })
                .then(function (pageData) {
                    if (pageData === null) return;
                    if (signal && signal.aborted) return;
                    DocumentRenderer.renderPageText(
                        textContainer, pageData.text
                    );
                })
                .catch(function (err) {
                    // Прерывание через AbortController — тихий выход.
                    if (err.name === "AbortError") return;
                    if (signal && signal.aborted) return;
                    textContainer.innerHTML =
                        '<div class="alert alert--error">' +
                        DocumentUtils.escapeHtml(err.message) +
                        "</div>";
                });
        },
    };

    window.DocumentLoader = DocumentLoader;
})();
