# Phase C: DWG viewer MVP — completion

Дата: 2026-12-03  
Статус: **code complete; viewer MVP ready**  
Следующая фаза: Phase D (tiles/LOD/performance)

## 1. Что реализовано

### Rust scene contract

`dds-dwg-extract --scene`:

- read-only;
- layers/layouts/entities/extents;
- primitives: line/polyline/circle/arc/text/rect;
- INSERT expansion;
- block path;
- bbox;
- source SHA;
- max entities;
- layout names (`Model`, `Лист0`, ...).

Sample 8.2 MB:

```text
scene entities   82 105
layers               68
layouts               2
```

### Python scene stack

```text
dds_core/domain/dwg_scene.py
dds_core/application/dwg_scene_service.py
dds_core/infrastructure/dwg_scene_codec.py
dds_core/infrastructure/file_dwg_scene_cache.py
dds_core/infrastructure/subprocess_dwg_scene_extractor.py
```

- content-addressed scene cache `scene-v2.json`;
- SHA and source-size validation;
- per-SHA lock;
- limits;
- `DwgSceneArtifact.for_layout()`.

### API

```http
GET /api/documents/{doc_id}/dwg/meta
GET /api/documents/{doc_id}/dwg/scene?layout=Model
```

- `resolve_native_file` — только native DWG документа;
- service optional: без binary → 503;
- extraction в executor, timeout 180 s;
- no direct infrastructure imports in router (architecture test).

### Frontend

`dwg_viewer.js` + `dwg_viewer.css`:

- modal viewer;
- Canvas2D;
- fit / zoom / pan;
- Model/Paper layouts;
- layer show/hide;
- click selection;
- properties: type/handle/layer/space/layout/block/color/bbox/text;
- text search + highlight;
- mobile CSS;
- button «Открыть DWG» в карточке для `.dwg` native.

## 2. Проверки

```text
cargo test (dwg_extract)                  5 passed
unit                                     1362 passed, 5 skipped
smoke                                    101 passed
scene targeted coverage                  92%
ruff / mypy / lint-imports                clean
source mutation                           0
```

Smoke сценарий:

- mock meta/scene API;
- открытие модала;
- layers;
- текстовый поиск;
- properties.

## 3. Включение

```text
DDS_DWG_ENABLED=1
DDS_DWG_EXTRACTOR_BIN=C:\DDS\app\tools\dwg_extract\dds-dwg-extract.exe
DDS_DWG_CACHE_DIR=C:\DDS\app\dwg-cache
DDS_DWG_MAX_FILE_MB=512
DDS_DWG_MAX_ENTITIES=250000
DDS_DWG_TIMEOUT_SECONDS=120
```

Если `DDS_DWG_ENABLED` не задан, components пытаются создать stack;
при отсутствии binary предупреждение, viewer API = 503.

## 4. Ограничения MVP

- scene JSON содержит весь layout; нет tiles/LOD — Phase D;
- Canvas2D, не WebGL;
- hatch/ACIS/unknown — placeholder;
- layer isolate/opacity — Phase D;
- table cell bbox — на уровне table;
- Windows sidecar binary не собран в этой сессии;
- schema32/API на target ещё не применены;
- full effective corpus run (Phase B data job) не влияет на viewer.

## 5. Готовность Phase D

Phase D может:

- добавить tiles/LOD без смены scene contract;
- ограничить scene response по bbox;
- добавить layer isolate/opacity/filter;
- улучшить hit-test/selection/rectangle;
- кэшировать pages/sidecars;
- добавить WebGL fallback только при необходимости;
- измерить first paint/200 MB.

## 6. Файлы

- `tools/dwg_extract/src/scene.rs`
- `dds_core/domain/dwg_scene.py`
- `dds_core/application/dwg_scene_service.py`
- `dds_core/infrastructure/dwg_scene_codec.py`
- `dds_core/infrastructure/file_dwg_scene_cache.py`
- `dds_core/infrastructure/subprocess_dwg_scene_extractor.py`
- `dds_web/routers/dwg.py`
- `dds_web/static/js/dwg_viewer.js`
- `dds_web/static/css/dwg_viewer.css`
- `tests/test_dwg_scene.py`
- `tests/test_dwg_router.py`
- `tests/dwg/test_scene_sidecar.py`
- `tests/smoke/test_dwg_viewer.py`
