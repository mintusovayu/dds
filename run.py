"""
Точка входа Deep Doc Search.

Этот скрипт запускает веб-сервер DDS, используя FastAPI-приложение
с настроенным lifespan-обработчиком (см. ``dds_web/lifespan.py``).
Управление жизненным циклом (инициализация компонентов, загрузка
модулей, graceful shutdown) выполняется внутри lifespan, что
обеспечивает корректное завершение всех ресурсов.

Скрипт выполняет только:
- Чтение аргументов командной строки.
- Загрузку конфигурации для получения параметров хоста и порта.
- Создание приложения через фабрику ``create_app_with_lifespan``.
- Запуск сервера uvicorn.

Обработка сигналов (SIGINT, SIGTERM) выполняется самим uvicorn,
который корректно останавливает сервер и вызывает lifespan shutdown.

Принципы:
- Точка входа максимально тонкая: без бизнес-логики.
- Все компоненты инициализируются в lifespan.
- Graceful shutdown гарантируется механизмом lifespan.
"""

from __future__ import annotations

import argparse
import atexit
import os
import sys
import threading
import time
from pathlib import Path

from dds_web.bootstrap.config_contract import format_check, load_and_validate_config
from dds_web.bootstrap.leader_lease import InstanceLock
from dds_web.bootstrap.runtime_layout import (
    migrate_legacy_layout,
    runtime_layout_errors,
)
from dds_web.bootstrap.startup_status import write_startup_status
from dds_web.bootstrap.startup_telemetry import record_startup_event


class StartupReporter:
    """Печатает этапы запуска с временем и heartbeat во время миграции."""

    def __init__(self, status_path: str | None = None) -> None:
        self._started = time.monotonic()
        self._stage = "инициализация"
        self._detail = ""
        self._operation_stage = ""
        self._progress: float | None = None
        self._bytes_done = 0
        self._bytes_total = 0
        self._db_path = ""
        self._database_mode = ""
        self._status_path = status_path
        self._ready = False
        self._error = ""
        self._stop = threading.Event()
        self._heartbeat: threading.Thread | None = None
        self._lock = threading.Lock()

    def _elapsed(self) -> float:
        return time.monotonic() - self._started

    def stage(self, name: str, detail: str = "") -> None:
        with self._lock:
            self._stage = name
            self._detail = detail
            self._operation_stage = ""
            self._progress = None
            self._bytes_done = 0
            self._bytes_total = 0
            suffix = f": {detail}" if detail else ""
            print(f"[{self._elapsed():7.1f}s] {name}{suffix}", flush=True)
            write_startup_status(
                self._status_path,
                phase=name,
                message=detail,
                ready=self._ready,
                error=self._error,
                db_path=self._db_path,
                database_mode=self._database_mode,
            )

    def progress(
        self,
        name: str,
        detail: str,
        *,
        stage: str,
        done: int,
        total: int,
    ) -> None:
        """Publish structured progress for a long backup operation."""
        with self._lock:
            self._stage = name
            self._detail = detail
            self._operation_stage = stage
            self._bytes_done = max(0, int(done))
            self._bytes_total = max(1, int(total))
            self._progress = min(100.0, self._bytes_done * 100.0 / self._bytes_total)
            print(f"[{self._elapsed():7.1f}s] {name}: {detail}", flush=True)
            write_startup_status(
                self._status_path,
                phase=name,
                message=detail,
                ready=self._ready,
                error=self._error,
                stage=stage,
                progress=self._progress,
                bytes_done=self._bytes_done,
                bytes_total=self._bytes_total,
                db_path=self._db_path,
                database_mode=self._database_mode,
            )

    def start_heartbeat(self, interval: float = 5.0) -> None:
        if self._heartbeat is not None:
            return
        self._stop.clear()

        def run() -> None:
            while not self._stop.wait(interval):
                with self._lock:
                    stage = self._stage
                    detail = self._detail
                    elapsed = self._elapsed()
                    operation_stage = self._operation_stage
                    progress = self._progress
                    bytes_done = self._bytes_done
                    bytes_total = self._bytes_total
                message = detail or "операция выполняется"
                print(
                    f"[{elapsed:7.1f}s] ... {message} (elapsed {elapsed:.0f}s)",
                    flush=True,
                )
                write_startup_status(
                    self._status_path,
                    phase=stage,
                    message=message,
                    ready=self._ready,
                    error=self._error,
                    stage=operation_stage,
                    progress=progress,
                    bytes_done=bytes_done,
                    bytes_total=bytes_total,
                    db_path=self._db_path,
                    database_mode=self._database_mode,
                )

        self._heartbeat = threading.Thread(target=run, daemon=True)
        self._heartbeat.start()

    def set_database(self, db_path: str, mode: str) -> None:
        """Publish the active DB path/mode without exposing it publicly."""
        with self._lock:
            self._db_path = db_path
            self._database_mode = mode
        self.stage(self._stage, self._detail)

    def mark_ready(self) -> None:
        self._ready = True
        self.stage("ready", "application worker готов")

    def mark_error(self, message: str) -> None:
        self._error = message
        self.stage("failed", message)

    def stop_heartbeat(self) -> None:
        self._stop.set()
        if self._heartbeat is not None:
            self._heartbeat.join(timeout=1.0)
            self._heartbeat = None


