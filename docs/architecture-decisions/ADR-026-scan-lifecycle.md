# ADR-026: Владелец и жизненный цикл сканирования

**Статус:** accepted
**Дата:** 2026-12-01

## Контекст

`scan_state` обновлялся несколькими процессами, а статус API мог
браться из журнала событий без проверки `scan_id` и живости
владельца. Это давало:

- вечный `running` после краха;
- сброс живого скана при старте web-процесса;
- параллельный secondary recovery и primary scan;
- потерю `claimed`-команд scan-worker.

## Решение

1. `scan_state` — единственный авторитетный источник состояния.
2. Каждая запись имеет `owner_id`, `heartbeat_at`,
   `cancel_requested`, `state_version`.
3. Pipeline/worker обновляет heartbeat не реже
   `SCAN_HEARTBEAT_INTERVAL_SECONDS`.
4. `reset_stale` прерывает только `running` с heartbeat старше
   `SCAN_STALE_HEARTBEAT_SECONDS`, а не все running.
5. `ScanStatusService` использует журнал событий только как
   fallback для того же `scan_id` и только при свежем heartbeat.
6. Очередь команд:
   - один pending/claimed `start`;
   - idempotency key;
   - lease и reclaim после падения worker;
   - cancel — отдельная команда, читаемая во время scan.
7. Терминальные события (`scan.completed`, `scan.cancelled`,
   `scan.secondary.completed`) не вытесняются из очередей.

## Инварианты

```text
один активный primary scan
running ⇒ свежий heartbeat
terminal событие ровно одно на scan_id
cancel → cooperative stop → drain → terminal
```

## Последствия

- схема v29 (additive columns/index);
- scan-worker и web-процесс должны иметь общий heartbeat/lease;
- при старте web-процесса нельзя сбрасывать scan живого worker;
- новые тесты: state machine, heartbeat, queue lease, terminal events.

## Rollback

Колонки additive; старый код игнорирует их. При откате на версию
до v29 схема остаётся v29, требуется backup/restore по общему
правилу миграций.
