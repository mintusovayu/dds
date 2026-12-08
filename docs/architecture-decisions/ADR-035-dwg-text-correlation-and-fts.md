# ADR-035: DWG effective text, correlation and FTS

| Поле | Значение |
|---|---|
| Дата | 2026-12-03 |
| Автор | lead |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-034, ADR-030 |
| Фаза внедрения | Phase B |

---

## Контекст

Phase A дала стабильный sidecar/JSON/cache, но `text_units` были плоским
списком всех entity: block definitions считались как текст, INSERT не
разворачивался, table cells/dimensions не извлекались, provenance
отсутствовал. Это непригодно для поиска и корреляции.

Нужно:

- effective text: только видимые/вставленные значения;
- block definition = шаблон, ATTDEF ≠ ATTRIB;
- model/paper/layout/block path/bbox;
- сравнение с PDF/DB и решение об источнике;
- индексируемый FTS-слой с provenance.

## Альтернативы

### Альтернатива 1: PDF-only

Минусы: теряются attributes, table cells, структура, DWG-only model notes.

### Альтернатива 2: DWG-only

Минусы: DWG не всегда равен опубликованному PDF; model-space заметки
могут не входить в лист; исторические/растровые PDF.

### Альтернатива 3: PDF baseline + DWG effective + per-document decision

Принята: PDF остаётся page baseline; DWG добавляет structured/effective
text с provenance; correlation измеряет overlap; policy выбирает
PDF_PRIMARY/DWG_PRIMARY/MERGE/MANUAL_REVIEW/OCR_CANDIDATE.

### Альтернатива 4: хранить только JSON-кэш без FTS

Минусы: нет поиска; Phase C не сможет использовать данные без
повторного прохода.

## Решение

1. `format_version=2`, `extractor_version=2`.
2. Effective traversal:
   - block definitions не выводятся;
   - INSERT разворачивается с transform, attributes, nested path;
   - ATTDEF не становится текстом; ATTRIB — становится;
   - DIMENSION — из dimension text/measurement;
   - TABLE — cells/contents;
   - model/paper/layout/block_path/bbox/parent_handle.
3. Correlation:
   - normalized tokens через `normalize_text`;
   - recall/precision/F1, unique/total units, source counts, layout→page match;
   - `DwgTextDecision` с confidence/reason.
4. schema32:
   - `dwg_text_documents`, `dwg_text_units`, `dwg_text_fts`;
   - `SqliteDwgTextRepository`, `DwgTextIndexService`;
   - FTS5 unicode61, BM25/snippet.
5. PDF source abstraction: file-based + stored `page_text`.
6. Никакой автозамены PDF; `MERGE` означает объединённый индекс
   с provenance, не перезапись.

## Последствия

Плюсы:

- поиск по DWG effective text;
- attributes/table cells/dimensions учитываются;
- PDF baseline не теряется;
- метрики и решение воспроизводимы;
- Phase C может читать schema32.

Минусы:

- schema32 требует миграции/backup;
- FTS растёт вместе с units;
- table cell bbox пока на уровне table;
- MINSERT/cycle/Unknown ограничены;
- source decision требует калибровки на полном paired corpus.

## Ссылки

- `reports/dwg-viewer-text-plan-2026-12-03/TEXT-EXTRACTION-PLAN.md`
- `reports/dwg-viewer-text-plan-2026-12-03/PHASE-B-COMPLETE.md`
- ADR-034

Status: Superseded by DWG-text removal (2026-12-09)
