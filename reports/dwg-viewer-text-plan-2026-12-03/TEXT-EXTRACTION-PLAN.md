# DDS DWG Text Layer: детальный план

Дата: 2026-12-03  
Связанные документы: [README.md](README.md), [VIEWER-PLAN.md](VIEWER-PLAN.md)

## 1. Цель

Извлечь из всех доступных DWG **весь текстовый слой**, сравнить его
с текстом PDF и БД, определить:

- где DWG даёт больше/точнее текста;
- где PDF остаётся основным источником;
- как объединять источники без дублей и потери provenance;
- какой алгоритм использовать для поискового индекса DDS.

Не цель: заменить PDF-текст вслепую; OCR всех PDF; repair DWG.

## 2. Что уже известно

Полный прогон:

```text
DWG files                39 981
parse success            99.945%
TEXT                     24 827 606
MTEXT                    30 337 093
attributes                4 572 122
dimensions                4 136 539
tables                       84 357
block inserts            46 122 660
Unknown entities          1 348 177
nonempty text            57 925 636
documents with text      39 947
documents without text       12
```

Но текущий probe:

- считает **все** `entities()`, включая block definitions;
- не извлекает Table cells;
- не разворачивает INSERT в effective text;
- не отделяет model/paper/layout;
- не строит provenance;
- Unknown не классифицирует.

Следовательно, 57.9 млн — верхняя оценка, не готовый текстовый слой.

## 3. Источники текста

| Источник | Что берём | Приоритет |
|---|---|---|
| TEXT | value, height, layer, space | 1 |
| MTEXT | value после formatting, paragraphs, columns | 1 |
| ATTRIB | effective tag/value экземпляра | 1 |
| ATTDEF | prompt/default (только диагностика) | 3 |
| DIMENSION | text + measurement + override | 1 |
| TABLE | все ячейки, merged, block cells | 1 |
| INSERT | nested entities + attributes + block name | 1 |
| MULTILEADER/LEADER | text/leader content | 2 |
| TOLERANCE | text | 2 |
| Unknown | raw text-like tags | 4 (low confidence) |
| Raster/OLE/underlay | нет текста; только OCR fallback | 5 |

### 3.1. Effective traversal

Ключевая проблема: **block definition vs INSERT**.

```text
BLOCK definition "PUMP" contains TEXT "НАСОС"
INSERT "PUMP" at 3 местах
```

Нельзя:

- добавить "НАСОС" один раз из definition и забыть 3 вхождения;
- добавить definition + 3 INSERT = 4 (дубль).

Правило:

- definition — шаблон, не самостоятельный текст;
- INSERT — effective occurrence с transform, layer, attributes;
- nested INSERT — рекурсивно;
- dynamic block visibility — учитывать;
- cycle/depth limit;
- для метрик: occurrence count и unique text count отдельно;
- для поиска: occurrence с provenance, но dedupe отображения.

### 3.2. DIMENSION

- брать `dimension.text`/measurement;
- anonymous `*D` block не считать вторым текстом;
- `<>` заменять на measurement;
- tolerance/override сохранять.

### 3.3. TABLE

- rows/cells/merged;
- text cells + block cells;
- `\P`/formatting внутри cell;
- не считать table cell как отдельный MTEXT, если он одновременно
  присутствует как entity;
- пустые ячейки не создавать.

### 3.4. Unknown

- `UnknownEntity` raw DWG/DXF;
- извлекать только строки с текстовыми group codes;
- confidence low;
- обязательно diagnostic, не silent.

## 4. Нормализация

Хранить **raw** и **normalized**.

```text
raw_text       исходное значение
clean_text     formatting удалён, line breaks сохранены
normalized     NFKC, casefold, пробелы, пунктуация
search_text    normalized + числа/теги
```

Правила:

