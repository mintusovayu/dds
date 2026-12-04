# DWG viewer DDS — независимый глубокий аудит

Дата: 2026-12-04  
Объект: Rust sidecar, Python backend, Canvas frontend, контракты, тесты, CI и delivery.  
Режим: read-only аудит; код не изменялся.

---

## 0. Краткий вердикт

Это **не 8/10**, как следовало из предыдущей самопроверки. На реальном корпусе есть
блокирующий дефект геометрии (`extents` = `±1.8e305`), сломанный CTB-рендер и
латентный `ReferenceError` в paper-viewport ветке. Кроме того, заявленный
DWG-text-search фактически не подключён к индексации.

Сильные стороны реальны: слоистая архитектура Python, генерация scene-контракта,
строгая валидация scene-domain, атомарная запись файловых кэшей, subprocess-изоляция,
hatch-математика, ruler-калибровка, тесты и чистый checkout.

Но по совокупности **пять критериев независимо** оцениваются так:

| Критерий | Оценка | Главная причина |
|---|---:|---|
| Чистота кода | **5.0 / 10** | модули есть, но god-функции, 9 `SceneEntity`-литералов, 36 `SceneGeometry`, dead table-путь, дублирование двух extraction-стеков, глобальный `STATE`. |
| Строгость контрактов | **5.5 / 10** | scene-схема строгая и генерируемая, но raw schema слабее committed, legacy v1/v2 переклеиваются как v3/39, artifact v2 слабый, JS-контракт неполный, semantic invariants не выражены. |
| Качество архитектуры | **5.0 / 10** | direction of dependencies хорош, DI/Protocols есть; но два параллельных pipeline, мёртвый Phase-A и text-index слой, domain содержит wire/query policy, event loop блокируется query. |
| Алгоритмы обработки | **4.5 / 10** | concave fill clip некорректен, viewport expansion O(V×M), 108 МБ JSON/763 МБ RSS, hatch 4000×lines, фиксированное сэмплирование, bbox-hit-test, angle/de Boor hazard. |
| Полнота необходимых функций | **5.0 / 10** (4.0 при обязательных XREF) | нет XREF/underlay/raster pixels; MLeader/proxy текст не попадает в text index; text index не подключён; rich table path мёртв; STB/linetypes/transparency/viewport overrides неполны. |
| Тесты и CI | **5.5 / 10** | 1413 unit + 110 smoke + 11 Rust + 11 Node, 77% DWG coverage; но smoke не в CI, corpus skip, renderer не unit-тестирован, visual comparator проверяет только red-канал. |
| Delivery | **1.5 / 10** | `origin/main` не содержит DWG-кода; 160 локальных коммитов не запушены; GitHub Actions не запускались; sidecar Linux нет; text CLI untracked; release содержит 23 MB .exe/coverage JSON. |

**Итоговая независимая оценка: ≈4.5/10, не 8/10.**

---

## 1. Метод и доказательная база

Проверено:

- чтение всех файлов DWG-подсистемы (14 374 строки Python/Rust/JS/CSS в 79 файлах);
- `git worktree` из HEAD: 1371 unit passed, 12 skipped, 106 smoke, Rust/Node/ruff/mypy/lint;
- локальный tree: 1413 unit, 110 smoke;
- coverage целевых DWG-модулей: **77%** (line+branch aggregate);
- прогон Rust sidecar по 11 DWG корпуса;
- Node-воспроизведение `ReferenceError` в renderer;
- Chromium/Playwright-проверки frontend-агентом, включая CTB и extents;
- фактические payload-ы v3/39 из кэша/корпуса;
- сравнение committed schema с raw `--schema`.

Ключевые измерения:

| Измерение | Значение |
|---|---:|
| `210-PLN-001` DWG | 8.2 МБ |
| scene entities | **148 942** |
| scene JSON | **106.2–108.4 МБ** |
| viewport duplicates | **66 257** |
| `unsupported` entities | **7 456** |
| child RSS Rust | **≈472 МБ** |
| Python: JSON parse + codec | **1.52 s + 2.58 s** |
| Python RSS после codec | **763 МБ** |
| `extents` | **±1.797e305** (224 bbox с `min > max`) |
| `origin/main..HEAD` | **160 коммитов**; DWG-файлов в `origin/main` — 0 |
| DWG coverage | **77%** |
| unit / smoke / Rust / Node | **1413 / 110 / 11 / 11** |

