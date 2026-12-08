/**
 * Editable-format tree in the document rail.
 *
 * Single source of truth for the selected native/editable file and the
 * format shown by the Native mode button. Archives are lazy folder nodes.
 */
(function () {
    "use strict";

    var ARCHIVE_RE = /\.(?:zip|7z|rar)$/i;
    var OFFICE_RE = /\.(?:docx|xlsx|xlsm|xls)$/i;
    var SUPPORTED_FILE_RE = /\.(?:dwg|docx|xlsx|xlsm|xls|pdf)$/i;
    var states = Object.create(null);

    function state(docId) {
        if (!states[docId]) {
            states[docId] = {
                files: [],
                selected: null,
                archives: Object.create(null),
                loaded: false,
                loading: false,
                signal: null
            };
        }
        return states[docId];
    }

    function escapeHtml(value) {
        return String(value === null || value === undefined ? "" : value)
            .replace(/&/g, "&amp;").replace(/</g, "&lt;")
            .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }

    function extension(file) {
        var value = String((file && (file.extension || file.file_name || file.file_path)) || "");
        var match = value.match(/(\.[A-Za-z0-9]+)$/);
        return match ? match[1].toLowerCase() : "";
    }

    function fileLabel(file) {
        var ext = extension(file).replace(/^\./, "").toUpperCase();
        return ext || "NO";
    }

    function labelFor(selected) {
        if (!selected) return "NO";
        if (selected.kind === "entry") {
            var ext = String(selected.entry.path || "").match(/\.([A-Za-z0-9]+)$/);
            return ext && /^(docx|xlsx|xlsm|xls)$/i.test(ext[1]) ? ext[1].toUpperCase() : "NO";
        }
        return SUPPORTED_FILE_RE.test(extension(selected.file)) ? fileLabel(selected.file) : "NO";
    }

    function selectedForFile(file) {
        return { kind: "file", file: file };
    }

    function fileIcon(file) {
        var ext = extension(file);
        if (ARCHIVE_RE.test(ext)) return archiveIcon(ext);
        return '<svg viewBox="0 0 24 24" class="icon icon--sm editable-tree__icon" aria-hidden="true">' +
            '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v5h5"/>' +
            '<path d="M9 13h6M9 17h4"/></svg>';
    }

    function archiveIcon(ext) {
        var kind = ext.replace(".", "").toUpperCase();
        var extra = kind === "7Z" ? '<path d="M8 15l8-6"/>' : (kind === "RAR" ? '<path d="M8 12h8"/>' : '<path d="M12 7v10M10 9h4M10 13h4"/>');
        return '<svg viewBox="0 0 24 24" class="icon icon--sm editable-tree__icon" aria-hidden="true">' +
            '<path d="M5 4h14v16H5z"/><path d="M9 4v4h6V4"/>' + extra + '</svg>';
    }

    function chevron() {
        return '<svg viewBox="0 0 24 24" class="icon icon--sm editable-tree__chev" aria-hidden="true">' +
            '<path d="M9 6l6 6-6 6"/></svg>';
    }

    function displayName(value) {
        return String(value === null || value === undefined ? "" : value)
            .replace(/\.[^./\\]+$/, "");
    }

    function formatBadge(text) {
        return '<span class="editable-tree__badge">' + escapeHtml(text) + "</span>";
    }

    function rowHtml(docId, selected, key) {
        var file = selected.kind === "entry" ? null : selected.file;
        var name = file
            ? (file.file_name || file.file_path || "Файл")
            : selected.entry.path;
        var label = labelFor(selected);
        var active = state(docId).selected && sameSelection(state(docId).selected, selected);
        var visible = displayName(name);
        return '<button type="button" role="treeitem" class="editable-tree__row' +
            (active ? " is-active" : "") + '" aria-selected="' + (active ? "true" : "false") +
            '" data-editable-key="' + escapeHtml(key) + '" title="' + escapeHtml(name) + '">' +
            '<span class="editable-tree__lead">' + (file ? fileIcon(file) : fileIcon({extension: ".docx"})) + "</span>" +
            '<span class="editable-tree__name">' + escapeHtml(visible) + "</span>" +
            formatBadge(label) + "</button>";
    }

    function sameSelection(a, b) {
        if (!a || !b || a.kind !== b.kind) return false;
        if (a.kind === "file") return a.file.id === b.file.id;
        return a.archive.id === b.archive.id && a.entry.path === b.entry.path;
    }

    function keyFor(selected) {
        if (!selected) return "";
        if (selected.kind === "file") return "file:" + selected.file.id;
        return "entry:" + selected.archive.id + ":" + selected.entry.path;
    }

    function archiveHtml(docId, file) {
        var st = state(docId);
        var key = String(file.id);
        var info = st.archives[key] || (st.archives[key] = {
            open: false, status: "idle", entries: [], error: ""
        });
        var ext = extension(file).replace(".", "").toUpperCase();
        var open = info.open;
        var body = "";
        if (open) {
            if (info.status === "loading") {
                body = '<div class="editable-tree__hint">Загрузка архива…</div>';
            } else if (info.status === "error") {
                body = '<div class="editable-tree__hint is-error">' +
                    escapeHtml(info.error || "Не удалось открыть архив") + "</div>";
            } else if (!info.entries.length) {
                body = '<div class="editable-tree__hint">Архив пуст.</div>';
            } else {
                body = info.entries.map(function (entry) {
                    var selected = { kind: "entry", archive: file, entry: entry };
                    return rowHtml(docId, selected,
                        "entry:" + file.id + ":" + entry.path);
                }).join("");
            }
        }
        return '<div class="editable-tree__folder' + (open ? " is-open" : "") +
            '" data-editable-archive="' + escapeHtml(key) + '">' +
            '<button type="button" class="editable-tree__row editable-tree__folder-head" ' +
            'aria-expanded="' + (open ? "true" : "false") + '" data-archive-toggle="' +
            escapeHtml(key) + '">' +
            '<span class="editable-tree__lead">' + chevron() + '</span>' +
            '<span class="editable-tree__lead">' + archiveIcon("." + ext.toLowerCase()) + "</span>" +
            '<span class="editable-tree__name">' + escapeHtml(displayName(file.file_name || file.file_path)) + "</span>" +
            formatBadge(ext || "ZIP") + "</button>" +
            '<div class="editable-tree__children"' + (open ? "" : " hidden") + ">" + body + "</div></div>";
    }

    function render(docId) {
        var panel = document.querySelector('[data-panel-id="doc-' + CSS.escape(docId) + '"]');
        if (!panel) return;
        var body = panel.querySelector("[data-editable-body]");
        if (!body) return;
        var st = state(docId);
        var files = st.files || [];
        var count = panel.querySelector('[data-rail-section="editable"] .doc-rail__count');
        if (count) count.textContent = String(files.length);
        if (st.loading && !st.loaded) {
            body.innerHTML = '<div class="doc-rail__hint">Загрузка редактируемых копий…</div>';
            return;
        }
        if (!files.length) {
            body.innerHTML = '<div class="doc-rail__hint">Нет редактируемых копий.</div>';
            return;
        }
        body.innerHTML = '<div class="editable-tree" role="tree" aria-label="Редактируемый формат">' +
            files.map(function (file) {
                if (ARCHIVE_RE.test(extension(file))) return archiveHtml(docId, file);
                var selected = selectedForFile(file);
                return rowHtml(docId, selected, keyFor(selected));
            }).join("") + "</div>";
        bind(docId, panel);
        updateButton(docId);
    }

    function bind(docId, panel) {
        panel.querySelectorAll("[data-archive-toggle]").forEach(function (button) {
            if (button.dataset.editableBound === "true") return;
            button.dataset.editableBound = "true";
            button.addEventListener("click", function (event) {
                event.stopPropagation();
                toggleArchive(docId, Number(button.dataset.archiveToggle));
            });
        });
        panel.querySelectorAll("[data-editable-key]").forEach(function (button) {
            if (button.dataset.editableBound === "true") return;
            button.dataset.editableBound = "true";
            button.addEventListener("click", function (event) {
                event.stopPropagation();
                selectByKey(docId, button.dataset.editableKey);
            });
        });
    }

    function currentArchiveEntries(docId, archiveId) {
        var st = state(docId);
        var info = st.archives[String(archiveId)];
        return info ? info.entries : [];
    }

    function selectByKey(docId, key) {
        var st = state(docId);
        if (key.indexOf("file:") === 0) {
            var id = Number(key.slice(5));
            var file = st.files.find(function (item) { return Number(item.id) === id; });
            if (file) select(docId, selectedForFile(file));
            return;
        }
        var parts = key.split(":");
        if (parts.length < 3 || parts[0] !== "entry") return;
        var archiveId = Number(parts[1]);
        var archive = st.files.find(function (item) { return Number(item.id) === archiveId; });
        var entry = currentArchiveEntries(docId, archiveId).find(function (item) {
            return item.path === parts.slice(2).join(":");
        });
        if (archive && entry) select(docId, { kind: "entry", archive: archive, entry: entry });
    }

    function select(docId, selected) {
        var st = state(docId);
        st.selected = selected;
        render(docId);
        document.dispatchEvent(new CustomEvent("dds:editable-select", {
            detail: { docId: docId, selected: selected, format: labelFor(selected) }
        }));
        if (window.DdsWorkspace && window.DdsWorkspace.refreshForSelection) {
            window.DdsWorkspace.refreshForSelection(docId);
        }
    }

    function toggleArchive(docId, archiveId) {
        var st = state(docId);
        var info = st.archives[String(archiveId)] || (st.archives[String(archiveId)] = {
            open: false, status: "idle", entries: [], error: ""
        });
        info.open = !info.open;
        if (!info.open) { render(docId); return; }
        if (info.status === "ready") { render(docId); return; }
        info.status = "loading";
        render(docId);
        fetch("/api/documents/" + encodeURIComponent(docId) + "/editable/archives/" +
            encodeURIComponent(archiveId) + "/entries",
        { credentials: "same-origin", signal: st.signal })
            .then(function (response) {
                if (!response.ok) throw new Error("Архив недоступен");
                return response.json();
            })
            .then(function (payload) {
                info.entries = (payload && payload.entries) || [];
                info.status = "ready";
                render(docId);
            })
            .catch(function (error) {
                if (error && error.name === "AbortError") return;
                info.status = "error";
                info.error = (error && error.message) || "Не удалось открыть архив";
                render(docId);
            });
    }

    function updateButton(docId) {
        var panel = document.querySelector('[data-panel-id="doc-' + CSS.escape(docId) + '"]');
        if (!panel) return;
        var button = panel.querySelector('[data-view-mode="native"]');
        if (!button) return;
        var label = labelFor(state(docId).selected);
        button.hidden = false;
        button.disabled = label === "NO";
        button.textContent = label;
        button.setAttribute("aria-label", label === "NO"
            ? "Редактируемый формат не поддерживается"
            : "Открыть редактируемый формат " + label);
        button.title = label === "NO"
            ? "Формат не поддерживается"
            : "Открыть редактируемый формат " + label;
        button.dataset.editableFormat = label;
    }

    function chooseDefault(docId) {
        var st = state(docId);
        var files = st.files || [];
        var primary = files.find(function (file) {
            return file.is_primary && SUPPORTED_FILE_RE.test(extension(file));
        });
        var first = files.find(function (file) {
            return SUPPORTED_FILE_RE.test(extension(file));
        });
        st.selected = primary ? selectedForFile(primary) : (first ? selectedForFile(first) : null);
    }

    function load(docId, signal) {
        var st = state(docId);
        if (st.loaded) {
            render(docId);
            updateButton(docId);
            return Promise.resolve(st.files);
        }
        if (st.loading) return Promise.resolve(st.files);
        st.loading = true;
        st.signal = signal || null;
        render(docId);
        return fetch("/api/documents/" + encodeURIComponent(docId) + "/editable/files",
            { credentials: "same-origin", signal: signal })
            .then(function (response) { return response.ok ? response.json() : {files: []}; })
            .then(function (payload) {
                st.files = (payload && payload.files) || [];
                st.loaded = true;
                st.loading = false;
                chooseDefault(docId);
                render(docId);
                updateButton(docId);
                var selectedKey = keyFor(st.selected);
                if (selectedKey && selectedKey !== st.lastNotified) {
                    st.lastNotified = selectedKey;
                    document.dispatchEvent(new CustomEvent("dds:editable-select", {
                        detail: {
                            docId: docId,
                            selected: st.selected,
                            format: labelFor(st.selected)
                        }
                    }));
                    if (window.DdsWorkspace && window.DdsWorkspace.refreshForSelection) {
                        window.DdsWorkspace.refreshForSelection(docId);
                    }
                }
                return st.files;
            })
            .catch(function (error) {
                st.loading = false;
                st.loaded = true;
                st.files = [];
                render(docId);
                updateButton(docId);
                if (error && error.name === "AbortError") return [];
                return [];
            });
    }

    function getSelected(docId) {
        return state(docId).selected;
    }

    function getSourceQuery(docId) {
        var selected = state(docId).selected;
        if (!selected || selected.kind !== "file") return "";
        return "file_id=" + encodeURIComponent(selected.file.id);
    }

    function getFormat(docId) {
        return labelFor(state(docId).selected);
    }

    function clear(docId) {
        if (states[docId] && states[docId].signal) {
            try { states[docId].signal.abort(); } catch (e) { /* ignore */ }
        }
        delete states[docId];
    }

    window.DdsEditableFormat = {
        load: load,
        render: render,
        getSelected: getSelected,
        getSourceQuery: getSourceQuery,
        getFormat: getFormat,
        updateButton: updateButton,
        clear: clear
    };
}());
