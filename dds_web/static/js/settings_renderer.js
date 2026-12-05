/**
 * Рендеринг разделов панели настроек DDS.
 */
window.SettingsScanErrorState = window.SettingsScanErrorState || {
    summaryHtml: "Загрузка…",
    listHtml: ""
};
(function () {
    "use strict";

    var DocumentUtils = window.DocumentUtils;
    var SettingsScanErrorState = window.SettingsScanErrorState;

    var SettingsRenderer = {
        renderProfile: function (data) {
            var html =
                '<div class="settings-section">' +
                '<h3>Профиль</h3>' +
                '<table class="settings-table">' +
                '<tr>' +
                '<td class="settings-label">Имя пользователя</td>' +
                '<td>' + DocumentUtils.escapeHtml(data.username || "") + '</td>' +
                '</tr>' +
                '<tr>' +
                '<td class="settings-label">Роль</td>' +
                '<td>' + DocumentUtils.escapeHtml(data.role || "") + '</td>' +
                '</tr>' +
                '</table>' +
                '</div>';
            html +=
                '<div class="settings-section">' +
                '<h4>Смена пароля</h4>' +
                '<form id="settings-change-password-form">' +
                '<div class="settings-form-group">' +
                '<label for="settings-old-password">Текущий пароль</label>' +
                '<input type="password" id="settings-old-password" ' +
                'autocomplete="current-password" required>' +
                '</div>' +
                '<div class="settings-form-group">' +
                '<label for="settings-new-password">Новый пароль</label>' +
                '<input type="password" id="settings-new-password" ' +
                'autocomplete="new-password" required>' +
                '<p class="settings-hint">' +
                'Минимум 10 символов. Не должен совпадать с именем ' +
                'пользователя или состоять только из цифр.' +
                '</p>' +
                '</div>' +
                '<div class="settings-form-group">' +
                '<label for="settings-confirm-password">' +
                'Подтверждение нового пароля</label>' +
                '<input type="password" id="settings-confirm-password" ' +
                'autocomplete="new-password" required>' +
                '</div>' +
                '<button type="submit" class="btn btn--primary">' +
                'Сменить пароль</button>' +
                '</form>' +
                '<div id="settings-profile-message" ' +
                'class="settings-message"></div>' +
                '</div>';
            return html;
        },

        renderInterfaceSection: function () {
            var html =
                '<div class="settings-section">' +
                '<h3>Интерфейс</h3>' +
                '<div class="settings-form-group">' +
                '<label for="settings-theme">Тема оформления</label>' +
                '<select id="settings-theme" class="input">' +
                '<option value="">Загрузка…</option>' +
                '</select>' +
                '<div id="settings-theme-preview" class="theme-preview-grid" ' +
                'aria-label="Предпросмотр тем"></div>' +
                '</div>' +
                '<div class="settings-form-group">' +
                '<label for="settings-density">Плотность</label>' +
                '<select id="settings-density" class="input">' +
                '<option value="comfortable">Обычная</option>' +
                '<option value="compact">Компактная</option>' +
                '</select>' +
                '</div>' +
                '</div>';
            return html;
        },

        renderScanSection: function (data) {
            var indexRefresh = !!data.index_refresh_running;
            var statusText = indexRefresh && data.status !== "running"
                ? "Обновление индекса…"
                : getScanStatusText(data.status);
            var isRunning = data.status === "running";
            var progressPercent = data.progress_percent || 0;
            var html =
                '<div class="settings-section">' +
                '<h3>Сканирование</h3>' +
                '<div class="settings-scan-status">' +
                '<div class="settings-scan-status-row">' +
                '<span class="settings-label">Статус:</span>' +
                '<span id="settings-scan-status-badge" class="settings-value badge--' +
                DocumentUtils.escapeHtml(data.status) + '">' +
                DocumentUtils.escapeHtml(statusText) + '</span>' +
                '</div>';
            if (isRunning ||
                data.status === "completed" ||
                data.status === "completed_with_errors" ||
                data.status === "interrupted" ||
                data.status === "error") {
                html +=
                    '<div class="settings-scan-status-row">' +
                    '<span class="settings-label">Прогресс:</span>' +
                    '<span id="settings-scan-progress-percent" class="settings-value">' +
                    progressPercent.toFixed(1) + '%</span>' +
                    '</div>' +
                    '<div class="settings-progress">' +
                    '<div id="settings-scan-progress-bar" class="settings-progress-bar" ' +
                    'style="width: ' + progressPercent.toFixed(1) + '%"></div>' +
                    '</div>' +
                    '<div class="settings-scan-status-row">' +
                    '<span class="settings-label">Обработано:</span>' +
                    '<span id="settings-scan-processed" class="settings-value">' +
                    data.processed_files + ' / ' + data.total_files + '</span>' +
                    '</div>';
                html +=
                    '<div class="settings-scan-status-row">' +
                    '<span class="settings-label">Текущий файл:</span>' +
                    '<span id="settings-scan-current-file" class="settings-value settings-file-path">' +
                    DocumentUtils.escapeHtml(data.current_file || "—") + '</span>' +
                    '</div>';
                html +=
                    '<div class="settings-scan-status-row">' +
                    '<span class="settings-label">Этап:</span>' +
                    '<span id="settings-scan-stage" class="settings-value">' +
                    DocumentUtils.escapeHtml(getScanStageText(data.stage) || "—") +
                    '</span>' +
                    '</div>';
                var timeText = "Время: " +
                    formatDuration(data.elapsed_seconds || 0);
                if (data.progress_percent < 2) {
                    timeText += " · оценка…";
                } else if (data.eta_seconds !== null &&
                    typeof data.eta_seconds !== "undefined" &&
                    data.eta_seconds > 0 && data.eta_seconds < 21600) {
                    timeText += " · осталось ~" +
                        formatDuration(data.eta_seconds);
                }
                if (data.rate_files_per_second) {
                    timeText += " · " + data.rate_files_per_second.toFixed(2) +
                        " ф/с";
                }
                html +=
                    '<div class="settings-scan-status-row">' +
                    '<span class="settings-label">Время:</span>' +
                    '<span id="settings-scan-time" class="settings-value">' +
                    DocumentUtils.escapeHtml(timeText) + '</span>' +
                    '</div>';
                html +=
                    '<div class="settings-scan-counters">' +
                    '<span>Проиндексировано: <b id="settings-scan-indexed">' +
                    data.indexed_files + '</b></span>' +
                    '<span>Дубликаты: <b id="settings-scan-duplicates">' +
                    data.duplicate_files + '</b></span>' +
                    '<span>Пропущено: <b id="settings-scan-skipped">' +
                    data.skipped_files + '</b></span>' +
                    '<span>Ошибки: <b id="settings-scan-errors-count">' +
                    data.error_files + '</b></span>' +
                    '</div>';
            }
            if (indexRefresh && !isRunning) {
                html +=
                    '<div class="settings-scan-status-row">' +
                    '<span class="settings-label">Индекс:</span>' +
                    '<span class="settings-value">идёт обновление состояния, ' +
                    'запуск сканирования временно недоступен</span>' +
                    '</div>';
            }
            html += '</div>';
            html += '<div class="settings-scan-controls">';
            if (isRunning) {
                // Плоская SVG-иконка «стоп» (Feather: square)
                html +=
                    '<button id="settings-btn-cancel-scan" class="btn btn--danger">' +
                    '  <svg xmlns="http://www.w3.org/2000/svg" ' +
                    '       viewBox="0 0 24 24" ' +
                    '       class="icon icon--sm" ' +
                    '       aria-hidden="true">' +
                    '    <rect x="5" y="5" width="14" height="14" rx="1"></rect>' +
                    '  </svg>' +
                    '  <span>Отменить сканирование</span>' +
                    '</button>';
            } else if (indexRefresh) {
                html +=
                    '<button id="settings-btn-start-scan" class="btn btn--primary" disabled>' +
                    '  <span>Идёт обновление индекса…</span>' +
                    '</button>';
            } else {
                // Плоская SVG-иконка «воспроизведение» (Feather: play)
                html +=
                    '<button id="settings-btn-start-scan" class="btn btn--primary">' +
                    '  <svg xmlns="http://www.w3.org/2000/svg" ' +
                    '       viewBox="0 0 24 24" ' +
                    '       class="icon icon--sm" ' +
                    '       aria-hidden="true">' +
                    '    <polygon points="6 4 20 12 6 20 6 4"></polygon>' +
                    '  </svg>' +
                    '  <span>Запустить сканирование</span>' +
                    '</button>';
            }
            html += '</div>';
            html += '<div class="settings-scan-errors" id="settings-scan-errors">' +
                '<h4 class="settings-subheading">Ошибки сканирования</h4>' +
                '<div id="settings-scan-errors-summary" class="settings-hint">' +
                SettingsScanErrorState.summaryHtml + '</div>' +
                '<div id="settings-scan-errors-list">' +
                SettingsScanErrorState.listHtml + '</div>' +
                '<div id="settings-scan-errors-details"></div>' +
                '</div>';
            html += '<div id="settings-scan-message" class="settings-message"></div>';
            html += '</div>';
            return html;
        },

        updateScanSection: function (data) {
            var setText = function (id, value) {
                var el = document.getElementById(id);
                if (el && typeof value !== "undefined" && value !== null) {
                    el.textContent = String(value);
                }
            };
            var progress = data.progress_percent || 0;
            setText("settings-scan-status-badge", getScanStatusText(data.status));
            setText("settings-scan-progress-percent", progress.toFixed(1) + "%");
            var bar = document.getElementById("settings-scan-progress-bar");
            if (bar) bar.style.width = progress.toFixed(1) + "%";
            setText("settings-scan-processed",
                (data.processed_files || 0) + " / " + (data.total_files || 0));
            setText("settings-scan-current-file", data.current_file || "");
            setText("settings-scan-stage", getScanStageText(data.stage));
            var timeText = "Время: " + formatDuration(data.elapsed_seconds || 0);
            if (progress < 2) {
                timeText += " · оценка…";
            } else if (data.eta_seconds !== null &&
                typeof data.eta_seconds !== "undefined" &&
                data.eta_seconds > 0 && data.eta_seconds < 21600) {
                timeText += " · осталось ~" + formatDuration(data.eta_seconds);
            }
            if (data.rate_files_per_second) {
                timeText += " · " + data.rate_files_per_second.toFixed(2) + " ф/с";
            }
            setText("settings-scan-time", timeText);
            setText("settings-scan-indexed", data.indexed_files || 0);
            setText("settings-scan-duplicates", data.duplicate_files || 0);
            setText("settings-scan-skipped", data.skipped_files || 0);
            setText("settings-scan-errors-count", data.error_files || 0);
        },

        renderSecondaryScanSection: function (data) {
            var statusText = "Вторичная обработка…";
            var isRunning = data.status === "running" || data.stage === "started" ||
                data.stage === "metadata_update" || data.stage === "modules";
            var progressPercent = data.progress_percent || 0;
            var stageText = "";

            if (data.stage === "metadata_update") {
                stageText = " (обновление метаданных)";
            } else if (data.stage === "modules" && data.module_name) {
                stageText = " (" + data.module_name + ")";
            }

            var html =
                '<div class="settings-section">' +
                '<h3>Сканирование</h3>' +
                '<div class="settings-scan-status">' +
                '<div class="settings-scan-status-row">' +
                '<span class="settings-label">Статус:</span>' +
                '<span class="settings-value badge--running">' +
                DocumentUtils.escapeHtml(statusText) + '</span>' +
                '</div>' +
                '<div class="settings-scan-status-row">' +
                '<span class="settings-label">Прогресс:</span>' +
                '<span class="settings-value">' +
                progressPercent.toFixed(1) + '%' + stageText + '</span>' +
                '</div>' +
                '<div class="settings-progress">' +
                '<div class="settings-progress-bar" ' +
                'style="width: ' + progressPercent.toFixed(1) + '%"></div>' +
                '</div>';

            if (typeof data.processed_documents !== "undefined" &&
                typeof data.total_documents !== "undefined") {
                html +=
                    '<div class="settings-scan-status-row">' +
                    '<span class="settings-label">Обработано:</span>' +
                    '<span class="settings-value">' +
                    data.processed_documents + ' / ' + data.total_documents + '</span>' +
                    '</div>';
            }

            html += '</div>';

            html += '<div class="settings-scan-controls">';
            if (isRunning) {
                html +=
                    '<button id="settings-btn-cancel-scan" class="btn btn--danger">' +
                    '  <svg xmlns="http://www.w3.org/2000/svg" ' +
                    '       viewBox="0 0 24 24" ' +
                    '       class="icon icon--sm" ' +
                    '       aria-hidden="true">' +
                    '    <rect x="5" y="5" width="14" height="14" rx="1"></rect>' +
                    '  </svg>' +
                    '  <span>Отменить сканирование</span>' +
                    '</button>';
            }
            html += '</div>';
            html += '<div class="settings-scan-errors" id="settings-scan-errors">' +
                '<h4 class="settings-subheading">Ошибки сканирования</h4>' +
                '<div id="settings-scan-errors-summary" class="settings-hint">' +
                SettingsScanErrorState.summaryHtml + '</div>' +
                '<div id="settings-scan-errors-list">' +
                SettingsScanErrorState.listHtml + '</div>' +
                '<div id="settings-scan-errors-details"></div>' +
                '</div>';
            html += '<div id="settings-scan-message" class="settings-message"></div>';
            html += '</div>';
            return html;
        },

        renderModulesSection: function (data) {
            var modules = data.modules || [];
            var html =
                '<div class="settings-section">' +
                '<h3>Модули</h3>';
            if (modules.length === 0) {
                html += '<p class="settings-empty">Модули не обнаружены.</p>';
            } else {
                html += '<table class="settings-table">';
                html += '<thead><tr><th>Имя модуля</th><th>Статус</th></tr></thead><tbody>';
                for (var i = 0; i < modules.length; i++) {
                    var module = modules[i];
                    html +=
                        '<tr>' +
                        '<td>' + DocumentUtils.escapeHtml(module.module_name) + '</td>' +
                        '<td><span class="badge badge--' +
                        DocumentUtils.escapeHtml(module.status) + '">' +
                        DocumentUtils.escapeHtml(module.status) + '</span></td>' +
                        '</tr>';
                }
                html += '</tbody></table>';
            }
            html += '</div>';
            return html;
        },

        renderSystemSection: function (data) {
            var html =
                '<div class="settings-section">' +
                '<h3>Система</h3>' +
                '<form id="settings-system-form">' +
                '<div class="settings-form-group">' +
                '<label for="settings-rd-directory">Путь к каталогу с документацией</label>' +
                '<input type="text" id="settings-rd-directory" ' +
                'value="' + DocumentUtils.escapeHtml(data.rd_directory || "") + '" ' +
                'placeholder="/path/to/rd_documents">' +
                '<p class="settings-hint">Каталог с PDF-файлами рабочей документации.</p>' +
                '</div>' +
                '<div class="settings-form-group">' +
                '<label for="settings-db-path">Путь к файлу базы данных</label>' +
                '<input type="text" id="settings-db-path" ' +
                'value="' + DocumentUtils.escapeHtml(data.db_path || "") + '" ' +
                'placeholder="/path/to/dds_database.db">' +
                '<p class="settings-hint">Изменение требует перезапуска DDS. Перед сменой пути создайте backup.</p>' +
                '</div>' +
                '<div class="settings-form-group">' +
                '<label for="settings-log-directory">Папка для логов</label>' +
                '<input type="text" id="settings-log-directory" ' +
                'value="' + DocumentUtils.escapeHtml(data.log_directory || "dds_logs") + '" ' +
                'placeholder="dds_logs">' +
                '<p class="settings-hint">Все логи DDS сохраняются в этой папке. По умолчанию: <code>dds_logs</code>. Изменение требует перезапуска.</p>' +
                '</div>' +
                '<div class="settings-form-group">' +
                '<label for="settings-tqr-registry-path">Реестр TQR (XLSX)</label>' +
                '<input type="text" id="settings-tqr-registry-path" ' +
                'value="' + DocumentUtils.escapeHtml(data.tqr_registry_path || "") + '" ' +
                'placeholder="C:\\path\\Реестр TQR.xlsx">' +
                '<p class="settings-hint">Если путь пуст, при старте выполняется автопоиск *TQR*.xlsx в каталоге программы. Импорт применяется после перезапуска.</p>' +
                '</div>' +
                '<div class="settings-form-group">' +
                '<label for="settings-tqr-registry-file">Загрузить реестр с компьютера</label>' +
                '<input type="file" id="settings-tqr-registry-file" accept=".xlsx" class="input">' +
                '<p class="settings-hint">Файл сохраняется в каталог <code>docs/</code> программы, импортируется сразу и становится активным путём реестра.</p>' +
                '<button type="button" id="settings-tqr-upload" class="btn btn--primary btn--sm">Загрузить реестр</button>' +
                '<div id="settings-tqr-upload-message" class="settings-message"></div>' +
                '</div>' +
                // Плоская SVG-иконка «сохранить» (Feather: save)
                '<button type="submit" class="btn btn--primary">' +
                '  <svg xmlns="http://www.w3.org/2000/svg" ' +
                '       viewBox="0 0 24 24" ' +
                '       class="icon icon--sm" ' +
                '       aria-hidden="true">' +
                '    <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"></path>' +
                '    <polyline points="17 21 17 13 7 13 7 21"></polyline>' +
                '    <polyline points="7 3 7 8 15 8"></polyline>' +
                '  </svg>' +
                '  <span>Сохранить настройки</span>' +
                '</button>' +
                '</form>' +
                '<div id="settings-system-message" class="settings-message"></div>' +
                '<div class="settings-section settings-file-names-export">' +
                '<h4>Выгрузка имён</h4>' +
                '<p class="settings-hint">Файл: ' +
                '<code id="settings-file-names-path">Загрузка…</code></p>' +
                '<p class="settings-hint">SQLite, два столбца: file_name и file_hash (SHA-256).</p>' +
                '<button id="settings-btn-export-file-names" class="btn btn--primary" ' +
                'disabled>Выгрузить</button>' +
                '<div id="settings-file-names-message" class="settings-message"></div>' +
                '</div>' +
                '</div>';
            return html;
        },

        renderRbDocCardSection: function () {
            return (
                '<div class="settings-section">' +
                '<h3>Импорт инфо</h3>' +
                '<p class="settings-hint">Выгрузка из исходной базы: ' +
                'DocCardName, WBScode, Discipline, DocTitle, ObjectCode. ' +
                'TQR не изменяется.</p>' +
                '<div class="settings-form-group">' +
                '<label for="settings-rb-file">Файл RB_DocCard.xlsx</label>' +
                '<input type="file" id="settings-rb-file" accept=".xlsx" class="input">' +
                '</div>' +
                '<div class="settings-rb-actions">' +
                '<button type="button" class="btn btn--primary" id="settings-rb-preview">' +
                'Проверить без записи</button>' +
                '<button type="button" class="btn btn--danger" id="settings-rb-apply" disabled>' +
                'Применить</button>' +
                '</div>' +
                '<div id="settings-rb-message" class="settings-message"></div>' +
                '<div id="settings-rb-preview-result"></div>' +
                '</div>'
            );
        },

        renderRbDocCardPreview: function (data) {
            var html = '<div class="settings-rb-preview">' +
                '<h4>Результат проверки</h4>' +
                '<table class="settings-table">' +
                '<tr><td>Строк в выгрузке</td><td>' + data.rows + '</td></tr>' +
                '<tr><td>Найдено кодов</td><td>' + data.matched_rows + '</td></tr>' +
                '<tr><td>Не найдено кодов</td><td>' + data.missing_rows + '</td></tr>' +
                '<tr><td>Документов к обновлению</td><td>' + data.matched_documents + '</td></tr>' +
                '<tr><td>WBS изменится</td><td>' + data.wbs_changes + '</td></tr>' +
                '<tr><td>Дисциплина изменится</td><td>' + data.discipline_changes + '</td></tr>' +
                '<tr><td>DocTitle заполнится</td><td>' + data.title_changes + '</td></tr>' +
                '<tr><td>ObjectCode заполнится</td><td>' + data.object_changes + '</td></tr>' +
                '</table>';
            if (data.missing_sample && data.missing_sample.length) {
                html += '<p class="settings-hint">Не найдены, например: ' +
                    DocumentUtils.escapeHtml(data.missing_sample.join(", ")) + '</p>';
            }
            html += '</div>';
            return html;
        },

        renderLogsSection: function (data) {
            var files = data.files || [];
            var html =
                '<div class="settings-section">' +
                '<h3>Логи</h3>' +
                '<p class="settings-hint">Каталог: <code>' +
                DocumentUtils.escapeHtml(data.log_directory || "") + '</code></p>' +
                '<div class="settings-logs-actions">' +
                '<button type="button" class="btn btn--sm" id="settings-logs-refresh">Обновить</button>' +
                '<button type="button" class="btn btn--primary btn--sm" id="settings-logs-download-all"' +
                (files.length ? '' : ' disabled') +
                '>Скачать всё ZIP</button>' +
                '</div>';
            if (!files.length) {
                html += '<p class="settings-hint">Файлы логов не найдены.</p>';
            } else {
                html += '<table class="settings-table settings-logs-table">' +
                    '<thead><tr><th>Файл</th><th>Размер</th><th>Изменён</th><th></th></tr></thead><tbody>';
                files.forEach(function (file) {
                    var modified = "";
                    if (file.mtime_utc) {
                        var parsed = new Date(file.mtime_utc);
                        modified = isNaN(parsed.getTime())
                            ? file.mtime_utc
                            : parsed.toLocaleString();
                    }
                    html += '<tr><td class="settings-file-path">' +
                        DocumentUtils.escapeHtml(file.name) + '</td><td>' +
                        DocumentUtils.formatFileSize(file.size_bytes || 0) + '</td><td>' +
                        DocumentUtils.escapeHtml(modified) + '</td><td>' +
                        '<button type="button" class="btn btn--sm" data-log-download="' +
                        DocumentUtils.escapeHtml(file.name) + '">Скачать</button></td></tr>';
                });
                html += '</tbody></table>';
                html += '<p class="settings-hint">Всего: ' +
                    DocumentUtils.formatFileSize(data.total_bytes || 0) + '</p>';
            }
            html += '</div>';
            return html;
        },

        renderDatabaseChecking: function () {
            return '<div class="settings-section">' +
                '<h3>База данных</h3>' +
                '<p class="settings-hint">Проверка БД выполняется в фоне. ' +
                'Можно продолжать работу.</p>' +
                '<div id="settings-db-message" class="settings-message">' +
                'Проверка…</div></div>';
        },

        renderDatabaseSection: function (data) {
            var active = data.active || {};
            var original = data.original || {};
            var problems = (active.problems || []).concat(original.problems || []);
            var recommendations = data.recommendations || [];
            var html =
                '<div class="settings-section">' +
                '<h3>База данных</h3>' +
                '<table class="settings-table">' +
                '<tr><td>Режим</td><td>' + DocumentUtils.escapeHtml(data.mode || "normal") + '</td></tr>' +
                '<tr><td>Активная БД</td><td class="settings-file-path">' +
                DocumentUtils.escapeHtml(active.path || "") + '</td></tr>' +
                '<tr><td>Исходная БД</td><td class="settings-file-path">' +
                DocumentUtils.escapeHtml(original.path || "") + '</td></tr>' +
                '<tr><td>Документов</td><td>' + (active.documents || 0) + '</td></tr>' +
                '<tr><td>Native-файлов</td><td>' +
                (active.native_files === undefined ? "—" : active.native_files) +
                '</td></tr>' +
                '<tr><td>quick_check</td><td>' + DocumentUtils.escapeHtml(active.quick_check || active.error || "—") + '</td></tr>' +
                '</table>';
            if (data.degraded_reason) {
                html += '<p class="settings-hint">Причина recovery: ' +
                    DocumentUtils.escapeHtml(data.degraded_reason) + '</p>';
            }
            if (problems.length) {
                html += '<h4>Проблемы</h4><ul class="settings-list">';
                problems.forEach(function (problem) {
                    html += '<li><b>' + DocumentUtils.escapeHtml(problem.message) +
                        '</b><br><span class="settings-hint">' +
                        DocumentUtils.escapeHtml(problem.solution || "") +
                        '</span></li>';
                });
                html += '</ul>';
            }
            if (recommendations.length) {
                html += '<h4>Рекомендации</h4><ul class="settings-list">';
                recommendations.forEach(function (item) {
                    html += '<li>' + DocumentUtils.escapeHtml(item) + '</li>';
                });
                html += '</ul>';
            }
            html += '<div class="settings-db-actions">' +
                '<button type="button" class="btn btn--sm" id="settings-db-refresh">Проверить БД</button>' +
                '<button type="button" class="btn btn--sm" id="settings-db-deep">Полная проверка</button>' +
                '<button type="button" class="btn btn--primary btn--sm" id="settings-db-backup">Создать сжатый backup</button>' +
                '</div><div id="settings-db-message" class="settings-message"></div>';
            html += '</div>';
            return html;
        },

        renderDiagnosticsSection: function (data) {
            var html =
                '<div class="settings-section">' +
                '<h3>Диагностика</h3>';
            if (data.event_bus) {
                html +=
                    '<h4>Шина событий</h4>' +
                    '<table class="settings-table">' +
                    '<tr><td>Размер очереди</td><td>' + data.event_bus.queue_size + '</td></tr>' +
                    '<tr><td>Потеряно событий</td><td>' + data.event_bus.dropped_events_total + '</td></tr>' +
                    '<tr><td>Потеряно у подписчиков</td><td>' + (data.event_bus.subscriber_dropped_total || 0) + '</td></tr>' +
                    '<tr><td>Подписчиков</td><td>' + data.event_bus.subscriber_count + '</td></tr>' +
                    '<tr><td>Работает</td><td>' + (data.event_bus.running ? 'Да' : 'Нет') + '</td></tr>' +
                    '</table>';
                if (data.event_bus.dropped_events_total > 0 ||
                    (data.event_bus.subscriber_dropped_total || 0) > 0) {
                    html += '<p class="settings-hint settings-hint--warning">' +
                        'Есть потери событий шины. Увеличьте размер очередей ' +
                        'или проверьте подписчиков.</p>';
                }
            }
            if (data.search_capabilities) {
                html +=
                    '<h4>Возможности поиска</h4>' +
                    '<p>' + DocumentUtils.escapeHtml(data.search_capabilities.join(', ')) + '</p>';
            }
            if (data.db_pool) {
                html +=
                    '<h4>Пул соединений БД</h4>' +
                    '<table class="settings-table">' +
                    '<tr><td>Размер пула чтения</td><td>' + data.db_pool.read_pool_size + '</td></tr>' +
                    '<tr><td>Пул чтения закрыт</td><td>' + (data.db_pool.read_pool_closed ? 'Да' : 'Нет') + '</td></tr>' +
                    '<tr><td>Соединение записи активно</td><td>' + (data.db_pool.write_connection_active ? 'Да' : 'Нет') + '</td></tr>' +
                    '</table>';
            }
            html += '</div>';
            return html;
        }
    };

    /* ==============================================================
       4. Управление панелью настроек
       ============================================================== */


    function formatDuration(seconds) {
        var total = Math.max(0, Math.round(seconds || 0));
        var minutes = Math.floor(total / 60);
        var rest = total % 60;
        if (minutes >= 60) {
            var hours = Math.floor(minutes / 60);
            minutes = minutes % 60;
            return hours + " ч " + (minutes < 10 ? "0" : "") + minutes + " мин";
        }
        return minutes + ":" + (rest < 10 ? "0" : "") + rest;
    }

    function getScanStageText(stage) {
        switch (stage) {
            case "directory_scan":
                return "обход каталога";
            case "hashing":
                return "хеширование";
            case "extracting":
                return "извлечение текста";
            case "writing":
                return "запись индекса";
            case "finalizing":
                return "финализация индекса";
            case "done":
                return "завершено";
            default:
                return stage || "—";
        }
    }

    function getScanStatusText(status) {
        switch (status) {
            case "running":
                return "Выполняется";
            case "completed":
                return "Завершено";
            case "completed_with_errors":
                return "Завершено с ошибками";
            case "interrupted":
                return "Прервано";
            case "error":
                return "Ошибка";
            case "idle":
                return "Ожидание";
            default:
                return status;
        }
    }


    window.SettingsRenderer = SettingsRenderer;
})();