def _preflight_database(
    dds_config: dict,
    assume_yes: bool = False,
    migration_mode: str = "auto",
    reporter: StartupReporter | None = None,
    quick_check: bool = False,
) -> dict[str, object]:
    """Проверяет/мигрирует схему БД до запуска приложения.

    Никогда не завершает процесс: при повреждении, несовместимой
    схеме или ошибке миграции возвращает ``ok=False``, чтобы
    ``main()`` включил безопасный recovery-режим.
    """
    from dds_core.infrastructure.database import DatabaseManager
    from dds_core.infrastructure.database_diagnostics import read_sqlite_header
    from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter

    report = reporter or StartupReporter()
    db_path = str(dds_config.get("db_path", "dds_database.db"))
    adapter = None
    try:
        # Не открываем заведомо не-SQLite файл через SQLiteAdapter:
        # его PRAGMA journal_mode мог бы создать sidecar-файлы рядом
        # с повреждённым оригиналом.
        candidate = Path(db_path)
        if candidate.is_file():
            header = read_sqlite_header(candidate)
            if not header.startswith(b"SQLite format 3"):
                return {
                    "ok": False,
                    "error": "файл не является базой SQLite",
                }
        adapter = SQLiteAdapter(db_path)
        manager = DatabaseManager(adapter)
        status = manager.schema_status()
        print(
            f"INFO:     Проверка БД: v{status.current_version} → "
            f"v{status.target_version} ({status.state})"
        )
        if status.state in {"current", "new"}:
            if quick_check:
                report.stage("database", "глубокая проверка (quick_check)")
                check = adapter.execute("PRAGMA quick_check")
                if not check or str(check[0][0]).lower() != "ok":
                    return {
                        "ok": False,
                        "error": f"quick_check: {check!r}",
                    }
            else:
                print(
                    "INFO:     Быстрая проверка quick_check пропущена "
                    "(включается --quick-check / DDS_DB_QUICK_CHECK=1)."
                )
            return {"ok": True, "db_path": db_path}
        if status.state in {"future", "too_old"}:
            print(f"WARNING:  {status.message}")
            print("          DDS запустится с безопасной recovery-БД.")
            return {"ok": False, "error": status.message}
        if status.state == "migratable":
            print(f"INFO:     {status.message}")
            print("INFO:     Перед миграцией рекомендуется сделать backup рабочей БД.")
            if migration_mode == "never":
                print("INFO:     Миграция отключена режимом migration-mode=never.")
                return {"ok": False, "error": "миграция отключена"}
            if migration_mode == "ask" and not assume_yes and sys.stdin.isatty():
                answer = input("Обновить базу данных до актуальной версии? [y/N]: ").strip().lower()
                if answer not in {"y", "yes", "д", "да"}:
                    print("INFO:     Миграция отменена пользователем.")
                    return {"ok": False, "error": "миграция отменена"}
            else:
                print(
                    "INFO:     Миграция выполняется автоматически "
                    f"(mode={migration_mode}); интерактивное подтверждение не требуется."
                )
            record_startup_event("backup.started", db_path=str(db_path))
            backup_dir = Path(db_path).parent / "backups"
            backup_keep = int(dds_config.get("backup_keep") or 0)
            try:
                from dds_core.infrastructure.database_backup import create_compressed_backup

                size_gb = Path(db_path).stat().st_size / (1024**3)
                report.stage(
                    "database",
                    f"backup: снимок базы {size_gb:.1f} ГБ и сжатие xz (может занять 20–40 минут)",
                )
                report.start_heartbeat(interval=15.0)
                last_progress = {"key": ""}

                def backup_progress(stage: str, done: int, total: int) -> None:
                    if stage == "compression" and total:
                        pct = int(done * 100 / total)
                        key = f"compression:{pct}"
                        message = (
                            f"backup: сжатие базы xz — {pct}% "
                            f"({done / (1024**3):.1f} из {total / (1024**3):.1f} ГБ)"
                        )
                    elif stage == "verify":
                        key = "verify"
                        message = "backup: проверка SQLite-снимка"
                    elif stage == "snapshot" and total:
                        pct = int(done * 100 / total)
                        key = f"snapshot:{pct}"
                        message = f"backup: SQLite-снимок — {pct}%"
                    else:
                        key = "snapshot"
                        message = "backup: создание SQLite-снимка"
                    if key == last_progress["key"]:
                        return
                    last_progress["key"] = key
                    report.progress(
                        "database",
                        message,
                        stage=stage,
                        done=done,
                        total=total,
                    )

                backup = create_compressed_backup(
                    db_path,
                    str(backup_dir),
                    keep=backup_keep,
                    progress=backup_progress,
                )
                report.stop_heartbeat()
                print(
                    "INFO:     Backup перед миграцией: "
                    f"{backup.get('backup', '')} "
                    f"(quick_check={backup.get('quick_check', '?')})"
                )
                record_startup_event(
                    "backup.completed",
                    backup=str(backup.get("backup", "")),
                    quick_check=str(backup.get("quick_check", "")),
                )
            except Exception as exc:
                report.stop_heartbeat()
                record_startup_event("backup.failed", error=str(exc))
                print(f"WARNING:  Backup перед миграцией не создан: {exc}")
                print("          Миграция отменена; DDS запустится в recovery-режиме.")
                return {"ok": False, "error": f"migration backup: {exc}"}

            report.stage("database", "применение миграции")
            report.start_heartbeat()
            migration_started = time.time()
            record_startup_event("migration.started", schema_before=manager.get_schema_version())
            try:
                manager.migrate(
                    progress=lambda version, detail: report.stage(
                        "migration", f"{detail} (v{version})"
                    )
                )
                record_startup_event(
                    "migration.completed",
                    schema_after=manager.get_schema_version(),
                    duration_ms=round((time.time() - migration_started) * 1000, 1),
                )
            except Exception as exc:
                record_startup_event(
                    "migration.failed",
                    error=str(exc),
                    duration_ms=round((time.time() - migration_started) * 1000, 1),
                )
                print(f"WARNING:  Не удалось обновить БД: {exc}")
                print("          DDS запустится с безопасной recovery-БД.")
                return {"ok": False, "error": f"migration: {exc}"}
            finally:
                report.stop_heartbeat()
            print(f"INFO:     Схема БД обновлена до v{manager.get_schema_version()}.")
            index_status = manager.index_status()
            print(f"INFO:     {index_status.message}")
            if index_status.requires_reindex:
                print("WARNING:  Требуется повторная индексация.")
            return {"ok": True, "db_path": db_path}
        return {"ok": False, "error": f"unknown schema state: {status.state}"}
    except Exception as exc:
        print(f"WARNING:  Не удалось открыть/проверить БД: {exc}")
        print("          DDS запустится с безопасной recovery-БД.")
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    finally:
        if adapter is not None:
            adapter.close()


