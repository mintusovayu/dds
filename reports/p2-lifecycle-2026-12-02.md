# Phase P2: lifecycle, workers, pool, supervisor

Дата: 2026-12-02  
Версия: **1.1.95**  
Tag: `v1.1.95-p2`  
Схема: 30

## R-020. BackgroundTaskRegistry

- registry stops accepting new tasks after `stop()`;
- `start()` after stop raises and closes the coroutine;
- stop cancels tasks, awaits the first timeout, force-cancels, awaits a
  second force timeout;
- if a task still ignores cancellation, `TimeoutError` is raised and
  the task is not silently dropped from the registry.

Tests:

```text
test_stop_cancels_and_awaits_tasks
test_stop_raises_if_task_ignores_cancellation
```

## R-021. ConnectionPool timeout

- `ConnectionPool(..., acquire_timeout=...)` (default 5 s);
- exhausted pool raises `DatabasePoolTimeoutError`;
- exception lives in domain (`dds_core.domain.database`) to preserve
  web→domain layer rules;
- FastAPI maps it to HTTP 503 + `Retry-After: 1`.

Tests:

```text
test_pool_times_out_when_exhausted
test_pool_rejects_invalid_timeout
```

## R-022. Supervisor proxy

- request body is streamed to the worker, not buffered in supervisor;
- `Content-Length` required for POST/PUT/PATCH body;
- body >100 MiB rejected with 413;
- admin JSON body capped at 64 KiB;
- existing proxy tests pass.

## R-023. Scan worker/process tree

Existing process/lifecycle suites:

```text
test_scan_worker_supervisor
test_scan_worker_live
test_scan_worker_e2e
test_process_runner_timeout
test_process_task_runner
... 38 passed
```

## R-024. Shutdown

- if background registry times out, shutdown **fails closed** before
  closing the DB;
- ProcessTaskRunner and each thread pool close independently, so one
  failure does not skip the remaining resources.

## Проверки

```text
unit .......................... 1227 passed
smoke ......................... 94 passed
lifecycle/process tests ....... 38 passed
supervisor tests .............. 16 passed
ruff .......................... clean
mypy .......................... 255 files, no issues
```

## Release

Собран из clean tag `v1.1.95-p2`:

```text
dist/dds-1.1.95.zip
files: 245
size:  1 002 142 bytes
SHA-256:
62bdd406fbd94049cfec94e9a47fd9fd24866a01cb4a8bac4854adbd20bd145a
verify: OK
```

## Target

Target отключён пользователем. Release 1.1.95 не развёрнут;
target остаётся на 1.1.92/schema30. Deploy P0/P1/P2 — отдельный
rollout после включения target.

## Готовность к P3

P2 lifecycle завершён на уровне кода, тестов, clean tag и release.
Можно переходить к P3 (performance: tag index, doc FTS sort, response
limits, tag rebuild streaming, load tests).
