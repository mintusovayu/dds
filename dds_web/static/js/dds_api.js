/**
 * DdsApi — единственная точка HTTP-доступа для frontend-модулей.
 *
 * Нормализует:
 * - same-origin credentials;
 * - JSON-запросы/ответы;
 * - AbortSignal и AbortError;
 * - ошибки с status/payload;
 * - построение URL документов.
 */
(function (root) {
    "use strict";

    function ApiError(message, status, payload) {
        this.name = "DdsApiError";
        this.message = message || "HTTP error";
        this.status = status || 0;
        this.payload = payload;
    }
    ApiError.prototype = Object.create(Error.prototype);
    ApiError.prototype.constructor = ApiError;

    function documentUrl(docId, suffix) {
        return "/api/documents/" + encodeURIComponent(docId) +
            (suffix || "");
    }

    var DEFAULT_TIMEOUT_MS = 30000;

    function request(path, options) {
        var opts = Object.assign({}, options || {});
        var timeoutMs = opts.timeoutMs === undefined ? DEFAULT_TIMEOUT_MS : Number(opts.timeoutMs);
        delete opts.timeoutMs;
        var signal = opts.signal;
        var timer = null;
        if (timeoutMs > 0 && typeof AbortController !== "undefined") {
            var controller = new AbortController();
            if (signal) {
                if (signal.aborted) controller.abort();
                else signal.addEventListener("abort", function () { controller.abort(); });
            }
            opts.signal = controller.signal;
            signal = controller.signal;
            if (typeof setTimeout === "function") {
                timer = setTimeout(function () { controller.abort(); }, timeoutMs);
            }
        }
        var headers = Object.assign({}, opts.headers || {});
        if (opts.json !== undefined) {
            opts.body = JSON.stringify(opts.json);
            headers["Content-Type"] = "application/json";
            delete opts.json;
        }
        opts.headers = headers;
        opts.credentials = opts.credentials || "same-origin";

        var promise = fetch(path, opts);
        return promise.then(function (response) {
            var contentType = (response.headers &&
                response.headers.get("content-type")) || "";
            var parsed = contentType.indexOf("application/json") !== -1
                ? response.json()
                : response.text();
            return parsed.then(function (payload) {
                if (!response.ok) {
                    var message = payload && (payload.detail || payload.message)
                        ? (payload.detail || payload.message)
                        : "HTTP " + response.status;
                    throw new ApiError(message, response.status, payload);
                }
                return payload;
            });
        }).catch(function (error) {
            if (signal && signal.aborted) {
                var aborted = new Error("Aborted");
                aborted.name = "AbortError";
                throw aborted;
            }
            throw error;
        }).finally(function () {
            if (timer !== null) clearTimeout(timer);
        });
    }

    function getJson(path, options) {
        return request(path, Object.assign({}, options || {}, {
            method: "GET",
        }));
    }

    function postJson(path, body, options) {
        return request(path, Object.assign({}, options || {}, {
            method: "POST",
            json: body === undefined ? {} : body,
        }));
    }

    root.DdsApi = {
        ApiError: ApiError,
        documentUrl: documentUrl,
        request: request,
        getJson: getJson,
        postJson: postJson,
    };
}(typeof window !== "undefined" ? window : globalThis));
