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
        el.innerHTML = '<span class="status-bar__dot status-bar__dot--running"></span> ' +
            "Операция: " + active[names[0]].label + "…";
        el.title = "Открыть панель операций";
    }

    function _renderPanel() {
        var el = document.getElementById("operations-status");
        if (!el) return;
        var names = Object.keys(active);
        if (names.length) {
            el.textContent = names.map(function (name) {
                return active[name].label + " — выполняется…";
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

    function start(type, label, url) {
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

        var options = controller ? { signal: controller.signal } : {};
        fetch(url, options)
            .then(function (response) {
                return response.json().then(function (data) {
                    if (!response.ok) {
                        throw new Error(data.detail || "Операция завершилась с ошибкой");
                    }
                    return data;
                });
            })
            .then(function (data) {
                last = { type: type, label: label, ok: true, data: data };
                window.dispatchEvent(new CustomEvent("dds:operation-complete", {
                    detail: { type: type, label: label, ok: true, data: data }
                }));
            })
            .catch(function (error) {
                if (error && error.name === "AbortError") return;
                last = {
                    type: type,
                    label: label,
                    ok: false,
                    error: error.message || "неизвестная ошибка"
                };
                window.dispatchEvent(new CustomEvent("dds:operation-complete", {
                    detail: {
                        type: type,
                        label: label,
                        ok: false,
                        error: last.error
                    }
                }));
            })
            .finally(function () {
                delete active[type];
                _jobBar();
                _renderPanel();
                if (type === "index-refresh" && window.ScanMonitor) {
                    window.ScanMonitor.updateHint(false);
                }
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
