# DDS DWG Viewer: детальный план реализации

Дата: 2026-12-03  
Связанный план: [README.md](README.md), [TEXT-EXTRACTION-PLAN.md](TEXT-EXTRACTION-PLAN.md)

## 1. Цель

Встроить в DDS **read-only** просмотрщик DWG, который открывается из
карточки/поиска документа и позволяет:

- увидеть чертёж без скачивания и установки CAD;
- включить/выключить/изолировать слои;
- выбрать объект и увидеть его свойства;
- найти текст и подсветить его;
- переключить Model / Paper layouts;
- приблизить, отдалить, вписать в экран, панорамировать;
- скачать оригинал DWG.

Не входит в MVP:

- редактирование и сохранение DWG;
- размеры/штриховки как editable-объекты;
- полноценный CAD-командный интерфейс;
- 3D-навигация/ACIS-моделирование;
- OCR растровых подложек.

## 2. Пользовательские сценарии

1. Нашёл документ в поиске → «Открыть DWG» → видит лист.
2. Инженер проверяет, на каком слое оборудование → включает Layer.
3. Клик по тексту/линии → панель свойств: handle, layer, type, bbox,
   текст/атрибуты.
4. Поиск «насос» → подсветка и переход к объекту.
5. Переключение Model/Paper → сравнение пространств.
6. Большой чертёж 200 MB открывается прогрессивно.

## 3. UX

Новая вкладка документа, визуально совместимая с PDF-вкладкой:

```text
┌─────────────────────────────────────────────────────────────┐
│ Документ 1800-...  [PDF] [DWG]        Скачать DWG           │
├──────────────┬──────────────────────────────────────────────┤
│ Слои         │                                              │
│ [x] 0        │              canvas                          │
│ [x] EQUIP    │        pan / zoom / select                   │
│ [ ] TEXT     │                                              │
│ [Изолировать]│                                              │
├──────────────┴──────────────────────────────────────────────┤
│ [Model] [Paper]  [?]  Слой: EQUIP  Handle: 2A1   x=... y=...│
└─────────────────────────────────────────────────────────────┘
```

Панель свойств справа (desktop) / снизу (mobile):

```text
Тип: MTEXT
Handle: 2A1
Слой: EQUIP
Цвет: ByLayer
Линetype: Continuous
Lineweight: 0.25
Пространство: Paper / Layout1
BBox: 120.0, 40.0 — 180.0, 55.0
Текст: НАСОС ...
Атрибуты: TAG=...
```

## 4. Архитектура

```text
browser
  dwg_viewer.js (IIFE)
    ├─ canvas renderer
    ├─ camera (pan/zoom/fit)
    ├─ layer controller
    ├─ hit-test
    └─ properties UI
          │ HTTP
          ▼
FastAPI router /api/documents/{doc_id}/dwg/*
  ├─ DwgViewerService
  ├─ DwgSceneRepository (cache)
  └─ DwgExtractionService
          │
          ▼
dds-dwg-extract.exe (Rust/acadrust)
  ├─ scene.json / scene.fbs
  ├─ tiles/z/x/y.bin
  └─ handles/{handle}.json
```

### 4.1. Компоненты DDS

| Слой | Компонент |
|---|---|
| domain | `IDwgSceneRepository`, `DwgScene`, `DwgLayer`, `DwgEntity` |
| application | `DwgViewerService`, `DwgSceneCacheService` |
| infrastructure | `AcadrustSceneExtractor`, `FileDwgSceneCache` |
| web | `dds_web/routers/dwg.py`, `dds_web/schemas/dwg.py` |
| frontend | `dds_web/static/js/dwg_viewer.js`, `dds_web/static/css/dwg_viewer.css` |

Не класть парсинг в `api_executor`; использовать `scan_executor`/dedicated
DWG executor с ограничением параллелизма.

## 5. API

Все пути требуют текущую DDS-сессию и доступ к документу.

```http
GET /api/documents/{doc_id}/dwg/meta
GET /api/documents/{doc_id}/dwg/layouts
GET /api/documents/{doc_id}/dwg/scene?layout=Model
GET /api/documents/{doc_id}/dwg/tiles/{z}/{x}/{y}?layout=Model
GET /api/documents/{doc_id}/dwg/entities/{handle}
GET /api/documents/{doc_id}/dwg/search?q=...&layout=Model
GET /api/documents/{doc_id}/dwg/render.png?layout=Model&layers=...
```

### 5.1. meta

```json
{
  "doc_id": "...",
  "file_name": "...dwg",
  "version": "AC1032",
  "size_bytes": 8496146,
  "extractor_version": 1,
  "status": "OK",
  "layouts": [{"name": "Model", "kind": "model"}, {"name": "Layout1", "kind": "paper"}],
  "extents": {"min": [0, 0, 0], "max": [1000, 500, 0]},
  "units": "mm",
  "entity_count": 48712,
  "layer_count": 57,
  "text_count": 422
}
```

