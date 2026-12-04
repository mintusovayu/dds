# DWG Viewer: архитектурный аудит

Дата: 2026-12-04  
Объект: весь код DWG-контура DDS — Rust sidecar, Python domain/application/
infrastructure, FastAPI router, bootstrap, JS viewer, тесты, release.

## 0. Методика

Анализ независимый по пяти осям:

1. чистота кода;
2. строгость контрактов;
3. качество архитектуры;
4. алгоритмы обработки данных;
5. полнота функций.

Дополнительно: тесты/наблюдаемость, производительность, безопасность,
release/UAT. Оценки — инженерное суждение по коду и проверкам, не
формальный аудит.

Текущие метрики:

```text
Rust scene.rs                 1679 строк, 19 функций
JS dwg_viewer.js              1203 строки, 1 IIFE
Python domain dwg_scene.py     360 строк
acadctb.py (vendored)          784 строки
DWG tests                      128 pytest-тестов
smoke                          106 тестов
Rust tests                     7 тестов
unit / smoke / Rust            1388 / 106 / 7 — pass
ruff / mypy / lint             clean
cargo clippy                   3 warning (format, too_many_arguments)
```

## 1. Итоговая оценка

| Ось | Оценка | Кратко |
|---|---:|---|
| Чистота кода | **6/10** | аккуратные модели/тесты, но крупные монолиты и `Any` |
| Контракты | **5.5/10** | версионирование есть, но схема не единая и soft-validation |
| Архитектура | **6.5/10** | слои в целом соблюдены, но домен/JS смешивают ответственности |
| Алгоритмы | **6/10** | рабочие odd-even/SHX/viewport, но нет z-order и серверного clip |
| Полнота | **6.5/10** | основной поток закрыт; advanced CAD-сущности частично |
| Тесты | **7/10** | много unit/smoke/golden, нет JS-unit и реального E2E |
| Производительность | **5.5/10** | кэши есть, но full redraw/full payload/O(E·V) |
| Безопасность | **5/10** | subprocess ок, но CTB/SHX/font paths не лимитированы |
| **Итого** | **6.0/10** | сильный MVP+, не production-grade CAD kernel |

Главный вывод: **функционально viewer уже полезен, но архитектурно
это связанный набор MVP-решений**, а не строгий CAD-контракт.
Критические дефекты — не «мелкий рефакторинг», а отсутствие
единой модели render order/viewport и единой схемы контракта.

---

## 2. Структурная схема компонентов

```mermaid
flowchart TB
    subgraph Browser["Browser"]
        UI["dwg_viewer.js<br/>IIFE + STATE + Canvas2D"]
        Canvas["Canvas"]
    end

    subgraph Web["dds_web"]
        Router["routers/dwg.py<br/>meta / scene / tiles / plotstyles"]
        Ctx["DocumentDeps<br/>Any service"]
        Boot["bootstrap/dwg.py<br/>composition root"]
    end

    subgraph App["dds_core/application"]
        SceneSvc["DwgSceneService<br/>cache + enrich + query"]
        ViewCache["DwgSceneViewportCache<br/>LRU 256"]
        ShxSvc["ShxTextService<br/>style→paths"]
        PlotSvc["PlotStyleService<br/>CTB/STB"]
    end

    subgraph Domain["dds_core/domain"]
        Scene["DwgSceneArtifact / Entity<br/>frozen dataclasses"]
        Proto["IDwgSceneExtractor / Cache"]
        Artifact["DwgArtifact + text units"]
    end

    subgraph Infra["dds_core/infrastructure"]
        SceneCache["FileDwgSceneCache<br/>scene-v23.json"]
        ArtCache["FileDwgArtifactCache"]
        SubScene["SubprocessDwgSceneExtractor"]
        SubArt["SubprocessDwgExtractor"]
        Codec["dwg_scene_codec.py"]
        Shx["ShxFontReader<br/>SHX/SHP"]
        Ctb["acadctb.py (vendored)"]
    end

    subgraph Rust["Rust sidecar"]
        Sidecar["dds-dwg-extract"]
        Acd["acadrust 0.6.9"]
        DWG["DWG source"]
    end

    UI --> Router
    Router --> Ctx --> SceneSvc
    Router --> PlotSvc
    SceneSvc --> SceneCache
    SceneSvc --> SubScene
    SceneSvc --> ShxSvc --> Shx
    SubScene --> Sidecar --> Acd --> DWG
    SceneCache --> Codec --> Domain
    ShxSvc --> Scene
    Scene --> UI
    ArtCache --> Artifact

    classDef hot fill:#fde68a,stroke:#b45309;
    class SceneSvc,ShxSvc,Sidecar,UI hot;
```