def main() -> None:
    """Главная функция: запуск веб-сервера DDS.

    Операции:

    +----+----------------------------------------------------+
    | №  | Описание                                           |
    +====+====================================================+
    | 1  | Парсинг аргументов командной строки (``--config``).|
    +----+----------------------------------------------------+
    | 2  | Чтение конфигурации для получения ``host`` и       |
    |    | ``port``.                                          |
    +----+----------------------------------------------------+
    | 3  | Импорт ``create_app_with_lifespan`` из              |
    |    | ``dds_web.lifespan``.                              |
    +----+----------------------------------------------------+
    | 4  | Создание приложения через фабрику.                 |
    +----+----------------------------------------------------+
    | 5  | Настройка ``uvicorn.Config`` с параметрами из      |
    |    | конфигурации.                                      |
    +----+----------------------------------------------------+
    | 6  | Создание ``uvicorn.Server`` и запуск ``run()``.    |
    +----+----------------------------------------------------+
    | 7  | Обработка ``KeyboardInterrupt`` и прочих ошибок.   |
    +----+----------------------------------------------------+

    Обработка сигналов (SIGINT, SIGTERM) не выполняется явно:
    uvicorn сам перехватывает их, останавливает сервер и запускает
    lifespan shutdown, где происходит корректное завершение всех
    компонентов.

    Raises:
        SystemExit: Если конфигурация не найдена, повреждена,
            или если uvicorn не установлен.
    """
    parser = argparse.ArgumentParser(
        description="Deep Doc Search — система поиска и анализа рабочей документации."
    )
    parser.add_argument(
        "--config",
        default=os.environ.get("DDS_CONFIG", "config.json"),
        help="Путь к файлу конфигурации (по умолчанию: config.json).",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Совместимый флаг: включить автоматическую миграцию схемы БД.",
    )
    parser.add_argument(
        "--migration-mode",
        choices=("auto", "ask", "never"),
        default=os.environ.get("DDS_DB_MIGRATION_MODE", "auto"),
        help="Режим миграции схемы БД (по умолчанию auto, без prompt).",
    )
    parser.add_argument(
        "--quick-check",
        action="store_true",
        default=os.environ.get("DDS_DB_QUICK_CHECK", "0") == "1",
        help="Выполнить полный PRAGMA quick_check перед запуском (медленно).",
    )
    parser.add_argument(
        "--migrate-layout",
        action="store_true",
        help="Переименовать legacy assets/tools в dds_assets/dds_tools.",
    )
    parser.add_argument(
        "--validate-config",
        action="store_true",
        help="Проверить config.json и завершиться без запуска сервера.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=int(os.environ.get("DDS_WEB_WORKERS", "1")),
        help="Число web-worker-процессов (для поиска).",
    )
    parser.add_argument(
        "--direct",
        action="store_true",
        help="Запустить приложение без supervisor (для smoke/разработки).",
    )
    parser.add_argument(
        "--worker",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--internal-port",
        type=int,
        default=0,
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args()
    try:
        config_check = load_and_validate_config(args.config, require_rd=True, check_paths=True)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Ошибка: {exc}")
        sys.exit(1)
    runtime_config = config_check.resolved.get("runtime", {})
    strict_layout = os.environ.get("DDS_STRICT_LAYOUT") == "1" or bool(
        isinstance(runtime_config, dict) and runtime_config.get("strict_layout")
    )
    layout_root = Path(args.config).resolve().parent
    if args.migrate_layout and not strict_layout:
        for migration in migrate_legacy_layout(layout_root):
            print(f"layout: migrated {migration}", flush=True)
    layout_errors = runtime_layout_errors(layout_root)
    if layout_errors:
        for error in layout_errors:
            print(f"layout: {error}", flush=True)
        if strict_layout:
            sys.exit(2)

    if args.validate_config:
        print(format_check(config_check))
        if config_check.ok:
            for key, value in config_check.resolved.get("dds", {}).items():
                if key in {
                    "db_path",
                    "log_directory",
                    "rd_directory",
                    "modules_directory",
                    "tqr_registry_path",
                    "reference_data_path",
                }:
                    print(f"{key} = {value}")
        sys.exit(0 if config_check.ok else 1)
    if not config_check.ok:
        print("Ошибка конфигурации:")
        print(format_check(config_check))
        sys.exit(1)
    for warning in config_check.warnings:
        print(f"WARNING:  {warning}")

    if args.workers < 1:
        parser.error("--workers должен быть >= 1")
    if args.workers > 1:
        parser.error(
            "multi-worker web не поддерживается: используйте один web-worker "
            "и отдельный scan-worker через DDS_SCAN_QUEUE=1"
        )
    os.environ["WEB_CONCURRENCY"] = str(args.workers)
    os.environ["DDS_CONFIG"] = args.config

    # Валидированный config с абсолютными путями от каталога config.json.
    config = config_check.resolved
    dds_config = config.get("dds", {})
    original_db_path = str(dds_config.get("db_path", "dds_base/dds_database.db"))
    host = str(dds_config.get("host", "0.0.0.0"))
    port = int(dds_config.get("port", 8000))

    instance_lock: InstanceLock | None = None
    if not args.worker:
        lock_path = (
            "dds_instance.lock"
            if str(dds_config.get("db_path")) == ":memory:"
            else f"{dds_config.get('db_path')}.instance.lock"
        )
        instance_lock = InstanceLock(lock_path)
        if not instance_lock.acquire():
            print(f"Ошибка: DDS уже запущен (блокировка {lock_path}).")
            sys.exit(1)
        atexit.register(instance_lock.release)

    if args.worker:
        host = "127.0.0.1"
        port = int(args.internal_port) if args.internal_port else port + 1
    elif not args.direct:
        from dds_web.bootstrap.supervisor import run_supervisor

        loopback = {"127.0.0.1", "::1", "localhost"}
        if host not in loopback and os.environ.get("DDS_SUPERVISOR_ALLOW_REMOTE") != "1":
            print(
                "WARNING:  supervisor host is not loopback; forcing 127.0.0.1. "
                "Set DDS_SUPERVISOR_ALLOW_REMOTE=1 only behind a trusted proxy.",
                flush=True,
            )
            host = "127.0.0.1"
        run_supervisor(args.config, host, port)
        return

    migration_mode = "auto" if args.yes else args.migration_mode
    reporter = StartupReporter(os.environ.get("DDS_STARTUP_STATUS_FILE"))
    reporter.stage("config", args.config)
    preflight = _preflight_database(
        dds_config,
        assume_yes=bool(args.yes),
        migration_mode=migration_mode,
        reporter=reporter,
        quick_check=bool(args.quick_check),
    )
    if not preflight.get("ok"):
        from dds_core.infrastructure.database_recovery import configure_recovery

        reason = str(preflight.get("error", "неизвестная ошибка БД"))
        recovery_path = configure_recovery(original_db_path, reason)
        reporter.set_database(recovery_path, "recovery")
        print(
            "WARNING:  DDS запускается в recovery-режиме. "
            f"Исходная БД не изменяется: {original_db_path}"
        )
        print(f"          Активная recovery-БД: {recovery_path}")
        if os.environ.get("DDS_RECOVERY_EMPTY") == "1":
            print(
                "          Валидный backup не найден: DDS стартует с пустой "
                "recovery-БД. Backup не является условием запуска."
            )
    else:
        reporter.set_database(original_db_path, "normal")
    # Импорт фабрики приложения.
    from dds_web.lifespan import create_app_with_lifespan

    # Создание приложения с lifespan.
    reporter.stage("application", "создание FastAPI/lifespan")
    print(f"INFO:     Чтение конфигурации: {args.config}")
    app = create_app_with_lifespan(args.config)
    app_target = "dds_web.app_factory:app" if args.workers > 1 else app

    # Настройка uvicorn.
    try:
        import uvicorn
    except ImportError:
        print("Ошибка: для запуска сервера необходимо установить uvicorn.")
        print("Установите: pip install uvicorn")
        sys.exit(1)

    server_config = uvicorn.Config(
        app_target,
        host=host,
        port=port,
        log_level="info",
        lifespan="on",  # Включает обработку lifespan
        timeout_graceful_shutdown=10,
        workers=args.workers,
    )
    server = uvicorn.Server(server_config)

    reporter.stage("server", f"http://{host}:{port}")
    print(f"INFO:     Запуск сервера: http://{host}:{port}")

    try:
        server.run()
    except KeyboardInterrupt:
        print("\nINFO:     Остановка сервера (KeyboardInterrupt)...")
    except Exception as e:
        print(f"\nОшибка сервера: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