### 5.2. scene

MVP — JSON; large — binary FlatBuffers:

```json
{
  "format": 1,
  "layout": "Model",
  "extents": [[0, 0], [1000, 500]],
  "layers": [
    {"name": "EQUIP", "color": "#ffcc00", "visible": true,
     "lineweight": 0.25, "linetype": "Continuous", "entity_count": 120}
  ],
  "entities": [
    {
      "handle": "2A1",
      "type": "LWPOLYLINE",
      "layer": "EQUIP",
      "color": "#ffcc00",
      "bbox": [0, 0, 100, 50],
      "points": [[0,0],[100,0],[100,50],[0,50]],
      "closed": true
    },
    {
      "handle": "2A2",
      "type": "MTEXT",
      "layer": "TEXT",
      "bbox": [10, 10, 90, 30],
      "text": "НАСОС ...",
      "anchor": [10, 10],
      "height": 2.5
    }
  ]
}
```

Примитивы:

```text
line, polyline, polygon, circle, arc, ellipse, spline (flattened),
text, insert (expanded), hatch (flattened), point, image (placeholder)
```

### 5.3. tiles

```text
tile z/x/y: набор entities, чей bbox попадает в тайл
tile 0/0/0: обзор (LOD: упрощённые линии/bbox)
```

Tile size 512×512 world? Лучше:

- `z` — LOD;
- world tile grid по extents;
- для каждого z — `ceil(width / tile_world)`.
- сервер строит R-tree и режет.

### 5.4. entity properties

```json
{
  "handle": "2A2",
  "type": "MTEXT",
  "layer": "TEXT",
  "space": "paper",
  "layout": "Layout1",
  "color": "ByLayer",
  "linetype": "Continuous",
  "lineweight": 0.25,
  "bbox": [10,10,90,30],
  "text": "НАСОС ...",
  "raw_text": "{\\fGOST...;НАСОС...}",
  "attributes": {},
  "diagnostics": []
}
```

### 5.5. search

```json
{"query":"насос","matches":[{"handle":"2A2","text":"НАСОС ...","bbox":[...]}]}
```

## 6. Scene extraction

### 6.1. Entity transformation

- model space и paper space раздельно;
- INSERT: рекурсивно, с matrix 4×4; защита от циклов;
- nested block depth limit;
- dynamic block visibility — учитывать, если acadrust даёт;
- xref — placeholder + diagnostic;
- viewport clipping — упрощённо; full clipping later;
- anonymous dimension blocks не рендерить отдельно от DIMENSION;
- `Unknown` — raw bbox/placeholder, не падать.

### 6.2. Geometry flattening

| CAD | Выход |
|---|---|
| LINE | 2 точки |
| LWPOLYLINE/POLYLINE | points + closed |
| CIRCLE | center/radius или polyline |
| ARC | polyline segments |
| ELLIPSE | polyline |
| SPLINE | flatten tolerance |
| HATCH | boundary + pattern lines (MVP: fill/contour) |
| TEXT/MTEXT | text + anchor + height |
| INSERT | expanded entities |
| TABLE | rectangle + cell text |
| IMAGE/UNDERLAY | placeholder + diagnostic |

MVP flatten tolerance: 0.5 px at current zoom? Лучше world tolerance,
пересчитывать при LOD.

### 6.3. Colors/linetypes

- true color / ACI / ByLayer / ByBlock;
- layer color fallback;
- lineweight px scaling with DPR;
- dashed linetypes — Canvas setLineDash;
- hatch — pattern/opacity.

### 6.4. Cache

```text
C:\DDS\app\data\dwg-cache\<sha256>\<extractor_version>\
  meta.json
  scene-Model.json
  scene-Layout1.json
  tiles/...
  entities/...
```

- cache invalidation by `sha256 + extractor_version`;
- max cache size/LRU;
- cleanup job;
- no source mutation;
- cache write atomic (tmp + rename).

## 7. Browser renderer

### 7.1. MVP: Canvas2D

- world→screen transform;
- DPR;
- batch by color/lineweight;
- spatial culling;
- text rendering with font fallback;
- hit-test via R-tree (client index) or server handle;
- selection highlight;
- layer visibility;
- model/paper switch;
- fit/zoom/pan;
- pointer/wheel/touch gestures.

Почему Canvas2D:

- быстро для типового DWG;
- проще hit-test/текст;
- no WebGL context limits;
- 60 fps на 100k entities при culling.

### 7.2. Later: WebGL/WebGPU

Только если Canvas2D не держит 1M+ entities:

- instanced lines/triangles;
- text atlas;
- tile VBO;
- fallback Canvas2D.

Не начинать с WebGL: сложность/совместимость.

### 7.3. Text

- использовать `height`/anchor/rotation;
- fallback `sans-serif`, SHX-аппроксимация;
- показывать font diagnostic;
- не пытаться грузить `.shx`;
- text selection только через объект, не браузерный текст.