---

## 2. Независимая оценка по критериям

### 2.1 Чистота кода — 5.0/10

**Что хорошо**

- Python: ruff/mypy clean, frozen dataclasses, осмысленные имена, docstrings,
  импортные границы соблюдены (`lint-imports` 5/5).
- Rust: нет `unsafe` и production `unwrap`, ошибки через `Result`, модули
  `clip/geometry/proxy/table/viewport` выделены.
- JS: renderer/hatch/layers/ruler вынесены, DOM-safe через `textContent`.

**Что плохо**

- `dwg_viewer.js` — 1052 строки, 323 обращения к глобальному `STATE`, `_build()` ≈267 строк.
- Rust `extract_scene_file` — 109+ строк, `collect` — 103+, `geometry()` — ~460 строк;
  **9** литералов `SceneEntity` и **36** литералов `SceneGeometry` с 18 полями.
- Два почти параллельных extraction-стека: `lib.rs` и `scene.rs`; два subprocess-адаптера,
  два файловых кэша, два codec.
- Мёртвый/недостижимый код:
  - `table.rs` (225 строк) не вызывается для обычных Table, потому что `EntityType::explode`
    перехватывает их раньше (`scene.rs:366-377` vs `459-462`);
  - `DwgExtractionService` создаётся, но не используется production-кодом;
  - `DwgTextIndexService` не инстанцируется нигде, кроме собственной фабрики
    (`bootstrap/dwg.py:232-234`);
  - `_GridKey`, `cells`, `IPlotStyleLoader`, `prune` и др.
- Дублирующиеся вычисления: `for_layout` 2–3 раза на запрос; `_estimate_bytes` занижает
  вес в 7–12 раз; `_plotLineweight`-подобные ветки.
- Комментарии/язык смешаны; магические строки `"таблица"`, `vp...`, `Handle(0)`.

### 2.2 Строгость контрактов — 5.5/10

**Что хорошо**

- `DwgSceneArtifact` валидирует layout/layer referential integrity, duplicate handles,
  finite geometry, per-kind points, ACI, bbox length (`dwg_scene.py:231-312`).
- Версии 3/39 и geometry kinds генерируются из Rust schema
  (`generate_scene_contract.py`); Python/JS constants совпадают.
- Schema после генератора имеет `additionalProperties:false`, enum, minItems.
- File cache пишет атомарно: temp + fsync + replace.
- v3 codec отклоняет unknown fields и bool-as-int.

**Что плохо**

- **Raw `--schema` ≠ committed schema**: enum/additionalProperties/bbox/clip
  добавляются постобработкой генератора; изменение структуры Rust может молча
  отключить патч.
- **Legacy v1/v2 переклеиваются как 3/39** (`dwg_scene_codec.py:314-334`): extractor
  version не проверяется, `draw_order=0`, `visible=True` фабрикуются. Это не миграция.
- `FileDwgSceneCache.get` не сверяет extractor version с записью.
- **Artifact v2** (`dwg.py`) слабее: нет JSON schema, `_require` принимает bool как int,
  unknown fields игнорируются, `block_path` может содержать int, `parent_handle` не типизирован.
- JS validator не проверяет `space/layout`, `layouts[]`, `lineweight`, `text_layout`,
  `text_paths`, `fill_gradient`, `scene.clip`, `layer.aci/plottable`, `stats`; JSDoc
  обещает «mirror schema» неверно.
- Semantic invariants не выражены: `SceneGeometry` — union-of-optionals, `line` с
  `center/radius` валиден; layer `visible` смешан с `plottable`; `entity_count` не
  сверяется с entities; bbox `min<=max` не проверяется.
- `DwgSceneLayer/DwgSceneLayout/DwgSceneGeometry` не имеют собственного `__post_init__`.
- Два разных error taxonomy и противоречивый HTTP mapping.

### 2.3 Качество архитектуры — 5.0/10

**Что хорошо**

- Направление зависимостей: web → application → domain; infrastructure реализует
  протоколы; composition root один (`create_dwg_components`).
