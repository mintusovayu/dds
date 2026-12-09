/**
 * Native Office preview renderer: DOCX HTML and XLSX/XLS sheet tables.
 */
(function () {
    "use strict";

    var controllers = Object.create(null);

    function message(container, text) {
        container.innerHTML = "";
        var hint = document.createElement("p");
        hint.className = "native-preview__hint";
        hint.textContent = text;
        container.appendChild(hint);
    }

    function showFallback(container, docId, selected, text) {
        message(container, text || "Предпросмотр недоступен.");
        var url = "";
        if (selected && selected.kind === "entry") {
            url = "/api/documents/" + encodeURIComponent(docId) +
                "/editable/archives/" + encodeURIComponent(selected.archive.id) +
                "/entries/download?path=" + encodeURIComponent(selected.entry.path);
        } else if (selected && selected.file && selected.file.id) {
            url = "/api/documents/" + encodeURIComponent(docId) +
                "/editable/download?file_id=" + encodeURIComponent(selected.file.id);
        }
        if (!url) return;
        var link = document.createElement("a");
        link.className = "btn btn--ghost btn--sm";
        link.href = url;
        link.textContent = "Скачать оригинал";
        container.appendChild(link);
    }

    function renderSheets(container, sheets) {
        container.innerHTML = "";
        if (!sheets || !sheets.length) {
            message(container, "В документе нет листов.");
            return;
        }
        var tabs = document.createElement("div");
        tabs.className = "native-sheet-tabs";
        var body = document.createElement("div");
        body.className = "native-sheet-body";
        container.appendChild(tabs);
        container.appendChild(body);

        function select(index) {
            tabs.querySelectorAll(".native-sheet-tab").forEach(function (button, i) {
                button.classList.toggle("is-active", i === index);
                button.setAttribute("aria-pressed", i === index ? "true" : "false");
            });
            body.innerHTML = sheets[index].html || "";
        }

        sheets.forEach(function (sheet, index) {
            var button = document.createElement("button");
            button.type = "button";
            button.className = "native-sheet-tab";
            button.textContent = sheet.name || ("Лист " + (index + 1));
            button.addEventListener("click", function () { select(index); });
            tabs.appendChild(button);
        });
        select(0);
    }

    function officeExtension(extension) {
        return /\.(?:docx|xlsx|xlsm|xls)$/i.test(String(extension || ""));
    }

    function renderFiles(container, files, select) {
        var offices = (files || []).filter(function (file) {
            return officeExtension(file.extension || file.file_name || file.file_path);
        });
        if (!offices.length) return null;
        var wrapper = document.createElement("div");
        wrapper.className = "native-file-picker";
        var label = document.createElement("label");
        label.textContent = "Редактируемая копия: ";
        var dropdown = document.createElement("select");
        dropdown.className = "native-file-select";
        offices.forEach(function (file) {
            var option = document.createElement("option");
            option.value = String(file.id || "");
            option.textContent = file.file_name || file.file_path || "Файл";
            dropdown.appendChild(option);
        });
        label.appendChild(dropdown);
        wrapper.appendChild(label);
        container.appendChild(wrapper);
        dropdown.addEventListener("change", function () {
            select(dropdown.value ? Number(dropdown.value) : null);
        });
        return { wrapper: wrapper, dropdown: dropdown };
    }

    function loadPreview(container, docId, fileId, signal) {
        var query = fileId ? "?file_id=" + encodeURIComponent(fileId) : "";
        return fetch(
            "/api/documents/" + encodeURIComponent(docId) + "/editable/preview" + query,
            { credentials: "same-origin", signal: signal }
        ).then(function (response) {
            if (!response.ok) {
                return response.json().then(function (payload) {
                    throw new Error((payload && payload.detail) || "Формат не поддерживается");
                });
            }
            return response.json();
        }).then(function (payload) {
            if (signal && signal.aborted) return;
            if (payload.kind === "office_html") {
                container.innerHTML = payload.html || "";
            } else if (payload.kind === "office_sheet") {
                renderSheets(container, payload.sheets || []);
            } else {
                message(container, "Формат доступен только для скачивания.");
            }
        });
    }

    function loadArchivePreview(container, docId, fileId, entryPath, signal) {
        return fetch(
            "/api/documents/" + encodeURIComponent(docId) + "/editable/archives/" +
            encodeURIComponent(fileId) + "/entries/preview" + "?path=" +
            encodeURIComponent(entryPath),
            { credentials: "same-origin", signal: signal }
        ).then(function (response) {
            if (!response.ok) {
                return response.json().then(function (payload) {
                    throw new Error((payload && payload.detail) || "Формат не поддерживается");
                });
            }
            return response.json();
        }).then(function (payload) {
            if (signal && signal.aborted) return;
            if (payload.kind === "office_html") container.innerHTML = payload.html || "";
            else if (payload.kind === "office_sheet") renderSheets(container, payload.sheets || []);
            else message(container, "Формат доступен только для скачивания.");
        });
    }

    function show(container, docId, signal) {
        if (!container) return Promise.resolve();
        if (controllers[docId]) controllers[docId].abort();
        var controller = new AbortController();
        controllers[docId] = controller;
        var requestSignal = signal || controller.signal;
        message(container, "Загрузка редактируемого документа…");
        var ensure = window.DdsEditableFormat
            ? window.DdsEditableFormat.load(docId, requestSignal)
            : Promise.resolve([]);
        return ensure.then(function () {
            if (requestSignal.aborted) return;
            var selected = window.DdsEditableFormat
                ? window.DdsEditableFormat.getSelected(docId) : null;
            if (!selected) {
                message(container, "Нет редактируемого формата.");
                return;
            }
            container.innerHTML = "";
            message(container, "Загрузка редактируемого документа…");
            var request;
            if (selected.kind === "entry") {
                request = loadArchivePreview(
                    container, docId, selected.archive.id,
                    selected.entry.path, requestSignal
                );
            } else {
                request = loadPreview(
                    container, docId, selected.file.id, requestSignal
                );
            }
            return request.catch(function (error) {
                if (error && error.name !== "AbortError") {
                    showFallback(
                        container,
                        docId,
                        selected,
                        (error && error.message) || "Не удалось открыть документ."
                    );
                }
            });
        }).catch(function (error) {
            if (error && error.name === "AbortError") return;
            message(container, (error && error.message) || "Не удалось открыть документ.");
        });
    }

    function clear(docId) {
        if (controllers[docId]) {
            controllers[docId].abort();
            delete controllers[docId];
        }
    }

    window.DdsNativePreview = { show: show, clear: clear };
}());