---

## 3. Основные процессы

### 3.1 Запрос scene: cache → extract → enrich → filter

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant R as Router
    participant S as DwgSceneService
    participant H as FileHasher
    participant C as FileDwgSceneCache
    participant X as Sidecar
    participant E as ShxTextService
    participant V as ViewportCache

    B->>R: GET /dwg/scene?layout=...&bbox...
    R->>S: extract(native.dwg)
    S->>H: SHA-256
    S->>C: get(SHA)
    alt cache hit
        C-->>S: artifact v23
    else miss
        S->>X: --scene --input
        X-->>S: SceneArtifact JSON
        S->>E: enrich(artifact)
        E-->>S: text_paths
        S->>C: put(artifact)
    end
    S->>S: for_layout(layout)
    S->>S: filter_bbox(bbox, limit, min_span)
    S->>V: get/put(key)
    S-->>R: subset + truncated
    R-->>B: JSON payload
```

**Точки оптимизации**

- `[O1]` В cache key нет версии SHX-map/plot-style/format enrichment.
  Смена `DDS_SHX_FONT_MAP` не инвалидирует старые сцены.
- `[O2]` `for_layout` + `filter_bbox` каждый раз сортирует/пересобирает
  artifact, хотя layout статичен.
- `[O3]` Cache хранит целые scene JSON; нет byte-bounded LRU.
- `[O4]` Enrichment на cache hit снова проходит по всем entity (early
  return частично спасает, но контракт не фиксирует «уже enriched»).

### 3.2 Rust scene extraction

```mermaid
flowchart LR
    A["DWG bytes"] --> B["DwgReader"]
    B --> C["CadDocument"]
    C --> D["layouts + layers"]
    C --> E["for each Model/Paper block"]
    E --> F["collect(entity)"]
    F -->|INSERT| G["explode_from_document<br/>recurse (depth ≤ 8)"]
    F -->|EXTENDED| H["proxy graphics<br/>commands"]
    F -->|TABLE| I["table rows/cells<br/>merged spans"]
    F -->|other| J["geometry/bbox/color/<br/>lineweight/font"]
    D --> K["PaperViewport list"]
    J --> L["model entities"]
    L --> M["copy per viewport<br/>transform to paper"]
    K --> M
    M --> N["entity_count/extents/stats"]
    N --> O["SceneArtifact JSON"]
```

**Точки оптимизации**

- `[O5]` `max_entities` проверяется **до** бумажного копирования:
  `model_entities × viewports` может превысить лимит многократно.
- `[O6]` `PaperViewport.contains` — bbox пересечение, не clip;
  реальный clip только в Canvas.
- `[O7]` Нет XREF/underlay/raster; `collect` покрывает INSERT/EXTENDED/
  TABLE и простые entity.
- `[O8]` `collect_proxy` и `collect_table` — монолиты внутри `scene.rs`.

### 3.3 Layout projection → render

```mermaid
flowchart TD
    A["SceneArtifact"] --> B["for_layout(name)"]
    B --> C["filter entities by layout"]
    C --> D["layer counts"]
    C --> E["extents heuristic:<br/>table-layer OR viewport OR all"]
    C --> F["clip = largest VIEWPORT"]
    D --> G["filter_bbox(sort text-first, area, handle)"]
    E --> G
    F --> G
    G --> H["wire JSON"]
    H --> I["JS _setLayout"]
    I --> J["viewportClips map<br/>viewport:id"]
    I --> K["_draw"]
    K --> L["page clip"]
    L --> M["fill pass"]
    M --> N["line/polyline pass"]
    N --> O["text pass"]
    O --> P["wipeout pass"]