- `DwgSceneService` отделён от HTTP; query cache/spatial index — application.
- Frontend: AbortController, layout token, Map-LRU, renderer/hatch/layers/ruler.
- Generated contract — правильный архитектурный ход.

**Что плохо**

- **Два pipeline**: text artifact v2 и scene v3; разные traversal, кэши, лимиты.
- **Мёртвая текстовая ветка**: `DwgTextIndexService` не вызывается; `SearchEngine`
  читает FTS, которую production не заполняет. Функция «поиск по DWG-тексту» не работает
  end-to-end.
- `DwgSceneService` — fat service: cache, enrichment, index registry, query policy,
  metrics. Нужны `SceneStore`, `SceneProjector`, `SceneQueryService`.
- Domain владеет wire-форматом и vendor-эвристиками (`"таблица"`, `vp`), что протекает
  из sidecar.
- **Event loop**: `service.query` и `for_layout` вызываются синхронно в async handler
  (`routers/dwg.py:127-132`, `152-153`); только `extract` вынесен в executor.
- Frontend — singleton `STATE` на 40 полей, модули fail-open (`if (!window.DDSDwgRender) return`).
- `DwgComponents.extraction_service` строится, но не читается; ADR-036/037 устарели.

### 2.4 Алгоритмы обработки — 4.5/10

**Что хорошо**

- Bulge → quadratic, de Boor/rational NURBS, subpath clipping, closed path handling.
- Hatch intervals, even-odd holes, dashes, FP_ stipple; ruler scale/calibration.
- Spatial grid и viewport LRU дают ускорение; subpath clip разделяет линии.
- Subprocess изоляция и SHA-кэш — правильная основа.

**Что плохо**

1. **extents**: `bbox` с `min>max` и `±f64::MAX` от SURFACE принимаются `sanitize_entity`
   как finite; extents = ±1.8e305; viewer fit схлопывает сцену. 224 bad bbox; 7456 unsupported
   дублируются в paper.
2. **convex-only fill clip**: `clip_loop_polygon` — Sutherland–Hodgman, корректен только
   для выпуклого clip; viewport clip может быть вогнутым. `viewport.rs:180/186`.
3. **O(V×M)**: все model entities клонируются под каждый viewport; 66k duplicates.
4. **Память**: 108MB JSON, 763MB Python RSS, 8 artifacts в LRU, cache weight ×7–12 занижен.
5. **Hatch**: до 2000×2 линий на pattern-line, каждая с полным пересечением loops;
   нет clip по viewport; arc/ellipse фиксированные 32 шага; pattern scale/angle не применяются.
6. **Hit-test** — O(N) по bbox, не по геометрии/clip/z-order (`dwg_viewer.js:548-564`).
7. **Static redraw** на каждый pan/zoom; LOD ставится только wheel, не drag.
8. **Angles**: `while end < start { end += TAU }` может зациклиться на больших углах;
   de Boor не проверяет `degree < count`/span.
9. **draw_order** — порядок эмиссии, не CAD DRAWORDER.
10. **Text search pagination** ломает offset; FTS merge может выбросить DWG-only.

### 2.5 Полнота необходимых функций — 4.5/10

| Область | Состояние |
|---|---|
| LINE/POLYLINE/ARC/CIRCLE/TEXT/MTEXT/HATCH/ELLIPSE/SOLID/FACE3D/LEADER/WIPEOUT/INSERT/ATTRIB/VIEWPORT | есть |
| MLine/MultiLeader/Table | через `EntityType::explode`, но rich `table.rs` мёртв, реальные MLine/MLDR не корпусно проверены |
| DIMENSION | block explode, текст в artifact; scene text |
| Raster image | только polygon + file path, без pixels |
| XREF | отсутствует |
| Underlay | отсутствует |
| SURFACE/REGION/3DSOLID/BODY/MESH/HELIX/POINT/RAY/XLINE | `unsupported` |
| Text extraction (TEXT/MTEXT/ATTRIB/DIMENSION/Table) | есть artifact v2 |
| MLeader/proxy text в text_units | отсутствует (73 MTEXT и 48 PROXY_TEXT в выборке) |
| DWG text index | **не подключён** к scan/production |
| SHX | работает на 4 шрифтах |
| CTB/STB | парсится, но CTB не перерисовывается; STB mapping по ACI сомнителен |
| Linetypes/transparency/viewport overrides | нет |
| Tiles | API есть, frontend не использует |
| Loading/truncated/unsupported UI | нет статусов |
| A11y/mobile | модалка без focus-trap, canvas без клавиатуры, mobile canvas 25% высоты |

