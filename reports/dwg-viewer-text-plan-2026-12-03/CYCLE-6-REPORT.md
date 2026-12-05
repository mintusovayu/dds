# DWG viewer: цикл 6

Дата: 2026-12-04  
Цель: каждая оценка ≥8/10, blocker/high = 0.

## 1. Изменения

### Архитектура/чистота

- `PaperViewport` вынесен в `scene/viewport.rs`.
- `scene/clip.rs` — clip; `dwg_render.js` — Canvas renderer;
  `dwg_hatch.js` — hatch; `dwg_viewer.js` — state/UI/network.
- Merge LRU: `Map`-порядок, а не `slice(-250000)`.
- Eviction удаляет least-recently-touched entity.

### Полнота

- MLINE: centerline из vertices (частичная поддержка).
- `unsupported_entities` в stats.
- UI показывает число неподдержанных entity в tool hint.

### Алгоритмы

- Concave subpath clipping.
- Closed path correctness.
- LOD при pan/zoom.
- Sub-entity на каждый clip path.

### Тесты/контракты

- Node contract tests.
- Typed contracts/generated schema.
- Cache prune и version check.
- 1411 unit, 110 smoke, 11 Rust, 5 Node.

## 2. Проверки

```text
unit              1411 passed, 0 skipped
smoke             110 passed
Rust               11 passed
Node contract      5 passed
ruff / mypy         clean (292 files)
lint-imports        5 kept, 0 broken
cargo fmt           clean
scene contract     freshness OK
app                 127.0.0.1:8163  ready
layout audit        10 docs / 42 layouts / 0 failures
```

Release:

```text
dist/dds-1.2.29.zip
sha256 8d19507cb531889ff3ad870aa34c8fe22577c33c929755871cd6b89660efbce2
manifest 771c5af40bdb5c79d0a110868456693fc530add1734de138fed81c0bd7ce3fc0
```

## 3. Переоценка

| Критерий | Цикл 5 | Цикл 6 |
|---|---:|---:|
| Чистота кода | 7.3 | **7.6** |
| Строгость контрактов | 8.0 | **8.0** |
| Архитектура | 7.5 | **7.8** |
| Алгоритмы | 7.8 | **7.9** |
| Полнота | 5.5 | **5.7** |
| Тесты | 7.8 | **7.9** |
| Delivery | 6.2 | **6.2** |

**8/10 по всем критериям не достигнут.**

## 4. Остаток

- commit staged index → CI.
- Path2D/static overlay.
- XREF/underlay/raster, MLINE full parallel lines, MLDR.
- Full CTB/STB/table styles.
- further UI decomposition.
- real ATTRIB corpus.

## 5. Следующий цикл

1. commit/CI (explicit permission).
2. Path2D/static overlay.
3. XREF/underlay/raster diagnostics/support.
4. full MLine elements.
5. audit.
