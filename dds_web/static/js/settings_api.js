/**
 * REST-клиент настроек, сканирования и модулей DDS.
 * Все запросы идут через DdsApi; здесь остаются только предметные
 * сообщения об ошибках и download-ссылки.
 */
(function () {
    "use strict";

    function api(path, options, fallback) {
        return window.DdsApi.request(path, options).catch(function (error) {
            if (error && error.name === "AbortError") throw error;
            var payload = error && error.payload;
            var detail = payload && (payload.detail || payload.message);
            throw new Error(detail || fallback);
        });
    }

    var SettingsAPI = {
        getScanStatus: function () {
            return api("/api/scan/status", { method: "GET" },
                "Ошибка загрузки статуса сканирования");
        },

        startScan: function () {
            return api("/api/scan/start", { method: "POST" },
                "Ошибка запуска сканирования");
        },

        cancelScan: function () {
            return api("/api/scan/cancel", { method: "POST" },
                "Ошибка отмены сканирования");
        },

        getScanErrorStats: function () {
            return api("/api/scan/errors/stats", { method: "GET" },
                "Ошибка загрузки отчёта об ошибках");
        },

        getScanErrors: function (scanId, limit, offset) {
            var url = "/api/scan/" + encodeURIComponent(scanId) +
                "/errors?limit=" + encodeURIComponent(limit) +
                "&offset=" + encodeURIComponent(offset);
            return api(url, { method: "GET" },
                "Ошибка загрузки ошибок сканирования");
        },

        deleteScanErrors: function (scanId) {
            var url = "/api/scan/" + encodeURIComponent(scanId) + "/errors";
            return api(url, { method: "DELETE" },
                "Ошибка удаления ошибок сканирования");
        },

        getModules: function () {
            return api("/api/modules", { method: "GET" },
                "Ошибка загрузки списка модулей");
        },

        getSettings: function () {
            return api("/api/settings", { method: "GET" },
                "Ошибка загрузки настроек");
        },

        getFileNamesExportInfo: function () {
            return api("/api/system/file-names-export", { method: "GET" },
                "Ошибка получения пути выгрузки");
        },

        exportFileNames: function () {
            return api("/api/system/file-names-export", { method: "POST" },
                "Ошибка выгрузки имён");
        },

        previewRbDocCard: function (file) {
            var form = new FormData();
            form.append("file", file);
            return api("/api/system/rb-doc-card/preview",
                { method: "POST", body: form }, "Ошибка проверки RB_DocCard");
        },

        applyRbDocCard: function (file) {
            var form = new FormData();
            form.append("file", file);
            return api("/api/system/rb-doc-card/apply",
                { method: "POST", body: form }, "Ошибка применения RB_DocCard");
        },

        getLogs: function () {
            return api("/api/system/logs", { method: "GET" },
                "Ошибка получения логов");
        },

        downloadLog: function (name) {
            var link = document.createElement("a");
            link.href = "/api/system/logs/download?name=" + encodeURIComponent(name);
            link.download = name || "dds.log";
            link.style.display = "none";
            document.body.appendChild(link);
            link.click();
            link.remove();
        },

        downloadAllLogs: function () {
            var link = document.createElement("a");
            link.href = "/api/system/logs/archive";
            link.download = "dds_logs.zip";
            link.style.display = "none";
            document.body.appendChild(link);
            link.click();
            link.remove();
        },

        downloadFileNamesExport: function () {
            var link = document.createElement("a");
            link.href = "/api/system/file-names-export/download";
            link.download = "dds_file_names.db";
            link.style.display = "none";
            document.body.appendChild(link);
            link.click();
            link.remove();
        },

        uploadTqrRegistry: function (file) {
            var form = new FormData();
            form.append("file", file);
            return api("/api/system/tqr-registry/upload",
                { method: "POST", body: form }, "Ошибка загрузки реестра");
        },

        updateSettings: function (data) {
            return window.DdsApi.postJson("/api/settings", data).catch(function (error) {
                if (error && error.name === "AbortError") throw error;
                var payload = error && error.payload;
                var detail = payload && (payload.detail || payload.message);
                throw new Error(detail || "Ошибка обновления настроек");
            });
        },

        getDatabaseHealth: function (deep) {
            var suffix = deep ? "?deep=true" : "";
            var controller = typeof AbortController !== "undefined"
                ? new AbortController()
                : null;
            var timer = controller
                ? setTimeout(function () { controller.abort(); }, 30000)
                : null;
            var options = controller ? { method: "GET", signal: controller.signal }
                : { method: "GET" };
            return api("/api/database/health" + suffix, options,
                "Ошибка диагностики БД")
                .catch(function (error) {
                    if (controller && controller.signal.aborted) {
                        throw new Error(
                            "Проверка БД не завершилась за 30 секунд.");
                    }
                    throw error;
                })
                .finally(function () {
                    if (timer) clearTimeout(timer);
                });
        },

        createDatabaseBackup: function () {
            return api("/api/database/backup", { method: "POST" },
                "Ошибка backup");
        },

        getRestoreCandidates: function () {
            return api("/api/database/restore/candidates", { method: "GET" },
                "Ошибка списка backup");
        },

        getDiagnostics: function () {
            return api("/api/diagnostics", { method: "GET" },
                "Ошибка загрузки диагностики");
        },

        changePassword: function (username, oldPassword, newPassword) {
            return window.DdsApi.postJson("/api/auth/change-password", {
                username: username,
                old_password: oldPassword,
                new_password: newPassword,
            }).catch(function (error) {
                if (error && error.name === "AbortError") throw error;
                var payload = error && error.payload;
                var detail = payload && (payload.detail || payload.message);
                throw new Error(detail || "Ошибка смены пароля");
            });
        }
    };

    window.SettingsAPI = SettingsAPI;
})();
