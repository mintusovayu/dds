# Phase E: DWG text search/FTS integration — completion

Дата: 2026-12-03  
Статус: **code complete**  
Следующая фаза: Phase F (production/UAT rollout)

## 1. Реализовано

### Unified search

`SearchEngine.search_with_count()` теперь:

- выполняет PDF-поиск как раньше;
- при пустых фильтрах и непустом запросе запрашивает
  `DwgTextSearchService`;
- добавляет DWG page hits к совпавшим документам;
- добавляет DWG-only документы;
- клонирует PDF `SearchResult` перед merge, чтобы не мутировать
  search-cache;
- при сбое DWG-поиска возвращает PDF-результаты (fail-open).

`PageHit`/API:

```text
source: pdf | dwg
layout: DWG layout
handle: DWG handle
```

UI поиска показывает `· DWG` у страницы.

### DWG FTS service

```text
DwgTextSearchService
  repository: SqliteDwgTextRepository
  document_repository: IDocumentRepository
```

- группировка по документу;
- terms через `build_snippet`;
- metadata/last_modified из documents.

### Indexing job

`tools/dwg_text_index.py`:

- читает `document_native_files` + `documents`;
- extract artifact (format2) через sidecar;
- correlation с PDF или пустым PDF baseline;
- пишет schema32/FTS через `DwgTextIndexService`;
- один сбой не останавливает batch.

```bash
python tools/dwg_text_index.py \
  --db dds_database.db \
  --rd-directory /run/media/amin/Shared/РД \
  --binary /path/dds-dwg-extract
```

## 2. Проверки

```text
unit                                     1371 passed, 5 skipped
smoke                                    101 passed
ruff / mypy / lint-imports                clean
bundle                                   актуален
source mutation                           0
```

Добавлены тесты:

- FTS grouping/provenance;
- SearchEngine merge без мутации кэша;
- фильтры/tags не тянут DWG;
- DWG-only total;
- schema32/FTS;
- viewer smoke.

## 3. Ограничения Phase E

1. **Total DWG-only** — приблизительный: PDF total authoritative,
   DWG-only текущей страницы добавляется к total.
2. **PDF-фильтры не применяются к DWG**; при наличии фильтров
   DWG merge отключается.
3. **Index job** — отдельный ручной/плановый запуск, не часть
   PDF scan pipeline.
4. **Full effective corpus** — data-run 128 GB продолжается;
   search работает на проиндексированных строках.
5. **Target** — schema32/API/env/binary ещё не развёрнуты.

## 4. Готовность Phase F

Phase F может:

- выполнить target migration31→32 с backup;
- развернуть Windows sidecar;
- включить `DDS_DWG_ENABLED=1`;
- прогнать `dwg_text_index.py` на target;
- выполнить canary/UAT поиска, viewer, DWG provenance;
- завершить full corpus data-run и correlation report.

Контракты стабильны:

```text
artifact format2 / extractor2
scene format1 / extractor2
schema32 / dwg_text_fts
PageHit.source/layout/handle
DwgTextSearchService + SearchEngine merge
```
