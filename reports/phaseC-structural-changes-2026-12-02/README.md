# Phase C: структурные изменения

Дата: 2026-12-02
Версия: 1.1.86
Основание: [Phase C execution](../phaseC-execution-2026-12-02.md)

Цель — показать положительные структурные сдвиги после Phase C:
cancel-контракт, идемпотентные terminal-события, gap/replay,
дренаж журнала и авторитет `scan_state`.

## 1. Cancel: до/после

![Cancel before/after](diagrams/cancel-before-after.png)

### До

- cancel при idle ставил флаг, который сбрасывался следующим
  `run_primary_scan`;
- queue cancel без active подтверждался как `done`;
- оператор видел «отменено», хотя scan не было.

### После

```text
cancel active pipeline/secondary → _cancel_requested
cancel idle                       → _cancel_pending
queue cancel pending start        → start cancelled
queue cancel без active           → ignored
```

Положительный эффект:

- cancel не теряется;
- нет ложного подтверждения;
- pending start отменяется до запуска;
- secondary получает cancel_check.

## 2. Terminal events: exactly once

![Terminal idempotent](diagrams/terminal-idempotent.png)

```text
terminal_published = {(scan_id, "completed"), (scan_id, "cancelled")}
```

Повторная публикация того же terminal-события подавляется.
Это защищает от двойного `scan.completed` при гонке
cancel/finalize/error.

## 3. Event bus / SSE: до/после

![Events before/after](diagrams/events-before-after.png)

### До

```text
event bus → SSE queue 10 → silent drop
```

### После

```text
event bus → SSE queue 100
          → overflow event.gap(dropped=N)
          → client warning
```

Дополнительно:

- terminal не вытесняется gap;
- journal drain on stop;
- logging subscribes all types;
- outbox failure → live bus fallback.

## 4. SSE reconnect / replay

![SSE replay](diagrams/sse-replay.png)

```text
manual reconnect
  → URL ?lastEventId=N
  → server replay 500 × up to 5000
  → if more: gap
```

Положительный эффект:

- ручной reconnect больше не создаёт «слепой» EventSource;
- replay не ограничен одной пачкой 200;
- heartbeat 15 с против 60 с proxy timeout;
- per-connection queue 100.

## 5. Scan status authority

![Status authority](diagrams/status-authority.png)

```text
scan_state — authoritative
event fallback — only if event.scan_id == state.scan_id
event without scan_id — ignored
stale heartbeat — interrupted/stale
```

Положительный эффект:

- чужой progress не перекрывает состояние;
- stale running не выглядит живым;
- event journal остаётся вспомогательным.

## 6. Общая карта корректности

![Event correctness overview](diagrams/event-correctness-overview.png)

Итог:

- один cancel-контракт;
- один terminal на scan;
- gap вместо молчаливой потери;
- replay после обрыва;
- state authority.

## 7. Чем защищено

| Инвариант | Тест |
|---|---|
| pending cancel | `test_scan_cancel_contract.py` |
| queue cancel | `test_command_store_cancels_pending_start` |
| terminal once | `test_terminal_events.py` |
| gap | `test_event_gap.py` |
| journal drain | `test_journal_drains_queue_on_stop` |
| logging all types | `test_subscriber_uses_unfiltered_bus_subscription` |
| status authority | `test_scan_status_authority.py` |
| replay | `test_scan_sse.py` |

## 8. Проверки

```text
unit/API .......................... 1183 passed
smoke/Playwright .................. 95 passed
ruff .............................. clean
mypy .............................. 251 files, strict
lint-imports ...................... 5/5 kept
docs consistency .................. 0 errors
bundle ............................ rebuilt
```

## 9. Ограничение

Диаграммы отражают код 1.1.86. Target `192.168.0.151`
недоступен, поэтому production-проверка Phase C ещё не выполнена.
