/**
 * Read-only DWG viewer (Phase C MVP).
 *
 * The server owns extraction/caching; this module only renders the scene JSON
 * on a Canvas2D surface. It never writes DWG files.
 */
(function () {
    "use strict";

    var STATE = {
        overlay: null,
        canvas: null,
        ctx: null,
        scene: null,
        meta: null,
        layers: null,
        layout: "Model",
        selected: null,
        selectedList: [],
        view: null,
        controller: null,
        sceneController: null,
        docId: null,
        truncated: false,
        visibleTimer: null,
        entityMap: null,
        tileCache: null,
        tileCacheLimit: 64,
        tileCacheBytes: 0,
        tileCacheByteLimit: 32 * 1024 * 1024,
        underlayImages: null,
        underlayOrder: null,
        underlayBytes: 0,
        underlayByteLimit: 32 * 1024 * 1024,
        rasterImages: null,
        rasterOrder: null,
        rasterBytes: 0,
        underlayController: null,
        sceneWorker: null,
        sceneWorkerSeq: 0,
        sceneWorkerPending: null,
        sortedEntities: null,
        layerOrder: [],
        layerRank: Object.create(null),
        previewLayerOrder: null,
        dragLayerCache: null,
        sceneToken: 0,
        resizeObserver: null,
        interacting: false,
        interactionTimer: null,
        unsupported: 0,
        staticCanvas: null,
        staticKey: "",
        staticView: null,
        staticInteracting: false,
        hitIndex: null,
        perf: { staticMs: 0, staticCount: 0, drawMs: 0, drawCount: 0, lastEntities: 0 },
        sceneRevision: 0,
        layerRevision: 0,
        drag: null,
        tool: "select",
        plotStyle: "color",
        plotStyles: {},
        viewportClips: {},
        viewportScales: {},
        layerAci: {},
        ctbName: "",
        calibrationFactor: 1,
        calibrationActive: false,
        calibrationDialog: null,
        drawScheduled: false,
        ruler: { start: null, end: null, preview: null },
        keyHandler: null
    };

    function _offscreen(width, height) {
        if (window.OffscreenCanvas) return new OffscreenCanvas(width, height);
        var canvas = document.createElement("canvas");
        canvas.width = width;
        canvas.height = height;
        return canvas;
    }

    function _el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function _close() {
        STATE.sceneToken += 1;
        _closeCalibrationDialog();
        if (STATE.controller) STATE.controller.abort();
        if (STATE.sceneController) STATE.sceneController.abort();
        if (STATE.underlayController) STATE.underlayController.abort();
        if (STATE.sceneWorker) {
            STATE.sceneWorker.terminate();
            STATE.sceneWorker = null;
            STATE.sceneWorkerPending = null;
        }
        if (STATE.visibleTimer) clearTimeout(STATE.visibleTimer);
        if (STATE.interactionTimer) clearTimeout(STATE.interactionTimer);
        if (STATE.resizeObserver) STATE.resizeObserver.disconnect();
        STATE.resizeObserver = null;
        if (STATE.keyHandler) window.removeEventListener("keydown", STATE.keyHandler);
        STATE.keyHandler = null;
        if (STATE.overlay) STATE.overlay.remove();
        STATE.overlay = null;
        STATE.canvas = null;
        STATE.ctx = null;
        STATE.scene = null;
        STATE.meta = null;
        STATE.entityMap = null;
        STATE.tileCache = null;
        if (STATE.underlayImages) {
            Object.keys(STATE.underlayImages).forEach(function (key) {
                var image = STATE.underlayImages[key];
                if (image && image.bitmap && image.bitmap.close) image.bitmap.close();
            });
        }
        if (STATE.rasterImages) {
            Object.keys(STATE.rasterImages).forEach(function (key) {
                var image = STATE.rasterImages[key];
                if (image && image.bitmap && image.bitmap.close) image.bitmap.close();
            });
        }
        STATE.rasterImages = null;
        STATE.rasterOrder = null;
        STATE.rasterBytes = 0;
        STATE.underlayImages = null;
        STATE.underlayOrder = null;
        STATE.underlayBytes = 0;
        STATE.underlayController = null;
        STATE.tileCacheBytes = 0;
        STATE.sortedEntities = null;
        STATE.hitIndex = null;
        STATE.layerOrder = [];
        STATE.layerRank = Object.create(null);
        STATE.previewLayerOrder = null;
        STATE.dragLayerCache = null;
        STATE.layers = null;
        STATE.selected = null;
        STATE.selectedList = [];
        STATE.controller = null;
        STATE.sceneController = null;
        STATE.docId = null;
    }

    function _api(docId, suffix) {
        var base = "/api/documents/" + encodeURIComponent(docId) + "/dwg/" + suffix;
        var source = window.DdsEditableFormat && window.DdsEditableFormat.getSourceQuery
            ? window.DdsEditableFormat.getSourceQuery(docId) : "";
        if (!source) return base;
        return base + (base.indexOf("?") >= 0 ? "&" : "?") + source;
    }

    function _sceneWorker() {
        if (STATE.sceneWorker) return STATE.sceneWorker;
        STATE.sceneWorker = new Worker("/static/js/dwg_scene_worker.js");
        STATE.sceneWorkerPending = Object.create(null);
        STATE.sceneWorker.onmessage = function (event) {
            var message = event.data || {};
            var pending = STATE.sceneWorkerPending[message.id];
            if (!pending) return;
            delete STATE.sceneWorkerPending[message.id];
            if (message.error) pending.reject(new Error(message.error));
            else pending.resolve(message.data);
        };
        STATE.sceneWorker.onerror = function () {
            var pending = STATE.sceneWorkerPending || {};
            Object.keys(pending).forEach(function (id) {
                pending[id].reject(new Error("scene worker failed"));
            });
            STATE.sceneWorkerPending = Object.create(null);
        };
        return STATE.sceneWorker;
    }

    function _fetchSceneJson(url, signal) {
        if (!window.Worker) return _fetchJson(url, signal);
        var worker = _sceneWorker();
        var id = ++STATE.sceneWorkerSeq;
        return new Promise(function (resolve, reject) {
            function finish(error, data) {
                var pending = STATE.sceneWorkerPending[id];
                if (!pending) return;
                delete STATE.sceneWorkerPending[id];
                if (signal) signal.removeEventListener("abort", onAbort);
                if (error) reject(error); else resolve(data);
            }
            function onAbort() {
                finish(new DOMException("Aborted", "AbortError"));
            }
            function cleanup() {
                if (signal) signal.removeEventListener("abort", onAbort);
            }
            STATE.sceneWorkerPending[id] = {
                resolve: function (data) { cleanup(); resolve(data); },
                reject: function (error) { cleanup(); reject(error); }
            };
            if (signal) {
                if (signal.aborted) { onAbort(); return; }
                signal.addEventListener("abort", onAbort, { once: true });
            }
            worker.postMessage({ id: id, url: url });
        });
    }

    function _fetchJson(url, signal) {
        return fetch(url, { credentials: "same-origin", signal: signal }).then(function (response) {
            if (!response.ok) {
                return response.text().then(function (body) {
                    throw new Error(body || ("HTTP " + response.status));
                });
            }
            return response.json();
        });
    }

    function _plausibleExtents(values) {
        if (!values || values.length !== 6) return false;
        for (var i = 0; i < values.length; i++) {
            if (!isFinite(values[i]) || Math.abs(values[i]) >= 1e30) return false;
        }
        return values[0] <= values[3] && values[1] <= values[4] && values[2] <= values[5];
    }

    function _extents(scene) {
        var values = scene.extents;
        if (!_plausibleExtents(values)) {
            values = null;
            scene.entities.forEach(function (entity) {
                var bbox = entity.bbox;
                if (!bbox || bbox.length !== 6 || !_plausibleExtents(bbox)) return;
                if (!values) {
                    values = [bbox[0], bbox[1], bbox[2], bbox[3], bbox[4], bbox[5]];
                } else {
                    values[0] = Math.min(values[0], bbox[0]);
                    values[1] = Math.min(values[1], bbox[1]);
                    values[2] = Math.min(values[2], bbox[2]);
                    values[3] = Math.max(values[3], bbox[3]);
                    values[4] = Math.max(values[4], bbox[4]);
                    values[5] = Math.max(values[5], bbox[5]);
                }
            });
        }
        if (!values) values = [0, 0, 0, 1, 1, 0];
        var width = Math.max(1e-9, values[3] - values[0]);
        var height = Math.max(1e-9, values[4] - values[1]);
        return { minX: values[0], minY: values[1], width: width, height: height };
    }

    function _fit() {
        if (!STATE.canvas || !STATE.scene) return;
        var ext = _extents(STATE.scene);
        var width = STATE.canvas.clientWidth;
        var height = STATE.canvas.clientHeight;
        var scale = Math.min(width / ext.width, height / ext.height) * 0.9;
        if (!isFinite(scale) || scale <= 0) scale = 1;
        STATE.view = {
            scale: scale,
            ox: width / 2 - (ext.minX + ext.width / 2) * scale,
            oy: height / 2 + (ext.minY + ext.height / 2) * scale
        };
        _draw();
        if (STATE.truncated) _scheduleVisible();
    }

    function _screen(point) {
        return [point[0] * STATE.view.scale + STATE.view.ox,
            -point[1] * STATE.view.scale + STATE.view.oy];
    }

    function _eventPoint(event, canvas) {
        var rect = canvas.getBoundingClientRect();
        var sx = rect.width ? canvas.clientWidth / rect.width : 1;
        var sy = rect.height ? canvas.clientHeight / rect.height : 1;
        if (typeof event.offsetX === "number") {
            return [event.offsetX, event.offsetY];
        }
        return [(event.clientX - rect.left) * sx, (event.clientY - rect.top) * sy];
    }

    function _zoomAt(factor, anchorX, anchorY) {
        if (!STATE.view) return;
        var x = anchorX === undefined ? STATE.canvas.clientWidth / 2 : anchorX;
        var y = anchorY === undefined ? STATE.canvas.clientHeight / 2 : anchorY;
        var next = window.DDSDwgZoomMath.anchor(STATE.view, factor, x, y);
        STATE.view.scale = next.scale;
        STATE.view.ox = next.ox;
        STATE.view.oy = next.oy;
        _draw();
        _scheduleVisible();
    }

    function _layerState(entity) {
        var layer = STATE.layers && STATE.layers[entity.layer];
        return layer || { checked: true, opacity: 1 };
    }

    function _visible(entity) {
        if (entity && entity.visible === false) return false;
        var layer = _layerState(entity);
        if (!layer.checked) return false;
        if (STATE.paperMode && layer.plottable === false) return false;
        return true;
    }

    function _entityKey(entity) {
        var handle = String(entity.handle || "");
        if (handle && handle !== "Handle(0)") return handle;
        var bbox = entity.bbox ? entity.bbox.join(",") : "";
        var path = (entity.block_path || []).join("/");
        var anchor = entity.geometry && entity.geometry.anchor
            ? entity.geometry.anchor.join(",") : "";
        return "anon:" + handle + ":" + path + ":" + bbox + ":" + anchor;
    }

    function _entityAci(entity) {
        if (!entity) return null;
        var aci = entity.aci;
        if (aci === null || aci === undefined || aci === 0 || aci === 256) {
            aci = STATE.layerAci[entity.layer];
        }
        return aci === null || aci === undefined ? null : aci;
    }

    function _plotLineweight(entity, fallback) {
        var style = _ctbStyle(_entityAci(entity));
        if (style && Number(style.lineweight) > 0) return Number(style.lineweight);
        return fallback === undefined ? entity.lineweight : fallback;
    }

    function _ctbStyle(aci) {
        if (STATE.plotStyle !== "ctb" || !STATE.plotStyles) return null;
        return STATE.plotStyles[String(aci)] || null;
    }

    function _displayColor(color, alpha, aci) {
        var value = String(color || "#000000");
        var style = _ctbStyle(aci);
        if (style && style.color) {
            value = "rgb(" + style.color[0] + "," + style.color[1] + "," + style.color[2] + ")";
        }
        var matchStyle = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(value);
        if (style && style.grayscale && /^rgb\(/.test(value)) {
            var rgb = value.match(/\d+/g) || [0, 0, 0];
            var grayValue = Math.round(0.2126 * Number(rgb[0]) + 0.7152 * Number(rgb[1]) + 0.0722 * Number(rgb[2]));
            value = "rgb(" + grayValue + "," + grayValue + "," + grayValue + ")";
        }
        if (STATE.plotStyle === "mono") return "#111827";
        if (STATE.plotStyle === "gray" && matchStyle) {
            var r0 = parseInt(matchStyle[1], 16), g0 = parseInt(matchStyle[2], 16), b0 = parseInt(matchStyle[3], 16);
            var gray = Math.round(0.2126 * r0 + 0.7152 * g0 + 0.0722 * b0);
            if (STATE.paperMode && gray > 180) gray = 235 - gray;
            return "rgb(" + gray + "," + gray + "," + gray + ")";
        }
        if (!STATE.paperMode) return value;
        var match = matchStyle;
        if (!match) return value;
        var r = parseInt(match[1], 16), g = parseInt(match[2], 16), b = parseInt(match[3], 16);
        var luminance = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
        if (luminance > 0.72) {
            if (alpha) return luminance > 0.9 ? "rgba(255, 255, 255, 1)" : "rgba(30, 41, 59, 0.55)";
            return "#1e293b";
        }
        return value;
    }

    function _loadPlotStyles(select) {
        fetch("/api/dwg/plotstyles", { credentials: "same-origin" }).then(function (response) {
            if (!response.ok) return null;
            return response.json();
        }).then(function (payload) {
            if (!payload || !payload.available || !payload.styles) return;
            var map = {};
            payload.styles.forEach(function (style) {
                if (style && style.aci !== undefined) map[String(style.aci)] = style;
            });
            STATE.plotStyles = map;
            STATE.ctbName = payload.name || "CTB/STB";
            STATE.staticKey = "";
            _draw();
            if (select) {
                var option = document.createElement("option");
                option.value = "ctb";
                option.textContent = "CTB/STB: " + STATE.ctbName;
                select.appendChild(option);
                select.title = "Plot style: встроенный или " + STATE.ctbName;
            }
        }).catch(function () { /* optional feature */ });
    }

    function _viewportClip(entity) {
        if (!STATE.paperMode || !entity || !entity.handle) return null;
        var match = /^vp(\d+):/.exec(entity.handle);
        return match ? STATE.viewportClips[match[1]] || null : null;
    }

    function _drawEntity(ctx, entity, lineweight) {
        if (!window.DDSDwgRender) return;
        window.DDSDwgRender.drawEntity(
            ctx, STATE, entity, lineweight, _screen, _displayColor, _entityAci,
            _plotLineweight, _viewportClip, window.DDSDwgHatch && window.DDSDwgHatch.draw
        );
    }

    function _markInteracting() {
        STATE.interacting = true;
        if (STATE.interactionTimer) clearTimeout(STATE.interactionTimer);
        STATE.interactionTimer = setTimeout(function () {
            STATE.interacting = false;
            STATE.interactionTimer = null;
            if (STATE.staticInteracting) STATE.staticKey = "";
            _draw();
        }, 180);
    }

    function _draw() {
        if (STATE.drawScheduled) return;
        STATE.drawScheduled = true;
        var schedule = window.requestAnimationFrame || function (callback) {
            return setTimeout(callback, 16);
        };
        schedule(function () {
            STATE.drawScheduled = false;
            _drawNow();
        });
    }

    function _drawRasterImages(ctx) {
        if (!STATE.rasterImages || !STATE.sortedEntities) return;
        for (var index = 0; index < STATE.sortedEntities.length; index += 1) {
            var entity = STATE.sortedEntities[index];
            if (entity.kind !== "IMAGE" || !_visible(entity)) continue;
            var image = STATE.rasterImages[entity.handle];
            if (!image || !image.bitmap || !entity.geometry || !entity.geometry.points) continue;
            var points = entity.geometry.points;
            if (points.length < 4) continue;
            var p0 = _screen(points[0]);
            var p1 = _screen(points[1]);
            var p3 = _screen(points[3]);
            var width = image.bitmap.width;
            var height = image.bitmap.height;
            if (!width || !height) continue;
            ctx.save();
            ctx.beginPath();
            points.forEach(function (point, pointIndex) {
                var value = _screen(point);
                if (pointIndex === 0) ctx.moveTo(value[0], value[1]);
                else ctx.lineTo(value[0], value[1]);
            });
            ctx.closePath();
            ctx.clip();
            ctx.transform(
                (p1[0] - p0[0]) / width, (p1[1] - p0[1]) / width,
                (p3[0] - p0[0]) / height, (p3[1] - p0[1]) / height,
                p0[0], p0[1]
            );
            ctx.drawImage(image.bitmap, 0, 0, width, height);
            ctx.restore();
        }
    }

    function _clipScene(ctx) {
        var clip = STATE.paperMode && STATE.scene.clip && STATE.scene.clip.points;
        if (STATE.paperMode && clip && clip.length >= 3) {
            ctx.save();
            ctx.beginPath();
            clip.forEach(function (point, index) {
                var screen = _screen(point);
                if (index === 0) ctx.moveTo(screen[0], screen[1]);
                else ctx.lineTo(screen[0], screen[1]);
            });
            ctx.closePath();
            ctx.clip();
            return true;
        }
        if (STATE.paperMode && STATE.scene.extents) {
            var ext = STATE.scene.extents;
            var c0 = _screen([ext[0], ext[1]]);
            var c1 = _screen([ext[3], ext[4]]);
            ctx.save();
            ctx.beginPath();
            ctx.rect(Math.min(c0[0], c1[0]), Math.min(c0[1], c1[1]),
                Math.abs(c1[0] - c0[0]), Math.abs(c1[1] - c0[1]));
            ctx.clip();
            return true;
        }
        return false;
    }

    function _drawLayerBase(ctx, width, height) {
        if (STATE.paperMode) {
            ctx.fillStyle = "#ffffff";
            ctx.fillRect(0, 0, width, height);
            _drawUnderlays(ctx);
        }
        _drawRasterImages(ctx);
    }

    function _buildLayerDragCache() {
        if (!STATE.scene || !STATE.canvas || !STATE.view) return null;
        var width = STATE.canvas.clientWidth;
        var height = STATE.canvas.clientHeight;
        var dpr = window.devicePixelRatio || 1;
        var cache = { width: width, height: height, dpr: dpr, base: null, layers: Object.create(null) };
        var base = _offscreen(Math.round(width * dpr), Math.round(height * dpr));
        var baseCtx = base.getContext("2d");
        baseCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
        baseCtx.clearRect(0, 0, width, height);
        _drawLayerBase(baseCtx, width, height);
        cache.base = base;
        var byLayer = Object.create(null);
        var order = _orderForDraw().slice();
        var entities = STATE.sortedEntities || STATE.scene.entities || [];
        var visible = _visibleBbox();
        entities.forEach(function (entity) {
            if (!entity || !entity.layer || entity.kind === "VIEWPORT") return;
            if (!_visible(entity)) return;
            if (visible && entity.bbox &&
                !(entity.bbox[0] <= visible[2] && entity.bbox[3] >= visible[0] &&
                    entity.bbox[1] <= visible[3] && entity.bbox[4] >= visible[1])) return;
            (byLayer[entity.layer] || (byLayer[entity.layer] = [])).push(entity);
            if (order.indexOf(entity.layer) < 0) order.push(entity.layer);
        });
        order.forEach(function (name) {
            var layer = STATE.layers && STATE.layers[name];
            var canvas = _offscreen(Math.round(width * dpr), Math.round(height * dpr));
            var ctx = canvas.getContext("2d");
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
            ctx.clearRect(0, 0, width, height);
            var clipped = _clipScene(ctx);
            var opacity = layer && layer.opacity !== undefined ? layer.opacity : 1;
            (byLayer[name] || []).forEach(function (entity) {
                ctx.globalAlpha = opacity;
                var lw = String(entity.kind || "").indexOf("PROXY_") === 0 ? 0.13 : entity.lineweight;
                _drawEntity(ctx, entity, _plotLineweight(entity, lw));
            });
            ctx.globalAlpha = 1;
            if (clipped) ctx.restore();
            cache.layers[name] = canvas;
        });
        return cache;
    }

    function _beginLayerDrag() {
        if (!STATE.dragLayerCache) STATE.dragLayerCache = _buildLayerDragCache();
    }

    function _normaliseLayerOrder(order) {
        var existing = (_orderForDraw() || []).slice();
        var seen = Object.create(null);
        var next = [];
        (order || []).forEach(function (name) {
            if (typeof name === "string" && existing.indexOf(name) >= 0 && !seen[name]) {
                seen[name] = true;
                next.push(name);
            }
        });
        existing.forEach(function (name) {
            if (!seen[name]) next.push(name);
        });
        return next;
    }

    function _previewLayerOrder(order) {
        if (!STATE.scene) return;
        STATE.previewLayerOrder = _normaliseLayerOrder(order);
        if (!STATE.dragLayerCache) STATE.dragLayerCache = _buildLayerDragCache();
        STATE.layerRevision += 1;
        _draw();
    }

    function _commitLayerOrder(order) {
        STATE.layerOrder = _normaliseLayerOrder(order);
        STATE.previewLayerOrder = null;
        STATE.dragLayerCache = null;
        STATE.layerRank = Object.create(null);
        STATE.layerOrder.forEach(function (name, index) { STATE.layerRank[name] = index; });
        STATE.layerRevision += 1;
        STATE.staticKey = "";
        _resortEntities();
        _refreshLayerOrderPanel();
        _draw();
    }

    function _cancelLayerOrder() {
        STATE.previewLayerOrder = null;
        STATE.dragLayerCache = null;
        STATE.layerRevision += 1;
        STATE.staticKey = "";
        _draw();
        _refreshLayerOrderPanel();
    }

    function _compositeLayerDragCache(ctx, width, height) {
        var cache = STATE.dragLayerCache;
        if (!cache || cache.width !== width || cache.height !== height) return false;
        ctx.drawImage(cache.base, 0, 0, width, height);
        _normaliseLayerOrder(_orderForDraw()).forEach(function (name) {
            var canvas = cache.layers[name];
            if (canvas) ctx.drawImage(canvas, 0, 0, width, height);
        });
        return true;
    }

    function _renderStatic(width, height, dpr) {
        var renderStarted = performance.now();
        if (!STATE.staticCanvas) {
            STATE.staticCanvas = _offscreen(Math.round(width * dpr), Math.round(height * dpr));
        }
        var target = STATE.staticCanvas;
        if (target.width !== Math.round(width * dpr) ||
            target.height !== Math.round(height * dpr)) {
            target.width = Math.round(width * dpr);
            target.height = Math.round(height * dpr);
        }
        var ctx = target.getContext("2d");
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, width, height);
        if (STATE.paperMode) {
            ctx.fillStyle = "#ffffff";
            ctx.fillRect(0, 0, width, height);
            _drawUnderlays(ctx);
        }
        _drawRasterImages(ctx);
        var clip = STATE.paperMode && STATE.scene.clip && STATE.scene.clip.points;
        var clipped = false;
        if (STATE.paperMode && clip && clip.length >= 3) {
            ctx.save();
            ctx.beginPath();
            clip.forEach(function (point, index) {
                var screen = _screen(point);
                if (index === 0) ctx.moveTo(screen[0], screen[1]);
                else ctx.lineTo(screen[0], screen[1]);
            });
            ctx.closePath();
            ctx.clip();
            clipped = true;
        } else if (STATE.paperMode && STATE.scene.extents) {
            var ext = STATE.scene.extents;
            var c0 = _screen([ext[0], ext[1]]);
            var c1 = _screen([ext[3], ext[4]]);
            ctx.save();
            ctx.beginPath();
            ctx.rect(Math.min(c0[0], c1[0]), Math.min(c0[1], c1[1]),
                Math.abs(c1[0] - c0[0]), Math.abs(c1[1] - c0[1]));
            ctx.clip();
            clipped = true;
        }
        var viewBounds = _visibleBbox();
        var entities = (STATE.sortedEntities || STATE.scene.entities).filter(function (entity) {
            if (!_visible(entity)) return false;
            if (STATE.interacting &&
                (entity.kind === "TEXT" || entity.kind === "MTEXT" || entity.kind === "ATTRIB" ||
                    entity.fill_pattern)) return false;
            if (!viewBounds || !entity.bbox) return true;
            return entity.bbox[0] <= viewBounds[2] && entity.bbox[3] >= viewBounds[0] &&
                entity.bbox[1] <= viewBounds[3] && entity.bbox[4] >= viewBounds[1];
        });
        entities.forEach(function (entity) {
            if (entity.kind === "VIEWPORT") return;
            var layer = _layerState(entity);
            ctx.globalAlpha = layer.opacity === undefined ? 1 : layer.opacity;
            var lw = String(entity.kind || "").indexOf("PROXY_") === 0 ? 0.13 : entity.lineweight;
            _drawEntity(ctx, entity, _plotLineweight(entity, lw));
        });
        ctx.globalAlpha = 1;
        if (clipped) ctx.restore();
        STATE.staticView = STATE.view ? {
            scale: STATE.view.scale,
            ox: STATE.view.ox,
            oy: STATE.view.oy
        } : null;
        STATE.perf.staticMs = performance.now() - renderStarted;
        STATE.staticInteracting = STATE.interacting;
        STATE.perf.staticCount += 1;
        STATE.perf.lastEntities = (STATE.scene && STATE.scene.entities || []).length;
        window.DDSDwgPerf = STATE.perf;
    }

    function _drawNow() {
        if (!STATE.ctx || !STATE.canvas || !STATE.scene || !STATE.view) return;
        var drawStarted = performance.now();
        var ctx = STATE.ctx;
        var dpr = window.devicePixelRatio || 1;
        var width = STATE.canvas.clientWidth;
        var height = STATE.canvas.clientHeight;
        if (STATE.canvas.width !== Math.round(width * dpr) ||
            STATE.canvas.height !== Math.round(height * dpr)) {
            STATE.canvas.width = Math.round(width * dpr);
            STATE.canvas.height = Math.round(height * dpr);
            STATE.staticKey = "";
        }
        STATE.paperMode = STATE.layout !== "Model";
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, width, height);
        var previewed = false;
        if (STATE.previewLayerOrder && STATE.dragLayerCache) {
            previewed = _compositeLayerDragCache(ctx, width, height);
        }
        if (!previewed) {
            var key = [
                width, height, dpr, STATE.view.scale,
                STATE.sceneRevision, STATE.layerRevision, STATE.paperMode,
                STATE.plotStyle
            ].join("|");
            if (key !== STATE.staticKey) {
                _renderStatic(width, height, dpr);
                STATE.staticKey = key;
            }
            if (STATE.staticCanvas) {
                var dx = 0;
                var dy = 0;
                if (STATE.staticView) {
                    dx = STATE.view.ox - STATE.staticView.ox;
                    dy = STATE.view.oy - STATE.staticView.oy;
                }
                ctx.drawImage(STATE.staticCanvas, dx, dy, width, height);
            }
        }
        _drawRuler(ctx);
        STATE.perf.drawMs = performance.now() - drawStarted;
        STATE.perf.drawCount += 1;
        window.DDSDwgPerf = STATE.perf;
        if (STATE.selected) {
            var bbox = STATE.selected.bbox;
            if (bbox) {
                var a = _screen([bbox[0], bbox[1]]);
                var b = _screen([bbox[3], bbox[4]]);
                ctx.strokeStyle = "#ffd166";
                ctx.lineWidth = 2;
                ctx.strokeRect(Math.min(a[0], b[0]) - 3, Math.min(a[1], b[1]) - 3,
                    Math.abs(b[0] - a[0]) + 6, Math.abs(b[1] - a[1]) + 6);
            }
        }
    }

    function _worldAt(clientX, clientY) {
        var rect = STATE.canvas.getBoundingClientRect();
        return [
            (clientX - rect.left - STATE.view.ox) / STATE.view.scale,
            (STATE.view.oy - (clientY - rect.top)) / STATE.view.scale
        ];
    }

    function _formatDistance(value) {
        return window.DDSDwgRuler ? window.DDSDwgRuler.formatDistance(value) : value.toFixed(2);
    }

    function _unitLabel() {
        return window.DDSDwgRuler ? window.DDSDwgRuler.unitLabel(STATE) : "ед.";
    }

    function _rulerMeasurement() {
        return window.DDSDwgRuler ? window.DDSDwgRuler.measurement(STATE) : null;
    }

    function _rulerText() {
        return window.DDSDwgRuler ? window.DDSDwgRuler.text(STATE) : "";
    }

    function _drawRuler(ctx) {
        if (window.DDSDwgRuler) window.DDSDwgRuler.draw(ctx, STATE, _screen);
    }

    function _closeCalibrationDialog() {
        if (STATE.calibrationDialog) {
            STATE.calibrationDialog.remove();
            STATE.calibrationDialog = null;
        }
    }

    function _updateCalibrationReset() {
        if (!STATE.overlay) return;
        var button = STATE.overlay.querySelector('[data-dwg-action="reset-calibration"]');
        if (!button) return;
        button.disabled = !STATE.calibrationActive;
        button.title = STATE.calibrationActive
            ? "Сбросить калибровку (коэффициент ×" + _formatDistance(STATE.calibrationFactor) + ")"
            : "Калибровка не задана";
    }

    function _resetCalibration() {
        STATE.calibrationFactor = 1;
        STATE.calibrationActive = false;
        _draw();
        _updateToolHint();
        _updateCalibrationReset();
    }

    function _openCalibrationDialog() {
        var measurement = _rulerMeasurement();
        if (!measurement || !(measurement.baseDistance > 0)) return;
        _closeCalibrationDialog();
        var backdrop = _el("div", "dwg-viewer__calibration");
        var card = _el("div", "dwg-viewer__calibration-card");
        card.appendChild(_el("h3", "dwg-viewer__calibration-title", "Калибровка масштаба"));
        card.appendChild(_el(
            "p",
            "dwg-viewer__calibration-hint",
            "Фактическое расстояние между точками, " + _unitLabel()
        ));
        var input = document.createElement("input");
        input.type = "number";
        input.min = "0";
        input.step = "any";
        input.className = "dwg-viewer__calibration-input";
        input.value = _formatDistance(measurement.baseDistance);
        card.appendChild(input);
        var error = _el("p", "dwg-viewer__calibration-error");
        card.appendChild(error);
        var actions = _el("div", "dwg-viewer__calibration-actions");
        var cancel = _el("button", "dwg-viewer__button", "Отмена");
        cancel.type = "button";
        var apply = _el("button", "dwg-viewer__button dwg-viewer__button--primary", "Применить");
        apply.type = "button";
        actions.appendChild(cancel);
        actions.appendChild(apply);
        card.appendChild(actions);
        backdrop.appendChild(card);
        STATE.overlay.appendChild(backdrop);
        STATE.calibrationDialog = backdrop;
        function confirm() {
            var actual = Number(String(input.value).replace(",", "."));
            if (!isFinite(actual) || actual <= 0) {
                error.textContent = "Введите положительное число";
                input.focus();
                return;
            }
            STATE.calibrationFactor = actual / measurement.baseDistance;
            STATE.calibrationActive = true;
            _closeCalibrationDialog();
            _draw();
            _updateToolHint();
            _updateCalibrationReset();
        }
        cancel.addEventListener("click", _closeCalibrationDialog);
        apply.addEventListener("click", confirm);
        input.addEventListener("keydown", function (event) {
            if (event.key === "Enter") {
                event.preventDefault();
                confirm();
            } else if (event.key === "Escape") {
                event.preventDefault();
                _closeCalibrationDialog();
            }
        });
        input.focus();
        input.select();
    }

    function _clearRuler() {
        STATE.ruler = { start: null, end: null, preview: null };
        _draw();
        _updateToolHint();
    }

    function _updateToolHint() {
        var hint = STATE.overlay && STATE.overlay.querySelector(".dwg-viewer__tool-hint");
        if (!hint) return;
        var text = "ЛКМ — выбрать · H — панорама · M — линейка";
        if (STATE.tool === "ruler") {
            if (STATE.ruler.start && STATE.ruler.end) {
                text = "Линейка: " + _rulerText() + " · Esc — сброс";
            } else {
                text = STATE.ruler.start
                    ? "Линейка: укажите вторую точку · Esc — сброс"
                    : "Линейка: укажите первую точку · Esc — сброс";
            }
        } else if (STATE.tool === "calibrate") {
            if (STATE.ruler.start && STATE.ruler.end) {
                text = "Калибровка: коэффициент ×" + _formatDistance(STATE.calibrationFactor);
            } else {
                text = STATE.ruler.start
                    ? "Калибровка: укажите вторую точку"
                    : "Калибровка: укажите первую точку";
            }
        } else if (STATE.tool === "pan") {
            text = "Панорама: перетаскивайте чертёж";
        }
        if (STATE.truncated) text += " · показано частично (лимит)";
        if (STATE.unsupported > 0) text += " · неподдержано: " + STATE.unsupported;
        hint.textContent = text;
    }

    function _setTool(tool) {
        STATE.tool = tool === "pan" || tool === "ruler" || tool === "calibrate" ? tool : "select";
        STATE.drag = null;
        if (STATE.tool !== "ruler" && STATE.tool !== "calibrate") {
            STATE.ruler = { start: null, end: null, preview: null };
        }
        if (STATE.canvas) {
            STATE.canvas.style.cursor = STATE.tool === "pan" ? "grab"
                : (STATE.tool === "ruler" || STATE.tool === "calibrate" ? "crosshair" : "default");
        }
        if (STATE.overlay) {
            STATE.overlay.querySelectorAll("[data-dwg-tool]").forEach(function (button) {
                button.classList.toggle("is-active", button.getAttribute("data-dwg-tool") === STATE.tool);
            });
        }
        _updateToolHint();
        _updateCalibrationReset();
        _draw();
    }

    function _buildHitIndex(entities) {
        if (!entities || !entities.length) return null;
        var extents = STATE.scene && STATE.scene.extents;
        var minX, minY, maxX, maxY;
        if (extents && extents.length === 6) {
            minX = extents[0]; minY = extents[1]; maxX = extents[3]; maxY = extents[4];
        } else {
            minX = Infinity; minY = Infinity; maxX = -Infinity; maxY = -Infinity;
            entities.forEach(function (entity) {
                if (!entity.bbox || entity.bbox.length !== 6) return;
                minX = Math.min(minX, entity.bbox[0]); minY = Math.min(minY, entity.bbox[1]);
                maxX = Math.max(maxX, entity.bbox[3]); maxY = Math.max(maxY, entity.bbox[4]);
            });
        }
        if (!isFinite(minX) || !isFinite(minY) || maxX <= minX || maxY <= minY) return null;
        var cell = Math.max(Math.max(maxX - minX, maxY - minY) / 64, 1e-9);
        var cells = new Map();
        var fallback = [];
        entities.forEach(function (entity) {
            if (!entity.bbox || entity.bbox.length !== 6) {
                fallback.push(entity);
                return;
            }
            var x0 = Math.floor((entity.bbox[0] - minX) / cell);
            var y0 = Math.floor((entity.bbox[1] - minY) / cell);
            var x1 = Math.floor((entity.bbox[3] - minX) / cell);
            var y1 = Math.floor((entity.bbox[4] - minY) / cell);
            if ((x1 - x0 + 1) * (y1 - y0 + 1) > 256) {
                fallback.push(entity);
                return;
            }
            for (var gx = x0; gx <= x1; gx++) {
                for (var gy = y0; gy <= y1; gy++) {
                    var key = gx + "|" + gy;
                    var bucket = cells.get(key);
                    if (!bucket) { bucket = []; cells.set(key, bucket); }
                    bucket.push(entity);
                }
            }
        });
        return { minX: minX, minY: minY, cell: cell, cells: cells, fallback: fallback };
    }

    function _findAt(x, y) {
        if (!STATE.scene || !STATE.scene.entities) return null;
        var best = null;
        var bestArea = Infinity;
        var candidates = STATE.scene.entities;
        if (STATE.hitIndex && STATE.view) {
            var wx = (x - STATE.view.ox) / STATE.view.scale;
            var wy = (STATE.view.oy - y) / STATE.view.scale;
            var gx = Math.floor((wx - STATE.hitIndex.minX) / STATE.hitIndex.cell);
            var gy = Math.floor((wy - STATE.hitIndex.minY) / STATE.hitIndex.cell);
            var bucket = STATE.hitIndex.cells.get(gx + "|" + gy);
            candidates = (bucket || []).concat(STATE.hitIndex.fallback);
        }
        candidates.forEach(function (entity) {
            if (!_visible(entity) || !entity.bbox) return;
            var a = _screen([entity.bbox[0], entity.bbox[1]]);
            var b = _screen([entity.bbox[3], entity.bbox[4]]);
            if (x < Math.min(a[0], b[0]) || x > Math.max(a[0], b[0]) ||
                y < Math.min(a[1], b[1]) || y > Math.max(a[1], b[1])) return;
            var area = Math.abs((b[0] - a[0]) * (b[1] - a[1]));
            if (area < bestArea) {
                bestArea = area;
                best = entity;
            }
        });
        return best;
    }

    function _select(entity) {
        STATE.selected = entity;
        var panel = STATE.overlay.querySelector(".dwg-viewer__props");
        while (panel.firstChild) panel.removeChild(panel.firstChild);
        if (!entity) {
            panel.appendChild(_el("p", "dwg-viewer__hint", "Выберите объект на чертеже."));
        } else {
            [
                ["Тип", entity.kind],
                ["Handle", entity.handle],
                ["Слой", entity.layer],
                ["Пространство", entity.space + " / " + entity.layout],
                ["Блок", (entity.block_path || []).join(" → ") || "—"],
                ["Цвет", entity.color],
                ["BBox", entity.bbox ? entity.bbox.map(function (v) { return v.toFixed(2); }).join(", ") + " " + _unitLabel() : "—"],
                ["Текст", entity.geometry && entity.geometry.text ? entity.geometry.text : "—"]
            ].forEach(function (row) {
                var item = _el("div", "dwg-viewer__prop");
                item.appendChild(_el("span", "dwg-viewer__prop-label", row[0]));
                item.appendChild(_el("span", "dwg-viewer__prop-value", String(row[1])));
                panel.appendChild(item);
            });
        }
        _draw();
    }

    function _renderLayers(meta) {
        if (!window.DDSDwgLayers) return;
        window.DDSDwgLayers.render(meta, {
            state: STATE,
            overlay: STATE.overlay,
            el: _el,
            invalidate: function () {
                STATE.layerRevision += 1;
                STATE.staticKey = "";
                _draw();
            },
            beginDrag: _beginLayerDrag,
            previewOrder: _previewLayerOrder,
            commitOrder: _commitLayerOrder,
            cancelOrder: _cancelLayerOrder
        });
    }

    function _visibleBbox() {
        if (!STATE.canvas || !STATE.view) return null;
        var width = STATE.canvas.clientWidth;
        var height = STATE.canvas.clientHeight;
        var minX = (0 - STATE.view.ox) / STATE.view.scale;
        var maxX = (width - STATE.view.ox) / STATE.view.scale;
        var maxY = (STATE.view.oy - 0) / STATE.view.scale;
        var minY = (STATE.view.oy - height) / STATE.view.scale;
        return [minX, minY, maxX, maxY];
    }

    function _mergeScenes(scenes, token, requestedLayout) {
        if (token !== STATE.sceneToken || requestedLayout !== STATE.layout) return;
        var base = STATE.scene || scenes[0];
        if (!base) return;
        if (!(STATE.entityMap instanceof Map)) STATE.entityMap = new Map();
        var truncated = false;
        var extents = null;
        scenes.forEach(function (scene) {
            if (window.DDSDwgSceneContract) {
                window.DDSDwgSceneContract.assertScene(scene);
            }
            if (scene.truncated) truncated = true;
            if (!extents && _plausibleExtents(scene.extents)) extents = scene.extents;
            (scene.entities || []).forEach(function (entity) {
                var key = _entityKey(entity);
                STATE.entityMap.delete(key);
                STATE.entityMap.set(key, entity);
            });
        });
        if (STATE.entityMap.size > 250000) {
            var excess = STATE.entityMap.size - 250000;
            var iterator = STATE.entityMap.keys();
            for (var evict = 0; evict < excess; evict++) {
                STATE.entityMap.delete(iterator.next().value);
            }
        }
        var values = Array.from(STATE.entityMap.values());
        base.entities = values;
        base.extents = base.extents || extents;
        STATE.scene = base;
        _initLayerOrder(base);
        STATE.sceneRevision += 1;
        STATE.staticKey = "";
        STATE.truncated = truncated;
        var comparator = _entityDrawOrder;
        var incoming = values.slice().sort(comparator);
        var previous = STATE.sortedEntities || [];
        if (previous.length && previous.length > 1000) {
            var incomingKeys = new Set(incoming.map(_entityKey));
            var retained = previous.filter(function (entity) {
                var key = _entityKey(entity);
                return !incomingKeys.has(key) && STATE.entityMap.has(key);
            });
            var merged = [];
            var left = 0, right = 0;
            while (left < retained.length || right < incoming.length) {
                if (right >= incoming.length ||
                    (left < retained.length && comparator(retained[left], incoming[right]) <= 0)) {
                    merged.push(retained[left++]);
                } else {
                    merged.push(incoming[right++]);
                }
            }
            STATE.sortedEntities = merged;
        } else {
            STATE.sortedEntities = incoming;
        }
        if (STATE.selected) {
            STATE.selected = STATE.entityMap.get(_entityKey(STATE.selected)) || null;
        }
        STATE.hitIndex = _buildHitIndex(STATE.sortedEntities);
        _draw();
    }

    function _tilePlan(bbox) {
        var extents = STATE.scene && STATE.scene.extents;
        if (!window.DDSDwgTilePlan || !window.DDSDwgTilePlan.plan) return null;
        return window.DDSDwgTilePlan.plan(extents, bbox, 6);
    }

    function _sceneWeight(scene) {
        if (!scene) return 0;
        var count = Number(scene && scene.stats && scene.stats.entities);
        if (!isFinite(count) || count <= 0) count = (scene.entities || []).length;
        return Math.max(1024, count * 900);
    }

    function _loadTile(tile, layout, signal) {
        if (!(STATE.tileCache instanceof Map)) STATE.tileCache = new Map();
        var key = STATE.docId + "|" + layout + "|" + tile.z + "/" + tile.x + "/" + tile.y;
        var cached = STATE.tileCache.get(key);
        if (cached) {
            STATE.tileCache.delete(key);
            STATE.tileCache.set(key, cached);
            return Promise.resolve(cached);
        }
        var query = "tiles/" + tile.z + "/" + tile.x + "/" + tile.y +
            "?layout=" + encodeURIComponent(layout) + "&limit=12000";
        return _fetchSceneJson(_api(STATE.docId, query), signal).then(function (scene) {
            STATE.tileCache.set(key, scene);
            STATE.tileCacheBytes += _sceneWeight(scene);
            while (STATE.tileCache.size > STATE.tileCacheLimit ||
                STATE.tileCacheBytes > STATE.tileCacheByteLimit) {
                if (STATE.tileCache.size <= 1) break;
                var oldest = STATE.tileCache.keys().next().value;
                var oldScene = STATE.tileCache.get(oldest);
                STATE.tileCache.delete(oldest);
                STATE.tileCacheBytes -= _sceneWeight(oldScene);
            }
            return scene;
        });
    }

    function _loadVisible() {
        if (!STATE.docId || !STATE.layout || !STATE.overlay) return;
        var token = STATE.sceneToken;
        var requestedLayout = STATE.layout;
        var bbox = _visibleBbox();
        if (!bbox) return;
        var padX = (bbox[2] - bbox[0]) * 0.12;
        var padY = (bbox[3] - bbox[1]) * 0.12;
        bbox = [bbox[0] - padX, bbox[1] - padY, bbox[2] + padX, bbox[3] + padY];
        if (STATE.sceneController) STATE.sceneController.abort();
        STATE.sceneController = new AbortController();
        var signal = STATE.sceneController.signal;
        var plan = _tilePlan(bbox);
        if (!plan) {
            var query = "scene?layout=" + encodeURIComponent(STATE.layout) +
                "&min_x=" + bbox[0] + "&min_y=" + bbox[1] +
                "&max_x=" + bbox[2] + "&max_y=" + bbox[3] +
                "&limit=20000";
            _fetchSceneJson(_api(STATE.docId, query), signal).then(function (scene) {
                _mergeScenes([scene], token, requestedLayout);
            }).catch(function (error) {
                if (error.name !== "AbortError") _showError(error.message);
            });
            return;
        }
        Promise.all(plan.map(function (tile) {
            return _loadTile(tile, STATE.layout, signal);
        })).then(function (scenes) {
            _mergeScenes(scenes, token, requestedLayout);
        }).catch(function (error) {
            if (error.name !== "AbortError") _showError(error.message);
        });
    }

    function _scheduleVisible() {
        if (!STATE.docId) return;
        if (STATE.visibleTimer) clearTimeout(STATE.visibleTimer);
        STATE.visibleTimer = setTimeout(_loadVisible, 220);
    }

    function _underlayUrl(entity) {
        return _api(
            STATE.docId,
            "underlay/" + encodeURIComponent(entity.handle) +
                "?layout=" + encodeURIComponent(entity.layout || STATE.layout || "Model")
        );
    }

    function _loadOleImages(scene) {
        (scene.entities || []).forEach(function (entity) {
            var geometry = entity && entity.geometry;
            if (!geometry || geometry.kind !== "image" || geometry._image) return;
            var source = "";
            if (typeof geometry.image_ref === "string" && geometry.image_ref) {
                source = _api(STATE.docId, "image?ref=" + encodeURIComponent(geometry.image_ref));
            } else if (typeof geometry.text === "string" && /^data:image\//.test(geometry.text)) {
                source = geometry.text;
            }
            if (!source) return;
            var image = new Image();
            image.onload = function () {
                geometry._image = image;
                STATE.staticKey = "";
                _draw();
            };
            image.onerror = function () {
                geometry._image = null;
            };
            if (/\.(emf|wmf)$/i.test(source)) {
                fetch(source, {credentials: "same-origin"})
                    .then(function (response) { return response.arrayBuffer(); })
                    .then(function (buffer) {
                        var api = window.emf2svg || {};
                        var convert = /\.wmf$/i.test(source) ? (api.wmf2svg || api) : (api.emf2svg || api);
                        var svg = convert(buffer);
                        image.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
                    })
                    .catch(function () { geometry._image = null; });
            } else {
                image.src = source;
            }
        });
    }

    function _loadUnderlays(scene) {
        if (!STATE.docId || !scene.entities) return;
        if (STATE.underlayController) STATE.underlayController.abort();
        STATE.underlayController = new AbortController();
        var underlaySignal = STATE.underlayController.signal;
        if (!STATE.underlayImages) STATE.underlayImages = Object.create(null);
        if (!STATE.underlayOrder) STATE.underlayOrder = [];
        if (!STATE.rasterImages) STATE.rasterImages = Object.create(null);
        if (!STATE.rasterOrder) STATE.rasterOrder = [];
        scene.entities.forEach(function (entity) {
            var underlay = entity && entity.underlay;
            if (!underlay || STATE.underlayImages[entity.handle]) return;
            STATE.underlayImages[entity.handle] = { loading: true };
            fetch(_underlayUrl(entity), { credentials: "same-origin", signal: underlaySignal })
                .then(function (response) {
                    if (!response.ok) throw new Error("underlay " + response.status);
                    var width = Number(response.headers.get("X-DDS-Page-Width"));
                    var height = Number(response.headers.get("X-DDS-Page-Height"));
                    return response.blob().then(function (blob) {
                        if (!window.createImageBitmap) throw new Error("createImageBitmap unavailable");
                        return createImageBitmap(blob).then(function (bitmap) {
                            return { bitmap: bitmap, width: width, height: height };
                        });
                    });
                })
                .then(function (value) {
                    if (!isFinite(value.width) || !isFinite(value.height) ||
                        value.width <= 0 || value.height <= 0) {
                        throw new Error("underlay page size");
                    }
                    STATE.underlayImages[entity.handle] = value;
                    STATE.underlayOrder.push(entity.handle);
                    STATE.underlayBytes += value.width * value.height * 4;
                    while (STATE.underlayOrder.length > 32 ||
                        STATE.underlayBytes > STATE.underlayByteLimit) {
                        if (STATE.underlayOrder.length <= 1) break;
                        var old = STATE.underlayOrder.shift();
                        var oldImage = STATE.underlayImages[old];
                        if (oldImage && oldImage.bitmap && oldImage.bitmap.close) oldImage.bitmap.close();
                        if (oldImage) STATE.underlayBytes -= oldImage.width * oldImage.height * 4;
                        delete STATE.underlayImages[old];
                    }
                    STATE.staticKey = "";
                    _draw();
                })
                .catch(function (error) {
                    if (error && error.name === "AbortError") return;
                    STATE.underlayImages[entity.handle] = { failed: true };
                });
        });
        scene.entities.forEach(function (entity) {
            if (!entity || entity.kind !== "IMAGE" || !entity.geometry ||
                typeof entity.geometry.text !== "string" || !entity.geometry.text) return;
            if (STATE.rasterImages[entity.handle]) return;
            STATE.rasterImages[entity.handle] = { loading: true };
            var url = _api(STATE.docId, "image?path=" + encodeURIComponent(entity.geometry.text));
            fetch(url, { credentials: "same-origin", signal: underlaySignal })
                .then(function (response) {
                    if (!response.ok) throw new Error("image " + response.status);
                    return response.blob();
                })
                .then(function (blob) {
                    if (!window.createImageBitmap) throw new Error("createImageBitmap unavailable");
                    return createImageBitmap(blob);
                })
                .then(function (bitmap) {
                    STATE.rasterImages[entity.handle] = { bitmap: bitmap };
                    STATE.rasterOrder.push(entity.handle);
                    STATE.rasterBytes += bitmap.width * bitmap.height * 4;
                    while (STATE.rasterOrder.length > 32 ||
                        STATE.rasterBytes > STATE.underlayByteLimit) {
                        if (STATE.rasterOrder.length <= 1) break;
                        var old = STATE.rasterOrder.shift();
                        var oldImage = STATE.rasterImages[old];
                        if (oldImage && oldImage.bitmap && oldImage.bitmap.close) oldImage.bitmap.close();
                        if (oldImage && oldImage.bitmap) {
                            STATE.rasterBytes -= oldImage.bitmap.width * oldImage.bitmap.height * 4;
                        }
                        delete STATE.rasterImages[old];
                    }
                    STATE.staticKey = "";
                    _draw();
                })
                .catch(function (error) {
                    if (error && error.name === "AbortError") return;
                    STATE.rasterImages[entity.handle] = { failed: true };
                });
        });
    }

    function _drawUnderlays(ctx) {
        if (!STATE.paperMode || !STATE.underlayImages || !STATE.sortedEntities) return;
        STATE.sortedEntities.forEach(function (entity) {
            var underlay = entity.underlay;
            var image = STATE.underlayImages[entity.handle];
            if (!underlay || !image || !image.bitmap) return;
            if (!_visible(entity)) return;
            var width = image.width * Math.abs(underlay.x_scale || 1);
            var height = image.height * Math.abs(underlay.y_scale || 1);
            if (!isFinite(width) || !isFinite(height) || width <= 0 || height <= 0) return;
            var angle = Number(underlay.rotation) || 0;
            var cos = Math.cos(angle), sin = Math.sin(angle);
            var sx = STATE.view.scale, sy = STATE.view.scale;
            var ix = underlay.insertion[0], iy = underlay.insertion[1];
            ctx.save();
            if (underlay.clip && underlay.clip.length >= 3) {
                ctx.beginPath();
                underlay.clip.forEach(function (point, index) {
                    var p = _screen(point);
                    if (index === 0) ctx.moveTo(p[0], p[1]);
                    else ctx.lineTo(p[0], p[1]);
                });
                ctx.closePath();
                ctx.clip();
            }
            ctx.transform(
                cos * sx,
                -sin * sy,
                -sin * sx,
                -cos * sy,
                STATE.view.ox + ix * sx,
                STATE.view.oy - iy * sy
            );
            ctx.drawImage(image.bitmap, 0, 0, width, height);
            ctx.restore();
        });
    }

    function _textRank(entity) {
        return ["TEXT", "MTEXT", "ATTRIB"].includes(String(entity.kind || "").toUpperCase())
            ? 1
            : 0;
    }

    function _orderForDraw() {
        return STATE.previewLayerOrder || STATE.layerOrder || [];
    }

    function _layerRank(name) {
        var rank = STATE.layerRank[name];
        return rank === undefined ? 100000 : rank;
    }

    function _entityDrawOrderWithin(a, b) {
        var textDelta = _textRank(a) - _textRank(b);
        if (textDelta) return textDelta;
        return (Number(a.draw_order) || 0) - (Number(b.draw_order) || 0);
    }

    function _entityDrawOrder(a, b) {
        // Layer order is authoritative. Text stays last inside each layer so
        // wipeouts from the same layer cannot cover annotations.
        var layerDelta = _layerRank(a.layer) - _layerRank(b.layer);
        if (layerDelta) return layerDelta;
        return _entityDrawOrderWithin(a, b);
    }

    function _initLayerOrder(scene) {
        var names = [];
        var seen = Object.create(null);
        var metaOrder = Object.create(null);
        (scene.layers || []).forEach(function (layer, index) {
            if (layer && layer.name && !seen[layer.name]) {
                seen[layer.name] = true;
                names.push(layer.name);
            }
            if (layer && layer.name) metaOrder[layer.name] = index;
        });
        (scene.entities || []).forEach(function (entity) {
            if (entity && entity.layer && !seen[entity.layer]) {
                seen[entity.layer] = true;
                names.push(entity.layer);
            }
        });
        var maxOrder = Object.create(null);
        names.forEach(function (name) { maxOrder[name] = -Infinity; });
        (scene.entities || []).forEach(function (entity) {
            if (entity && entity.layer && maxOrder[entity.layer] !== undefined) {
                maxOrder[entity.layer] = Math.max(
                    maxOrder[entity.layer], Number(entity.draw_order) || 0
                );
            }
        });
        var rank = function (name) {
            return Number.isFinite(maxOrder[name]) ? maxOrder[name] : 0;
        };
        var previous = (STATE.layerOrder || []).filter(function (name) {
            return seen[name];
        });
        var next = previous.slice();
        var missing = names.filter(function (name) { return next.indexOf(name) < 0; });
        missing.sort(function (a, b) {
            var diff = rank(a) - rank(b);
            if (diff) return diff;
            return (metaOrder[a] || 0) - (metaOrder[b] || 0);
        });
        next = next.concat(missing);
        if (!previous.length) {
            next.sort(function (a, b) {
                var diff = rank(a) - rank(b);
                if (diff) return diff;
                return (metaOrder[a] || 0) - (metaOrder[b] || 0);
            });
        }
        STATE.layerOrder = next;
        STATE.layerRank = Object.create(null);
        next.forEach(function (name, index) { STATE.layerRank[name] = index; });
    }

    function _resortEntities() {
        if (!STATE.scene) return;
        STATE.sortedEntities = (STATE.scene.entities || []).slice().sort(_entityDrawOrder);
        STATE.hitIndex = _buildHitIndex(STATE.sortedEntities);
    }

    function _refreshLayerOrderPanel() {
        if (window.DDSDwgLayers && window.DDSDwgLayers.setOrder) {
            window.DDSDwgLayers.setOrder(STATE.layerOrder);
        }
    }

    function _setLayout(scene) {
        if (window.DDSDwgSceneContract) {
            window.DDSDwgSceneContract.assertScene(scene);
        }
        STATE.scene = scene;
        _loadOleImages(scene);
        _loadUnderlays(scene);
        STATE.sceneRevision += 1;
        STATE.staticKey = "";
        STATE.calibrationFactor = 1;
        STATE.calibrationActive = false;
        STATE.viewportClips = {};
        STATE.viewportScales = {};
        STATE.layerAci = Object.create(null);
        _initLayerOrder(scene);
        (scene.layers || []).forEach(function (layer) {
            if (layer && layer.name !== undefined && layer.aci !== undefined) {
                STATE.layerAci[layer.name] = layer.aci;
            }
        });
        (scene.entities || []).forEach(function (entity) {
            if (entity.kind !== "VIEWPORT") return;
            var match = /^viewport:(\d+)$/.exec(entity.handle || "");
            if (!match) return;
            var points = entity.geometry && entity.geometry.points;
            var bbox = entity.bbox;
            if (bbox && bbox.length === 6) {
                STATE.viewportClips[match[1]] = [bbox[0], bbox[1], bbox[3], bbox[4]];
                STATE.viewportScales[match[1]] = {
                    bbox: [bbox[0], bbox[1], bbox[3], bbox[4]],
                    scale: Number(entity.model_units_per_paper) || 1
                };
            } else if (points && points.length >= 2) {
                var xs = points.map(function (p) { return p[0]; });
                var ys = points.map(function (p) { return p[1]; });
                STATE.viewportClips[match[1]] = [Math.min.apply(null, xs), Math.min.apply(null, ys),
                    Math.max.apply(null, xs), Math.max.apply(null, ys)];
                STATE.viewportScales[match[1]] = {
                    bbox: STATE.viewportClips[match[1]],
                    scale: Number(entity.model_units_per_paper) || 1
                };
            }
        });
        STATE.entityMap = new Map();
        STATE.sortedEntities = (scene.entities || []).slice().sort(_entityDrawOrder);
        (scene.entities || []).forEach(function (entity) {
            STATE.entityMap.set(_entityKey(entity), entity);
        });
        STATE.hitIndex = _buildHitIndex(STATE.sortedEntities);
        _refreshLayerOrderPanel();
        STATE.truncated = !!scene.truncated;
        STATE.unsupported = Number(scene.stats && scene.stats.unsupported_entities) || 0;
        STATE.selected = null;
        _fit();
        _select(null);
        _updateCalibrationReset();
    }

    function _loadLayout(docId, layout, signal) {
        var token = ++STATE.sceneToken;
        if (STATE.sceneController) STATE.sceneController.abort();
        STATE.entityMap = null;
        STATE.sortedEntities = null;
        STATE.hitIndex = null;
        var layoutExtents = STATE.meta && STATE.meta.layout_extents &&
            STATE.meta.layout_extents[layout];
        var metaExtents = layoutExtents || (layout === "Model" ? STATE.meta && STATE.meta.extents : null);
        var suffix = "";
        if (metaExtents && metaExtents.length === 6 && STATE.canvas) {
            var span = Math.max(
                Math.abs(metaExtents[3] - metaExtents[0]),
                Math.abs(metaExtents[4] - metaExtents[1])
            ) / Math.max(1, STATE.canvas.clientWidth) * 0.5;
            if (isFinite(span) && span > 0) suffix = "&min_span=" + span;
        }
        function apply(scene) {
            if (token !== STATE.sceneToken) return;
            STATE.layout = layout;
            _setLayout(scene);
        }
        return _fetchSceneJson(
            _api(docId, "bootstrap?layout=" + encodeURIComponent(layout)),
            signal
        ).then(apply).catch(function (error) {
            if (error.name === "AbortError") throw error;
            return _fetchSceneJson(
                _api(docId, "scene?layout=" + encodeURIComponent(layout) + "&limit=15000" + suffix),
                signal
            ).then(apply);
        });
    }

    function _build(docId, fileName) {
        var overlay = _el("div", "dwg-viewer");
        var dialog = _el("div", "dwg-viewer__dialog");
        var header = _el("div", "dwg-viewer__header");
        header.appendChild(_el("strong", "dwg-viewer__title", fileName || "DWG"));
        var close = _el("button", "dwg-viewer__button", "Закрыть");
        close.type = "button";
        close.addEventListener("click", _close);
        header.appendChild(close);
        dialog.appendChild(header);

        var body = _el("div", "dwg-viewer__body");
        var side = _el("aside", "dwg-viewer__side");
        side.appendChild(_el("h3", "dwg-viewer__section-title", "Слои"));
        var layers = _el("div", "dwg-viewer__layers");
        side.appendChild(layers);
        var props = _el("aside", "dwg-viewer__props");
        body.appendChild(side);
        var canvasWrap = _el("div", "dwg-viewer__canvas-wrap");
        var canvas = document.createElement("canvas");
        canvas.className = "dwg-viewer__canvas";
        canvasWrap.appendChild(canvas);
        var tools = _el("div", "dwg-viewer__tools");
        tools.setAttribute("role", "toolbar");
        tools.setAttribute("aria-label", "Инструменты DWG");
        function addTool(tool, label, title) {
            var button = _el("button", "dwg-viewer__tool", label);
            button.type = "button";
            button.title = title;
            button.setAttribute("aria-label", title);
            button.setAttribute("data-dwg-tool", tool);
            button.addEventListener("click", function () { _setTool(tool); });
            tools.appendChild(button);
            return button;
        }
        addTool("select", "↖", "Выбор объекта (V)");
        addTool("pan", "✥", "Панорама (H)");
        addTool("ruler", "↔", "Линейка (M)");
        var fitTool = _el("button", "dwg-viewer__tool", "⛶");
        fitTool.type = "button";
        fitTool.title = "Вписать чертёж";
        fitTool.setAttribute("aria-label", "Вписать чертёж");
        fitTool.addEventListener("click", _fit);
        tools.appendChild(fitTool);
        var clearTool = _el("button", "dwg-viewer__tool", "⌫");
        clearTool.type = "button";
        clearTool.title = "Сбросить измерение";
        clearTool.setAttribute("aria-label", "Сбросить измерение");
        clearTool.addEventListener("click", _clearRuler);
        tools.appendChild(clearTool);
        addTool("calibrate", "⚙", "Калибровать масштаб");
        var resetCalibration = _el("button", "dwg-viewer__tool", "↺");
        resetCalibration.type = "button";
        resetCalibration.setAttribute("data-dwg-action", "reset-calibration");
        resetCalibration.setAttribute("aria-label", "Сбросить калибровку");
        resetCalibration.disabled = true;
        resetCalibration.addEventListener("click", _resetCalibration);
        tools.appendChild(resetCalibration);
        canvasWrap.appendChild(tools);
        body.appendChild(canvasWrap);
        body.appendChild(props);
        dialog.appendChild(body);

        var footer = _el("div", "dwg-viewer__footer");
        var layoutSelect = document.createElement("select");
        layoutSelect.className = "dwg-viewer__select";
        layoutSelect.addEventListener("change", function () {
            if (STATE.controller) STATE.controller.abort();
            STATE.controller = new AbortController();
            _loadLayout(docId, layoutSelect.value, STATE.controller.signal).catch(function (error) {
                if (error.name !== "AbortError") _showError(error.message);
            });
        });
        footer.appendChild(layoutSelect);
        var plotSelect = document.createElement("select");
        plotSelect.className = "dwg-viewer__select";
        plotSelect.title = "Plot style (встроенный)";
        _loadPlotStyles(plotSelect);
        [["color", "Цвет"], ["mono", "Монохром"], ["gray", "Серый"]].forEach(function (item) {
            var option = document.createElement("option");
            option.value = item[0];
            option.textContent = item[1];
            plotSelect.appendChild(option);
        });
        plotSelect.addEventListener("change", function () {
            STATE.plotStyle = plotSelect.value;
            STATE.staticKey = "";
            _draw();
        });
        footer.appendChild(plotSelect);
        var fit = _el("button", "dwg-viewer__button", "Вписать");
        fit.type = "button";
        fit.addEventListener("click", _fit);
        footer.appendChild(fit);
        var zoomIn = _el("button", "dwg-viewer__button", "+");
        zoomIn.type = "button";
        zoomIn.addEventListener("click", function () {
            _zoomAt(1.25);
        });
        var zoomOut = _el("button", "dwg-viewer__button", "−");
        zoomOut.type = "button";
        zoomOut.addEventListener("click", function () {
            _zoomAt(1 / 1.25);
        });
        footer.appendChild(zoomIn);
        footer.appendChild(zoomOut);
        var search = document.createElement("input");
        search.className = "dwg-viewer__search";
        search.placeholder = "Найти текст";
        search.addEventListener("keydown", function (event) {
            if (event.key !== "Enter" || !STATE.scene) return;
            var query = search.value.trim().toLowerCase();
            if (!query) return;
            var found = STATE.scene.entities.find(function (entity) {
                return entity.geometry && entity.geometry.text &&
                    entity.geometry.text.toLowerCase().indexOf(query) !== -1;
            });
            if (found) {
                _select(found);
                if (found.bbox) {
                    var bw = Math.max(1e-3, found.bbox[3] - found.bbox[0]);
                    var bh = Math.max(1e-3, found.bbox[4] - found.bbox[1]);
                    var fit = Math.min(
                        STATE.canvas.clientWidth / (bw * 1.35),
                        STATE.canvas.clientHeight / (bh * 1.35)
                    );
                    STATE.view.scale = Math.max(0.01, Math.min(20, fit));
                    STATE.view.ox = STATE.canvas.clientWidth / 2 -
                        (found.bbox[0] + found.bbox[3]) / 2 * STATE.view.scale;
                    STATE.view.oy = STATE.canvas.clientHeight / 2 +
                        (found.bbox[1] + found.bbox[4]) / 2 * STATE.view.scale;
                }
                _draw();
                _scheduleVisible();
            }
        });
        footer.appendChild(search);
        var toolHint = _el("span", "dwg-viewer__tool-hint");
        toolHint.textContent = "ЛКМ — выбрать · H — панорама · M — линейка";
        footer.appendChild(toolHint);
        dialog.appendChild(footer);
        overlay.appendChild(dialog);
        document.body.appendChild(overlay);
        STATE.overlay = overlay;
        STATE.canvas = canvas;
        STATE.ctx = canvas.getContext("2d");
        _setTool("select");
        STATE.keyHandler = function (event) {
            var target = event.target;
            if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) {
                return;
            }
            if (event.key === "Escape") {
                if (STATE.calibrationDialog) {
                    event.preventDefault();
                    _closeCalibrationDialog();
                } else if (STATE.ruler.start || STATE.ruler.end) {
                    event.preventDefault();
                    _clearRuler();
                } else {
                    _close();
                }
            } else if (event.key === "v" || event.key === "V") {
                _setTool("select");
            } else if (event.key === "h" || event.key === "H") {
                _setTool("pan");
            } else if (event.key === "m" || event.key === "M") {
                _setTool("ruler");
            }
        };
        window.addEventListener("keydown", STATE.keyHandler);

        canvas.addEventListener("pointerdown", function (event) {
            if (event.button !== 0 || !STATE.view) return;
            if (STATE.tool === "ruler" || STATE.tool === "calibrate") {
                var point = _worldAt(event.clientX, event.clientY);
                if (!STATE.ruler.start || STATE.ruler.end) {
                    STATE.ruler = { start: point, end: null, preview: point };
                } else {
                    STATE.ruler.end = point;
                    if (STATE.tool === "calibrate") _openCalibrationDialog();
                }
                _draw();
                _updateToolHint();
                return;
            }
            STATE.drag = {
                x: event.clientX,
                y: event.clientY,
                ox: STATE.view.ox,
                oy: STATE.view.oy,
                moved: false,
                shift: event.shiftKey
            };
            canvas.setPointerCapture(event.pointerId);
        });
        canvas.addEventListener("pointermove", function (event) {
            if (STATE.tool === "ruler" || STATE.tool === "calibrate") {
                if (STATE.ruler.start && !STATE.ruler.end) {
                    STATE.ruler.preview = _worldAt(event.clientX, event.clientY);
                    _draw();
                }
                return;
            }
            if (!STATE.drag) return;
            var dx = event.clientX - STATE.drag.x;
            var dy = event.clientY - STATE.drag.y;
            if (Math.abs(dx) + Math.abs(dy) > 3) STATE.drag.moved = true;
            STATE.view.ox = STATE.drag.ox + dx;
            STATE.view.oy = STATE.drag.oy + dy;
            _markInteracting();
            _draw();
        });
        canvas.addEventListener("pointercancel", function () {
            STATE.drag = null;
        });
        canvas.addEventListener("pointerup", function (event) {
            if (STATE.tool === "ruler" || STATE.tool === "calibrate") {
                STATE.drag = null;
                return;
            }
            if (STATE.tool === "select" && STATE.drag && !STATE.drag.moved) {
                var rect = canvas.getBoundingClientRect();
                _select(_findAt(event.clientX - rect.left, event.clientY - rect.top));
            } else if (STATE.tool === "select" && STATE.drag && STATE.drag.shift) {
                var bounds = canvas.getBoundingClientRect();
                var x1 = Math.min(STATE.drag.x, event.clientX) - bounds.left;
                var x2 = Math.max(STATE.drag.x, event.clientX) - bounds.left;
                var y1 = Math.min(STATE.drag.y, event.clientY) - bounds.top;
                var y2 = Math.max(STATE.drag.y, event.clientY) - bounds.top;
                var matches = STATE.scene ? STATE.scene.entities.filter(function (entity) {
                    if (!_visible(entity) || !entity.bbox) return false;
                    var a = _screen([entity.bbox[0], entity.bbox[1]]);
                    var b = _screen([entity.bbox[3], entity.bbox[4]]);
                    return Math.max(a[0], b[0]) >= x1 && Math.min(a[0], b[0]) <= x2 &&
                        Math.max(a[1], b[1]) >= y1 && Math.min(a[1], b[1]) <= y2;
                }) : [];
                STATE.selectedList = matches;
                _select(matches[0] || null);
                if (matches.length > 1 && STATE.overlay) {
                    var panel = STATE.overlay.querySelector(".dwg-viewer__props");
                    panel.insertBefore(_el("p", "dwg-viewer__hint", "Выбрано: " + matches.length), panel.firstChild);
                }
            }
            STATE.drag = null;
            _scheduleVisible();
        });
        canvas.addEventListener("wheel", function (event) {
            event.preventDefault();
            if (!STATE.view) return;
            var point = _eventPoint(event, canvas);
            var factor = event.deltaY < 0 ? 1.15 : 1 / 1.15;
            var next = window.DDSDwgZoomMath.anchor(
                STATE.view, factor, point[0], point[1]
            );
            STATE.view.scale = next.scale;
            STATE.view.ox = next.ox;
            STATE.view.oy = next.oy;
            _markInteracting();
            _draw();
            _scheduleVisible();
        }, { passive: false });
        if (window.ResizeObserver) {
            STATE.resizeObserver = new ResizeObserver(function () { _draw(); });
            STATE.resizeObserver.observe(canvasWrap);
        } else {
            window.addEventListener("resize", _draw);
        }
        overlay.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && !STATE.calibrationDialog) _close();
        });
        return { layoutSelect: layoutSelect, layers: layers, canvas: canvas, search: search };
    }

    function _showError(message) {
        if (!STATE.overlay) return;
        var node = STATE.overlay.querySelector(".dwg-viewer__error");
        if (node) node.remove();
        var error = _el("div", "dwg-viewer__error", String(message || "Ошибка просмотра"));
        STATE.overlay.querySelector(".dwg-viewer__dialog").appendChild(error);
    }

    function _fillLayouts(ui, layouts) {
        ui.layoutSelect.replaceChildren();
        layouts.forEach(function (layout) {
            var option = document.createElement("option");
            option.value = layout.name;
            option.textContent = layout.name + (layout.kind === "model" ? " (Model)" : "");
            ui.layoutSelect.appendChild(option);
        });
    }

    function _applyBootstrap(ui, scene) {
        STATE.meta = {
            layouts: scene.layouts || [],
            layers: scene.layers || [],
            extents: scene.extents,
            layout_extents: {}
        };
        STATE.docId = STATE.docId || scene.doc_id;
        _renderLayers(STATE.meta);
        _fillLayouts(ui, STATE.meta.layouts);
        var selected = (scene.entities && scene.entities[0] && scene.entities[0].layout) ||
            (STATE.meta.layouts.some(function (item) { return item.name === "Model"; })
                ? "Model"
                : (STATE.meta.layouts[0] && STATE.meta.layouts[0].name));
        if (!selected) throw new Error("В DWG нет layouts");
        ui.layoutSelect.value = selected;
        STATE.layout = selected;
        _setLayout(scene);
    }

    function _openLegacy(docId, fileName, ui) {
        STATE.docId = docId;
        STATE.controller = new AbortController();
        _fetchJson(_api(docId, "meta"), STATE.controller.signal).then(function (meta) {
            STATE.meta = meta;
            _renderLayers(meta);
            _fillLayouts(ui, meta.layouts);
            var paper = meta.layouts.filter(function (item) {
                return item.kind === "paper";
            })[0];
            var initial = paper ? paper.name : (meta.layouts.some(function (item) {
                return item.name === "Model";
            }) ? "Model" : (meta.layouts[0] && meta.layouts[0].name));
            if (!initial) throw new Error("В DWG нет layouts");
            ui.layoutSelect.value = initial;
            return _loadLayout(docId, initial, STATE.controller.signal);
        }).catch(function (error) {
            if (error && error.name !== "AbortError") _showError(error.message);
        });
    }

    function open(docId, fileName) {
        _close();
        var ui = _build(docId, fileName);
        STATE.docId = docId;
        STATE.controller = new AbortController();
        _fetchSceneJson(
            _api(docId, "bootstrap?layout=auto"),
            STATE.controller.signal
        ).then(function (scene) {
            if (STATE.docId !== docId) return;
            _applyBootstrap(ui, scene);
        }).catch(function (error) {
            if (error.name === "AbortError") return;
            _openLegacy(docId, fileName, ui);
        });
    }

    window.DwgViewer = { open: open, close: _close };
})();
