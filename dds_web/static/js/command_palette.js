/**
 * Командная палитра DDS (Ctrl+Alt+Shift+K / F2).
 *
 * Вкладки:
 *   - «Команды» — прежние команды;
 *   - «Сохранённые запросы» — полный список сохранённых поисков,
 *     включая чипы, не поместившиеся в строку поиска.
 */
(function () {
    "use strict";

    var overlay = null;
    var input = null;
    var list = null;
    var tabs = null;
    var filtered = [];
    var activeIndex = 0;
    var mode = "commands";

    function openSettings(section) {
        var settings = document.getElementById("activity-settings");
        if (settings) settings.click();
        if (!section) return;
        window.setTimeout(function () {
            var item = document.querySelector(
                '.settings-nav-item[data-section="' + section + '"]'
            );
            if (item) item.click();
        }, 80);
    }

    function commands() {
        var items = [
            {
                id: "focus-search",
                label: "Фокус на поиск",
                hint: "поиск",
                run: function () {
                    var field = document.getElementById("search-input");
                    if (field) field.focus();
                }
            },
            {
                id: "clear-query-history",
                label: "Очистить историю запросов",
                hint: "локальная история",
                run: function () {
                    if (window.DDSQueryHistory) {
                        window.DDSQueryHistory.clear();
                    }
                }
            },
            {
                id: "saved-history",
                label: "История запросов",
                hint: "сохранённые поиски",
                run: function () {
                    if (window.DDSCommandPalette) {
                        window.DDSCommandPalette.openSaved();
                    }
                }
            },
            {
                id: "operations",
                label: "Открыть панель операций",
                hint: "индекс / БД",
                run: function () {
                    if (window.DDSOperations) window.DDSOperations.openPanel();
                }
            },
            {
                id: "check-index",
                label: "Проверить индекс",
                hint: "фоновая операция",
                run: function () {
                    if (window.DDSOperations) {
                        window.DDSOperations.start(
                            "index-refresh",
                            "Проверка индекса",
                            "/api/index/status?refresh=true"
                        );
                    }
                }
            },
            {
                id: "clear-filters",
                label: "Сбросить фильтры",
                hint: "поиск",
                run: function () {
                    if (window.SearchPanel) {
                        window.SearchPanel.reset();
                    }
                }
            },
            {
                id: "settings",
                label: "Открыть настройки",
                hint: "профиль",
                run: function () { openSettings(); }
            },
            {
                id: "settings-scan",
                label: "Настройки → Сканирование",
                hint: "операции",
                run: function () { openSettings("scan"); }
            },
            {
                id: "settings-db",
                label: "Настройки → База данных",
                hint: "диагностика",
                run: function () { openSettings("database"); }
            },
            {
                id: "density",
                label: "Переключить плотность интерфейса",
                hint: "компактно / обычно",
                run: function () {
                    if (window.DDSDensity) window.DDSDensity.toggle();
                }
            }
        ];
        var initData = document.getElementById("main-init-data");
        if (initData && initData.dataset.role === "admin") {
            items.splice(3, 0, {
                id: "check-db",
                label: "Проверить БД",
                hint: "фоновая операция",
                run: function () {
                    if (window.DDSOperations) {
                        window.DDSOperations.start(
                            "database-health",
                            "Проверка БД",
                            "/api/database/health"
                        );
                    }
                }
            });
        }
        return items;
    }

    function savedCommands() {
        if (!window.SearchModule ||
            typeof window.SearchModule.getSavedSearches !== "function") {
            return [];
        }
        return window.SearchModule.getSavedSearches().map(function (item) {
            var query = item.query || "";
            var filters = item.filters || {};
            var details = [];
            if (filters.object_code) details.push("WBS " + filters.object_code);
            if (filters.discipline_code) details.push("Дисциплина " + filters.discipline_code);
            if (filters.document_type_code) details.push("Тип " + filters.document_type_code);
            if (filters.only_fd) details.push("FD");
            if (filters.only_as) details.push("AS");
            if (filters.only_tqr) details.push("TQR");
            return {
                id: "saved:" + (item.label || query),
                label: item.label || query || "Без запроса",
                hint: query || details.join(" · "),
                item: item
            };
        });
    }

    function activeItems() {
        return mode === "saved" ? savedCommands() : commands();
    }

    function updateTabCounts() {
        if (!tabs) return;
        var count = tabs.querySelector("[data-saved-count]");
        if (count) count.textContent = String(savedCommands().length);
    }

    function render() {
        if (!list) return;
        list.innerHTML = "";
        if (mode === "saved") {
            if (!filtered.length) {
                var empty = document.createElement("div");
                empty.className = "command-palette__empty";
                empty.textContent = "Нет сохранённых запросов";
                list.appendChild(empty);
                return;
            }
            filtered.forEach(function (entry, index) {
                var row = document.createElement("div");
                row.className = "command-palette__saved" +
                    (index === activeIndex ? " is-active" : "");
                var apply = document.createElement("button");
                apply.type = "button";
                apply.className = "command-palette__saved-apply";
                var label = document.createElement("span");
                label.className = "command-palette__label";
                label.textContent = entry.label;
                var hint = document.createElement("span");
                hint.className = "command-palette__hint";
                hint.textContent = entry.hint;
                apply.appendChild(label);
                apply.appendChild(hint);
                apply.addEventListener("mousedown", function (event) {
                    event.preventDefault();
                    activeIndex = index;
                    runActive();
                });
                var remove = document.createElement("button");
                remove.type = "button";
                remove.className = "command-palette__saved-remove";
                remove.textContent = "×";
                remove.title = "Удалить сохранённый поиск";
                remove.setAttribute("aria-label", "Удалить сохранённый поиск");
                remove.addEventListener("mousedown", function (event) {
                    event.preventDefault();
                    event.stopPropagation();
                    if (window.SearchModule) {
                        window.SearchModule.deleteSavedSearch(entry.item);
                    }
                    filter(input ? input.value : "");
                });
                row.appendChild(apply);
                row.appendChild(remove);
                list.appendChild(row);
            });
            return;
        }

        filtered.forEach(function (command, index) {
            var row = document.createElement("button");
            row.type = "button";
            row.className = "command-palette__item" +
                (index === activeIndex ? " is-active" : "");
            row.innerHTML =
                '<span class="command-palette__label"></span>' +
                '<span class="command-palette__hint"></span>';
            row.querySelector(".command-palette__label").textContent = command.label;
            row.querySelector(".command-palette__hint").textContent = command.hint || "";
            row.addEventListener("mousedown", function (event) {
                event.preventDefault();
                activeIndex = index;
                runActive();
            });
            list.appendChild(row);
        });
    }

    function filter(value) {
        var needle = String(value || "").toLowerCase().trim();
        filtered = activeItems().filter(function (item) {
            return !needle || (item.label + " " + (item.hint || ""))
                .toLowerCase().indexOf(needle) !== -1;
        });
        activeIndex = 0;
        updateTabCounts();
        render();
    }

    function switchMode(next) {
        mode = next;
        if (input) input.value = "";
        if (tabs) {
            tabs.querySelectorAll("[data-palette-tab]").forEach(function (tab) {
                tab.classList.toggle(
                    "is-active", tab.dataset.paletteTab === mode
                );
            });
        }
        if (input) {
            input.placeholder = mode === "saved"
                ? "Поиск по сохранённым…"
                : "Команда или раздел… (Ctrl+Alt+Shift+K или F2)";
        }
        filter("");
    }

    function runActive() {
        var item = filtered[activeIndex];
        if (!item) return;
        close();
        if (mode === "saved") {
            if (window.SearchModule) {
                window.SearchModule.applySavedSearch(item.item);
            }
            return;
        }
        item.run();
    }

    function build() {
        if (overlay) return;
        overlay = document.createElement("div");
        overlay.className = "command-palette";
        overlay.hidden = true;
        overlay.setAttribute("role", "dialog");
        overlay.setAttribute("aria-modal", "true");
        overlay.innerHTML =
            '<div class="command-palette__dialog">' +
            '<input id="command-palette-input" class="command-palette__input" ' +
            'type="text" autocomplete="off" ' +
            'placeholder="Команда или раздел… (Ctrl+Alt+Shift+K или F2)" ' +
            'aria-label="Команда" ' +
            'aria-keyshortcuts="Control+Alt+Shift+K Meta+Alt+Shift+K F2">' +
            '<div class="command-palette__tabs" role="tablist">' +
            '<button type="button" class="command-palette__tab is-active" ' +
            'data-palette-tab="commands" role="tab">Команды</button>' +
            '<button type="button" class="command-palette__tab" ' +
            'data-palette-tab="saved" role="tab">Сохранённые запросы ' +
            '<span data-saved-count>0</span></button>' +
            '</div>' +
            '<div id="command-palette-list" class="command-palette__list" ' +
            'role="listbox"></div>' +
            '</div>';
        document.body.appendChild(overlay);
        input = document.getElementById("command-palette-input");
        list = document.getElementById("command-palette-list");
        tabs = overlay.querySelector(".command-palette__tabs");
        tabs.querySelectorAll("[data-palette-tab]").forEach(function (tab) {
            tab.addEventListener("click", function () {
                switchMode(tab.dataset.paletteTab);
            });
        });
        overlay.addEventListener("mousedown", function (event) {
            if (event.target === overlay) close();
        });
        input.addEventListener("input", function () {
            filter(input.value);
        });
        input.addEventListener("keydown", function (event) {
            if (event.key === "Escape") {
                close();
                return;
            }
            if (event.key === "ArrowDown") {
                event.preventDefault();
                activeIndex = Math.min(activeIndex + 1, filtered.length - 1);
                render();
            } else if (event.key === "ArrowUp") {
                event.preventDefault();
                activeIndex = Math.max(activeIndex - 1, 0);
                render();
            } else if (event.key === "Enter") {
                event.preventDefault();
                runActive();
            }
        });
    }

    function open() {
        build();
        overlay.hidden = false;
        switchMode("commands");
        input.focus();
    }

    function close() {
        if (overlay) overlay.hidden = true;
    }

    document.addEventListener("keydown", function (event) {
        var isCommand = (event.ctrlKey || event.metaKey) &&
            event.altKey && event.shiftKey && event.code === "KeyK";
        var isFallback = !event.ctrlKey && !event.metaKey &&
            !event.altKey && !event.shiftKey && event.key === "F2";
        if (isCommand || isFallback) {
            event.preventDefault();
            if (overlay && !overlay.hidden) close(); else open();
        } else if (event.key === "Escape" && overlay && !overlay.hidden) {
            close();
        }
    });

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", build);
    } else {
        build();
    }

    function openSaved() {
        build();
        overlay.hidden = false;
        switchMode("saved");
        input.focus();
    }

    window.DDSCommandPalette = {
        open: open,
        openSaved: openSaved,
        close: close
    };
})();
