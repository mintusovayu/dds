/**
 * View mode (render/text) документа DDS.
 *
 * Выделено из document.js; использует публичный фасад window.DDSApp
 * и DocumentLoader, загружаемый основным модулем.
 */
(function () {
    "use strict";

    var ViewModeManager = {

        _KEY: "dds-doc-view-mode",

        /**
         * Возвращает дефолтный режим из ``localStorage``.
         *
         * Если значение отсутствует или невалидно — возвращает
         * ``"render"``. ``"dwg"`` сохраняется и читается так же, как
         * остальные режимы; доступность DWG проверяет загрузчик.
         *
         * @returns {string} — ``"render"``, ``"text"`` или ``"dwg"``.
         */
        getDefault: function () {
            try {
                var v = window.localStorage.getItem(this._KEY);
                return v === "text" || v === "dwg" ? v : "render";
            } catch (e) {
                return "render";
            }
        },

        /**
         * Возвращает режим для указанной вкладки.
         *
         * @param {string} docId — идентификатор документа.
         * @returns {string} — текущий режим.
         */
        getMode: function (docId) {
            var rec = window.DDSApp.getDocumentRecord(docId);
            return rec ? (rec.viewMode || "render") : this.getDefault();
        },

        /**
         * Устанавливает режим для указанной вкладки.
         *
         * @param {string} docId — идентификатор документа.
         * @param {string} mode — ``"render"`` или ``"text"``.
         * @param {Object} [opts] — параметры:
         *   - ``persist`` — если ``false``, значение не сохраняется
         *     в ``localStorage``. Используется при fallback на текст
         *     из-за недоступности рендера (не портит глобальный
         *     дефолт для будущих вкладок).
         */
        setMode: function (docId, mode, opts) {
            opts = opts || {};
            if (mode !== "render" && mode !== "text" && mode !== "dwg" && mode !== "native") return;
            window.DDSApp.updateDocumentRecord(docId, { viewMode: mode });
            if (opts.persist !== false) {
                try {
                    window.localStorage.setItem(this._KEY, mode);
                } catch (e) { /* ignore */ }
            }
        },

        /**
         * Создаёт и вставляет переключатель режимов в указанный
         * контейнер.
         *
         * Обработчик клика по кнопке:
         * 1. Проверяет, что кнопка не заблокирована и режим отличается
         *    от текущего.
         * 2. Устанавливает новый режим через ``setMode``.
         * 3. Обновляет активный класс.
         * 4. Перезагружает страницу в новом режиме через
         *    ``DocumentLoader.loadDocument`` с сохранением renderer
         *    и options.
         *
         * @param {HTMLElement} panelElement — контейнер для переключателя.
         * @param {string} docId — идентификатор документа.
         */
        installSwitcher: function (panelElement, docId) {
            var self = this;
            var switchEl = document.createElement("div");
            switchEl.className = "page-view-switch";
            switchEl.innerHTML =
                '<button type="button" data-view-mode="render" aria-pressed="true">Рендер</button>' +
                '<button type="button" data-view-mode="text" aria-pressed="false">Текст</button>' +
                '<button type="button" data-view-mode="dwg" aria-pressed="false" hidden title="Показать DWG">DWG</button>' +
                '<button type="button" data-view-mode="native" aria-pressed="false" hidden title="Показать редактируемый документ">Native</button>';
            panelElement.insertBefore(switchEl, panelElement.firstChild);

            self._setActive(switchEl, self.getMode(docId));

            switchEl.addEventListener("click", function (e) {
                var btn = e.target.closest("[data-view-mode]");
                if (!btn || btn.disabled) return;
                var mode = btn.dataset.viewMode;
                if (mode === self.getMode(docId)) return;

                self.setMode(docId, mode);
                self._setActive(switchEl, mode);

                var rec = window.DDSApp.getDocumentRecord(docId);
                if (!rec) return;
                DocumentLoader.loadDocument(
                    rec.docId, rec.fileName, rec.page,
                    rec.options, rec.renderer
                );
            });
        },

        /**
         * Применяет fallback-состояние UI: активна кнопка «Текст»,
         * кнопка «Рендер» заблокирована.
         *
         * Публичный метод. Вызывается из
         * ``PageRenderer._fallbackToText`` при получении HTTP 500
         * или 504 от ``/render``. Инкапсулирует детали:
         *
         * 1. Поиск панели и переключателя.
         * 2. Установку активной кнопки «Текст» через ``_setActive``.
         * 3. Установку ``disabled`` и класса
         *    ``page-render-switch-disabled`` на кнопку «Рендер».
         *
         * Замена прямого вызова ``_setActive`` и ручной установки
         * ``disabled`` из ``document.js::_fallbackToText`` на этот
         * публичный метод устраняет нарушение инкапсуляции.
         *
         * Если панель или переключатель не найдены (например,
         * вкладка уже закрыта), метод не выполняет действий.
         *
         * @param {string} docId — идентификатор документа.
         */
        applyTextFallbackState: function (docId) {
            var panel = document.querySelector(
                '[data-panel-id="doc-' + docId + '"]'
            );
            if (!panel) return;
            var sw = panel.querySelector(".page-view-switch");
            if (!sw) return;
            this._setActive(sw, "text");
            var rb = sw.querySelector('[data-view-mode="render"]');
            if (rb) {
                rb.disabled = true;
                rb.classList.add("page-render-switch-disabled");
            }
        },

        /**
         * Обновляет активное состояние кнопок переключателя.
         *
         * @param {HTMLElement} switchEl — контейнер переключателя.
         * @param {string} mode — активный режим.
         * @private
         */
        _setActive: function (switchEl, mode) {
            var buttons = switchEl.querySelectorAll("[data-view-mode]");
            for (var i = 0; i < buttons.length; i++) {
                var b = buttons[i];
                b.classList.toggle("active", b.dataset.viewMode === mode);
                b.setAttribute("aria-pressed", b.dataset.viewMode === mode ? "true" : "false");
            }
        },
    };

    window.ViewModeManager = ViewModeManager;
})();
