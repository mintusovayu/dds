/**
 * Native Office preview renderer: DOCX HTML and XLSX/XLS sheet tables.
 */
(function () {
    "use strict";

    var controllers = Object.create(null);

    function message(container, text) {
        container.classList.remove("is-office-pdf");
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

    function showNotice(container, text) {
        var notice = document.createElement("div");
        notice.className = "native-preview__notice";
        var label = document.createElement("span");
        label.textContent = text;
        notice.appendChild(label);
        container.insertBefore(notice, container.firstChild);
    }

    function showFallback(container, docId, selected, text) {
        if (container) container.classList.remove("is-office-pdf");
        var url = downloadUrl(docId, selected);
        if (window.DdsPreviewFallback) {
            window.DdsPreviewFallback.show(container, text, url);
        } else {
            message(container, text || "Предпросмотр недоступен.");
        }
    }

    function renderSheets(container, sheets) {
        container.classList.remove("is-office-pdf");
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
        container.classList.add("is-office-pdf");
        var pages = payload.pages || [];
        if (!pages.length) {
            message(container, "В документе нет страниц.");
            return;
        }
        var viewer = document.createElement("div");
        viewer.className = "native-office-pdf";
        var toolbar = document.createElement("div");
        toolbar.className = "native-office-pdf__toolbar";
        toolbar.innerHTML =
            '<div class="native-office-pdf__pager" role="group" aria-label="Страницы">' +
            '<button type="button" class="doc-nav-btn" data-office-page="prev" ' +
            'title="Предыдущая страница" aria-label="Предыдущая страница">‹</button>' +
            '<span class="native-office-pdf__summary">Страница ' +
            '<input type="number" class="native-office-pdf__page-input" min="1" ' +
            'value="1" aria-label="Номер страницы"> из ' +
            '<span data-office-page-total></span></span>' +
            '<button type="button" class="doc-nav-btn" data-office-page="next" ' +
            'title="Следующая страница" aria-label="Следующая страница">›</button>' +
            '</div>' +
            '<div class="native-office-pdf__zoom" role="group" aria-label="Масштаб">' +
            '<button type="button" class="doc-nav-btn" data-office-zoom="out" ' +
            'title="Уменьшить" aria-label="Уменьшить">−</button>' +
            '<span class="native-office-pdf__zoom-value" data-office-zoom-value>100%</span>' +
            '<button type="button" class="doc-nav-btn" data-office-zoom="in" ' +
            'title="Увеличить" aria-label="Увеличить">+</button>' +
            '<button type="button" class="doc-nav-btn" data-office-zoom="width" ' +
            'title="По ширине окна" aria-pressed="true">По ширине</button>' +
            '<button type="button" class="doc-nav-btn" data-office-zoom="page" ' +
            'title="Вся страница" aria-pressed="false">Страница</button>' +
            '</div>';
        var viewport = document.createElement("div");
        viewport.className = "native-office-pdf__viewport";
        var stage = document.createElement("div");
        stage.className = "native-office-pdf__stage";
        var images = [];
        pages.forEach(function (page, index) {
            var image = document.createElement("img");
            image.className = "native-office-pdf__page";
            image.decoding = "async";
            image.alt = "Страница " + (Number(page.page) + 1);
            image.src = page.url;
            image.hidden = index !== 0;
            image.addEventListener("load", function () {
                if (index === currentPage) applyWidth();
            });
            images.push(image);
            stage.appendChild(image);
        });
        viewport.appendChild(stage);
        viewer.appendChild(toolbar);
        viewer.appendChild(viewport);
        container.appendChild(viewer);
        var totalPages = Number(payload.page_count) || pages.length;
        document.dispatchEvent(new CustomEvent("dds:native-page-count", {
            detail: { docId: docId, pageCount: totalPages }
        }));
        var currentPage = 0;
        var fitMode = "width";
        var zoom = 100;
        var pageInput = toolbar.querySelector(".native-office-pdf__page-input");
        var pageTotal = toolbar.querySelector("[data-office-page-total]");
        var zoomValue = toolbar.querySelector("[data-office-zoom-value]");
        pageTotal.textContent = String(pages.length);

        function applyWidth() {
            var image = images[currentPage];
            if (!image) return;
            var base = Math.min(Math.max(viewport.clientWidth - 2, 240), 1100);
            var width = base;
            if (fitMode === "page") {
                var viewHeight = Math.max(viewport.clientHeight - 2, 240);
                if (image.naturalWidth && image.naturalHeight) {
                    width = Math.min(base, viewHeight * image.naturalWidth / image.naturalHeight);
                }
            } else if (fitMode === "custom") {
                width = base * zoom / 100;
            }
            image.style.width = Math.round(Math.max(120, width)) + "px";
            image.style.maxWidth = "none";
            zoomValue.textContent = fitMode === "page"
                ? "Страница"
                : (fitMode === "width" ? "100%" : Math.round(zoom) + "%");
            toolbar.querySelectorAll("[data-office-zoom]").forEach(function (button) {
                var kind = button.dataset.officeZoom;
                if (kind === "width" || kind === "page") {
                    button.setAttribute("aria-pressed", kind === fitMode ? "true" : "false");
                }
            });
        }

        function showPage(index) {
            currentPage = Math.max(0, Math.min(pages.length - 1, index));
            images.forEach(function (image, offset) { image.hidden = offset !== currentPage; });
            pageInput.value = String(currentPage + 1);
            window.requestAnimationFrame(applyWidth);
        }

        function setFit(mode) {
            fitMode = mode;
            zoom = mode === "custom" ? zoom : 100;
            applyWidth();
        }

        toolbar.querySelector('[data-office-page="prev"]').addEventListener("click", function () {
            showPage(currentPage - 1);
        });
        toolbar.querySelector('[data-office-page="next"]').addEventListener("click", function () {
            showPage(currentPage + 1);
        });
        pageInput.addEventListener("change", function () {
            showPage(Number(pageInput.value) - 1);
        });
        toolbar.querySelector('[data-office-zoom="out"]').addEventListener("click", function () {
            fitMode = "custom";
            zoom = Math.max(25, zoom - 10);
            applyWidth();
        });
        toolbar.querySelector('[data-office-zoom="in"]').addEventListener("click", function () {
            fitMode = "custom";
            zoom = Math.min(400, zoom + 10);
            applyWidth();
        });
        toolbar.querySelector('[data-office-zoom="width"]').addEventListener("click", function () {
            setFit("width");
        });
        toolbar.querySelector('[data-office-zoom="page"]').addEventListener("click", function () {
            setFit("page");
        });
        if (window.ResizeObserver) {
            var observer = new ResizeObserver(function () { applyWidth(); });
            observer.observe(viewport);
            viewer._officeResizeObserver = observer;
        }
        // Fit width is the initial view, matching LibreOffice's page view.
        setFit("width");
        window.requestAnimationFrame(applyWidth);
        (payload.warnings || []).forEach(function (warning) {
            showNotice(container, String(warning));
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
                    "Крупный DOCX: показаны только текст и таблицы, изображения опущены."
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
            if (payload.kind === "office_pdf") {
                renderPdfPages(container, payload, docId,
                    window.DdsEditableFormat
                        ? window.DdsEditableFormat.getSelected(docId) : null);
            } else if (payload.kind === "office_html") {
                container.classList.remove("is-office-pdf");
                container.innerHTML = payload.html || "";
            } else if (payload.kind === "office_sheet") {
                renderSheets(container, payload.sheets || []);
            } else {
                message(container, "Формат доступен только для скачивания.");
            }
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
