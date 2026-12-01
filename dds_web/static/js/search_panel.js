/**
 * Search panel: unified actions/chips row.
 *
 * Two visual states:
 *   - no chips: compact search card with the inline save star;
 *   - chips: card expands and contains actions, active filters,
 *     role chips and saved searches.
 *
 * Saved chips are fitted to one non-wrapping line.  After every
 * filter/saved/resize change the rightmost (oldest) chips that do not
 * fit are hidden; the data remains available in the command palette.
 */
(function () {
    "use strict";

    var FILTERS = [
        {
            key: "object_code",
            title: "WBS",
            value: function (f) { return f.object_code; },
            cls: "search-filter-chip--object"
        },
        {
            key: "discipline_code",
            title: "Дисциплина",
            value: function (f) { return f.discipline_code; },
            cls: "search-filter-chip--discipline"
        },
        {
            key: "document_type_code",
            title: "Тип документа",
            value: function (f) { return f.document_type_code; },
            cls: "search-filter-chip--type"
        }
    ];

    var ROLES = [
        { key: "only_fd", label: "FD" },
        { key: "only_as", label: "AS" },
        { key: "only_tqr", label: "TQR" }
    ];

    var observer = null;
    var lastAppliedFilters = null;

    function filterValues() {
        if (typeof FilterCoordinator === "undefined" ||
            typeof FilterCoordinator.getFilterValues !== "function") {
            return {};
        }
        return FilterCoordinator.getFilterValues() || {};
    }

    function activeChips(applied) {
        var filters = applied || filterValues();
        var result = [];
        FILTERS.forEach(function (def) {
            var value = def.value(filters);
            if (!value) return;
            result.push({
                key: def.key,
                title: def.title + " " + value,
                value: value,
                cls: def.cls
            });
        });
        ROLES.forEach(function (role) {
            if (!filters[role.key]) return;
            result.push({
                key: role.key,
                title: "Убрать фильтр " + role.label,
                value: role.label,
                cls: "search-filter-chip--role",
                role: true
            });
        });
        return result;
    }

    function createActiveChip(chip) {
        var button = document.createElement("button");
        button.type = "button";
        button.className = "active-filter-chip search-filter-chip " + chip.cls;
        button.title = chip.title;
        button.setAttribute("aria-label", chip.title);
        button.dataset.filter = chip.key;

        var value = document.createElement("span");
        value.className = "search-filter-chip__value";
        value.textContent = chip.value;
        button.appendChild(value);

        if (!chip.role) {
            var dot = document.createElement("span");
            dot.className = "search-filter-chip__dot";
            dot.setAttribute("aria-hidden", "true");
            button.appendChild(dot);
        }

        var remove = document.createElement("span");
        remove.className = "search-filter-chip__remove";
        remove.textContent = "×";
        remove.setAttribute("aria-hidden", "true");
        button.appendChild(remove);

        button.addEventListener("click", function () {
            if (typeof FilterCoordinator !== "undefined" &&
                typeof FilterCoordinator.clearFilter === "function") {
                FilterCoordinator.clearFilter(chip.key);
            }
            if (window.SearchModule &&
                typeof window.SearchModule.performSearch === "function") {
                var input = document.getElementById("search-input");
                window.SearchModule.performSearch(
                    input ? input.value : "",
                    1
                );
            } else {
                render();
            }
        });
        return button;
    }

    function createSavedChip(item) {
        var entry = document.createElement("span");
        entry.className = "saved-searches-inline__entry search-saved-chip";

        var apply = document.createElement("button");
        apply.type = "button";
        apply.className = "saved-searches-inline__item search-saved-chip__apply";
        apply.textContent = item.label || item.query || "Без запроса";
        apply.title = "Применить сохранённый поиск «" + apply.textContent + "»";
        apply.setAttribute("aria-label", apply.title);
        apply.addEventListener("click", function () {
            if (window.SearchModule) window.SearchModule.applySavedSearch(item);
        });

        var remove = document.createElement("button");
        remove.type = "button";
        remove.className = "saved-searches-inline__remove search-saved-chip__remove";
        remove.textContent = "×";
        remove.title = "Удалить сохранённый поиск «" + apply.textContent + "»";
        remove.setAttribute("aria-label", remove.title);
        remove.addEventListener("click", function (event) {
            event.stopPropagation();
            if (window.SearchModule) window.SearchModule.deleteSavedSearch(item);
        });

        entry.appendChild(apply);
        entry.appendChild(remove);
        return entry;
    }

    function updateSaveButton() {
        var button = document.getElementById("save-search");
        if (!button) return;
        var state = "empty";
        if (window.SearchModule &&
            typeof window.SearchModule.getSaveState === "function") {
            state = window.SearchModule.getSaveState();
        }
        button.dataset.saveState = state;
        button.classList.toggle("is-saved", state === "saved");
        button.disabled = state === "empty";
        if (state === "saved") {
            button.title = "Поиск уже сохранён";
        } else if (state === "empty") {
            button.title = "Нет запроса или фильтров";
        } else {
            button.title = "Сохранить поиск";
        }
        button.setAttribute("aria-label", button.title);
    }

    function fitSaved() {
        var row = document.getElementById("active-filters");
        var group = document.getElementById("saved-searches-inline");
        if (!row || !group) return;
        var chips = Array.prototype.slice.call(
            group.querySelectorAll(".search-saved-chip")
        );
        chips.forEach(function (chip) { chip.style.display = ""; });
        if (!chips.length) return;
        var right = row.getBoundingClientRect().right;
        while (true) {
            var visible = chips.filter(function (chip) {
                return chip.style.display !== "none";
            });
            if (!visible.length) break;
            var last = visible[visible.length - 1];
            if (last.getBoundingClientRect().right <= right - 1) break;
            last.style.display = "none";
        }
    }

    function hasResetableInlineState() {
        var latest = document.getElementById("search-latest-only");
        if (latest && latest.checked) return true;
        var filters = filterValues();
        if (filters.file_name) return true;
        if (typeof FilterCoordinator === "undefined") return false;
        if (typeof FilterCoordinator.isContentOnlyMode === "function" &&
            FilterCoordinator.isContentOnlyMode()) return true;
        if (typeof FilterCoordinator.isFilterOnlyMode === "function" &&
            FilterCoordinator.isFilterOnlyMode()) return true;
        return false;
    }

    function render(appliedFilters) {
        if (appliedFilters !== undefined) {
            lastAppliedFilters = appliedFilters;
        }
        var row = document.getElementById("active-filters");
        var list = document.getElementById("active-filters-list");
        var savedList = document.getElementById("saved-searches-inline");
        var inlineReset = document.getElementById("reset-filters-inline");
        if (!row || !list || !savedList) return;

        var applied = lastAppliedFilters;
        if (applied && activeChips(applied).length === 0) {
            // An empty applied snapshot must not hide filters the
            // operator has just entered in the form.
            applied = null;
            lastAppliedFilters = null;
        }
        var active = activeChips(applied || undefined);
        var saved = (window.SearchModule &&
            typeof window.SearchModule.getSavedSearches === "function")
            ? window.SearchModule.getSavedSearches() : [];
        var hasChips = active.length > 0 || saved.length > 0;

        list.innerHTML = "";
        savedList.innerHTML = "";
        active.forEach(function (chip) {
            list.appendChild(createActiveChip(chip));
        });
        saved.forEach(function (item) {
            savedList.appendChild(createSavedChip(item));
        });

        row.classList.toggle("hidden", !hasChips);
        if (inlineReset) {
            inlineReset.classList.toggle(
                "hidden", hasChips || !hasResetableInlineState()
            );
        }

        // Состояние ★ обновляется всегда, даже когда строка чипов
        // скрыта. Иначе удаление последнего сохранённого запроса
        // оставляло звезду «сохранённой».
        updateSaveButton();
        if (!hasChips) return;
        fitSaved();
    }

    function resetFilters() {
        lastAppliedFilters = null;
        if (typeof FilterCoordinator !== "undefined" &&
            typeof FilterCoordinator.reset === "function") {
            FilterCoordinator.reset();
        }
        var latest = document.getElementById("search-latest-only");
        if (latest) latest.checked = false;
        var input = document.getElementById("search-input");
        if (window.SearchModule && window.SearchModule.performSearch) {
            window.SearchModule.performSearch(input ? input.value : "", 1);
        }
        render();
    }

    function bind() {
        var save = document.getElementById("save-search");
        if (save && save.dataset.bound !== "true") {
            save.dataset.bound = "true";
            save.addEventListener("click", function () {
                if (window.SearchModule &&
                    typeof window.SearchModule.saveCurrentSearch === "function") {
                    window.SearchModule.saveCurrentSearch();
                }
            });
        }

        ["active-filters-clear", "reset-filters-inline"].forEach(function (id) {
            var reset = document.getElementById(id);
            if (!reset || reset.dataset.bound === "true") return;
            reset.dataset.bound = "true";
            reset.addEventListener("click", resetFilters);
        });

        var latest = document.getElementById("search-latest-only");
        if (latest && latest.dataset.panelBound !== "true") {
            latest.dataset.panelBound = "true";
            latest.addEventListener("change", render);
        }

        var queryInput = document.getElementById("search-input");
        if (queryInput && queryInput.dataset.saveStateBound !== "true") {
            queryInput.dataset.saveStateBound = "true";
            queryInput.addEventListener("input", updateSaveButton);
        }

        var card = document.getElementById("search-panel-card");
        if (card && typeof ResizeObserver !== "undefined" && !observer) {
            observer = new ResizeObserver(function () { fitSaved(); });
            observer.observe(card);
        }
    }

    function init() {
        bind();
        render();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }

    window.SearchPanel = {
        render: render,
        reset: resetFilters
    };
})();