### 2.6 Тесты, CI, delivery — 6.0/10

**Положительно**

- 1413 unit, 110 smoke, 11 Rust, 11 Node; clean worktree 1371/106.
- 77% DWG coverage; schema/bundle freshness; clean checkout.
- JS hatch/ruler/contract tests реально проверяют математику.
- Rust tests: de Boor, clip, sanitize, table custom.

**Отрицательно**

- **CI не запускает smoke** (`code-quality.yml:113-123`): visual/CTB/viewport bugs не гейтятся.
- Real-corpus тесты skip в CI (нет binary/samples).
- Нет теста `drawEntity`; `viewportClip` краш не пойман.
- Paper smoke использует handle `vp:1`/`proxy:1`, а production — `vp1:`/VIEWPORT; ветка clip
  не покрыта.
- CTB baseline содержит 0 red/0 blue, т.е. зафиксировал сломанный CTB.
- Нет тестов на extents, zero-bbox cache, transaction rollback, concurrency, 149k payload.
- CI считает coverage глобально (80/68), DWG 77%; риск.
- GitHub Actions фактически не запускался; branch не пушился.

---

## 3. BLOCKER / HIGH находки

### BLOCKER

| ID | Находка | Доказательство | Влияние |
|---|---|---|---|
| B1 | Реальные extents/bbox не санитизируются | `210-PLN` extents ±1.797e305, 224 bbox min>max, 7456 unsupported; `scene.rs:573-577`, `808-830`; `dwg_viewer.js:101-131` | Model открывается пустым; fit не работает |
| B2 | CTB/mono/gray не перерисовываются | static key без `plotStyle` (`dwg_viewer.js:353-357`, `830-833`); baseline CTB без red/blue | Фича CTB сломана, smoke её «зафиксировал» |
| B3 | Полный 200k payload + redraw без LOD | `dwg_viewer.js:736-737`, `280-338`; 108MB/66k entities | Фризы, память, event-loop/сеть |
| B4 | Text index не подключён | `DwgTextIndexService` не вызывается; FTS пуст | Поиск по DWG-тексту не работает end-to-end |
| B5 | `ReferenceError: viewportClip` | `dwg_render.js:286-287`; репро Node/Chromium | Латентный краш paper-viewport кадра |

### HIGH (сокращённо; полный список — в разделах 2 и 4)

- zero-bbox cache poisoning (`dwg_scene_service.py:85-99`);
- `replace_document` не транзакционен (`sqlite_dwg_text_repository.py:51-119`);
- re-hash файла на каждый запрос;
- 2–3 `for_layout` на запрос;
- LRU/index без блокировок;
- memory boundary/8 artifacts/оценка веса ×7–12;
- legacy relabel v1/v2;
- MLeader/proxy text отсутствует в text_units;
- convex-only fill clip;
- angle hang / de Boor panic;
- visibility bypass (Defpoints entities visible, layer false);
- table.rs мёртв, rich table не используется;
- STB/ACI mapping;
- CI без smoke;
- DWG search pagination/merge.

---

## 4. Структурные схемы процессов

### 4.1 Компонентная карта

