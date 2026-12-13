# DDS-REM-004 — evidence

## Реализовано

| ID | Изменение | Evidence |
|---|---|---|
| LOG-01 | Windows-safe status write: unique temp, fsync, 5 retries, no exception/heartbeat death | `dds_web/bootstrap/startup_status.py`, `tests/test_startup_status_resilience.py` |
| LOG-02/15 | finalization started/progress/completed; identifier chunk progress; elapsed includes finalization | `scan_finalization.py`, `scan_orchestrator.py`, `tests/test_scan_finalization_observability.py` |
| LOG-03 | secondary progress throttled to 1% steps | `secondary_scan_service.py`, `tests/test_secondary_progress.py` |
| LOG-04 | `pdf.no_text_layer` aggregated by 100 with count + sample | `logging_subscriber.py`, `tests/test_log_aggregation.py` |
| LOG-05 | DWG failure: ERROR, doc_id, layout, reason, error_code | `events.py`, `logging_subscriber.py`, `tests/test_log_event_contract.py` |
| LOG-06 | HTTP 500 carries `error_code` from `X-DDS-Error-Code` | `http_observability.py`, `api_errors` handler |
| LOG-07 | tag refresh chunks >500 doc_ids; tag failure emits warning event | `sqlite_tag_repository.py`, `scan_finalization.py` |
| LOG-08 | monotonic `event_id` per logging subscriber | `logging_subscriber.py`, `tests/test_log_event_contract.py` |
| LOG-10 | slow query adds operation + row_count | `events.py`, `sqlite_adapter.py` |
| LOG-11 | finalization event types are INFO in journal/log; worker log has wall-clock prefix and JSONL mirror | `logging_subscriber.py`, `scan_event_journal.py`, `supervisor.py`, `tests/test_supervisor_worker_log_format.py` |

## Проверки

```text
1888 passed, 4 skipped, 8 warnings
quality gates: PASS
aspects: 33/33
behavior: 33/33
mypy: 397 files, no issues
```

## Release

```text
1.4.41
release sha256: fb9f809ecd38bc2cd0ddee52e5fce5aea970193754ca6998ddd1cb09416ad9f5
target bundle: dist/dds-1.4.41-target-deploy.zip
```

## Передача

Установку `1.4.41` на target выполняет владелец стенда самостоятельно
из `dist/dds-1.4.41-target-deploy.zip`. Это не блокер задачи: у агента
нет административного канала на target.

После установки владельцу рекомендуется выполнить pilot-скан и
проверить startup/finalization/DWG-события.
