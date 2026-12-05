# Этап 8. Acceptance и DR

Дата: 2026-11-23

## 1. Результат

Проведена приёмочная проверка всех основных сценариев.
Добавлен воспроизводимый DR drill:

```text
tools/dr_drill.py
```

Документация:

```text
docs/acceptance-dr.md
```

## 2. Acceptance matrix

| Сценарий | Результат |
|---|---|
| Config preflight | pass |
| Startup | pass |
| Restart | pass |
| Update N→N+1 | pass (временная БД) |
| Failed update rollback | pass |
| Backup idle | pass |
| Backup during scan | pass (unit/online backup) |
| Restore clean | pass |
| Restore tampered | pass (checksum reject) |
| Sidecars | pass |
| Auth preserve | pass |
| Search/TQR | pass |
| Second instance | pass |
| Security headers | pass |
| Metrics/readiness | pass |
| Log rotation | pass |
| Full scan 41 395 | pass |
| 50k scan | not run |
| 72h soak | not run |
| Windows/ACL | not run |
| Disk full | partial (backup preflight) |

## 3. DR drill

```bash
.venv/bin/python tools/dr_drill.py --workdir /tmp/dds-dr
```

Результат:

```json
{
  "ok": true,
  "backup_ms": 11.867,
  "restore_ms": 1.558,
  "documents": 1,
  "quick_check": "ok",
  "auth_preserved": true
}
```

Проверено:

- backup создан;
- active БД удалена;
- restore выполнен;
- scan sidecar удалён;
- auth сохранён;
- counts/quick_check корректны.

## 4. Реальные данные

Из предыдущих этапов:

```text
documents          41 395
FTS                128 402
TQR                219
full scan          28 мин 51 с, 0 errors
backup 3 ГБ        ~10 мин 8 с, 332 239 756 байт
restore            < 1 мин до health ready
backup age         0,85 ч на момент проверки
```

## 5. Тесты

Добавлен acceptance-тест DR drill:
`test_dr_drill_end_to_end`.


```text
unit/API .................................. 1003 passed, 2 warnings
smoke ..................................... 41 passed
ruff ...................................... passed
mypy ...................................... 198 files, strict
```

## 6. RPO/RTO

- Автоматическое расписание backup не реализовано.
- Без внешнего cron/Task Scheduler RPO не гарантирован.
- RTO фактического restore малой/средней БД — минуты;
  для 3 ГБ ориентир < 5 минут.

## 7. Что осталось до полного production

- 50k load test;
- 72h soak;
- Windows/ACL smoke;
- автоматическое backup-расписание;
- cutover rehearsal на целевой площадке;
- внешняя отправка алертов.

## 8. Решение

**Conditional Go для пилота.**

Автоматические сценарии, backup/restore, update/rollback,
security, metrics и поиск проверены. Полный production
требует закрыть 50k/72h/Windows/backup schedule.

**Готовность к этапу 9 (cutover) — условная:**
процедура cutover готова, но перед production нужен
rehearsal на целевой площадке.
