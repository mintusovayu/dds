/**
 * Режим «Только теги»: вместо документов показывает каталог тегов.
 *
 * Клик по тегу открывает карточку тега, а не документ.
 */
(function () {
    "use strict";

    var PER_PAGE = 16;
    var controller = null;
    var state = { query: "", page: 1, total: 0 };

    function isActive() {
        return Boolean(
            window.FilterCoordinator &&
            typeof window.FilterCoordinator.isTagsOnlyMode === "function" &&
            window.FilterCoordinator.isTagsOnlyMode()
        );
    }

    function canonical(value) {
        return String(value || "").replace(/\s+/g, "").toUpperCase();
    }

    function shortContext(value) {
        var text = String(value || "")
            .replace(/\b\d{4}-[A-Z]{2,6}-\d{3,4}(?:-[A-Z0-9]{1,4})?\b/g, " ")
            .replace(/\s+/g, " ")
            .trim();
        if (text.length > 180) { text = text.slice(0, 180) + "…"; }
        return text;
    }

    function kindLabel(kind) {
        return {
            instrument: "Прибор",
            equipment: "Оборудование",
            building: "Здание",
            cable: "Кабель",
            unknown: "Тег"
        }[kind] || "Тег";
    }

    function setStatus(total) {
        var count = document.getElementById("statusbar-results-count");
        if (count) { count.textContent = "Тегов: " + total; }
        var query = document.getElementById("statusbar-query");
        if (query) { query.textContent = 'Запрос: "' + state.query + '"'; }
    }

    function showContainer() {
        var container = document.getElementById("search-results-container");
        if (container) { container.classList.remove("hidden"); }
        var empty = document.getElementById("search-empty-state");
        if (empty) { empty.classList.add("hidden"); }
    }

    function hideTagResults() {
        var wrapper = document.getElementById("tag-results-wrapper");
        if (wrapper) { wrapper.classList.add("hidden"); }
        var noResults = document.getElementById("tag-no-results");
        if (noResults) { noResults.classList.add("hidden"); }
        var pagination = document.getElementById("tag-pagination");
        if (pagination) {
            pagination.classList.add("hidden");
            pagination.replaceChildren();
        }
    }

    function hideDocumentResults() {
        var wrapper = document.getElementById("search-results-wrapper");
        if (wrapper) { wrapper.classList.add("hidden"); }
        var noResults = document.getElementById("search-no-results");
        if (noResults) { noResults.classList.add("hidden"); }
        var pagination = document.getElementById("search-pagination");
        if (pagination) {
            pagination.classList.add("hidden");
            pagination.replaceChildren();
        }
    }

    function hide() {
        // Не трогаем глобальный #search-loading: его показывает и
        // скрывает SearchRenderer. Иначе обычный поиск теряет анимацию.
        if (controller) {
            controller.abort();
            controller = null;
        }
        hideTagResults();
    }

    function hideSearchSuggestions() {
        var suggestions = document.getElementById("search-suggestions");
        if (suggestions) {
            suggestions.hidden = true;
        }
    }

    function openTag(tag) {
        // В режиме «Только теги» клик по тегу не меняет строку поиска
        // и не запускает новый поиск. Открывается та же модальная
        // карточка, что и из «Связанных тегов» документа.
        hideSearchSuggestions();
        if (window.TagCardModule && typeof window.TagCardModule.showModal === "function") {
            window.TagCardModule.showModal(tag);
        }
    }

    function renderRows(items) {
        var body = document.getElementById("tag-results-body");
        if (!body) { return; }
        body.replaceChildren();
        items.forEach(function (item) {
            var row = document.createElement("tr");
            row.className = "tag-result-row";

            var tagCell = document.createElement("td");
            var tagButton = document.createElement("button");
            tagButton.type = "button";
            tagButton.className = "tag-result-link";
            tagButton.textContent = item.tag;
            tagButton.title = "Открыть карточку тега " + item.tag;
            tagButton.addEventListener("click", function (event) {
                event.preventDefault();
                event.stopPropagation();
                openTag(item.tag);
            });
            tagCell.appendChild(tagButton);
            row.appendChild(tagCell);

            var what = document.createElement("td");
            what.className = "tag-result-what";
            var primary;
            var secondary = "";
            if (item.confidence === "C") {
                primary = item.source_title
                    ? shortContext(item.source_title)
                    : (item.instrument_type || "—");
            } else {
                primary = item.service || item.instrument_type || "—";
                secondary = item.service && item.instrument_type ? item.instrument_type : "";
            }
            what.title = item.service || item.instrument_type || "";
            what.appendChild(document.createTextNode(primary));
            if (secondary) {
                var detail = document.createElement("div");
                detail.className = "tag-result-detail";
                detail.textContent = secondary;
                what.appendChild(detail);
            }
            row.appendChild(what);

            var where = document.createElement("td");
            where.className = "tag-result-where";
            var location = [];
            if (item.wbs) { location.push("WBS " + item.wbs); }
            if (item.equipment) { location.push(item.equipment); }
            if (item.panel) { location.push(item.panel); }
            if (item.location_drawing) { location.push(item.location_drawing); }
            where.textContent = location.join(" · ") || "—";
            row.appendChild(where);

            var type = document.createElement("td");
            type.className = "tag-result-type";
            type.textContent = kindLabel(item.kind) + (item.type_code ? " · " + item.type_code : "");
            row.appendChild(type);

            var source = document.createElement("td");
            source.className = "tag-result-source";
            source.textContent = item.confidence || "C";
            row.appendChild(source);

            body.appendChild(row);
        });
    }

    function renderPagination(total) {
        var container = document.getElementById("tag-pagination");
        if (!container) { return; }
        var pages = Math.max(1, Math.ceil(total / PER_PAGE));
        if (pages <= 1) {
            container.classList.add("hidden");
            container.replaceChildren();
            return;
        }
        container.replaceChildren();
        container.classList.remove("hidden");
        var prev = document.createElement("button");
        prev.type = "button";
        prev.className = "btn btn--sm";
        prev.textContent = "‹";
        prev.disabled = state.page <= 1;
        prev.addEventListener("click", function () { performSearch(state.query, state.page - 1); });
        container.appendChild(prev);
        var first = Math.max(1, state.page - 2);
        var last = Math.min(pages, first + 4);
        for (var page = first; page <= last; page += 1) {
            var button = document.createElement("button");
            button.type = "button";
            button.className = "btn btn--sm" + (page === state.page ? " btn--primary" : "");
            button.textContent = String(page);
            button.addEventListener("click", function () {
                performSearch(state.query, Number(this.textContent));
            });
            container.appendChild(button);
        }
        var next = document.createElement("button");
        next.type = "button";
        next.className = "btn btn--sm";
        next.textContent = "›";
        next.disabled = state.page >= pages;
        next.addEventListener("click", function () { performSearch(state.query, state.page + 1); });
        container.appendChild(next);
    }

    function performSearch(query, page) {
        if (!isActive()) { return; }
        query = String(query || "").trim();
        state.query = query;
        state.page = Math.max(1, Number(page) || 1);
        if (controller) { controller.abort(); }
        var requestController = new AbortController();
        controller = requestController;
        showContainer();
        hideDocumentResults();
        hideTagResults();
        setStatus(0);
        var loading = document.getElementById("search-loading");
        if (loading) { loading.classList.remove("hidden"); }

        // Пустой запрос — это весь каталог тегов; поиск по части тега
        // и по типу (например, CC) выполняет API.
        var params = new URLSearchParams();
        params.set("q", query);
        params.set("limit", String(PER_PAGE));
        params.set("offset", String((state.page - 1) * PER_PAGE));
        fetch("/api/tags/search?" + params.toString(), {
            signal: requestController.signal,
            headers: { "Accept": "application/json" }
        })
            .then(function (response) {
                if (!response.ok) { throw new Error("Ошибка поиска тегов"); }
                return response.json();
            })
            .then(function (data) {
                if (controller !== requestController) { return; }
                state.total = Number(data.total || 0);
                renderRows(data.items || []);
                var wrapper = document.getElementById("tag-results-wrapper");
                var noResults = document.getElementById("tag-no-results");
                if (state.total === 0) {
                    if (wrapper) { wrapper.classList.add("hidden"); }
                    if (noResults) { noResults.classList.remove("hidden"); }
                } else {
                    if (wrapper) { wrapper.classList.remove("hidden"); }
                    if (noResults) { noResults.classList.add("hidden"); }
                }
                renderPagination(state.total);
                setStatus(state.total);
            })
            .catch(function (error) {
                if (error && error.name === "AbortError") { return; }
                if (controller !== requestController) { return; }
                var noResults = document.getElementById("tag-no-results");
                if (noResults) {
                    noResults.textContent = "Не удалось получить теги.";
                    noResults.classList.remove("hidden");
                }
            })
            .finally(function () {
                if (controller !== requestController) { return; }
                controller = null;
                var loading = document.getElementById("search-loading");
                if (loading) { loading.classList.add("hidden"); }
            });
    }

    window.TagSearchModule = {
        performSearch: performSearch,
        hide: hide,
        isActive: isActive
    };
})();
