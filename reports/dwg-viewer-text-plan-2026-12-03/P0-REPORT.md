# P0 — корректность render-модели: отчёт

Дата: 2026-12-04  
Статус: **основные задачи P0 выполнены**, есть два осознанных ограничения.

## 1. Scene contract v3

```text
scene_format_version = 3
extractor_version     = 24
```

Новые поля entity:

```text
draw_order     u32  — порядок отрисовки
viewport_id    i16  — viewport, из которого получен paper entity
clip           polygon/rect — серверный viewport clip
visible        bool — часть render plan
```

Строгая валидация:

- unique handle;
- finite bbox/points;
- `draw_order >= 0`;
- `viewport_id >= 0`;
- `aci` 0..257;
- geometry invariants:
  - line/polyline ≥2 точек;
  - fill/wipeout ≥3;
  - circle/arc center+radius;
  - text anchor+height;
- clip ≥3 точек;
- `paper_unit_mm` finite > 0;
- v3 extractor должен совпадать; v1/v2 мигрируют.

## 2. Server-side per-viewport clip

В Rust `PaperViewport::transform_entity`:

- `clip_segment` — Liang–Barsky;
- `clip_polyline` — сегменты по viewport rect;
- `clip_loop` — Sutherland–Hodgman для fill/wipeout loops;
- text за пределами anchor отбрасывается;
- entity получает `clip` viewport rectangle;
- `hatch_loops` синхронизируются с `fill_loops`.

Это уменьшает payload и убирает лишние объекты до JS.

## 3. Render order

JS больше не делает 4 фиксированных прохода
(fill → line → text → wipeout).

Теперь:

```js
entities.filter(_visible)
  .sort(draw_order)
  .forEach(_drawEntity)
```

Wipeout и text входят в общий порядок. Это исправляет z-order и
позволяет wipeout маскировать ровно то, что должен.

## 4. Cache key

`FileDwgSceneCache` поддерживает `variant`.

Bootstrap считает SHA-256 от:

```text
scene format
SHX font dir
SHX font map
plot style path
```

Cache path:

```text
scene-v24-<config-hash>.json
```

Смена SHX/plot config больше не переиспользует старую сцену.

## 5. Проверки

```text
unit              1391 passed, 5 skipped
smoke             107 passed
Rust               8 passed
ruff / mypy / lint clean
cargo fmt          clean
bundle             актуален
app                127.0.0.1:8140  ready
layout audit       10 docs / 42 layouts / 0 failures
release            dds-1.2.3.zip, verify ok
```

Новые тесты:

- `test_scene_v3_render_fields_roundtrip`;
- `test_scene_v3_rejects_bad_render_contract`;
- `test_scene_cache_variant_isolated`;
- `viewport_clip_clips_segments_and_polygons` (Rust);
- `test_dwg_draw_order_keeps_z_order` (Playwright, blue top over red).

## 6. Ограничения P0

1. **Server clip — rectangle viewport**, не произвольный polygon
   boundary. Custom `clip_boundary_handle` пока обрабатывается как
   polygon только в page/global clip, не для line clipping.
2. **Schema-first не завершён:** strict runtime validation есть,
   единый JSON Schema/TS-генератор ещё не внедрён.
3. Cache config hash не хеширует **содержимое** font/CTB files,
   только пути/конфиг.
4. `visible` для proxy/table пока всегда true; layer state
   применяется в основном для generic entities.
5. `draw_order` — порядок извлечения; для block/paper copies
   он следует за порядком обхода, а не полным CAD display list.

## 7. Следующий шаг

- P0.1: polygon clip boundary;
- P0.2: schema generation (Rust → JSON Schema → Python/TS);
- P0.3: content hash fonts/CTB;
- P1: декомпозиция Rust/JS, typed ports.

Release artifact: `dist/dds-1.2.3.zip`.
