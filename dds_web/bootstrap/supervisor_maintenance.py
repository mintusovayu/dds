"""Maintenance HTML and backup candidate discovery for supervisor."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _fast_backup_candidates(db_path: str) -> list[dict[str, Any]]:
    """Быстрый список файлов backup без тяжёлого quick_check.

    Полная валидация выполняется при restore; для maintenance UI
    достаточно метаданных.
    """
    original = Path(db_path)
    root = original.resolve().parent
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for directory in (root / "backups", root):
        if not directory.is_dir():
            continue
        for pattern in ("*.db", "*.db.xz", "*.db.zst", "*.db.zstd", "*.db.gz"):
            for path in directory.glob(pattern):
                if (
                    path.name.startswith(".")
                    or path.name == original.name
                    or not path.name.startswith("dds_backup_")
                ):
                    continue
                key = str(path.resolve())
                if key in seen:
                    continue
                seen.add(key)
                try:
                    stat = path.stat()
                except OSError:
                    continue
                result.append(
                    {
                        "path": str(path),
                        "compressed": path.suffix.lower() in {".xz", ".zst", ".zstd", ".gz"},
                        "size_bytes": stat.st_size,
                        "mtime": stat.st_mtime,
                    }
                )
    result.sort(key=lambda item: float(item.get("mtime", 0)), reverse=True)
    return result[:100]


_MAINTENANCE_TEMPLATE = r"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DDS — запуск</title>
<link rel="stylesheet" href="/static/css/base.css">
<link rel="stylesheet" href="/static/css/tokens.css">
<link id="theme-stylesheet" rel="stylesheet" href="/static/css/theme-dark.css">
<script>
(function () {
    try {
        var saved = window.localStorage.getItem("dds-theme");
        if (/^[a-zA-Z0-9-]+$/.test(saved || "")) {
            document.getElementById("theme-stylesheet").href = "/static/css/theme-" + saved + ".css";
        }
    } catch (e) {}
})();
</script>
<style>
.boot-page { overflow: hidden; }
.boot-layout { min-height: calc(100vh - var(--statusbar-height)); }
.boot-sidebar {
    width: 258px; min-width: 258px; max-width: 258px;
    background: var(--bg-sidebar);
    border-right: 1px solid var(--border-subtle);
    padding: 18px 14px 12px;
    display: flex; flex-direction: column; gap: var(--space-4);
}
.boot-brand { display: flex; align-items: center; gap: var(--space-3); }
.boot-mark {
    width: 38px; height: 38px; border-radius: var(--radius-md);
    display: grid; place-items: center;
    background: var(--bg-button); color: var(--fg-button);
    font: 700 var(--font-size-xs)/1 var(--font-mono); letter-spacing: .5px;
    box-shadow: var(--shadow-sm);
}
.boot-brand-title { font-size: var(--font-size-md); font-weight: 650; color: var(--fg-primary); }
.boot-brand-sub { margin-top: 2px; font-size: var(--font-size-2xs); color: var(--fg-muted); }
.boot-side-section { display: flex; flex-direction: column; gap: var(--space-2); }
.boot-side-label {
    font-size: var(--font-size-2xs); font-weight: 700; text-transform: uppercase;
    letter-spacing: .9px; color: var(--fg-muted);
}
.boot-steps { display: flex; flex-direction: column; gap: var(--space-0-5); }
.boot-step {
    display: flex; align-items: center; gap: var(--space-2);
    padding: 7px 8px; border-radius: var(--radius);
    color: var(--fg-muted); font-size: var(--font-size-sm);
    border-left: 2px solid transparent;
}
.boot-step__dot {
    width: 8px; height: 8px; border-radius: 50%;
    background: var(--border-color); flex: 0 0 8px;
}
.boot-step.is-done { color: var(--fg-secondary); }
.boot-step.is-done .boot-step__dot { background: var(--fg-success); }
.boot-step.is-active {
    color: var(--fg-active); background: var(--bg-hover);
    border-left-color: var(--fg-accent);
}
.boot-step.is-active .boot-step__dot { background: var(--fg-accent); animation: pulse 1.4s infinite; }
.boot-step.is-error { color: var(--fg-error); }
.boot-step.is-error .boot-step__dot { background: var(--fg-error); }
.boot-theme-select { padding: 6px 8px; font-size: var(--font-size-xs); }
.boot-sidebar-footer {
    margin-top: auto; padding: 10px 8px 2px;
    border-top: 1px solid var(--border-subtle);
    font: var(--font-size-2xs)/1.5 var(--font-mono); color: var(--fg-muted);
    overflow-wrap: anywhere;
}
.boot-content {
    padding: 22px clamp(18px, 3vw, 36px) 30px;
    overflow-y: auto; max-height: calc(100vh - var(--statusbar-height) - var(--tabbar-height));
    background: var(--bg-editor);
}
.boot-tab-spacer { flex: 1; }
.boot-tab-meta { display: flex; align-items: center; padding: 0 12px; font-size: var(--font-size-2xs); color: var(--fg-muted); }
.boot-hero {
    display: flex; align-items: flex-start; justify-content: space-between;
    gap: var(--space-5); padding: 6px 0 20px; border-bottom: 1px solid var(--border-subtle);
    margin-bottom: 18px;
}
.boot-eyebrow {
    font-size: var(--font-size-2xs); font-weight: 700; text-transform: uppercase;
    letter-spacing: 1.2px; color: var(--fg-accent); margin-bottom: 6px;
}
.boot-hero h1 { margin: 0; font-size: var(--font-size-xl); font-weight: 650; color: var(--fg-primary); }
.boot-hero p { margin: 7px 0 0; max-width: 680px; color: var(--fg-secondary); font-size: var(--font-size-sm); }
.boot-phase-badge {
    flex: 0 0 auto; display: inline-flex; align-items: center; gap: var(--space-2);
    padding: 7px 11px; border-radius: var(--radius-pill); font-size: var(--font-size-xs); font-weight: 650;
    background: var(--bg-badge-info); color: var(--fg-info);
}
.boot-phase-badge.is-ok { background: var(--bg-badge-success); color: var(--fg-success); }
.boot-phase-badge.is-error { background: var(--bg-badge-error); color: var(--fg-error); }
.boot-phase-badge__dot { width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
.boot-grid { display: grid; grid-template-columns: minmax(0, 1.55fr) minmax(280px, 1fr); gap: var(--space-4); }
.boot-card { margin-bottom: 0; }
.boot-card h3 { margin: 0 0 10px; font-size: var(--font-size-sm); color: var(--fg-secondary); text-transform: uppercase; letter-spacing: .7px; }
.boot-progress { height: 8px; background: var(--bg-input); border-radius: var(--radius-pill); overflow: hidden; }
.boot-progress__bar { height: 100%; width: 6%; background: var(--bg-button); transition: width .45s ease; }
.boot-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--space-3); margin-top: 15px; }
.boot-progress-note { margin-top: 12px; color: var(--fg-muted); font-size: var(--font-size-xs); }
.boot-metric { padding: 9px 10px; background: var(--bg-editor); border: 1px solid var(--border-subtle); border-radius: var(--radius); }
.boot-metric__label { font-size: var(--font-size-2xs); text-transform: uppercase; letter-spacing: .6px; color: var(--fg-muted); }
.boot-metric__value { margin-top: 3px; font: 600 var(--font-size-lg)/1.3 var(--font-mono); color: var(--fg-primary); }
.boot-action-row { display: flex; flex-wrap: wrap; gap: var(--space-2); align-items: center; }
.boot-action-row--spaced { margin-top: var(--space-2); }
.form-group--spaced { margin-top: var(--space-2); }
.boot-action-row .input { width: auto; min-width: 150px; flex: 1 1 170px; }
.boot-actions-note { margin-top: 9px; color: var(--fg-muted); font-size: var(--font-size-xs); }
.boot-result { margin-top: 9px; color: var(--fg-secondary); font-size: var(--font-size-xs); min-height: 18px; overflow-wrap: anywhere; }
.boot-crash { margin-top: 10px; }
.boot-log { margin: 0; max-height: 240px; overflow: auto; padding: 11px 12px; background: var(--bg-editor); border: 1px solid var(--border-subtle); border-radius: var(--radius); color: var(--fg-primary); font: var(--font-size-xs)/1.55 var(--font-mono); white-space: pre-wrap; overflow-wrap: anywhere; }
.boot-log-card { margin-top: 14px; }
.boot-well { display: flex; gap: var(--space-2); align-items: flex-start; color: var(--fg-secondary); font-size: var(--font-size-xs); padding: 9px 10px; border: 1px solid var(--border-subtle); border-radius: var(--radius); }
.boot-status-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--fg-success); display: inline-block; margin-right: 6px; }
.boot-status-dot.is-busy { background: var(--fg-warning); animation: pulse 1.3s infinite; }
.boot-status-dot.is-error { background: var(--fg-error); }
@media (max-width: 860px) {
    .boot-grid { grid-template-columns: 1fr; }
    .boot-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .boot-sidebar { display: none; }
    .boot-hero { flex-direction: column; gap: var(--space-3); }
}
</style>
</head>
<body class="boot-page">
<div class="app-container boot-layout">
    <aside class="sidebar boot-sidebar">
        <div class="boot-brand">
            <div class="boot-mark">DDS</div>
            <div>
                <div class="boot-brand-title">Deep Doc Search</div>
                <div class="boot-brand-sub">Служебный режим запуска</div>
            </div>
        </div>
        <div class="boot-side-section">
            <div class="boot-side-label">Этапы</div>
            <div class="boot-steps" id="steps">
                <div class="boot-step" data-phase="config"><span class="boot-step__dot"></span><span>Конфигурация</span></div>
                <div class="boot-step" data-phase="database"><span class="boot-step__dot"></span><span>Подготовка базы</span></div>
                <div class="boot-step" data-phase="migration"><span class="boot-step__dot"></span><span>Миграция схемы</span></div>
                <div class="boot-step" data-phase="application"><span class="boot-step__dot"></span><span>Компоненты</span></div>
                <div class="boot-step" data-phase="server"><span class="boot-step__dot"></span><span>Веб-сервер</span></div>
                <div class="boot-step" data-phase="ready"><span class="boot-step__dot"></span><span>Готово</span></div>
            </div>
        </div>
        <div class="boot-side-section">
            <div class="boot-side-label">Состояние</div>
            <div class="boot-well"><span class="boot-status-dot" id="side-dot"></span><span id="side-state">Ожидание статуса…</span></div>
        </div>
        <div class="boot-side-section">
            <label class="boot-side-label" for="boot-theme">Тема</label>
            <select id="boot-theme" class="input boot-theme-select">
                <option value="dark">Dark</option>
                <option value="coffee">Coffee</option>
                <option value="green">Green</option>
                <option value="nord">Nord</option>
                <option value="ocean">Ocean</option>
                <option value="paper">Paper</option>
                <option value="contrast">Contrast</option>
            </select>
        </div>
        <div class="boot-sidebar-footer">
            <div>Supervisor: <span id="supervisor-pid">—</span></div>
            <div>DB: schema <span id="db-schema">—</span></div>
        </div>
    </aside>
    <main class="editor-area">
        <div class="tab-bar">
            <div class="tab active"><span>Состояние запуска</span></div>
            <div class="boot-tab-spacer"></div>
            <div class="boot-tab-meta">DDS · supervisor</div>
        </div>
        <div class="editor-content boot-content">
            <header class="boot-hero">
                <div>
                    <div class="boot-eyebrow">Deep Doc Search</div>
                    <h1 id="hero-title">DDS запускается</h1>
                    <p id="hero-message" aria-live="polite">Внешний сервер уже доступен. Идёт подготовка приложения.</p>
                </div>
                <div class="boot-phase-badge" id="phase-badge"><span class="boot-phase-badge__dot"></span><span id="phase-label">Инициализация</span></div>
            </header>

            <div class="boot-grid">
                <section class="card boot-card">
                    <h3>Прогресс</h3>
                    <div class="boot-progress" role="progressbar" aria-label="Прогресс запуска" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" id="progress-shell"><div class="boot-progress__bar" id="progress-bar"></div></div>
                    <div class="boot-metrics">
                        <div class="boot-metric"><div class="boot-metric__label">Прошло</div><div class="boot-metric__value" id="elapsed">—</div></div>
                        <div class="boot-metric"><div class="boot-metric__label">Worker</div><div class="boot-metric__value" id="worker-state">—</div></div>
                        <div class="boot-metric"><div class="boot-metric__label">Рестарты</div><div class="boot-metric__value" id="restart-count">0</div></div>
                        <div class="boot-metric"><div class="boot-metric__label">Повтор</div><div class="boot-metric__value" id="next-restart">—</div></div>
                    </div>
                    <div class="boot-progress-note" id="progress-note">Supervisor удерживает внешний порт и ждёт готовности worker.</div>
                    <div class="boot-operation" id="operation-card">
                        <div class="boot-operation-head"><b id="op-title">Текущая операция</b><span id="op-percent">—</span></div>
                        <div class="boot-operation-bar" role="progressbar" aria-label="Прогресс операции" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" id="operation-shell"><i id="operation-bar"></i></div>
                        <div class="boot-operation-meta"><span id="op-stage">—</span><span id="op-bytes">—</span></div>
                    </div>
                    <div class="boot-crash alert alert--error" id="crash-alert" hidden></div>
                </section>

                <section class="card boot-card">
                    <h3>Обслуживание</h3>
                    <div class="form-group">
                        <label for="action-token">Action token</label>
                        <input id="action-token" class="input" type="password" autocomplete="off" placeholder="если настроен DDS_SUPERVISOR_ACTION_TOKEN">
                    </div>
                    <div class="boot-action-row">
                        <button id="retry" class="btn btn--primary btn--sm" type="button">Перезапустить worker</button>
                        <button id="migrate" class="btn btn--ghost btn--sm" type="button">С миграцией</button>
                    </div>
                    <div class="boot-action-row boot-action-row--spaced">
                        <button id="backup" class="btn btn--ghost btn--sm" type="button">Создать backup</button>
                    </div>
                    <div class="form-group form-group--spaced">
                        <select id="backup-select" class="input"><option value="">— выберите backup —</option></select>
                    </div>
                    <div class="boot-result" id="action-result">Действия выполняются в фоне supervisor.</div>
                    <div class="boot-actions-note">Обычные API недоступны до готовности приложения.</div>
                    <details class="boot-danger">
                        <summary>Опасная зона · восстановление backup</summary>
                        <p>Restore требует выбора backup и подтверждения. Во время активной операции он недоступен. Текущая БД сохраняется как corrupt.</p>
                        <button id="restore" class="btn btn--ghost btn--sm" type="button">Восстановить backup</button>
                    </details>
                    <div class="boot-diag" aria-label="Диагностика">
                        <div>RSS <b id="diag-rss">—</b></div>
                        <div>Cache <b id="diag-cache">—</b></div>
                        <div>Open files <b id="diag-files">—</b></div>
                        <div>Disk free <b id="diag-disk">—</b></div>
                    </div>
                </section>
            </div>

            <section class="card boot-card boot-log-card">
                <h3>Журнал запуска</h3>
                <pre class="boot-log" id="log">пока нет сообщений</pre>
            </section>
        </div>
    </main>
</div>
<footer class="status-bar">
    <div class="status-bar__left">
        <span class="status-bar__item"><span class="status-bar__dot status-bar__dot--running" id="status-dot"></span><span id="status-phase">DDS · запуск</span></span>
        <span class="status-bar__item" id="status-worker">worker: —</span>
    </div>
    <div class="status-bar__right">
        <span class="status-bar__item">supervisor: <span id="status-spid">—</span></span>
        <span class="status-bar__item">Deep Doc Search</span>
    </div>
</footer>
<script>
const initial = __STATE__;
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
function phaseIndex(phase) {
    var i = phaseOrder.indexOf(phase);
    return i < 0 ? 0 : i;
}
function render(state) {
    var phase = state.phase || "config";
    var ready = !!state.ready || phase === "ready";
    var failed = phase === "failed" || !!state.last_crash_error && !ready;
    var label = phaseLabels[phase] || phase;
    document.getElementById("phase-label").textContent = label;
    document.getElementById("phase-badge").className = "boot-phase-badge" + (ready ? " is-ok" : failed ? " is-error" : "");
    document.getElementById("hero-title").textContent = ready ? "DDS готов" : failed ? "Требуется внимание" : "DDS запускается";
    document.getElementById("hero-message").textContent = state.message || (ready ? "Приложение готово к работе." : "Идёт подготовка приложения.");
    var progressValue = Number(state.progress);
    var barWidth = isFinite(progressValue) && progressValue >= 0
        ? Math.min(100, progressValue) : (phaseProgress[phase] || 8);
    document.getElementById("progress-bar").style.width = barWidth + "%";
    document.getElementById("operation-bar").style.width = barWidth + "%";
    document.getElementById("progress-shell").setAttribute("aria-valuenow", String(Math.round(barWidth)));
    document.getElementById("operation-shell").setAttribute("aria-valuenow", String(Math.round(barWidth)));
    document.getElementById("op-percent").textContent = isFinite(progressValue)
        ? Math.round(progressValue) + "%" : "—";
    document.getElementById("op-title").textContent = state.action ? "Текущая операция: " + state.action : "Текущая операция";
    document.getElementById("op-stage").textContent = state.stage || "нет активной стадии";
    var done = Number(state.bytes_done || 0);
    var total = Number(state.bytes_total || 0);
    document.getElementById("op-bytes").textContent = total
        ? (done / (1024 ** 3)).toFixed(1) + " / " + (total / (1024 ** 3)).toFixed(1) + " ГБ" : "—";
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
    var busy = !!state.action;
    ["retry", "migrate", "backup", "restore"].forEach(function (id) {
        var button = document.getElementById(id);
        if (button) button.disabled = busy;
    });
    document.getElementById("diag-rss").textContent = state.rss_mb ? state.rss_mb + " МБ" : "—";
    document.getElementById("diag-cache").textContent = state.cache_mb ? state.cache_mb + " МБ" : "—";
    document.getElementById("diag-files").textContent = state.open_files != null ? state.open_files : "—";
    document.getElementById("diag-disk").textContent = state.disk_free_mb ? state.disk_free_mb + " МБ" : "—";
    document.getElementById("side-dot").className = "boot-status-dot" + (failed ? " is-error" : (!ready ? " is-busy" : ""));
    document.getElementById("phase-badge").querySelector(".boot-phase-badge__dot").style.background = "currentColor";
    var statusDot = document.getElementById("status-dot");
    statusDot.className = "status-bar__dot " + (failed ? "status-bar__dot--error" : (ready ? "status-bar__dot--ok" : "status-bar__dot--running"));
    var idx = phaseIndex(phase);
    document.querySelectorAll("#steps .boot-step").forEach(function (el) {
        var stepPhase = el.getAttribute("data-phase");
        var stepIdx = phaseIndex(stepPhase);
        el.className = "boot-step" + (failed && stepIdx === idx ? " is-error" : (ready && stepPhase === "ready" ? " is-done" : (stepIdx < idx ? " is-done" : (stepIdx === idx ? " is-active" : ""))));
    });
    var crash = document.getElementById("crash-alert");
    if (state.last_crash_error) {
        crash.hidden = false;
        crash.textContent = "Последняя причина падения: " + state.last_crash_error + (state.last_crash_exit_code !== null && state.last_crash_exit_code !== undefined ? " (код " + state.last_crash_exit_code + ")" : "");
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
        result.textContent = (response.ok ? "OK " : "Ошибка ") + response.status + ": " + text.slice(0, 240);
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
render(initial);
loadBackups();
async function tick() {
    try {
        var response = await fetch("/api/bootstrap/status", {cache: "no-store"});
        if (response.ok) render(await response.json());
    } catch (e) {}
}
setInterval(tick, 1500);
</script>
</body>
</html>"""


def _maintenance_html(snapshot: dict[str, Any]) -> str:
    payload = json.dumps(snapshot, ensure_ascii=False).replace("</", "<\\/")
    return _MAINTENANCE_TEMPLATE.replace("__STATE__", payload)
