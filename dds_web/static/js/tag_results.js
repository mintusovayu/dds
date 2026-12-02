/**
 * Режим «Только теги»: вместо документов показывает каталог тегов.
 *
 * Клик по тегу открывает карточку тега, а не документ.
 */
(function () {
    "use strict";

    var controller = null;
    var state = { query: "", page: 1, total: 0, loaded: false };

    function pageSize() {
        if (window.DDSResultsLayout && typeof window.DDSResultsLayout.pageSize === "function") {
            return window.DDSResultsLayout.pageSize();
        }
        return 16;
    }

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

            var typeLabel = window.TagTypeLabels
                ? window.TagTypeLabels.label(
                    item.type_code, item.kind, item.instrument_type
                )
                : (item.instrument_type || item.type_code || "—");
            var what = document.createElement("td");
            what.className = "tag-result-what";
            var primary;
            var secondary = "";
            if (item.confidence === "C") {
                primary = item.source_title
                    ? shortContext(item.source_title)
                    : typeLabel;
            } else {
                primary = item.service || typeLabel;
                secondary = item.service && typeLabel ? typeLabel : "";
            }
            what.title = item.service || typeLabel;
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
            type.title = kindLabel(item.kind) + (item.type_code ? " · " + item.type_code : "");
            type.textContent = typeLabel;
            if (item.type_code && item.type_code !== typeLabel) {
                var typeCode = document.createElement("span");
                typeCode.className = "tag-type-code";
                typeCode.textContent = item.type_code;
                type.appendChild(typeCode);
            }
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
        var perPage = pageSize();
        var pages = Math.max(1, Math.ceil(total / perPage));
        var override = window.DDSResultsLayout &&
            typeof window.DDSResultsLayout.pageSizeOverride === "function"
            ? window.DDSResultsLayout.pageSizeOverride()
            : null;
        if (pages <= 1 && !override) {
            container.innerHTML = "";
            container.classList.add("hidden");
            return;
        }
        container.classList.remove("hidden");
        var html = "";
        if (state.page > 1) {
            html += '<a href="#" data-tag-page="' + (state.page - 1) + '">← Пред.</a>';
        }
        var items = window.DDSResultsLayout
            ? window.DDSResultsLayout.pageItems(state.page, pages)
            : [];
        for (var i = 0; i < items.length; i += 1) {
            var p = items[i];
            if (p === "…") {
                html += "<span>…</span>";
            } else if (p === state.page) {
                html += '<span class="current">' + p + "</span>";
            } else {
                html += '<a href="#" data-tag-page="' + p + '">' + p + "</a>";
            }
        }
        if (state.page < pages) {
            html += '<a href="#" data-tag-page="' + (state.page + 1) + '">След. →</a>';
        }
        if (window.DDSResultsLayout &&
            typeof window.DDSResultsLayout.pageSizeControlMarkup === "function") {
            html += window.DDSResultsLayout.pageSizeControlMarkup("tag-page-size");
        }
        container.innerHTML = html;
        if (window.DDSResultsLayout &&
            typeof window.DDSResultsLayout.bindPageSizeInput === "function") {
            window.DDSResultsLayout.bindPageSizeInput("tag-page-size");
        }
        var links = container.querySelectorAll("[data-tag-page]");
        for (var i = 0; i < links.length; i += 1) {
            links[i].addEventListener("click", function (event) {
                event.preventDefault();
                performSearch(state.query, Number(this.dataset.tagPage));
            });
        }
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
        var perPage = pageSize();
        state.loaded = true;
        var params = new URLSearchParams();
        params.set("q", query);
        params.set("limit", String(perPage));
        params.set("offset", String((state.page - 1) * perPage));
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

    var resizeTimer = null;
    window.addEventListener("resize", function () {
        window.clearTimeout(resizeTimer);
        resizeTimer = window.setTimeout(function () {
            if (!state.loaded || !isActive()) { return; }
            performSearch(state.query, 1);
        }, 180);
    });

    window.TagSearchModule = {
        performSearch: performSearch,
        hide: hide,
        isActive: isActive
    };
})();
