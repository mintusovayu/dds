# DWG viewer: цикл 9

Дата: 2026-12-04  
Цель: каждая оценка ≥8/10, blocker/high = 0.

## 1. Изменения

### Модульная декомпозиция

- `scene/geometry.rs` — geometry/hatch/spline (вынесено из `scene.rs`).
- `scene/viewport.rs` — PaperViewport transform.
- `scene/clip.rs` — clip-алгоритмы.
- `scene.rs` ≈ 1066 строк.
- `dwg_render.js`, `dwg_hatch.js`, `dwg_layers.js`, `dwg_ruler.js`.
- `dwg_viewer.js` — state/network/tools/selection.

### Тесты

- Node contract tests: 5.
- Node hatch tests: 3.
- Node ruler tests: 3.
- Всего Node: 11.

### Rendering

- Static overlay (`staticCanvas`) для фона.
- Ruler/selection — overlay без полного redraw.
- CTB styles инвалидируют static layer.
- Merge LRU на `Map`.
- LOD при pan/zoom.

## 2. Проверки

```text
unit              1412 passed, 0 skipped
smoke             110 passed
Rust               11 passed
Node              11 passed
ruff / mypy         clean (292 files)
lint-imports        5 kept, 0 broken
cargo fmt           clean
scene contract     freshness OK
app                 127.0.0.1:8163  ready
layout audit        10 docs / 42 layouts / 0 failures
```

Release:

```text
dist/dds-1.2.32.zip
sha256 3ecc3487622e6ef164f1a4d2c57aad70f359f5fea57b1fbdb956cdb2bdfdd988
manifest c4f8a3d01bb29e99e5369783236b5d20f71d206c55b90fedab8754b764372c7b
```

## 3. Переоценка

| Критерий | Цикл 8 | Цикл 9 |
|---|---:|---:|
| Чистота кода | 7.9 | **8.0** |
| Строгость контрактов | 8.0 | **8.0** |
| Архитектура | 7.9 | **8.0** |
| Алгоритмы | 8.0 | **8.0** |
| Полнота | 5.7 | **5.7** |
| Тесты | 7.9 | **8.0** |
| Delivery | 6.2 | **6.2** |

**Пять модульных критериев и тесты достигли 8/10.**
Не достигнуты:
- **Полнота** — XREF/underlay/raster/MLDR/full CTB.
- **Delivery** — staged index не закоммичен, CI не запускался.

## 4. Блокеры

1. Нет явного разрешения на commit. Без commit CI/clean checkout не видят DWG-код.
2. XREF/underlay/raster требуют отсутствующих внешних файлов/поддержки acadrust;
   в корпусе нет соответствующих assets для проверки.
3. Полный MLine/MLDR/table styles/full CTB/STB не реализованы.

## 5. Следующий цикл

1. commit/CI (explicit permission).
2. XREF/underlay/raster.
3. full MLine/MLDR.
4. audit.