```mermaid
flowchart TB
    subgraph Client["Browser"]
        VIEWER["dwg_viewer.js\nstate / UI / pan / select"]
        RENDER["dwg_render.js\nCanvas primitives"]
        HATCH["dwg_hatch.js\npattern/stipple"]
        LAYERS["dwg_layers.js"]
        RULER["dwg_ruler.js"]
        JSCONTRACT["dwg_scene_contract.js\nruntime checks"]
        VIEWER --> RENDER
        VIEWER --> HATCH
        VIEWER --> LAYERS
        VIEWER --> RULER
        VIEWER --> JSCONTRACT
    end

    subgraph Web["dds_web"]
        ROUTER["routers/dwg.py\nmeta / scene / tiles / plotstyles"]
        DEPS["context.py\nDocumentDeps"]
        BOOT["bootstrap/dwg.py\ncomposition root"]
    end

    subgraph App["dds_core.application"]
        SCENE["DwgSceneService"]
        VCACHE["DwgSceneViewportCache"]
        GRID["DwgSceneSpatialIndex"]
        SHX["ShxTextService"]
        PLOT["PlotStyleService"]
        TEXTS["DwgTextSearchService"]
    end

    subgraph Infra["dds_core.infrastructure"]
        FSCENE["FileDwgSceneCache"]
        FART["FileDwgArtifactCache\n(dormant)"]
        SUB["SubprocessDwgSceneExtractor"]
        SUBART["SubprocessDwgExtractor\n(dormant)"]
        CODEC["DwgSceneCodec"]
        ACODEC["DwgArtifactCodec\n(dormant)"]
        SHXF["ShxFontReader"]
        CTB["acadctb"]
        DB[("SQLite\nFTS5")]
    end

    subgraph Rust["tools/dwg_extract"]
        CLI["main.rs"]
        SC["scene.rs\npipeline"]
        MOD["scene/{geometry,clip,viewport,table,proxy}.rs"]
        ACAD["acadrust 0.6.9"]
    end

    VIEWER --> ROUTER
    ROUTER --> DEPS
    DEPS --> SCENE
    DEPS --> PLOT
    ROUTER --> PLOT
    PLOT --> CTB
    SCENE --> FSCENE
    SCENE --> VCACHE
    SCENE --> GRID
    SCENE --> SHX
    SHX --> SHXF
    SCENE --> SUB
    SUB --> CLI
    CLI --> SC
    SC --> MOD
    SC --> ACAD
    BOOT -.-> SCENE
    BOOT -.-> PLOT
    BOOT -.-> FART
    BOOT -.-> SUBART
    SCENE --> CODEC
    FSCENE --> CODEC
    FART -.-> ACODEC
    TEXTS --> DB
    DB -.-> TEXTS

    classDef dead fill:#eee,stroke:#999,stroke-dasharray: 4 4,color:#666;
    classDef blocker fill:#fee,stroke:#c00,color:#900;
    class FART,SUBART,ACODEC dead;
    class SCENE,VCACHE,GRID blocker;
```

### 4.2 Запрос сцены (фактический путь)

```mermaid
sequenceDiagram
    participant B as Browser
    participant API as dwg router
    participant S as DwgSceneService
    participant M as memory LRU
    participant F as file cache
    participant X as Rust sidecar
    participant Q as query/index
    B->>API: GET /meta
    API->>S: extract(path)
    S->>S: hash whole file [OPT-07]
    S->>M: get(sha)
    alt memory hit
        M-->>S: artifact
    else disk hit
        S->>F: get(sha)
        F-->>S: JSON parse + codec
    else miss
        S->>X: subprocess --scene
        X-->>S: 108 MB JSON
        S->>S: codec + SHX enrich
        S->>F: put
    end
    API-->>B: meta
    B->>API: GET /scene?limit=200000
    API->>S: extract (again)
    API->>Q: query() synchronous [OPT-05]
    Q->>Q: for_layout ×2 [OPT-08]
    Q->>Q: spatial query + sort all + limit
    Q-->>API: payload
    API-->>B: JSON (27–108 MB)
    B->>B: JSON.parse + assertScene + render all
```

### 4.3 Rust scene extraction

```mermaid
flowchart LR
    A["read DWG\nSHA + version"] --> B["DwgReader"]
    B --> C["layouts + layers"]
    C --> D["block records"]
    D --> E{"entity"}
    E -->|INSERT| F["explode children\n+ ATTRIB"]
    E -->|MLINE / MULTILEADER / TABLE| G["EntityType::explode\n(early return)"]
    E -->|DIMENSION| H["block entities"]
    E -->|EXTENDED| I["proxy decode"]
    E -->|other| J["geometry()\nfill loops/pattern"]
    C --> K["paper viewports"]
    F --> L["collect"]
    G --> L
    H --> L
    I --> L
    J --> L
    L --> M["paper transform\nper viewport [OPT-13]"]
    M --> N["sanitize"]
    N --> O["truncate\n(silent)"]
    O --> P["draw_order + unique handles\nextents + stats [OPT-01]"]
    P --> Q["serde_json String\nstdout [OPT-06]"]

    classDef hot fill:#fee,stroke:#c00;
    class M,O,P,Q hot;
```

