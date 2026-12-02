# Phase P6: observability, alerts, runbooks

Дата: 2026-12-02  
Версия: **1.1.99**  
Tag: `v1.1.99-p6`  
Схема: **31**

## R-060. Event bus / SSE metrics

`/api/system/metrics` теперь включает:

```text
event_bus.queue_size
event_bus.dropped_events_total
event_bus.subscriber_gap_total
event_bus.subscriber_dropped_total
db_pool.timeouts_total
db_pool.avg_wait_ms / max_wait_ms
query_latency.search.p95_ms
query_latency.tags.p95_ms
```

`ConnectionPool` накапливает `acquired_total`, `timeouts_total`,
`avg_wait_ms`, `max_wait_ms`; `SQLiteAdapter.get_pool_stats()`
возвращает их.

## R-061. FTS, lease, tag index

- deep `inspect_database()` вычисляет `fts_parity`;
- metrics отдают `database.doc_fts_rows` и `database.fts_parity`;
- `scan.lease_age_seconds` вычисляется по leader-lease file;
- `tag_index.last_refresh` содержит status/count/duration
  и `peak_rss_delta_kb` на платформах с `resource`.

## R-062. Alerts

Новые alerts:

```text
event_bus_dropped
event_bus_gap
db_pool_timeout
query_latency_high
tag_index_error
fts_parity
```

Пороговые значения — в `observability` config:
`query_p95_max_ms`, `pool_timeouts_max`,
`event_bus_dropped_max` + существующие disk/backup/scan.

## R-063. Runbook

Добавлен [docs/observability-runbook.md](../docs/observability-runbook.md):
панели дашборда, реакция на каждый alert, escalation,
сохранение evidence до рестарта.

## Проверки

```text
unit .......................... 1237 passed
smoke ......................... 94 passed
line coverage ................. 80.01% (gate 80%)
branch coverage ............... 68.91% (gate 68%)
ruff .......................... clean
mypy .......................... 258 files, no issues
docs links .................... OK
```

## Release

Собран из clean tag `v1.1.99-p6`:

```text
dist/dds-1.1.99.zip
files: 245
size:  1 005 345 bytes
SHA-256:
de6c56aa4c077069bb1706676f60718d42bd8b600244ca0602ff6efab9e81eba
verify: OK
```

Git:

```text
7f2979b feat: add runtime metrics, alerts, and observability runbook
b4ae5c6 feat: expose leader lease age in metrics
tag: v1.1.99-p6
git status: clean
```

## Target

```text
target:     1.1.92 / schema 30
state:      offline
P6 deploy:  not performed
```

## Готовность к P7

P6 завершён: метрики event bus/pool/query/FTS/lease/tag index,
alerts и runbook готовы. Следующий этап — P7 canary/full rollout,
восстановление target и итоговый production-readiness аудит.
