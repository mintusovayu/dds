# P0/P1 hardening после аудита покрытия Phase A/B/C

Дата: 2026-12-02
Основание: [аудит покрытия](phaseABC-test-coverage-audit-2026-12-02.md)

## 1. P0 — закрыто

### P0-1. Subprocess coverage scan-worker

Добавлено:

- `.coveragerc` (`parallel=True`, `branch=True`);
- `tools/coverage_sitecustomize/sitecustomize.py`;
- CI: `COVERAGE_PROCESS_START`, `coverage combine/json`;
- `tools/check_coverage_gate.py`.

Результат:

```text
scan_worker.py ......... 69%  (было 0%)
scan_event_journal.py .. 85%
line coverage .......... 80.57%
branch coverage ........ 68.28%
```

### P0-2. JS SSE contract

`tests/js/sse_contract.test.mjs` (Node `node:test`):

- manual reconnect передаёт `lastEventId`;
- `gap` приходит как warning.

CI: `node --test tests/js`.

### P0-3. SSE server query/gap

`tests/test_scan_sse.py`:

- replay по query-параметру `lastEventId`;
- `event.gap` сериализуется в SSE.

### P0-4. Auto-login spoof

`tests/test_auto_login_security.py`:

- loopback + internal header → auto-login;
- удалённый клиент с `X-DDS-Client-IP`/XFF/`X-Real-IP`
  не получает сессию.

### P0-5. CLI multi-worker guard

`tests/test_run_cli_guards.py`:

- `--workers 2` → exit code 2.

### P0-6. SIGTERM scan-worker

`tests/test_scan_worker_live.py`:

- idle worker получает SIGTERM и завершается с кодом 0.

### P0-7. Outbox failure fallback

`tests/test_bootstrap_lifecycle.py::test_startup_outbox_failure_falls_back_to_live_bus`:
при недоступном `SqliteScanEventStore` startup продолжается,
`sse_event_bus=None`, router использует live bus.

### P0-8. Recovery effective path

`tests/test_scan_worker_live.py::test_worker_uses_effective_db_path`:
worker создаёт effective DB и не создаёт original.

### P0 — закрыто полностью

## 2. P1 — закрыто

### P1-1. Event bus terminal/gap edge

`tests/test_event_gap.py`:

- gap не вытесняет queued terminal.

### P1-2. Journal drain

`tests/test_scan_event_store.py`:

- `stop()` дренирует предзаполненную очередь.

### P1-3. Status secondary/completed fallback

`tests/test_scan_status_authority.py`:

- secondary progress;
- secondary completed;
- чужой scan_id игнорируется.

### P1-4. Module budgets

`tests/test_architecture_rules.py` дополнены бюджеты:

```text
scan_orchestrator.py          1300
scan_status_service.py         300
event_bus.py                   650
logging_subscriber.py          700
startup.py                     500
shutdown.py                    300
scan_worker.py                 300
scan_worker_supervisor.py      200
resource_stack.py              100
background_registry.py         100
routers/scan.py                900
security.py                    500
```

### P1-5. BackgroundTaskRegistry rule

`test_startup_uses_background_task_registry`:
`startup.py` не содержит `asyncio.create_task`.

### P1-6. Coverage gate

CI:

```text
line   >= 80%
branch >= 68%  (фактический baseline 68.28%)
```

`tools/check_coverage_gate.py` читает `coverage.json`.
Цель audit P1 branch 75% пока не достигнута; gate выставлен
по фактическому baseline, чтобы не пропускать регресс.

### P1-7. Supervisor run loop

`tests/test_supervisor.py::test_run_supervisor_binds_loopback_and_stops`:
run_supervisor поднимает server на переданном loopback-адресе,
стартует child, корректно останавливается и пишет stopped.

### P1 — закрыто полностью, кроме целевого branch 75%

Coverage gate фактически: line 80.96%, branch 68.58%.
Цель 75% branch пока не достигнута; gate выставлен 68%.


## 3. Проверки

```text
unit/API .......................... 1201 passed
smoke/Playwright .................. 95 passed
Node SSE tests .................... 2 passed
ruff .............................. clean
mypy .............................. 253 files, strict
lint-imports ...................... 5/5 kept
coverage gate ..................... line 80.96 / branch 68.58
```

## 4. Вывод

P0/P1 добавления усилили защиту:

- subprocess scan-worker теперь измеряется (69%);
- JS SSE-контракт проверяется;
- auto-login spoof закрыт тестом;
- CLI multi-worker guard проверен;
- SIGTERM worker проверен;
- event gap/journal/status edge покрыты;
- бюджеты расширены;
- coverage-gate не даёт удалить тесты незаметно.

Остались P0 outbox/recovery и P1 supervisor run loop; без них
нельзя считать защиту полной.
