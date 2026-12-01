# Этап 7. Observability

Дата: 2026-11-23

## 1. Результат

Реализовано:

- `/api/readyz`;
- `/api/system/metrics`;
- `/api/system/alerts`;
- JSON-метрики БД, диска, scan, backup, ошибок, логов, процессов;
- алерты по порогам;
- ротация supervisor-лога;
- документация.

## 2. Readiness

`/api/readyz`:

- без auth;
- проверяет БД через `database_maintenance_service.health`;
- 503 при отсутствии/ошибке БД;
- возвращает schema/documents.

Первый вариант ошибочно ожидал плоский health и давал 503
на живой БД; исправлено на `health["active"]`.

## 3. Metrics

Endpoint:

```text
GET /api/system/metrics
```

Содержит:

```text
database: path, size, WAL, SHM, schema, documents, FTS, quick_check
disk: free
scan: status, stage, percent, elapsed, ETA, counters
backup: latest, age, count
errors: scan_errors stats
logs: size, age
processes: web pid, children
alerts
```

Реальный ответ после restart:

```text
ready              200
schema_version     16
documents          41395
database size      3 005 112 320
WAL                1 602 712
backup age         0,83 ч
backup count       2
scan status        completed
alerts             []
```

## 4. Alerts

Пороги:

```json
"observability": {
  "disk_free_min_mb": 1024,
  "backup_max_age_hours": 36,
  "scan_stale_minutes": 30
}
```

Коды:

```text
disk_low
backup_missing
backup_stale
scan_long_running
database_error
```

## 5. Logs

- приложение: `RotatingFileHandler`;
- supervisor: ротация 10 МБ × 5;
- `dds_logs/` — единый каталог.

Добавлен тест `test_supervisor_log_rotation`.

## 6. Тесты

Добавлены:

```text
test_observability_metrics_and_readyz
test_readyz_reports_database_error
test_observability.py::test_collect_metrics_alerts
test_collect_metrics_missing_backup
test_supervisor_log_rotation
```

Результат:

```text
unit/API .................................. 1002 passed, 2 warnings
smoke ..................................... 41 passed
ruff ...................................... passed
mypy ...................................... 197 files, strict
```

## 7. Реальная проверка

DDS перезапущен:

```text
DDS_BUILD_HASH=phase7-observability-2026-11-23
/healthz          200
/api/readyz       200
```

## 8. Ограничения

- Метрики по запросу, нет push/Prometheus exporter.
- Нет внешней отправки алертов: нужен poller/cron.
- `processes.web_children` не включает supervisor/scan-worker.
- `service.health` сканирует active и original; для больших БД
  это не бесплатно, endpoint следует опрашивать не чаще
  раз в 30–60 с.

## 9. Готовность к этапу 8

Этап 7 закрыт:

- readiness работает;
- метрики доступны;
- алерты вычисляются;
- логи ротируются;
- документация и тесты есть;
- реальные endpoints проверены.

**К этапу 8 — acceptance/DR — готов.**