- MTEXT: `\P`, `\f...;`, `\W...;`, `{...}`, `\~`, `\U+XXXX`;
- `%%c` → Ø, `%%d` → °, `%%p` → ±;
- Unicode NFKC;
- CP1251/legacy: acadrust decoding + fallback;
- PDF: hyphenation, ligatures, line breaks;
- числа: не удалять, но отдельный токен-класс;
- equipment tags: `1550-XV-0008` как один токен;
- не lower-case для отображения, только для индекса.

## 5. Text unit schema

```json
{
  "doc_id": "...",
  "handle": "2A2",
  "parent_handle": "2A0",
  "source_type": "MTEXT",
  "space": "paper",
  "layout": "Layout1",
  "layer": "TEXT",
  "block_path": ["TITLE_BLOCK"],
  "bbox": [10, 10, 90, 30],
  "raw_text": "{\\fGOST...;НАСОС ...}",
  "clean_text": "НАСОС ...",
  "normalized": "насос ...",
  "confidence": 0.95,
  "occurrence": 1,
  "unique_key": "..."
}
```

SQLite:

```text
dwg_text_units
dwg_text_occurrences
dwg_text_docs
dwg_text_metrics
dwg_text_decisions
dwg_text_fts (FTS5)
```

`dwg_text_units` — уникальные clean-тексты;
`occurrences` — handle/layout/block/bbox.

### 5.1. Миграция и флаги

- schema31 → **schema32** (аддитивно, без изменения PDF-таблиц);
- feature flags:
  - `DDS_DWG_TEXT_EXTRACT=0`
  - `DDS_DWG_TEXT_SEARCH=0`
  - `DDS_DWG_TEXT_DECISION=0`
- rollback: выключить flags, оставить таблицы (не удалять данные);
- filled tables можно пересобрать по file hash;
- FTS reindex — отдельная команда, не автоматически при старте.

## 6. Сравнение с PDF и БД

### 6.1. Источники истины

1. **PDF page_text** — существующий слой DDS; это published render, но
   может быть неполным.
2. **DDS DB** — `page_text`, `documents`, native links, FTS.
3. **DWG** — структурированный источник, но не всегда то, что
   опубликовано.
4. **Manual sample** — 100 документов, ручная оценка.

PDF не является абсолютной истиной: текст может быть curve/raster,
 а DWG — model-space заметки, не попавшие в PDF.

### 6.2. Сопоставление документов

- `document_native_files` / DWG↔PDF link;
- file name/base code;
- если несколько PDF — все страницы;
- если несколько layouts — сопоставлять layout↔page по:
  - token overlap;
  - extents/page size;
  - title block text;
  - sequence order.

### 6.3. Метрики

На уровне документа:

```text
pdf_tokens
dwg_tokens
intersection
dwg_recall      = intersection / pdf_tokens
dwg_precision   = intersection / dwg_tokens
dwg_f1
dwg_only_ratio
pdf_only_ratio
duplicate_ratio
```

На уровне источника:

```text
TEXT / MTEXT / ATTRIB / TABLE / DIM / INSERT
```

На уровне страт:

```text
version, size bucket, layer, space, has_table, has_attributes
```

Корреляции:

- Pearson/Spearman: `dwg_tokens` vs `pdf_tokens`;
- Jaccard;
- bootstrap 95% CI;
- не интерпретировать корреляцию как причинность;
- отдельно считать **unique** и **occurrence**.

### 6.4. Manual validation

100 DWG/PDF пар, стратифицированно:

- 20 чистых чертежей;
- 20 таблиц/штампов;
- 20 старых версий;
- 20 больших;
- 20 проблемных.

Оценивать:

- найден ли весь видимый текст;
- нет ли дублей block/insert;
- правильно ли layout/page;
- корректны ли attributes/table cells;
- precision/recall.

## 7. Correlation report

Артефакт:

```text
reports/dwg-text-correlation-YYYYMMDD/
  summary.json
  per_document.csv
  per_source.csv
  per_version.csv
  manual-sample.csv
  failures.csv
  README.md
```

Поля per_document:

```text
doc_id, dwg_path, pdf_path, version, size,
pdf_tokens, dwg_tokens, intersection,
recall, precision, f1, dwg_only, pdf_only,
layouts, pdf_pages, tables, attributes,
decision, confidence
```

