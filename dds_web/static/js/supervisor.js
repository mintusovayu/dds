const initial = window.__SUPERVISOR_STATE__ || {};
const phaseOrder = ["config", "worker_starting", "database", "migration", "application", "server", "ready"];
const phaseLabels = {
    config: "Конфигурация",
    worker_starting: "Запуск worker",
    database: "Подготовка базы",
    migration: "Миграция схемы",
    application: "Инициализация",
    server: "Веб-сервер",
    ready: "Готово",
    failed: "Ошибка",
    stopped: "Остановлено",
    restarting: "Перезапуск"
};
const phaseProgress = {
    config: 5, worker_starting: 12, database: 24, migration: 42,
    application: 62, server: 82, ready: 100, failed: 100, stopped: 0, restarting: 18
};
function fmtSeconds(value) {
    var n = Number(value);
    if (!isFinite(n) || n < 0) return "—";
    if (n < 60) return n.toFixed(1) + " с";
    var m = Math.floor(n / 60);
    var s = Math.floor(n % 60);
    return m + " мин " + s + " с";
}
function fmtEta(value) {
    var n = Number(value);
    if (value === null || value === undefined || !isFinite(n) || n < 0) return "—";
    return "≈ " + fmtSeconds(n);
}
function fmtAgo(value) {
    var n = Number(value);
    if (value === null || value === undefined || !isFinite(n) || n < 0) return "—";
    return n.toFixed(1) + " с назад";
}
function phaseIndex(phase) {
    var i = phaseOrder.indexOf(phase);
    return i < 0 ? 0 : i;
}
var wasBusy = false;
function render(state) {
    var phase = state.phase || "config";
    var ready = !!state.ready || phase === "ready";
    var failed = phase === "failed" || !!state.last_crash_error && !ready;
    var label = phaseLabels[phase] || phase;
    var age = Number(state.age_seconds);
    var stale = state.age_seconds !== null && state.age_seconds !== undefined &&
        isFinite(age) && age > 5;
    var target = document.getElementById("top-target");
    if (target) target.textContent = window.location.host || "—";
    var topPid = document.getElementById("top-pid");
    if (topPid) topPid.textContent = state.supervisor_pid || "—";
    var topVersion = document.getElementById("top-version");
    if (topVersion) topVersion.textContent = state.version || "—";
    var topFresh = document.getElementById("top-freshness");
    if (topFresh) {
        topFresh.textContent = stale ? "устарело: " + fmtAgo(state.age_seconds)
            : "обновлено: " + fmtAgo(state.age_seconds);
        topFresh.classList.toggle("is-stale", stale);
    }
    var topDot = document.getElementById("top-dot");
    if (topDot) topDot.className = "boot-status-dot" + (failed ? " is-error" : (stale ? " is-busy" : ""));
    var staleBanner = document.getElementById("stale-banner");
    if (staleBanner) {
        staleBanner.hidden = !stale;
        staleBanner.textContent = stale
            ? "Статус не обновлялся " + fmtAgo(state.age_seconds) + ". Supervisor может быть занят или недоступен; не перезапускайте worker без проверки лога."
            : "";
    }
    document.getElementById("phase-label").textContent = label;
    document.getElementById("phase-badge").className = "boot-phase-badge" + (ready ? " is-ok" : failed ? " is-error" : "");
    document.getElementById("hero-title").textContent = ready ? "DDS готов" : failed ? "Требуется внимание" : "DDS запускается";
    document.getElementById("hero-message").textContent = state.message || (ready ? "Приложение готово к работе." : "Идёт подготовка приложения.");
    var startupProgress = (state.progress === null || state.progress === undefined)
        ? null : Number(state.progress);
    var hasStartupProgress = startupProgress !== null && isFinite(startupProgress) && startupProgress >= 0;
    var barWidth = hasStartupProgress
        ? Math.min(100, startupProgress) : (phaseProgress[phase] || 8);
    var progressBar = document.getElementById("progress-bar");
    progressBar.style.width = barWidth + "%";
    progressBar.className = "boot-progress__bar" + (failed ? " is-error" : "");
    document.getElementById("progress-shell").setAttribute("aria-valuenow", String(Math.round(barWidth)));
    document.getElementById("phase-percent").textContent = failed
        ? "—" : (Math.round(barWidth) + "%" + (hasStartupProgress ? "" : " (оценка)"));
    document.getElementById("phase-stage").textContent = state.stage || "—";
    document.getElementById("phase-updated").textContent = "обновлено: " + fmtAgo(state.age_seconds);
    var startupEta = hasStartupProgress && state.elapsed_seconds && startupProgress > 0
        ? Number(state.elapsed_seconds) * (100 - startupProgress) / startupProgress
        : null;
    document.getElementById("phase-eta").textContent = "оценка: " + fmtEta(startupEta);
    var startupDone = Number(state.bytes_done || 0);
    var startupTotal = Number(state.bytes_total || 0);
    document.getElementById("startup-bytes").textContent = startupTotal
        ? (startupDone / (1024 ** 3)).toFixed(1) + " / " + (startupTotal / (1024 ** 3)).toFixed(1) + " ГБ"
        : "—";
    document.getElementById("startup-speed").textContent = startupDone && state.elapsed_seconds
        ? ((startupDone / (1024 ** 2)) / Math.max(1, Number(state.elapsed_seconds))).toFixed(1) + " МБ/с"
        : "—";
    document.getElementById("startup-eta").textContent = fmtEta(startupEta);
    var actionLabels = {
        backup: "Создание backup", restore: "Восстановление backup",
        retry: "Перезапуск worker", migrate: "Миграция схемы"
    };
    var operation = document.getElementById("operation-card");
    var hasAction = !!state.action;
    var startupBusy = !ready && (phase === "worker_starting" || phase === "database" || phase === "migration");
    if (hasAction || failed) {
        operation.hidden = false;
        operation.classList.remove("is-idle");
        document.getElementById("op-title").textContent = hasAction
            ? (actionLabels[state.action] || state.action)
            : "Ошибка запуска";
    } else {
        operation.hidden = !ready;
        operation.classList.add("is-idle");
        document.getElementById("op-title").textContent = "Нет активной операции";
    }
    var opProgress = hasAction
        ? (state.action_progress !== undefined ? state.action_progress : state.progress)
        : (failed ? null : state.progress);
    var hasOpProgress = opProgress !== null && opProgress !== undefined &&
        isFinite(Number(opProgress)) && Number(opProgress) >= 0;
    var opWidth = hasOpProgress ? Math.min(100, Number(opProgress)) : (phaseProgress[phase] || 8);
    document.getElementById("operation-bar").style.width = opWidth + "%";
    document.getElementById("operation-shell").setAttribute("aria-valuenow", String(Math.round(opWidth)));
    document.getElementById("op-percent").textContent = hasOpProgress
        ? Math.round(Number(opProgress)) + "%" : "—";
    document.getElementById("op-stage").textContent = hasAction
        ? (state.action_stage || state.stage || "выполняется")
        : (failed ? "worker остановлен" : (state.stage || (startupBusy ? "подготовка" : "—")));
    var done = Number(hasAction ? (state.action_done || 0) : (state.bytes_done || 0));
    var total = Number(hasAction ? (state.action_total || 0) : (state.bytes_total || 0));
    document.getElementById("op-bytes").textContent = (!failed && total)
        ? (done / (1024 ** 3)).toFixed(1) + " / " + (total / (1024 ** 3)).toFixed(1) + " ГБ" : "—";
    document.getElementById("op-elapsed").textContent = "прошло: " + fmtSeconds(
        hasAction ? state.action_elapsed_seconds : state.elapsed_seconds
    );
    document.getElementById("op-eta").textContent = "оценка: " + (failed ? "—" : fmtEta(
        hasAction ? state.action_eta_seconds
            : (hasStartupProgress && startupProgress > 0 && state.elapsed_seconds
                ? Number(state.elapsed_seconds) * (100 - startupProgress) / startupProgress
                : null)
    ));
    document.getElementById("op-updated").textContent = hasAction ? "" : "обновлено: " + fmtAgo(state.age_seconds);
    document.getElementById("elapsed").textContent = fmtSeconds(state.elapsed_seconds);
    document.getElementById("worker-state").textContent = state.worker_alive ? "работает" : "остановлен";
    document.getElementById("restart-count").textContent = state.restart_count || 0;
    var nextRestart = state.next_restart_in_seconds;
    document.getElementById("next-restart").textContent = (nextRestart === null || nextRestart === undefined) ? "—" : fmtSeconds(nextRestart);
    var note = document.getElementById("progress-note");
    note.textContent = state.message || "Supervisor удерживает внешний порт и ждёт готовности worker.";
    document.getElementById("supervisor-pid").textContent = state.supervisor_pid || "—";
    document.getElementById("status-spid").textContent = state.supervisor_pid || "—";
    document.getElementById("status-phase").textContent = "DDS · " + label.toLowerCase();
    document.getElementById("status-worker").textContent = "worker: " + (state.worker_pid || "—");
    document.getElementById("side-state").textContent = label + (ready ? " · готово" : "");
    var sideDetail = document.getElementById("side-detail");
    if (sideDetail) {
        sideDetail.textContent = state.action
            ? "операция: " + (actionLabels[state.action] || state.action)
            : (failed ? "требуется внимание" : (ready ? "приложение готово" : "supervisor удерживает порт"));
    }
    var statusUpdated = document.getElementById("status-updated");
    if (statusUpdated) {
        statusUpdated.textContent = "обновлено: " + fmtAgo(state.age_seconds);
    }
    var statusAction = document.getElementById("status-action");
    if (statusAction) {
        statusAction.textContent = "операция: " +
            (state.action ? (actionLabels[state.action] || state.action) : "—");
    }
    var nextAction = document.getElementById("next-action-text");
    if (nextAction) {
        if (failed) {
            nextAction.textContent = "Откройте журнал ниже и исправьте причину. После исправления нажмите «Перезапустить».";
        } else if (state.action) {
            nextAction.textContent = "Дождитесь завершения операции — прогресс и стадия обновляются автоматически.";
        } else if (ready) {
            nextAction.textContent = "Приложение готово. Открываю основной интерфейс…";
        } else if (phase === "database" || phase === "migration") {
            nextAction.textContent = "Идёт работа с базой. Не запускайте backup/restore и не закрывайте вкладку.";
        } else {
            nextAction.textContent = "Дождитесь завершения подготовки — вкладка приложения откроется автоматически.";
        }
    }
    var busy = !!state.action;
    ["retry", "migrate", "backup"].forEach(function (id) {
        var button = document.getElementById(id);
        if (button) button.disabled = busy;
    });
    var restoreButton = document.getElementById("restore");
    var backupSelect = document.getElementById("backup-select");
    if (restoreButton) {
        restoreButton.disabled = busy || !backupSelect || !backupSelect.value;
    }
    if (!busy && wasBusy) loadBackups();
    wasBusy = busy;
    document.getElementById("diag-rss").textContent = state.rss_mb ? state.rss_mb + " МБ" : "—";
    document.getElementById("diag-cache").textContent = state.cache_mb ? state.cache_mb + " МБ" : "—";
    document.getElementById("diag-files").textContent = state.open_files != null ? state.open_files : "—";
    document.getElementById("diag-disk").textContent = state.disk_free_mb ? state.disk_free_mb + " МБ" : "—";
    document.getElementById("side-dot").className = "boot-status-dot" + (failed ? " is-error" : (!ready ? " is-busy" : ""));
    var live = document.getElementById("boot-live");
    if (live) live.style.background = failed ? "var(--fg-error)" : (ready ? "var(--fg-success)" : "var(--fg-accent)");
    var schema = document.getElementById("db-schema");
    if (schema) schema.textContent = state.schema_version || "—";
    document.getElementById("phase-badge").querySelector(".boot-phase-badge__dot").style.background = "currentColor";
    var statusDot = document.getElementById("status-dot");
    statusDot.className = "status-bar__dot " + (failed ? "status-bar__dot--error" : (ready ? "status-bar__dot--ok" : "status-bar__dot--running"));
    var stage = (state.action && state.action_stage) || state.stage || "";
    var flowState = /snapshot/.test(stage) ? 0 : /compress/.test(stage) ? 1 : /verify/.test(stage) ? 2 : /migrat/.test(stage) || phase === "migration" ? 3 : 0;
    document.querySelectorAll("#boot-flow .boot-flow__step").forEach(function (el, index) {
        el.className = "boot-flow__step" + (index < flowState ? " is-done" : (index === flowState ? " is-active" : ""));
    });
    var idx = phaseIndex(phase);
    document.querySelectorAll("#steps .boot-step").forEach(function (el) {
        var stepPhase = el.getAttribute("data-phase");
        var stepIdx = phaseIndex(stepPhase);
        el.className = "boot-step" + (failed && stepIdx === idx ? " is-error" : (ready && stepPhase === "ready" ? " is-done" : (stepIdx < idx ? " is-done" : (stepIdx === idx ? " is-active" : ""))));
    });
    var crash = document.getElementById("crash-alert");
    if (state.last_crash_error) {
        crash.hidden = false;
        crash.textContent = typeof state.last_crash_error === "string"
            ? "Последняя причина падения: " + state.last_crash_error
            : "Worker уже падал; откройте журнал supervisor после ввода action token.";
    } else {
        crash.hidden = true;
    }
    var log = document.getElementById("log");
    log.textContent = (state.log_tail || []).join("\n") || "пока нет сообщений";
    log.scrollTop = log.scrollHeight;
    if (ready) setTimeout(function () { location.reload(); }, 900);
}
var themeNames = ["dark", "coffee", "green", "nord", "ocean", "paper", "contrast"];
function bootTheme() {
    try { return window.localStorage.getItem("dds-theme") || "dark"; } catch (e) { return "dark"; }
}
function applyBootTheme(name) {
    if (themeNames.indexOf(name) < 0) name = "dark";
    document.getElementById("theme-stylesheet").href = "/static/css/theme-" + name + ".css";
    try { window.localStorage.setItem("dds-theme", name); } catch (e) {}
    document.getElementById("boot-theme").value = name;
}
document.getElementById("boot-theme").value = bootTheme();
document.getElementById("boot-theme").addEventListener("change", function (event) {
    applyBootTheme(event.target.value);
});
function headers() {
    var token = document.getElementById("action-token").value;
    return token ? {"X-DDS-Supervisor-Token": token} : {};
}
async function action(url, options) {
    var result = document.getElementById("action-result");
    result.textContent = "выполняется…";
    try {
        var response = await fetch(url, Object.assign({}, options || {}, {headers: Object.assign({}, (options && options.headers) || {}, headers())}));
        var text = await response.text();
        var message = text;
        try {
            var parsed = JSON.parse(text);
            message = parsed.message || parsed.detail || text;
        } catch (e) {}
        result.textContent = (response.ok ? "" : "Ошибка: ") + message;
        return response;
    } catch (e) {
        result.textContent = "Нет связи с supervisor.";
        return null;
    }
}
async function loadBackups() {
    var select = document.getElementById("backup-select");
    try {
        var response = await fetch("/api/bootstrap/backups", {headers: headers()});
        if (!response.ok) return;
        var data = await response.json();
        var current = select.value;
        select.innerHTML = '<option value="">— выберите backup —</option>';
        (data.candidates || []).forEach(function (item) {
            var option = document.createElement("option");
            option.value = item.path;
            option.textContent = item.path + (item.documents ? " · " + item.documents + " док." : "");
            select.appendChild(option);
        });
        select.value = current;
    } catch (e) {}
}