```

**Точки оптимизации**

- `[O9]` `for_layout` использует эвристики: localized layer
  `"таблица"`, `handle.startswith("vp")`, «largest viewport».
- `[O10]` Draw order не является данными: все fills → все lines →
  все texts → wipeouts. CAD z-order/order теряется.
- `[O11]` Selection (`_findAt`) работает по bbox и не учитывает
  viewport clip/wipeout.
- `[O12]` `_loadVisible` только добавляет entity в `entityMap`;
  устаревшие/внеэкранные не вытесняются до 250k.
- `[O13]` Нет spatial index/R-tree; каждая перерисовка — O(N).

### 3.4 Hatch

```mermaid
flowchart LR
    A["HATCH entity"] --> B["boundary paths"]
    B --> C["fill_loops<br/>line/polyline/arc"]
    C --> D["SceneGeometry fill"]
    D --> E["Canvas fill(evenodd)"]
    C --> F["pattern lines"]
    F --> G["line × edge intersections"]
    G --> H["sort t"]
    H --> I["odd-even intervals"]
    I --> J["stroke segments"]
```

**Точки оптимизации**

- `[O14]` Нет elliptic/spline edges, `.pat` scale, islands
  classification, radial gradients.
- `[O15]` Pattern line × all edges = O(P·E); нужен spatial index.
- `[O16]` Logo artifact остаётся; нужна robust loop classification.
- `[O17]` Fill/pattern рисуются вне исходного z-order.

### 3.5 SHX

```mermaid
flowchart LR
    A["assets/fonts/shx"] --> B["style map"]
    B --> C["ShxTextService"]
    C --> D["ShxFontReader<br/>font cache"]
    D --> E["SHX/SHP glyph parser"]
    E --> F["normalize height + transform"]
    F --> G["text_paths"]
    G --> H["JS stroke"]
    C --> I["TTF fallback"]
```

**Точки оптимизации**

- `[O18]` Нет bigfont/CJK, glyph coverage, font metrics (above/below),
  multi-line MTEXT.
- `[O19]` `text_path` нормализует по max y — теряет baseline/descender.
- `[O20]` `ShxTextService.reader: Any`; нет domain-порта.
- `[O21]` Font path из `DDS_SHX_FONT_MAP` не проверяется на traversal.

### 3.6 CTB/STB

```mermaid
flowchart LR
    A["DDS_PLOT_STYLE_FILE"] --> B["acadctb.load"]
    B --> C["PlotStyleService"]
    C --> D["GET /dwg/plotstyles"]
    D --> E["JS plotStyles"]
    E --> F["ACI → color/lineweight"]
    F --> G["_drawGeometry"]
```

**Точки оптимизации**

- `[O22]` ACI 256 ByLayer не маппится; scene ACI есть, layer ACI нет.
- `[O23]` STB named styles API читает, UI применяет только ACI.
- `[O24]` `acadctb.py` vendored с `# ruff: noqa`, `# mypy: ignore-errors`;
  zlib decompress без лимита.

### 3.7 Text artifact → FTS (отдельный от viewer pipeline)

```mermaid
flowchart LR
    A["DWG"] --> B["dds-dwg-extract<br/>artifact extractor 3"]
    B --> C["DwgArtifact<br/>text_units"]
    C --> D["DwgTextIndexService"]
    D --> E["SQLite dwg_text_units"]
    E --> F["FTS5 dwg_text_fts"]
    G["paired PDF"] --> H["PDF/DWG correlation"]
    F --> H
    H --> I["source decision / search UI"]
```

