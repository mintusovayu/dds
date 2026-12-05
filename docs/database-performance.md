# Производительность БД на больших объёмах

## Быстрый health

`/api/database/health` и `/api/readyz` не должны читать весь файл БД.
Для сигнатуры SQLite читаются только первые 16 байт через `open()`.

Быстрый режим (`deep=false`) проверяет:

- существование/читаемость файла;
- сигнатуру SQLite;
- версию схемы;
- число документов;
- размеры страниц/freelist.

Он не выполняет `COUNT(*)` по `page_text`, `text_index_fts` и
`document_native_files`. Эти проверки — только `deep=true`.

## Комплект документа

Запросы по `family_key` используют диапазон:

```sql
WHERE f.family_key >= ? AND f.family_key < ?
```

с границами `prefix + "-"` и `prefix + "."`, а не `LIKE 'prefix-%'`.
Это позволяет SQLite использовать уникальный BINARY-индекс
`document_families(family_key)` и индекс
`document_family_members(family_id, role)`.

## Диагностика

Медленные SQL-запросы публикуются событием `db.query_slow` с
`EXPLAIN QUERY PLAN`. Полный `integrity_check` на большой БД —
отдельная тяжёлая операция, не часть обычного health.
