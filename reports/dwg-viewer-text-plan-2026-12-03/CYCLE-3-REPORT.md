# DWG viewer: цикл 3

Дата: 2026-12-04  
Цель: каждая оценка ≥8/10, blocker/high = 0.

## 1. Изменения

### Контракты

- `fill_pattern`, `fill_gradient`, `text_layout` — frozen dataclasses;
  произвольные `dict[str, object]` удалены.
- Codec строго проверяет их поля, unknown keys, finite-значения, colors,
  gradient positions.
- Schema дополнительно ужесточена:
  - `additionalProperties:false`;
  - kind enum;
  - `clip.minItems=3`;
  - `bbox` 6;
  - `aci` range.
- Версии/geometry kinds генерируются из Rust в Python/JS.
- JS contract проверяет layers/extents/paper_unit/plot, circle/arc/image/rect,
  finite clip и pattern lines.
- `DwgSceneService` проверяет extractor version на cache hit.

### Чистота/тесты

- 5 Node contract tests (`node --test tests/js`).
- Typed context (`IDwgSceneService`/`IPlotStyleService`).
- Cache prune (GC) API + test.
- Rust ellipse/solid/face3d, ATTRIB, hatch boundaries.
- O9: sortedEntities, sceneToken, ResizeObserver, abort.

## 2. Проверки

```text
unit              1409 passed, 0 skipped
smoke             110 passed
Rust               11 passed
Node contract      5 passed
ruff / mypy         clean (292 files)
lint-imports        5 kept, 0 broken
cargo fmt           clean
schema/contract    generated freshness OK
app                 127.0.0.1:8161  ready
layout audit        10 docs / 42 layouts / 0 failures
```

Release:

```text
dist/dds-1.2.26.zip
sha256 f244caabc52be7a4d6f0d0d5d8e669a1c9fe9708264a667bdf71eb35eaa7562f
manifest cd8b9cdcb9b7b9c95b2ea83497d67025f349f58c2a9361ba2bfc84d8c81b2e9b
```

## 3. Переоценка

| Критерий | Цикл 2 | Цикл 3 |
|---|---:|---:|
| Чистота кода | 6.1 | **6.4** |
| Строгость контрактов | 7.5 | **7.9** |
| Архитектура | 6.7 | **6.8** |
| Алгоритмы | 6.8 | **6.9** |
| Полнота | 5.1 | **5.3** |
| Тесты | 6.8 | **7.2** |
| Delivery | 6.0 | **6.2** |

**8/10 не достигнут.**

## 4. Остаток

- no commit; CI not actually run.
- concave/multi-subpath clip.
- Path2D/OffscreenCanvas/LOD.
- XREF/underlay/raster, MLINE/MLDR.
- JS/Rust decomposition.
- full CTB/STB/table styles.
- merge LRU.
- real ATTRIB corpus.

## 5. Следующий цикл

1. commit/CI (explicit permission).
2. concave clip + subpaths.
3. Path2D/LOD.
4. XREF/underlay diagnostics + raster.
5. JS/Rust decomposition.
6. audit again.
