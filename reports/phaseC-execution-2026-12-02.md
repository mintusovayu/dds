# Phase C: Scan correctness and events — выполнено

Дата: 2026-12-02
Версия: 1.1.86
Схема: 29

## 1. C-01. Cancel contract

- `cancel_scan()` активного pipeline/secondary ставит
  `_cancel_requested` и публикует `ScanCancelRequested`;
- cancel без active сохраняется как `_cancel_pending` и не
  сбрасывается в начале следующего `run_primary_scan`;
- pending cancel завершает новую запись как `INTERRUPTED`;
- очередь: `cancel_pending_start()` переводит pending start в
  `cancelled`;
- cancel без active завершается `ignored`, а не `done`;
- secondary получает `cancel_check`.

Тесты:

- `test_scan_cancel_contract.py`;
- `test_pending_cancel_is_consumed_by_next_run`;
- `test_command_store_cancels_pending_start`.

## 2. C-02. Terminal events exactly once

- `_terminal_published: set[(scan_id, kind)]`;
- `ScanCompleted` и `ScanCancelled` идемпотентны;
- повторная публикация для того же scan_id не проходит.

Тесты:

- `test_terminal_events.py`.

## 3. C-03. Event bus / journal / logging

- overflow подписчика → `EventStreamGap` (`event.gap`) с
  `dropped`; SSE queue 100;
- `ScanEventJournal.stop()` сначала отписывается, отменяет task,
  затем дренирует очередь;
- `LoggingSubscriber` подписывается на все event types, уровень
  применяется в `handle_event`;
- при недоступном outbox `sse_event_bus=None`, router
  переключается на live event bus;
- recovery re-open outbox/command store.

Тесты:

- `test_event_gap.py`;
- `test_journal_drains_queue_on_stop`;
- `test_subscriber_uses_unfiltered_bus_subscription`.

## 4. C-04. SSE Last-Event-ID / replay

- ручной reconnect передаёт `lastEventId` в URL;
- сервер принимает header `Last-Event-ID` или query `lastEventId`;
- replay пачками по 500, до 5000; при превышении — `gap`;
- heartbeat 15 с против 60 с proxy timeout;
- SSE queue 100;
- клиент обрабатывает `gap` как warning.

Тесты:

- existing `test_scan_sse.py` replay;
- smoke SSE.

## 5. C-05. Scan status authority

- scan_state — authoritative;
- event fallback только при совпадающем `scan_id`;
- событие без `scan_id` не перекрывает state;
- stale heartbeat → interrupted/stale.

Тесты:

- `test_scan_status_authority.py`;
- `test_scan_status_fallback.py`.

## 6. Документация

- `ADR-029-scan-cancel-event-delivery.md`;
- индекс ADR;
- `architecture-rules.md` — раздел Scan cancel/event delivery;
- docs timeout `sse.subscription_wait` = 15.

## 7. Проверки

```text
unit/API .......................... 1183 passed
smoke/Playwright .................. 95 passed
ruff .............................. clean
mypy .............................. 251 files, strict
lint-imports ...................... 5/5 kept
docs consistency .................. 0 errors
bundle ............................ rebuilt
```

## 8. Release

```text
dist/dds-1.1.86.zip
SHA-256: ac555b852b5aeac7b5f7ea09973ef03780f9b5d29c837c1aca83882b695bee77
files: 244
verify: OK
```

## 9. Target actions

Target `192.168.0.151` недоступен. После включения:

1. Backup DB/WAL/SHM/auth.
2. Deploy 1.1.86.
3. Проверить:
   - cancel до старта / во время / в secondary / без active;
   - queue cancel pending start;
   - terminal events без дублей;
   - SSE reconnect после обрыва, Last-Event-ID;
   - replay >200 событий;
   - gap при переполнении;
   - журнал после shutdown;
   - secondary/module строки в `dds.log`;
   - `/scan/status` не показывает чужой scan.
4. Rollback к backup и предыдущему релизу.

## 10. Готовность Phase D

Все стадии Phase C локально завершены.

**К Phase D готов.**

Production-развёртывание Phase C остаётся отдельной операцией и
заблокировано недоступностью target.
