# DWG viewer: цикл 2 итеративного улучшения

Дата: 2026-12-04  
Цель: каждая из пяти оценок ≥8/10, blocker/high = 0.

---

## 1. Что сделано

### O12 — schema-first и строгие контракты

- Rust `--schema` теперь отдаёт метаданные:
  - `x-dds-scene-format-version`;
  - `x-dds-extractor-version`;
  - `x-dds-geometry-kinds`.
- `SCENE_EXTRACTOR_VERSION` — одна константа Rust.
- `tools/generate_scene_contract.py` генерирует из schema:
  - `schemas/dwg_scene.schema.json`;
  - `dds_core/domain/dwg_scene_contract_generated.py`;
  - `dds_web/static/js/dwg_scene_contract.generated.js`.
- Схема ужесточена:
  - `additionalProperties: false` на root и definitions;
  - `SceneGeometry.kind` — enum;
  - `SceneClip.points.minItems=3`;
  - `SceneEntity.bbox` ровно 6;
  - `SceneLayer.aci` 0..257.
- `tools/check_scene_schema.py` проверяет **сгенерированные** артефакты, а не только raw diff.
- CI проверяет `generate_scene_contract.py --check`.

### Строгий codec/domain

- v3 отклоняет unknown fields (root/layer/layout/entity/geometry).
- v3 требует `draw_order`, `visible`, `block_path`, `geometry`, `space`, `layout`.
- bool больше не принимается как int для версии/счётчиков.
- `extents` — 6 finite; `stats` — mapping str→int.
- v1/v2 сохраняют мягкую миграцию.
- `fill_pattern`, `fill_gradient`, `text_layout` стали типизированными
  frozen dataclasses; произвольные `dict[str, object]` удалены.
- JS-контракт дополнительно проверяет layers/extents/paper_unit_mm/plot_dpi,
  circle/arc/image/rect, clip finite и pattern lines.
- Domain проверяет:
  - уникальность/непустоту layout/layer;
  - layout.kind;
  - `entity.layer ∈ layers`;
  - `space ∈ {model, paper}`;
  - `closed` boolean;
  - `wipeout_inverted`/`image`/`rect` инварианты.

### O5 — hatch boundaries

- EllipticArc edges;
- SplineEdge через de Boor;
- polyline bulges;
- тест `hatch_polyline_bulge_is_sampled`.

### O6 — clip/cull

- closed polyline segment;
- cull по 4 углам bbox;
- ограничение: concave/multi-interval clip ещё не закрыт.

### Производительность

- O7: in-memory artifact LRU;
- O8: bounded grid;
- O9/O10: sortedEntities, ResizeObserver, null-prototype maps, sceneToken, abort stale layout.

### Полнота

- ELLIPSE;
- SOLID;
- FACE3D;
- ATTRIB values (без corpus-подтверждения);
- SHX hardening.

### O11/O14

- timeout из `DwgLimits`;
- SHX: path traversal, size limit, depth limit, cache limit.

---

## 2. Проверки

```text
unit              1408 passed, 0 skipped
smoke             110 passed
Rust               11 passed
ruff / mypy         clean (292 files)
lint-imports        5 kept, 0 broken
cargo fmt           clean
scene contract     generated freshness OK
app                 127.0.0.1:8160  ready
layout audit        10 docs / 42 layouts / 0 failures
```

Release:

```text
dist/dds-1.2.25.zip
sha256 7453de433fabf92866c5f774682c2a1b45e9db647c6d69caeb2eb03b2e093315
manifest 57bdbabf3b43dfecc8ec8488e1b069ce3f55948e5aca3b696a97c59e0e23f28b
verify ok
```

---

## 3. Переоценка критериев

| Критерий | Цикл 1 | Цикл 2 | Комментарий |
|---|---:|---:|---|
| Чистота кода | 5.8 | **6.1** | typed patterns и generated contract; JS/scene.rs всё ещё крупные |
| Строгость контрактов | 5.6 | **7.5** | typed fill data, strict schema/codec/domain/JS; миграции остаются |
| Архитектура | 6.4 | **6.7** | единый generated contract; дубли extraction-стека и JS-монолит |
| Алгоритмы | 6.3 | **6.8** | hatch edges/Ellipse/Solid/ATTR; concave clip/Path2D нет |
| Полнота | 4.4 | **5.1** | Ellipse/Solid/Face3D/ATTR; XREF/underlay/raster/MLINE/MLDR отсутствуют |
| Тесты | 6.0 | **6.8** | 1408/110/11, 0 skip, generated contract tests; JS unit нет |
| Delivery | 5.8 | **6.0** | 95+ staged, CI checks; commit не сделан |

**8/10 ещё не достигнут.** Следующий цикл должен закрыть contracts (JS/pattern), concave clip, frontend Path2D/LOD, ATTRIB verification и completeness.

---

## 4. Цикл 3 — план

1. **Commit staged index** (требует явного разрешения) и фактический CI run.
2. JS-контракт: layers/extents/paper_unit/plot_dpi, circle/arc/image, fill_pattern.
3. `fill_pattern`/`fill_gradient`/`text_layout` — типизированные dataclasses вместо `dict[str,object]`.
4. Concave/multi-interval clip + subpaths.
5. Path2D/OffscreenCanvas/LOD, merge-LRU.
6. Table styles/full CTB/STB и ATTRIB на реальном документе.
7. Cache GC и единый atomic JSON cache.
8. Повторный аудит.

Цель active.
