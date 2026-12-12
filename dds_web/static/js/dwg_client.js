(function () {
    "use strict";
var API = "/api/documents/";
    var metaCache = new Map();
    var sceneCache = new window.DdsByteLru(
        16, 96 * 1024 * 1024, estimateScene);
    var overlayCache = new window.DdsByteLru(
        64, 8 * 1024 * 1024, estimateJson);
    var inflight = new Map();
    var prefetchState = Object.create(null);
    var previews = Object.create(null);

    function emit(name, detail) {
        document.dispatchEvent(new CustomEvent(name, { detail: detail }));
    }

    function sourceKey(docId) {
        return window.DdsEditableFormat && window.DdsEditableFormat.getSourceQuery
            ? window.DdsEditableFormat.getSourceQuery(docId) : "";
    }

    function estimateJson(value) {
        try {
            return Math.max(64, JSON.stringify(value).length * 2);
        } catch (error) {
            return 1024;
        }
    }

    function estimateScene(scenePayload) {
        // 4 KiB/entity is the same conservative estimate used by the
        // backend DWG viewport cache. Avoid stringifying large scenes.
        var count = scenePayload && scenePayload.entities
            ? scenePayload.entities.length : 0;
        return 1024 + count * 4096;
    }

    function url(docId, suffix) {
        var base = API + encodeURIComponent(docId) + "/dwg/" + suffix;
        var query = sourceKey(docId);
        if (!query) return base;
        return base + (base.indexOf("?") >= 0 ? "&" : "?") + query;
    }

    function jsonFetch(target, signal) {
        return fetch(target, { signal: signal, credentials: "same-origin" })
            .then(function (response) {
                if (response.status === 404) {
                    var unavailable = new Error("DWG unavailable");
                    unavailable.code = "unavailable";
                    throw unavailable;
                }
                if (!response.ok) {
                    var failure = new Error("DWG HTTP " + response.status);
                    failure.code = "DWG-" + response.status;
                    throw failure;
                }
                return response.json();
            });
    }

    function meta(docId, opts) {
        opts = opts || {};
        var source = sourceKey(docId);
        var cacheKey = docId + ":" + source;
        if (!opts.force && metaCache.has(cacheKey)) {
            return Promise.resolve(metaCache.get(cacheKey));
        }
        var key = "meta:" + cacheKey;
        if (!opts.force && inflight.has(key)) return inflight.get(key);
        var request = jsonFetch(url(docId, "meta"), opts.signal)
            .then(function (payload) {
                metaCache.set(cacheKey, payload);
                if (metaCache.size > 32) metaCache.delete(metaCache.keys().next().value);
                return payload;
            })
            .finally(function () { inflight.delete(key); });
        inflight.set(key, request);
        return request;
    }

    function scene(docId, layout, opts) {
        opts = opts || {};
        var source = sourceKey(docId);
        var version = (metaCache.get(docId + ":" + source) || {}).extractor_version || "";
        var key = "scene:" + docId + ":" + source + ":" + layout + ":" + version;
        if (!opts.force && sceneCache.has(key)) {
            return Promise.resolve(sceneCache.get(key));
        }
        if (!opts.force && inflight.has(key)) return inflight.get(key);
        var target = url(docId, "scene?layout=" + encodeURIComponent(layout));
        var request = jsonFetch(target, opts.signal)
            .then(function (payload) {
                sceneCache.set(key, payload);
                return payload;
            })
            .finally(function () { inflight.delete(key); });
        inflight.set(key, request);
        return request;
    }

    function defaultLayout(payload) {
        var layouts = (payload && payload.layouts) || [];
        var paper = layouts.filter(function (layout) { return layout.kind === "paper"; })[0];
        return (paper || layouts[0] || { name: "Model" }).name;
    }

    function overlayCheck(docId, layout, page) {
        var key = docId + ":" + sourceKey(docId) + ":" + layout + ":" + page;
        if (overlayCache.has(key)) return Promise.resolve(overlayCache.get(key));
        var target = url(docId, "overlay-check?layout=" + encodeURIComponent(layout) +
            "&page=" + encodeURIComponent(page));
        var request = jsonFetch(target).then(function (payload) {
            overlayCache.set(key, payload);
            return payload;
        });
        return request;
    }

    function prefetch(docId, opts) {
        opts = opts || {};
        if (!docId) return Promise.resolve(null);
        if (prefetchState[docId] && prefetchState[docId].promise) {
            return prefetchState[docId].promise;
        }
        var keys = Object.keys(prefetchState);
        if (keys.length >= 50 && !prefetchState[docId]) {
            delete prefetchState[keys[0]];
        }
        var controller = typeof AbortController === "function" ? new AbortController() : null;
        var state = { status: "loading", promise: null, abort: controller };
        prefetchState[docId] = state;
        emit("dds:dwg-status", { docId: docId, status: "loading" });
        opts = Object.assign({}, opts, { signal: controller ? controller.signal : opts.signal });
        var promise = meta(docId, opts).then(function (payload) {
            state.status = "meta-ready";
            emit("dds:dwg-meta", { docId: docId, meta: payload });
            var layout = opts.layout || defaultLayout(payload);
            var runScene = function () {
                if (state.status === "cancelled") return null;
                state.status = "scene-loading";
                emit("dds:dwg-status", { docId: docId, status: "scene-loading" });
                return scene(docId, layout, { signal: controller ? controller.signal : undefined })
                    .then(function (scenePayload) {
                    state.status = "ready";
                    emit("dds:dwg-scene", {
                        docId: docId,
                        layout: layout,
                        scene: scenePayload
                    });
                    emit("dds:dwg-status", { docId: docId, status: "ready" });
                    return scenePayload;
                });
            };
            if (opts.scene === false || navigator.connection &&
                navigator.connection.saveData) {
                return null;
            }
            if (window.requestIdleCallback) {
                return new Promise(function (resolve) {
                    window.requestIdleCallback(function () { resolve(runScene()); },
                        { timeout: 1500 });
                });
            }
            return new Promise(function (resolve) {
                window.setTimeout(function () { resolve(runScene()); }, 250);
            });
        }).catch(function (error) {
            if (error && error.name === "AbortError") {
                state.status = "cancelled";
                return null;
            }
            state.status = "error";
            state.error = error;
            delete prefetchState[docId];
            emit("dds:dwg-status", {
                docId: docId,
                status: error.code === "unavailable" ? "unavailable" : "error",
                error: error.message || String(error)
            });
            return null;
        });
        state.promise = promise;
        return promise;
    }

    function cancel(docId) {
        var state = prefetchState[docId];
        if (state) {
            state.status = "cancelled";
            if (state.abort) state.abort.abort();
        }
        delete prefetchState[docId];
    }

    function status(docId) {
        return prefetchState[docId] ? prefetchState[docId].status : "idle";
    }

    window.DdsDwgClient = {
        meta: meta,
        scene: scene,
        overlayCheck: overlayCheck,
        prefetch: prefetch,
        cancel: cancel,
        status: status,
        defaultLayout: defaultLayout,
        getMeta: function (docId) {
            return metaCache.get(docId + ":" + sourceKey(docId)) || null;
        },
        getScene: function (docId, layout) {
            var source = sourceKey(docId);
            var meta = metaCache.get(docId + ":" + source) || {};
            return sceneCache.get("scene:" + docId + ":" + source + ":" + layout + ":" +
                (meta.extractor_version || "")) || null;
        },
        getCacheStats: function () {
            return {scene: sceneCache.stats(), overlay: overlayCache.stats()};
        },
        clear: function () {
            metaCache.clear();
            sceneCache.clear();
            overlayCache.clear();
        },
    };
}());