**Точки оптимизации**

- `[O30]` Artifact extractor (3) и scene extractor (23) — разные
  жизненные циклы; corpus v2b отражает artifact, не scene.
- `[O31]` Handle-level corpus старше текущего artifact extractor;
  полный delta невозможен без source mount.
- `[O32]` Нет единого pipeline-теста «DWG→artifact→FTS→viewer».
- `[O33]` Correlation и source decision стоит держать отдельно от
  viewer cache, чтобы не смешивать read/write модели.

### 3.8 Release/UAT

```mermaid
flowchart LR
    A["source tree"] --> B["build_release"]
    B --> C["dds-1.2.2.zip"]
    C --> D["manifest + sha256"]
    D --> E["stage_release"]
    E --> F["backup DB"]
    F --> G["switch_current"]
    G --> H["UAT on target"]
    H -->|fail| I["rollback"]
```

**Точки оптимизации**

- `[O34]` Release build не проверяет наличие `assets/fonts/shx` и
  sidecar binaries как runtime prerequisites.
- `[O35]` `stage/update` требует остановки сервиса (instance lock);
  нет zero-downtime.
- `[O36]` Target backup/migration/UAT не автоматизированы в этом
  окружении (SSH/file transfer недоступны).

### 3.9 Контракт/версии

```mermaid
flowchart LR
    A["Rust serde structs<br/>format v2 / extractor 23"] --> B["JSON"]
    B --> C["Python codec<br/>manual validation"]
    C --> D["frozen domain"]
    D --> E["wire payload"]
    E --> F["JS untyped objects"]
```

**Точки оптимизации**

- `[O25]` Три независимых описания: Rust serde, Python codec, JS.
- `[O26]` `scene_from_payload` игнорирует входной `extractor_version`
  и подставляет текущий.
- `[O27]` `kind` — свободная строка; нет enum/invariant.
- `[O28]` Optional-поля молча отбрасываются при неверном типе.
- `[O29]` Нет валидации `NaN/Inf`, уникальности handle, clip ≥3 точек.

---

## 4. Чистота кода

### Сильные стороны

- frozen dataclasses в domain; Protocols для extractor/cache.
- Много маленьких чистых функций в Python codec/domain.
- Явные error types: `DwgSceneError`, `DwgSceneContractError`,
  `DwgExtractorError`.
- Комментарии объясняют неочевидные решения (viewport, proxy, SHX).
- Нет `unwrap` в production Rust; нет `TODO/FIXME` в viewer JS.
- `ruff`, `mypy`, `lint-imports`, `cargo fmt` проходят.
- Тесты хорошо названы и покрывают контракт/cache/route.

### Слабые стороны

1. **`scene.rs` — монолит 1679 строк**: `collect_proxy` ~300 строк,
   `collect_table` ~200, `geometry` ~290, `extract_scene_file` ~180.
   Смешаны parsing dispatch, proxy, table, viewport, presentation.
2. **`dwg_viewer.js` — 1203 строки в одном IIFE**, глобальный `STATE`,
   DOM, HTTP, геометрия, hatch, CTB, ruler в одном файле. Нет unit-
   тестируемых модулей.
3. **`Any` на границах**:
   - `DwgSceneService(text_renderer: Any)`;
   - `ShxTextService(reader: Any)`;
   - router `_service -> Any`, `getattr`;
   - `DocumentDeps.plot_style_service: Any`.
4. **Дублирование модели**: `SceneEntity` 19 полей; `fill_loops` и
   `hatch_loops`; Rust-литералы в 6 местах, Python codec, JS.
5. **Vendored `acadctb.py`** отключает ruff/mypy — исключение из
   quality gate.
6. **Магические строки/числа**: `"таблица"`, `"vp"`, `"viewport:"`,
   regex `^vp(\d+):`, `96/25.4`, `0.13`, `250000`.
