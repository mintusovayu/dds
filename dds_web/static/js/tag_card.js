/**
 * Карточка тега: запрос к /api/tags/{tag} при вводе точного тега.
 *
 * Модуль не вмешивается в поиск: он лишь показывает справочную
 * карточку над результатами. Источник и страница всегда видны.
 */
(function () {
    "use strict";

    var TAG_RE = /^(?:\d{4}-[A-Z]{2,6}-\d{3,4}(?:-[A-Z0-9]{1,4})?|\d{4}[A-Z]{2,6}\d{4}(?:-[A-Z0-9]{1,4})?|[КK]-\d+(?:\.\d+)+[A-ZА-Я]?)$/i;
    var COMPACT_RE = /^(\d{4})([A-Z]{2,6})(\d{3,4})(-[A-Z0-9]{1,4})?$/i;
    var timer = null;
    var controller = null;
    var modalController = null;
    var modalPreviousFocus = null;
    var lastTag = "";

    function canonical(value) {
        var text = String(value || "").replace(/\s+/g, "").toUpperCase();
        var match = COMPACT_RE.exec(text);
        if (match) {
            return match[1] + "-" + match[2] + "-" + match[3] + (match[4] || "");
        }
        return text;
    }

    function isTag(value) {
        return TAG_RE.test(String(value || "").trim());
    }

    function kindLabel(kind) {
        return {
            instrument: "Прибор",
            equipment: "Оборудование",
            building: "Здание / сооружение",
            cable: "Кабель",
            unknown: "Тег"
        }[kind] || "Тег";
    }

    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) { node.className = className; }
        if (text !== undefined && text !== null) { node.textContent = String(text); }
        return node;
    }

    function row(label, value) {
        if (!value) { return null; }
        var line = el("div", "tag-card__row");
        line.appendChild(el("span", "tag-card__label", label));
        line.appendChild(el("span", "tag-card__value", value));
        return line;
    }

    function section(title, rows) {
        var visible = rows.filter(Boolean);
        if (!visible.length) { return null; }
        var block = el("section", "tag-card__section");
        block.appendChild(el("h4", "tag-card__section-title", title));
        visible.forEach(function (item) { block.appendChild(item); });
        return block;
    }

    function sourceName(item) {
        var path = String(item.file_path || "");
        var parts = path.split(/[\\/]/);
        return parts[parts.length - 1] || item.doc_title || item.doc_id || "Документ";
    }

    function openSource(item) {
        if (!item || !item.doc_id) { return; }
        var name = sourceName(item);
        if (window.DDSApp && typeof window.DDSApp.openDocumentTab === "function") {
            window.DDSApp.openDocumentTab(item.doc_id, name, item.page || 0);
        }
    }

    var _tagOpenPrefix = "dds.tag.card.open.";

    function _tagOpen(tag) {
        try {
            return window.localStorage.getItem(_tagOpenPrefix + tag) !== "0";
        } catch (e) {
            return true;
        }
    }

    function _rememberTagOpen(tag, open) {
        try {
            window.localStorage.setItem(_tagOpenPrefix + tag, open ? "1" : "0");
        } catch (e) { /* ignore */ }
    }

    function _collapseIcon() {
        return window.DdsPanelToggle
            ? window.DdsPanelToggle.icon("tag-card__collapse-icon")
            : "";
    }

    function _collapseChevron() {
        return window.DdsPanelToggle
            ? window.DdsPanelToggle.chevron("tag-card__collapse-chev")
            : "";
    }

    function render(data, targetId) {
        var card = document.getElementById(targetId || "tag-card");
        if (!card) { return; }
        card.replaceChildren();
        card.classList.remove("hidden");
        card.setAttribute("data-tag", data.tag);

        var tag = canonical(data.tag || "");
        var isMain = !targetId || targetId === "tag-card";
        var expanded = isMain ? _tagOpen(tag) : true;
        var body = el("div", "tag-card__body");
        body.id = isMain ? "tag-card-body" : "tag-card-modal-body";

        var sourceKeys = {};
        var sourceCount = 0;
        (data.evidence || []).filter(function (item) {
            return item.doc_id && item.value;
        }).forEach(function (item) {
            var key = [item.doc_id, item.page, item.field].join("|");
            if (sourceKeys[key]) { return; }
            sourceKeys[key] = true;
            sourceCount += 1;
        });
        var contextCount = (data.evidence || []).filter(function (item) {
            return item.kind === "context" && item.value;
        }).slice(0, 3).length;
        var relationKeys = {};
        var relationCount = 0;
        (data.relations || []).forEach(function (item) {
            var key = [item.relation_type, item.target_tag].join("|");
            if (relationKeys[key]) { return; }
            relationKeys[key] = true;
            relationCount += 1;
        });

        var header;
        var titleBox = el("span", "tag-card__title-box");
        titleBox.appendChild(el("span", "tag-card__eyebrow", kindLabel(data.kind)));
        titleBox.appendChild(el("span", "tag-card__title", data.tag));
        if (data.alias_of) {
            titleBox.appendChild(el("span", "tag-card__alias", "Локальный тег: " + data.alias_of));
        }
        var badge = el("span", "tag-card__confidence", "источник " + (data.confidence || "C"));
        if (isMain) {
            header = el("button", "tag-card__header");
            header.type = "button";
            header.setAttribute("data-tag-toggle", "1");
            header.setAttribute("aria-controls", body.id);
            header.innerHTML = _collapseIcon();
            header.appendChild(titleBox);
            header.appendChild(badge);
            header.insertAdjacentHTML("beforeend", _collapseChevron());
            var toggleOptions = {
                onTitle: "Свернуть карточку тега",
                offTitle: "Развернуть карточку тега"
            };
            window.DdsPanelToggle.apply(card, header, body, expanded, toggleOptions);
            header.addEventListener("click", function () {
                var next = !card.classList.contains("is-open");
                window.DdsPanelToggle.apply(card, header, body, next, toggleOptions);
                if (summary) summary.hidden = next;
                _rememberTagOpen(tag, next);
            });
        } else {
            header = el("div", "tag-card__header");
            header.appendChild(titleBox);
            header.appendChild(badge);
            card.classList.remove("is-open");
        }
        var summary = null;
        if (isMain) {
            summary = el("div", "tag-card__summary");
            [["Источники", sourceCount], ["Связи", relationCount],
                ["Контекст", contextCount]].forEach(function (item) {
                var summaryItem = el("span", "tag-card__summary-item");
                summaryItem.appendChild(el("span", "", item[0]));
                summaryItem.appendChild(el("span", "tag-card__summary-count", item[1]));
                summary.appendChild(summaryItem);
            });
            summary.hidden = expanded;
        }
        card.appendChild(header);
        if (summary) card.appendChild(summary);
        card.appendChild(body);

        var serviceText = data.service || "";
        if (data.confidence === "C" && serviceText.length > 240) {
            serviceText = serviceText.slice(0, 240) + "…";
        }
        var typeLabel = window.TagTypeLabels
            ? window.TagTypeLabels.label(data.type_code, data.kind, data.instrument_type)
            : (data.instrument_type || data.type_code || "");
        var identity = section("Что это", [
            row("Назначение", serviceText),
            row("Тип", typeLabel),
            row("Код типа", data.type_code),
            row("WBS", data.wbs),
            row("Оборудование", data.equipment)
        ]);
        if (identity) { body.appendChild(identity); }

        var location = section("Где", [
            row("Здание", data.building),
            row("Панель", data.panel),
            row("P&ID", data.pid),
            row("План", data.location_drawing),
            row("Datasheet", data.datasheet),
            row("I/O", data.io_type),
            row("Линия", data.line)
        ]);
        if (location) { body.appendChild(location); }

        var cable = section("Кабель", [
            row("Откуда", data.cable_from),
            row("Куда", data.cable_to),
            row("Марка", data.cable_brand),
            row("Сечение", data.cable_size),
            row("Длина", data.cable_length)
        ]);
        if (cable) { body.appendChild(cable); }

        if (data.manufacturer || data.model) {
            body.appendChild(section("Изготовитель", [
                row("Производитель", data.manufacturer),
                row("Модель", data.model)
            ]));
        }

        var contextItems = (data.evidence || []).filter(function (item) {
            return item.kind === "context" && item.value;
        }).slice(0, 3);
        if (contextItems.length) {
            var contextBlock = el("section", "tag-card__section");
            contextBlock.appendChild(el("h4", "tag-card__section-title", "Контекст"));
            contextItems.forEach(function (item) {
                var line = el("button", "tag-card__context", item.value);
                line.type = "button";
                line.title = "Открыть " + sourceName(item);
                line.addEventListener("click", function () { openSource(item); });
                contextBlock.appendChild(line);
            });
            body.appendChild(contextBlock);
        }

        if (data.relations && data.relations.length) {
            var relBlock = el("section", "tag-card__section");
            relBlock.appendChild(el("h4", "tag-card__section-title", "Связи"));
            var chips = el("div", "tag-card__chips");
            var seenRelations = {};
            data.relations.forEach(function (item) {
                var relationKey = [item.relation_type, item.target_tag].join("|");
                if (seenRelations[relationKey]) { return; }
                seenRelations[relationKey] = true;
                var chip = el("button", "tag-card__chip", item.target_tag);
                chip.type = "button";
                chip.title = item.relation_type + " · " + Math.round((item.confidence || 0) * 100) + "%";
                chip.addEventListener("click", function () {
                    var input = document.getElementById("search-input");
                    var form = document.getElementById("search-form");
                    if (input) { input.value = item.target_tag; }
                    if (form) { form.requestSubmit(); }
                });
                chips.appendChild(chip);
            });
            relBlock.appendChild(chips);
            body.appendChild(relBlock);
        }

        var evidence = (data.evidence || []).filter(function (item) {
            return item.doc_id && item.value;
        });
        if (evidence.length) {
            var sources = el("section", "tag-card__section");
            sources.appendChild(el("h4", "tag-card__section-title", "Источники"));
            var list = el("div", "tag-card__sources");
            var seen = {};
            evidence.slice(0, 10).forEach(function (item) {
                var key = [item.doc_id, item.page, item.field].join("|");
                if (seen[key]) { return; }
                seen[key] = true;
                var button = el("button", "tag-card__source", "");
                button.type = "button";
                var head = el("span", "tag-card__source-head");
                head.appendChild(el("span", "tag-card__source-name", sourceName(item)));
                head.appendChild(el("span", "tag-card__source-page", "стр. " + ((item.page || 0) + 1)));
                button.appendChild(head);
                button.appendChild(el("span", "tag-card__source-value", item.value));
                button.addEventListener("click", function () { openSource(item); });
                list.appendChild(button);
            });
            sources.appendChild(list);
            body.appendChild(sources);
        }

        if (data.source_doc_id) {
            var footer = el("div", "tag-card__footer");
            var open = el("button", "btn btn--ghost btn--sm", "Открыть основной документ");
            open.type = "button";
            open.addEventListener("click", function () {
                openSource({
                    doc_id: data.source_doc_id,
                    page: data.source_page,
                    file_path: data.source_path,
                    doc_title: data.source_title
                });
            });
            footer.appendChild(open);
            body.appendChild(footer);
        }
    }

    function hide() {
        var card = document.getElementById("tag-card");
        if (card) {
            card.classList.add("hidden");
            card.classList.remove("is-open");
            card.replaceChildren();
        }
    }

    function load(value) {
        var tag = canonical(value);
        if (!tag || !isTag(value)) {
            lastTag = "";
            hide();
            return;
        }
        if (tag === lastTag) { return; }
        lastTag = tag;
        if (controller) { controller.abort(); }
        controller = new AbortController();
        window.DdsApi.getJson("/api/tags/" + encodeURIComponent(tag), {
            signal: controller.signal,
        }).then(function (data) {
            if (canonical(value) === lastTag) { render(data); }
        }).catch(function (error) {
            if (error && error.name === "AbortError") { return; }
            hide();
        });
    }

    function schedule(value) {
        if (timer) { clearTimeout(timer); }
        timer = setTimeout(function () { load(value); }, 260);
    }

    var SNIPPET_TAG_RE = /\b(?:\d{4}-[A-Z]{2,6}-\d{3,4}(?:-[A-Z0-9]{1,4})?|\d{4}[A-Z]{2,6}\d{4}(?:-[A-Z0-9]{1,4})?|[КK]-\d+(?:\.\d+)+[A-ZА-Я]?)\b/gi;

    function showTagFromSnippet(tag) {
        var input = document.getElementById("search-input");
        var form = document.getElementById("search-form");
        var card = document.getElementById("tag-card");
        if (input) { input.value = tag; }
        if (form) { form.requestSubmit(); }
        if (card && card.scrollIntoView) {
            card.scrollIntoView({ behavior: "smooth", block: "start" });
        }
    }

    function decorateSnippet(snippet) {
        if (!snippet || snippet.dataset.tagsDecorated === "true") { return; }
        var walker = document.createTreeWalker(snippet, NodeFilter.SHOW_TEXT);
        var nodes = [];
        var node;
        while ((node = walker.nextNode())) {
            SNIPPET_TAG_RE.lastIndex = 0;
            if (node.nodeValue && node.nodeValue.search(SNIPPET_TAG_RE) !== -1) {
                nodes.push(node);
            }
        }
        nodes.forEach(function (textNode) {
            var text = textNode.nodeValue || "";
            var fragment = document.createDocumentFragment();
            var last = 0;
            SNIPPET_TAG_RE.lastIndex = 0;
            var match;
            while ((match = SNIPPET_TAG_RE.exec(text)) !== null) {
                if (match.index > last) {
                    fragment.appendChild(document.createTextNode(text.slice(last, match.index)));
                }
                var tag = match[0];
                var button = el("button", "snippet-tag", tag);
                button.type = "button";
                button.title = "Открыть карточку тега " + tag;
                button.addEventListener("click", function (event) {
                    event.preventDefault();
                    event.stopPropagation();
                    showTagFromSnippet(tag);
                });
                fragment.appendChild(button);
                last = match.index + match[0].length;
            }
            if (last < text.length) {
                fragment.appendChild(document.createTextNode(text.slice(last)));
            }
            if (textNode.parentNode) {
                textNode.parentNode.replaceChild(fragment, textNode);
            }
        });
        snippet.dataset.tagsDecorated = "true";
    }

    function decorateResults() {
        var root = document.getElementById("search-results-body");
        if (!root) { return; }
        root.querySelectorAll(".snippet").forEach(decorateSnippet);
    }

    function observeResults() {
        var root = document.getElementById("search-results-body");
        if (!root || typeof MutationObserver === "undefined") { return; }
        var pending = null;
        var observer = new MutationObserver(function () {
            if (pending) { clearTimeout(pending); }
            pending = setTimeout(decorateResults, 60);
        });
        observer.observe(root, { childList: true, subtree: true });
    }

    function hideModal() {
        var modal = document.getElementById("tag-card-modal");
        var content = document.getElementById("tag-card-modal-content");
        if (modal) { modal.classList.add("hidden"); }
        if (content) { content.replaceChildren(); content.className = ""; }
        if (modalPreviousFocus && document.contains(modalPreviousFocus)) {
            try { modalPreviousFocus.focus(); } catch (_error) { /* ignore */ }
        }
        modalPreviousFocus = null;
    }

    function showModal(tag) {
        var modal = document.getElementById("tag-card-modal");
        var content = document.getElementById("tag-card-modal-content");
        if (!modal || !content) {
            load(tag);
            return;
        }
        var value = canonical(tag);
        if (!value) { return; }
        var suggestions = document.getElementById("search-suggestions");
        if (suggestions) { suggestions.hidden = true; }
        modalPreviousFocus = document.activeElement;
        if (modalController) { modalController.abort(); }
        modalController = new AbortController();
        content.replaceChildren();
        content.className = "";
        modal.classList.remove("hidden");
        window.DdsApi.getJson("/api/tags/" + encodeURIComponent(value), {
            signal: modalController.signal,
        }).then(function (data) {
            render(data, "tag-card-modal-content");
            var closeButton = modal.querySelector(".tag-card-modal__close");
            if (closeButton) { closeButton.focus(); }
        }).catch(function (error) {
            if (error && error.name === "AbortError") { return; }
            content.textContent = "Тег не найден.";
        });
    }

    function bindModal() {
        var modal = document.getElementById("tag-card-modal");
        if (!modal || modal.dataset.bound === "true") { return; }
        modal.dataset.bound = "true";
        modal.querySelectorAll("[data-tag-modal-close]").forEach(function (node) {
            node.addEventListener("click", function () { hideModal(); });
        });
        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && !modal.classList.contains("hidden")) {
                hideModal();
            }
        });
    }

    function init() {
        var input = document.getElementById("search-input");
        var form = document.getElementById("search-form");
        if (!input || !form) { return; }
        input.addEventListener("input", function () { schedule(input.value); });
        form.addEventListener("submit", function () { load(input.value); });
        bindModal();
        observeResults();
        decorateResults();
        if (isTag(input.value)) { load(input.value); }
    }

    window.TagCardModule = {
        show: function (tag) {
            var input = document.getElementById("search-input");
            if (input) { input.value = tag; }
            load(tag);
        },
        showModal: showModal,
        hideModal: hideModal
    };

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
