# Этап 10. Hypercare

Дата: 2026-11-23

## 1. Результат

Добавлено:

- `tools/dds_hypercare.py` — ежедневная проверка;
- `tools/dds_soak.py` — soak-проверка;
- `tools/dds_backup_job.py` — backup по расписанию;
- systemd timer/service и Windows PowerShell;
- `docs/hypercare.md`.

## 2. Hypercare check

Проверяет:

```text
/api/healthz
/api/readyz
/api/system/metrics
backup age
alerts
search query
```

Exit code 1 при critical.

Пароль передаётся через env, не аргументом.

## 3. Soak

```bash
python tools/dds_soak.py \
    --duration-seconds 3600 \
    --interval-seconds 30
```

Фиксирует samples/failures; exit code 1 при сбое.

Полный 72h soak не выполнялся в текущей сессии.

## 4. Scheduled backup

```bash
python tools/dds_backup_job.py --config config.json
```

Не требует HTTP/auth, использует SQLite backup API.
Шаблоны:

```text
deploy/systemd/dds-backup.service
deploy/systemd/dds-backup.timer
deploy/windows/dds-backup.ps1
```

## 5. Тесты

Добавлены:

```text
test_evaluate_healthy_and_unhealthy
test_check_once_public_endpoints
test_scheduled_backup_job
```

Результат:

```text
unit/API .................................. 1009 passed, 2 warnings
smoke ..................................... 41 passed
ruff ...................................... passed
mypy ...................................... 202 files, strict
```

## 6. Реальная проверка

```text
DDS health 200
build hash phase8-acceptance-2026-11-23
```

## 7. Ограничения

- Hypercare 14 дней не проводился.
- 72h soak не выполнялся.
- Реальный cutover на целевой площадке не выполнялся.
- Автоматическая отправка алертов не реализована.
- Windows Task Scheduler не проверялся.

## 8. Готовность к этапу 11

Этап 10 закрыт:

- daily check tool;
- soak tool;
- scheduled backup;
- документация;
- тесты.

**К этапу 11 — передача в регулярную эксплуатацию —
готов условно.**

Обязательные условия перед полным production:

1. cutover на целевой площадке;
2. 14 дней hypercare;
3. 72h soak;
4. 50k load;
5. Windows/ACL smoke.
