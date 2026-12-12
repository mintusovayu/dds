/**
 * Логика панели настроек веб-приложения DDS.
 *
 * Модуль реализует панель настроек в стиле Visual Studio Code.
 * Панель открывается как модальное окно и содержит разделы:
 *
 * +----------------------------------+----------------------------------+
 * | Раздел                           | Доступность                      |
 * +==================================+==================================+
 * | Профиль                          | Все пользователи                 |
 * +----------------------------------+----------------------------------+
 * | Интерфейс                        | Все пользователи                 |
 * +----------------------------------+----------------------------------+
 * | Сканирование                     | Только администратор             |
 * +----------------------------------+----------------------------------+
 * | Модули                           | Только администратор             |
 * +----------------------------------+----------------------------------+
 * | Система                          | Только администратор             |
 * +----------------------------------+----------------------------------+
 * | Диагностика                      | Только администратор             |
 * +----------------------------------+----------------------------------+
 *
 * Рефакторинг интерфейса:
 * - Раздел «Интерфейс» содержит активный выпадающий список
 *   для выбора темы оформления (загрузка через ``ThemeManager``).
 * - Все emoji-иконки заменены на плоские SVG-иконки в стиле
 *   Feather/VSCode. SVG помечены ``aria-hidden="true"``, доступность
 *   обеспечивается текстовым содержимым кнопки.
 *
 * Индикация активности Activity Bar:
 * - При открытии панели настроек на иконку ``#activity-settings``
 *   устанавливается класс ``active``. Одновременно активное
 *   состояние иконки поиска (``#activity-search``) временно
 *   снимается и запоминается, чтобы избежать визуального наложения
 *   двух активных иконок.
 * - При закрытии панели класс ``active`` снимается с иконки
 *   настроек, а иконка поиска восстанавливается в прежнее состояние.
 *
 * Симметрия привязки SSE-обработчиков (скорректированный план,
 * шаг 5.6 рефакторинга v5.0):
 *
 * Ранее метод ``initSSEHandlers`` регистрировал обработчики на
 * глобальном ``EventDispatcher`` (внутри ``SSEModule``) при каждом
 * вызове. При повторной инициализации ``SettingsModule`` (например,
 * если архитектура изменится так, что инициализация будет вызываться
 * повторно) обработчики накапливались бы — это привело бы к
 * многократному выполнению одного и того же действия.
 *
 * Введён флаг ``_sseBound``: при первом вызове ``initSSEHandlers``
 * он устанавливается в ``true``, повторные вызовы становятся
 * no-op. Это симметрично защите ``_scanMonitoringStarted`` в
 * ``app.js::startScanMonitoring``.
 *
 * Отписка при закрытии панели не выполняется: ``SettingsPanel``
 * переиспользует глобальный SSE-канал, поэтому обработчики должны
 * продолжать существовать между открытиями/закрытиями панели.
 * Отписка усложнила бы логику без практической пользы.
 *
 * Публичный API модуля:
 * - ``SettingsModule.init(options)`` — инициализация панели.
 * - ``SettingsModule.open()`` — открытие панели.
 * - ``SettingsModule.close()`` — закрытие панели.
 * - ``SettingsModule.isOpen()`` — текущее состояние панели (``true``,
 *   если панель открыта). Используется другими модулями (например,
 *   ``app.js``) для защиты от конфликтов активного состояния иконок.
 *
 * Архитектура модуля:
 *
 * +----------------------------------+----------------------------------+
 * | Компонент                        | Ответственность                  |
 * +==================================+==================================+
 * | ``SettingsAPI``                  | Взаимодействие с REST API.       |
 * +----------------------------------+----------------------------------+
 * | ``SettingsRenderer``             | Рендеринг разделов настроек.     |
 * +----------------------------------+----------------------------------+
 * | ``SettingsPanel``                | Управление модальным окном,      |
 * |                                  | активностью Activity Bar, SSE.   |
 * +----------------------------------+----------------------------------+
 *
 * Принципы:
 * - Модуль не содержит бизнес-логики — только отображение
 *   и координация запросов к API.
 * - Данные загружаются через REST API.
 * - Модуль интегрируется с ``UIStateManager``, ``ThemeManager``.
 * - Для временного переключения активного состояния иконок
 *   используются публичные методы ``DDSApp``.
 *
 * Зависимости:
 * - ``ui_state_manager.js`` — управление состояниями элементов.
 * - ``sse.js`` — модуль для работы с SSE.
 * - ``theme_manager.js`` — управление темами.
 * - ``app.js`` — глобальный объект ``DDSApp`` с методами
 *   ``setSearchIconActive`` и ``getSearchIconActive``.
 * - ``main.html`` — DOM-структура и контекст пользователя.
 * - ``base.css`` — стили ``.icon``, ``.icon--sm``.
 */
