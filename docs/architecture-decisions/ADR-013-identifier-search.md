# ADR-013: Identifier Search

| Поле | Значение |
|---|---|
| Дата | 2026-11-17 |
| Автор | mintusovayu |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-003 (text normalization), ADR-012 (metrics v2) |
| Фаза внедрения | 13 |

---

## Контекст

Формат технических тегов/идентификаторов в РД не фиксирован.
В разных дисциплинах встречаются разные длины, разделители и
смешение кириллицы/латиницы/цифр. Глобальная нормализация текста
(`normalize_text`) помогает раскладке, но:

- не покрывает все confusable-пары (`З/3`, `O/0`, `I/1` и др.);
- применяется ко всему тексту, создавая ложные совпадения;
- не даёт допуска на опечатки;
- не сохраняет оригинальные offsets для подсветки.

## Решение

Добавлен отдельный слой идентификаторов (схема v11):

- `document_identifiers` — оригинал, `start/end`, skeleton, features;
- `identifier_fts` — trigram-FTS по skeleton;
- индекс на `skeleton` для быстрого exact-поиска.

Извлечение — **без фиксированного формата**, по признакам:
цифры, разделители, смешанные алфавиты. Дубликаты skeleton в пределах
страницы не индексируются.

Поиск:

1. exact skeleton через B-tree (быстро);
2. fallback trigram-FTS по фрагментам + confusable-aware
   Levenshtein (1–2 ошибки) для опечаток;
3. `SearchEngine` маршрутизирует тег-подобные запросы в этот слой,
   иначе использует FTS по тексту;
4. сниппет/термины строятся из оригинала;
5. pure-letter теги (``РЗА``) не индексируются, а ищутся
   query-time confusable-вариантами через обычный FTS.

Индекс заполняется `tools/build_identifier_index.py` из уже
сохранённого `page_text` (без повторного чтения PDF). При завершении
сканирования `ScanOrchestrator` обновляет identifiers **только для
документов, изменённых с начала скана** (`rebuild_changed_since`) —
вне критического flush. `SqliteIndexWriter.remove_document` удаляет
identifiers документа.

## Последствия

### Положительные

- Поиск тегов устойчив к смешению алфавитов/цифр.
- Exact-поиск быстрый; оригинал сохраняется для подсветки.
- Формат тега не задаётся жёстко.

### Ограничения

- Первичный полный rebuild — ~110 с; повторный скан без изменений
  не перестраивает identifiers (12,8 с на весь повторный скан).
- Pure-letter теги без цифр/разделителей могут не попасть в индекс.
- Trigram-fallback дороже exact; нужен контроль p95.
- Формат извлечения требует валидации на размеченном наборе.

## Ссылки

`dds_core/application/identifier_extraction.py`,
`dds_core/infrastructure/sqlite_identifier_repository.py`,
`dds_core/infrastructure/database.py`,
`dds_core/application/search_engine.py`,
`tools/build_identifier_index.py`,
`docs/search-quality-evaluation-2026-11-17.md`.