## 8. Layers

Функции:

- показать/скрыть;
- isolate;
- show all;
- цвет/lineweight в списке;
- entity count;
- поиск по имени;
- frozen/off layers — не рисовать;
- layer properties read-only.

Состояние слоёв — в URL или localStorage; не менять DWG.

## 9. Properties

- single selection;
- type, handle, layer, color, linetype, lineweight;
- space/layout;
- bbox;
- text/raw text;
- block name/attributes;
- table cell info;
- diagnostics;
- copy handle/text.

Multi-select — later; rectangle selection — later.

## 10. Производительность

Цели:

```text
first paint typical (1 MB)       < 1.5 s
first paint 10 MB                < 3 s
pan/zoom                         60 fps desktop, 30 fps mobile
select                            < 100 ms
layer toggle                      < 100 ms
RSS tab                          < 300 MB typical
```

Меры:

- tiles/LOD;
- culling;
- entity cap per tile;
- progressive render;
- Web Worker для parse scene JSON;
- cache;
- не грузить все 4.5M entities сразу;
- max entities scene 200k, потом tiles.

## 11. Security

- doc_id only, no arbitrary path;
- resolve native file через существующий `resolve_native_file`;
- проверка доступа к документу;
- sidecar: untrusted DWG, process isolation, timeout/RSS;
- SVG/PNG export sanitize;
- CSP, no inline script;
- cache path traversal защита;
- no DWG write;
- no external fonts/URLs.

## 12. Backend integration

- `APIContext`: `dwg_viewer_service`, `dwg_scene_repository`;
- `bootstrap/components.py`;
- `lifespan`: warm cache? no;
- new router included in `dds_web/api.py`;
- schemas Pydantic;
- diagnostics via existing status bar? optional.

### 12.1. Schema

Viewer cache — files; SQLite metadata optional:

```text
dwg_scene_meta(doc_id, sha256, version, layout, status, entity_count, updated_at)
```

Не хранить geometry BLOB в SQLite.

## 13. Frontend integration

- `dwg_viewer.js` IIFE + `window.DDSApp.DwgViewer`;
- open from card: `data-open-dwg`;
- tab type `dwg`;
- CSS tokens only;
- `components.css` new components;
- responsive;
- keyboard: `+/-`, `0` fit, `Esc` clear;
- no framework.

## 13a. Feature flags и rollback

```text
DDS_DWG_VIEWER=0        выключить вкладку/API
DDS_DWG_SCENE_CACHE=0   не писать кэш
DDS_DWG_VIEWER_TILES=0  только scene без tiles
```

Rollback: выключить flag, удалить cache-каталог, оставить native
download. Схема БД для viewer не обязательна в MVP.

## 14. Этапы

| Этап | Срок | Результат |
|---|---|---|
| V0 spike | 3–5 дней | один DWG → Canvas, fit/zoom |
| V1 scene contract | 1 неделя | scene/tiles API, cache |
| V2 layers | 1 неделя | layer panel, isolate |
| V3 properties | 1 неделя | select + props |
| V4 search/text | 1 неделя | find + highlight |
| V5 perf/tiles | 1–2 недели | 200 MB, LOD |
| V6 UAT | 1 неделя | canary 20 docs |

MVP: V0–V3 = **3–4 недели**.

## 15. Тестирование

Unit:

- transform INSERT;
- bbox/colors;
- flatten;
- cycle depth;
- cache key.

API:

- 404/403/unsupporte;
- cache hit/miss;
- limits;
- no path traversal.

Frontend Playwright:

- open DWG tab;
- canvas visible;
- fit/zoom changes transform;
- layer toggle hides entities;
- isolate;
- click select → properties;
- search highlight;
- model/paper switch;
- mobile 390×844 no overflow;
- screenshot baseline.

Performance:

- first paint;
- 100k entities;
- 200 MB file;
- memory.

## 16. Acceptance

```text
[ ] DWG tab открывается из карточки
[ ] 10 типовых DWG рендерятся
[ ] слои: show/hide/isolate
[ ] свойства: type/handle/layer/bbox/text
[ ] поиск и подсветка
[ ] Model/Paper
[ ] fit/zoom/pan
[ ] 200 MB файл не вешает UI
[ ] cache invalidation
[ ] source SHA unchanged
[ ] mobile
[ ] feature flag off = старое поведение
```

## 17. Риски

| Риск | Мера |
|---|---|
| 4.5M entities | tiles/LOD, limits |
| text/SHX | fallback, diagnostic |
| hatches/ACIS | placeholder |
| canvas perf | culling/WebGL later |
| memory | page unload, cache |
| giant DWG | async extraction/status |
| wrong layer/color | golden tests |
| security | process isolation |

## 18. Решение

Делать **собственный Canvas2D viewer** поверх canonical scene от
acadrust. Не встраивать CADCraft UI и не рендерить сервером каждый
кадр. Сервер — extraction/cache/tiles; браузер — интерактивность.
