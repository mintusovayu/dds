/**
 * Фоновые операции DDS: проверка индекса и БД.
 *
 * Операции не блокируют интерфейс. Статус показывается в отдельном
 * элементе statusbar-job, результаты — в панели «Операции».
 */
(function () {
    "use strict";

    var active = Object.create(null);
    var last = null;

    function _jobBar() {
        var el = document.getElementById("statusbar-job");
        if (!el) return;
        var names = Object.keys(active);
        if (!names.length) {
            el.hidden = true;
            el.textContent = "";
            return;
        }
        el.hidden = false;
        var first = active[names[0]];
        var suffix = first.stage
            ? " · " + first.stage + (first.progress != null ? " " + Math.round(first.progress) + "%" : "")
            : "…";
        el.innerHTML = '<span class="status-bar__dot status-bar__dot--running"></span> ' +
            "Операция: " + first.label + suffix;
        el.title = "Открыть панель операций";
    }

    function _renderPanel() {
        var el = document.getElementById("operations-status");
        if (!el) return;
        var names = Object.keys(active);
        if (names.length) {
            el.textContent = names.map(function (name) {
                var op = active[name];
                return op.label + " — " + (op.message || "выполняется…") +
                    (op.progress != null ? " (" + Math.round(op.progress) + "%)" : "");
            }).join("; ");
            return;
        }
        if (!last) {
            el.textContent = "Нет активных операций.";
            return;
        }
        if (last.ok) {
            el.textContent = last.label + ": завершено.";
        } else {
            el.textContent = last.label + ": " + last.error;
        }
    }

    function openPanel() {
        var panel = document.getElementById("operations-panel");
        if (!panel) return;
        panel.hidden = false;
        _renderPanel();
    }

    function closePanel() {
        var panel = document.getElementById("operations-panel");
        if (panel) panel.hidden = true;
    }

    function _finish(type, label, ok, data, error) {
        last = ok
            ? { type: type, label: label, ok: true, data: data }
            : { type: type, label: label, ok: false, error: error };
        window.dispatchEvent(new CustomEvent("dds:operation-complete", {
            detail: ok
                ? { type: type, label: label, ok: true, data: data }
                : { type: type, label: label, ok: false, error: error }
        }));
        delete active[type];
        _jobBar();
        _renderPanel();
        if (type === "index-refresh" && window.ScanMonitor) {
            window.ScanMonitor.updateHint(false);
        }
    }

    function _poll(type, label, operationId) {
        var url = "/api/database/operations/" + encodeURIComponent(operationId);
        fetch(url, { cache: "no-store" })
            .then(function (response) {
                if (!response.ok) throw new Error("Статус операции недоступен");
                return response.json();
            })
            .then(function (state) {
                var current = active[type];
                if (!current) return;
                current.stage = state.stage || "";
                current.message = state.message || "";
                current.progress = state.progress;
                _jobBar();
                _renderPanel();
                if (state.status === "done") {
                    _finish(type, label, true, state.result || {});
                    return;
                }
                if (state.status === "failed") {
                    _finish(type, label, false, null, state.error || "операция завершилась с ошибкой");
                    return;
                }
                setTimeout(function () { _poll(type, label, operationId); }, 500);
            })
            .catch(function (error) {
                _finish(type, label, false, null, error.message || "неизвестная ошибка");
            });
    }

    function start(type, label, url, options) {
        if (active[type]) return false;
        var controller = typeof AbortController !== "undefined"
            ? new AbortController()
            : null;
        active[type] = {
            label: label,
            controller: controller
        };
        _jobBar();
        _renderPanel();

        var requestOptions = Object.assign({}, options || {});
        if (controller) requestOptions.signal = controller.signal;
        fetch(url, requestOptions)
            .then(function (response) {
                return response.json().then(function (data) {
                    if (response.status === 202 && data.operation_id) {
                        var current = active[type];
                        if (current) {
                            current.stage = "queued";
                            current.message = "в очереди";
                        }
                        _poll(type, label, data.operation_id);
                        return null;
                    }
                    if (!response.ok) {
                        throw new Error(data.detail || "Операция завершилась с ошибкой");
                    }
                    return data;
                });
            })
            .then(function (data) {
                if (data === null) return;
                _finish(type, label, true, data);
            })
            .catch(function (error) {
                if (error && error.name === "AbortError") return;
                if (!active[type]) return;
                _finish(type, label, false, null, error.message || "неизвестная ошибка");
            });
        return true;
    }

    function isActive(type) {
        return Boolean(active[type]);
    }

    function bindUi() {
        var job = document.getElementById("statusbar-job");
        var index = document.getElementById("statusbar-index");
        if (job) {
            job.addEventListener("click", openPanel);
            job.addEventListener("keydown", function (event) {
                if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    openPanel();
                }
            });
        }
        if (index) {
            index.addEventListener("click", openPanel);
            index.addEventListener("keydown", function (event) {
                if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    openPanel();
                }
            });
        }
        var close = document.getElementById("operations-close");
        if (close) close.addEventListener("click", closePanel);
        var indexBtn = document.getElementById("operations-index");
        if (indexBtn) {
            indexBtn.addEventListener("click", function () {
                start("index-refresh", "Проверка индекса",
                    "/api/index/status?refresh=true");
            });
        }
        var dbBtn = document.getElementById("operations-db");
        var initData = document.getElementById("main-init-data");
        if (dbBtn && (!initData || initData.dataset.role === "admin")) {
            dbBtn.addEventListener("click", function () {
                start("database-health", "Проверка БД",
                    "/api/database/health");
            });
        } else if (dbBtn) {
            dbBtn.hidden = true;
        }
        var settingsBtn = document.getElementById("operations-settings");
        if (settingsBtn) {
            settingsBtn.addEventListener("click", function () {
                closePanel();
                var settings = document.getElementById("activity-settings");
                if (settings) settings.click();
            });
        }
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", bindUi);
    } else {
        bindUi();
    }

    window.DDSOperations = {
        start: start,
        openPanel: openPanel,
        closePanel: closePanel,
        isActive: isActive
    };
})();
