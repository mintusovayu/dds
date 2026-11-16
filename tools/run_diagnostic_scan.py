"""Диагностический прогон сканирования в отдельную БД.

Назначение
----------
Собрать пул ошибок чтения/извлечения и метрики производительности на
большой выборке (в идеале — на всём каталоге РД), не затрагивая
рабочую БД приложения.

Скрипт:

1. Читает ``config.json`` (пути/настройки; секреты не выводятся).
2. Подменяет ``dds.db_path`` на диагностическую БД (по умолчанию
   ``dds_diagnostics_scan.db``) и ``dds.modules_directory`` на пустой
   каталог.
3. Создаёт компоненты через ``create_components`` (composition root).
4. Запускает только первичное сканирование (чтение PDF и запись
   индекса); вторичное (метаданные/модули) не требуется для
   диагностики чтения.
5. Пишет метрики в ``scan_metrics`` и ошибки в ``scan_errors``
   (ADR-011), лог — в указанный файл.

Пример:

    .venv/bin/python tools/run_diagnostic_scan.py \
        --config config.json \
        --db dds_diagnostics_scan.db \
        --log dds_diagnostics_scan.log

После прогона анализ:

    sqlite3 -readonly dds_diagnostics_scan.db \
      "SELECT error_code, error_type, stage, count(*) FROM scan_errors \
       GROUP BY 1,2,3 ORDER BY 4 DESC;"

    sqlite3 -readonly dds_diagnostics_scan.db \
      "SELECT stage, duration_ms, files, errors, bytes, avg_file_ms, \
       p50_file_ms, p95_file_ms FROM scan_metrics ORDER BY scan_id, metric_id;"
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# Скрипт запускается как ``python tools/...``: добавляем корень
# репозитория в sys.path до импортов dds_core.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dds_core.domain import config as core_config
from dds_core.infrastructure.event_bus import AsyncEventBus
from dds_core.infrastructure.process_task_runner import ProcessTaskRunner
from dds_core.subprocess_tasks.pdf_workers import build_index_plan_in_subprocess
from dds_web.lifespan import (
    configure_dds_logging,
    create_components,
    resolve_log_level,
)

from scan_invariants import verify_database


def parse_args() -> argparse.Namespace:
    """Разбирает аргументы командной строки."""
    parser = argparse.ArgumentParser(
        description="Диагностический скан РД в отдельную БД (ошибки + метрики)."
    )
    parser.add_argument("--config", default="config.json", help="Путь к config.json")
    parser.add_argument(
        "--db",
        default="dds_diagnostics_scan.db",
        help="Путь к диагностической БД (создаётся при необходимости)",
    )
    parser.add_argument(
        "--log",
        default="dds_diagnostics_scan.log",
        help="Путь к логу диагностического прогона",
    )
    parser.add_argument(
        "--rd",
        default=None,
        help="Каталог РД (по умолчанию — dds.rd_directory из config.json)",
    )
    parser.add_argument("--hash-workers", type=int, default=None)
    parser.add_argument("--extract-workers", type=int, default=None)
    parser.add_argument("--executor-workers", type=int, default=None)
    parser.add_argument("--chunk-size", type=int, default=None)
    parser.add_argument("--commit-interval", type=int, default=None)
    parser.add_argument("--sort-files", action="store_true")
    parser.add_argument("--prefetch", action="store_true")
    parser.add_argument(
        "--allow-existing",
        action="store_true",
        help="Разрешить повторный скан в существующую БД (инкрементальная проверка)",
    )
    return parser.parse_args()


async def run(args: argparse.Namespace) -> int:
    """Выполняет диагностический скан и печатает сводку."""
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    dds_config = dict(config.get("dds", {}))
    rd_directory = args.rd or dds_config.get("rd_directory")
    if not rd_directory:
        print("ОШИБКА: не задан rd_directory")
        return 2
    if not Path(rd_directory).is_dir():
        print(f"ОШИБКА: каталог РД недоступен: {rd_directory}")
        return 2
    db_path = Path(args.db)
    if db_path.exists() and not args.allow_existing:
        print(f"ОШИБКА: диагностическая БД уже существует: {db_path}")
        return 2
    if not db_path.parent.is_dir():
        print(f"ОШИБКА: нет каталога для БД: {db_path.parent}")
        return 2
    free_bytes = shutil.disk_usage(db_path.parent).free
    if free_bytes < 5 * 1024**3:
        print(f"ОШИБКА: мало свободного места: {free_bytes / 1024**3:.1f} ГБ")
        return 2

    dds_config["db_path"] = args.db
    dds_config["modules_directory"] = "dds_modules"
    config["dds"] = dds_config

    overrides = {
        "SCAN_HASH_WORKERS": args.hash_workers,
        "SCAN_EXTRACT_WORKERS": args.extract_workers,
        "SCAN_EXECUTOR_MAX_WORKERS": args.executor_workers,
        "HASH_CHUNK_SIZE": args.chunk_size,
        "SCAN_COMMIT_INTERVAL": args.commit_interval,
        "SCAN_SORT_FILES": True if args.sort_files else None,
        "HASH_PREFETCH": True if args.prefetch else None,
    }
    for name, value in overrides.items():
        if value is not None:
            setattr(core_config, name, value)

    configure_dds_logging(
        args.log,
        resolve_log_level(dds_config.get("log_level", core_config.DEFAULT_LOG_LEVEL)),
    )

    event_bus = AsyncEventBus(max_queue_size=core_config.EVENT_BUS_QUEUE_SIZE)
    await event_bus.start()
    scan_executor = ThreadPoolExecutor(
        max_workers=core_config.SCAN_EXECUTOR_MAX_WORKERS,
        thread_name_prefix="diag-scan",
    )
    process_runner = ProcessTaskRunner(
        max_concurrent=core_config.SCAN_EXTRACT_WORKERS,
    )
    components = create_components(
        config=config,
        event_bus=event_bus,
        process_runner=process_runner,
        index_plan_worker=build_index_plan_in_subprocess,
        scan_executor=scan_executor,
    )
    orchestrator = components["scan_orchestrator"]
    db = components["db"]
    started = time.monotonic()
    try:
        progress = await orchestrator.run_primary_scan(
            rd_directory,
            correlation_id=f"diagnostics-{int(time.time())}",
        )
        elapsed = time.monotonic() - started
        metrics = []
        repository = components.get("scan_metrics_repository")
        # scan_id берём из последней записи scan_state.
        row = db.execute("SELECT MAX(scan_id) FROM scan_state")
        scan_id = int(row[0][0]) if row and row[0][0] is not None else 0
        if repository is not None and scan_id:
            metrics = [
                {
                    "stage": m.stage,
                    "duration_ms": round(m.duration_ms, 1),
                    "files": m.files,
                    "errors": m.errors,
                    "bytes": m.bytes,
                    "avg_file_ms": round(m.avg_file_ms, 1)
                    if m.avg_file_ms is not None
                    else None,
                    "p50_file_ms": round(m.p50_file_ms, 1)
                    if m.p50_file_ms is not None
                    else None,
                    "p95_file_ms": round(m.p95_file_ms, 1)
                    if m.p95_file_ms is not None
                    else None,
                }
                for m in repository.list_by_scan(scan_id)
            ]
        verification = verify_database(args.db, scan_id)
        summary = {
            "scan_id": scan_id,
            "status": progress.status.value,
            "elapsed_sec": round(elapsed, 1),
            "total_files": progress.total_files,
            "processed_files": progress.processed_files,
            "indexed_files": progress.indexed_files,
            "duplicate_files": progress.duplicate_files,
            "skipped_files": progress.skipped_files,
            "error_files": progress.error_files,
            "metrics": metrics,
            "verification_ok": all(item.ok for item in verification),
            "verification": [
                {"name": item.name, "ok": item.ok, "detail": item.detail}
                for item in verification
                if not item.ok
            ],
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if all(item.ok for item in verification) else 1
    finally:
        await process_runner.close()
        await event_bus.stop()
        scan_executor.shutdown(wait=True, cancel_futures=True)
        db.close()


def main() -> None:
    """Точка входа CLI."""
    args = parse_args()
    try:
        code = asyncio.run(run(args))
    except KeyboardInterrupt:
        print("Остановлено пользователем.", file=sys.stderr)
        code = 130
    raise SystemExit(code)


if __name__ == "__main__":
    main()
