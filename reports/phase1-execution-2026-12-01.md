# Phase 1: статус выполнения

Дата: 2026-12-01
Версия: 1.1.80
Схема: 29

## 1. Выполнено

### Scan state v29

Добавлены:

```text
scan_state.owner_id
scan_state.heartbeat_at
scan_state.cancel_requested
scan_state.state_version
idx_scan_state_status_heartbeat
```

`scan_state` теперь авторитетный источник статуса. Журнал событий
используется только как fallback для того же `scan_id` и только при
свежем heartbeat.

### Stale recovery

`reset_stale` больше не прерывает **все** running-записи. Он
прерывает только записи, у которых heartbeat старше
`SCAN_STALE_HEARTBEAT_SECONDS` (120 с). Живой scan-worker не
сбрасывается стартом web-процесса.

### Очередь команд

- `start` коалесцируется: второй клиент не запускает второй скан;
- idempotency key;
- lease на `claimed`-команду;
- reclaim после падения worker;
- `cancel` — отдельная команда;
- lease продлевается, пока scan-worker жив.

### Worker

Scan-worker запускает primary-скан как отдельную задачу,
продолжает читать команды и может принять `cancel` во время скана.
После завершения задачи выполняет secondary и помечает команду.

### Отмена

API прямого режима больше не делает `task.cancel()` сразу:
используется кооперативный `cancel_scan()`, чтобы не оставить
in-flight запись и второй writer.

Start/cancel сканирования требуют admin-сессию.

### События

Терминальные события (`scan.completed`, `scan.cancelled`,
`scan.secondary.completed`) не вытесняются из очередей при
переполнении. Secondary при ошибке публикует терминальное событие.

### Тесты

- `tests/test_scan_state_v29.py` — колонки, heartbeat, stale;
- `tests/test_scan_command_store.py` — coalescing, lease, reclaim;
- `tests/test_event_bus_terminal.py` — terminal при overflow;
- `tests/test_scan_status_fallback.py` — state-first, stale;
- `tests/test_scan_queue_api.py` — queue/409;
- `tests/test_api_auth.py` — auth + admin scan start/cancel.

## 2. Проверки

```text
unit/API .......................... 1177 passed
smoke/Playwright .................. 95 passed
ruff .............................. clean
mypy .............................. 242 files, strict
bundle check ...................... актуален
```

Smoke-тест темы один раз дал flaky-падение, повторный полный прогон
прошёл 95/95.

## 3. Дополнительно закрыто

- writer-drain barrier: `ScanBatchWriter` удерживает futures
  `write_index_plans`, `ScanPipeline.drain_writers`, shutdown ждёт
  drain до закрытия БД;
- отмена secondary/finalizing: `SecondaryScanService` проверяет
  `cancel_check` между фазами, finalizing имеет heartbeat и
  проверяет `_cancel_requested`;
- единая матрица переходов: `dds_core/domain/scan_state_machine.py`,
  repository валидирует переходы и увеличивает `state_version`;
- Last-Event-ID replay SSE: события relay получают `event_id`,
  SSE отдаёт `id:` и воспроизводит до 200 событий после reconnect;
- отдельный writer-drain barrier: см. выше;
- интеграционный тест `tests/test_scan_worker_live.py`: реальный
  scan-worker subprocess + SQLite + web-приложение (TestClient +
  lifespan) + `/api/scan/status`;
- тесты: `test_scan_transitions.py`, `test_scan_batch_writer_drain.py`,
  `test_scan_sse.py::test_sse_replays_last_event_id`,
  `test_scan_worker_live.py`.

Осталось только то, что требует target: deploy 1.1.80, миграция
v29 на боевой БД, проверка 401/SSE/scan на target и production
нагрузочные измерения.

## 4. Release

```text
dist/dds-1.1.80.zip
SHA-256: 419a51235ac7c42752ec2d7b2806ca65309ee63e71e2d15652fa1a302b625577
files: 236
verify: OK
```

## 5. Target

Target `192.168.0.151` остаётся недоступен:

```text
ping → 100% loss
app:8000 → connection refused
SMB → NT_STATUS_CONNECTION_REFUSED
```

Deploy 1.1.78/1.1.79 и проверка target не выполнены. Локальный код
и тесты готовы; production-подтверждение Phase 1 отсутствует.
