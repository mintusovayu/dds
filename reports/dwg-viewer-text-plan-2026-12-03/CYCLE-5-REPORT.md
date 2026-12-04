# DWG viewer: цикл 5

Дата: 2026-12-04  
Цель: каждая оценка ≥8/10, blocker/high = 0.

## 1. Изменения

### Декомпозиция frontend

- `dwg_render.js` — отдельный Canvas renderer:
  - text layout/rotation/width;
  - line/polyline/circle/arc/rect/image;
  - fill/gradient/wipeout;
  - drawEntity clip/viewport clip.
- `dwg_hatch.js` — pattern/stipple renderer.
- `dwg_viewer.js` остался state/UI/network/selection/ruler.
- Viewer wrapper передаёт renderer'у state и helpers (`_screen`, `_displayColor`,
  `_entityAci`, `_viewportClip`).

### Алгоритмы

- `scene/clip.rs` — clip algorithms отдельно от scene.
- `clip_polyline_polygon` → несколько path'ов.
- Concave U-shape тест: два независимых интервала.
- Closed polyline закрывается только если path реально замкнут.
- Один entity → несколько paper sub-entity без schema change.
- LOD при pan/zoom: текст/hatch скрываются на 180 мс.

### Контракты/тесты

- 5 Node contract tests.
- Typed fill/gradient/text layout.
- Schema generated strict.
- Cache version/prune.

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
dist/dds-1.2.28.zip
sha256 348105a8b7dc56a71e994a3bcf91ece8f6e85bfa41086b0e853ba888972d47cf
manifest 6c499e12e2de68d90c36b381a054681b427ca866812eb4a27b0ed1b7486d70a6
```

## 3. Переоценка

| Критерий | Цикл 4 | Цикл 5 |
|---|---:|---:|
| Чистота кода | 6.8 | **7.3** |
| Строгость контрактов | 8.0 | **8.0** |
| Архитектура | 7.1 | **7.5** |
| Алгоритмы | 7.5 | **7.8** |
| Полнота | 5.5 | **5.5** |
| Тесты | 7.6 | **7.8** |
| Delivery | 6.2 | **6.2** |

**8/10 по всем критериям не достигнут.**

## 4. Остаток

- commit → CI.
- Path2D/static overlay; deeper LOD.
- XREF/underlay/raster, MLINE/MLDR.
- merge LRU.
- further viewer/UI decomposition.
- full CTB/STB/table styles.
- real ATTRIB corpus.

## 5. Следующий цикл

1. Commit/CI (explicit permission).
2. Path2D/static overlay.
3. XREF/underlay diagnostics + raster.
4. merge LRU.
5. audit.
