# DDS observability and alert runbook

## Metrics endpoint

`GET /api/system/metrics` (admin session) returns:

```text
database      schema, counts, FTS rows, quick_check, size/WAL
disk          free bytes
scan          phase/status/progress/elapsed
backup        latest candidate, age, count
event_bus     queue_size, dropped_events_total, subscriber_gap_total
db_pool       read_pool_size, timeouts_total, avg/max wait
query_latency search/tags p95 from request stats
tag_index     tag count and last refresh status/duration
errors        scan error stats
alerts        computed alerts
```

`GET /api/system/alerts` returns only the computed alerts.

## Alert thresholds

Configure in `config.json`:

```json
{
  "observability": {
    "disk_free_min_mb": 1024,
    "backup_max_age_hours": 36,
    "scan_stale_minutes": 30,
    "query_p95_max_ms": 300,
    "pool_timeouts_max": 0,
    "event_bus_dropped_max": 0
  }
}
```

## Alert response

### database_error / integrity

1. Stop writes if possible; do not restart repeatedly.
2. Check `quick_check`, disk, WAL.
3. Restore latest verified backup or run SQLite recovery.
4. Do not delete the damaged DB before preserving it.

### fts_parity / tag_index_error

- `index_status` uses real counts for page/doc FTS.
- If mismatch: schedule reindex; do not trust search until parity is
  restored.
- Tag index error: call tag rebuild; verify `tag_entity` vs
  `tag_search_fts` counts.

### event_bus_dropped / event_bus_gap

- Check subscriber queue depth and SSE reconnect rate.
- A single gap is tolerated; sustained gaps mean slow clients or
  event burst.
- Restarting the app clears counters; preserve metrics before restart.

### db_pool_timeout

- Check `read_pool_size`, active queries, slow query log.
- Increase pool only after checking query plans; do not mask a
  full-table scan.
- API returns 503 + `Retry-After: 1`; clients should retry.

### query_latency_high

- Compare `/api/search` and `/api/tags/search` p95.
- Tags: trigram FTS should keep p95 below 250 ms; check
  `tag_search_fts` and schema31.
- Search: inspect query plan for temp B-tree; broad terms may exceed
  the budget.

### backup_stale / backup_missing

- Verify backup directory and free space.
- Run `tools/deploy_gate.py` before any release.
- A migration without a verified backup is forbidden.

### disk_low

- Free space must be ≥ `2 × DB + 128 MiB` for migration backup.
- Do not VACUUM while serving traffic.

### scan_long_running

- Check scan heartbeat/lease age, current file, error count.
- If stuck, request cancel and verify `scan_state` terminal status.
- Do not start a second scan.

## Dashboards

Minimum panels:

1. readyz/healthz and schema;
2. request p50/p95/p99 and 5xx rate;
3. search/tags p95;
4. DB/WAL size and free disk;
5. event bus dropped/gap;
6. pool wait/timeouts;
7. scan status/elapsed/errors;
8. backup age;
9. tag index last refresh.

## Logs

- `dds_logs/dds.log` — application;
- `dds_logs/dds-supervisor-worker.log` — supervisor/worker;
- startup report — `dds-startup-status.json`;
- preserve logs before restart if alerts are active.

## Escalation

1. On-call checks metrics and logs.
2. Critical DB/FTS/backup alert → stop writes, preserve evidence.
3. Roll back release if alert started after deploy.
4. Postmortem within 48 h; add regression test.
