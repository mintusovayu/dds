/**
 * Document preview workspace: PDF/text/DWG mode routing, prefetch
 * events and embedded DWG lifecycle.
 */
(function () {
    "use strict";

    var controllers = Object.create(null);
    var railStates = Object.create(null);
    var compatibility = Object.create(null);

    function app() { return window.DDSApp || null; }

    function record(docId) {
        return app() && app().getDocumentRecord ? app().getDocumentRecord(docId) : null;
    }

    function panel(docId) {
        return document.querySelector('[data-panel-id="doc-' + CSS.escape(docId) + '"]');
    }

    function container(docId) {
        return document.getElementById("doc-dwg-" + docId);
    }

    function pageText(docId) {
        return document.getElementById("doc-text-" + docId);
    }

    function navHost(docId) {
        return document.getElementById("doc-nav-" + docId);
    }

    function clearViewerToolbar(docId) {
        var host = navHost(docId);
        if (host) host.innerHTML = "";
    }

    function renderDwgToolbar(docId) {
        var mode = (window.ViewModeManager && window.ViewModeManager.getMode(docId)) ||
            (record(docId) && record(docId).viewMode);
        if (mode !== "dwg") return;
        var preview = controllers[docId];
        var host = navHost(docId);
        if (!preview || !preview.meta || !host) return;
        preview.renderToolbar(host);
    }

    function modeButtons(docId) {
        var root = panel(docId);
        return root ? root.querySelectorAll("[data-view-mode]") : [];
    }

    function setPageCount(docId, count) {
        var root = panel(docId);
        if (!root) return;
        var value = root.querySelector("[data-doc-page-count]");
        if (value) value.textContent = String(count);
    }

    function restorePageCount(docId) {
        var root = panel(docId);
        if (!root) return;
        var value = root.querySelector("[data-doc-page-count]");
        if (value) {
            value.textContent = value.dataset.pdfPageCount ||
                value.textContent || "0";
        }
    }

    function markMode(docId, mode) {
        var rec = record(docId);
        if (rec) rec.viewMode = mode;
        var root = panel(docId);
        if (root) {
            root.classList.toggle("is-dwg-mode", mode === "dwg");
            root.classList.toggle("is-native-mode", mode === "native");
        }
        modeButtons(docId).forEach(function (button) {
            var active = button.dataset.viewMode === mode ||
                (button.dataset.viewMode === "native" && (mode === "dwg" || mode === "native"));
            button.classList.toggle("active", active);
        });
        if (app() && app().updateDocumentRecord) {
            app().updateDocumentRecord(docId, { viewMode: mode });
        }
    }

    function nativeContainer(docId) {
        return document.getElementById("doc-native-" + docId);
    }

    function showPdf(docId) {
        restorePageCount(docId);
        var text = pageText(docId);
        var dwg = container(docId);
        var native = nativeContainer(docId);
        if (text) text.hidden = false;
        if (dwg) dwg.hidden = true;
        if (native) native.hidden = true;
        if (window.DocumentLoader && window.DocumentLoader.refreshNavigation) {
            window.DocumentLoader.refreshNavigation(docId);
        }
        markMode(docId, (window.ViewModeManager && window.ViewModeManager.getMode(docId)) || "render");
    }

    function showNative(docId) {
        restorePageCount(docId);
        clearViewerToolbar(docId);
        var selected = window.DdsEditableFormat
            ? window.DdsEditableFormat.getSelected(docId) : null;
        if (selected && selected.kind === "file") {
            var selectedExt = String(selected.file.extension || selected.file.file_name || "").toLowerCase();
            if (/\.dwg$/.test(selectedExt)) { activateDwg(docId); return; }
            if (/\.pdf$/.test(selectedExt)) { showPdf(docId); return; }
        }
        var text = pageText(docId);
        var dwg = container(docId);
        var native = nativeContainer(docId);
        if (text) text.hidden = true;
        if (dwg) dwg.hidden = true;
        if (native) native.hidden = false;
        markMode(docId, "native");
        if (native && window.DdsNativePreview) {
            var rec = record(docId);
            window.DdsNativePreview.show(native, docId, rec && rec._abortController
                ? rec._abortController.signal : undefined);
        }
    }

    function showDwg(docId) {
        var text = pageText(docId);
        var dwg = container(docId);
        if (text) text.hidden = true;
        if (dwg) dwg.hidden = false;
        clearViewerToolbar(docId);
        markMode(docId, "dwg");
        renderDwgToolbar(docId);
    }

    function setDwgAvailable(docId, available) {
        modeButtons(docId).forEach(function (button) {
            if (button.dataset.viewMode !== "dwg") return;
            button.hidden = !available;
            button.disabled = !available;
            button.title = available ? "Показать DWG" : "DWG недоступен";
        });
    }

    function layersFromMeta(meta) {
        return (meta.layers || []).map(function (layer) {
            return {
                name: layer.name,
                color: layer.color,
                count: layer.entity_count || 0,
                visible: layer.visible !== false,
                opacity: 1,
                solo: false
            };
        });
    }

    function railKey(docId) {
        var source = window.DdsEditableFormat && window.DdsEditableFormat.getSourceQuery
            ? window.DdsEditableFormat.getSourceQuery(docId) : "";
        return source ? docId + ":" + source : docId;
    }

    function previewHasScene(docId) {
        var preview = window.DdsDwgPreview && window.DdsDwgPreview.get(docId);
        return !!(preview && preview.scene);
    }

    function updateRail(docId, layers, status) {
        // Layer state belongs to the selected editable file, not just the PDF.
        var key = railKey(docId);
        railStates[key] = { layers: layers || [], status: status || "ready" };
        if (window.DdsDocumentRail) {
            window.DdsDocumentRail.updateLayers(docId, layers, status);
        }
    }

    function getRailState(docId) {
        return railStates[railKey(docId)] || railStates[docId] || null;
    }

    function compatibilityPage(docId) {
        var rec = record(docId);
        return (rec && Number.isInteger(rec.page)) ? rec.page : 0;
    }

    function ensureCompatibility(docId, opts) {
        var page = (opts && Number.isInteger(opts.page))
            ? opts.page : compatibilityPage(docId);
        var layout = (opts && opts.layout) || "auto";
        var state = compatibility[docId];
        if (state && state.promise && state.page === page &&
                (state.layout === "auto" || layout === "auto" ||
                 state.layout === layout)) {
            return state.promise;
        }
        state = {ready: false, result: null, promise: null, page: page, layout: layout};
        compatibility[docId] = state;
        state.promise = window.DdsDwgClient.overlayCheck(docId, layout, page)
            .then(function (result) {
                state.result = Object.assign({}, result || {
                    compatible: false, crop: null, reason: "нет ответа"
                }, {page: page});
                state.ready = true;
                return state.result;
            }).catch(function () {
                state.result = {
                    compatible: false, crop: null, reason: "проверка недоступна", page: page
                };
                state.ready = true;
                return state.result;
            });
        return state.promise;
    }

    function getCompatibility(docId) {
        return compatibility[docId] || null;
    }

    function mountPreview(docId) {
        var target = container(docId);
        if (!target) return null;
        var rec = record(docId);
        var preview = window.DdsDwgPreview.mount(target, docId,
            (rec && rec.fileName) || "DWG", {
                pdfUrl: "/api/documents/" + encodeURIComponent(docId) + "/pages/" + encodeURIComponent((rec && rec.page) || 0) + "/render?render_rev=2",
                overlayResult: (function () {
                    var state = compatibility[docId];
                    var page = compatibilityPage(docId);
                    return state && state.page === page ? state.result : null;
                })(),
                overlayCheck: function (layout) {
                    if (!window.DdsDwgClient || !window.DdsDwgClient.overlayCheck) {
                        return Promise.resolve({compatible: false, layout: layout, crop: null, reason: "Проверка недоступна"});
                    }
                    return window.DdsDwgClient.overlayCheck(docId, layout, (rec && rec.page) || 0);
                },
                onLayers: function (layers, info) {
                    updateRail(docId, layers, "ready");
                    if (info && info.layout) {
                        var rec = record(docId);
                        if (rec) rec.dwgLayout = info.layout;
                    }
                },
                onMeta: function (meta) {
                    setDwgAvailable(docId, true);
                    updateRail(docId, layersFromMeta(meta), "ready");
                    if (getMode(docId) === "dwg") renderDwgToolbar(docId);
                },
                onScene: function () { setDwgAvailable(docId, true); },
                onFullscreen: function () { toggleFullscreen(docId); }
            });
        controllers[docId] = preview;
        return preview;
    }

    function activateDwg(docId) {
        if (!record(docId)) return false;
        var target = container(docId);
        if (!target) return false;
        var root = panel(docId);
        var wasActive = !target.hidden && !!root &&
            root.classList.contains("is-dwg-mode");
        showDwg(docId);
        var page = compatibilityPage(docId);
        var state = compatibility[docId];
        if (!controllers[docId] && (!state || !state.ready || state.page !== page)) {
            if (!state || state.page !== page) {
                ensureCompatibility(docId, {page: page});
                state = compatibility[docId];
            }
            target.innerHTML = '<div class="page-render-skeleton"></div>';
            state.promise.then(function () {
                if (controllers[docId]) return;
                if (getMode(docId) !== "dwg") return;
                if (compatibilityPage(docId) !== page) return;
                target.innerHTML = "";
                mountPreview(docId);
                var pending = controllers[docId];
                if (pending) pending.ensure();
            });
            return true;
        }
        if (!controllers[docId]) mountPreview(docId);
        var preview = controllers[docId];
        if (preview) {
            if (!preview.scene) preview.ensure();
            // Layer/solo/focus events call activateDwg too. Only fit when
            // actually entering DWG, not on every layer visibility change.
            if (!wasActive) {
                window.requestAnimationFrame(function () {
                    if (preview.scene) preview.fit();
                });
            }
        }
        return true;
    }

    function actionPreview(docId) {
        activateDwg(docId);
        return controllers[docId] || null;
    }

    function onLayerVisible(detail) {
        var preview = actionPreview(detail.docId);
        if (!preview) return;
        var apply = function () {
            var layer = preview.layers[detail.name];
            if (layer) preview.setLayerVisibility(detail.name, !layer.visible);
        };
        if (preview.layers[detail.name]) apply();
        else preview.ensure().then(apply);
    }

    function onLayerSolo(detail) {
        var preview = actionPreview(detail.docId);
        if (!preview) return;
        var apply = function () {
            if (preview.layers[detail.name]) preview.soloLayer(detail.name);
        };
        if (preview.layers[detail.name]) apply();
        else preview.ensure().then(apply);
    }

    function onLayerFocus(detail) {
        actionPreview(detail.docId);
    }

    function allLayers(docId) {
        var preview = actionPreview(docId);
        if (!preview) return;
        Object.keys(preview.layers).forEach(function (name) {
            preview.layers[name].visible = true;
        });
        preview.solo = null;
        preview.soloSnapshot = null;
        preview.publishLayers();
        preview.draw();
    }

    function resetLayers(docId) {
        var preview = actionPreview(docId);
        if (!preview || !preview.meta) return;
        preview._resetLayers(preview.meta.layers || []);
        preview.draw();
    }

    function toggleFullscreen(docId) {
        if (!app()) return;
        if (typeof app().enterFullscreen !== "function") return;
        var isFull = document.body.classList.contains("doc-fullscreen-active");
        if (isFull && app().exitFullscreen) app().exitFullscreen();
        else app().enterFullscreen(docId);
    }

    function ensurePrefetch(docId, opts) {
        if (!window.DdsDwgClient) return null;
        return window.DdsDwgClient.prefetch(docId, opts).then(function (scenePayload) {
            var meta = window.DdsDwgClient.getMeta(docId);
            if (meta) {
                setDwgAvailable(docId, true);
                if (!previewHasScene(docId)) {
                    updateRail(docId, layersFromMeta(meta), "ready");
                }
                ensureCompatibility(docId, {
                    layout: window.DdsDwgClient.defaultLayout(meta)
                });
            }
            return scenePayload;
        });
    }

    document.addEventListener("dds:dwg-meta", function (event) {
        var detail = event.detail || {};
        setDwgAvailable(detail.docId, true);
        if (getMode(detail.docId) === "dwg") renderDwgToolbar(detail.docId);
        // Meta may arrive before or after the card rail. Always publish it;
        // otherwise a late card render keeps the initial loading skeleton.
        if (detail.meta && !previewHasScene(detail.docId)) {
            updateRail(detail.docId, layersFromMeta(detail.meta), "ready");
        }
    });
    document.addEventListener("dds:dwg-status", function (event) {
        var detail = event.detail || {};
        if (detail.status === "unavailable") {
            setDwgAvailable(detail.docId, false);
            updateRail(detail.docId, [], "unavailable");
        } else if (detail.status === "error") {
            updateRail(detail.docId, [], "error");
        } else if (detail.status === "ready") {
            if (getMode(detail.docId) === "dwg") renderDwgToolbar(detail.docId);
        } else if (detail.status === "loading") {
            var current = railStates[detail.docId];
            if (!current || current.status !== "ready") {
                updateRail(detail.docId, [], "loading");
            }
        }
    });
    function onLayerOrderStart(detail) {
        var preview = actionPreview(detail.docId);
        if (preview) preview.beginLayerDrag();
    }

    function onLayerOrderPreview(detail) {
        var preview = actionPreview(detail.docId);
        if (!preview) return;
        preview.previewLayerOrder((detail.order || []).slice().reverse());
    }

    function onLayerOrderCommit(detail) {
        var preview = actionPreview(detail.docId);
        if (!preview) return;
        preview.commitLayerOrder((detail.order || []).slice().reverse());
    }

    function onLayerOrderCancel(detail) {
        var preview = actionPreview(detail.docId);
        if (!preview) return;
        preview.cancelLayerOrder();
    }

    document.addEventListener("dds:dwg-layer-order-start", function (event) {
        onLayerOrderStart(event.detail || {});
    });
    document.addEventListener("dds:dwg-layer-order-preview", function (event) {
        onLayerOrderPreview(event.detail || {});
    });
    document.addEventListener("dds:dwg-layer-order-commit", function (event) {
        onLayerOrderCommit(event.detail || {});
    });
    document.addEventListener("dds:dwg-layer-order-cancel", function (event) {
        onLayerOrderCancel(event.detail || {});
    });

    document.addEventListener("dds:dwg-layer-visible", function (event) {
        onLayerVisible(event.detail || {});
    });
    document.addEventListener("dds:dwg-layer-solo", function (event) {
        onLayerSolo(event.detail || {});
    });
    document.addEventListener("dds:dwg-layer-focus", function (event) {
        onLayerFocus(event.detail || {});
    });
    document.addEventListener("dds:dwg-all-layers", function (event) {
        allLayers((event.detail || {}).docId);
    });
    document.addEventListener("dds:dwg-reset-layers", function (event) {
        resetLayers((event.detail || {}).docId);
    });
    document.addEventListener("dds:dwg-open", function (event) {
        activateDwg((event.detail || {}).docId);
    });

    function onEditableSelection(docId) {
        // A different native file has a different geometry and PDF mapping.
        delete compatibility[docId];
        var selected = window.DdsEditableFormat
            ? window.DdsEditableFormat.getSelected(docId) : null;
        var ext = selected && selected.kind === "file"
            ? String(selected.file.extension || selected.file.file_name || "").toLowerCase()
            : "";
        if (/\.dwg$/.test(ext)) {
            setDwgAvailable(docId, true);
            if (window.DdsDwgClient && window.DdsDwgClient.clear) window.DdsDwgClient.clear();
            if (controllers[docId]) {
                controllers[docId].destroy();
                delete controllers[docId];
            }
            updateRail(docId, [], "loading");
            if (getMode(docId) === "dwg") {
                mountPreview(docId);
                var preview = controllers[docId];
                if (preview) preview.ensure();
            }
        } else {
            setDwgAvailable(docId, false);
            updateRail(docId, [], "unavailable");
            if (getMode(docId) === "dwg") showPdf(docId);
        }
        // Keep the Native tab in sync with the selected editable file.
        // Selecting another DOCX/XLSX while Native is open must re-render it.
        if (getMode(docId) === "native") {
            showNative(docId);
        }
    }

    function getMode(docId) {
        var rec = record(docId);
        return rec ? rec.viewMode : "render";
    }

    document.addEventListener("dds:native-page-count", function (event) {
        var detail = event.detail || {};
        if (detail.docId && Number(detail.pageCount) > 0) {
            setPageCount(detail.docId, detail.pageCount);
        }
    });

    document.addEventListener("dds:editable-select", function (event) {
        var detail = event.detail || {};
        if (detail.docId) onEditableSelection(detail.docId);
    });

    window.DdsWorkspace = {
        showNative: showNative,
        refreshForSelection: onEditableSelection,
        setNativeAvailable: function (docId, available) {
            modeButtons(docId).forEach(function (button) {
                if (button.dataset.viewMode !== "native") return;
                button.hidden = !available;
                if (window.DdsEditableFormat) {
                    window.DdsEditableFormat.updateButton(docId);
                } else {
                    button.disabled = !available;
                }
            });
        },
        activateDwg: activateDwg,
        showPdf: showPdf,
        showDwg: showDwg,
        setDwgAvailable: setDwgAvailable,
        ensurePrefetch: ensurePrefetch,
        ensureCompatibility: ensureCompatibility,
        getCompatibility: getCompatibility,
        toggleFullscreen: toggleFullscreen,
        getRailState: getRailState,
        updateRail: updateRail,
        destroy: function (docId) {
            if (window.DdsDwgPreview) window.DdsDwgPreview.destroy(docId);
            if (window.DdsDocumentRail) window.DdsDocumentRail.clearState(docId);
            delete controllers[docId];
            delete compatibility[docId];
            Object.keys(railStates).forEach(function (key) {
                if (key === docId || key.indexOf(docId + ":") === 0) {
                    delete railStates[key];
                }
            });
            window.DdsDwgClient && window.DdsDwgClient.cancel(docId);
        },
    };
}());
