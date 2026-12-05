# Phase B: effective DWG text + correlation + FTS — completion

Дата: 2026-12-03  
Статус: **code complete; full-corpus effective run operational**  
Следующая фаза: Phase C (viewer)

## 1. Реализовано

### Effective extraction (format 2)

Rust sidecar `tools/dwg_extract` теперь:

- не выводит block definitions как самостоятельный текст;
- разворачивает INSERT с transform, nested path и attributes;
- ATTDEF не считает текстом, ATTRIB — считает;
- извлекает DIMENSION text/measurement;
- извлекает TABLE cells/contents;
- отдаёт `space`, `layout`, `block_path`, `parent_handle`, `bbox`;
- определяет реальные имена layouts (`Лист0`, `Layout1`, ...);
- сохраняет source SHA и read-only инвариант;
- лимиты `max_file_bytes`, `max_entities`, timeout.

Контракт: `format_version=2`, `extractor_version=2`.
Старые cache v1 автоматически не используются.

### Correlation

`dds_core/domain/dwg_text.py`:

- token normalization (Unicode NFKC, keyboard-layout, tags/numbers);
- recall/precision/F1;
- unique/total units;
- source counts;
- layout → best PDF page;
- `DwgTextDecision`:
  - `PDF_PRIMARY`, `DWG_PRIMARY`, `MERGE`,
  - `PDF_ONLY`, `MANUAL_REVIEW`, `PDF_OCR_CANDIDATE`;
- confidence/reason.

`DwgTextCorrelationService`:

- PDF file source;
- stored `page_text` source (DB).

### Schema 32 / FTS

Schema31 → **32**:

```text
dwg_text_documents
dwg_text_units
dwg_text_fts (FTS5 unicode61)
```

`SqliteDwgTextRepository`:

- replace per document;
- FTS rowid = unit id;
- BM25/snippet search;
- metrics/decision/confidence.

`DwgTextIndexService`:

- validates doc_id + artifact/correlation path;
- delegates to repository.

## 2. Sample validation

10 paired real DWG/PDF:

```text
pairs                 10
errors                 0
effective units        9 613
recall mean            95.73%
recall min             80.72%
precision mean         94.49%
decisions              MERGE 10
```

Отчёт: [correlation-sample/README.md](correlation-sample/README.md)

Attribute-rich sample:

```text
1800-0000-250-SDD-002-0_NATIVE.DWG
effective units         77
ATTRIB                  26
TEXT                    13
MTEXT                   38
block_path              title block/logo
```

## 3. Проверки

```text
cargo test (dwg_extract)                  5 passed
Phase B Python tests                     78 passed
full unit                                1347 passed, 5 skipped
smoke                                    100 passed
targeted coverage                        94%
ruff                                     clean
mypy                                     clean
lint-imports                             5 contracts kept
```

Проверяется:

- effective block/insert traversal;
- ATTDEF не попадает в text units;
- ATTRIB/layout/block_path/bbox;
- PDF и DB page_text correlation;
- FTS search/snippet/idempotent replace;
- schema31→32 migration;
- source SHA unchanged;
- cache v2 invalidation.

## 4. Полный корпус

Phase A: все **39 981 DWG / 127.96 GB** прошли flat extraction
(99.945% parse).

Phase B effective run — отдельная длительная операция на 128 GB.
Полный effective прогон запускается тем же runner:

```bash
.venv/bin/python tools/dwg_stream_corpus.py \
  --manifest .dwg-research/all-dwg-manifest.json \
  --probe .dwg-research/target/release/dds-dwg-extract \
  --out .dwg-research/all-corpus-v2b --workers 1
```

На момент сдачи кода прогон **не завершён** (SMB throughput ~10 MB/s,
128 GB ≈ 3.5 ч). Это не скрывается: sample/paired validation выполнена,
полный data-run остаётся эксплуатационным прогоном, а не unit-гейтом.

## 5. Готовность Phase C

Phase C может использовать:

- `DwgArtifact format2`;
- layout/space/block_path/bbox;
- `DwgTextIndexService` / schema32 / FTS;
- cache/limits/source SHA;
- correlation decision для карточки/поиска.

Остаётся для Phase C:

- viewer scene/tiles;
- HTTP endpoints;
- UI layers/properties/search;
- FTS integration в общий поиск;
- full effective corpus completion + paired correlation всех PDF.

## 6. Ограничения

- table cell bbox — на уровне table, не отдельной ячейки;
- MINSERT/cycle/Unknown ограничены;
- SHX/fonts не рендерятся;
- PDF OCR не автоматизирован;
- Windows sidecar binary не собран в этой сессии;
- source decision откалиброван на 10 парах, не на всём paired corpus;
- schema32 на target ещё не применена.
