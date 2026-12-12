/**
 * UI-инициализация DDS: status bar, scrollbar, database recovery.
 */
(function () {
    "use strict";

    function setupConditionalScrollbar() {
        var content = document.querySelector(".editor-content");
        if (!content) return;

        var updateScrollState = function () {
            if (content.scrollHeight > content.clientHeight) {
                content.classList.add("has-scroll");
                content.classList.remove("no-scroll");
            } else {
                content.classList.add("no-scroll");
                content.classList.remove("has-scroll");
            }
        };

        updateScrollState();

        var mutationObserver = new MutationObserver(function () {
            clearTimeout(mutationObserver._timeout);
            mutationObserver._timeout = setTimeout(updateScrollState, 100);
        });
        mutationObserver.observe(content, {
            childList: true,
            subtree: true,
            characterData: true
        });

        var resizeObserver = new ResizeObserver(function () {
            clearTimeout(resizeObserver._timeout);
            resizeObserver._timeout = setTimeout(updateScrollState, 100);
        });
        resizeObserver.observe(content);

        window._scrollObservers = {
            mutation: mutationObserver,
            resize: resizeObserver
        };
    }

    function setupDatabaseRecovery() {
        var open = document.getElementById("db-restore-open");
        var form = document.getElementById("db-restore-form");
        var select = document.getElementById("db-restore-select");
        var submit = document.getElementById("db-restore-submit");
        var status = document.getElementById("db-restore-status");
        if (!open || !form || !select || !submit) return;

        open.addEventListener("click", function () {
            window.DdsApi.getJson("/api/database/restore/candidates")
                .then(function (data) {
                    var items = data.candidates || [];
                    select.textContent = "";
                    items.forEach(function (item) {
                        var option = document.createElement("option");
                        option.value = item.path;
                        option.textContent = item.path.split("/").pop() +
                            " (документов: " + (item.documents || 0) + ")";
                        select.appendChild(option);
                    });
                    if (!items.length) {
                        status.textContent = "Валидных backup не найдено.";
                        submit.disabled = true;
                    } else {
                        status.textContent = "Выберите backup с целостной БД.";
                        submit.disabled = false;
                    }
                    form.hidden = false;
                })
                .catch(function () {
                    status.textContent = "Не удалось получить список backup.";
                });
        });

        submit.addEventListener("click", function () {
            var path = select.value;
            if (!path) return;
            if (!window.confirm("Заменить исходную БД выбранным backup? " +
                    "Повреждённый файл будет сохранён рядом.")) return;
            submit.disabled = true;
            if (typeof DDSOperations !== "undefined") {
                status.textContent = "Восстановление выполняется…";
                DDSOperations.start(
                    "database-restore",
                    "Восстановление backup",
                    "/api/database/restore?background=true",
                    {
                        method: "POST",
                        headers: {"Content-Type": "application/json"},
                        body: JSON.stringify({backup_path: path, confirm: true}),
                    }
                );
                return;
            }
            window.DdsApi.postJson("/api/database/restore", {
                backup_path: path,
                confirm: true,
            })
                .then(function () {
                    status.textContent =
                        "БД восстановлена. Перезапустите DDS.";
                })
                .catch(function (error) {
                    status.textContent = "Ошибка: " + error.message;
                    submit.disabled = false;
                });
        });
        if (!window.__ddsDatabaseRestoreListener) {
            window.__ddsDatabaseRestoreListener = true;
            window.addEventListener("dds:operation-complete", function (event) {
                var detail = event.detail || {};
                if (detail.type !== "database-restore") return;
                var statusNode = document.getElementById("db-restore-status");
                var submitNode = document.getElementById("db-restore-submit");
                if (submitNode) submitNode.disabled = false;
                if (!statusNode) return;
                statusNode.textContent = detail.ok
                    ? "БД восстановлена. Перезапустите DDS."
                    : "Ошибка: " + (detail.error || "неизвестная ошибка");
            });
        }
    }

    /* ==============================================================
       9. Инициализация панели статуса
       ============================================================== */

    function initStatusBar() {
        window.DdsApi.getJson("/api/scan/status")
            .then(function (data) {
                if (typeof UIStateManager !== "undefined") {
                    UIStateManager.update({ scan_status: data.status });
                }
                if (typeof data.documents === "number") {
                    window.ScanMonitor.updateSearchStatus("", data.documents, {});
                }
                if (data.secondary_pending && data.status !== "running") {
                    window.ScanMonitor.setBar(
                        "Сканирование: требуется вторичное заполнение метаданных и связей…",
                        "partial",
                        "Фоновое восстановление после частичного/аварийного скана."
                    );
                    setTimeout(initStatusBar, 3000);
                    return;
                }
                if (data.status === "running") {
                    window.ScanMonitor.start();
                } else if (data.status === "completed_with_errors" ||
                           data.status === "error" ||
                           data.status === "interrupted") {
                    var label = data.status === "completed_with_errors"
                        ? "завершено с ошибками"
                        : (data.status === "interrupted" ? "прервано" : "ошибка");
                    var parts = ["Последнее сканирование: " + label];
                    if (data.total_files > 0) {
                        parts.push(data.processed_files + "/" + data.total_files);
                    }
                    parts = parts.concat(window.ScanMonitor.counters(data));
                    var text = parts.join(" · ");
                    window.ScanMonitor.setBar(text,
                        data.status === "completed_with_errors" ? "partial" : "error",
                        text);
                } else {
                    // Не форсируем тяжёлый пересчёт на каждой загрузке
                    // страницы: это создавало thundering herd.
                    window.ScanMonitor.updateHint(false);
                }
            })
            .catch(function () {
                window.ScanMonitor.updateHint(false);
            });
        window.ScanMonitor.watchAfterCompletion();
    }


    window.AppUI = {
        initStatusBar: initStatusBar,
        setupDatabaseRecovery: setupDatabaseRecovery,
        setupConditionalScrollbar: setupConditionalScrollbar
    };
})();