(function () {
    "use strict";

    /* ==============================================================
       1. Импорт внешних модулей
       ============================================================== */

    var DocumentUtils = window.DocumentUtils;
    window.SettingsScanErrorState = window.SettingsScanErrorState || {
        summaryHtml: "Загрузка…",
        listHtml: ""
    };
    var SettingsScanErrorState = window.SettingsScanErrorState;
    var _scanErrorsLoaded = false;
    var _scanErrorsLoading = false;

    /* ==============================================================
       2. Клиент для REST API настроек и сканирования
       ============================================================== */

    var SettingsAPI = window.SettingsAPI;

    /* ==============================================================
       3. Рендеринг разделов настроек
       ============================================================== */

    var SettingsRenderer = window.SettingsRenderer;

    var SettingsPanel = {
        isOpen: false,
        activeSection: "profile",
        userData: null,
        isAdmin: false,
        /**
         * Сохранённое активное состояние иконки поиска до открытия
         * панели настроек. Используется для восстановления
         * состояния при закрытии панели.
         * @type {boolean}
         * @private
         */
        /**
         * Флаг привязки SSE-обработчиков (скорректированный план,
         * шаг 5.6 рефакторинга v5.0).
         *
         * ``false`` до первого вызова ``initSSEHandlers``; после
         * успешной привязки — ``true``. Повторные вызовы
         * ``initSSEHandlers`` становятся no-op, что предотвращает
         * накопление обработчиков на глобальном ``EventDispatcher``.
         *
         * Симметричен защите ``_scanMonitoringStarted`` в
         * ``app.js::startScanMonitoring``.
         *
         * @type {boolean}
         * @private
         */
        _sseBound: false,
        _loadSeq: 0,
        _renderedScanStatus: "",

        init: function (options) {
            this.userData = {
                username: options.username || "",
                role: options.role || "user",
            };
            this.isAdmin = this.userData.role === "admin";
            var settingsBtn = document.getElementById("activity-settings");
            if (settingsBtn) {
                var self = this;
                settingsBtn.addEventListener("click", function () {
                    if (self.isOpen) {
                        self.close();
                    } else {
                        self.open();
                    }
                });
            }
            this.initSSEHandlers();
            var self = this;
            if (!this._operationsBound) {
                this._operationsBound = true;
                window.addEventListener("dds:operation-complete", function (event) {
                    var detail = event.detail || {};
                    if (detail.type === "database-backup") {
                        var backupMsg = document.getElementById("settings-db-message");
                        var backupBtn = document.getElementById("settings-db-backup");
                        if (backupBtn) backupBtn.disabled = false;
                        if (!backupMsg) return;
                        if (detail.ok) {
                            var backupData = detail.data || {};
                            backupMsg.className = "settings-message success";
                            backupMsg.textContent = "Backup: " +
                                (backupData.backup || "готов") +
                                (backupData.documents != null
                                    ? " · " + backupData.documents + " документов" : "");
                        } else {
                            backupMsg.className = "settings-message error";
                            backupMsg.textContent = "Ошибка backup: " +
                                (detail.error || "неизвестная ошибка");
                        }
                        return;
                    }
                    if (!/^database-health/.test(detail.type || "")) return;
                    if (!detail.ok) {
                        if (self.isOpen && self.activeSection === "database") {
                            var content = document.getElementById("settings-content");
                            if (content) {
                                content.innerHTML =
                                    '<div class="settings-error">' +
                                    DocumentUtils.escapeHtml(
                                        detail.error || "Ошибка проверки БД"
                                    ) + '</div>';
                            }
                        }
                        return;
                    }
                    self._databaseHealth = detail.data;
                    if (self.isOpen && self.activeSection === "database") {
                        var node = document.getElementById("settings-content");
                        if (node) {
                            node.innerHTML =
                                SettingsRenderer.renderDatabaseSection(detail.data);
                            self.bindDatabaseEvents();
                        }
                    }
                });
            }
        },

        open: function () {
            if (this.isOpen) return;
            this.isOpen = true;

            this._setActivityIconActive(true);

            var overlay = document.createElement("div");
            overlay.className = "settings-overlay";
            overlay.id = "settings-overlay";
            var modal = document.createElement("div");
            modal.className = "settings-modal";
            modal.id = "settings-modal";
            modal.setAttribute("role", "dialog");
            modal.setAttribute("aria-modal", "true");
            modal.setAttribute("aria-labelledby", "settings-title");
            var header = document.createElement("div");
            header.className = "settings-modal-header";
            header.innerHTML =
                '<h2 id="settings-title">Настройки</h2>' +
                '<button id="settings-close-btn" class="settings-close-btn" ' +
                'aria-label="Закрыть настройки">✕</button>';
            var body = document.createElement("div");
            body.className = "settings-modal-body";
            body.id = "settings-modal-body";
            modal.appendChild(header);
            modal.appendChild(body);
            overlay.appendChild(modal);
            document.body.appendChild(overlay);
            this.render();
            this.bindEvents();
            this.loadSection(this.activeSection);
            var self = this;
            this._escapeHandler = function (event) {
                if (event.key === "Escape") self.close();
            };
            document.addEventListener("keydown", this._escapeHandler);
            var closeButton = document.getElementById("settings-close-btn");
            if (closeButton) closeButton.focus();
        },

        close: function () {
            if (!this.isOpen) return;
            this.isOpen = false;

            this._setActivityIconActive(false);

            var overlay = document.getElementById("settings-overlay");
            if (overlay) {
                overlay.remove();
            }
            if (this._escapeHandler) {
                document.removeEventListener("keydown", this._escapeHandler);
                this._escapeHandler = null;
            }
        },

        /**
         * Устанавливает или снимает класс ``active`` на иконке
         * настроек Activity Bar.
         *
         * @param {boolean} isActive — если ``true``, класс добавляется;
         *   если ``false`` — снимается.
         * @private
         */
        _setActivityIconActive: function (isActive) {
            var settingsIcon = document.getElementById("activity-settings");
            if (!settingsIcon) return;
            if (!this._settingsIconHtml) this._settingsIconHtml = settingsIcon.innerHTML;
            settingsIcon.classList.toggle("active", isActive);
            settingsIcon.setAttribute("aria-expanded", isActive ? "true" : "false");
            settingsIcon.setAttribute(
                "aria-label", isActive ? "Закрыть настройки" : "Настройки"
            );
            settingsIcon.innerHTML = isActive
                ? '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" ' +
                  'class="icon" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"></path></svg>'
                : this._settingsIconHtml;
        },

        render: function () {
            var body = document.getElementById("settings-modal-body");
            if (!body) return;
            var html = '<div class="settings-layout">';
            html += '<div class="settings-nav">';
            html += '<button class="settings-nav-item" data-section="profile">Профиль</button>';
            html += '<button class="settings-nav-item" data-section="interface">Интерфейс</button>';
            if (this.isAdmin) {
                html += '<button class="settings-nav-item" data-section="scan">Сканирование</button>';
                html += '<button class="settings-nav-item" data-section="modules">Модули</button>';
                html += '<button class="settings-nav-item" data-section="system">Система</button>';
                html += '<button class="settings-nav-item" data-section="rb-doc-card">Импорт инфо</button>';
                html += '<button class="settings-nav-item" data-section="database">База данных</button>';
                html += '<button class="settings-nav-item" data-section="diagnostics">Диагностика</button>';
                html += '<button class="settings-nav-item" data-section="logs">Логи</button>';
            }
            html += '</div>';
            html += '<div class="settings-content" id="settings-content"></div>';
            html += '</div>';
            body.innerHTML = html;
            this.highlightActiveSection();
        },

        highlightActiveSection: function () {
            var navItems = document.querySelectorAll(".settings-nav-item");
            for (var i = 0; i < navItems.length; i++) {
                navItems[i].classList.remove("active");
                if (navItems[i].dataset.section === this.activeSection) {
                    navItems[i].classList.add("active");
                }
            }
        },

        loadSection: function (sectionId) {
            this.activeSection = sectionId;
            this.highlightActiveSection();
            var content = document.getElementById("settings-content");
            if (!content) return;
            var self = this;
            var seq = (this._loadSeq = (this._loadSeq || 0) + 1);
            var isCurrent = function () {
                return seq === self._loadSeq && self.activeSection === sectionId;
            };
            switch (sectionId) {
                case "profile":
                    content.innerHTML = SettingsRenderer.renderProfile(this.userData);
                    self.bindProfileEvents();
                    break;
                case "interface":
                    content.innerHTML = SettingsRenderer.renderInterfaceSection();
                    self.bindInterfaceEvents();
                    break;
                case "scan":
                    _scanErrorsLoaded = false;
                    SettingsAPI.getScanStatus()
                        .then(function (data) {
                            if (!isCurrent()) return;
                            self._renderedScanStatus = data.status;
                            self._indexRefreshRunning = !!data.index_refresh_running;
                            content.innerHTML = SettingsRenderer.renderScanSection(data);
                            UIStateManager.update({
                                scan_status: data.status,
                                index_refresh_running: !!data.index_refresh_running
                            });
                            self.bindScanEvents(data.status);
                            self.loadScanErrors();
                            self.registerScanRules();
                            UIStateManager.apply();
                            self.startScanPolling();
                            if (data.status === "running") {
                                if (typeof window.DDSApp !== "undefined" &&
                                    window.DDSApp.startScanMonitoring) {
                                    window.DDSApp.startScanMonitoring();
                                }
                            }
                        })
                        .catch(function (error) {
                            if (!isCurrent()) return;
                            content.innerHTML =
                                '<div class="settings-error">' +
                                DocumentUtils.escapeHtml(error.message) + '</div>';
                        });
                    break;
                case "modules":
                    SettingsAPI.getModules()
                        .then(function (data) {
                            if (!isCurrent()) return;
                            content.innerHTML = SettingsRenderer.renderModulesSection(data);
                        })
                        .catch(function (error) {
                            if (!isCurrent()) return;
                            content.innerHTML =
                                '<div class="settings-error">' +
                                DocumentUtils.escapeHtml(error.message) + '</div>';
                        });
                    break;
                case "rb-doc-card":
                    content.innerHTML = SettingsRenderer.renderRbDocCardSection();
                    self.bindRbDocCardEvents();
                    break;
                case "system":
                    SettingsAPI.getSettings()
                        .then(function (data) {
                            if (!isCurrent()) return;
                            content.innerHTML = SettingsRenderer.renderSystemSection(data);
                            self.bindSystemEvents();
                            self.registerSystemRules();
                            UIStateManager.apply();
                        })
                        .catch(function (error) {
                            if (!isCurrent()) return;
                            content.innerHTML =
                                '<div class="settings-error">' +
                                DocumentUtils.escapeHtml(error.message) + '</div>';
                        });
                    break;
                case "database":
                    if (self._databaseHealth) {
                        content.innerHTML = SettingsRenderer.renderDatabaseSection(
                            self._databaseHealth
                        );
                        self.bindDatabaseEvents();
                    } else {
                        content.innerHTML =
                            SettingsRenderer.renderDatabaseChecking();
                        self.startDatabaseCheck(false);
                    }
                    break;
                case "diagnostics":
                    SettingsAPI.getDiagnostics()
                        .then(function (data) {
                            if (!isCurrent()) return;
                            content.innerHTML = SettingsRenderer.renderDiagnosticsSection(data);
                        })
                        .catch(function (error) {
                            if (!isCurrent()) return;
                            content.innerHTML =
                                '<div class="settings-error">' +
                                DocumentUtils.escapeHtml(error.message) + '</div>';
                        });
                    break;
                case "logs":
                    content.innerHTML = '<div class="settings-loading">Загрузка логов…</div>';
                    SettingsAPI.getLogs()
                        .then(function (data) {
                            if (!isCurrent()) return;
                            content.innerHTML = SettingsRenderer.renderLogsSection(data);
                            self.bindLogsEvents();
                        })
                        .catch(function (error) {
                            if (!isCurrent()) return;
                            content.innerHTML =
                                '<div class="settings-error">' +
                                DocumentUtils.escapeHtml(error.message) + '</div>';
                        });
                    break;
                default:
                    content.innerHTML = '<p>Раздел не найден.</p>';
            }
        },

        registerScanRules: function () {
            if (typeof UIStateManager === "undefined") return;
            UIStateManager.addRule("settings-btn-start-scan", function (f) {
                return f.scan_status !== "running" && !f.index_refresh_running;
            });
            UIStateManager.addRule("settings-btn-cancel-scan", function (f) {
                return f.scan_status === "running";
            });
        },

        registerSystemRules: function () {
            if (typeof UIStateManager === "undefined") return;
            UIStateManager.addRule("settings-system-form", function (f) {
                return f.scan_status !== "running";
            }, { target: "form" });
        },

        _themeVar: function (css, name) {
            var match = css.match(new RegExp(name + "\\s*:\\s*([^;]+);"));
            return match ? match[1].trim() : "";
        },

        _syncThemePreview: function (theme) {
            var cards = document.querySelectorAll(".theme-preview-card");
            for (var i = 0; i < cards.length; i += 1) {
                cards[i].classList.toggle(
                    "is-active",
                    cards[i].getAttribute("data-theme") === theme
                );
            }
        },

        _renderThemePreviews: function (themes, currentTheme) {
            var container = document.getElementById("settings-theme-preview");
            if (!container) return;
            container.replaceChildren();
            themes.forEach(function (theme) {
                var card = document.createElement("button");
                card.type = "button";
                card.className = "theme-preview-card";
                card.dataset.theme = theme;
                card.setAttribute("aria-label", "Применить тему " + theme);
                var swatches = document.createElement("span");
                swatches.className = "theme-preview__swatches";
                ["--bg-editor", "--bg-sidebar", "--fg-accent", "--fg-primary"].forEach(
                    function () {
                        var swatch = document.createElement("span");
                        swatch.className = "theme-preview__swatch";
                        swatches.appendChild(swatch);
                    }
                );
                var label = document.createElement("span");
                label.textContent = theme.charAt(0).toUpperCase() + theme.slice(1);
                card.appendChild(swatches);
                card.appendChild(label);
                card.addEventListener("click", function () {
                    ThemeManager.applyTheme(theme);
                    SettingsPanel._syncThemePreview(theme);
                    var select = document.getElementById("settings-theme");
                    if (select) select.value = theme;
                });
                container.appendChild(card);
                card.classList.toggle("is-active", theme === currentTheme);
                fetch("/static/css/theme-" + theme + ".css")
                    .then(function (response) { return response.text(); })
                    .then(function (css) {
                        var names = ["--bg-editor", "--bg-sidebar", "--fg-accent", "--fg-primary"];
                        var swatchNodes = card.querySelectorAll(".theme-preview__swatch");
                        for (var i = 0; i < names.length && i < swatchNodes.length; i += 1) {
                            var value = SettingsPanel._themeVar(css, names[i]);
                            if (value) swatchNodes[i].style.background = value;
                        }
                    })
                    .catch(function () {});
            });
        },

        bindInterfaceEvents: function () {
            var themeSelect = document.getElementById("settings-theme");
            if (!themeSelect) return;

            if (typeof ThemeManager === "undefined") {
                console.error("ThemeManager не загружен.");
                return;
            }

            // Загружаем список тем через ThemeManager (кэшируется)
            ThemeManager.loadThemes()
                .then(function (themes) {
                    var currentTheme = ThemeManager.getCurrentTheme();
                    themeSelect.innerHTML = "";
                    themes.forEach(function (themeName) {
                        var option = document.createElement("option");
                        option.value = themeName;
                        option.textContent = themeName.charAt(0).toUpperCase() + themeName.slice(1);
                        if (themeName === currentTheme) {
                            option.selected = true;
                        }
                        themeSelect.appendChild(option);
                    });
                    SettingsPanel._renderThemePreviews(themes, currentTheme);
                })
                .catch(function (error) {
                    themeSelect.innerHTML = '<option value="dark">Dark (по умолчанию)</option>';
                    console.error("Не удалось загрузить темы:", error);
                });

            // Обработчик выбора темы
            themeSelect.addEventListener("change", function () {
                var selectedTheme = themeSelect.value;
                if (selectedTheme) {
                    ThemeManager.applyTheme(selectedTheme);
                    SettingsPanel._syncThemePreview(selectedTheme);
                }
            });

            var densitySelect = document.getElementById("settings-density");
            if (densitySelect && typeof DDSDensity !== "undefined") {
                densitySelect.value = DDSDensity.get();
                densitySelect.addEventListener("change", function () {
                    DDSDensity.set(densitySelect.value);
                });
            }
        },

        /**
         * Регистрирует обработчики SSE-событий сканирования.
         *
         * Защита от повторной привязки (скорректированный план,
         * шаг 5.6 рефакторинга v5.0):
         * При первом вызове метода флаг ``_sseBound`` устанавливается
         * в ``true``; повторные вызовы становятся no-op. Это
         * предотвращает накопление обработчиков на глобальном
         * ``EventDispatcher`` внутри ``SSEModule``.
         *
         * Симметричен защите ``_scanMonitoringStarted`` в
         * ``app.js::startScanMonitoring``: там повторные вызовы
         * также предотвращены флагом.
         *
         * Отписка при закрытии панели **не** выполняется: панель
         * переиспользует глобальный SSE-канал ``SSEModule``, и
         * обработчики должны продолжать существовать между
         * открытиями/закрытиями. Отписка усложнила бы логику без
         * практической пользы.
         */
        initSSEHandlers: function () {
            if (this._sseBound) return;
            this._sseBound = true;

            if (typeof SSEModule === "undefined") return;
            var self = this;

            SSEModule.onProgress(function (data) {
                if (!self.isOpen || self.activeSection !== "scan") return;
                if (self._renderedScanStatus !== data.status) {
                    self.loadSection("scan");
                    return;
                }
                SettingsRenderer.updateScanSection(data);
                self.loadScanErrors();
                self.registerScanRules();
                UIStateManager.apply();
            });

            SSEModule.onComplete(function (data) {
                if (typeof UIStateManager !== "undefined") {
                    UIStateManager.update({ scan_status: data.status });
                }
                if (self.isOpen && self.activeSection === "scan") {
                    self.loadSection("scan");
                }
            });

            SSEModule.onSecondaryStarted(function (data) {
                if (!self.isOpen || self.activeSection !== "scan") return;
                var content = document.getElementById("settings-content");
                if (content) {
                    content.innerHTML = SettingsRenderer.renderSecondaryScanSection(data);
                    self.bindScanEvents("running");
                    self.registerScanRules();
                    UIStateManager.apply();
                }
            });

            SSEModule.onSecondaryProgress(function (data) {
                if (!self.isOpen || self.activeSection !== "scan") return;
                var content = document.getElementById("settings-content");
                if (content) {
                    content.innerHTML = SettingsRenderer.renderSecondaryScanSection(data);
                    self.bindScanEvents("running");
                    self.registerScanRules();
                    UIStateManager.apply();
                }
            });

            SSEModule.onSecondaryCompleted(function (data) {
                if (typeof UIStateManager !== "undefined") {
                    UIStateManager.update({ scan_status: "idle" });
                }
                if (self.isOpen && self.activeSection === "scan") {
                    self.loadSection("scan");
                }
            });
        },

        bindEvents: function () {
            var self = this;
            var closeBtn = document.getElementById("settings-close-btn");
            if (closeBtn) {
                closeBtn.addEventListener("click", function () {
                    self.close();
                });
            }
            var navItems = document.querySelectorAll(".settings-nav-item");
            for (var i = 0; i < navItems.length; i++) {
                navItems[i].addEventListener("click", function () {
                    self.loadSection(this.dataset.section);
                });
            }
            var overlay = document.getElementById("settings-overlay");
            if (overlay) {
                overlay.addEventListener("click", function (e) {
                    if (e.target === overlay) {
                        self.close();
                    }
                });
            }
        },

        bindProfileEvents: function () {
            var self = this;
            var form = document.getElementById("settings-change-password-form");
            if (form) {
                form.addEventListener("submit", function (e) {
                    e.preventDefault();
                    var oldPassword = document.getElementById("settings-old-password");
                    var newPassword = document.getElementById("settings-new-password");
                    var confirmPassword = document.getElementById("settings-confirm-password");
                    if (!oldPassword || !newPassword || !confirmPassword) return;
                    var oldVal = oldPassword.value.trim();
                    var newVal = newPassword.value.trim();
                    var confirmVal = confirmPassword.value.trim();
                    if (newVal !== confirmVal) {
                        self.showProfileMessage(
                            "Новый пароль и подтверждение не совпадают.",
                            "error"
                        );
                        return;
                    }
                    if (newVal.length < 10) {
                        self.showProfileMessage(
                            "Новый пароль слишком короткий: минимум 10 символов.",
                            "error"
                        );
                        return;
                    }
                    SettingsAPI.changePassword(
                        self.userData.username,
                        oldVal,
                        newVal
                    )
                        .then(function (result) {
                            self.showProfileMessage(
                                result.message || "Пароль изменён.",
                                "success"
                            );
                            oldPassword.value = "";
                            newPassword.value = "";
                            confirmPassword.value = "";
                        })
                        .catch(function (error) {
                            self.showProfileMessage(error.message, "error");
                        });
                });
            }
        },

        startScanPolling: function () {
            var self = this;
            if (this._scanPollTimer) {
                clearInterval(this._scanPollTimer);
                this._scanPollTimer = null;
            }
            this._scanPollTimer = setInterval(function () {
                if (document.hidden) { return; }
                if (!self.isOpen || self.activeSection !== "scan") {
                    clearInterval(self._scanPollTimer);
                    self._scanPollTimer = null;
                    return;
                }
                SettingsAPI.getScanStatus()
                    .then(function (data) {
                        var running = !!data.index_refresh_running;
                        if (running !== self._indexRefreshRunning) {
                            self._indexRefreshRunning = running;
                            self.loadSection("scan");
                        }
                    })
                    .catch(function () { /* статус-бар покажет ошибку */ });
            }, 5000);
        },

        bindScanEvents: function (currentStatus) {
            var self = this;
            var startBtn = document.getElementById("settings-btn-start-scan");
            if (startBtn) {
                startBtn.addEventListener("click", function () {
                    startBtn.disabled = true;
                    SettingsAPI.startScan()
                        .then(function () {
                            self.showScanMessage("Сканирование запущено.", "success");
                            UIStateManager.update({ scan_status: "running" });
                            if (typeof window.DDSApp !== "undefined" &&
                                window.DDSApp.startScanMonitoring) {
                                window.DDSApp.startScanMonitoring();
                            }
                            self.loadSection("scan");
                        })
                        .catch(function (error) {
                            self.showScanMessage(error.message, "error");
                            startBtn.disabled = false;
                            UIStateManager.apply();
                        });
                });
            }
            var cancelBtn = document.getElementById("settings-btn-cancel-scan");
            if (cancelBtn) {
                cancelBtn.addEventListener("click", function () {
                    cancelBtn.disabled = true;
                    SettingsAPI.cancelScan()
                        .then(function (data) {
                            self.showScanMessage(data.message || "Отмена запрошена.", "info");
                            window.dispatchEvent(new Event("dds:scan-cancel-requested"));
                            var badge = document.getElementById("settings-scan-status-badge");
                            if (badge) badge.textContent = "Остановка запрошена";
                            cancelBtn.disabled = true;
                        })
                        .catch(function (error) {
                            self.showScanMessage(error.message, "error");
                            cancelBtn.disabled = false;
                            UIStateManager.apply();
                        });
                });
            }
            var errorsBox = document.getElementById("settings-scan-errors");
            if (errorsBox) {
                errorsBox.addEventListener("click", function (event) {
                    var showBtn = event.target.closest("[data-scan-errors-show]");
                    if (showBtn) {
                        self._showScanErrors(
                            parseInt(showBtn.dataset.scanErrorsShow, 10)
                        );
                        return;
                    }
                    var deleteBtn = event.target.closest("[data-scan-errors-delete]");
                    if (deleteBtn) {
                        self._deleteScanErrors(
                            parseInt(deleteBtn.dataset.scanErrorsDelete, 10)
                        );
                    }
                });
            }
        },

        loadScanErrors: function () {
            var summary = document.getElementById("settings-scan-errors-summary");
            var list = document.getElementById("settings-scan-errors-list");
            if (!summary || !list) return;
            var self = this;
            var apply = function () {
                var s = document.getElementById("settings-scan-errors-summary");
                var l = document.getElementById("settings-scan-errors-list");
                if (s) s.innerHTML = SettingsScanErrorState.summaryHtml;
                if (l) l.innerHTML = SettingsScanErrorState.listHtml;
            };
            if (!this.isAdmin) {
                SettingsScanErrorState.summaryHtml = "Недостаточно прав для просмотра ошибок.";
                SettingsScanErrorState.listHtml = "";
                _scanErrorsLoaded = true;
                apply();
                return;
            }
            if (_scanErrorsLoading) return;
            if (_scanErrorsLoaded) {
                apply();
                return;
            }
            _scanErrorsLoading = true;
            summary.textContent = "Загрузка…";
            SettingsAPI.getScanErrorStats()
                .then(function (data) {
                    var sizeKb = Math.round((data.size_bytes || 0) / 1024);
                    SettingsScanErrorState.summaryHtml =
                        "Всего записей: " + data.rows_total +
                        ", сканирований: " + data.scans_total +
                        ", размер: " + sizeKb + " КБ";
                    var scans = data.scans || [];
                    if (scans.length === 0) {
                        SettingsScanErrorState.listHtml = '<p class="settings-empty">Ошибок нет.</p>';
                    } else {
                        var html = '<table class="settings-table">' +
                            '<thead><tr><th>Скан</th><th>Ошибок</th><th></th></tr></thead><tbody>';
                        for (var i = 0; i < scans.length; i++) {
                            var item = scans[i];
                            html += '<tr>' +
                                '<td>#' + item.scan_id + '</td>' +
                                '<td>' + item.errors + '</td>' +
                                '<td>' +
                                '<button class="btn" data-scan-errors-show="' +
                                item.scan_id + '">Показать</button> ' +
                                '<button class="btn btn--danger" data-scan-errors-delete="' +
                                item.scan_id + '">Удалить</button>' +
                                '</td></tr>';
                        }
                        html += '</tbody></table>';
                        SettingsScanErrorState.listHtml = html;
                    }
                    _scanErrorsLoaded = true;
                    apply();
                })
                .catch(function (error) {
                    SettingsScanErrorState.summaryHtml = "Не удалось загрузить ошибки: " +
                        (error.message || "неизвестная ошибка");
                    SettingsScanErrorState.listHtml = "";
                    _scanErrorsLoaded = true;
                    apply();
                })
                .finally(function () {
                    _scanErrorsLoading = false;
                });
        },

        _showScanErrors: function (scanId) {
            var details = document.getElementById("settings-scan-errors-details");
            if (!details) return;
            details.innerHTML = '<p class="settings-hint">Загрузка…</p>';
            SettingsAPI.getScanErrors(scanId, 100, 0)
                .then(function (data) {
                    if (!data.errors || data.errors.length === 0) {
                        details.innerHTML = '<p class="settings-empty">Ошибок нет.</p>';
                        return;
                    }
                    var labels = {
                        too_big: "слишком большой файл",
                        empty_file: "пустой файл",
                        corrupt: "повреждённый PDF",
                        encrypted: "PDF под паролем",
                        timeout: "таймаут извлечения",
                        io_error: "ошибка доступа к файлу",
                        index_plan_error: "не удалось построить план",
                        flush_loss: "потеря буфера",
                        write_error: "ошибка записи"
                    };
                    var advice = {
                        too_big: "уменьшить файл или поднять лимит",
                        empty_file: "восстановить файл",
                        corrupt: "пересохранить PDF",
                        encrypted: "снять пароль или исключить файл"
                    };
                    var groups = {};
                    for (var gi = 0; gi < data.errors.length; gi++) {
                        var code = data.errors[gi].error_code || "unknown";
                        groups[code] = (groups[code] || 0) + 1;
                    }
                    var html = '<h5>Ошибки скана #' + data.scan_id +
                        ' (показано ' + data.errors.length + ' из ' + data.total + ')</h5>';
                    html += '<div class="settings-scan-error-groups">' +
                        '<p class="settings-hint">Повторное сканирование не исправит ' +
                        'файлы с ошибками источника. Сгруппировано по причине:</p>' +
                        '<table class="settings-table"><thead><tr>' +
                        '<th>Причина</th><th>Кол-во</th><th>Что делать</th>' +
                        '</tr></thead><tbody>';
                    Object.keys(groups).forEach(function (code) {
                        html += '<tr><td>' +
                            DocumentUtils.escapeHtml(labels[code] || code) + '</td>' +
                            '<td>' + groups[code] + '</td><td>' +
                            DocumentUtils.escapeHtml(advice[code] || "проверить файл") +
                            '</td></tr>';
                    });
                    html += '</tbody></table></div>';
                    html += '<table class="settings-table">' +
                        '<thead><tr><th>Файл</th><th>Этап</th><th>Код</th>' +
                        '<th>Сообщение</th></tr></thead><tbody>';
                    for (var i = 0; i < data.errors.length; i++) {
                        var error = data.errors[i];
                        html += '<tr>' +
                            '<td class="settings-file-path">' +
                            DocumentUtils.escapeHtml(error.file_path) + '</td>' +
                            '<td>' + DocumentUtils.escapeHtml(error.stage) + '</td>' +
                            '<td>' + DocumentUtils.escapeHtml(error.error_code || "—") + '</td>' +
                            '<td>' + DocumentUtils.escapeHtml(error.message) + '</td>' +
                            '</tr>';
                    }
                    html += '</tbody></table>';
                    details.innerHTML = html;
                })
                .catch(function (error) {
                    details.innerHTML = '<div class="settings-error">' +
                        DocumentUtils.escapeHtml(error.message) + '</div>';
                });
        },

        _deleteScanErrors: function (scanId) {
            if (!window.confirm("Удалить ошибки сканирования #" + scanId + "?")) {
                return;
            }
            var self = this;
            SettingsAPI.deleteScanErrors(scanId)
                .then(function (data) {
                    var details = document.getElementById("settings-scan-errors-details");
                    if (details) details.innerHTML = "";
                    self.showScanMessage("Удалено записей: " + data.deleted, "info");
                    self.loadScanErrors();
                })
                .catch(function (error) {
                    self.showScanMessage(error.message, "error");
                });
        },

        loadFileNamesExportInfo: function () {
            var pathEl = document.getElementById("settings-file-names-path");
            var button = document.getElementById("settings-btn-export-file-names");
            if (!pathEl || !button) return;
            SettingsAPI.getFileNamesExportInfo()
                .then(function (data) {
                    pathEl.textContent = data.path +
                        " · документов: " + data.document_count;
                    button.disabled = false;
                    button.dataset.exportPath = data.path;
                })
                .catch(function (error) {
                    pathEl.textContent = "Не удалось получить путь: " +
                        (error.message || "неизвестная ошибка");
                    button.disabled = true;
                });
        },

        bindFileNamesExport: function () {
            var button = document.getElementById("settings-btn-export-file-names");
            var message = document.getElementById("settings-file-names-message");
            var pathEl = document.getElementById("settings-file-names-path");
            if (!button) return;
            button.addEventListener("click", function () {
                if (button.disabled) return;
                var originalHtml = button.innerHTML;
                button.disabled = true;
                button.textContent = "Выгрузка...";
                button.setAttribute("aria-busy", "true");
                if (message) {
                    message.className = "settings-message";
                    message.textContent = "Выгрузка...";
                }
                SettingsAPI.exportFileNames()
                    .then(function (data) {
                        if (message) {
                            message.className = "settings-message success";
                            message.textContent = "Файл сформирован, начинается скачивание · записей: " +
                                data.document_count;
                        }
                        SettingsAPI.downloadFileNamesExport();
                        if (pathEl) {
                            pathEl.textContent = data.path +
                                " · документов: " + data.document_count;
                        }
                    })
                    .catch(function (error) {
                        if (message) {
                            message.className = "settings-message error";
                            message.textContent = "Ошибка выгрузки: " +
                                (error.message || "неизвестная ошибка");
                        }
                    })
                    .finally(function () {
                        button.innerHTML = originalHtml;
                        button.disabled = false;
                        button.removeAttribute("aria-busy");
                    });
            });
        },

        bindLogsEvents: function () {
            var self = this;
            var refresh = document.getElementById("settings-logs-refresh");
            if (refresh) {
                refresh.addEventListener("click", function () {
                    self.loadSection("logs");
                });
            }
            var downloadAll = document.getElementById("settings-logs-download-all");
            if (downloadAll) {
                downloadAll.addEventListener("click", function () {
                    SettingsAPI.downloadAllLogs();
                });
            }
            var buttons = document.querySelectorAll("[data-log-download]");
            for (var i = 0; i < buttons.length; i++) {
                buttons[i].addEventListener("click", function () {
                    SettingsAPI.downloadLog(this.getAttribute("data-log-download"));
                });
            }
        },

        startDatabaseCheck: function (deep) {
            var type = deep ? "database-health-deep" : "database-health";
            var label = deep ? "Полная проверка БД" : "Проверка БД";
            var url = "/api/database/health?background=true" + (deep ? "&deep=true" : "");
            if (typeof DDSOperations === "undefined") {
                this.showScanMessage("Модуль операций недоступен.", "error");
                return;
            }
            if (DDSOperations.start(type, label, url)) {
                var content = document.getElementById("settings-content");
                if (content) content.innerHTML =
                    SettingsRenderer.renderDatabaseChecking();
            }
        },

        bindDatabaseEvents: function () {
            var self = this;
            var message = document.getElementById("settings-db-message");
            var reload = function (deep) {
                self._databaseHealth = null;
                self.startDatabaseCheck(Boolean(deep));
            };
            var refresh = document.getElementById("settings-db-refresh");
            if (refresh) refresh.addEventListener("click", function () { reload(false); });
            var deep = document.getElementById("settings-db-deep");
            if (deep) deep.addEventListener("click", function () { reload(true); });
            var backup = document.getElementById("settings-db-backup");
            if (backup) {
                backup.addEventListener("click", function () {
                    backup.disabled = true;
                    if (message) {
                        message.className = "settings-message";
                        message.textContent = "Создание и проверка сжатого backup…";
                    }
                    if (typeof DDSOperations === "undefined") {
                        message.textContent = "Модуль операций недоступен.";
                        backup.disabled = false;
                        return;
                    }
                    var started = DDSOperations.start(
                        "database-backup",
                        "Создание backup",
                        "/api/database/backup?background=true",
                        { method: "POST" }
                    );
                    if (!started) {
                        message.textContent = "Backup уже выполняется.";
                        backup.disabled = false;
                    }
                });
            }
        },

        bindRbDocCardEvents: function () {
            var self = this;
            var input = document.getElementById("settings-rb-file");
            var previewBtn = document.getElementById("settings-rb-preview");
            var applyBtn = document.getElementById("settings-rb-apply");
            var message = document.getElementById("settings-rb-message");
            var preview = document.getElementById("settings-rb-preview-result");
            if (!input || !previewBtn || !applyBtn || !message || !preview) return;
            var selectedFile = null;
            previewBtn.addEventListener("click", function () {
                if (!input.files || !input.files.length) {
                    message.textContent = "Выберите файл RB_DocCard.xlsx.";
                    return;
                }
                selectedFile = input.files[0];
                previewBtn.disabled = true;
                applyBtn.disabled = true;
                message.textContent = "Проверка…";
                SettingsAPI.previewRbDocCard(selectedFile)
                    .then(function (data) {
                        preview.innerHTML = SettingsRenderer.renderRbDocCardPreview(data);
                        message.textContent = "Проверка завершена. Проверьте цифры перед применением.";
                        applyBtn.disabled = false;
                    })
                    .catch(function (error) {
                        message.textContent = error.message;
                    })
                    .finally(function () {
                        previewBtn.disabled = false;
                    });
            });
            applyBtn.addEventListener("click", function () {
                if (!selectedFile) return;
                if (!window.confirm("Применить изменения WBS, дисциплины, DocTitle и ObjectCode?")) {
                    return;
                }
                applyBtn.disabled = true;
                previewBtn.disabled = true;
                message.textContent = "Применение…";
                SettingsAPI.applyRbDocCard(selectedFile)
                    .then(function (data) {
                        message.textContent =
                            "Обновлено документов: " + data.updated_documents +
                            "; не найдено кодов: " + data.missing_rows + ".";
                        if (window.SearchModule && window.SearchModule.performSearch) {
                            window.SearchModule.performSearch("", 1);
                        }
                    })
                    .catch(function (error) {
                        message.textContent = error.message;
                        applyBtn.disabled = false;
                    })
                    .finally(function () {
                        previewBtn.disabled = false;
                    });
            });
        },

        bindSystemEvents: function () {
            var self = this;
            var tqrUpload = document.getElementById("settings-tqr-upload");
            var tqrFile = document.getElementById("settings-tqr-registry-file");
            var tqrMessage = document.getElementById("settings-tqr-upload-message");
            if (tqrUpload && tqrFile) {
                tqrUpload.addEventListener("click", function () {
                    if (!tqrFile.files || !tqrFile.files.length) {
                        if (tqrMessage) tqrMessage.textContent = "Выберите .xlsx-файл.";
                        return;
                    }
                    tqrUpload.disabled = true;
                    if (tqrMessage) {
                        tqrMessage.className = "settings-message";
                        tqrMessage.textContent = "Загрузка и импорт реестра…";
                    }
                    SettingsAPI.uploadTqrRegistry(tqrFile.files[0])
                        .then(function (result) {
                            var pathInput = document.getElementById("settings-tqr-registry-path");
                            if (pathInput) pathInput.value = result.path;
                            if (tqrMessage) {
                                tqrMessage.className = "settings-message success";
                                tqrMessage.textContent = result.message;
                            }
                        })
                        .catch(function (error) {
                            if (tqrMessage) {
                                tqrMessage.className = "settings-message error";
                                tqrMessage.textContent = error.message;
                            }
                        })
                        .finally(function () { tqrUpload.disabled = false; });
                });
            }
            self.bindFileNamesExport();
            self.loadFileNamesExportInfo();
            var form = document.getElementById("settings-system-form");
            if (form) {
                form.addEventListener("submit", function (e) {
                    e.preventDefault();
                    var rdDirectory = document.getElementById("settings-rd-directory");
                    var dbPath = document.getElementById("settings-db-path");
                    var tqrRegistry = document.getElementById("settings-tqr-registry-path");
                    var logDirectory = document.getElementById("settings-log-directory");
                    var data = {};
                    if (rdDirectory && rdDirectory.value.trim()) {
                        data.rd_directory = rdDirectory.value.trim();
                    }
                    if (dbPath && dbPath.value.trim()) {
                        data.db_path = dbPath.value.trim();
                    }
                    if (tqrRegistry) {
                        data.tqr_registry_path = tqrRegistry.value.trim();
                    }
                    if (logDirectory) {
                        data.log_directory = logDirectory.value.trim();
                    }
                    if (!data.rd_directory && !data.db_path &&
                            !data.tqr_registry_path && !data.log_directory) {
                        self.showSystemMessage("Заполните хотя бы одно поле.", "error");
                        return;
                    }
                    SettingsAPI.updateSettings(data)
                        .then(function (result) {
                            var msgClass = "success";
                            if (result.requires_restart) {
                                msgClass = "info";
                            }
                            self.showSystemMessage(result.message, msgClass);
                        })
                        .catch(function (error) {
                            self.showSystemMessage(error.message, "error");
                        });
                });
            }
        },

        showProfileMessage: function (text, type) {
            var el = document.getElementById("settings-profile-message");
            if (el) {
                el.textContent = text;
                el.className = "settings-message settings-message--" + type;
            }
        },

        showScanMessage: function (text, type) {
            var el = document.getElementById("settings-scan-message");
            if (el) {
                el.textContent = text;
                el.className = "settings-message settings-message--" + type;
            }
        },

        showSystemMessage: function (text, type) {
            var el = document.getElementById("settings-system-message");
            if (el) {
                el.textContent = text;
                el.className = "settings-message settings-message--" + type;
            }
        }
    };

    /* ==============================================================
       5. Вспомогательные функции
       ============================================================== */

    /* ==============================================================
       6. Экспорт для внешних модулей
       ============================================================== */

    if (typeof window !== "undefined") {
        window.SettingsModule = {
            init: function (options) {
                SettingsPanel.init(options);
            },
            open: function () {
                SettingsPanel.open();
            },
            close: function () {
                SettingsPanel.close();
            },
            /**
             * Возвращает текущее состояние панели настроек.
             * Используется другими модулями (например, ``app.js``)
             * для защиты от конфликтов активного состояния иконок
             * Activity Bar.
             *
             * @returns {boolean} — ``true``, если панель открыта.
             */
            isOpen: function () {
                return SettingsPanel.isOpen;
            }
        };
    }
})();
