# DWG viewer: цикл 8

Дата: 2026-12-04  
Цель: каждая оценка ≥8/10, blocker/high = 0.

## 1. Изменения

### Модульная декомпозиция

- `scene/geometry.rs` — geometry/hatch/spline (794 строки).
- `scene/viewport.rs` — PaperViewport transform.
- `scene/clip.rs` — clip-алгоритмы.
- `dwg_render.js` — Canvas renderer.
- `dwg_hatch.js` — hatch/stipple.
- `dwg_layers.js` — layer panel.
- `dwg_viewer.js` — state/network/tools/selection.
- `scene.rs` уменьшен до ~1066 строк.

### Static overlay

- `staticCanvas` с ключом viewport/sceneRevision/layerRevision.
- Selection/ruler рисуются без полного redraw.
- CTB plot styles инвалидируют static layer.

### Merge LRU/полнота

- `Map`-merge с least-recently-touched eviction.
- MLINE centerline.
- `unsupported_entities` stats/UI hint.

## 2. Проверки

```text
unit              1412 passed, 0 skipped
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
dist/dds-1.2.31.zip
sha256 7f31d99f2382dee218252d14cb0ee4890404423be6d96700437eee9661eccc0a
manifest 6eeee2b239bba75300137a5fc9c514b86132e81d00f5e367ed5ff18f4c190dbe
```

## 3. Переоценка

| Критерий | Цикл 7 | Цикл 8 |
|---|---:|---:|
| Чистота кода | 7.8 | **7.9** |
| Строгость контрактов | 8.0 | **8.0** |
| Архитектура | 7.9 | **7.9** |
| Алгоритмы | 8.0 | **8.0** |
| Полнота | 5.7 | **5.7** |
| Тесты | 7.9 | **7.9** |
| Delivery | 6.2 | **6.2** |

**8/10 по всем критериям не достигнут.**

## 4. Остаток

- commit staged index → CI.
- XREF/underlay/raster, full MLine, MLDR.
- Full CTB/STB/table styles.
- Further UI decomposition.
- real ATTRIB corpus.

## 5. Следующий цикл

1. commit/CI (explicit permission).
2. XREF/underlay/raster.
3. full MLine/MLDR.
4. UI decomposition.
5. audit.
