# ADR-032: Contentless FTS и doc-level поиск

| Поле | Значение |
|---|---|
| Дата | 2026-12-02 |
| Автор | DDS team |
| Статус | accepted |
| Supersedes | частично ADR-030 (D-04) |
| Superseded-by | — |
| Связанные ADR | ADR-003, ADR-006, ADR-010, ADR-030 |
| Фаза внедрения | D-01/D-04 |

## Контекст

`page_text.normalized_text` хранил вторую копию текста, а
`text_index_fts` был external-content FTS. Поиск группировал все
совпавшие страницы через Python/database temp B-tree до LIMIT:
на широком запросе это давало глубокую пагинацию и лишнюю память.
Нужно было:

- убрать хранимую копию нормализованного текста;
- получить doc-level count/top-N без GROUP BY по страницам;
- сохранить сниппеты и подсветку по оригинальному тексту.

## Альтернативы

### Альтернатива 1: оставить external-content FTS

**Плюсы.** Нет миграции, сниппеты напрямую из FTS.

**Минусы.** Дублирование ~нормализованного текста, page-level
GROUP BY и temp B-tree.

**Причина отказа.** Не закрывает D-01/D-04.

### Альтернатива 2: только doc-level FTS

**Плюсы.** Минимум индексов.

**Минусы.** Нет page-hit ранжирования/сниппетов; пришлось бы
сканировать страницы выбранных документов и терять page-level
семантику.

**Причина отказа.** Ломает существующий контракт `PageHit`.

### Альтернатива 3: contentless page FTS + contentless doc FTS

**Плюсы.** Нормализованный текст не хранится; page FTS даёт
page-hits; doc FTS даёт count/top-N по одной строке на документ;
сниппеты строятся из `page_text.text_content`.

**Минусы.** Два FTS-индекса; doc-индекс хранит термы тела документа
(не текст); миграция 2.3M страниц требует backup/VACUUM.

**Причина выбора.** Закрывает D-01 и D-04 без изменения API
`SearchResult.pages`.

## Решение

1. Schema v30:
   - `page_text(doc_id, page_number, text_content)` — без
     `normalized_text`;
   - `text_index_fts` — contentless, индексирует только
     `normalized_text`, rowid = `page_text.rowid`;
   - `document_search_fts` — contentless, одна строка на документ,
     rowid = `documents.rowid`, тело = path + нормализованный текст
     страниц.
2. Writer передаёт нормализованный текст прямо в FTS, не сохраняя
   его в `page_text`.
3. Search:
   - `COUNT(*)`/top-N по `document_search_fts`;
   - page-hits и сниппеты — из `page_text` для выбранных документов;
   - empty query остаётся прямым запросом к `documents`.
4. Migration v29→v30:
   - backup обязателен;
   - сборка contentless page FTS;
   - backfill `document_search_fts`;
   - пересборка `page_text` без normalized;
   - rollback — восстановление backup.
5. `VACUUM` выполняется отдельной offline-операцией
   (`tools/migrate_v30.py --vacuum`), а не в startup-миграции.

## Последствия

- `page_text.normalized_text` удалён; нормализация хранится только
  внутри FTS-индекса.
- Doc-level count не сканирует страницы.
- Появляется второй FTS-индекс; суммарный размер нужно измерять
  после миграции. Doc-индекс нужен для D-01; page-индекс — для
  точных page-hits.
- Миграция требует backup и окна обслуживания.
- Запросы, которые напрямую писали `page_text.normalized_text`,
  должны использовать writer/миграцию.
- Для relevance-сортировки API использует keyset-cursor
  `(rank, doc_id)`; `next_cursor` возвращается клиенту. Прямые
  переходы по номеру страницы остаются offset-fallback.

## Ссылки

- `dds_core/infrastructure/database.py` — schema v30.
- `dds_core/infrastructure/sqlite_index_writer.py` — запись FTS.
- `dds_core/infrastructure/fts5_search_backend.py` — doc-level поиск.
- `tools/migrate_v30.py` — offline migration.
- `tests/test_d01_d04_schema.py` — v29→v30 и поиск.
