# DWG viewer: цикл 4

Дата: 2026-12-04  
Цель: каждая оценка ≥8/10, blocker/high = 0.

## 1. Изменения

### Алгоритмы

- Clip вынесен в `scene/clip.rs`.
- `clip_polyline_polygon` теперь возвращает несколько независимых path'ов.
- Concave clip: U-shape тест — 2 корректных интервала.
- Closed polyline сохраняет замыкающий сегмент и закрытость только если path реально замкнут.
- В transform_entity один исходный entity может дать несколько paper-entity
  (`:clip1`, `:clip2`), без изменения scene schema.
- Hatch renderer вынесен в `dwg_hatch.js`; viewer уменьшился.
- LOD при pan/zoom: текст/hatch временно скрываются на 180 мс.

### Контракты/типы

- Schema генерация + `additionalProperties:false`/enum/minItems.
- Typed `fill_pattern`/`fill_gradient`/`text_layout`.
- JS runtime contract: layers/extents/paper/plot/circle/arc/image/clip/pattern.
- 5 Node contract tests.
- Cache extractor-version check; cache prune GC.

### Полнота

- ELLIPSE/SOLID/FACE3D/ATTRIB.
- HATCH Ellipse/Spline/bulge boundaries.
- SHX hardening.

## 2. Проверки

```text
unit              1410 passed, 0 skipped
smoke             110 passed
Rust               11 passed
Node contract      5 passed
ruff / mypy         clean (292 files)
lint-imports        5 kept, 0 broken
cargo fmt           clean
scene contract     freshness OK
app                 127.0.0.1:8162  ready
layout audit        10 docs / 42 layouts / 0 failures
```

Release:

```text
dist/dds-1.2.27.zip
sha256 4e1d81490f4d55899b517e59c698ce3eaf0fd98fbbaa1ac99922755dbebfaa5b
manifest 53c8f09e476eb5fccd3d50b71f18bdf4eb225c462e9569fdb84086d665243e47
```

## 3. Переоценка

| Критерий | Цикл 3 | Цикл 4 |
|---|---:|---:|
| Чистота кода | 6.4 | **6.8** |
| Строгость контрактов | 7.9 | **8.0** |
| Архитектура | 6.8 | **7.1** |
| Алгоритмы | 6.9 | **7.5** |
| Полнота | 5.3 | **5.5** |
| Тесты | 7.2 | **7.6** |
| Delivery | 6.2 | **6.2** |

Строгость контрактов достигла **8/10**. Остальные критерии — нет.

## 4. Остаток

- commit staged index → CI (Delivery).
- Path2D/OffscreenCanvas/LOD beyond simple LOD.
- XREF/underlay/raster, MLINE/MLDR (Completeness).
- JS/Rust further decomposition (Clean/Architecture).
- merge LRU, table styles/full CTB.

## 5. Следующий цикл

1. Commit/CI (explicit permission).
2. Path2D/static overlay + merge LRU.
3. XREF/underlay diagnostics/raster.
4. Further JS/Rust decomposition.
5. audit.