7. **Мёртвые/nonsensical операции**: `ctx.globalAlpha *= 1`,
   `ctx.globalAlpha /= 1`.
8. **Clippy warnings**: `format!` in `format!`, too many arguments
   (12/10 args).
9. **Смешение языков/уровней комментариев**, Phase-A комментарии
   устарели относительно Phase F.

### Оценка: 6/10

Код читаем, но стоимость изменения высокая: любое поле сцены
требует синхронной правки Rust/Python/JS. Для CAD-контура это главный
источник регрессий.

---

## 5. Строгость контрактов

### Что сделано хорошо

- `scene_format_version` и `extractor_version` явные.
- `file_sha256` проверяется regex; cache key — SHA.
- `DwgSceneService` проверяет `extractor_version == cache.extractor_version`.
- SHA sidecar сверяется с SHA файла.
- Есть отдельные ошибки и HTTP-коды 400/404/503/504.
- Optional-поля v2 позволяют эволюцию wire-формата.
- v1 payload мигрируется в v2 (совместимость).
- Cache invalidation через `scene-v23.json`.

### Дыры

1. **Codec не проверяет extractor_version входа**:
   [`dwg_scene_codec.py:92-99`](../../dds_core/infrastructure/dwg_scene_codec.py#L92-L99)
   принимает любой `extractor_version`, подставляет текущий. Сцена
   extractor 18 будет молча интерпретирована как 23.
2. **Soft-validation optional-полей**:
   `_font` возвращает `None` при неверном типе
   ([`:33-44`](../../dds_core/infrastructure/dwg_scene_codec.py#L33-L44));
   `_loops` молча пропускает не-list loops ([`:47-54`](../../dds_core/infrastructure/dwg_scene_codec.py#L47-L54)).
3. **Нет enum `kind`**: `kind`, `space`, `layout.kind`, `geometry.kind`
   — любые строки. Нет инварианта «circle ⇒ center+radius».
4. **`aci: bool`** проходит как int (`isinstance(True, int)`).
5. **Нет finite/NaN проверки**: Python JSON допускает NaN, координаты
   могут отравить bbox/render.
6. **Нет уникальности handle**, проверки layer references, bbox
   длины 6, clip ≥ 3 точек, `paper_unit_mm > 0`.
7. **Нет единой схемы**: Rust serde, Python codec, JS — три источника
   истины; drift уже проявлялся (viewport handle, v2 поля).
8. **Layout/projection эвристики в domain**:
   `"таблица"` и `handle.startswith("vp")`
   ([`dwg_scene.py:293-328`](../../dds_core/domain/dwg_scene.py#L293-L328)).
9. **`for_layout` теряет provenance**: stats не пересчитываются,
   `filter_bbox` сбрасывает stats до entities/truncated
   ([`:237-251`](../../dds_core/domain/dwg_scene.py#L237-L251)).
10. **Кэш enrichment не версионирован**: смена SHX map/plot style
    не меняет cache key.
11. **Frontend не валидирует payload**: JS доверяет JSON; viewport
    clip из regex, а не из контракта.

### Оценка: 5.5/10

Контракт **декларирован**, но не **enforced** как единый формальный
контракт. Для внутреннего MVP достаточно; для production нужен
schema-first подход.

---

## 6. Архитектура

### Что хорошо

- Слои `domain → application → infrastructure` в целом соблюдены;
  `dds_web` не содержит SQL.
- Composition root `bootstrap/dwg.py` собирает зависимости.
- `IDwgSceneExtractor`/`IDwgSceneCache` — ports/adapters.
- Sidecar изолирован subprocess’ом; таймауты/лимиты.
- Отдельные cache для artifact и scene; viewport LRU.
- Router тонкий; drag/navigation не в domain.
- Тесты архитектурных контрактов проходят.

### Архитектурные нарушения/риски

1. **`Any`-порт enrichment**:
   [`dwg_scene_service.py:28`](../../dds_core/application/dwg_scene_service.py#L28)
   `text_renderer: Any` — application layer не имеет контракта.
2. **Domain знает о presentation-эвристиках**: `таблица`, `vp`,
   largest viewport, page clip.
3. **JS — второй application layer**: он решает clip, viewport IDs,
   CTB ACI, SHX path, draw order. Логика недоступна Python-тестам.
4. **Rust scene.rs — и parser, и presentation model.** Нет модулей
   `entities/`, `proxy/`, `table/`, `viewport/`, `hatch/`.
5. **Infrastructure vendor**: `acadctb.py` с отключёнными линтерами —
   не должно быть в критическом пути без адаптера и лимитов.
6. **Router использует `getattr`/`Any`** вместо типизированного
   `DocumentDeps`; отсутствие сервиса обнаруживается в runtime.
7. **Глобальный `/dwg/plotstyles`** не привязан к документу/профилю;
   один CTB на процесс.
8. **Кэш и конфигурация**: `ShxFontReader` directory из env;
   `DDS_SHX_FONT_MAP` может указать путь вне каталога шрифтов.
9. **Дублирование слоёв данных**: artifact text vs scene text vs
   FTS — три модели с разными lifecycle.
10. **Нет observability**: нет метрик cache hit, scene size, enrich
    time, render time, clip count; только логи.

### Оценка: 6.5/10

Слои есть, но границы «домен/представление» размыты. Направление
правильное; нужна декомпозиция и typed ports.

---

## 7. Алгоритмы обработки данных

### 7.1 Извлечение

- `collect` рекурсивно разворачивает INSERT (depth ≤ 8), Extended
  proxy, Table, остальные entity.
- Paper viewport transform:
  `T(center) · R(twist) · S(height/view_height) · T(-view_center)`.
- `contains` — пересечение bbox, не clip; twist учитывается только
  двумя углами bbox.
- `max_entities` проверяется до копирования model→paper: фактическое
  число может быть `max_entities × viewports`.
- `extents` включает все копии; layer entity_count тоже.

### 7.2 Render order

**Критично:** `_draw` делает фиксированные проходы:
fill → line → text → wipeout
([`dwg_viewer.js:553-...`](../../dds_web/static/js/dwg_viewer.js#L553)).
В CAD порядок объектов/z-order определяет, что перекрывает что.
Wipeout, hatch, text, block inserts теряют исходный порядок.
Именно поэтому визуальные дефекты «лишних»/перекрытых участков
возвращались после исправлений clip.

### 7.3 Clip

- Глобальный page clip: largest viewport.
- Per-viewport clip: Canvas rect по `vp<id>:`.
- Серверный clip отсутствует: entity за пределами viewport всё равно
  передаётся и обрезается только при рисовании.
- Hit-test не учитывает clip/wipeout.
- `contains` может включить entity, чей bbox лишь касается viewport.

### 7.4 Hatch

- boundary edges: line/polyline/circular arc; нет ellipse/spline.
- solid: Canvas even-odd.
- pattern: пересечение каждой pattern-line со всеми edges, odd-even.
- islands/holes работают для корректных loop.
- logo artifact: остаточный loop/самопересечение.
- gradients: linear only; radial нет.

### 7.5 SHX

- parser: SHX/SHP binary, signed displacement, code 14, octant arcs.
- `text_path` нормализует по max y; baseline/above/below теряются.
- no bigfont/CJK, glyph coverage, kerning/metrics.
- font cache и per-text LRU; fallback TTF.
- style map — эвристика; default GOST отключён, чтобы не ломать TTF.

### 7.6 Table

- rows/columns, merged spans, coverage, cell text, attach/wrap.
- block cells — placeholder, not expanded.
- no cell styles/borders/rotation/broken tables.
- table text entity style empty → TTF.

### 7.7 CTB/STB

- vendored MIT parser: ACI/named styles, lineweight, grayscale.
- UI: ACI→color/lineweight.
- ACI 256 ByLayer не маппится; named STB UI не применяется.
- 96 dpi lineweight; plot device DPI отсутствует.

### 7.8 Производительность

| Процесс | Сложность | Комментарий |
|---|---|---|
| `collect` | O(E·D) | D — block depth |
| model→paper | O(E·V) | V viewports; дублирование |
| `filter_bbox` | O(N log N) | сортировка всех |
| JSON wire | O(N) | полный payload |
| JS draw | O(N) × 4 прохода | full redraw |
| hatch | O(P·E) | pattern × edges |
| SHX | O(T·glyphs) | кэш |

### Оценка: 6/10

Алгоритмы корректны для типового 2D, но нет строгого render model.
Главные дефекты — z-order/clip, hatch edges, SHX metrics, O(E·V).

---

## 8. Полнота функций

| Функция | Статус | Комментарий |
|---|---|---|
| DWG parse | ✅ | 99.945% corpus, 22 fails |
| TEXT/MTEXT/attrs/dims | ✅ | artifact text, FTS |
| Blocks/INSERT | ✅ | recurse depth 8 |
| Layers | ✅ | color/visible/off/frozen |
| Layouts | ✅ | model + paper |
| Paper units | ✅ | MEASUREMENT/INSUNITS |
| Viewport transform | ⚠️ | bbox inclusion + Canvas clip |
| ГОСТ frame | ✅ | proxy graphics |
| Proxy graphics | ⚠️ | subset of commands |
| Hatch | ⚠️ | solid/pattern/linear; no full .pat |
| TABLE | ⚠️ | basic/merged; no styles/borders |
| SHX | ⚠️ | explicit styles, no bigfont |
| CTB/STB | ⚠️ | ACI, no ByLayer/named UI |
| Wipeout | ⚠️ | normal clip; inverted incomplete |
| XREF/PDF underlay/raster | ❌ | not implemented |
| Dimensions geometry | ❌ | only text extraction |
| Leaders/MLeader/dynamic blocks | ❌/partial | limited |
| Render order/z-order | ❌ | fixed passes |
| Server-side polygon clip | ❌ | Canvas only |
| Full corpus delta | ❌ | source unavailable |
| Target UAT/deploy | ❌ | no SSH/file transfer |

### Оценка: 6.5/10

Основной пользовательский сценарий закрыт, но «CAD viewer» в строгом
смысле требует XREF, underlay, raster, dimension geometry, z-order,
полного hatch/table.

---

## 9. Тесты, наблюдаемость, безопасность

### Тесты

- 128 DWG pytest-тестов, 106 smoke, 7 Rust.
- Хорошо покрыты: codec, cache, service, router, artifact, FTS,
  PDF matching.
- Golden: paper frame, SHX, hatch, CTB.
- Слабо: JS algorithms (unit), Rust proxy/hatch/viewport (only table),
  реальный E2E backend (smoke mock), target.
- Нет fuzz для SHX/CTB/JSON; нет mutation/property tests.

### Наблюдаемость

- Нет метрик: cache hit/miss, extraction ms, enrich ms, payload bytes,
  render ms, entity count, clip count.
- Ошибки sidecar возвращаются текстом; нет structured code/trace.
- Логи не коррелируют doc_id/sha/extractor version.

### Безопасность

- Subprocess args list — command injection низкий.
- File size limit; SHA.
- CTB `zlib.decompress` без max size — zip bomb.
- SHX font path из env может выйти за directory (`../`).
- JSON payload unbounded; Canvas huge paths DoS.
- `plotstyles` endpoint глобальный, без привязки к документу.
- SVG/HTML не используется; XSS низкий.

### Оценки

- Тесты **7/10**
- Наблюдаемость **3/10**
- Безопасность **5/10**

---

## 10. Приоритетный план оптимизации

### P0 — корректность render-модели (1–2 недели)

1. **`draw_order`/`z_index` + `viewport_id` в контракте.**
   Рендерить в исходном порядке, а не 4 фиксированными проходами.
2. **Серверный per-viewport clip** (rect/polygon), до сериализации.
3. **`visible`/`wipeout` как элементы render plan**, не post-pass.
4. **Строгий scene v3**:
   - JSON Schema/`schemars`/Pydantic/TS;
   - enums `EntityKind`, `GeometryKind`;
   - finite, min points, unique handle;
   - reject unknown extractor.
5. **Cache key**: SHA + format + extractor + SHX-map hash + plot
   style hash.

### P1 — декомпозиция и типы (2–4 недели)

1. Rust: `scene/entities.rs`, `proxy.rs`, `table.rs`, `viewport.rs`,
   `hatch.rs`, `artifact.rs`; `SceneEntityBuilder` вместо 6 литералов.
2. Python: `ISceneEnricher` Protocol, `IPlotStyleReader`; убрать
   `Any`/`getattr`; typed `DwgComponents`.
3. JS: ES modules/TypeScript:
   `scene.ts`, `renderer.ts`, `hatch.ts`, `text.ts`, `viewport.ts`;
   unit-тесты (Vitest) для odd-even, clip, CTB ACI.
4. Hatch: ellipse/spline edges, islands, `.pat` scale, radial.
5. SHX: bigfont/CJK, above/below metrics, MTEXT multiline.

### P2 — производительность (2–3 недели)

1. Server-side tiles/clip; R-tree по bbox/layer; `RenderTile`.
2. Binary/columnar wire (MessagePack/CBOR) или quantized arrays.
3. LRU, byte-bounded caches; metrics.
4. Incremental Canvas: Path2D cache, offscreen static layer, dirty
   rectangles; culling.
5. `max_entities` учитывать model×viewport; hard cap payload.
6. Corpus delta + target UAT.

### P3 — полнота CAD

- XREF/PDF underlay/raster.
- Dimension/leader geometry.
- Table styles/borders/block cells.
- Dynamic blocks/attributes.
- Full CTB ByLayer/named STB.
- Wipeout inverted clip.
- Plot device DPI/page setup.

---

## 11. Целевая архитектура (предложение)

```mermaid
flowchart TB
    subgraph Contract["Shared schema"]
        Schema["scene.schema.json<br/>generated from Rust"]
        TS["TS types"]
        Py["Pydantic/msgspec"]
    end

    subgraph Rust["Rust"]
        Parser["parser modules"]
        Builder["SceneBuilder"]
        Plan["RenderPlan<br/>order + viewport + clip"]
    end

    subgraph App["Python application"]
        Enrich["ISceneEnricher"]
        Query["SceneQueryService"]
        Cache["byte-bounded cache"]
    end

    subgraph Browser["Browser"]
        R["renderer.ts"]
        H["hatch.ts"]
        T["text.ts"]
        V["viewport.ts"]
    end

    Rust --> Schema --> Py --> App --> Browser
    Schema --> TS --> Browser
    App --> Cache
    Plan --> App
```

Ключевой сдвиг: **сервер отдаёт готовый render plan** (entity,
order, viewport, clip, visible), а браузер — тонкий rasterizer.
Это убирает дублирование clip/z-order между Rust/Python/JS.

---

## 12. Вердикт

DWG viewer — **работоспособный, хорошо протестированный MVP+**:
основной поток, текст, слои, paper, frame, SHX, CTB, hatch, table
базово закрыты; release 1.2.2 собран.

Но архитектурно он ещё не production-grade CAD:
- контракт не единый и soft;
- render order/clip размазаны между слоями;
- Rust/JS монолиты;
- cache/enrichment не версионированы;
- advanced CAD отсутствует;
- corpus delta/target UAT — внешние блокеры.

**Готовность к следующей фазе:** да, для рефакторинга P0/P1; нет,
для заявления «полный CAD viewer production-ready» без P0 и
закрытия corpus/target.
