# Phase D: структурные изменения (safe subset)

Дата: 2026-12-02
Версия: 1.1.87
Основание: [Phase D execution](../phaseD-execution-2026-12-02.md), [Phase D audit](../phaseD-coverage-rules-audit-2026-12-02.md)

Цель — показать **положительные структурные сдвиги** Phase D.
D-01/D-04 остаются частичными; они отмечены пунктиром, а не
выдаются за завершённые.

## 1. FTS query: bounded candidate

![FTS query](diagrams/fts-query-before-after.png)

### До

```text
FTS MATCH
 → JOIN all page hits
 → GROUP BY doc_id (temp B-tree)
 → ORDER + LIMIT
```

### После

```text
FTS MATCH
 → candidate subquery ORDER BY rank LIMIT ?
 → GROUP BY bounded set
 → page LIMIT/OFFSET; count отдельно
```

Положительный эффект:

- SQLite не материализует все совпавшие страницы;
- стоимость ограничена candidate cap;
- count остаётся точным.

Ограничение: это **не** doc-level FTS table; D-01 частичный.

## 2. Tag filter

![Tag filter](diagrams/tag-filter.png)

**До:** `EXISTS page_text ... LIKE '%tag%'` — скан текста,
~33 с на stage4.

**После:** `EXISTS tag_evidence ... tag LIKE 'TAG%'` +
`idx_tag_evidence_tag_doc`.

Положительный эффект:

- tag_evidence используется как индекс;
- prefix-семантика вместо full-text LIKE;
- страницы документа не сканируются.

## 3. Tag rebuild

![Tag rebuild](diagrams/tag-rebuild.png)

**До:** `fetchall()` всей `page_text` (2.3M строк) → RAM.

**После:** `iter_rows(batch_size=1000)`.

Положительный эффект:

- чтение потоковое;
- пик памяти не зависит от всей таблицы.

Ограничение: evidence/relations пока накапливаются в памяти;
полный streaming-write — следующий шаг.

## 4. Startup index check

![Startup index check](diagrams/startup-index-check.png)

**До:**

```sql
SELECT COUNT(DISTINCT doc_id) FROM text_index_fts;
SELECT COUNT(*) FROM page_text;
```

**После:**

```sql
SELECT 1 FROM text_index_fts LIMIT 1;
SELECT 1 FROM page_text LIMIT 1;
```

Положительный эффект:

- startup не делает два полных скана;
- семантика «индекс пуст/не пуст» сохранена.

## 5. Deletion cleanup

![Deletion cleanup](diagrams/deletion-cleanup.png)

`remove_document` теперь очищает:

- `tag_evidence`;
- `tag_relation`;
- `tag_doc_state`.

Положительный эффект:

- нет tag-orphans;
- карточки/связи не ссылаются на удалённый документ.

## 6. Общая карта Phase D

![Phase D overview](diagrams/phaseD-overview.png)

Положительные изменения:

- bounded FTS query;
- tag index filter;
- streaming tag rebuild;
- O(1) startup probes;
- deletion cleanup;
- query-plan/budget tests.

Остаётся (красным):

- **D-01:** doc-level FTS table;
- **D-04:** contentless FTS / удаление `page_text.normalized_text`;
- branch coverage 75%;
- production benchmarks.

## 7. Чем защищено

| Инвариант | Тест |
|---|---|
| FTS count/page split | `test_query_plans` |
| Tag filter prefix | `test_phaseD_data_performance` |
| Tag index | query-plan test |
| Streaming rebuild | `iter_rows` test |
| Startup probes | `test_index_status...` |
| Deletion cleanup | `test_remove_document_cleans_tag_tables` |

## 8. Проверки

```text
unit/API .......................... 1205 passed
smoke/Playwright .................. 95 passed
ruff .............................. clean
mypy .............................. 253 files, strict
lint-imports ...................... 5/5 kept
```

## 9. Ограничение

Диаграммы отражают фактический safe subset 1.1.87.
D-01/D-04 не завершены; production-проверки на target
`192.168.0.151` невозможны.
