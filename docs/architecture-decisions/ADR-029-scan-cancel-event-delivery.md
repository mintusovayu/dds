# ADR-029: Cancel contract и доставка scan-событий

| Поле | Значение |
|---|---|
| Дата | 2026-12-02 |
| Автор | DDS team |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-026 |
| Фаза внедрения | C |

## Контекст

Cancel, пришедший до старта pipeline, терялся: `run_primary_scan`
сбрасывал флаг. Cancel в очереди подтверждался как выполненный даже
без активного scan. Терминальные события могли дублироваться.
Очередь SSE-подписчика имела размер 10 и молча теряла события.
Ручной reconnect создавал новый EventSource без `Last-Event-ID`,
replay был ограничен одной пачкой 200 записей. Журнал не
дренировался при shutdown, а logging-подписка не покрывала
`scan.secondary.*`/`module.*`.

## Альтернативы

### Альтернатива 1: оставить cooperative cancel

**Описание.** Только `pipeline.cancel()` при активном pipeline.

**Плюсы.** Минимум кода.

**Минусы.** Ранний cancel теряется; очередь подтверждает
несуществующую отмену; SSE не восстанавливается.

**Причина отказа.** Не соответствует ADR-026.

### Альтернатива 2: hard cancel task

**Описание.** `task.cancel()` при любом cancel.

**Плюсы.** Быстро.

**Минусы.** Незавершённые записи/транзакции; scan статус
«completed» при живых writer-ах.

**Причина отказа.** Нарушает корректность данных.

### Альтернатива 3: persistent pending cancel + gap/replay

**Описание.** Хранить pending cancel для следующего старта,
отменять pending start в очереди, terminal idempotent, gap-событие
при overflow, `lastEventId` в URL, пакетный replay, drain журнала,
подписка логирования на все типы.

**Плюсы.** Cancel не теряется; SSE восстанавливается; диагностика
полная.

**Минусы.** Больше состояния/тестов; replay ограничен retention.

**Причина выбора.** Закрывает классы ошибок без hard-cancel.

## Решение

1. `cancel_scan()`:
   - активный pipeline/secondary → `_cancel_requested=True`;
   - idle → `_cancel_pending=True`.
2. `run_primary_scan()` потребляет pending cancel и завершает
   запись как `INTERRUPTED`.
3. Очередь: cancel pending start переводит start в `cancelled`;
   cancel без active завершается `ignored`.
4. `_publish_scan_completed`/`_publish_scan_cancelled` идемпотентны
   по `(scan_id, kind)`.
5. Event bus при overflow подписчика публикует `event.gap` с
   `dropped`; SSE отдаёт `event:"gap"`.
6. SSE:
   - per-connection queue 100;
   - `lastEventId` в query при reconnect;
   - replay пачками до 5000;
   - heartbeat 15 с.
7. `ScanEventJournal.stop()` дренирует очередь.
8. `LoggingSubscriber` подписывается на все типы; уровень
   применяется в `handle_event`.
9. При недоступном outbox `sse_event_bus=None` → router
   fallback на live event bus.

## Последствия

- Ранний/queue cancel не теряется и не подтверждается ложно.
- Терминальные события не дублируются.
- SSE имеет явный признак потери и восстановление.
- Журнал не теряет хвост при shutdown.
- Secondary/module события попадают в `dds.log`.
- Replay ограничен retention/5000; при большем объёме клиент
  получает `gap`.

## Ссылки

- ADR-026: scan lifecycle.
- `dds_core/application/scan_orchestrator.py`
- `dds_core/infrastructure/event_bus.py`
- `dds_web/routers/scan.py`
- `dds_web/static/js/sse.js`
