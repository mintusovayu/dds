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


    function officePdfToolbarHtml() {
        return '<div class="doc-pager" role="group" aria-label="Навигация по страницам">' +
            '<button type="button" class="doc-nav-btn" data-office-page="first" ' +
            'title="Первая страница" aria-label="Первая страница">|‹</button>' +
            '<button type="button" class="doc-nav-btn" data-office-page="prev" ' +
            'title="Предыдущая страница" aria-label="Предыдущая страница">‹</button>' +
            '<span class="native-office-pdf__summary doc-page-jump">Стр. ' +
            '<input type="number" class="native-office-pdf__page-input doc-page-input" min="1" ' +
            'value="1" aria-label="Номер страницы"> из ' +
            '<span data-office-page-total></span></span>' +
            '<button type="button" class="doc-nav-btn" data-office-page="next" ' +
            'title="Следующая страница" aria-label="Следующая страница">›</button>' +
            '<button type="button" class="doc-nav-btn" data-office-page="last" ' +
            'title="Последняя страница" aria-label="Последняя страница">›|</button>' +
            '</div>' +
            '<div class="doc-zoom-controls" role="group" aria-label="Масштаб">' +
            '<button type="button" class="doc-nav-btn" data-office-zoom="out" ' +
            'title="Уменьшить" aria-label="Уменьшить">−</button>' +
            '<button type="button" class="doc-nav-btn doc-zoom-value" data-office-zoom="reset" ' +
            'title="Сбросить масштаб"><span data-office-zoom-value>100%</span></button>' +
            '<button type="button" class="doc-nav-btn" data-office-zoom="in" ' +
            'title="Увеличить" aria-label="Увеличить">+</button>' +
            '<button type="button" class="doc-nav-btn doc-zoom-fit" data-office-zoom="width" ' +
            'title="По ширине окна" aria-pressed="true">По ширине</button>' +
            '<button type="button" class="doc-nav-btn doc-zoom-fit" data-office-zoom="page" ' +
            'title="Вся страница" aria-pressed="false">Страница</button>' +
            '</div>';
    }

    var pdfVectorViewports = Object.create(null);

    function renderPdfVector(container, payload, docId, selected) {
        var vectorRoot = document.createElement("div");
        var viewer = document.createElement("div");
        viewer.className = "native-office-pdf";
        var toolbar = document.createElement("div");
        toolbar.className = "viewer-toolbar native-office-pdf__toolbar";
        toolbar.innerHTML = officePdfToolbarHtml();
        vectorRoot.className = "native-office-pdf__mount";
        viewer.appendChild(vectorRoot);
        container.innerHTML = "";
        container.classList.add("is-office-pdf");
        container.appendChild(viewer);
        var navHost = document.getElementById("doc-nav-" + docId);
        if (navHost) {
            navHost.innerHTML = "";
            navHost.appendChild(toolbar);
        } else {
            viewer.insertBefore(toolbar, vectorRoot);
        }
        var totalPages = Number(payload.page_count) || 0;
        var pageInput = toolbar.querySelector(".native-office-pdf__page-input");
        var pageTotal = toolbar.querySelector("[data-office-page-total]");
        var zoomValue = toolbar.querySelector("[data-office-zoom-value]");
        function setPageCount(count) {
            if (!count) return;
            totalPages = count;
            pageTotal.textContent = String(count);
            pageInput.max = String(count);
            document.dispatchEvent(new CustomEvent("dds:native-page-count", {
                detail: { docId: docId, pageCount: count }
            }));
        }
        setPageCount(totalPages);
        if (!totalPages) pageTotal.textContent = "…";

        var component = null;
        var failed = false;
        function fallback() {
            if (failed) return;
            failed = true;
            if (component) {
                component.cleanup();
                component = null;
            }
            delete pdfVectorViewports[docId];
            renderPdfImages(container, payload, docId, selected);
        }
        try {
            component = window.DdsPdfViewport.createViewport({
                docId: docId,
                container: vectorRoot,
                pdfUrl: payload.pdf_url,
                stateMode: "office",
                initialPage: 0,
                rootClass: "native-office-pdf__viewport page-render-container",
                wrapperClass: "native-office-pdf__stage page-render-wrapper",
                canvasClass: "native-office-pdf__page page-render-canvas",
                fitPageFactor: 1.0,
                onPageCount: setPageCount,
                onPageChange: function (pageNumber) {
                    if (pageInput) pageInput.value = String(pageNumber + 1);
                },
                onZoomChange: function () {
                    if (!component) return;
                    zoomValue.textContent = component.getZoomPercent() + "%";
                    var currentFit = component.getFitMode();
                    toolbar.querySelectorAll("[data-office-zoom]").forEach(function (button) {
                        var kind = button.dataset.officeZoom;
                        if (kind === "width" || kind === "page") {
                            button.setAttribute("aria-pressed",
                                (kind === currentFit) ? "true" : "false");
                        }
                    });
                },
                onError: fallback,
                onReady: function () {
                    if (component) {
                        pageInput.value = String(component.getPage() + 1);
                        zoomValue.textContent = component.getZoomPercent() + "%";
                    }
                }
            });
            pdfVectorViewports[docId] = component;
        } catch (error) {
            fallback();
            return Promise.resolve();
        }
        toolbar.querySelector('[data-office-page="first"]').addEventListener("click", function () {
            component && component.goToPage(0);
        });
        toolbar.querySelector('[data-office-page="prev"]').addEventListener("click", function () {
            if (component) component.goToPage(component.getPage() - 1);
        });
        toolbar.querySelector('[data-office-page="next"]').addEventListener("click", function () {
            if (component) component.goToPage(component.getPage() + 1);
        });
        toolbar.querySelector('[data-office-page="last"]').addEventListener("click", function () {
            if (component) component.goToPage(component.getPageCount() - 1);
        });
        pageInput.addEventListener("change", function () {
            if (component) component.goToPage(Number(pageInput.value) - 1);
        });
        toolbar.querySelector('[data-office-zoom="out"]').addEventListener("click", function () {
            if (component) component.setZoomPercent(component.getZoomPercent() - 10);
        });
        toolbar.querySelector('[data-office-zoom="in"]').addEventListener("click", function () {
            if (component) component.setZoomPercent(component.getZoomPercent() + 10);
        });
        toolbar.querySelector('[data-office-zoom="reset"]').addEventListener("click", function () {
            if (component) component.fitWidth();
        });
        toolbar.querySelector('[data-office-zoom="width"]').addEventListener("click", function () {
            if (component) component.fitWidth();
        });
        toolbar.querySelector('[data-office-zoom="page"]').addEventListener("click", function () {
            if (component) component.fitPage();
        });
        return component.open().catch(function () {
            fallback();
        });
    }

    function renderPdfPages(container, payload, docId, selected) {
        if (window.DdsPdfViewport && window.DdsPdfViewport.isEnabled() && payload.pdf_url) {
            return renderPdfVector(container, payload, docId, selected);
        }
        return renderPdfImages(container, payload, docId, selected);
    }

    function renderPdfImages(container, payload, docId, selected) {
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
        toolbar.className = "viewer-toolbar native-office-pdf__toolbar";
        toolbar.innerHTML =
            '<div class="doc-pager" role="group" aria-label="Навигация по страницам">' +
            '<button type="button" class="doc-nav-btn" data-office-page="first" ' +
            'title="Первая страница" aria-label="Первая страница">|‹</button>' +
            '<button type="button" class="doc-nav-btn" data-office-page="prev" ' +
            'title="Предыдущая страница" aria-label="Предыдущая страница">‹</button>' +
            '<span class="native-office-pdf__summary doc-page-jump">Стр. ' +
            '<input type="number" class="native-office-pdf__page-input doc-page-input" min="1" ' +
            'value="1" aria-label="Номер страницы"> из ' +
            '<span data-office-page-total></span></span>' +
            '<button type="button" class="doc-nav-btn" data-office-page="next" ' +
            'title="Следующая страница" aria-label="Следующая страница">›</button>' +
            '<button type="button" class="doc-nav-btn" data-office-page="last" ' +
            'title="Последняя страница" aria-label="Последняя страница">›|</button>' +
            '</div>' +
            '<div class="doc-zoom-controls" role="group" aria-label="Масштаб">' +
            '<button type="button" class="doc-nav-btn" data-office-zoom="out" ' +
            'title="Уменьшить" aria-label="Уменьшить">−</button>' +
            '<button type="button" class="doc-nav-btn doc-zoom-value" data-office-zoom="reset" ' +
            'title="Сбросить масштаб"><span data-office-zoom-value>100%</span></button>' +
            '<button type="button" class="doc-nav-btn" data-office-zoom="in" ' +
            'title="Увеличить" aria-label="Увеличить">+</button>' +
            '<button type="button" class="doc-nav-btn doc-zoom-fit" data-office-zoom="width" ' +
            'title="По ширине окна" aria-pressed="true">По ширине</button>' +
            '<button type="button" class="doc-nav-btn doc-zoom-fit" data-office-zoom="page" ' +
            'title="Вся страница" aria-pressed="false">Страница</button>' +
            '</div>';
        var viewport = document.createElement("div");
        viewport.className = "native-office-pdf__viewport";
        var stage = document.createElement("div");
        stage.className = "native-office-pdf__stage";
        var savedState = window.DdsViewerState
            ? window.DdsViewerState.get(docId, "office") : null;
        var currentPage = savedState && Number.isInteger(savedState.page)
            ? Math.max(0, Math.min(pages.length - 1, savedState.page)) : 0;
        var fitMode = savedState && savedState.fitMode ? savedState.fitMode : "width";
        var zoom = savedState && Number.isFinite(savedState.zoom) ? savedState.zoom : 100;
        var panX = savedState && Number.isFinite(savedState.panX) ? savedState.panX : 0;
        var panY = savedState && Number.isFinite(savedState.panY) ? savedState.panY : 0;
        var images = [];
        pages.forEach(function (page, index) {
            var image = document.createElement("img");
            image.className = "native-office-pdf__page";
            image.decoding = "async";
            image.alt = "Страница " + (Number(page.page) + 1);
            image.src = page.url;
            image.hidden = index !== currentPage;
            image.addEventListener("load", function () {
                if (index === currentPage) applyWidth();
            });
            images.push(image);
            stage.appendChild(image);
        });
        viewport.appendChild(stage);
        viewer.appendChild(viewport);
        container.appendChild(viewer);
        var navHost = document.getElementById("doc-nav-" + docId);
        if (navHost) {
            navHost.innerHTML = "";
            navHost.appendChild(toolbar);
        } else {
            viewer.insertBefore(toolbar, viewport);
        }
        var totalPages = Number(payload.page_count) || pages.length;
        document.dispatchEvent(new CustomEvent("dds:native-page-count", {
            detail: { docId: docId, pageCount: totalPages }
        }));
        var resolutionTimer = null;
        var pageInput = toolbar.querySelector(".native-office-pdf__page-input");
        var pageTotal = toolbar.querySelector("[data-office-page-total]");
        var zoomValue = toolbar.querySelector("[data-office-zoom-value]");
        pageTotal.textContent = String(pages.length);
        pageInput.value = String(currentPage + 1);

        function applyPan() {
            stage.style.transform = "translate(" + panX + "px, " + panY + "px)";
        }

        function saveState() {
            if (!window.DdsViewerState) return;
            window.DdsViewerState.save(docId, "office", undefined, {
                fitMode: fitMode,
                zoom: zoom,
                panX: panX,
                panY: panY,
                page: currentPage
            });
        }

        function applyWidth() {
            var image = images[currentPage];
            if (!image) return;
            var base = Math.max(viewport.clientWidth, 240);
            var width = base;
            if (fitMode === "page") {
                var viewHeight = Math.max(viewport.clientHeight, 240);
                if (image.naturalWidth && image.naturalHeight) {
                    width = Math.min(base, viewHeight * image.naturalWidth / image.naturalHeight);
                }
            } else if (fitMode === "custom") {
                width = base * zoom / 100;
            }
            image.style.width = Math.round(Math.max(120, width)) + "px";
            image.style.maxWidth = "none";
            zoomValue.textContent = Math.round(zoom) + "%";
            toolbar.querySelectorAll("[data-office-zoom]").forEach(function (button) {
                var kind = button.dataset.officeZoom;
                if (kind === "width" || kind === "page") {
                    button.setAttribute("aria-pressed", kind === fitMode ? "true" : "false");
                }
            });
            scheduleHighResolution();
        }

        function scheduleHighResolution() {
            if (resolutionTimer) window.clearTimeout(resolutionTimer);
            resolutionTimer = window.setTimeout(function () {
                var image = images[currentPage];
                var page = pages[currentPage];
                if (!image || !page || !page.url || /^data:/i.test(page.url)) return;
                var targetDpi = Math.min(300, Math.max(150,
                    Math.ceil((Math.max(zoom, 100) / 100 * 150) / 50) * 50));
                var requested = Number(image.dataset.requestedDpi) || 150;
                if (targetDpi <= requested) return;
                image.dataset.requestedDpi = String(targetDpi);
                image.src = page.url + (page.url.indexOf("?") >= 0 ? "&" : "?") +
                    "dpi=" + targetDpi;
            }, 250);
        }

        function showPage(index) {
            var nextIndex = Math.max(0, Math.min(pages.length - 1, index));
            if (nextIndex !== currentPage) {
                panX = 0;
                panY = 0;
                applyPan();
            }
            currentPage = nextIndex;
            images.forEach(function (image, offset) { image.hidden = offset !== currentPage; });
            pageInput.value = String(currentPage + 1);
            window.requestAnimationFrame(function () {
                applyWidth();
                saveState();
            });
        }

        function setFit(mode) {
            fitMode = mode;
            zoom = 100;
            panX = 0;
            panY = 0;
            applyPan();
            applyWidth();
            saveState();
        }

        toolbar.querySelector('[data-office-page="first"]').addEventListener("click", function () {
            showPage(0);
        });
        toolbar.querySelector('[data-office-page="prev"]').addEventListener("click", function () {
            showPage(currentPage - 1);
        });
        toolbar.querySelector('[data-office-page="next"]').addEventListener("click", function () {
            showPage(currentPage + 1);
        });
        toolbar.querySelector('[data-office-page="last"]').addEventListener("click", function () {
            showPage(pages.length - 1);
        });
        pageInput.addEventListener("change", function () {
            showPage(Number(pageInput.value) - 1);
        });
        toolbar.querySelector('[data-office-zoom="out"]').addEventListener("click", function () {
            fitMode = "custom";
            zoom = Math.max(25, zoom - 10);
            applyWidth();
            saveState();
        });
        toolbar.querySelector('[data-office-zoom="in"]').addEventListener("click", function () {
            fitMode = "custom";
            zoom = Math.min(400, zoom + 10);
            applyWidth();
            saveState();
        });
        toolbar.querySelector('[data-office-zoom="reset"]').addEventListener("click", function () {
            setFit("width");
        });
        toolbar.querySelector('[data-office-zoom="width"]').addEventListener("click", function () {
            setFit("width");
        });
        toolbar.querySelector('[data-office-zoom="page"]').addEventListener("click", function () {
            setFit("page");
        });

        function setZoomAt(percent, clientX, clientY) {
            var image = images[currentPage];
            if (!image) return;
            var oldRect = image.getBoundingClientRect();
            var anchorX = oldRect.width > 0 ? (clientX - oldRect.left) / oldRect.width : 0.5;
            var anchorY = oldRect.height > 0 ? (clientY - oldRect.top) / oldRect.height : 0.5;
            fitMode = "custom";
            zoom = Math.max(25, Math.min(400, percent));
            applyWidth();
            var newRect = image.getBoundingClientRect();
            panX += clientX - (newRect.left + anchorX * newRect.width);
            panY += clientY - (newRect.top + anchorY * newRect.height);
            applyPan();
            saveState();
        }

        viewport.tabIndex = 0;
        viewport.addEventListener("wheel", function (event) {
            event.preventDefault();
            var factor = event.deltaY > 0 ? 0.9 : 1.1;
            setZoomAt(zoom * factor, event.clientX, event.clientY);
        }, { passive: false });
        var pan = null;
        viewport.addEventListener("pointerdown", function (event) {
            if (event.button !== 0) return;
            viewport.focus();
            pan = { x: event.clientX, y: event.clientY, panX: panX, panY: panY };
            viewport.classList.add("is-panning");
            if (viewport.setPointerCapture) viewport.setPointerCapture(event.pointerId);
            event.preventDefault();
        });
        viewport.addEventListener("pointermove", function (event) {
            if (!pan) return;
            panX = pan.panX + (event.clientX - pan.x);
            panY = pan.panY + (event.clientY - pan.y);
            fitMode = "custom";
            applyPan();
        });
        function endPan() {
            if (!pan) return;
            pan = null;
            viewport.classList.remove("is-panning");
            saveState();
        }
        viewport.addEventListener("pointerup", endPan);
        viewport.addEventListener("pointercancel", endPan);
        viewport.addEventListener("keydown", function (event) {
            var step = 40;
            if (event.key === "+" || event.key === "=") {
                setZoomAt(zoom + 10, viewport.getBoundingClientRect().left + 40,
                    viewport.getBoundingClientRect().top + 40);
            } else if (event.key === "-" || event.key === "_") {
                setZoomAt(zoom - 10, viewport.getBoundingClientRect().left + 40,
                    viewport.getBoundingClientRect().top + 40);
            } else if (event.key === "0") {
                setFit("width");
            } else if (event.key === "ArrowLeft") {
                panX -= step;
                fitMode = "custom";
                applyPan();
                saveState();
            } else if (event.key === "ArrowRight") {
                panX += step;
                fitMode = "custom";
                applyPan();
                saveState();
            } else if (event.key === "ArrowUp") {
                panY -= step;
                fitMode = "custom";
                applyPan();
                saveState();
            } else if (event.key === "ArrowDown") {
                panY += step;
                fitMode = "custom";
                applyPan();
                saveState();
            } else if (event.key === "PageUp") {
                showPage(currentPage - 1);
            } else if (event.key === "PageDown") {
                showPage(currentPage + 1);
            } else if (event.key === "Home") {
                showPage(0);
            } else if (event.key === "End") {
                showPage(pages.length - 1);
            } else {
                return;
            }
            event.preventDefault();
        });
        if (window.ResizeObserver) {
            var observer = new ResizeObserver(function () {
                if (fitMode === "custom") return;
                applyWidth();
            });
            observer.observe(viewport);
            viewer._officeResizeObserver = observer;
        }
        applyPan();
        applyWidth();
        saveState();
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
        if (pdfVectorViewports[docId]) {
            pdfVectorViewports[docId].cleanup();
            delete pdfVectorViewports[docId];
        }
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
        if (pdfVectorViewports[docId]) {
            pdfVectorViewports[docId].cleanup();
            delete pdfVectorViewports[docId];
        }
        if (controllers[docId]) {
            controllers[docId].abort();
            delete controllers[docId];
        }
    }

    window.DdsNativePreview = { show: show, clear: clear };
}());
