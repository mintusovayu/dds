# Event subsystem: independent findings

Дата: 2026-12-01
Статус: read-only; код не менялся.

## Поток

```mermaid
flowchart LR
  P["ScanOrchestrator / ScanPipeline<br/>(web или scan_worker)"] -->|publish| EB["AsyncEventBus<br/>queue=1000, drop-on-full"]
  EB -->|subscribe| LS["LoggingSubscriber<br/>filter by level mapping"]
  EB -->|"subscribe scan.*<br/>queue=1000"| J["ScanEventJournal"]
  J -->|"to_thread: 1 commit/event"| ST[("SQLite scan_events<br/>WAL, retention 7d")]
  ST -->|"poll 150ms<br/>cursor=max_id"| R["ScanEventRelay<br/>batch=100"]
  R -->|"publish + event_id"| SB["sse_event_bus<br/>queue=1000"]
  SB -->|"subscribe queue=10"| G["GET /api/scan/progress"]
  ST -.->|"replay ≤200<br/>only Last-Event-ID"| G
  G -->|"id:/data: frames"| C["Browser EventSource"]
  C -.->|"manual reconnect = NEW EventSource<br/>NO Last-Event-ID"| G
```

## Findings

### EV-01 HIGH — Replay недостижим при ручном reconnect

`dds_web/static/js/sse.js:393-400` создаёт новый `EventSource`;
`reconnect()` (`:555-564`) закрывает старый и планирует новый
`connect()`. Браузер передаёт `Last-Event-ID` только при
автоматическом reconnect **того же** объекта. Поэтому
`dds_web/routers/scan.py:583-604` почти никогда не получает
заголовок, а replay не выполняется.

Даже при корректном заголовке replay делает **один**
`fetch_after(..., 200)` без догона. После 200 записей остаётся
дыра без `gap`-маркера.

**Рекомендация:** передавать `lastEventId` в URL/параметре при
ручном reconnect; не закрывать EventSource при ошибке; replay
пачками до догона; ввести epoch/seq и `gap`-событие.

### EV-02 MEDIUM — Потеря событий в per-connection queue

`scan.py:545` — очередь SSE-подписчика `max_queue_size=10`.
`event_bus.py:504-522` при `QueueFull` молча отбрасывает событие,
увеличивая только глобальный счётчик. Relay публикует до 100
событий за poll, поэтому медленный клиент/VPN гарантированно
теряет warnings/progress без уведомления.

**Рекомендация:** коалесить progress, увеличить per-connection
очередь, отправлять `{"event":"gap","lost":N}` и отдавать
per-subscriber drops в диагностику.

### EV-03 MEDIUM — Журнал не дренируется при shutdown

`scan_event_journal.py:81-90` — `stop()` сразу `task.cancel()`, без
вычитки очереди. `shutdown.py:175-180` останавливает журнал сразу
после отмены скана. `scan.cancelled`/`scan.completed`, ещё
лежащие в очереди подписки, могут не попасть в outbox, а
`to_thread` append — не успеть до `store.close()`.

**Рекомендация:** drain до `unsubscribe()` + timeout, как в
`LoggingSubscriber`, затем закрывать store.

### EV-04 MEDIUM — LoggingSubscriber не получает secondary/module events

`logging_subscriber.py:276-277` при `event_types=None` подписывается
только на ключи `default_level_mapping()`. В mapping нет
`scan.secondary.*` и `module.<name>.*`; fallback «прочие → INFO»
в `handle_event` недостижим. Проверено: `INFO subscribed types: 22`.

**Рекомендация:** подписываться на все типы (фильтрация уровня уже
есть) или добавить allow-list/префиксы secondary/module.

### EV-05 MEDIUM — Недоступный outbox даёт «живой, но пустой» SSE

`startup.py:129-141` ловит исключение создания store/journal/relay
и только печатает; `sse_event_bus` создан раньше (`:118-119`).
`scan.py:519` использует `deps.sse_event_bus or deps.event_bus`, а
`context.py:122` всегда заполняет `sse_event_bus`. Fallback на
живую шину недостижим.

**Рекомендация:** при сбое outbox не создавать `sse_event_bus`
(тогда fallback), либо явно отдавать `degraded` и 503/алерт.

## Вывод

Event subsystem выглядит стройно на схеме, но его **надёжность
ниже заявленной**: SSE не является replay-safe, очередь
подписчика мала и теряет события молча, журнал не дренируется,
а logging-подписка не покрывает secondary/module. Эти дефекты
не блокируют локальный UI, но критичны для диагностики production
и для SSE после обрывов.
