/**
 * Local search-query autocomplete (stage 1).
 *
 * Sources:
 *   - saved searches;
 *   - successful-query history (localStorage);
 *   - object/discipline/document-type reference values.
 *
 * There is no network request in this stage. The dropdown only fills
 * the query or applies a filter; it never submits the search form.
 */
(function () {
    "use strict";

    var MAX_ITEMS = 8;
    var MAX_SAVED = 3;
    var MAX_HISTORY = 4;
    var MAX_REFERENCES = 4;

    var input = null;
    var dropdown = null;
    var activeButtons = [];
    var activeIndex = -1;
    var bound = false;
    var remoteItems = [];
    var remoteQueryKey = "";
    var pendingRemoteKey = "";
    var remoteController = null;
    var remoteTimer = null;
    var remoteCache = new Map();

    function normalize(value) {
        return String(value || "")
            .toLocaleLowerCase("ru")
            .replace(/ё/g, "е")
            .trim();
    }

    function references() {
        if (typeof FilterCoordinator === "undefined" ||
            typeof FilterCoordinator.getReferences !== "function") {
            return {};
        }
        return FilterCoordinator.getReferences() || {};
    }

    function contextKey() {
        if (typeof FilterCoordinator === "undefined" ||
            typeof FilterCoordinator.getFilterValues !== "function") {
            return "";
        }
        var filters = FilterCoordinator.getFilterValues() || {};
        return [
            filters.object_code || "",
            filters.discipline_code || "",
            filters.document_type_code || ""
        ].join("|");
    }

    function queryKey(query) {
        return normalize(query) + "\u0000" + contextKey();
    }

    function cancelRemote() {
        if (remoteTimer) {
            window.clearTimeout(remoteTimer);
            remoteTimer = null;
        }
        if (remoteController) {
            remoteController.abort();
            remoteController = null;
        }
        pendingRemoteKey = "";
    }

    function isOpen() {
        return Boolean(dropdown && !dropdown.hidden);
    }

    function hide(abortRemote) {
        if (abortRemote !== false) cancelRemote();
        remoteItems = [];
        remoteQueryKey = "";
        if (!dropdown) return;
        dropdown.hidden = true;
        dropdown.textContent = "";
        activeButtons = [];
        activeIndex = -1;
        input.setAttribute("aria-expanded", "false");
        input.removeAttribute("aria-activedescendant");
    }

    function show() {
        dropdown.hidden = false;
        input.setAttribute("aria-expanded", "true");
    }

    function setActive(index) {
        if (!activeButtons.length) {
            activeIndex = -1;
            input.removeAttribute("aria-activedescendant");
            return;
        }
        if (index < 0) index = activeButtons.length - 1;
        if (index >= activeButtons.length) index = 0;
        activeButtons.forEach(function (button, i) {
            var selected = i === index;
            button.classList.toggle("is-active", selected);
            button.setAttribute("aria-selected", selected ? "true" : "false");
        });
        activeIndex = index;
        var active = activeButtons[index];
        input.setAttribute("aria-activedescendant", active.id);
        active.scrollIntoView({ block: "nearest" });
    }

    function appendHighlighted(parent, text, prefix) {
        var label = String(text || "");
        var normalizedLabel = normalize(label);
        var normalizedPrefix = normalize(prefix);
        var at = normalizedPrefix ? normalizedLabel.indexOf(normalizedPrefix) : -1;
        if (at < 0) {
            parent.textContent = label;
            return;
        }
        var length = normalizedPrefix.length;
        parent.appendChild(document.createTextNode(label.slice(0, at)));
        var strong = document.createElement("strong");
        strong.textContent = label.slice(at, at + length);
        parent.appendChild(strong);
        parent.appendChild(document.createTextNode(label.slice(at + length)));
    }

    function addButton(group, item, prefix) {
        var button = document.createElement("button");
        button.type = "button";
        button.tabIndex = -1;
        button.id = "search-suggestion-" + activeButtons.length;
        button.className = "search-suggestions__item";
        button.setAttribute("role", "option");
        button.setAttribute("aria-selected", "false");

        var label = document.createElement("span");
        label.className = "search-suggestions__label";
        appendHighlighted(label, item.label, prefix);
        button.appendChild(label);

        if (item.hint) {
            var hint = document.createElement("span");
            hint.className = "search-suggestions__hint";
            hint.textContent = item.hint;
            button.appendChild(hint);
        }

        button.addEventListener("mousedown", function (event) {
            event.preventDefault();
        });
        button.addEventListener("mouseenter", function () {
            setActive(activeButtons.indexOf(button));
        });
        button.addEventListener("click", function () {
            apply(item);
        });
        group.appendChild(button);
        activeButtons.push(button);
    }

    function addGroup(title, items, prefix, onClear) {
        if (!items.length) return;
        var group = document.createElement("div");
        group.className = "search-suggestions__group";
        var heading = document.createElement("div");
        heading.className = "search-suggestions__group-title";
        var titleNode = document.createElement("span");
        titleNode.textContent = title;
        heading.appendChild(titleNode);
        if (onClear) {
            var clear = document.createElement("button");
            clear.type = "button";
            clear.tabIndex = -1;
            clear.className = "search-suggestions__clear";
            clear.textContent = "Очистить";
            clear.addEventListener("mousedown", function (event) {
                event.preventDefault();
            });
            clear.addEventListener("click", onClear);
            heading.appendChild(clear);
        }
        group.appendChild(heading);
        items.forEach(function (item) {
            addButton(group, item, prefix);
        });
        dropdown.appendChild(group);
    }

    function savedItems(query) {
        if (!window.SearchModule ||
            typeof window.SearchModule.getSavedSearches !== "function") {
            return [];
        }
        var q = normalize(query);
        return window.SearchModule.getSavedSearches()
            .filter(function (item) {
                if (!q) return true;
                return normalize(item.label || item.query).indexOf(q) === 0;
            })
            .slice(0, MAX_SAVED)
            .map(function (item) {
                return {
                    kind: "saved",
                    label: item.label || item.query || "Без запроса",
                    hint: "сохранённый",
                    queryKey: item.query || "",
                    action: { type: "saved", item: item }
                };
            });
    }

    function historyItems(query, seenQueries) {
        if (!window.DDSQueryHistory) return [];
        var q = normalize(query);
        return window.DDSQueryHistory.getAll()
            .filter(function (item) {
                var itemQuery = normalize(item.query);
                if (q && itemQuery.indexOf(q) !== 0) return false;
                if (seenQueries[itemQuery]) return false;
                seenQueries[itemQuery] = true;
                return true;
            })
            .slice(0, MAX_HISTORY)
            .map(function (item) {
                var filters = window.DDSQueryHistory.describeFilters(item.filters);
                return {
                    kind: "history",
                    label: item.query,
                    hint: filters || "история",
                    action: { type: "query", query: item.query }
                };
            });
    }

    function referenceItems(query) {
        if (!query || /\s/.test(query)) return [];
        var q = normalize(query);
        if (!q) return [];
        var data = references();
        var definitions = [
            { key: "objects", title: "Объекты", category: "object", hint: "объект" },
            { key: "disciplines", title: "Дисциплины", category: "discipline", hint: "дисциплина" },
            { key: "documentTypes", title: "Типы документа", category: "document_type", hint: "тип" }
        ];
        var result = [];
        var seen = Object.create(null);
        definitions.forEach(function (definition) {
            var reference = data[definition.key] || {};
            var candidates = [];
            (reference.codes || []).forEach(function (code) {
                candidates.push({ label: code, code: code, hint: definition.hint });
            });
            ["aliases_ru", "aliases_en"].forEach(function (field) {
                (reference[field] || []).forEach(function (alias) {
                    if (!alias || !alias.alias || !alias.code) return;
                    candidates.push({
                        label: alias.alias,
                        code: alias.code,
                        hint: alias.code
                    });
                });
            });
            candidates.some(function (candidate) {
                if (normalize(candidate.label).indexOf(q) !== 0) return false;
                var key = definition.category + ":" + candidate.code + ":" +
                    normalize(candidate.label);
                if (seen[key]) return false;
                seen[key] = true;
                result.push({
                    kind: definition.category,
                    label: candidate.label,
                    hint: candidate.hint,
                    action: {
                        type: "filter",
                        category: definition.category,
                        code: candidate.code
                    }
                });
                return result.length >= MAX_REFERENCES;
            });
        });
        return result.slice(0, MAX_REFERENCES);
    }

    function scheduleRemote(query) {
        if (!input || !window.fetch) return;
        var value = String(query || "").trim();
        if (value.length < 2) {
            cancelRemote();
            remoteItems = [];
            remoteQueryKey = "";
            return;
        }
        var key = queryKey(value);
        if (key === remoteQueryKey) return;
        if (remoteCache.has(key)) {
            remoteItems = remoteCache.get(key);
            remoteQueryKey = key;
            if (isOpen() || input === document.activeElement) build();
            return;
        }
        cancelRemote();
        pendingRemoteKey = key;
        remoteTimer = window.setTimeout(function () {
            remoteTimer = null;
            var filters = (typeof FilterCoordinator !== "undefined" &&
                FilterCoordinator.getFilterValues)
                ? FilterCoordinator.getFilterValues() : {};
            var params = new URLSearchParams();
            params.set("q", value);
            params.set("limit", "8");
            ["object_code", "discipline_code", "document_type_code"].forEach(
                function (field) {
                    if (filters[field]) params.set(field, filters[field]);
                }
            );
            var controller = new AbortController();
            remoteController = controller;
            fetch("/api/search/suggest?" + params.toString(), {
                signal: controller.signal
            })
                .then(function (response) {
                    if (!response.ok) throw new Error("suggest failed");
                    return response.json();
                })
                .then(function (data) {
                    if (pendingRemoteKey !== key) return;
                    if (queryKey(input.value.trim()) !== key) return;
                    remoteItems = (data.items || []).map(function (item) {
                        return {
                            kind: item.kind || "document",
                            label: item.label || item.text,
                            hint: item.hint || (
                                item.kind === "tag" ? "тег" :
                                    item.kind === "term" ? "термин" : "документ"
                            ),
                            action: { type: "query", query: item.text }
                        };
                    });
                    remoteQueryKey = key;
                    pendingRemoteKey = "";
                    remoteCache.set(key, remoteItems);
                    while (remoteCache.size > 20) {
                        remoteCache.delete(remoteCache.keys().next().value);
                    }
                    if (isOpen() || input === document.activeElement) build();
                })
                .catch(function (error) {
                    if (error && error.name === "AbortError") return;
                    pendingRemoteKey = "";
                })
                .finally(function () {
                    if (remoteController === controller) remoteController = null;
                });
        }, 180);
    }

    function build() {
        if (!dropdown) return;
        dropdown.textContent = "";
        activeButtons = [];
        activeIndex = -1;
        input.removeAttribute("aria-activedescendant");

        var query = input.value.trim();
        var seenQueries = Object.create(null);
        var saved = savedItems(query);
        saved.forEach(function (item) {
            var key = normalize(item.queryKey || "");
            if (key) seenQueries[key] = true;
        });
        var history = historyItems(query, seenQueries);
        var remaining = Math.max(0, MAX_ITEMS - saved.length - history.length);
        var refs = referenceItems(query).slice(0, remaining);
        var docs = [];
        var terms = [];
        var tags = [];
        var popular = [];
        var remoteBudget = Math.max(0, remaining - refs.length);
        if (queryKey(query) === remoteQueryKey) {
            var remoteDocs = remoteItems.filter(function (item) {
                return item.kind === "document";
            });
            var remoteTerms = remoteItems.filter(function (item) {
                return item.kind === "term";
            });
            var remoteTags = remoteItems.filter(function (item) {
                return item.kind === "tag";
            });
            var remotePopular = remoteItems.filter(function (item) {
                return item.kind === "popular";
            });
            var tagBudget = Math.min(
                remoteTags.length,
                Math.max(0, Math.min(2, remoteBudget))
            );
            tags = remoteTags.slice(0, tagBudget);
            var termBudget = Math.min(
                remoteTerms.length,
                Math.max(0, Math.min(1, remoteBudget - tags.length))
            );
            terms = remoteTerms.slice(0, termBudget);
            var popularBudget = Math.min(
                remotePopular.length,
                Math.max(0, Math.min(1, remoteBudget - tags.length - terms.length))
            );
            popular = remotePopular.slice(0, popularBudget);
            docs = remoteDocs.slice(
                0, remoteBudget - tags.length - terms.length - popular.length
            );
        }

        if (!saved.length && !history.length && !refs.length &&
                !docs.length && !terms.length && !tags.length && !popular.length) {
            hide(false);
            return;
        }

        addGroup("Сохранённые", saved, query);
        addGroup("История", history, query, function (event) {
            event.preventDefault();
            if (window.DDSQueryHistory) window.DDSQueryHistory.clear();
            build();
        });
        addGroup("Объекты", refs.filter(function (item) {
            return item.kind === "object";
        }), query);
        addGroup("Дисциплины", refs.filter(function (item) {
            return item.kind === "discipline";
        }), query);
        addGroup("Типы документа", refs.filter(function (item) {
            return item.kind === "document_type";
        }), query);
        addGroup("Теги", tags, query);
        addGroup("Документы", docs, query);
        addGroup("Термины", terms, query);
        addGroup("Популярные", popular, query);

        show();
    }

    function apply(item) {
        if (!item || !item.action) return;
        var action = item.action;
        if (action.type === "query") {
            input.value = action.query;
            input.dispatchEvent(new Event("input", { bubbles: true }));
        } else if (action.type === "saved") {
            if (window.SearchModule &&
                typeof window.SearchModule.applySavedSearch === "function") {
                window.SearchModule.applySavedSearch(action.item);
            }
        } else if (action.type === "filter" && window.FilterCoordinator &&
            typeof window.FilterCoordinator.setFilterValue === "function") {
            window.FilterCoordinator.setFilterValue(action.category, action.code);
        }
        hide();
        input.focus();
    }

    function bind() {
        if (bound || !input || !dropdown) return;
        bound = true;

        input.addEventListener("focus", function () {
            build();
            scheduleRemote(input.value);
        });
        input.addEventListener("click", function () {
            build();
            scheduleRemote(input.value);
        });
        input.addEventListener("input", function () {
            var key = queryKey(input.value);
            if (key !== remoteQueryKey) {
                cancelRemote();
                remoteItems = [];
                remoteQueryKey = "";
            }
            build();
            scheduleRemote(input.value);
        });
        // Capture phase is required: FilterCoordinator also listens for
        // ArrowUp/ArrowDown on the search input and moves focus into the
        // filter fields. While the suggestion list owns these keys, the
        // filter navigation must not run.
        input.addEventListener("keydown", function (event) {
            if (event.key === "Escape") {
                if (isOpen()) {
                    event.preventDefault();
                    event.stopImmediatePropagation();
                    hide();
                }
                return;
            }
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                if (!isOpen()) build();
                if (!activeButtons.length) return;
                event.preventDefault();
                event.stopImmediatePropagation();
                if (event.key === "ArrowDown") {
                    setActive(activeIndex < 0 ? 0 : activeIndex + 1);
                } else {
                    setActive(activeIndex < 0 ? activeButtons.length - 1 : activeIndex - 1);
                }
                return;
            }
            if ((event.key === "Enter" || event.key === "Tab") && activeIndex >= 0) {
                if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) return;
                event.preventDefault();
                event.stopImmediatePropagation();
                activeButtons[activeIndex].click();
            }
        }, true);

        document.addEventListener("mousedown", function (event) {
            if (!isOpen()) return;
            if (dropdown.contains(event.target) || input.contains(event.target)) return;
            hide();
        });
        document.addEventListener("dds:query-history-changed", function () {
            if (isOpen()) build();
        });
        document.addEventListener("dds:references-loaded", function () {
            if (isOpen()) build();
        });
    }

    function init() {
        input = document.getElementById("search-input");
        dropdown = document.getElementById("search-suggestions");
        if (!input || !dropdown) return;
        bind();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }

    window.DDSearchAutocomplete = {
        open: build,
        close: hide
    };
})();
