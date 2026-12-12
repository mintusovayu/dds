/**
 * Модуль координации фильтров поиска.
 *
 * Управляет состоянием фильтров, основанных на парсинге имён файлов.
 * Каждая категория (объект, дисциплина, тип документа) представлена
 * одним полем ввода с автодополнением. Пользователь может ввести
 * код, русский псевдоним или английский псевдоним; выпадающий список
 * динамически показывает соответствующие варианты.
 *
 * Фильтры категорий объединяются по логическому «И».
 * Режимы «только фильтр» и «только содержание» взаимоисключающие.
 *
 * При изменении текста в поле фильтра соответствующий применённый
 * фильтр автоматически сбрасывается.
 *
 * Модуль загружает справочники через REST API ``GET /api/filters/metadata``.
 *
 * Архитектурные улучшения:
 * - централизованные методы установки режимов
 *   (``_setFilterOnly``, ``_setContentOnly``);
 * - общий заголовок «Только» для компактной группы переключателей.
 *
 * Принципы:
 * - Модуль не содержит бизнес-логики — только управление
 *   состоянием фильтров и взаимодействие с DOM.
 * - Данные справочников загружаются через REST API (инверсия
 *   зависимостей).
 * - Модуль изолирован в IIFE и экспортирует глобальный объект
 *   ``FilterCoordinator``.
 */
