# ADR-017: Domain index write error

| Поле | Значение |
|---|---|
| Дата | 2026-11-20 |
| Автор | DDS team |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-005, ADR-008 |
| Фаза внедрения | 17 |

## Контекст

`ScanBatchWriter` (application) импортировал `sqlite3`, чтобы
обработать ошибку записи индекса. Это протечка infrastructure-знания
в application и нарушение DIP.

## Альтернативы

### Оставить sqlite3 в application

Плюсы: минимальные изменения.
Минусы: application зависит от конкретной СУБД; замена SQLite
потребует правок application.

Отказ: нарушает архитектурные правила.

### Доменная ошибка IndexWriteError

Плюсы: application ловит стабильный доменный тип; SQLite-специфика
остаётся в infrastructure; тесты проще.

Минусы: нужна трансляция исключений в реализации.

Выбрана.

## Решение

- `IndexWriteError` объявлен в `domain/index_writer.py`.
- `SqliteIndexWriter.write_plan`, `write_plans_batch`,
  `remove_document` оборачивают `sqlite3.Error`/`RuntimeError`.
- `ScanBatchWriter` ловит `IndexWriteError`.
- Архитектурный тест запрещает `sqlite3` в application.

## Последствия

- Application не знает о SQLite.
- Ошибки записи сохраняют исходную причину через `cause`.
- Реализации других БД обязаны транслировать свои ошибки
  в `IndexWriteError`.
