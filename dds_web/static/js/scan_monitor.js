/**
 * Мониторинг сканирования и статус-бар DDS.
 */
(function () {
    "use strict";

    var DocumentUtils = window.DocumentUtils;

    function _scanEscape(value) {
        return (typeof DocumentUtils !== "undefined" && DocumentUtils.escapeHtml)
            ? DocumentUtils.escapeHtml(String(value))
            : String(value);
    }

    function _setScanBar(text, dot, title) {
        var el = document.getElementById("statusbar-scan");
        if (!el) return;
        el.innerHTML =
            '<span class="status-bar__dot status-bar__dot--' + dot + '"></span> ' +
            _scanEscape(text);
        if (title) {
            el.title = title;
        } else {
            el.removeAttribute("title");
        }
    }

    function _setIndexBar(text, dot, title) {
        var el = document.getElementById("statusbar-index");
        if (!el) return;
        el.innerHTML =
            '<span class="status-bar__dot status-bar__dot--' + dot + '"></span> ' +
            _scanEscape(text);
        if (title) {
            el.title = title;
        } else {
            el.removeAttribute("title");
        }
    }

    function _scanStageLabel(stage) {
        var labels = {
            directory_scan: "обход каталога",
            started: "старт",
            hashing: "хеширование",
            extracting: "извлечение текста",
            writing: "запись индекса",
            finalizing: "финализация индекса",
            done: "завершено"
        };
        return labels[stage] || stage || "";
    }

    function _scanCounters(data) {
        var parts = [];
        if (typeof data.indexed_files === "number") {
            parts.push("новых " + data.indexed_files);
        }
        if (typeof data.duplicate_files === "number") {
            parts.push("дубл. " + data.duplicate_files);
        }
        if (typeof data.error_files === "number" && data.error_files > 0) {
            parts.push("ошибок " + data.error_files);
        }
        if (typeof data.skipped_files === "number" && data.skipped_files > 0) {
            parts.push("без изменений " + data.skipped_files);
        }
        return parts;
    }

    function _formatScanDuration(seconds) {
        var total = Math.max(0, Math.round(seconds || 0));
        var minutes = Math.floor(total / 60);
        var rest = total % 60;
        if (minutes >= 60) {
            return Math.floor(minutes / 60) + " ч " +
                (minutes % 60 < 10 ? "0" : "") + (minutes % 60) + " мин";
        }
        return minutes + ":" + (rest < 10 ? "0" : "") + rest;
    }

    function _pageHidden() {
        return typeof document !== "undefined" && document.hidden;
    }

    function _refreshScanAfterSseError() {
        if (_pageHidden()) {
            // Hidden tab: do not create background polling traffic.
            return;
        }
        var attempts = Number(window.__ddsSseRecoveryAttempts || 0) + 1;
        window.__ddsSseRecoveryAttempts = attempts;
        if (attempts > 5) {
            _scanMonitoringStarted = false;
            _setScanBar(
                "Сканирование: live-обновления недоступны",
                "error",
                "SSE не восстановился после нескольких попыток; проверьте /api/scan/status."
            );
            return;
        }
        _setScanBar(
            "Сканирование: нет live-обновлений — проверяю состояние…",
            "error",
            "SSE-поток прерван; выполняется резервная проверка /api/scan/status."
        );
        setTimeout(function () {
            fetch("/api/scan/status")
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (data.status === "running") {
                        _scanMonitoringStarted = false;
                        startScanMonitoring();
                    } else if (!data.secondary_pending) {
                        // Скан уже завершён: дальнейшие reconnect-циклы
                        // не нужны. Останавливаем SSE и показываем
                        // состояние индекса/последнего скана.
                        if (typeof SSEModule !== "undefined") {
                            SSEModule.disconnect();
                        }
                        updateScanStatusHint(false);
                    } else {
                        updateScanStatusHint(false);
                    }
                })
                .catch(function () {
                    _setScanBar(
                        "Сканирование: статус недоступен",
                        "partial",
                        "Не удалось получить /api/scan/status; связь проверяется отдельно."
                    );
                });
        }, 2000);
    }

    function _stopScanWatch() {
        if (window._ddsScanWatchTimer) {
            clearInterval(window._ddsScanWatchTimer);
            window._ddsScanWatchTimer = null;
        }
        window._ddsScanWatchAttempts = 0;
    }

    function _watchScanAfterCompletion() {
        if (window._ddsScanWatchTimer) return;
        window._ddsScanWatchAttempts = 0;
        window._ddsScanWatchTimer = setInterval(function () {
            if (_pageHidden()) { return; }
            if (_scanMonitoringStarted) {
                _stopScanWatch();
                return;
            }
            window._ddsScanWatchAttempts += 1;
            fetch("/api/scan/status")
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (data.status === "running") {
                        _scanMonitoringStarted = false;
                        _stopScanWatch();
                        startScanMonitoring();
                    } else if (!data.secondary_pending ||
                            window._ddsScanWatchAttempts >= 6) {
                        _stopScanWatch();
                    }
                })
                .catch(function () {
                    if (window._ddsScanWatchAttempts >= 6) {
                        _stopScanWatch();
                    }
                });
        }, 10000);
    }


    function updateScanStatusHint(forceRefresh) {
        if (forceRefresh && _scanMonitoringStarted) {
            _setScanBar(
                "Сканирование: идёт сканирование — пересчёт индекса недоступен",
                "running",
                "Дождитесь завершения scan, затем обновите состояние индекса."
            );
            return;
        }
        if (forceRefresh) {
            _setIndexBar("Индекс: обновление состояния…", "running",
                "Запрашивается /api/index/status");
        }

        var url = "/api/index/status";
        if (forceRefresh) {
            url += "?refresh=true";
        }
        fetch(url)
            .then(function (response) {
                if (!response.ok) {
                    throw new Error("Ошибка получения состояния");
                }
                return response.json();
            })
            .then(function (data) {
                var state = data.state;
                var message = data.message || "";
                var dot = "partial";
                var text = "Состояние индекса: " + (state || "неизвестно");

                // Кэш индекса после старта пуст. НЕ запускаем
                // автоматически тяжёлый пересчёт: на больших
                // каталогах он занимает минуты и создаёт ложное
                // «нет связи», хотя API и поиск работают.
                if (state === "unknown" && !forceRefresh) {
                    text = data.search_available
                        ? "Индекс: поиск доступен · проверка не выполнялась"
                        : "Индекс: поиск недоступен · проверка не выполнялась";
                    dot = "partial";
                }

                if (/недоступен/i.test(message)) {
                    text = "Каталог РД недоступен";
                    dot = "error";
                } else {
                    switch (state) {
                        case "fully_indexed":
                            text = "Индекс готов · " + data.indexed_files + " док.";
                            if (data.duplicate_files_on_disk > 0) {
                                text += " · дубл. " + data.duplicate_files_on_disk;
                            }
                            if (data.excluded_files > 0) {
                                text += " · исключено " + data.excluded_files;
                            }
                            dot = "ok";
                            break;
                        case "needs_update":
                            text = "Индекс устарел · " + data.unindexed_files + " файл(ов)";
                            dot = "partial";
                            break;
                        case "partially_indexed":
                            text = "Индекс неполный · " + data.indexed_files +
                                "/" + data.total_files_in_directory;
                            dot = "partial";
                            break;
                        case "empty":
                            text = "Индекс пуст · " + data.total_files_in_directory + " файлов";
                            dot = "empty";
                            break;
                        case "no_source_files":
                            text = "Нет файлов в каталоге РД";
                            dot = "empty";
                            break;
                        case "unknown":
                            if (!forceRefresh) {
                                text = data.search_available
                                    ? "Индекс: поиск доступен · проверка не выполнялась"
                                    : "Индекс: поиск недоступен · проверка не выполнялась";
                                dot = "partial";
                            } else {
                                text = "Индекс: неизвестно";
                                dot = "partial";
                            }
                            break;
                    }
                    if (data.search_available === false &&
                        state !== "no_source_files") {
                        text += " · поиск недоступен";
                        dot = "error";
                    }
                }
                _setIndexBar(text, dot, message);
            })
            .catch(function () {
                _setIndexBar(
                    "Индекс: обновление не завершено · повторите позже",
                    "partial",
                    "Сервер не завершил пересчёт индекса; соединение при этом доступно."
                );
            });
    }

    /* ==============================================================
       6. Обновление статуса поиска (расширенная версия)
       ============================================================== */

    /**
     * Обновляет информацию о поиске в статус-баре.
     *
     * Поле ``total`` — количество уникальных документов
     * (серверная группировка результатов поиска). Подпись в
     * статус-баре — «Документов: N».
     *
     * @param {string} query — фактически использованный поисковый запрос.
     * @param {number} total — общее количество документов.
     * @param {Object} [appliedFilters] — объект с фактически применёнными
     *   фильтрами: { object_code, discipline_code, document_type_code,
     *   unmatched_only }.
     *   Если не передан, фильтры считаются пустыми.
     */
    function updateSearchStatus(query, total, appliedFilters) {
        var queryEl = document.getElementById("statusbar-query");
        var filtersEl = document.getElementById("statusbar-filters");
        var countEl = document.getElementById("statusbar-results-count");

        if (queryEl) {
            queryEl.textContent = query ? 'Запрос: "' + query + '"' : "Запрос: —";
        }

        appliedFilters = appliedFilters || {};
        if (filtersEl) {
            var filterParts = [];
            if (appliedFilters.object_code) {
                filterParts.push("объект " + appliedFilters.object_code);
            }
            if (appliedFilters.discipline_code) {
                filterParts.push("дисц. " + appliedFilters.discipline_code);
            }
            if (appliedFilters.document_type_code) {
                filterParts.push("тип " + appliedFilters.document_type_code);
            }
            if (appliedFilters.unmatched_only) {
                filterParts.push("несоответств.");
            }
            if (appliedFilters.file_name) {
                filterParts.push("имя " + appliedFilters.file_name);
            }
            if (appliedFilters.only_fd) filterParts.push("FD");
            if (appliedFilters.only_as) filterParts.push("AS");
            if (appliedFilters.only_tqr) filterParts.push("TQR");
            if (appliedFilters.latest_only) filterParts.push("только новые");
            if (appliedFilters.sort && appliedFilters.sort !== "relevance") {
                filterParts.push("сортировка " + appliedFilters.sort);
            }
            filtersEl.textContent = filterParts.length
                ? "Фильтры: " + filterParts.join(" · ")
                : "Фильтры: —";
        }

        if (countEl) {
            countEl.textContent = typeof total === "number"
                ? "Документов: " + total
                : "Документов: —";
        }

        _renderActiveFilters(appliedFilters);
    }

    function _renderActiveFilters(appliedFilters) {
        if (window.SearchPanel && typeof window.SearchPanel.render === "function") {
            window.SearchPanel.render(appliedFilters);
        }
    }

    /* ==============================================================
       7. Мониторинг сканирования через SSE
       ============================================================== */

    var _scanMonitoringStarted = false;
    var _scanHandlersRegistered = false;
    var _scanWarningCount = 0;

    function _setScanWarningCount(count) {
        _scanWarningCount = count;
        var el = document.getElementById("statusbar-warnings");
        if (!el) return;
        el.textContent = "⚠ " + count;
        el.hidden = count === 0;
    }

    function startScanMonitoring() {
        if (typeof SSEModule === "undefined") {
            return;
        }
        _setScanBar("Сканирование: подключение к потоку прогресса…", "running",
            "Устанавливается SSE-подключение /api/scan/progress.");
        _scanWarningCount = 0;
        _setScanWarningCount(0);
        _scanMonitoringStarted = true;
        if (!_scanHandlersRegistered) {
            _scanHandlersRegistered = true;

            SSEModule.onProgress(function (data) {
                window.__ddsSseRecoveryAttempts = 0;
                var percent = typeof data.progress_percent === "number"
                    ? data.progress_percent : 0;
                var parts = ["Сканирование: " + percent.toFixed(1) + "%"];
                var stage = _scanStageLabel(data.stage);
                if (stage) parts.push(stage);
                if (data.total_files > 0) {
                    parts.push(data.processed_files + "/" + data.total_files);
                }
                parts = parts.concat(_scanCounters(data));
                if (typeof data.elapsed_seconds === "number" &&
                    data.elapsed_seconds > 0) {
                    parts.push("прошло " +
                        _formatScanDuration(data.elapsed_seconds));
                }
                var eta = data.eta_seconds;
                if (percent < 2) {
                    parts.push("оценка…");
                } else if (typeof eta === "number" && eta > 0 && eta < 21600) {
                    parts.push("~" + _formatScanDuration(eta));
                }
                var text = parts.join(" · ");
                var title = text + " · файл: " + (data.current_file || "—");
                if (typeof data.elapsed_seconds === "number") {
                    title += " · прошло " + _formatScanDuration(data.elapsed_seconds);
                }
                _setScanBar(
                    text,
                    data.error_files > 0 ? "error" : "running",
                    title
                );
            });

            SSEModule.onComplete(function (data) {
                var statusText = data.status || "completed";
                var displayStatus = statusText;
                if (statusText === "completed") displayStatus = "завершено";
                else if (statusText === "completed_with_errors") {
                    displayStatus = "завершено с ошибками";
                } else if (statusText === "interrupted") displayStatus = "прервано";
                else if (statusText === "error") displayStatus = "ошибка";
                var parts = ["Сканирование: " + displayStatus];
                if (data.total_files > 0) {
                    parts.push(data.processed_files + "/" + data.total_files);
                }
                parts = parts.concat(_scanCounters(data));
                if (typeof data.elapsed_seconds === "number" &&
                    data.elapsed_seconds > 0) {
                    parts.push("за " + _formatScanDuration(data.elapsed_seconds));
                }
                var dot = statusText === "completed"
                    ? "ok"
                    : (statusText === "completed_with_errors" ||
                       statusText === "interrupted" ? "partial" : "error");
                var summary = parts.join(" · ");
                _setScanBar(summary, dot, summary);
                if (statusText !== "completed") {
                    _scanMonitoringStarted = false;
                    _watchScanAfterCompletion();
                }
                if (typeof UIStateManager !== "undefined") {
                    UIStateManager.update({ scan_status: statusText });
                }
            });

            SSEModule.onSecondaryStarted(function () {
                _setScanBar(
                    "Сканирование: вторичная обработка — обновление метаданных и модулей…",
                    "running",
                    "После primary-скана обновляются метаданные и модули."
                );
            });

            SSEModule.onSecondaryProgress(function (data) {
                window.__ddsSseRecoveryAttempts = 0;
                var percent = typeof data.progress_percent === "number"
                    ? data.progress_percent : 0;
                var stage = data.stage || "";
                var stageLabel = stage === "modules"
                    ? "модули" + (data.module_name ? " (" + data.module_name + ")" : "")
                    : (stage === "metadata_update" ? "обновление метаданных"
                        : (stage === "document_relations" ? "связи документов"
                            : (stage === "native_files" ? "native-файлы"
                                : stage)));
                var text = "Сканирование: вторичная обработка " +
                    percent.toFixed(1) + "%";
                if (stageLabel) text += " · " + stageLabel;
                if (data.total_documents > 0) {
                    text += " · " + data.processed_documents +
                        "/" + data.total_documents;
                }
                _setScanBar(text, "running", text);
            });

            SSEModule.onSecondaryCompleted(function (data) {
                var statusText = data.status || "completed";
                var displayStatus = statusText;
                if (statusText === "completed") displayStatus = "завершено";
                else if (statusText === "completed_with_errors") {
                    displayStatus = "завершено с ошибками";
                } else if (statusText === "error") displayStatus = "ошибка";
                var text = "Сканирование: " + displayStatus +
                    " (вторичная обработка)";
                if (data.total_documents > 0) {
                    text += " · " + data.processed_documents +
                        "/" + data.total_documents;
                }
                if (data.errors > 0) text += " · ошибок " + data.errors;
                _setScanBar(
                    text,
                    statusText === "completed" ? "ok" : "partial",
                    text
                );
                _scanMonitoringStarted = false;
                _watchScanAfterCompletion();
                if (typeof UIStateManager !== "undefined") {
                    UIStateManager.update({
                        scan_status: statusText === "completed" ? "idle" : "error"
                    });
                }
                // После secondary не запускаем автоматический тяжёлый
                // refresh: он занимает минуты и блокирует scan_executor.
                // Показываем кэш; пользователь может обновить вручную.
                updateScanStatusHint(false);
            });

            SSEModule.onWarning(function (data) {
                _setScanWarningCount(_scanWarningCount + 1);
                var message = data.message || data.error_message || "предупреждение";
                _setScanBar(
                    "Сканирование: " + message,
                    "partial",
                    message
                );
            });

            SSEModule.onCancelRequested(function () {
                _setScanBar(
                    "Сканирование: остановка запрошена — ждём завершения текущей операции…",
                    "partial",
                    "Отмена кооперативная: скан остановится после текущего файла/пакета."
                );
            });

            SSEModule.onCancelled(function (data) {
                _scanMonitoringStarted = false;
                var text = "Сканирование: прервано";
                _setScanBar(text, "partial", text);
                if (typeof UIStateManager !== "undefined") {
                    UIStateManager.update({ scan_status: "interrupted" });
                }
                _watchScanAfterCompletion();
            });

            SSEModule.onError(function () {
                _scanMonitoringStarted = false;
                _refreshScanAfterSseError();
                _watchScanAfterCompletion();
            });
        }
        SSEModule.connect();
    }

    window.addEventListener("dds:scan-cancel-requested", function () {
        _setScanBar(
            "Сканирование: остановка запрошена — ждём завершения текущей операции…",
            "partial",
            "Отмена кооперативная: скан остановится после текущего файла/пакета."
        );
    });


    function renderFilterChipsFromState() {
        if (window.SearchPanel && typeof window.SearchPanel.render === "function") {
            window.SearchPanel.render();
        }
    }

    window.ScanMonitor = {
        setBar: _setScanBar,
        renderFilters: renderFilterChipsFromState,
        counters: _scanCounters,
        updateSearchStatus: updateSearchStatus,
        updateHint: updateScanStatusHint,
        start: startScanMonitoring,
        watchAfterCompletion: _watchScanAfterCompletion
    };
})();
