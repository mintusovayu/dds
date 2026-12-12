# Эксплуатация

## Конфигурация

`config.json` (секреты, ignored), шаблон `config.json.example`.
Проверка: `run.py --validate-config --config ...`.

Основные ключи: `dds.db_path`, `rd_directory`, `log_directory`,
`modules_directory`, `reference_data_path`, `port`, `auth`,
`security`, `runtime`, `dwg`.

Секреты: env hash/salt или installer hash; не plaintext.

## Запуск

```bash
python run.py --config config.json
```

Supervisor (production):

- внешний порт supervisor;
- worker на loopback internal port;
- healthz/status/maintenance;
- action token для admin;
- restart/backup/restore.

Startup: preflight → recovery (если нужно) → миграции → компоненты →
server. Startup не требует backup; strict layout проверяется до bind.

## Backup

- snapshot SQLite + verify + xz + metadata + SHA;
- lock `.dds_maintenance.lock`;
- retention keep N;
- failed compression не оставляет финальный artifact;
- candidates: `backups/` и `dds_backup_*` в корне;
- restore только recovery-mode/admin/confirm.

Restore:

- materialize stage;
- verify quick_check/schema/FK;
- copy corrupt original + WAL/SHM preservation;
- atomic replace;
- remove old sidecars;
- restart required.

## Maintenance lock

- cross-process, directory-wide;
- owner token + pid;
- release only owner;
- live stale lock не отбирается;
- dead stale lock освобождается;
- backup/restore mutual exclusion.

## Observability

- `/api/healthz`, `/api/readyz`, `/api/system/metrics`;
- runtime snapshot;
- SSE telemetry (auth);
- startup status atomic;
- logs `dds_logs`, rotation;
- public status без путей/схемы/количеств.

## Troubleshooting

| Симптом | Действие |
|---|---|
| `database is locked` | проверить writers, busy_timeout, WAL |
| stale `running` scan | restart/recovery помечает interrupted |
| backup отсутствует | startup продолжается; recovery-empty |
| restore 409 | maintenance lock/active operation |
| SSE нет terminal | проверить event bus и scan task |
| DWG timeout | sidecar/limits, corpus |
| Office preview пуст | LibreOffice/fallback |

## Acceptance / DR

- backup restore drill;
- RPO/RTO по policy;
- Go/No-Go: full pytest, coverage, lint/mypy, smoke, target.
- target deploy — отдельный runbook; в этой сессии target недоступен.

## Проверки

`tests/test_db_recovery.py`, `tests/test_supervisor*.py`,
`tests/test_observability*.py`, `tests/test_startup*.py`.
