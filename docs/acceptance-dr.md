# Acceptance и DR

## Матрица приёмки

| Сценарий | Проверка | Статус |
|---|---|---|
| Config preflight | `run.py --validate-config` | pass |
| Запуск | `/healthz`, `/api/readyz` | pass |
| Restart | health/index/search | pass |
| Update N→N+1 | временная БД, stage/switch/backup | pass |
| Failed update rollback | update/rollback test | pass |
| Backup idle | metadata/checksum/quick_check | pass |
| Backup during scan | online SQLite backup | pass (unit) |
| Restore clean | quick_check/FK/counts | pass |
| Restore tampered | checksum reject | pass |
| Sidecars | scan sidecars removed, auth preserved | pass |
| Search/TQR | 30 results / 219 TQR | pass |
| Second instance | instance lock | pass |
| Security headers | CSP/XFO/HSTS tests | pass |
| Metrics/readiness | API tests | pass |
| Log rotation | supervisor helper | pass |
| Full scan | 41 395 docs, 0 errors | pass |
| 50k scan | — | not run |
| 72h soak | — | not run |
| Windows/ACL | — | not run |
| Disk full | backup preflight test | partial |

## DR drill

```bash
.venv/bin/python tools/dr_drill.py --workdir /tmp/dds-dr
```

Проверяет:

1. создание БД;
2. backup;
3. повреждение/удаление active БД;
4. restore;
5. удаление scan sidecars;
6. сохранение auth;
7. quick_check и counts.

## RPO/RTO

- RPO зависит от расписания backup. Автоматического
  планировщика нет; нужен cron/Task Scheduler.
- Фактический backup 3 ГБ: ~10 мин 8 с.
- Фактический restore 41 395 документов: < 1 мин
  (по времени готовности health).
- Целевые RPO/RTO должны быть утверждены для production.

## Критерии Go/No-Go

Go для пилота:

- все автоматические тесты зелёные;
- backup/restore drill успешен;
- security/readiness проверены;
- известные ограничения приняты.

No-Go до полного production:

- нет 72h soak;
- нет 50k load test;
- не проверен Windows/ACL;
- нет автоматического backup-расписания;
- не проведён cutover rehearsal на целевой площадке.
