# DWG viewer: цикл 1 итеративного улучшения

Дата: 2026-12-04  
Исходный аудит: [ARCHITECTURE-AUDIT-2026-12-04.md](ARCHITECTURE-AUDIT-2026-12-04.md)  
P0: [P0-DELIVERY-REPORT.md](P0-DELIVERY-REPORT.md)  
Цель: каждая из пяти независимых оценок ≥ 8/10, blocker/high = 0.

---

## 1. Что сделано в цикле 1

### O2 — сохранение контрактных полей

- `for_layout()` сохраняет `DwgSceneLayer.aci`, `plot_dpi`, `paper_unit_mm`, `drawing_units`, `stats`.
- `filter_bbox()` больше не подменяет `extents` bbox'ом запроса; сохраняет исходные `stats`, добавляет `returned`/`truncated`.
- `/meta` отдаёт `aci`, `paper_unit_mm`, `drawing_units`, `plot_dpi`.

### O3 — tile bbox

- `/tiles` использует `scene.for_layout(layout).tile_bbox(...)`.
- Тест `test_tile_bbox_uses_layout_extents`.

### O4 — Rust fail-soft

- `sanitize_entity` проверяет finite/empty геометрию, bbox, clip, loops, pattern.
- Невалидные entity удаляются, а не роняют сцену.
- `invalid_entities` в stats; counts/extents после фильтрации.
- Rust tests: 11.

### O5 — hatch boundaries

- `BoundaryEdge::EllipticArc` сэмплируется.
- `BoundaryEdge::Spline` сэмплируется через de Boor/fit points.
- Polyline bulges аппроксимируются дугой.
- Добавлен тест `hatch_polyline_bulge_is_sampled`.

### O6 — clip/cull

- `clip_polyline_polygon` учитывает закрывающий сегмент (`closed`).
- `contains()` проверяет все 4 угла bbox после twist, а не только min/max.
- Ограничение: concave/multi-interval clip остаётся в P1.

### O7 — in-memory artifact cache

- `DwgSceneService` LRU на 8 artifact'ов по SHA.
- Cache hit больше не читает/парсит scene JSON.
- Метрики `artifact_memory_hits/misses`.

### O8 — bounded spatial grid

- Лимит `_MAX_QUERY_CELLS=4096`, `_MAX_ENTITY_CELLS=256`.
- Патологические extents/bbox → fallback на линейный список.
- Неиндексируемые entity попадают в `_unbucketed`.

### O9/O10 — frontend hot path/race

- Панель `sortedEntities`: сортировка один раз при layout/merge, не каждый кадр.
- `ResizeObserver` вместо одноразового `resize`.
- `Object.create(null)` для layers/entityMap/layerAci.
- `sceneToken`: старый ответ layout/merge не может домешаться в новую сцену.
- `sceneController` абортится при смене layout; AbortError не показывается.
- Начальный layout с `truncated=false` не делает лишний bbox-запрос.
- Ограничение: Path2D/OffscreenCanvas/LOD ещё нет.

### O11 — timeout

- `DwgSceneService.timeout_seconds` из `DwgLimits`.
- Роутер ждёт `timeout + 5`, а не фиксированные 180 c.
- HTTPException не заворачивается в 500.

### O14 — SHX hardening

- Запрет path traversal/абсолютных имён.
- Лимит 32 MB на файл шрифта.
- Depth-limit 16 для recursion code 7.
- Ограничение кэша шрифтов 64.
- Тест traversal.

### O17 — ещё CAD-примитивы

- ELLIPSE — sampled polyline.
- SOLID — fill.
- FACE3D — closed polyline.
- ATTR/XREF/underlay/MLINE ещё нет.

---

## 2. Проверки

```text
unit              1404 passed, 0 skipped
smoke             110 passed
Rust               11 passed
ruff / mypy         clean (290 files)
lint-imports        5 kept, 0 broken
cargo fmt           clean
schema              freshness OK
app                 127.0.0.1:8156  ready
layout audit        10 docs / 42 layouts / 0 failures
```

