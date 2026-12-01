# Phase B: Process ownership and lifecycle — выполнено

Дата: 2026-12-02
Версия: 1.1.85
Схема: 29

## 1. B-01. ResourceStack / транзакционный startup

Добавлен `dds_web/bootstrap/resource_stack.py`.

- LIFO-закрытие ресурсов;
- sync/async closers;
- ошибка одного closer не мешает остальным;
- `startup_runtime` оборачивает всю инициализацию:
  ```python
  try:
      await _startup_runtime_impl(...)
  except BaseException:
      await stack.aclose()
      raise
  ```
- зарегистрированы:
  - process runner;
  - API/scan/preview executors;
  - event bus, SSE bus;
  - scan event store/journal/relay;
  - command store;
  - components DB;
  - auth store;
  - leader lease;
  - scan-worker supervisor;
  - secondary lease.

Тест `test_startup_failure_rolls_back_resources`:
падение `initialize_modules` → закрыты DB, bus, runner, executor.

## 2. B-02. Scan-worker process tree

`ScanWorkerSupervisor`:

- `try/finally` вокруг `_run`;
- process group + `terminate_process_tree_async`;
- reaper потомков после завершения лидера;
- отмена задачи завершает child;
- stop идемпотентен.

`scan_worker`:

- SIGTERM/SIGINT/SIGBREAK;
- кооперативная отмена текущего scan;
- ожидание до 60 с;
- drain writers, закрытие store/DB/executors;
- `initialize_modules` теперь вызывается и в worker.

Тесты:

- `test_supervisor_cancellation_terminates_child`;
- `test_scan_worker_live`;
- `test_scan_worker_e2e`.

## 3. B-03. Multi-worker / queue

Принято безопасное решение: **multi-worker web запрещён**.

```text
--workers > 1 → parser.error
recommended: один web-worker + DDS_SCAN_QUEUE=1 + scan-worker
```

Это устраняет сценарий «N web-процессов без consumer-а очереди»
и автоматическое включение `DDS_ALLOW_MULTI_WORKER`.
Очередь обслуживает один scan-worker.

## 4. B-04. Effective DB path / recovery

- web передаёт `DDS_EFFECTIVE_DB_PATH` в scan-worker;
- worker применяет его до создания components/sidecar;
- auth store и leader lease строятся от effective path;
- если recovery fallback выбрал другую БД:
  - event outbox переоткрывается на effective path;
  - command store переоткрывается на effective path;
  - autostart scan-worker отключён;
  - secondary lease — от effective path.

## 5. B-05. Единственный secondary owner

- `ScanOrchestrator.set_secondary_lease()`;
- `run_secondary_scans` acquires `<db>.secondary.lock`;
- при занятом lease secondary пропускается;
- lease освобождается в `finally`;
- web и scan-worker используют один и тот же файл;
- при shutdown lease освобождается.

Тесты:

- `test_secondary_skips_when_lease_is_held`;
- `test_secondary_releases_lease_after_run`;
- `test_file_secondary_lease_is_exclusive`.

## 6. B-06. BackgroundTaskRegistry

Добавлен `dds_web/bootstrap/background_registry.py`.

- все фоновые задачи создаются через registry;
- duplicate name запрещён;
- shutdown: cancel → await с timeout → cancel remaining;
- registry остановлен в `shutdown_runtime` до точечных отмен.

Тесты:

- `test_registry_cancels_and_drains_tasks`;
- `test_registry_rejects_duplicate_name`.

## 7. Документация

- `ADR-028-transactional-process-ownership.md`;
- индекс ADR обновлён;
- `architecture-rules.md` — раздел Process ownership.

## 8. Проверки

```text
unit/API .......................... 1172 passed
smoke/Playwright .................. 95 passed
ruff .............................. clean
mypy .............................. 251 files, strict
lint-imports ...................... 5/5 kept
docs consistency .................. 0 errors
```

## 9. Release

```text
dist/dds-1.1.85.zip
SHA-256: 630ce14f5d6aaeb5ed4b3d98c8767fc4e7bbfd007e518111501771ce4ec6d5e0
files: 244
verify: OK
```

## 10. Target actions

Target `192.168.0.151` недоступен. После включения:

1. Backup DB/WAL/SHM/auth.
2. Deploy 1.1.85.
3. Проверить:
   - startup failure не оставляет процессов;
   - scan-worker SIGTERM завершает scan и выходит;
   - `--workers 2` отклоняется;
   - queue scan выполняется одним worker;
   - recovery path совпадает у web/worker;
   - secondary выполняется только одним процессом;
   - shutdown не оставляет фоновых задач.
4. Rollback к backup и предыдущему релизу.

## 11. Готовность Phase C

Все стадии Phase B локально завершены.

**К Phase C готов.**

Production-развёртывание Phase B остаётся отдельной операцией и
заблокировано недоступностью target.
