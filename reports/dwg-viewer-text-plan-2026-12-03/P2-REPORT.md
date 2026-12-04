# P2 — производительность и wire: отчёт

Дата: 2026-12-04  
Статус: **ядро P2 выполнено**, binary/columnar wire — осознанно отложен.

## 1. Spatial index + tiles

Добавлен `DwgSceneSpatialIndex`:

- uniform grid по bbox;
- `query(bbox, layout)` — candidate pruning;
- используется в `DwgSceneService.query` для bbox/tile запросов;
- LRU 8 индексов по `(sha, layout)`.

Метрики:

```text
spatial_index_builds
spatial_candidates
```

Tiles уже используют общий `query`, поэтому получают индексирование.

## 2. Byte-bounded cache

`DwgSceneViewportCache`:

- `max_entries` (256);
- `max_bytes` (64 MB);
- оценка веса artifact;
- вытеснение по entries и bytes.

## 3. Metrics

`DwgSceneMetrics`:

```text
extract_cache_hits / misses
query_cache_hits / misses
enriched_scenes
enrich_seconds
spatial_index_builds
spatial_candidates
entities_returned
```

Endpoint:

```text
GET /api/dwg/metrics
```

## 4. Hard cap

Rust `extract_scene_file` теперь ограничивает **итоговое** число
entities после model→paper копирования:

```text
stats.truncated_entities
```

## 5. Incremental Canvas / culling

- `_draw` теперь batched через `requestAnimationFrame`;
- `STATE.drawScheduled` защищает от повторных кадров;
- `_drawNow` culls entities по world bbox видимой области;
- draw order сохраняется;
- gzip уже включён `SelectiveGZipMiddleware`.

Binary/columnar wire (MessagePack/CBOR/quantized arrays) не внедрён:
текущий JSON+gzip работает; это следующий инкремент.

## 6. Проверки

```text
unit              1395 passed, 5 skipped
smoke             107 passed
Rust               8 passed
ruff / mypy / lint clean
cargo fmt          clean
bundle             актуален
app                127.0.0.1:8143  ready
layout audit       10 docs / 42 layouts / 0 failures
```

Release:

```text
dist/dds-1.2.6.zip
sha256 2185c635756936533148c486d1a3e4269d330e70ff51c08d9339c235f3c6123b
manifest cdb445ce773b761838672e8cba0371b7c9cb028a0c5d2f0afbf49ed8cae81cb3
verify ok
```

## 7. Ограничения P2

- Spatial index — uniform grid, не полноценный R-tree; для текущих
  bbox/tile запросов эквивалентен по цели.
- Нет binary/columnar wire; gzip только сжимает JSON.
- Нет dirty rectangles/offscreen static layer; есть rAF batching и culling.
- Corpus delta/target UAT — внешние блокеры.

## 8. Следующий шаг

P3 — CAD completeness: XREF/underlay/raster, dimension/leader
geometry, table styles, full CTB, wipeout inverted clip, plot DPI.
