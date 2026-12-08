/**
 * Document right rail: independent accordion sections for set, tags
 * and DWG layers.
 */
(function () {
    "use strict";

    function escapeHtml(value) {
        return String(value === null || value === undefined ? "" : value)
            .replace(/&/g, "&amp;").replace(/</g, "&lt;")
            .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }

    function icon(name, extraClass) {
        var paths = {
            set: '<path d="M4 6h16M7 12h10M10 18h4"/>',
            tag: '<path d="M4 5h10l6 7-6 7H4z"/><circle cx="8" cy="12" r="1"/>',
            layers: '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 12l9 5 9-5M3 16l9 5 9-5"/>',
            chevron: '<path d="M9 18l6-6-6-6"/>',
            eye: '<path d="M2 12s4-6 10-6 10 6 10 6-4 6-10 6S2 12 2 12z"/><circle cx="12" cy="12" r="2.5"/>',
            eyeOff: '<path d="M3 3l18 18M10.6 6.2A10.8 10.8 0 0 1 12 6c6 0 10 6 10 6a17 17 0 0 1-3.3 3.8M6.1 6.1C3.4 8 2 12 2 12s4 6 10 6c1.4 0 2.7-.3 3.9-.8"/>',
            target: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="2.5"/>',
            archive: '<path d="M4 5h16v14H4z"/><path d="M9 5v5h6V5"/><path d="M10 14h4"/>',
        };
        return '<svg viewBox="0 0 24 24" class="icon icon--sm' +
            (extraClass ? " " + extraClass : "") + '" aria-hidden="true">' +
            (paths[name] || "") + "</svg>";
    }

    function layersIcon() {
        return '<svg viewBox="0 0 24 24" class="icon icon--sm ' +
            'doc-rail__lead-icon doc-rail__lead-icon--layers" aria-hidden="true">' +
            '<path class="doc-rail__layers-sheet doc-rail__layers-sheet--top" ' +
            'd="M12 3l9 5-9 5-9-5z"/>' +
            '<path class="doc-rail__layers-sheet doc-rail__layers-sheet--mid" ' +
            'd="M3 12l9 5 9-5"/>' +
            '<path class="doc-rail__layers-sheet doc-rail__layers-sheet--bottom" ' +
            'd="M3 16l9 5 9-5"/>' +
            "</svg>";
    }

    function stateKey(docId, section) {
        return "dds.doc.rail." + docId + "." + section;
    }

    function isOpen(docId, section, fallback) {
        try {
            var value = window.localStorage.getItem(stateKey(docId, section));
            return value === null ? fallback : value === "1";
        } catch (e) {
            return fallback;
        }
    }

    function remember(docId, section, open) {
        try {
            window.localStorage.setItem(stateKey(docId, section), open ? "1" : "0");
        } catch (e) { /* ignore */ }
    }

    function sectionHeader(section, title, count, iconName, open) {
        return '<button type="button" class="doc-rail__head" ' +
            'aria-expanded="' + (open ? "true" : "false") + '">' +
            (section === "layers"
                ? layersIcon()
                : icon(iconName, section === "set"
                    ? "doc-rail__lead-icon doc-rail__lead-icon--set"
                    : "doc-rail__lead-icon")) +
            '<span>' + escapeHtml(title) + "</span>" +
            (count !== null ? '<span class="doc-rail__count">' + count + "</span>" : "") +
            '<span class="doc-rail__chev">' + icon("chevron") + "</span></button>";
    }

    function layerRow(layer) {
        var active = layer.solo ? " is-solo" : "";
        var visible = layer.visible !== false;
        return '<div class="doc-rail__layer' + active + '" data-layer="' +
            escapeHtml(layer.name) + '">' +
            '<button type="button" class="doc-rail__layer-solo' + (layer.solo ? " is-on" : "") +
            '" data-layer-solo="1" aria-pressed="' + (layer.solo ? "true" : "false") +
            '" title="' + (layer.solo ? "Показать все слои" : "Только этот слой") + '">' +
            icon(layer.solo ? "layers" : "target") + "</button>" +
            '<button type="button" class="doc-rail__layer-eye' + (visible ? " is-on" : "") +
            '" data-layer-visible="1" aria-pressed="' + (visible ? "true" : "false") +
            '" title="' + (visible ? "Скрыть слой" : "Показать слой") + '">' +
            icon(visible ? "eye" : "eyeOff") + "</button>" +
            '<span class="doc-rail__layer-color" style="background:' +
            escapeHtml(layer.color || "var(--fg-secondary)") + '"></span>' +
            '<span class="doc-rail__layer-name">' + escapeHtml(layer.name) + "</span>" +
            '<span class="doc-rail__layer-count">' + (layer.count || 0) + "</span></div>";
    }

    function layersBody(layers, status) {
        if (status === "loading" || status === "idle") {
            return '<div class="doc-rail__layers-state"><span class="doc-rail__skeleton"></span>' +
                '<span class="doc-rail__skeleton doc-rail__skeleton--short"></span>' +
                '<span class="doc-rail__hint">Загружаем имена слоёв…</span></div>';
        }
        if (status === "unavailable") {
            return '<div class="doc-rail__hint">Для документа нет DWG.</div>';
        }
        if (status === "error") {
            return '<div class="doc-rail__hint doc-rail__hint--error">Не удалось загрузить слои.</div>';
        }
        if (!layers || !layers.length) {
            return '<div class="doc-rail__hint">Слои не найдены.</div>';
        }
        return '<div class="doc-rail__layer-tools">' +
            '<button type="button" class="doc-rail__all" data-all-layers="1" ' +
            'title="Показать все слои" aria-label="Показать все слои">' +
            icon("eye") + '</button>' +
            '<span class="doc-rail__hint">DWG</span></div>' +
            layers.map(layerRow).join("");
    }

    function render(panel, opts) {
        if (!panel) return;
        var docId = opts.docId;
        // A freshly opened document card starts with every rail section
        // collapsed; the user expands only what is needed.
        var setOpen = isOpen(docId, "set", false);
        var tagsOpen = isOpen(docId, "tags", false);
        var layersOpen = isOpen(docId, "layers", false);
        var editableOpen = isOpen(docId, "editable", false);
        var tags = opts.tags || [];
        var html = '<div class="doc-rail" data-doc-id="' + escapeHtml(docId) + '">' +
            '<section class="doc-rail__section' + (setOpen ? " is-open" : "") +
            '" data-rail-section="set">' +
            sectionHeader("set", "Комплект документов",
                opts.setCount === undefined ? null : opts.setCount, "set", setOpen) +
            '<div class="doc-rail__body">' + (opts.setHtml || "") + "</div></section>" +
            (tags.length ?
                '<section class="doc-rail__section' + (tagsOpen ? " is-open" : "") +
                '" data-rail-section="tags">' +
                sectionHeader("tags", "Связанные теги", tags.length, "tag", tagsOpen) +
                '<div class="doc-rail__body"><div class="doc-rail__tags">' +
                tags.map(function (tag) {
                    return '<button type="button" class="doc-rail__tag" data-related-tag="' +
                        escapeHtml(tag) + '">' + escapeHtml(tag) + "</button>";
                }).join("") + "</div></div></section>" : "") +
            '<section class="doc-rail__section' + (layersOpen ? " is-open" : "") +
            '" data-rail-section="layers">' +
            sectionHeader("layers", "Слои",
                opts.layerCount === undefined
                    ? (opts.layers ? opts.layers.length : 0)
                    : opts.layerCount, "layers", layersOpen) +
            '<div class="doc-rail__body" data-layers-body="1">' +
            layersBody(opts.layers || [], opts.layersStatus || "idle") +
            "</div></section>" +
            '<section class="doc-rail__section' + (editableOpen ? " is-open" : "") +
            '" data-rail-section="editable">' +
            sectionHeader("editable", "Редактируемый формат", 0, "archive", editableOpen) +
            '<div class="doc-rail__body" data-editable-body="1">' +
            '<div class="doc-rail__hint">Загрузка редактируемых копий…</div></div></section>' +
            "</div>";
        panel.innerHTML = html;
        panel.dataset.setKey = opts.setKey || "";
        _bind(panel, docId);
        if (window.DdsEditableFormat) {
            window.DdsEditableFormat.load(docId);
        }
    }

    function _bind(panel, docId) {
        panel.querySelectorAll(".doc-rail__head").forEach(function (head) {
            if (head.dataset.railBound === "true") return;
            head.dataset.railBound = "true";
            head.addEventListener("click", function () {
                var section = head.closest("[data-rail-section]");
                var open = !section.classList.contains("is-open");
                section.classList.toggle("is-open", open);
                head.setAttribute("aria-expanded", open ? "true" : "false");
                remember(docId, section.dataset.railSection, open);
            });
        });
        panel.querySelectorAll("[data-layer-visible]").forEach(function (button) {
            button.addEventListener("click", function (event) {
                event.stopPropagation();
                var row = button.closest("[data-layer]");
                document.dispatchEvent(new CustomEvent("dds:dwg-layer-visible", {
                    detail: { docId: docId, name: row.dataset.layer }
                }));
            });
        });
        panel.querySelectorAll("[data-layer-solo]").forEach(function (button) {
            button.addEventListener("click", function (event) {
                event.stopPropagation();
                var row = button.closest("[data-layer]");
                document.dispatchEvent(new CustomEvent("dds:dwg-layer-solo", {
                    detail: { docId: docId, name: row.dataset.layer }
                }));
            });
        });
        panel.querySelectorAll(".doc-rail__layer").forEach(function (row) {
            row.addEventListener("pointerdown", function () {
                document.dispatchEvent(new CustomEvent("dds:dwg-layer-focus", {
                    detail: { docId: docId, name: row.dataset.layer }
                }));
            });
        });
        panel.querySelectorAll(".doc-rail__tag").forEach(function (button) {
            if (button.dataset.railBound === "true") return;
            button.dataset.railBound = "true";
            button.addEventListener("click", function (event) {
                event.stopPropagation();
                if (window.TagCardModule && typeof window.TagCardModule.showModal === "function") {
                    window.TagCardModule.showModal(button.dataset.relatedTag);
                }
            });
        });
        var all = panel.querySelector("[data-all-layers]");
        if (all) all.addEventListener("click", function () {
            document.dispatchEvent(new CustomEvent("dds:dwg-all-layers", {
                detail: { docId: docId }
            }));
        });

    }

    function updateLayers(docId, layers, status) {
        var panel = document.querySelector('.doc-rail[data-doc-id="' + CSS.escape(docId) + '"]');
        if (!panel) return;
        var body = panel.querySelector("[data-layers-body]");
        if (!body) return;
        var active = document.activeElement;
        var activeRow = active && active.closest ? active.closest("[data-layer]") : null;
        var activeLayer = activeRow ? activeRow.dataset.layer : "";
        var activeAction = activeRow && active.closest
            ? active.getAttribute("data-layer-visible") !== null
                ? "visible" : (active.getAttribute("data-layer-solo") !== null ? "solo" : "")
            : "";
        body.innerHTML = layersBody(layers || [], status || "ready");
        if (activeLayer && activeAction) {
            var restored = body.querySelector(
                '[data-layer="' + CSS.escape(activeLayer) + '"] [data-layer-' + activeAction + ']'
            );
            if (restored && restored.focus) restored.focus();
        }
        var section = panel.querySelector('[data-rail-section="layers"]');
        var count = panel.querySelector('[data-rail-section="layers"] .doc-rail__count');
        if (count) count.textContent = layers ? layers.length : "0";
        _bind(panel, docId);
    }

    function updateArchive(docId, payload) {
        var panel = document.querySelector('.doc-rail[data-doc-id="' + CSS.escape(docId) + '"]');
        if (!panel) return;
        var body = panel.querySelector("[data-archive-body]");
        if (!body) return;
        var entries = (payload && payload.entries) || [];
        var count = panel.querySelector('[data-rail-section="archive"] .doc-rail__count');
        if (count) count.textContent = String(entries.length);
        if (!entries.length) {
            body.innerHTML = '<div class="doc-rail__hint">Архив пуст или недоступен.</div>';
            return;
        }
        body.innerHTML = entries.map(function (entry) {
            var name = String(entry.path || "");
            var kind = entry.kind === "dwg" ? "DWG" : (entry.kind === "pdf" ? "PDF" : "");
            return '<div class="doc-rail__archive-row' + (entry.kind === "dwg" ? " is-dwg" : "") +
                '"><span class="doc-rail__archive-name">' + escapeHtml(name) +
                '</span><span class="doc-rail__hint">' + kind + '</span></div>';
        }).join("");
    }

    function clearState(docId) {
        ["set", "tags", "layers", "editable"].forEach(function (section) {
            try { window.localStorage.removeItem(stateKey(docId, section)); } catch (e) { /* ignore */ }
        });
    }

    window.DdsDocumentRail = {
        render: render,
        updateLayers: updateLayers,
        updateArchive: updateArchive,
        clearState: clearState
    };
}());
