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
<link rel="stylesheet" href="/static/css/supervisor.css">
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
<script>window.__SUPERVISOR_STATE__ = __STATE__;</script>
<script src="/static/js/supervisor.js"></script>
</body>
</html>"""


def _maintenance_html(snapshot: dict[str, Any]) -> str:
    payload = json.dumps(snapshot, ensure_ascii=False).replace("</", "<\\/")
    return _MAINTENANCE_TEMPLATE.replace("__STATE__", payload)