(function () {
    "use strict";

    /* ==============================================================
       1. Импорт внешних модулей
       ============================================================== */

    var DocumentUtils = window.DocumentUtils;

    /* ==============================================================
       2. Константы и идентификаторы элементов
       ============================================================== */

    var INPUT_IDS = {
        object: "filter-object",
        discipline: "filter-discipline",
        documentType: "filter-document-type"
    };

    var DROPDOWN_IDS = {
        object: "filter-object-dropdown",
        discipline: "filter-discipline-dropdown",
        documentType: "filter-document-type-dropdown"
    };

    var NAME_INPUT_ID = "filter-file-name";
    var NAME_NOTE_ID = "filter-name-note";
    var FD_ONLY_CHECKBOX_ID = "filter-fd-only";
    var AS_ONLY_CHECKBOX_ID = "filter-as-only";
    var TQR_ONLY_CHECKBOX_ID = "filter-tqr-only";
    var FILTER_ONLY_CHECKBOX_ID = "search-filter-only";
    var CONTENT_ONLY_CHECKBOX_ID = "search-content-only";
    var TAGS_ONLY_CHECKBOX_ID = "search-tags-only";
    var API_ENDPOINT = "/api/filters/metadata";

    /* ==============================================================
       3. Состояние фильтров
       ============================================================== */

    var FilterState = {
        objectCode: null,
        disciplineCode: null,
        documentTypeCode: null,
        onlyFd: false,
        onlyAs: false,
        onlyTqr: false,
        searchFilterOnly: false,
        searchContentOnly: false,
        searchTagsOnly: false,
        fileNameQuery: "",
        references: {
            objects: { codes: [], aliases_en: [], aliases_ru: [] },
            disciplines: { codes: [], aliases_en: [], aliases_ru: [] },
            documentTypes: { codes: [], aliases_en: [], aliases_ru: [] }
        },
        autocompleteComponents: {}
    };

    /* ==============================================================
       4. Взаимодействие с REST API
       ============================================================== */

    var FilterAPI = {
        /**
         * Загружает справочники кодов и псевдонимов.
         *
         * @returns {Promise<Object>} Promise с объектом, содержащим
         *   справочники для объектов, дисциплин и типов документов.
         *   Каждая категория имеет структуру:
         *   {
         *     codes: string[],
         *     aliases_en: Array<{alias: string, code: string}>,
         *     aliases_ru: Array<{alias: string, code: string}>
         *   }
         */
        fetchReferences: function () {
            return window.DdsApi.getJson(API_ENDPOINT)
                .catch(function (error) {
                    throw new Error(error && error.status
                        ? "Ошибка загрузки справочников фильтров"
                        : (error.message || "Ошибка загрузки справочников фильтров"));
                });
        }
    };

    /* ==============================================================
       5. Управление фильтрами
       ============================================================== */

    var FilterCoordinator = {

        /**
         * Инициализирует модуль: загружает справочники, создаёт
         * компоненты автодополнения, привязывает обработчики.
         *
         * @returns {Promise<void>} Promise, который разрешается после
         *   завершения инициализации.
         */
        init: function () {
            var self = this;
            return FilterAPI.fetchReferences()
                .then(function (data) {
                    self._storeReferences(data);

                    if (window.DebugUtils && window.DEBUG_FILTERS) {
                        var totalItems = 0;
                        ["objects", "disciplines", "documentTypes"].forEach(function (cat) {
                            totalItems += data[cat].codes.length;
                            totalItems += data[cat].aliases_en.length;
                            totalItems += data[cat].aliases_ru.length;
                        });
                        window.DebugUtils.sendDebugEvent("references_loaded", {
                            count: totalItems
                        });
                    }

                    self._setupAutocomplete();
                    self._bindEvents();
                    self._bindSearchNavigation();
                    self._applyState();
                })
                .catch(function (error) {
                    console.error("Не удалось инициализировать фильтры:", error);
                    self._bindEvents();
                    self._bindSearchNavigation();
                });
        },

        /**
         * Возвращает текущие значения фильтров с учётом режимов.
         * Если активен режим «только содержание», все коды
         * возвращаются как null.
         *
         * @returns {Object} Объект с полями:
         *   ``object_code``, ``discipline_code``,
         *   ``document_type_code``, ``unmatched_only``.
         */
        getFilterValues: function () {
            // Поиск по имени — отдельный режим и имеет приоритет
            // над всеми обычными фильтрами.
            if (this.isNameSearchMode()) {
                return {
                    file_name: FilterState.fileNameQuery.trim(),
                    object_code: null,
                    discipline_code: null,
                    document_type_code: null,
                    unmatched_only: false,
                    only_fd: false,
                    only_as: false,
                    only_tqr: false
                };
            }
            if (FilterState.searchContentOnly) {
                return {
                    file_name: null,
                    object_code: null,
                    discipline_code: null,
                    document_type_code: null,
                    unmatched_only: false,
                    only_fd: false,
                    only_as: false,
                    only_tqr: false
                };
            }
            return {
                file_name: null,
                object_code: FilterState.objectCode,
                discipline_code: FilterState.disciplineCode,
                document_type_code: FilterState.documentTypeCode,
                unmatched_only: false,
                only_fd: FilterState.onlyFd,
                only_as: FilterState.onlyAs,
                only_tqr: FilterState.onlyTqr
            };
        },

        /**
         * Возвращает загруженные справочники для подсказок поиска.
         *
         * @returns {Object} objects / disciplines / documentTypes.
         */
        getReferences: function () {
            return FilterState.references;
        },

        /**
         * Устанавливает значение одного фильтра из автодополнения поиска.
         *
         * @param {string} category — object | discipline | document_type.
         * @param {string} code — код справочника.
         */
        setFilterValue: function (category, code) {
            var mapping = {
                object: ["objectCode", "object"],
                discipline: ["disciplineCode", "discipline"],
                document_type: ["documentTypeCode", "documentType"]
            };
            var target = mapping[category];
            if (!target) return;
            if (this.isNameSearchMode()) {
                FilterState.fileNameQuery = "";
                var nameInput = document.getElementById(NAME_INPUT_ID);
                if (nameInput) nameInput.value = "";
            }
            if (FilterState.searchContentOnly) {
                this._setContentOnly(false);
            }
            FilterState[target[0]] = code || null;
            var input = document.getElementById(INPUT_IDS[target[1]]);
            if (input) {
                input.value = code || "";
                this._setAppliedMarker(input, Boolean(code));
            }
            this._applyState();
        },

        /**
         * Активен ли режим поиска по имени.
         *
         * @returns {boolean}
         */
        isNameSearchMode: function () {
            return Boolean(
                !FilterState.searchContentOnly &&
                FilterState.fileNameQuery &&
                FilterState.fileNameQuery.trim()
            );
        },

        /**
         * Возвращает признак, активен ли режим «только фильтр».
         *
         * @returns {boolean}
         */
        isFilterOnlyMode: function () {
            return FilterState.searchFilterOnly;
        },

        /**
         * Возвращает признак, активен ли режим «только содержание».
         *
         * @returns {boolean}
         */
        isContentOnlyMode: function () {
            return FilterState.searchContentOnly;
        },

        /**
         * Возвращает признак режима «только теги».
         *
         * @returns {boolean}
         */
        isTagsOnlyMode: function () {
            return FilterState.searchTagsOnly;
        },

        _notifyFilterChips: function () {
            if (window.ScanMonitor && typeof window.ScanMonitor.renderFilters === "function") {
                window.ScanMonitor.renderFilters();
            }
        },

        /**
         * Снимает один активный фильтр (чип над результатами).
         *
         * @param {string} key — object_code | discipline_code |
         *   document_type_code | file_name | only_fd | only_as | only_tqr.
         */
        clearFilter: function (key) {
            if (key === "object_code") {
                this._clearFilterForCategory("object");
                var objectInput = document.getElementById(INPUT_IDS.object);
                if (objectInput) objectInput.value = "";
                this._clearAppliedMarker(INPUT_IDS.object);
            } else if (key === "discipline_code") {
                this._clearFilterForCategory("discipline");
                var disciplineInput = document.getElementById(INPUT_IDS.discipline);
                if (disciplineInput) disciplineInput.value = "";
                this._clearAppliedMarker(INPUT_IDS.discipline);
            } else if (key === "document_type_code") {
                this._clearFilterForCategory("documentType");
                var typeInput = document.getElementById(INPUT_IDS.documentType);
                if (typeInput) typeInput.value = "";
                this._clearAppliedMarker(INPUT_IDS.documentType);
            } else if (key === "file_name") {
                FilterState.fileNameQuery = "";
                var nameInput = document.getElementById(NAME_INPUT_ID);
                if (nameInput) nameInput.value = "";
            } else if (key === "only_fd") {
                this._setRole("onlyFd", false);
                return;
            } else if (key === "only_as") {
                this._setRole("onlyAs", false);
                return;
            } else if (key === "only_tqr") {
                this._setRole("onlyTqr", false);
                return;
            }
            this._applyState();
        },

        /**
         * Применяет сохранённый набор фильтров.
         *
         * @param {Object} filters — объект с полями object_code,
         *   discipline_code, document_type_code, file_name,
         *   only_fd, only_as, only_tqr.
         */
        applySaved: function (filters) {
            filters = filters || {};
            FilterState.objectCode = filters.object_code || null;
            FilterState.disciplineCode = filters.discipline_code || null;
            FilterState.documentTypeCode = filters.document_type_code || null;
            FilterState.fileNameQuery = filters.file_name || "";
            var values = [
                [INPUT_IDS.object, FilterState.objectCode],
                [INPUT_IDS.discipline, FilterState.disciplineCode],
                [INPUT_IDS.documentType, FilterState.documentTypeCode],
                [NAME_INPUT_ID, FilterState.fileNameQuery]
            ];
            values.forEach(function (pair) {
                var input = document.getElementById(pair[0]);
                if (input) input.value = pair[1] || "";
                if (pair[1]) {
                    this._setAppliedMarker(input, true);
                } else {
                    this._clearAppliedMarker(pair[0]);
                }
            }, this);
            this._setRole("onlyFd", Boolean(filters.only_fd));
            this._setRole("onlyAs", Boolean(filters.only_as));
            this._setRole("onlyTqr", Boolean(filters.only_tqr));
            this._applyState();
        },

        /**
         * Сбрасывает все фильтры и режимы к значениям по умолчанию.
         */
        reset: function () {
            FilterState.objectCode = null;
            FilterState.disciplineCode = null;
            FilterState.documentTypeCode = null;
            FilterState.fileNameQuery = "";
            var nameInput = document.getElementById(NAME_INPUT_ID);
            if (nameInput) nameInput.value = "";
            this._setFilterOnly(false);
            this._setContentOnly(false);
            this._setTagsOnly(false);
            this._setRole("onlyFd", false);
            this._setRole("onlyAs", false);
            this._setRole("onlyTqr", false);

            for (var key in INPUT_IDS) {
                if (INPUT_IDS.hasOwnProperty(key)) {
                    var input = document.getElementById(INPUT_IDS[key]);
                    if (input) {
                        input.value = "";
                    }
                    var component = FilterState.autocompleteComponents[key];
                    if (component && typeof component.clear === "function") {
                        component.clear();
                    }
                }
            }

            this.clearAppliedMarkers();
            this._applyState();
        },

        /**
         * Применяет визуальное выделение применённых фильтров.
         * Для категорий, где код не равен null, полю ввода добавляется
         * класс ``filter-applied``. Для остальных полей класс снимается
         * и значение очищается.
         *
         * @param {Object} appliedFilters — объект с фактически применёнными
         *   кодами: { object_code, discipline_code, document_type_code }.
         */
        applyVisualState: function (appliedFilters) {
            var mapping = {
                object: appliedFilters.object_code,
                discipline: appliedFilters.discipline_code,
                documentType: appliedFilters.document_type_code
            };

            for (var key in mapping) {
                if (!mapping.hasOwnProperty(key)) continue;
                var input = document.getElementById(INPUT_IDS[key]);
                if (!input) continue;

                if (mapping[key]) {
                    this._setAppliedMarker(input, true);
                } else {
                    this._setAppliedMarker(input, false);
                    var component = FilterState.autocompleteComponents[key];
                    if (component && typeof component.clear === "function") {
                        component.clear();
                    } else {
                        input.value = "";
                    }
                }
            }
        },

        /**
         * Снимает визуальное выделение со всех полей фильтров.
         */
        clearAppliedMarkers: function () {
            for (var key in INPUT_IDS) {
                if (INPUT_IDS.hasOwnProperty(key)) {
                    var input = document.getElementById(INPUT_IDS[key]);
                    if (input) {
                        this._setAppliedMarker(input, false);
                    }
                }
            }
        },

        /**
         * Сохраняет загруженные справочники в состоянии.
         *
         * @param {Object} data — данные от API.
         * @private
         */
        _storeReferences: function (data) {
            FilterState.references.objects = data.objects || { codes: [], aliases_en: [], aliases_ru: [] };
            FilterState.references.disciplines = data.disciplines || { codes: [], aliases_en: [], aliases_ru: [] };
            FilterState.references.documentTypes = data.documentTypes || { codes: [], aliases_en: [], aliases_ru: [] };
            document.dispatchEvent(new CustomEvent("dds:references-loaded"));
        },

        /**
         * Создаёт компоненты автодополнения для каждой категории.
         *
         * @private
         */
        _setupAutocomplete: function () {
            if (typeof window.AutocompleteField !== "function") {
                console.warn("Модуль AutocompleteField не найден. Фильтры будут недоступны.");
                return;
            }

            var self = this;

            var configs = [
                {
                    key: "object",
                    inputId: INPUT_IDS.object,
                    dropdownId: DROPDOWN_IDS.object,
                    nextId: INPUT_IDS.discipline,
                    prevId: "search-input",
                    references: FilterState.references.objects
                },
                {
                    key: "discipline",
                    inputId: INPUT_IDS.discipline,
                    dropdownId: DROPDOWN_IDS.discipline,
                    nextId: INPUT_IDS.documentType,
                    prevId: INPUT_IDS.object,
                    references: FilterState.references.disciplines
                },
                {
                    key: "documentType",
                    inputId: INPUT_IDS.documentType,
                    dropdownId: DROPDOWN_IDS.documentType,
                    nextId: "search-input",
                    arrowNextId: NAME_INPUT_ID,
                    prevId: INPUT_IDS.discipline,
                    references: FilterState.references.documentTypes
                }
            ];

            configs.forEach(function (config) {
                var input = document.getElementById(config.inputId);
                var dropdown = document.getElementById(config.dropdownId);
                if (!input || !dropdown) return;

                var component = new window.AutocompleteField({
                    input: input,
                    dropdown: dropdown,
                    getSuggestions: function (query) {
                        var suggestions = self._getSuggestionsForCategory(config.references, query);

                        if (window.DebugUtils && window.DEBUG_FILTERS) {
                            window.DebugUtils.sendDebugEvent("suggestions_count", {
                                category: config.key,
                                value: query,
                                count: suggestions.length
                            });
                        }

                        return suggestions;
                    },
                    renderItem: function (item) {
                        return self._renderItem(item);
                    },
                    onSelect: function (item) {
                        self._onSelectItem(config.key, item);
                    },
                    onInputChange: function (value) {
                        self._clearFilterForCategory(config.key);
                        self._clearAppliedMarker(config.inputId);
                        // Автоматически пересчитать состояние чекбоксов
                        self._applyState();
                    },
                    onEnter: function () {
                        self._focusNext(config.nextId);
                    },
                    onConfirm: function () {
                        self._focusNext(config.nextId);
                    },
                    onArrowDown: function () {
                        self._focusNext(config.arrowNextId || config.nextId);
                    },
                    onArrowUp: function () {
                        self._focusPrev(config.prevId);
                    }
                });

                FilterState.autocompleteComponents[config.key] = component;
            });
        },

        /**
         * Переводит фокус на следующее поле фильтра или поиска.
         *
         * @param {string} nextId — id следующего элемента.
         * @private
         */
        _focusNext: function (nextId) {
            var next = document.getElementById(nextId);
            if (next) {
                next.focus();
            }
        },

        /**
         * Переводит фокус на предыдущее поле фильтра или поиска.
         *
         * @param {string} prevId — id предыдущего элемента.
         * @private
         */
        _focusPrev: function (prevId) {
            var prev = document.getElementById(prevId);
            if (prev) {
                prev.focus();
            }
        },

        /**
         * Навигация стрелками с поля поиска: вниз — к первому
         * фильтру, вверх — к последнему фильтру.
         *
         * @private
         */
        _bindSearchNavigation: function () {
            var searchInput = document.getElementById("search-input");
            if (!searchInput || searchInput.dataset.filterNavBound === "true") {
                return;
            }
            searchInput.dataset.filterNavBound = "true";
            searchInput.addEventListener("keydown", function (event) {
                if (event.key !== "ArrowDown" && event.key !== "ArrowUp") {
                    return;
                }
                event.preventDefault();
                if (FilterCoordinator.isNameSearchMode()) {
                    // Неактивные фильтры не должны попадать в цикл.
                    FilterCoordinator._focusPrev(NAME_INPUT_ID);
                } else if (event.key === "ArrowDown") {
                    FilterCoordinator._focusNext(INPUT_IDS.object);
                } else {
                    FilterCoordinator._focusPrev(NAME_INPUT_ID);
                }
            });
        },

        /**
         * Очищает код фильтра для указанной категории.
         *
         * @param {string} categoryKey — ключ категории.
         * @private
         */
        _clearFilterForCategory: function (categoryKey) {
            switch (categoryKey) {
                case "object":
                    FilterState.objectCode = null;
                    break;
                case "discipline":
                    FilterState.disciplineCode = null;
                    break;
                case "documentType":
                    FilterState.documentTypeCode = null;
                    break;
            }
        },

        /**
         * Снимает класс ``filter-applied`` с конкретного поля.
         *
         * @param {string} inputId — id поля ввода.
         * @private
         */
        _clearAppliedMarker: function (inputId) {
            var input = document.getElementById(inputId);
            if (input) {
                this._setAppliedMarker(input, false);
            }
        },

        /**
         * Устанавливает визуальный маркер применённого фильтра
         * на поле и его секцию.
         *
         * @param {Element} input — поле ввода.
         * @param {boolean} applied — выбран ли фильтр.
         * @private
         */
        _setAppliedMarker: function (input, applied) {
            if (!input) return;
            input.classList.toggle("filter-applied", applied);
            var section = input.closest(".filter-standard-section");
            if (section) {
                section.classList.toggle("filter-section--applied", applied);
            }
        },

        /**
         * Возвращает массив подсказок для категории.
         *
         * @param {Object} references — справочники категории.
         * @param {string} query — текущий ввод.
         * @returns {Array<Object>} Массив элементов с полями:
         *   `left`, `right`, `code`, `codeOnLeft`.
         * @private
         */
        _getSuggestionsForCategory: function (references, query) {
            if (!query || !query.trim()) return [];

            query = query.trim().toLowerCase();
            var suggestions = [];

            var isPotentialCode = /^[0-9a-z\-\.]+$/.test(query) && !/[а-яё]/i.test(query);

            if (isPotentialCode) {
                var codeMatches = references.codes.filter(function (code) {
                    return code.toLowerCase().indexOf(query) === 0;
                });

                if (codeMatches.length > 0) {
                    codeMatches.forEach(function (code) {
                        var ruAlias = references.aliases_ru.find(function (a) {
                            return a.code === code;
                        });
                        suggestions.push({
                            left: code,
                            right: ruAlias ? ruAlias.alias : "",
                            code: code,
                            codeOnLeft: true
                        });
                    });
                    return suggestions;
                }
            }

            var isRussian = /[а-яё]/i.test(query);
            var aliasList = isRussian
                ? references.aliases_ru
                : references.aliases_en;

            aliasList.forEach(function (aliasItem) {
                if (aliasItem.alias.toLowerCase().indexOf(query) === 0) {
                    suggestions.push({
                        left: aliasItem.alias,
                        right: aliasItem.code,
                        code: aliasItem.code,
                        codeOnLeft: false
                    });
                }
            });

            return suggestions;
        },

        /**
         * Рендерит HTML для одного элемента выпадающего списка.
         *
         * @param {Object} item — элемент с полями `left`, `right`, `codeOnLeft`.
         * @returns {string} HTML-строка.
         * @private
         */
        _renderItem: function (item) {
            var leftText = DocumentUtils.escapeHtml(item.left);
            var rightText = DocumentUtils.escapeHtml(item.right);

            var leftClass = item.codeOnLeft
                ? "autocomplete-col--narrow"
                : "autocomplete-col--wide";
            var rightClass = item.codeOnLeft
                ? "autocomplete-col--wide"
                : "autocomplete-col--narrow";

            return (
                '<div class="autocomplete-row">' +
                '<span class="' + leftClass + '">' + leftText + '</span>' +
                '<span class="' + rightClass + '">' + rightText + '</span>' +
                '</div>'
            );
        },

        /**
         * Обрабатывает выбор элемента из выпадающего списка.
         *
         * @param {string} categoryKey — ключ категории.
         * @param {Object} item — выбранный элемент (содержит `code`).
         * @private
         */
        _onSelectItem: function (categoryKey, item) {
            switch (categoryKey) {
                case "object":
                    FilterState.objectCode = item.code;
                    break;
                case "discipline":
                    FilterState.disciplineCode = item.code;
                    break;
                case "documentType":
                    FilterState.documentTypeCode = item.code;
                    break;
            }

            var selectedInput = document.getElementById(INPUT_IDS[categoryKey]);
            this._setAppliedMarker(selectedInput, true);

            if (window.DebugUtils && window.DEBUG_FILTERS) {
                window.DebugUtils.sendDebugEvent("item_selected", {
                    category: categoryKey,
                    value: item.code,
                    count: 1
                });
            }

            // При появлении обычного фильтра чекбокс может стать доступным
            this._applyState();
        },

        /**
         * Привязывает обработчики событий.
         *
         * @private
         */
        _bindEvents: function () {
            var self = this;

            var filterOnlyCheckbox = document.getElementById(FILTER_ONLY_CHECKBOX_ID);
            if (filterOnlyCheckbox) {
                filterOnlyCheckbox.addEventListener("change", function () {
                    self._setFilterOnly(this.checked);
                });
            }

            var contentOnlyCheckbox = document.getElementById(CONTENT_ONLY_CHECKBOX_ID);
            if (contentOnlyCheckbox) {
                contentOnlyCheckbox.addEventListener("change", function () {
                    self._setContentOnly(this.checked);
                });
            }

            var tagsOnlyCheckbox = document.getElementById(TAGS_ONLY_CHECKBOX_ID);
            if (tagsOnlyCheckbox) {
                tagsOnlyCheckbox.addEventListener("change", function () {
                    self._setTagsOnly(this.checked);
                    var searchInput = document.getElementById("search-input");
                    if (window.SearchModule && searchInput) {
                        window.SearchModule.performSearch(searchInput.value, 1);
                    }
                });
            }

            [["onlyFd", FD_ONLY_CHECKBOX_ID],
             ["onlyAs", AS_ONLY_CHECKBOX_ID],
             ["onlyTqr", TQR_ONLY_CHECKBOX_ID]].forEach(function (pair) {
                var roleCheckbox = document.getElementById(pair[1]);
                if (roleCheckbox) {
                    roleCheckbox.addEventListener("change", function () {
                        self._setRole(pair[0], this.checked);
                    });
                }
            });

            this._bindNameSearch();

        },

        /**
         * Привязывает поле поиска по имени: наличие текста включает режим.
         *
         * @private
         */
        _bindNameSearch: function () {
            var self = this;
            var input = document.getElementById(NAME_INPUT_ID);
            if (!input || input.dataset.nameFilterBound === "true") {
                return;
            }
            input.dataset.nameFilterBound = "true";
            input.addEventListener("input", function () {
                FilterState.fileNameQuery = this.value;
                self._applyState();
            });
            input.addEventListener("keydown", function (event) {
                if (event.key === "Enter") {
                    event.preventDefault();
                    self._focusNext("search-input");
                    return;
                }
                if (event.key !== "ArrowDown" && event.key !== "ArrowUp") {
                    return;
                }
                event.preventDefault();
                if (self.isNameSearchMode()) {
                    // В режиме поиска по имени остальные фильтры
                    // отключены: цикл только «имя файла» ↔ «поиск».
                    self._focusNext("search-input");
                } else if (event.key === "ArrowDown") {
                    self._focusNext("search-input");
                } else {
                    self._focusPrev(INPUT_IDS.documentType);
                }
            });
        },

        /**
         * Устанавливает состояние ролевого чекбокса.
         *
         * @param {string} key — onlyFd | onlyAs | onlyTqr.
         * @param {boolean} value — новое значение.
         * @private
         */
        _setRole: function (key, value) {
            var map = {
                onlyFd: FD_ONLY_CHECKBOX_ID,
                onlyAs: AS_ONLY_CHECKBOX_ID,
                onlyTqr: TQR_ONLY_CHECKBOX_ID
            };
            if (!map[key]) return;
            FilterState[key] = value;
            var checkbox = document.getElementById(map[key]);
            if (checkbox) {
                checkbox.checked = value;
            }
            this._applyState();
        },

        /**
         * Устанавливает состояние «Только фильтр».
         *
         * @param {boolean} value — новое значение.
         * @private
         */
        _setFilterOnly: function (value) {
            FilterState.searchFilterOnly = value;
            var checkbox = document.getElementById(FILTER_ONLY_CHECKBOX_ID);
            if (checkbox) {
                checkbox.checked = value;
            }
            if (value) {
                this._setContentOnly(false);
                this._setTagsOnly(false);
            }
            this._applyState();
        },

        /**
         * Устанавливает состояние «Только содержание».
         *
         * @param {boolean} value — новое значение.
         * @private
         */
        _setContentOnly: function (value) {
            FilterState.searchContentOnly = value;
            var checkbox = document.getElementById(CONTENT_ONLY_CHECKBOX_ID);
            if (checkbox) {
                checkbox.checked = value;
            }
            if (value) {
                this._setFilterOnly(false);
                this._setTagsOnly(false);
            }
            this._applyState();
        },

        /**
         * Устанавливает состояние «Только теги».
         *
         * @param {boolean} value — новое значение.
         * @private
         */
        _setTagsOnly: function (value) {
            FilterState.searchTagsOnly = value;
            var checkbox = document.getElementById(TAGS_ONLY_CHECKBOX_ID);
            if (checkbox) {
                checkbox.checked = value;
            }
            if (value) {
                this._setFilterOnly(false);
                this._setContentOnly(false);
            }
            this._applyState();
        },

        /**
         * Применяет текущее состояние к DOM.
         *
         * Оставляет поля ввода фильтров доступными.
         *
         * @private
         */
        _applyState: function () {
            var nameActive = this.isNameSearchMode();
            var contentActive = FilterState.searchContentOnly;
            var inactive = nameActive || contentActive;
            var sidebar = document.querySelector(".sidebar");
            if (sidebar) {
                sidebar.classList.toggle("sidebar--filters-inactive", inactive);
                sidebar.classList.toggle("sidebar--name-search", nameActive);
                sidebar.classList.toggle("sidebar--content-only", contentActive);
            }

            for (var key in INPUT_IDS) {
                if (INPUT_IDS.hasOwnProperty(key)) {
                    var input = document.getElementById(INPUT_IDS[key]);
                    if (input) input.disabled = inactive;
                }
            }
            [FILTER_ONLY_CHECKBOX_ID, FD_ONLY_CHECKBOX_ID,
             AS_ONLY_CHECKBOX_ID, TQR_ONLY_CHECKBOX_ID].forEach(function (id) {
                var checkbox = document.getElementById(id);
                if (checkbox) checkbox.disabled = inactive;
            });

            var nameInput = document.getElementById(NAME_INPUT_ID);
            if (nameInput) nameInput.disabled = contentActive;

            // Режим «Только фильтр» отключает текстовый поиск.
            var filterOnly = FilterState.searchFilterOnly;
            var searchInput = document.getElementById("search-input");
            var searchSubmit = document.getElementById("search-submit");
            var searchForm = document.getElementById("search-form");
            if (searchInput) {
                if (filterOnly &&
                        document.activeElement === searchInput &&
                        searchSubmit) {
                    searchSubmit.focus();
                }
                searchInput.disabled = filterOnly;
                searchInput.title = filterOnly
                    ? "В режиме «Только фильтр» текстовый поиск недоступен"
                    : "";
            }
            if (searchForm) {
                searchForm.classList.toggle("search-form--filter-only", filterOnly);
            }

            var note = document.getElementById(NAME_NOTE_ID);
            if (note) {
                if (nameActive) {
                    note.textContent = "Остальные фильтры не применяются";
                    note.hidden = false;
                } else if (contentActive) {
                    note.textContent = "Выбран режим «Содержание»: фильтры не применяются";
                    note.hidden = false;
                } else {
                    note.textContent = "";
                    note.hidden = true;
                }
            }

            // Любое изменение фильтров/режимов/имени должно обновить
            // чипы и видимость inline-reset. Раньше режимы «Фильтр» и
            // «Содержание» не уведомляли SearchPanel, поэтому кнопка
            // сброса могла остаться после снятия режима.
            this._notifyFilterChips();
        }
    };

    /* ==============================================================
       6. Экспорт для внешних модулей
       ============================================================== */

    if (typeof window !== "undefined") {
        window.FilterCoordinator = FilterCoordinator;
    }
})();