### 4.4 Frontend render/state

```mermaid
flowchart TD
    OPEN["open(docId)"] --> META["fetch meta"]
    META --> LAYOUT["select layout"]
    LAYOUT --> FULL["fetch full scene\nlimit=200000 [OPT-14]"]
    FULL --> ASSERT["assertScene"]
    ASSERT --> MAP["entityMap + sortedEntities"]
    MAP --> FIT["_fit / extents\n[OPT-01]"]
    FIT --> STATICKEY{"staticKey changed?"}
    STATICKEY -->|yes| RENDER["_renderStatic: cull + draw all"]
    STATICKEY -->|no| BLIT["drawImage static"]
    RENDER --> BLIT
    BLIT --> OVERLAY["ruler + selected bbox"]
    PAN["pan / zoom"] --> STATICKEY
    PAN --> REGION["fetch visible bbox\nmerge Map-LRU [OPT-15]"]
    REGION --> MAP
    CLICK["click"] --> HIT["_findAt O(N) bbox\n[OPT-16]"]
    HIT --> SELECT["_select panel"]
    SELECT --> OVERLAY
    PLOT["plot style select"] --> DRAW["_draw only\nstaticKey unchanged [BLOCKER B2]"]
```

### 4.5 Контракт/кодогенерация

```mermaid
flowchart LR
    RS["Rust structs\nscene.rs"] --> SCHEMA["schemars\n--schema"]
    SCHEMA --> GEN["generate_scene_contract.py\npostprocess: enum, additionalProperties,\nminItems, bbox"]
    GEN --> JSON["schemas/dwg_scene.schema.json"]
    GEN --> PY["dwg_scene_contract_generated.py"]
    GEN --> JS["dwg_scene_contract.generated.js"]
    JSON --> CI["check_scene_schema.py\nCI"]
    PY --> DOMAIN["dwg_scene.py"]
    JS --> RUNTIME["dwg_scene_contract.js"]
    DOMAIN --> CODEC["dwg_scene_codec.py"]
    CODEC --> API["/scene JSON"]
    API --> RUNTIME
    RUNTIME --> VIEWER["viewer"]
    classDef risk fill:#fff3cd,stroke:#b8860b;
    class GEN,JSON risk;
```

### 4.6 Текст/поиск (фактический и задуманный)

```mermaid
flowchart TB
    DWG["DWG"] --> EX["SubprocessDwgExtractor"]
    EX --> ART["DwgArtifact v2\ntext_units"]
    ART --> CORR["DwgTextCorrelationService"]
    CORR --> IDX["DwgTextIndexService\nNOT WIRED [BLOCKER B4]"]
    IDX -.-> DB[("SQLite\ndwg_text_units + FTS")]
    EX -.-> DEAD["DwgExtractionService\nnot consumed"]
    SEARCH["SearchEngine"] --> TSS["DwgTextSearchService"]
    TSS --> DB
    DB --> TSS
    TSS --> MERGE["_merge_dwg\npagination/truncation [HIGH]"]
    MERGE --> UI["Search results"]
    ML["MultiLeader / proxy text\nnot in text_units [HIGH]"] -.-> ART
```

### 4.7 CI и delivery

```mermaid
flowchart LR
    PR["PR / push main"] --> Q["quality job"]
    Q --> RUFF["ruff"]
    Q --> MYPY["mypy"]
    Q --> ARCH["lint-imports"]
    Q --> UNIT["pytest unit + coverage\n80% / branch 68"]
    Q --> RUST["cargo fmt/test/build\nschema check"]
    Q --> NODE["node --test tests/js"]
    Q --> BUNDLE["bundle freshness"]
    PR --> DEAD["vulture + markdown"]
    Q -.-> SMOKE["smoke / Playwright\nNOT RUN [OPT-20]"]
    Q -.-> CORPUS["real DWG corpus\nSKIP"]
    classDef missing fill:#fee,stroke:#c00;
    class SMOKE,CORPUS missing;
```

---

## 4.8 Delivery и CI: отдельный блокер

### BLK-D1. Код не поставлен в `origin/main`

- `git rev-list --count origin/main..HEAD` = **160**; в `origin/main` нет ни одного
  DWG/SHX/acadctb-файла и нет `.github/workflows/code-quality.yml`.
