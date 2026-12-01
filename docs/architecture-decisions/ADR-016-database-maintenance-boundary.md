# ADR-016: DB maintenance boundary

| Поле | Значение |
|---|---|
| Дата | 2026-11-20 |
| Автор | DDS team |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-008 |
| Фаза внедрения | 16 |

## Контекст

После добавления recovery/backup/diagnostics эти функции были
реализованы в `dds_web/db_recovery.py`, `dds_web/database_diagnostics.py`
и `dds_web/db_backup.py`. Это нарушило правила:

- SQL допустим только в infrastructure/tools/tests;
- web не должен напрямую работать с SQLite/schema constants;
- router не должен содержать business logic.

Архитектурные тесты этого не обнаруживали, так как проверяли только
routers и application.

## Альтернативы

### Альтернатива 1: оставить в web

Плюсы: минимальные изменения.
Минусы: дальнейшее размывание слоёв, дублирование DB-логики,
невозможность переиспользовать maintenance вне HTTP.

Отказ: нарушает `docs/architecture-rules.md`.

### Альтернатива 2: infrastructure + application service

Плюсы: чистое направление зависимостей, тестируемость, единая
точка DB-maintenance, router становится HTTP-адаптером.

Минусы: больше классов и DI.

Выбрана.

## Решение

- Protocol `IDatabaseMaintenance` и `IDatabaseMaintenanceService`
  объявлены в domain.
- SQLite-реализация: `dds_core/infrastructure/database_diagnostics.py`,
  `database_backup.py`, `database_recovery.py`,
  `database_maintenance.py`.
- Application-фасад: `DatabaseMaintenanceService`.
- Composition root создаёт concrete backend.
- Router `system` вызывает только application-service.
- `run.py` и `lifespan` используют infrastructure recovery только
  как composition root.
- Добавлены guardrail-тесты:
  - web не импортирует infrastructure вне lifespan/bootstrap;
  - web не импортирует sqlite3;
  - domain не импортирует верхние слои.

## Последствия

- web-слой больше не знает о SQLite.
- Backup/recovery можно использовать из CLI/будущего maintenance UI.
- Нужно поддерживать протокол при добавлении новых DB-операций.
- Остаются крупные scan/lifespan-модули — отдельная задача.
