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

    function downloadUrl(docId, selected) {
        if (selected && selected.kind === "entry") {
            return "/api/documents/" + encodeURIComponent(docId) +
                "/editable/archives/" + encodeURIComponent(selected.archive.id) +
                "/entries/download?path=" + encodeURIComponent(selected.entry.path);
        }
        if (selected && selected.file && selected.file.id) {
            return "/api/documents/" + encodeURIComponent(docId) +
                "/editable/download?file_id=" + encodeURIComponent(selected.file.id);
        }
        return "";
    }

    function showNotice(container, text, url) {
        var notice = document.createElement("div");
        notice.className = "native-preview__notice";
        var label = document.createElement("span");
        label.textContent = text;
        notice.appendChild(label);
        if (url) {
            var link = document.createElement("a");
            link.className = "btn btn--ghost btn--sm";
            link.href = url;
            link.textContent = "Скачать оригинал";
            notice.appendChild(link);
        }
        container.insertBefore(notice, container.firstChild);
    }

    function showFallback(container, docId, selected, text) {
        var url = downloadUrl(docId, selected);
        if (window.DdsPreviewFallback) {
            window.DdsPreviewFallback.show(container, text, url);
        } else {
            message(container, text || "Предпросмотр недоступен.");
        }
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
        var toolbar = document.createElement("div");
        toolbar.className = "native-sheet-toolbar";
        var fit = document.createElement("button");
        fit.type = "button"; fit.className = "btn btn--ghost btn--sm";
        fit.textContent = "По ширине"; fit.setAttribute("aria-pressed", "false");
        var copy = document.createElement("button");
        copy.type = "button"; copy.className = "btn btn--ghost btn--sm";
        copy.textContent = "Копировать лист";
        toolbar.appendChild(fit); toolbar.appendChild(copy);
        container.appendChild(toolbar);
        container.appendChild(tabs);
        container.appendChild(body);
        fit.addEventListener("click", function () {
            var active = body.classList.toggle("is-fit");
            fit.setAttribute("aria-pressed", active ? "true" : "false");
        });
        copy.addEventListener("click", function () {
            var table = body.querySelector("table");
            if (!table || !navigator.clipboard) return;
            var text = Array.from(table.querySelectorAll("tr")).map(function (row) {
                return Array.from(row.querySelectorAll("td,th")).map(function (cell) {
                    return cell.innerText;
                }).join("\t");
            }).join("\n");
            navigator.clipboard.writeText(text);
        });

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
        return /\.(?:docx|doc|xlsx|xlsm|xls)$/i.test(String(extension || ""));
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


    function renderPdfPages(container, payload, docId, selected) {
        container.innerHTML = "";
        var surface = document.createElement("div");
        surface.className = "native-office-pdf";
        var toolbar = document.createElement("div");
        toolbar.className = "native-sheet-toolbar native-office-pdf__toolbar";
        var summary = document.createElement("span");
        summary.className = "native-office-pdf__summary";
        summary.textContent = "Страниц: " + String(payload.page_count || 0);
        toolbar.appendChild(summary);
        if (payload.pdf_url) {
            var pdfLink = document.createElement("a");
            pdfLink.className = "btn btn--ghost btn--sm";
            pdfLink.href = payload.pdf_url;
            pdfLink.target = "_blank";
            pdfLink.rel = "noopener";
            pdfLink.textContent = "Скачать PDF";
            toolbar.appendChild(pdfLink);
        }
        var original = downloadUrl(docId, selected);
        if (original) {
            var originalLink = document.createElement("a");
            originalLink.className = "btn btn--ghost btn--sm";
            originalLink.href = original;
            originalLink.textContent = "Скачать оригинал";
            toolbar.appendChild(originalLink);
        }
        surface.appendChild(toolbar);
        (payload.pages || []).forEach(function (page) {
            var image = document.createElement("img");
            image.className = "native-office-pdf__page";
            image.loading = "lazy";
            image.decoding = "async";
            image.alt = "Страница " + (Number(page.page) + 1);
            image.src = page.url;
            surface.appendChild(image);
        });
        container.appendChild(surface);
        (payload.warnings || []).forEach(function (warning) {
            showNotice(container, String(warning), "");
        });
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
            } else if (payload.kind === "office_pdf") {
                renderPdfPages(
                    container, payload, docId,
                    window.DdsEditableFormat
                        ? window.DdsEditableFormat.getSelected(docId) : null
                );
            } else {
                message(container, "Формат доступен только для скачивания.");
            }
            var notices = payload.warnings || [];
            if (notices.some(function (w) { return /images omitted/i.test(String(w)); })) {
                showNotice(
                    container,
                    "Крупный DOCX: показаны только текст и таблицы, изображения опущены.",
                    downloadUrl(docId, window.DdsEditableFormat
                        ? window.DdsEditableFormat.getSelected(docId) : null)
                );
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
