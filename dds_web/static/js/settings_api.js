/**
 * REST-клиент настроек, сканирования и модулей DDS.
 * Выделен из settings.js как отдельный frontend-модуль.
 */
(function () {
    "use strict";

    var SettingsAPI = {
        getScanStatus: function () {
            return fetch("/api/scan/status")
                .then(function (response) {
                    if (!response.ok) {
                        throw new Error("Ошибка загрузки статуса сканирования");
                    }
                    return response.json();
                });
        },

        startScan: function () {
            return fetch("/api/scan/start", { method: "POST" })
                .then(function (response) {
                    if (!response.ok) {
                        return response.json().then(function (data) {
                            throw new Error(data.detail || "Ошибка запуска сканирования");
                        });
                    }
                    return response.json();
                });
        },

        cancelScan: function () {
            return fetch("/api/scan/cancel", { method: "POST" })
                .then(function (response) {
                    if (!response.ok) {
                        return response.json().then(function (data) {
                            throw new Error(data.detail || "Ошибка отмены сканирования");
                        });
                    }
                    return response.json();
                });
        },

        getScanErrorStats: function () {
            return fetch("/api/scan/errors/stats")
                .then(function (response) {
                    if (!response.ok) {
                        return response.json().then(function (data) {
                            throw new Error(data.detail || "Ошибка загрузки отчёта об ошибках");
                        });
                    }
                    return response.json();
                });
        },

        getScanErrors: function (scanId, limit, offset) {
            var url = "/api/scan/" + encodeURIComponent(scanId) +
                "/errors?limit=" + encodeURIComponent(limit) +
                "&offset=" + encodeURIComponent(offset);
            return fetch(url)
                .then(function (response) {
                    if (!response.ok) {
                        return response.json().then(function (data) {
                            throw new Error(data.detail || "Ошибка загрузки ошибок сканирования");
                        });
                    }
                    return response.json();
                });
        },

        deleteScanErrors: function (scanId) {
            var url = "/api/scan/" + encodeURIComponent(scanId) + "/errors";
            return fetch(url, { method: "DELETE" })
                .then(function (response) {
                    if (!response.ok) {
                        return response.json().then(function (data) {
                            throw new Error(data.detail || "Ошибка удаления ошибок сканирования");
                        });
                    }
                    return response.json();
                });
        },

        getModules: function () {
            return fetch("/api/modules")
                .then(function (response) {
                    if (!response.ok) {
                        throw new Error("Ошибка загрузки списка модулей");
                    }
                    return response.json();
                });
        },

        getSettings: function () {
            return fetch("/api/settings")
                .then(function (response) {
                    if (!response.ok) {
                        throw new Error("Ошибка загрузки настроек");
                    }
                    return response.json();
                });
        },

        getFileNamesExportInfo: function () {
            return fetch("/api/system/file-names-export")
                .then(function (response) {
                    if (!response.ok) {
                        return response.json().then(function (data) {
                            throw new Error(data.detail || "Ошибка получения пути выгрузки");
                        });
                    }
                    return response.json();
                });
        },

        exportFileNames: function () {
            return fetch("/api/system/file-names-export", { method: "POST" })
                .then(function (response) {
                    if (!response.ok) {
                        return response.json().then(function (data) {
                            throw new Error(data.detail || "Ошибка выгрузки имён");
                        });
                    }
                    return response.json();
                });
        },

        previewRbDocCard: function (file) {
            var form = new FormData();
            form.append("file", file);
            return fetch("/api/system/rb-doc-card/preview", {
                method: "POST",
                body: form
            }).then(function (response) {
                return response.json().then(function (data) {
                    if (!response.ok) {
                        throw new Error(data.detail || "Ошибка проверки RB_DocCard");
                    }
                    return data;
                });
            });
        },

        applyRbDocCard: function (file) {
            var form = new FormData();
            form.append("file", file);
            return fetch("/api/system/rb-doc-card/apply", {
                method: "POST",
                body: form
            }).then(function (response) {
                return response.json().then(function (data) {
                    if (!response.ok) {
                        throw new Error(data.detail || "Ошибка применения RB_DocCard");
                    }
                    return data;
                });
            });
        },

        getLogs: function () {
            return fetch("/api/system/logs")
                .then(function (response) {
                    if (!response.ok) {
                        return response.json().then(function (data) {
                            throw new Error(data.detail || "Ошибка получения логов");
                        });
                    }
                    return response.json();
                });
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
            return fetch("/api/system/tqr-registry/upload", {
                method: "POST",
                body: form,
            }).then(function (response) {
                if (!response.ok) {
                    return response.json().then(function (data) {
                        throw new Error(data.detail || "Ошибка загрузки реестра");
                    });
                }
                return response.json();
            });
        },

        updateSettings: function (data) {
            return fetch("/api/settings", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                },
                body: JSON.stringify(data),
            })
                .then(function (response) {
                    if (!response.ok) {
                        return response.json().then(function (d) {
                            throw new Error(d.detail || "Ошибка обновления настроек");
                        });
                    }
                    return response.json();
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
            var options = controller ? { signal: controller.signal } : {};
            return fetch("/api/database/health" + suffix, options)
                .then(function (response) {
                    if (!response.ok) {
                        return response.json().then(function (d) {
                            throw new Error(d.detail || "Ошибка диагностики БД");
                        });
                    }
                    return response.json();
                })
                .catch(function (error) {
                    if (error && error.name === "AbortError") {
                        throw new Error("Проверка БД не завершилась за 30 секунд.");
                    }
                    throw error;
                })
                .finally(function () {
                    if (timer) clearTimeout(timer);
                });
        },

        createDatabaseBackup: function () {
            return fetch("/api/database/backup", { method: "POST" })
                .then(function (response) {
                    if (!response.ok) {
                        return response.json().then(function (d) {
                            throw new Error(d.detail || "Ошибка backup");
                        });
                    }
                    return response.json();
                });
        },

        getRestoreCandidates: function () {
            return fetch("/api/database/restore/candidates")
                .then(function (response) {
                    if (!response.ok) {
                        throw new Error("Ошибка списка backup");
                    }
                    return response.json();
                });
        },

        getDiagnostics: function () {
            return fetch("/api/diagnostics")
                .then(function (response) {
                    if (!response.ok) {
                        throw new Error("Ошибка загрузки диагностики");
                    }
                    return response.json();
                });
        },

        changePassword: function (username, oldPassword, newPassword) {
            return fetch("/api/auth/change-password", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                },
                body: JSON.stringify({
                    username: username,
                    old_password: oldPassword,
                    new_password: newPassword,
                }),
            })
                .then(function (response) {
                    if (!response.ok) {
                        return response.json().then(function (d) {
                            throw new Error(d.detail || "Ошибка смены пароля");
                        });
                    }
                    return response.json();
                });
        }
    };


    window.SettingsAPI = SettingsAPI;
})();