Визуализация — таблицы/CSV, не обязательный график; при желании
scatter/heatmap.

## 8. Алгоритм выбора источника

### 8.1. Принцип

Не «PDF или DWG», а **per-document/per-page**:

```text
PDF     = official published page text
DWG     = structured/entity text
MERGE   = PDF base + DWG additions with provenance
```

### 8.2. Решающие признаки

```text
pdf_quality     = pdf_chars, pdf_tokens, page_count
dwg_quality     = clean_chars, parse_status, unknown_ratio
overlap         = recall/precision/F1
layout_match    = best layout/page score
source_mix      = table/attr/text ratio
```

### 8.3. Policy

```text
if PDF text is good and DWG overlap >= 0.60:
    primary = PDF; add DWG structured-only (tables/attrs) with source=DWG
elif DWG text is good and overlap >= 0.60:
    primary = DWG; PDF used for page/context
elif PDF empty/scanned and DWG good:
    primary = DWG; flag PDF_OCR_CANDIDATE
elif both weak:
    primary = PDF; flag MANUAL_REVIEW; no auto-merge
```

Порог 0.60 — стартовый; финальный — по correlation report.
Для paper/layout текста — приоритет PDF; для attributes/table — DWG.

### 8.4. Search ranking

- PDF baseline score 1.0;
- DWG paper/layout match 0.9;
- DWG model-only 0.7 (может быть не опубликован);
- DWG raw/Unknown 0.4;
- duplicate occurrence — не поднимать score;
- source/provenance в индексе.

### 8.5. Что не делать

- не заменять PDF целиком;
- не добавлять block definition как отдельный документ;
- не индексировать один и тот же table cell дважды;
- не считать OCR основным без проверки.

## 9. FTS и search integration

```text
dwg_text_fts(content, doc_id, handle, source_type, layout, layer)
```

- FTS5 unicode61;
- отдельный индекс или unified view;
- поиск: PDF + DWG merge;
- filters: source, layout, layer, table/attr;
- snippets из clean text;
- provenance в карточке;
- incremental update by file hash.

## 10. Этапы

| Этап | Срок | Результат |
|---|---|---|
| T0 extractor contract | 2–3 дня | text units schema |
| T1 effective traversal | 1 неделя | block/insert/dim/table |
| T2 all-corpus extraction | 1 неделя | 39 981 text JSON |
| T3 correlation | 1–2 недели | metrics/manual sample |
| T4 decision algorithm | 3–5 дней | policy + report |
| T5 FTS integration | 1 неделя | search |
| T6 UAT | 1 неделя | canary |

Всего **5–7 недель** после sidecar.

## 11. Тестирование

Rust:

- block definition vs insert;
- nested/cycle;
- dimension duplicate;
- table merged cells;
- MTEXT formatting;
- CP1251.

Python:

- schema;
- provenance;
- idempotency;
- FTS;
- decision policy.

Correlation:

- paired PDF;
- layout matching;
- manual sample;
- no source mutation.

Acceptance:

```text
[ ] all 39 981 DWG text extracted
[ ] block duplicates <1%
[ ] table cells extracted
[ ] attributes extracted
[ ] parse success unchanged
[ ] correlation report
[ ] decision report
[ ] FTS search works
[ ] source SHA unchanged
```

## 12. Риски

| Риск | Мера |
|---|---|
| block/insert дубли | effective traversal + unique/occurrence |
| table cells | отдельный extractor |
| SHX/legacy | clean text + diagnostic |
| PDF incomplete | manual validation/OCR flag |
| model-only ≠ PDF | provenance/ranking |
| huge text | units/compression/FTS batch |
| false merge | thresholds + manual |

## 13. Решение

Сначала **извлечь и сравнить**, потом выбирать. Не строить FTS на
текущем 57.9M счётчике: это не text layer, а сумма entities.
Финальный выбор — per-document policy на основе correlation report.
