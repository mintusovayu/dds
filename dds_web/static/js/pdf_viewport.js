/**
 * DDS PDF.js viewport for PDF and LibreOffice-generated Office PDFs.
 *
 * The component owns one page at a time: a PDF.js canvas, a selectable text
 * layer, the existing highlight overlay, free pan/zoom and DdsViewerState.
 * It is intentionally independent from the page navigation toolbar: callers
 * pass page/zoom callbacks and use the public methods.
 */
(function () {
    "use strict";

    var PDFJS_BASE = "/static/js/vendor/pdfjs/6.5.438/";
    var pdfjsPromise = null;
    var documentPromises = Object.create(null);

    function enabled() {
        return window.DDS_VECTOR_VIEWPORT !== false &&
            window.DDS_VECTOR_VIEWPORT !== "0";
    }

    function loadPdfJs() {
        if (!pdfjsPromise) {
            pdfjsPromise = import(PDFJS_BASE + "pdf.min.mjs").then(function (pdfjs) {
                pdfjs.GlobalWorkerOptions.workerSrc = PDFJS_BASE + "pdf.worker.min.mjs";
                return pdfjs;
            });
        }
        return pdfjsPromise;
    }

    function loadDocument(url) {
        if (!url) return Promise.reject(new Error("PDF source is missing"));
        if (!documentPromises[url]) {
            documentPromises[url] = loadPdfJs().then(function (pdfjs) {
                return pdfjs.getDocument({
                    url: url,
                    cMapUrl: PDFJS_BASE + "cmaps/",
                    cMapPacked: true,
                    standardFontDataUrl: PDFJS_BASE + "standard_fonts/",
                    wasmUrl: PDFJS_BASE + "wasm/",
                    isEvalSupported: false,
                    enableXfa: false,
                }).promise;
            }).catch(function (error) {
                delete documentPromises[url];
                throw error;
            });
        }
        return documentPromises[url];
    }

    function numberOr(value, fallback) {
        return typeof value === "number" && isFinite(value) ? value : fallback;
    }

    function createViewport(options) {
        var opts = options || {};
        var docId = opts.docId || "";
        var doc = null;
        var page = null;
        var pageNumber = -1;
        var pageCount = 0;
        var pageWidth = 0;
        var pageHeight = 0;
        var scale = 1;
        var fitMode = "width";
        var panX = 0;
        var panY = 0;
        var readingMode = false;
        var destroyed = false;
        var renderToken = 0;
        var renderTask = null;
        var textLayerObj = null;
        var zoomHandler = null;
        var transformByPage = {};
        var spacePan = false;
        var panState = null;
        var resizeObserver = null;
        var stateMode = opts.stateMode || "";
        var stateContent = opts.stateContent;
        var pendingTerms = null;

        var root = document.createElement("div");
        root.className = opts.rootClass || "page-render-container";
        root.tabIndex = 0;
        var wrapper = document.createElement("div");
        wrapper.className = opts.wrapperClass || "page-render-wrapper";
        var canvas = document.createElement("canvas");
        canvas.className = opts.canvasClass || "page-render-canvas";
        canvas.setAttribute("aria-label", "Страница PDF");
        var textLayer = document.createElement("div");
        textLayer.className = "textLayer dds-pdf-text-layer";
        textLayer.setAttribute("aria-hidden", "false");
        var overlay = document.createElement("div");
        overlay.className = "page-render-overlay";
        wrapper.appendChild(canvas);
        wrapper.appendChild(textLayer);
        wrapper.appendChild(overlay);
        root.appendChild(wrapper);
        if (opts.container) opts.container.appendChild(root);

        function savedState() {
            if (opts.initialState) return opts.initialState;
            if (!window.DdsViewerState || !stateMode) return null;
            return window.DdsViewerState.get(docId, stateMode, stateContent);
        }

        function saveState() {
            if (!window.DdsViewerState || !stateMode || pageNumber < 0) return;
            window.DdsViewerState.save(docId, stateMode, stateContent, {
                fitMode: fitMode,
                zoom: scale,
                panX: panX,
                panY: panY,
                page: pageNumber,
                readingMode: readingMode,
            });
        }

        function readyState() {
            var saved = savedState();
            if (saved) {
                fitMode = saved.fitMode || "width";
                scale = numberOr(saved.zoom, scale);
                panX = numberOr(saved.panX, 0);
                panY = numberOr(saved.panY, 0);
                pageNumber = Number.isInteger(saved.page) ? saved.page : (opts.initialPage || 0);
                readingMode = !!saved.readingMode;
            } else {
                pageNumber = Number.isInteger(opts.initialPage) ? opts.initialPage : 0;
            }
        }

        function availableSize() {
            var style = window.getComputedStyle(root);
            var padX = (parseFloat(style.paddingLeft) || 0) +
                (parseFloat(style.paddingRight) || 0);
            var padY = (parseFloat(style.paddingTop) || 0) +
                (parseFloat(style.paddingBottom) || 0);
            return {
                width: Math.max(root.clientWidth - padX, 1),
                height: Math.max(root.clientHeight - padY, 1),
            };
        }

        function fitWidthScale() {
            if (!pageWidth) return scale || 1;
            return Math.max(0.05, availableSize().width / pageWidth);
        }

        function fitPageScale() {
            if (!pageWidth || !pageHeight) return scale || 1;
            var available = availableSize();
            var factor = numberOr(opts.fitPageFactor, 0.9);
            return Math.max(0.05, Math.min(
                available.width / pageWidth,
                available.height / pageHeight
            ) * factor);
        }

        function applyPan() {
            if (readingMode) {
                wrapper.style.transform = "none";
            } else {
                wrapper.style.transform = "translate(" + panX + "px, " + panY + "px)";
            }
            wrapper.dataset.pdfPanX = String(panX);
            wrapper.dataset.pdfPanY = String(panY);
        }

        function applyGeometry() {
            if (!pageWidth || !pageHeight) return;
            var cssWidth = pageWidth * scale;
            var cssHeight = pageHeight * scale;
            canvas.style.width = cssWidth + "px";
            canvas.style.height = cssHeight + "px";
            root.style.setProperty("--scale-factor", String(scale));
            root.style.setProperty("--total-scale-factor", String(scale));
            root.style.setProperty("--user-unit", "1");
            root.style.setProperty("--scale-round-x", "1px");
            root.style.setProperty("--scale-round-y", "1px");
            textLayer.style.width = cssWidth + "px";
            textLayer.style.height = cssHeight + "px";
            applyPan();
        }

        function notifyZoom() {
            if (zoomHandler) {
                try { zoomHandler(scale); } catch (e) { /* ignore */ }
            }
            if (opts.onZoomChange) {
                try { opts.onZoomChange(); } catch (e) { /* ignore */ }
            }
        }

        function cancelRender() {
            renderToken += 1;
            if (renderTask) {
                try { renderTask.cancel(); } catch (e) { /* ignore */ }
                renderTask = null;
            }
            if (textLayerObj) {
                try { if (textLayerObj.cancel) textLayerObj.cancel(); } catch (e) { /* ignore */ }
                textLayerObj = null;
            }
        }

        function applyHighlights(boxes) {
            overlay.innerHTML = "";
            (boxes || []).forEach(function (box) {
                var div = document.createElement("div");
                div.className = "page-render-highlight";
                div.style.left = (box.x * 100).toFixed(4) + "%";
                div.style.top = (box.y * 100).toFixed(4) + "%";
                div.style.width = (box.w * 100).toFixed(4) + "%";
                div.style.height = (box.h * 100).toFixed(4) + "%";
                if (box.term) div.title = box.term;
                overlay.appendChild(div);
            });
        }

        function renderPageCanvas(currentPage, currentToken) {
            if (!currentPage || destroyed) return Promise.resolve();
            var dpr = Math.min(window.devicePixelRatio || 1, numberOr(opts.maxDpr, 2));
            var viewport = currentPage.getViewport({ scale: scale });
            var renderViewport = currentPage.getViewport({ scale: scale * dpr });
            var maxDim = 8192;
            if (Math.max(renderViewport.width, renderViewport.height) > maxDim) {
                dpr = Math.max(1, dpr * maxDim /
                    Math.max(renderViewport.width, renderViewport.height));
                renderViewport = currentPage.getViewport({ scale: scale * dpr });
            }
            canvas.width = Math.max(1, Math.floor(renderViewport.width));
            canvas.height = Math.max(1, Math.floor(renderViewport.height));
            var ctx = canvas.getContext("2d", { alpha: false });
            if (!ctx) return Promise.reject(new Error("Canvas is unavailable"));
            var task = currentPage.render({
                canvasContext: ctx,
                viewport: renderViewport,
            });
            renderTask = task;
            return task.promise.then(function () {
                if (currentToken !== renderToken || destroyed) return null;
                renderTask = null;

                textLayer.innerHTML = "";
                return currentPage.getTextContent({
                    includeMarkedContent: true,
                    disableNormalization: true,
                }).then(function (textContent) {
                    if (currentToken !== renderToken || destroyed) return null;
                    return loadPdfJs().then(function (pdfjs) {
                        if (currentToken !== renderToken || destroyed) return null;
                        textLayerObj = new pdfjs.TextLayer({
                            textContentSource: textContent,
                            container: textLayer,
                            viewport: viewport,
                        });
                        return textLayerObj.render().then(function () {
                            if (currentToken !== renderToken || destroyed) return null;
                            var end = document.createElement("div");
                            end.className = "endOfContent";
                            textLayer.appendChild(end);
                            if (opts.onTextLayer) {
                                try { opts.onTextLayer(textLayer, currentPage); } catch (e) { /* ignore */ }
                            }
                            var terms = pendingTerms;
                            if (terms && terms.length) {
                                pendingTerms = null;
                                return refreshHighlights(pageNumber, terms);
                            }
                            return null;
                        });
                    });
                });
            }).catch(function (error) {
                if (error && (error.name === "RenderingCancelledException" ||
                    error.name === "AbortException")) return null;
                if (currentToken !== renderToken || destroyed) return null;
                throw error;
            });
        }

        function renderCurrent() {
            if (!page || destroyed) return Promise.resolve();
            var currentToken = renderToken;
            applyGeometry();
            return renderPageCanvas(page, currentToken).then(function () {
                if (currentToken !== renderToken || destroyed) return;
                saveState();
                notifyZoom();
            });
        }

        function fit(mode) {
            if (!page) return;
            fitMode = mode;
            panX = 0;
            panY = 0;
            scale = mode === "page" ? fitPageScale() : fitWidthScale();
            applyGeometry();
            renderCurrent();
        }

        function setScale(next, mode, anchorClientX, anchorClientY) {
            if (!page || !isFinite(next)) return;
            var anchorX = 0.5;
            var anchorY = 0.5;
            var oldRect = canvas.getBoundingClientRect();
            if (anchorClientX !== undefined && oldRect.width > 0 && oldRect.height > 0) {
                anchorX = (anchorClientX - oldRect.left) / oldRect.width;
                anchorY = (anchorClientY - oldRect.top) / oldRect.height;
            }
            scale = Math.max(numberOr(opts.minScale, 0.1),
                Math.min(numberOr(opts.maxScale, 8), next));
            fitMode = mode || "custom";
            if (!mode) fitMode = "custom";
            applyGeometry();
            if (anchorClientX !== undefined && oldRect.width > 0) {
                var newRect = canvas.getBoundingClientRect();
                panX += anchorClientX - (newRect.left + anchorX * newRect.width);
                panY += anchorClientY - (newRect.top + anchorY * newRect.height);
                applyPan();
            }
            renderCurrent();
        }

        function currentTransformBody() {
            var body = { terms: currentTerms };
            var applied = transformByPage[pageNumber];
            if (typeof applied === "boolean") body.apply_transform = applied;
            return body;
        }

        var currentTerms = [];

        function syncTransformCheckbox(applied, confidence) {
            var cb = document.getElementById("doc-transform-" + docId);
            if (!cb) return;
            if (typeof applied === "boolean") cb.checked = applied;
            cb.disabled = !(applied === true || applied === false);
            var label = document.getElementById("doc-transform-label-" + docId);
            if (label) {
                label.title = "Ротация координат: " +
                    (cb.checked ? "включена" : "выключена") +
                    (confidence !== undefined ? " · " + confidence : "");
            }
        }

        function refreshHighlights(targetPage, terms, signal) {
            currentTerms = terms || [];
            if (!docId || !currentTerms.length) {
                applyHighlights([]);
                return Promise.resolve();
            }
            return fetch(
                "/api/documents/" + encodeURIComponent(docId) +
                "/pages/" + targetPage + "/highlights",
                {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(currentTransformBody()),
                    signal: signal,
                }
            ).then(function (response) {
                if (!response.ok) return null;
                return response.json();
            }).then(function (data) {
                if (!data) return;
                transformByPage[targetPage] = data.applied_transform;
                if (window.DdsDocumentTransform) {
                    window.DdsDocumentTransform.sync(
                        docId, targetPage, data.applied_transform,
                        data.transform_confidence
                    );
                } else {
                    syncTransformCheckbox(data.applied_transform, data.transform_confidence);
                }
                if (targetPage === pageNumber) applyHighlights(data.highlights || []);
            }).catch(function (error) {
                if (error && error.name === "AbortError") return;
                console.warn("PDF highlights failed:", error);
            });
        }

        function loadPage(target, options) {
            if (!doc || destroyed) return Promise.resolve();
            target = Math.max(0, Math.min(doc.numPages - 1, target));
            options = options || {};
            var pageChanged = target !== pageNumber;
            if (pageChanged) {
                panX = 0;
                panY = 0;
            }
            pageNumber = target;
            var token = ++renderToken;
            if (renderTask) { try { renderTask.cancel(); } catch (e) { /* ignore */ } renderTask = null; }
            if (textLayerObj) {
                try { if (textLayerObj.cancel) textLayerObj.cancel(); } catch (e) { /* ignore */ }
                textLayerObj = null;
            }
            root.classList.remove("is-ready");
            if (opts.onLoading) opts.onLoading(true);
            return doc.getPage(target + 1).then(function (nextPage) {
                if (token !== renderToken || destroyed) return null;
                page = nextPage;
                var base = page.getViewport({ scale: 1 });
                pageWidth = base.width;
                pageHeight = base.height;
                if (fitMode === "width") scale = fitWidthScale();
                else if (fitMode === "page") scale = fitPageScale();
                if (!isFinite(scale) || scale <= 0) scale = fitWidthScale();
                pendingTerms = (options.termsByPage && options.termsByPage[target]) ||
                    (options.terms && options.terms[target]) || null;
                if (window.DdsDocumentTransform) {
                    window.DdsDocumentTransform.update(docId, target, options);
                }
                applyGeometry();
                return renderCurrent().then(function () {
                    if (token !== renderToken || destroyed) return;
                    root.classList.add("is-ready");
                    if (opts.onLoading) opts.onLoading(false);
                    if (opts.onPageChange) opts.onPageChange(pageNumber);
                    if (pendingTerms && pendingTerms.length) {
                        refreshHighlights(pageNumber, pendingTerms);
                    }
                });
            });
        }

        function open() {
            readyState();
            root.classList.toggle("is-reading", !!readingMode);
            if (readingMode) {
                root.style.overflowY = "auto";
            }
            root.style.setProperty("--scale-factor", String(scale || 1));
            applyPan();
            return loadDocument(opts.pdfUrl).then(function (pdfDoc) {
                if (destroyed) return self;
                doc = pdfDoc;
                pageCount = pdfDoc.numPages;
                if (opts.onPageCount) opts.onPageCount(pageCount);
                return loadPage(pageNumber, {}).then(function () {
                    if (opts.onReady) opts.onReady(self);
                    return self;
                });
            }).catch(function (error) {
                if (opts.onError) opts.onError(error);
                throw error;
            });
        }

        function startPan(event) {
            if (readingMode) return;
            panState = {
                x: event.clientX,
                y: event.clientY,
                panX: panX,
                panY: panY,
            };
            root.classList.add("is-panning");
            if (root.setPointerCapture) root.setPointerCapture(event.pointerId);
            event.preventDefault();
        }

        function onPointerDown(event) {
            if (event.button !== 0 && event.button !== 1 && event.button !== 2) return;
            if (event.target && event.target.closest &&
                    event.target.closest("button, a, input, select")) return;
            if (event.button === 0 && !spacePan &&
                    event.target && event.target.closest &&
                    event.target.closest(".textLayer")) {
                return;
            }
            startPan(event);
        }

        function onPointerMove(event) {
            if (!panState) return;
            panX = panState.panX + (event.clientX - panState.x);
            panY = panState.panY + (event.clientY - panState.y);
            fitMode = "custom";
            applyPan();
        }

        function endPan() {
            if (!panState) return;
            panState = null;
            root.classList.remove("is-panning");
            saveState();
        }

        root.addEventListener("pointerdown", onPointerDown);
        window.addEventListener("pointermove", onPointerMove, true);
        window.addEventListener("pointerup", endPan, true);
        window.addEventListener("pointercancel", endPan, true);
        root.addEventListener("contextmenu", function (event) {
            if (!readingMode) event.preventDefault();
        });
        root.addEventListener("wheel", function (event) {
            if (readingMode) return;
            event.preventDefault();
            var factor = event.deltaY > 0 ? 0.9 : 1.1;
            setScale(scale * factor, "custom", event.clientX, event.clientY);
        }, { passive: false });
        function onKeyDown(event) {
            if (event.code === "Space" && !(event.target && event.target.closest &&
                    event.target.closest("input, textarea, select"))) {
                spacePan = true;
                root.classList.add("is-space-pan");
            }
        }
        function onKeyUp(event) {
            if (event.code === "Space") {
                spacePan = false;
                root.classList.remove("is-space-pan");
            }
        }
        window.addEventListener("keydown", onKeyDown);
        window.addEventListener("keyup", onKeyUp);
        if (window.ResizeObserver) {
            resizeObserver = new ResizeObserver(function () {
                if (!page || destroyed || fitMode === "custom") return;
                scale = fitMode === "page" ? fitPageScale() : fitWidthScale();
                applyGeometry();
                renderCurrent();
            });
            resizeObserver.observe(root);
        }

        var self = {
            root: root,
            wrapper: wrapper,
            canvas: canvas,
            textLayer: textLayer,
            overlay: overlay,
            open: open,
            renderPage: function (target, options, signal) {
                if (options) currentTerms = (options.termsByPage &&
                    options.termsByPage[target]) || [];
                if (!doc) {
                    return open().then(function () {
                        return loadPage(target, options || {});
                    });
                }
                return loadPage(target, options || {});
            },
            goToPage: function (target, options) {
                return loadPage(target, options || {});
            },
            getPage: function () { return pageNumber; },
            getPageCount: function () { return pageCount; },
            getFitMode: function () { return fitMode; },
            getZoom: function () { return scale; },
            getZoomPercent: function () {
                if (!pageWidth) return 100;
                return Math.round(scale / fitWidthScale() * 100);
            },
            setZoom: function (value) {
                var rect = root.getBoundingClientRect();
                setScale(value, "custom", rect.left + rect.width / 2,
                    rect.top + rect.height / 2);
            },
            setZoomPercent: function (percent, clientX, clientY) {
                var base = fitWidthScale();
                var next = base * percent / 100;
                if (clientX === undefined) {
                    var rect = root.getBoundingClientRect();
                    clientX = rect.left + rect.width / 2;
                    clientY = rect.top + rect.height / 2;
                }
                setScale(next, "custom", clientX, clientY);
            },
            setZoomAt: function (value, clientX, clientY) {
                setScale(value, "custom", clientX, clientY);
            },
            fitWidth: function () { fit("width"); },
            fitPage: function () { fit("page"); },
            setFit: function (mode) { fit(mode === "page" ? "page" : "width"); },
            resetZoom: function () { fit("width"); },
            setZoomChangeHandler: function (handler) { zoomHandler = handler; },
            refreshHighlights: function (target, terms, signal) {
                return refreshHighlights(target, terms, signal);
            },
            setTransformForPage: function (target, value) {
                transformByPage[target] = value;
            },
            getTransformForPage: function (target) {
                return transformByPage[target];
            },
            setReadingMode: function (value) {
                readingMode = !!value;
                root.classList.toggle("is-reading", readingMode);
                if (readingMode) {
                    panX = 0;
                    panY = 0;
                    root.style.overflowY = "auto";
                    applyPan();
                } else {
                    root.style.overflowY = "";
                    applyPan();
                }
                applyGeometry();
                saveState();
            },
            saveState: saveState,
            cleanup: function () {
                if (destroyed) return;
                destroyed = true;
                cancelRender();
                if (resizeObserver) { resizeObserver.disconnect(); resizeObserver = null; }
                window.removeEventListener("pointermove", onPointerMove, true);
                window.removeEventListener("pointerup", endPan, true);
                window.removeEventListener("pointercancel", endPan, true);
                window.removeEventListener("keydown", onKeyDown);
                window.removeEventListener("keyup", onKeyUp);
                if (root.parentNode) root.parentNode.removeChild(root);
            },
        };
        self.destroy = self.cleanup;
        self.releaseBlob = function () {};

        return self;
    }

    function createRenderer(docId, fallbackFactory) {
        var fallback = null;
        var viewport = createViewport({
            docId: docId,
            container: document.getElementById("doc-text-" + docId),
            pdfUrl: "/api/documents/" + encodeURIComponent(docId) + "/preview.pdf",
            stateMode: "pdf",
            rootClass: "page-render-container",
            wrapperClass: "page-render-wrapper",
            canvasClass: "page-render-canvas",
            fitPageFactor: 0.9,
            onReadingMode: null,
            onError: function () {},
        });
        var self = {
            _vector: true,
            _fitMode: "width",
            _zoom: 1,
        };
        function useFallback() {
            if (!fallback) fallback = fallbackFactory();
            return fallback;
        }
        function delegate(name, args) {
            if (fallback) {
                if (typeof fallback[name] === "function") {
                    return fallback[name].apply(fallback, args || []);
                }
                return undefined;
            }
            if (!viewport || typeof viewport[name] !== "function") return undefined;
            return viewport[name].apply(viewport, args || []);
        }
        self.renderPage = function (pageNumber, options, signal) {
            if (fallback) return fallback.renderPage(pageNumber, options, signal);
            return viewport.renderPage(pageNumber, options, signal).catch(function () {
                useFallback();
                return fallback.renderPage(pageNumber, options, signal);
            });
        };
        self.getZoom = function () {
            return delegate("getZoom", []);
        };
        self.setZoom = function (value) { return delegate("setZoom", [value]); };
        self.setZoomAt = function (value, x, y) { return delegate("setZoomAt", [value, x, y]); };
        self.fitWidth = function () { return delegate("fitWidth", []); };
        self.fitPage = function () { return delegate("fitPage", []); };
        self.resetZoom = function () { return delegate("resetZoom", []); };
        self.setZoomChangeHandler = function (handler) {
            if (fallback) return fallback.setZoomChangeHandler(handler);
            return delegate("setZoomChangeHandler", [handler]);
        };
        self.setReadingMode = function (value) { return delegate("setReadingMode", [value]); };
        self.refreshHighlights = function (page, terms, signal) {
            return delegate("refreshHighlights", [page, terms, signal]);
        };
        self.setTransformForPage = function (page, value) {
            return delegate("setTransformForPage", [page, value]);
        };
        self.getTransformForPage = function (page) {
            return delegate("getTransformForPage", [page]);
        };
        self.releaseBlob = function () { return delegate("releaseBlob", []); };
        self.cleanup = function () {
            if (viewport) viewport.cleanup();
            if (fallback) fallback.cleanup();
        };
        self.getViewport = function () { return viewport; };
        return self;
    }

    window.DdsPdfViewport = {
        isEnabled: enabled,
        loadPdfJs: loadPdfJs,
        loadDocument: loadDocument,
        createViewport: createViewport,
        createRenderer: createRenderer,
    };
}());