function switchAdminTab(name) {
    document.querySelectorAll("[data-admin-tab]").forEach(function (tab) {
        var active = tab.getAttribute("data-admin-tab") === name;
        tab.classList.toggle("is-active", active);
        tab.setAttribute("aria-selected", active ? "true" : "false");
    });
    document.querySelectorAll("[data-admin-panel]").forEach(function (panel) {
        panel.hidden = panel.getAttribute("data-admin-panel") !== name;
    });
    if (name === "restore") loadBackups();
}
document.querySelectorAll("[data-admin-tab]").forEach(function (tab) {
    tab.addEventListener("click", function () {
        switchAdminTab(tab.getAttribute("data-admin-tab"));
    });
    tab.addEventListener("keydown", function (event) {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        var tabs = Array.prototype.slice.call(document.querySelectorAll("[data-admin-tab]"));
        var index = tabs.indexOf(tab);
        var next = tabs[(index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length];
        if (next) {
            event.preventDefault();
            switchAdminTab(next.getAttribute("data-admin-tab"));
            next.focus();
        }
    });
});
document.getElementById("retry").addEventListener("click", function () { action("/api/bootstrap/retry", {method: "POST"}); });
document.getElementById("migrate").addEventListener("click", function () { action("/api/bootstrap/migrate", {method: "POST"}); });
document.getElementById("backup").addEventListener("click", function () { action("/api/bootstrap/backup", {method: "POST"}).then(loadBackups); });
document.getElementById("restore").addEventListener("click", function () {
    var select = document.getElementById("backup-select");
    if (!select.value) { document.getElementById("action-result").textContent = "Сначала выберите backup."; return; }
    if (!confirm("Восстановить БД из выбранного backup? Текущая БД будет сохранена как corrupt.")) return;
    action("/api/bootstrap/restore", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({backup_path: select.value, confirm: true})});
});
document.getElementById("action-token").addEventListener("change", loadBackups);
document.getElementById("backup-select").addEventListener("change", function () {
    var restoreButton = document.getElementById("restore");
    if (restoreButton) restoreButton.disabled = !this.value || !!initial.action;
});
render(initial);
loadBackups();
async function tick() {
    try {
        var response = await fetch("/api/bootstrap/status", {
            cache: "no-store",
            headers: headers()
        });
        if (response.ok) render(await response.json());
    } catch (e) {}
}
setInterval(tick, 1500);
