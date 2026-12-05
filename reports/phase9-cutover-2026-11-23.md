# Этап 9. Cutover и hypercare

Дата: 2026-11-23

## 1. Результат

Добавлен инструмент cutover:

```text
tools/dds_cutover.py
```

Команды:

```text
preflight
execute --dry-run
execute --yes
verify
```

Документация:

```text
docs/cutover.md
```

## 2. Preflight

Проверяет:

- release archive и SHA-256;
- config preflight;
- наличие БД;
- instance lock (запущен ли DDS);
- release state;
- предупреждение, если нужен stop-command.

## 3. Execute

Порядок:

1. preflight;
2. stop-command;
3. ожидание освобождения instance lock;
4. update (backup + stage + switch);
5. start-command;
6. verify `/api/healthz` и `/api/readyz`;
7. `cutover-state.json`.

При ошибке:

- state=failed;
- optional `--rollback-on-failure`;
- rollback release + DB + start.

## 4. Rehearsal

Проверено на временной среде:

```text
build release 1.0.0
DB schema 16
config valid
cutover execute --skip-verify
current=1.0.0
state=success
```

Dry-run:

```text
state=dry-run
releases не создан
```

Отказ при работающем экземпляре:

```text
instance lock удерживается
execute → exit=1
state=failed
```

## 5. Verify

```bash
python tools/dds_cutover.py verify --verify-url http://127.0.0.1:8000
```

Проверяет:

```text
/api/healthz
/api/readyz
```

Возвращает JSON и exit code.

## 6. Тесты

Добавлены:

```text
test_cutover_preflight_and_dry_run
test_cutover_execute_skip_verify
test_cutover_refuses_running_instance
```

Результат:

```text
unit/API .................................. 1006 passed, 2 warnings
smoke ..................................... 41 passed
ruff ...................................... passed
mypy ...................................... 199 files, strict
```

## 7. Hypercare

Этап 10:

- 2 недели усиленного мониторинга;
- ежедневный backup;
- ежедневные `/api/readyz`, metrics, alerts;
- еженедельный restore drill;
- только исправления, без новых функций;
- exit criteria: 14 дней без потери данных,
  backup/restore подтверждены.

## 8. Ограничения

- Реальный production cutover не выполнялся;
  проверен rehearsal на временной среде.
- 50k/72h/Windows/ACL остаются условиями полного production.
- Автоматическое backup-расписание всё ещё внешнее
  (cron/Task Scheduler).

## 9. Готовность к этапу 10

Этап 9 закрыт:

- preflight/dry-run/execute/verify есть;
- rollback procedure есть;
- cutover-state пишется;
- документация и тесты есть;
- rehearsal успешен.

**К этапу 10 — hypercare stabilization — готов.**
