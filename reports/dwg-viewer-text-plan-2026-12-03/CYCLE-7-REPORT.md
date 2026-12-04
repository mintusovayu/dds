# DWG viewer: цикл 7

Дата: 2026-12-04  
Цель: каждая оценка ≥8/10, blocker/high = 0.

## 1. Изменения

### Static overlay

- Введён второй canvas (`staticCanvas`) для фоновой сцены.
- Static key: viewport, sceneRevision, layerRevision, paper/interacting.
- Выделение и линейка рисуются поверх blit без полного redraw.
- Plot styles загружаются асинхронно и инвалидируют static layer.
- Layer visibility/opacity и scene merge инвалидируют static layer.

### Merge LRU

- `entityMap` переведён на `Map`.
- При merge существующий ключ перемещается в конец.
- Eviction удаляет least-recently-touched, а не oldest slice.

### Архитектура

- `scene/viewport.rs` — PaperViewport transform.
- `scene/clip.rs` — clip.
- `dwg_render.js` — renderer.
- `dwg_hatch.js` — hatch.
- `dwg_viewer.js` — state/UI/network.
- MLINE centerline + `unsupported_entities` stats + UI hint.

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
dist/dds-1.2.30.zip
sha256 dca8d1dfe8fe02e64976a53745c813293ed6653376996f53301168db937cfe03
manifest 0b0ee8a42eede7219387a38311a1982560e4f4884597f472dbcbe3a4fcf81136
```

## 3. Переоценка

| Критерий | Цикл 6 | Цикл 7 |
|---|---:|---:|
| Чистота кода | 7.6 | **7.8** |
| Строгость контрактов | 8.0 | **8.0** |
| Архитектура | 7.8 | **7.9** |
| Алгоритмы | 7.9 | **8.0** |
| Полнота | 5.7 | **5.7** |
| Тесты | 7.9 | **7.9** |
| Delivery | 6.2 | **6.2** |

**Алгоритмы достигли 8/10.** Полнота/Delivery/чистота/архитектура — нет.

## 4. Остаток

- commit staged index → CI;
- XREF/underlay/raster, full MLine, MLDR;
- full CTB/STB/table styles;
- further UI decomposition;
- real ATTRIB corpus.

## 5. Следующий цикл

1. commit/CI (explicit permission).
2. XREF/underlay/raster.
3. full MLine/MLDR.
4. UI decomposition.
5. audit.