- GitHub API: последний workflow-run — **2026-09-25**; «Code quality» на remote отсутствует.
- Локальный «clean checkout» был проверен только в worktree этой же машины.

### BLK-D2. Sidecar не поставляется

- В release `dds-1.2.34.zip` только `tools/dwg_extract/bin/dds-dwg-extract.exe` (Windows,
  23.38 MB); Linux-бинаря нет.
- `config.json.example` не содержит `dwg`; `docs/deployment.md` не описывает
  `DDS_DWG_EXTRACTOR_BIN`/`DDS_DWG_CACHE_DIR`.
- При отсутствии binary `create_dwg_components` молча отключает viewer
  (`bootstrap/components.py:441-445`), API отдаёт 503.

### BLK-D3. Text index/correlation — untracked CLI, не функция приложения

- `tools/dwg_text_index.py` и `tools/dwg_text_correlate.py` — `??`, не в git.
- `DwgTextIndexService` не вызывается production-кодом; `DwgTextCorrelationService`
  вызывается только из untracked CLI.
- ADR-038 и `test_text_index_job` ссылаются на этот job как на штатный.

### BLK-D4. CI не гейтит smoke и реальный корпус

- `code-quality.yml` не запускает Playwright/smoke; `smoke.yml` — отдельный non-required
  workflow с retry×3 и fixed port 8765.
- В `origin/main` code-quality отсутствует; path-фильтры не включают `pyproject.toml`,
  `schemas/**`, `assets/**`, `run.py`, `deploy/**`.
- DWG corpus tests skip без `.dwg-samples`; CI не имеет corpus fixture.

### BLK-D5. Release невоспроизводим

- `release_manager.py` пишет `created_at=time.strftime(...)` → SHA меняется от запуска;
  сбор файлов идёт по filesystem, а не по git, и включает untracked
  `coverage-*.json`, `RB_DocCard.xlsx` и 23.38 MB `.exe`.
- Это не соответствует docstring «reproducible zip».

---

## 5. Точки оптимизации

Приоритет: **P0** — исправлять до эксплуатации; **P1** — до масштабного корпуса;
**P2** — качество/производительность; **P3** — гигиена.

