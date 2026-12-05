# Observability

## Endpoints

```text
GET /api/healthz       liveness (без auth)
GET /api/readyz        readiness (БД доступна)
GET /api/system/metrics JSON-метрики (admin)
GET /api/system/alerts  только алерты (admin)
GET /api/diagnostics    диагностика (admin)
```

Supervisor:

```text
GET /healthz
GET /api/bootstrap/status
```

## Metrics

`/api/system/metrics` возвращает:

```text
database
  path, original_path, exists, size_bytes,
  wal_bytes, shm_bytes, schema_version, documents,
  fts_rows, quick_check, error
disk.free_bytes/free_mb
scan.phase/status/stage/progress_percent/elapsed_seconds/eta_seconds
backup.latest/age_hours/count
errors (scan_errors stats)
logs.directory/size_bytes/age_seconds
processes.web_pid/web_children
alerts[]
```

## Alerts

Секция:

```json
"observability": {
  "disk_free_min_mb": 1024,
  "backup_max_age_hours": 36,
  "scan_stale_minutes": 30
}
```

Коды:

```text
disk_low              critical
backup_missing        warning
backup_stale          warning
scan_long_running     warning
database_error        critical
```

Порог `scan_long_running` — scan running дольше
`scan_stale_minutes` и прогресс < 100%.

## Readiness

`/api/readyz` возвращает `503`, если:

- сервис БД недоступен;
- файл БД не найден;
- `inspect_database` вернул ошибку.

`/api/healthz` — только liveness процесса.

## Logs

- `dds.log` — RotatingFileHandler;
- `dds-supervisor-worker.log` — ротация при 10 МБ,
  до 5 архивов;
- `dds_logs/` — все логи.

## Проверка

```bash
curl http://127.0.0.1:8000/api/healthz
curl http://127.0.0.1:8000/api/readyz
curl -H 'Cookie: ...' http://127.0.0.1:8000/api/system/metrics
```

## Ограничения

- Метрики собираются по запросу, без Prometheus-сервера.
- `processes.web_children` — только дочерние процессы
  web-процесса; scan-worker/supervisor требуют проверки
  supervisor status.
- Алерты не отправляются наружу: нужен внешний poller/cron.
