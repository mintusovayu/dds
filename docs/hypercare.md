# Hypercare (этап 10)

## Цель

Первые 2 недели после cutover — стабилизация без новых
функций. Только исправления и восстановление.

## Ежедневный чек-лист

```bash
DDS_HYPERCARE_USER=admin \
DDS_HYPERCARE_PASSWORD='...' \
python tools/dds_hypercare.py \
    --base-url http://127.0.0.1:8000 \
    --query гидро \
    --output /var/log/dds/hypercare-$(date +%F).json
```

Проверяется:

- `/api/healthz`;
- `/api/readyz`;
- `/api/system/metrics`;
- backup age;
- alerts;
- поиск контрольного запроса.

Exit code `1` — есть critical.

## Backup

```bash
python tools/dds_backup_job.py --config config.json
```

Ежедневно через:

```text
deploy/systemd/dds-backup.timer
deploy/windows/dds-backup.ps1
```

## Soak

```bash
DDS_HYPERCARE_USER=admin \
DDS_HYPERCARE_PASSWORD='...' \
python tools/dds_soak.py \
    --base-url http://127.0.0.1:8000 \
    --duration-seconds 3600 \
    --interval-seconds 30
```

Для полного production — 72 часа.

## Weekly DR

```bash
python tools/dr_drill.py --workdir /tmp/dds-dr
```

## Критерии выхода из hypercare

- 14 дней без потери данных;
- ежедневный backup успешен;
- restore drill успешен;
- `/api/readyz` стабилен;
- нет critical alerts;
- search/scan errors в норме.

## Эскалация

| Событие | Действие |
|---|---|
| ready=503 | остановить приём, проверить БД |
| backup failed | ручной backup, проверить диск |
| critical alert | incident, rollback при необходимости |
| scan errors | разобрать PDF/ошибки |
| restore failed | не запускать новое, DR |

## Этап 11

Hypercare завершается отчётом стабилизации и передачей
в регулярную эксплуатацию (этап 11).