Release:

```text
dist/dds-1.2.21.zip
sha256 d65102eafc6577d543cc7bb4e2eee36525f0fb077468fe61af42160f004b963f
manifest 3b3b2e124f5b5c57cc8d746120543a06707ecd13512a0810a324ff31ab795609
```

---

## 3. Переоценка критериев

Это **промежуточная оценка после цикла 1**, не финальная.

| Критерий | Было | Стало | Почему |
|---|---:|---:|---|
| Чистота кода | 5.5 | **5.8** | Добавлены helper'ы hatch/clip, но `scene.rs` вырос; JS всё ещё IIFE |
| Строгость контрактов | 4.0 | **5.6** | O2/O3/O4 закрыли тихую потерю полей и finite-риск; schema/codegen/Protocol ещё нет |
| Качество архитектуры | 6.0 | **6.4** | Memory cache, layout token, bounded grid; дубли стеков и JS-монолит остаются |
| Алгоритмы | 5.0 | **6.3** | Ellipse/Spline/bulge boundaries, closed clip, bounded grid; concave/multi-interval clip не закрыт |
| Полнота | 3.5 | **4.4** | Ellipse/Solid/Face3D; XREF/underlay/raster pixels/ATTRIB/MLINE/MLDR отсутствуют |
| Тесты/quality gates | 4.5 | **6.0** | 1404/110/11, 0 skip, CI cargo/schema добавлен; нет JS unit, CI не запущен без commit |
| Delivery | 2.0 | **5.8** | 92 файла staged, CI workflow; commit не сделан |

**Целевой порог 8/10 пока не достигнут.**

---

## 4. Что осталось до критериев ≥8

### Contracts

1. **O12**: единый source of truth schema → Python/JS constants; `additionalProperties:false`; enum/minItems; payload validation.
2. Убрать Protocol mismatch `IDwgSceneService` vs `DwgSceneService`.
3. Убрать `Any`/`dict[str, object]` для `fill_pattern`, `fill_gradient`, `text_layout`.
4. Строгая проверка `extents/layers/layouts/stats` и bool/int.
5. Cache version check на cache-hit.

### Algorithms

1. **O6**: concave/multi-interval clip, subpaths; viewport freeze.
2. **O5**: pattern scale/angle semantics + тесты на реальных HATCH.
3. Adaptive NURBS sampling.
4. Per-viewport layer overrides.

### Architecture/clean code

1. Split `dwg_viewer.js` на модули (renderer/contract/UI).
2. `SceneEntityBuilder`, убрать 28 литералов.
3. Один extraction stack вместо двух.
4. ADR/architecture-rules обновить.

### Frontend performance

1. Path2D/OffscreenCanvas/static overlay.
2. LOD при pan/zoom.
3. Map/LRU merge вместо `slice(-250000)`.
4. Hit-test по геометрии, не только bbox.

### Completeness

1. ATTRIB в scene.
2. XREF/underlay/raster pixels.
3. MLINE/MULTILEADER/ATTRIB.
4. Table styles/full CTB/STB.

### Delivery

1. **Commit staged index** — без него CI не видит DWG.
2. CI run; cargo/schema job.
3. JS unit tests.

---

## 5. План цикла 2

Приоритет:

1. **Commit / CI**: зафиксировать staged index, прогнать workflow (требует явного разрешения на commit).
2. **O12**: schema/codegen, strict codec, Protocol alignment.
3. **O6**: clip subpaths/concave, тесты.
4. **O5**: паттерн scale/angle, реальные hatch-тесты.
5. **O9**: Path2D/OffscreenCanvas/LOD.
6. **O10**: merge LRU/Map.
7. **O17**: ATTRIB/XREF/underlay.
8. Повторный аудит и переоценка.

Цель остаётся активной; цикл 1 завершён, цикл 2 — следующий.
