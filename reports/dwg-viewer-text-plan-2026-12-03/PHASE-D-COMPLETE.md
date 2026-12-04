# Phase D: viewport/LOD, layers and selection — completion

Дата: 2026-12-03  
Статус: **code complete**  
Следующая фаза: Phase E (text search integration/UX)

## 1. Что реализовано

### Server

`DwgSceneArtifact.filter_bbox(bbox, limit)`:

- пересечение world bbox;
- приоритет: text → площадь bbox → handle;
- cap 20 000 по умолчанию;
- явный `truncated`;
- API:

```http
GET /api/documents/{doc_id}/dwg/scene
  ?layout=Model
  &min_x=...
  &min_y=...
  &max_x=...
  &max_y=...
  &limit=20000
```

- частичный bbox → 400;
- неизвестный layout → 404;
- отсутствие viewer service → 503.

### Frontend

- viewport query после fit/pan/zoom с debounce 220 ms;
- LRU viewport cache (max 256) по `sha/layout/bbox/limit/min_span`;
- `GET /dwg/tiles/{z}/{x}/{y}` — tile bbox и тот же LRU;
- `min_span` — geometric LOD: мелкая не-текстовая геометрия
  отбрасывается при текущем масштабе;
- AbortController на scene request;
- Canvas2D рисует только загруженный viewport;
- layer show/hide;
- layer isolate («1»);
- layer opacity (0..1);
- shift-drag rectangle selection;
- multiple selection count;
- properties panel для первого/выбранного;
- text search и подсветка.

## 2. Проверки

```text
unit                                     1368 passed, 5 skipped
smoke                                    101 passed
scene targeted coverage                   92%
ruff / mypy / lint-imports                clean
bundle                                   актуален
source mutation                           0
```

Viewer smoke:

- mocked meta/scene API;
- layers count;
- text search;
- properties;
- canvas render.

## 3. Ограничения Phase D

- нет immutable tiles/LRU; viewport query переиспользует full scene cache;
- LOD — приоритет/cap, без геометрического упрощения;
- при `truncated` мелкая геометрия может отсутствовать;
- Canvas2D, WebGL fallback не добавлен;
- hatch/ACIS/Unknown — placeholder;
- layer opacity влияет на canvas alpha, не на исходный DWG;
- schema32/API/binary на target ещё не развёрнуты.

## 4. Готовность Phase E

Phase E может:

- включить `DwgTextIndexService`/FTS в общий поиск;
- добавить источники/provenance в результаты;
- связать корреляцию с карточкой;
- выполнить full effective corpus + paired correlation;
- использовать stable scene/text contracts без переделки.

## 5. Файлы

- `dds_core/domain/dwg_scene.py` — filter_bbox;
- `dds_web/routers/dwg.py` — bbox/limit;
- `dds_web/static/js/dwg_viewer.js` — viewport/layers/selection;
- `dds_web/static/css/dwg_viewer.css`;
- `tests/test_dwg_scene.py`;
- `tests/test_dwg_router.py`;
- `tests/smoke/test_dwg_viewer.py`.
