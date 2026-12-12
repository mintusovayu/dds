/**
 * Контроль качества соединения и скорости ответа API.
 *
 * Показывает в статус-баре:
 * - доступность сети;
 * - типичную задержку HTTP;
 * - p95 и число ошибок;
 * - качество: отлично / хорошо / медленно / нет сети.
 *
 * Периодический ping: /api/healthz?ping=...
 * Дополнительно перехватываются fetch-запросы приложения.
 */
(function () {
    "use strict";

    var PING_INTERVAL_MS = 15000;
    var SAMPLE_LIMIT = 12;
    var PING_URL = "/api/healthz?ping=";

    var state = {
        online: typeof navigator === "undefined" ? true : navigator.onLine,
        samples: [],
        failures: 0,
        requestSamples: [],
        requestResults: [],
        errorSamples: 0,
        quality: "unknown",
        lastLatency: null,
        lastPingAt: 0
    };

    function now() {
        return (window.performance && performance.now)
            ? performance.now()
            : Date.now();
    }

    function percentile(values, ratio) {
        if (!values.length) return null;
        var ordered = values.slice().sort(function (a, b) { return a - b; });
        var index = Math.min(
            ordered.length - 1,
            Math.max(0, Math.round((ordered.length - 1) * ratio))
        );
        return ordered[index];
    }

    function formatMs(value) {
        if (value === null || typeof value === "undefined") return "—";
        if (value >= 1000) return (value / 1000).toFixed(1) + " с";
        return Math.round(value) + " мс";
    }

    function errorRate() {
        if (!state.requestResults.length) return 0;
        var errors = 0;
        for (var i = 0; i < state.requestResults.length; i++) {
            if (!state.requestResults[i]) errors += 1;
        }
        return errors / state.requestResults.length;
    }

    function classify() {
        if (!state.online || state.failures >= 2) return "offline";
        if (!state.samples.length) return "unknown";
        var latency = percentile(state.samples, 0.5);
        var rate = errorRate();
        if (rate > 0.2 || latency >= 2500) return "poor";
        if (latency >= 1000) return "slow";
        if (latency >= 300) return "good";
        return "excellent";
    }

    function statusText() {
        var quality = state.quality;
        if (quality === "offline") return "Связь: нет сети";
        if (quality === "unknown") return "Связь: …";
        var latency = percentile(state.samples, 0.5);
        if (quality === "excellent") return "Связь: отлично · " + formatMs(latency);
        if (quality === "good") return "Связь: хорошо · " + formatMs(latency);
        if (quality === "slow") return "Связь: медленно · " + formatMs(latency);
        return "Связь: плохо · " + formatMs(latency);
    }

    function dotClass() {
        if (state.quality === "offline" || state.quality === "poor") return "error";
        if (state.quality === "slow") return "partial";
        if (state.quality === "excellent" || state.quality === "good") return "ok";
        return "empty";
    }

    function render() {
        state.quality = classify();
        var el = document.getElementById("statusbar-connection");
        if (!el) return;
        var sse = "—";
        try {
            if (window.SSEModule && typeof window.SSEModule.isConnected === "function") {
                sse = window.SSEModule.isConnected() ? "подключено" : "нет";
            }
        } catch (e) {
            sse = "—";
        }
        if (el.dataset.quality !== state.quality || !el.firstChild) {
            el.innerHTML =
                '<span class="status-bar__dot status-bar__dot--' + dotClass() + '"></span> ' +
                statusText();
            el.dataset.quality = state.quality;
        }
        el.title =
            "HTTP p50: " + formatMs(percentile(state.samples, 0.5)) +
            "; p95: " + formatMs(percentile(state.samples, 0.95)) +
            "; ошибки: " + Math.round(errorRate() * 100) + "%" +
            "; SSE: " + sse;
    }

    function recordPing(duration, ok) {
        state.lastPingAt = Date.now();
        if (ok) {
            state.samples.push(duration);
            if (state.samples.length > SAMPLE_LIMIT) state.samples.shift();
            state.failures = 0;
            state.lastLatency = duration;
        } else {
            state.failures += 1;
        }
        render();
    }

    function ping() {
        if (typeof navigator !== "undefined" && !navigator.onLine) {
            state.online = false;
            render();
            return;
        }
        var started = now();
        fetch(PING_URL + Date.now(), {
            method: "GET",
            cache: "no-store",
            credentials: "same-origin"
        }).then(function (response) {
            recordPing(now() - started, response.ok);
        }).catch(function () {
            recordPing(now() - started, false);
        });
    }

    function recordRequest(url, status, duration, ok) {
        if (String(url).indexOf(PING_URL) === 0) return;
        state.requestSamples.push(duration);
        state.requestResults.push(Boolean(ok) && status < 500);
        if (state.requestSamples.length > SAMPLE_LIMIT) state.requestSamples.shift();
        if (state.requestResults.length > SAMPLE_LIMIT) state.requestResults.shift();
        if (!state.samples.length) {
            state.lastLatency = duration;
            render();
        }
    }

    function installFetchInstrumentation() {
        if (!window.fetch || window.fetch.__ddsConnectionWrapped) return;
        var original = window.fetch;
        var wrapped = function (input, init) {
            var url = typeof input === "string" ? input : (input && input.url) || "";
            var started = now();
            return original.apply(this, arguments).then(function (response) {
                recordRequest(url, response.status, now() - started, response.ok);
                return response;
            }, function (error) {
                recordRequest(url, 0, now() - started, false);
                throw error;
            });
        };
        wrapped.__ddsConnectionWrapped = true;
        window.fetch = wrapped;
    }

    function start() {
        installFetchInstrumentation();
        if (typeof window.addEventListener === "function") {
            window.addEventListener("online", function () {
                state.online = true;
                state.failures = 0;
                render();
                ping();
            });
            window.addEventListener("offline", function () {
                state.online = false;
                render();
            });
        }
        render();
        ping();
        setInterval(ping, PING_INTERVAL_MS);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", start);
    } else {
        start();
    }

    window.ConnectionMonitor = {
        getState: function () {
            return {
                quality: state.quality,
                online: state.online,
                samples: state.samples.slice(),
                requestSamples: state.requestSamples.slice(),
                requestResults: state.requestResults.slice(),
                failures: state.failures,
                lastLatency: state.lastLatency
            };
        },
        ping: ping,
        recordRequest: recordRequest
    };
})();