| ID | Точка | Prio | Impact | Effort | Risk |
|---|---|---|---|---|---|
| OPT-01 | Санитизация `extents/bbox`: `min<=max`, `|v|<1e30`, исключить `unsupported`, пересчёт per-layout | P0 | Убирает пустой экран на реальном PLN | S | Low |
| OPT-02 | `viewportClip` → `clipRect` в renderer + unit-тест drawEntity | P0 | Убирает латентный ReferenceError | S | Low |
| OPT-03 | Включить `plotStyle` в staticKey / сброс при change; перегенерировать CTB baseline | P0 | Возвращает CTB | S | Low |
| OPT-04 | Один transaction для `replace_document`; unique(text units); rollback test | P0 | Не терять индекс | S | Low |
| OPT-05 | `query`/`to_payload`/`for_layout` в executor + DWG semaphore; снизить `limit` 200k→20–50k | P0 | Не блокировать event loop и память | M | Low |
| OPT-06 | Ограничить JSON/output bytes; stream `to_writer`; hash while reading; drop bytes | P0 | 108MB→меньше, 472MB child | M | Medium |
| OPT-07 | SHA memo `(path,size,mtime_ns)` | P1 | −0.18s/request на 200MB | S | Low |
| OPT-08 | Один `for_layout` + кэш projection; передавать в `_index_for` | P1 | 2–3× CPU/query | S | Low |
| OPT-09 | Блокировки LRU/index/Shx caches; clear под lock | P1 | Убирает гонки/500 | S | Low |
| OPT-10 | Bbox cache key sentinel `None`; reject zero/inverted bbox | P1 | Убирает wrong cache hit | S | Low |
| OPT-11 | Реальный учёт веса кэша / entity-count budget; artifacts 1–2 | P1 | 0.5GB→64MB | S | Low |
| OPT-12 | Отключить legacy relabel v1/v2 или явный transpile + cache version check | P1 | Contract integrity | S | Medium |
| OPT-13 | Уменьшить viewport duplicates: cull before clone; apply clip once per viewport; per-layout extents | P1 | 66k→меньше | M | Medium |
| OPT-14 | Tiles/progressive loading + LOD на drag; начальный fit по extents | P1 | Убирает full 108MB/redraw | M | Medium |
| OPT-15 | Hit-test spatial grid + geometry distance + z-order | P1 | O(N)→O(logN) | M | Medium |
| OPT-16 | Корректный concave fill clip (Weiler-Atherton/Greiner-Hormann) | P1 | Правильные fills | M | Medium |
| OPT-17 | Hatch: clip to viewport, cap lines/dots, scale/angle, adaptive arcs | P1 | Кадровый бюджет | M | Medium |
| OPT-18 | Подключить text index в scan/CLI или удалить dead stack | P0/P1 | Search end-to-end | M | Medium |
| OPT-19 | MLeader/proxy text в artifact; normalize DIMENSION | P1 | Search completeness | M | Medium |
| OPT-20 | CI: smoke, real corpus fixture, renderer Node tests, transaction/concurrency | P1 | Ловит blockers | M | Low |
| OPT-21 | Schema `oneOf` per geometry, const versions, stats/layout enums, no postprocess drift | P2 | Compile-time invariants | L | Medium |
| OPT-22 | Вынести `to_payload`/`filter_bbox`/paper policy из domain; named constants | P2 | Purity | M | Medium |
| OPT-23 | Table: route to `table.rs` or delete; real MLine/MLDR/table fixtures | P2 | Rich tables | S/M | Low |
| OPT-24 | XREF/underlay/raster pixels; 3D explode (Surface/Region/Solid3D/Body/Mesh/Helix) | P2 | Fidelity | L | High |
| OPT-25 | Error taxonomy; 404/413/504; no path leak; cancel subprocess | P2 | Correct API/security | S | Low |
| OPT-26 | STB mapping/linetypes/transparency/viewport frozen layers | P2 | CAD fidelity | M | Medium |
| OPT-27 | PlotStyle cache + CTB decompression cap | P2 | Fewer parses/bomb safety | S | Low |
| OPT-28 | SceneEntity builder + structured Rust enum; remove dead fields | P2 | −hundreds lines | M | Medium |
| OPT-29 | A11y/mobile: role/focus-trap/labels/aria-live; canvas 1fr | P3 | Usability | M | Low |
| OPT-30 | ADR/docs update | P3 | Maintainability | S | Low |
| OPT-31 | Push branch/PR to `main`; реальный code-quality run | P0 | Закрывает delivery blocker | S | Low |
| OPT-32 | Поставлять Linux+Windows sidecar; config/deploy/docs/cache permissions | P0 | Viewer включается в production | M | Medium |
| OPT-33 | Track text-index/correlation CLI или встроить в scan pipeline | P0 | Text search end-to-end | M | Medium |
| OPT-34 | CI: smoke required, corpus fixture, fail-if-all-skipped, path filters, clippy | P1 | Ловит регрессии | M | Low |
| OPT-35 | Visual comparator per-channel + color distance; pin Chromium | P1 | Visual tests действительны | S | Low |
| OPT-36 | Release: git-tree only, SOURCE_DATE_EPOCH, no exe/coverage, Linux binary artifact | P1 | Reproducible delivery | M | Low |

---

## 6. Что сохранить

- Immutable scene contract and generated version constants.
- Atomic file cache writes and SHA path validation.
- Subprocess isolation + argv-list + timeout.
- Staged Python layers and lint-imports discipline.
- Hatch interval math and ruler/calibration tests.
- AbortController/layout-token/Map-LRU.
- Clean checkout discipline.

---

## 7. Вывод

Архитектура **задумана лучше, чем реализована**. Контрактная и слоистая база — сильная;
но реальные данные ломают fit (B1), CTB (B2), paper viewport (B5), а текстовая
индексация не подключена (B4). Пока эти blockers не закрыты, оценка 8/10 не
подтверждается.

Рекомендуемый порядок: **OPT-31/32/33** (поставка) → **OPT-01…06**
(корректность/память) → **OPT-18/20** (text/CI) → **OPT-07…17**.
После этого — новый независимый аудит; ожидаемый рост: code 5→7, contracts 5.5→7.5,
architecture 5→7, algorithms 4.5→7, completeness 4.5→7.
