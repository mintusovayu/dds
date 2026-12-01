# ADR-030: Data performance guardrails

| Поле | Значение |
|---|---|
| Дата | 2026-12-02 |
| Автор | DDS team |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-008, ADR-009 |
| Фаза внедрения | D |

## Контекст

FTS-запрос группировал все совпавшие страницы до LIMIT.
`tags_only` фильтр сканировал `page_text` через LIKE (~33 с на
stage4), tag rebuild читал `page_text` через `fetchall`, а
`index_status()` на старте выполнял два полных скана (FTS и
page_text). Удаление документа не очищало tag-таблицы.

## Альтернативы

### Альтернатива 1: оставить как есть

**Плюсы.** Нет миграций.

**Минусы.** Секундные/тридцатисекундные запросы, OOM при rebuild,
долгий startup.

**Причина отказа.** Не соответствует целевым показателям Phase D.

### Альтернатива 2: contentless FTS + удаление normalized

**Плюсы.** Экономия ~5 ГБ.

**Минусы.** Требует пересборки 2.3M страниц, меняет delete/update
контракт, риск для production; внешний-content FTS сейчас
использует normalized для snippets/triggers.

**Причина отказа на этом этапе.** Слишком высокий migration-риск;
вынесено в отдельное решение после стабилизации.

### Альтернатива 3: bounded candidate + индексы + streaming

**Плюсы.** Безопасно, обратимо, быстро внедряется; сохраняет
семантику.

**Минусы.** Не устраняет дублирование normalized полностью;
candidate cap может ограничивать глубокую пагинацию.

**Причина выбора.** Лучший риск/эффект для Phase D.

## Решение

1. FTS page query ограничивает candidate rows до GROUP BY
   (`SEARCH_CANDIDATE_LIMIT`, растёт с offset, cap 200k).
2. `tags_only` использует `tag_evidence` с prefix LIKE и
   `idx_tag_evidence_tag_doc`, а не `page_text LIKE`.
3. Tag rebuild читает `page_text` через `iter_rows(batch_size=1000)`.
4. `index_status()` использует presence-probes (`LIMIT 1`) вместо
   `COUNT(DISTINCT)`/`COUNT(*)`.
5. `remove_document` очищает `tag_evidence`, `tag_relation`,
   `tag_doc_state`.
6. Query-plan тесты фиксируют FTS/tag/relation индексы.

## Последствия

- Широкие FTS-запросы ограничены по числу candidate pages.
- Tag-only фильтр использует индекс и prefix-семантику.
- Startup не сканирует миллионы строк.
- Удаление не оставляет tag-orphans.
- Дублирование normalized в `page_text` сохраняется; для его
  устранения нужен отдельный contentless-FTS проект с миграцией.

## Ссылки

- ADR-008: read-side repository.
- `dds_core/infrastructure/fts5_search_backend.py`
- `dds_core/application/metadata_filter_query_builder.py`
- `dds_core/infrastructure/sqlite_tag_repository.py`
- `dds_core/infrastructure/database.py`
