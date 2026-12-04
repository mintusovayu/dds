# DWG viewer: независимый архитектурный аудит

Дата: 2026-12-04  
Объект: DWG viewer DDS (Rust sidecar + Python domain/application/infrastructure + FastAPI + Canvas2D JS).  
Режим: только чтение, код не изменялся.  
Версия сцены на момент аудита: `scene_format_version=3`, `extractor_version=31`.

---

## 0. Executive verdict

DWG viewer — это **работающий, содержательный прототип**, а не production-ready подсистема. У него есть правильные базовые идеи: read-only sidecar, версионированный scene-контракт, immutable Python-модели, отдельный cache, protocol-порты, слоистая архитектура и реальные тесты на 10 документах/42 layout'ах. Но между «работает на демо» и «можно сопровождать и масштабировать» есть разрыв по четырём направлениям: строгость контракта, геометрическая полнота, стоимость горячего пути и инженерная поставка (код/тесты не в git).

### Независимые оценки

Оценки ниже независимы; это не среднее арифметическое. Каждая отвечает на свой вопрос.

| Элемент | Оценка | Вердикт |
|---|---:|---|
| Чистота кода | **5.5 / 10** | Python-часть аккуратная; Rust scene.rs и JS-монолит перегружены, есть дубли и магические константы |
| Строгость контрактов | **4.0 / 10** | Есть версии/схема/валидатор, но критические поля теряются, codec мягкий, версии дублируются, JS-контракт неполный |
| Качество архитектуры | **6.0 / 10** | Слои и DI в порядке, import-linter проходит; но два extraction-стека, web принимает бизнес-решения, JS без модулей, ADR/доки отстают |
| Алгоритмы обработки | **5.0 / 10** | NURBS и базовый clip сделаны, но clip не общий для concave/closed, hatch неполный, spatial grid опасен, per-tile парсинг |
| Полнота функций | **3.5 / 10** | Базовые примитивы/слои/CTB/SHX есть; XREF/underlay/raster, ELLIPSE/SOLID/MLINE/MLDR, полноценные table styles и viewport overrides отсутствуют |
| Тесты и quality gates | **4.5 / 10** | 102 DWG-теста + 9 smoke + 9 Rust, покрытие ядра ~84%, но весь DWG-слой untracked, probe-path skip, нет JS unit/Rust CI |
| Готовность к поставке | **2.0 / 10** | В чистом checkout DWG-кода, тестов, baseline, схемы и JS просто нет |

**Итоговая инженерная оценка: 4.7 / 10.** Это не приговор функциональности: viewer уже решает реальные задачи. Это оценка того, насколько систему можно безопасно развивать и передавать.

### Пять блокеров, которые надо закрыть первыми

| # | Блокер | Почему blocker |
|---|---|---|
| B1 | **DWG-код, JS, тесты, baseline, schema и `tools/dwg_extract` не отслеживаются git** | В чистом checkout CI не видит ни viewer'а, ни тестов, ни схемы. Все «зелёные» проверки относятся к рабочей копии, а не к репозиторию |
| B2 | **Контракт тихо теряет поля в `for_layout()` и `filter_bbox()`** | `/scene` и `/tiles` теряют `plot_dpi`, layer ACI, реальные `extents`; CTB ByLayer/DPI и fit ломаются не ошибкой, а неверной картинкой |
| B3 | **Rust может выдать NaN/пустую геометрию, Python отвергает всю сцену** | Одна битая сущность/пустой polyline — и весь документ не открывается. Нет fail-soft и диагностики |
| B4 | **HATCH-контур неполный: игнорируются Ellipse/Spline edges и bulge у polyline** | Сложные полигоны, логотипы, изоляция и часть штриховок теряют границы; pattern scale/angle не применяются |
| B5 | **Frontend делает полный redraw и merge без версии layout'а** | 200k сущностей × каждый кадр; старый tile-ответ может домешаться в новый layout, а `slice(-250000)` теряет данные |

---

## 1. Что именно аудировалось

### 1.1 Инвентарь

| Слой | Файлы | Строк |
|---|---|---:|
| Rust sidecar | `tools/dwg_extract/src/lib.rs`, `main.rs`, `scene.rs`, `scene/proxy.rs`, `scene/table.rs` | **2 948** |
| Python DWG domain/application/infra | 20 модулей `dwg*`, `shx*`, `acadctb.py` | **4 350** |
| Python web | `dds_web/bootstrap/dwg.py`, `dds_web/routers/dwg.py` | **385** |
| JS/CSS | `dwg_viewer.js`, `dwg_scene_contract.js`, `dwg_viewer.css` | **1 665** |
| DWG-тесты | 33 файла, включая `tests/dwg`, `test_dwg_scene.py`, smoke | **~1 667** только в перечисленных крупных файлах |

Крупнейшие модули: `scene.rs` — **1 670** строк, `dwg_scene.py` — **492**, `acadctb.py` — **784**, `dwg_viewer.js` — **1 313**.

### 1.2 Фактические проверки на момент аудита

| Проверка | Результат |
|---|---|
| `pytest` unit | 1 395 passed, 5 skipped |
| DWG smoke | 109 passed |
| Rust tests | 9 passed |
| Targeted DWG coverage | 84% (router 72%, SHX enricher 63%) |
| `ruff` / `mypy` | clean, 290 files |
| `lint-imports` | 5 contracts kept, 0 broken |
| `cargo clippy` | 5 warnings |
| App | 127.0.0.1:8151 ready, 10 docs |
| Layout audit | 10 docs / 42 layouts / 0 failures |
| Release | `dist/dds-1.2.13.zip`, verify ok |

Аудит не запускал smoke (он пишет артефакты в рабочую копию); smoke-выводы основаны на коде и уже выполненных прогонах.

---

## 2. Чистота кода

### 2.1 Оценка: 5.5/10

Python-часть выглядит как код, который писали с оглядкой на правила: frozen dataclasses, протоколы, отсутствие `Any` на большинстве границ, `ruff`/`mypy` без ошибок. Rust-часть имеет хорошую идею разделения `scene/proxy/table`, но `scene.rs` остаётся god-модулем. JS-часть — рабочий, но монолитный IIFE.

### 2.2 Сильные стороны

- Доменные модели immutable (`@dataclass(frozen=True)`), что снижает риск случайной мутации.
- Есть явные протоколы: `IDwgSceneExtractor`, `IDwgSceneCache`, `ISceneEnricher`, `IDwgSceneService`, `IPlotStyleService`.
- Rust-структуры типизированы, `SceneArtifact` сериализуется через serde, схема генерируется, а не пишется руками.
- Ошибки в основном имеют доменные типы, а не голый `Exception`.
- Python-модули небольшие: codec 196, service 163, spatial index 79, viewport cache 72.
- В Rust нет `unsafe` и паникующих `unwrap()` в production-путях.

### 2.3 Находки

| ID | Sev | Находка | Факт |
|---|---|---|---|
| CC1 | S2 | `scene.rs` — god-модуль | 1 670 строк; `geometry()` ~358, `extract_scene_file()` 208, `collect()` 118, `transform_entity()` 108 |
| CC2 | S2 | `SceneEntity` собирается в 4 местах, `SceneGeometry` — в 18+ литералах | `scene.rs:983`, `scene/proxy.rs:39`, `scene/table.rs:95`, `:171`; добавление поля = десятки правок |
| CC3 | S2 | Нет builder/converter | dispatch — два больших `match`/`if let`; новый EntityType требует правок в `collect` и `geometry`, иначе молчаливый `unsupported` |
| CC4 | S2 | `dwg_viewer.js` — монолит | 1 313 строк, `_build()` 249 строк, `_drawGeometry()` 137 строк, состояние в одном `STATE` |
| CC5 | S2 | Магические константы и vendor-эвристики в JS | `FP_`-stipple, `1.618`, `0.5`, `96 dpi`, `0.13`, `2000`, `250000`, `50000`; нет конфигурации |
| CC6 | S2 | Версии дублируются в 5 местах | Rust `31`, Python `31`, JS `31` + schema + тестовые литералы; единого generated source нет |
| CC7 | S2 | Rust clippy не чист | 5 warnings: `too_many_arguments` ×2, `unnecessary >=`, `map_or`, `collapsible_if` |
| CC8 | S2 | Vendored `acadctb.py` полностью исключён из lint/type | `# ruff: noqa`, `# mypy: ignore-errors`; 784 строки без проверки |
| CC9 | S3 | Мёртвый/неиспользуемый код | `_GridKey` в spatial index; ветка `EntityType::Table` в `geometry` недостижима; `STATE.meta`, `truncated`, `selectedList` частично мертвы |
| CC10 | S3 | Дубли кэшей/сайдкаров | `file_dwg_scene_cache.py` и `file_dwg_artifact_cache.py`; `subprocess_dwg_extractor.py` и `subprocess_dwg_scene_extractor.py` |
| CC11 | S3 | Error handling | `Result<_, String>` без стадии/пути; `except Exception` в SHX/роутере; `print` вместо логгера; `str(exc)` уходит клиенту |
| CC12 | S3 | Документация/README дрейфует | ADR-036 говорит «hatch/ACIS placeholder», Rust README — старые версии; общие architecture-rules не описывают DWG |
| CC13 | S4 | Смешение языков/терминов | `fill_loops` и `hatch_loops` — одно и то же; `draw_order` не CAD DRAWORDER; `space`/`layout` перекрываются |

### 2.4 Вердикт по чистоте

Код **читаемый и поддерживаемый на уровне Python-домена**, но **не декомпозирован на уровне Rust geometry и JS renderer**. Если добавлять новый тип сущности или новую стратегию заливки, придётся менять несколько больших файлов и синхронизировать версии вручную. Это главный источник будущих регрессий.

---

## 3. Строгость контрактов

### 3.1 Оценка: 4.0/10

Контракт выглядит строгим: версия, frozen dataclass, finite-проверки, уникальные handle, `draw_order`, `clip`, schema generation. На практике строгость **не сквозная**: Rust, Python codec, Python domain, JSON Schema и JS validator проверяют разные подмножества, а часть полей теряется при фильтрации.

### 3.2 Что действительно строго

- `DwgSceneArtifact.__post_init__` проверяет версию, SHA, `paper_unit_mm`, `plot_dpi`, clip ≥3, ACI, duplicate handles, bbox length/finite, geometry kinds и часть инвариантов.
- `FileDwgSceneCache` атомарно пишет JSON (mkstemp/fsync/replace) и проверяет SHA при чтении.
- Схема генерируется из Rust и проверяется тестом на свежесть.
- Cache variant учитывает формат, SHX-каталог, карту шрифтов и содержимое CTB.
- JS `DwgSceneContract` ловит базовые ошибки до рендера.

### 3.3 Критические разрывы

| ID | Sev | Находка | Последствие |
|---|---|---|---|
| C1 | **S1** | `for_layout()` теряет `plot_dpi` и `aci` слоёв | `/scene` и `/tiles` отдают `plot_dpi=96` и слои без ACI; CTB ByLayer/DPI не работают |
| C2 | **S1** | `filter_bbox()` подменяет `extents` запрошенным bbox, а `stats` — двумя ключами | Клиент fit'ит окно запроса, а не лист; статистика экстрактора исчезает |
| C3 | **S1** | `/tiles` строит bbox от полных `scene.extents`, не от `for_layout(layout)` | Для paper layout'ов сетка тайлов не совпадает с системой координат листа |
| C4 | **S1** | Rust не проверяет finite/непустоту большинства геометрий; `serde_json` может отдать `null`/пустой polyline | Python отклоняет **всю** сцену из-за одной сущности; нет fail-soft/diagnostic |
| C5 | S2 | Codec принимает v1/v2 без проверки extractor и штампует текущие 3/31 | Старый/чужой payload молча превращается в «валидный» |
| C6 | S2 | `isinstance(x, int)` пропускает `bool`; `_bbox`/`extents`/`stats` валидируются неполно | `true` может стать версией/счётчиком; `stats=list` даёт `AttributeError`, а не contract error |
| C7 | S2 | `fill_pattern`, `fill_gradient`, `text_layout` принимаются как произвольные `dict` | «Строгий codec» не проверяет их поля; фронтенд получает произвольную структуру |
| C8 | S2 | Schema descriptive, не assertional | Нет `additionalProperties:false`, `enum` для kind/space/units, `minItems`, `const` версии; unknown-поля игнорируются |
| C9 | S2 | `DwgSceneService.query` не соответствует `IDwgSceneService` | В протоколе есть `candidates`, в реализации нет; runtime_checkable этого не ловит |
| C10 | S2 | `DwgSceneArtifact` не валидирует `extents`, `space`, `layer∈layers`, уникальность layout/layer, тип `closed` | Некорректная сцена проходит domain и падает позже/рисуется неверно |
| C11 | S2 | `for_layout` не сохраняет `aci`, `plot_dpi`; `/meta` вручную собирает слои без `aci` | Потеря полей на двух независимых путях |
| C12 | S2 | Версия extractor в Python — константа, не версия бинарника | Skew бинарника/кода не детектируется, пока payload не отклонится |
| C13 | S3 | Нет `deny_unknown_fields`/`validate()`/`TryFrom` в Rust | Десериализованная сцена принимается без проверок |
| C14 | S3 | JS-контракт не проверяет `layers/layouts/extents/paper_unit_mm/plot_dpi`, circle/arc/rect/image, finite clip | Ошибки доходят до canvas как `NaN`/пустой экран |

### 3.4 Вердикт по контрактам

Это **не строгий контракт, а набор хороших намерений**. Самое опасное — не отсутствие проверки, а **тихая потеря полей** (C1–C3): система не падает, но рисует не то. Для production нужен один источник истины (schema/codegen) и тесты на каждое поле, включая layout-фильтрацию и tile.

---

## 4. Архитектура

### 4.1 Оценка: 6.0/10

Направление зависимостей соблюдено: domain не знает infrastructure, application не знает infrastructure, web собирает всё через composition root. Это подтверждается `lint-imports` 5/5. Но архитектура **неоднородна**: Python-слои выглядят как слоистая система, Rust — как один большой scene-модуль, JS — как один IIFE.

### 4.2 Компонентная схема

```mermaid
flowchart TB
  subgraph Browser["Browser"]
    UI["DwgViewer IIFE<br/>Canvas2D + DOM"]:::hot
    JC["DwgSceneContract<br/>runtime validator"]
  end

  subgraph Web["dds_web"]
    R["routers/dwg.py<br/>HTTP + executor/timeout"]:::hot
    D["DocumentDeps"]
    B["bootstrap/dwg.py<br/>composition root"]
  end

  subgraph App["dds_core.application"]
    S["DwgSceneService"]
    V["Viewport LRU"]
    I["Spatial grid"]:::hot
    E["ShxTextService"]
  end

  subgraph Domain["dds_core.domain"]
    M["DwgSceneArtifact<br/>frozen contract"]:::hot
    P["IDwg* protocols"]
  end

  subgraph Infra["dds_core.infrastructure"]
    FC["FileDwgSceneCache"]
    SC["SubprocessDwgSceneExtractor"]
    CO["dwg_scene_codec"]
    CT["acadctb / PlotStyle"]
    SH["SHX reader"]
  end

  subgraph Rust["Rust sidecar"]
    RS["scene.rs<br/>collect/transform/clip"]:::hot
    RP["scene/proxy.rs"]
    RT["scene/table.rs"]
    AC["acadrust 0.6.9"]
  end

  UI --> JC
  UI --> R
  R --> D
  R --> S
  B --> S
  B --> FC
  B --> SC
  B --> CT
  B --> E
  S --> M
  S --> V
  S --> I
  S --> E
  S --> FC
  SC --> RS
  RS --> RP
  RS --> RT
  RS --> AC
  CO --> M
  FC --> CO
  SH --> E
  CT --> B

  classDef hot fill:#ffe1e1,stroke:#c62828,stroke-width:2px;
```

Красным отмечены точки, где аудит видит основной риск: HTTP-слой с бизнес-таймаутом, spatial grid без границ, Rust scene god-модуль, JS-монолит, контракт без сквозной проверки.

### 4.3 Последовательность открытия сцены

```mermaid
sequenceDiagram
  autonumber
  participant U as Browser
  participant API as FastAPI /dwg
  participant S as DwgSceneService
  participant C as FileDwgSceneCache
  participant X as Rust sidecar
  participant E as SHX enricher
  participant F as Frontend

  U->>API: GET /documents/{id}/dwg/meta
  API->>API: resolve_native_file
  API->>S: extract(path)
  S->>S: stat + SHA
  S->>C: get(sha)
  alt cache hit
    C-->>S: artifact
  else cache miss
    S->>X: --scene --input --max-entities
    X-->>S: scene JSON
    S->>S: scene_from_payload
  end
  S->>E: enrich(artifact)
  E-->>S: artifact + text_paths
  S-->>API: meta
  API-->>U: layouts/layers/extents
  U->>API: GET /scene?layout=Layout1&limit=200000
  API->>S: query(scene, layout, bbox=None, limit)
  S->>S: for_layout + filter + limit
  S-->>API: payload
  API-->>F: JSON [scene]
  F->>F: contract.assertScene + fit
  F->>API: GET /scene?min_x=... (visible window)
  API-->>F: merged entities
  F->>F: full redraw
```

### 4.4 Архитектурные находки

| ID | Sev | Находка | Последствие |
|---|---|---|---|
| A1 | S2 | Два параллельных стека: `DwgExtractionService` (текст) и `DwgSceneService` (viewer) дублируют политику hash/cache/lock | Разная обработка лимитов/ошибок; сложнее сопровождать |
| A2 | S2 | Веб-слой принимает бизнес-решения: executor, таймаут 180 c при лимите 120 c, HTTP-маппинг | Таймаут не отменяет subprocess; осиротевший extraction держит per-SHA lock |
| A3 | S2 | `DocumentDeps` разросся до 20+ полей; `resolve_native_file(ctx: Any)` | Скрытые зависимости, сложное тестирование |
| A4 | S2 | Composition root возвращает конкретные infra-классы, хотя docstring обещает протоколы | Подмена в тестах/альтернативный sidecar затруднены |
| A5 | S2 | `scene.rs` совмещает модели, dispatch, transform, clip, stats, limits | Любая новая геометрия/правило — правка god-модуля |
| A6 | S2 | JS: UI, сеть, состояние, поиск, рендер в одном IIFE | Нет unit-тестов, сложно менять один аспект |
| A7 | S2 | ADR-036 описывает viewer как Phase C/tiles Phase D, но фактический контракт ушёл вперёд (v3/31, spatial, CTB, NURBS) | Документация не является источником истины |
| A8 | S2 | DWG не описан в общих architecture-rules; ADR-034/035/036 не обновлены под текущие ограничения | Новый разработчик не видит границ и известных компромиссов |
| A9 | S3 | `acadctb.py` — vendored-модуль, выключенный из lint/type | Дрейф качества и скрытые ошибки парсера |
| A10 | S3 | `_indexes` мутируется без lock в `_index_for` | Гонка при параллельных tile-запросах |

### 4.5 Вердикт по архитектуре

**Каркас правильный, но границы не выдержаны.** Python-слои можно развивать; Rust/JS требуют декомпозиции. Отдельная проблема — **отсутствие актуального ADR/документации**: архитектура живёт в коде, а не в решениях.

---

## 5. Алгоритмы обработки данных

### 5.1 Оценка: 5.0/10

Алгоритмы покрывают большую часть базового CAD, но в нескольких местах корректность зависит от предположений (выпуклость, прямоугольность, наличие bbox), которые не проверяются.

### 5.2 Rust: извлечение сцены

```mermaid
flowchart LR
  DWG["DWG bytes"] --> READ["DwgReader<br/>+ SHA + version"]
  READ --> LAY["layouts + layers"]
  LAY --> COL["collect per block"]
  COL --> INS["Insert explode"]
  COL --> PRX["proxy.rs"]
  COL --> TBL["table.rs"]
  COL --> DIM["Dimension block"]
  COL --> GEO["geometry()"]
  GEO --> SPL["Spline de Boor"]:::ok
  GEO --> HAT["Hatch loops + pattern"]:::hot
  GEO --> TXT["Text/MText"]
  COL --> PV["paper viewports"]
  PV --> TR["transform + clip"]:::hot
  TR --> ORD["draw_order + unique handles"]:::hot
  ORD --> LIM["truncate/limits"]
  LIM --> ST["extents/stats"]
  ST --> JSON["SceneArtifact JSON"]
  classDef hot fill:#ffe1e1,stroke:#c62828,stroke-width:2px;
  classDef ok fill:#e3f2e3,stroke:#2e7d32;
```

**Сильные места**

- NURBS/de Boor реализован корректно для валидных данных; есть тест line + rational arc.
- Viewport transform/clip выделен, clip-полигоны отдаются в entity `clip`.
- Dimension разворачивается через anonymous block; Leader даёт polyline; Wipeout поддерживает inverted.
- Proxy/Table вынесены в отдельные модули.

**Проблемы**

| ID | Sev | Находка | Влияние |
|---|---|---|---|
| AL1 | **S1** | Finite/empty-инварианты не проверяются почти нигде: points, center/radius, anchors, pattern dashes, spline samples, proxy bbox | NaN/∞/пустой polyline → Python reject всей сцены |
| AL2 | **S1** | `clip_segment_polygon` берёт min/max пересечений; для concave clip и для «вышел-вернулся» включает внешние участки | Линии/полилинии рисуются за границей viewport |
| AL3 | **S1** | `clip_polyline_polygon` теряет closing segment (`windows(2)`) и не сохраняет разрывы | Замкнутые контуры/разрывы искажаются |
| AL4 | **S1** | HATCH `fill_loops` обрабатывает только Line/Polyline/CircularArc; Ellipse/Spline edges и bulge polyline игнорируются | Сложные полигоны/логотипы/изоляция теряют границы |
| AL5 | **S1** | `pattern.scale`/`pattern.angle` извлекаются, но JS их не применяет; JS stipple включается по имени `FP_` | Vendor-паттерны и нестандартный scale/angle рендерятся неверно |
| AL6 | **S2** | `contains()` до transform проверяет только 2 угла bbox; при twist это не AABB | Ложное отсечение видимой геометрии |
| AL7 | **S2** | `extents` смешивает model и paper; layer counts/extents считаются до truncation | Fit/счётчики не соответствуют payload |
| AL8 | **S2** | `draw_order` = индекс массива; `SortEntsTable` не читается | Z-order не CAD, а порядок обхода; wipeout/перекрытия могут быть неверными |
| AL9 | S2 | Handle-дедупликация суффиксами `#N` нестабильна между запусками и в худшем случае O(n²) | Кэш/диффы/выделение нестабильны |
| AL10 | S2 | `max_entities` проверяется только на верхнем цикле; `collect`/proxy/table могут добавить неограниченно | Hard cap не гарантирует память |
| AL11 | S3 | Нет лимитов на вершины polyline/loops/pattern lines/текст | DoS на больших/битых файлах |
| AL12 | S3 | `clip_loop_polygon` — Sutherland–Hodgman для **выпуклого** clip; viewport LWPOLYLINE может быть concave | Заливки обрезаются неверно |
| AL13 | S3 | Proxy использует `CadDocument::new()` для цвета; ByLayer/ByBlock теряются; transform не масштабирует radius/angles/text height | Цвет/геометрия proxy неверны |
| AL14 | S3 | Table игнорирует borders/background/styles, центр/right text; block-cell — `[BLOCK]` | Штампы/таблицы выглядят приблизительно |
| AL15 | S3 | NURBS сэмплируется равномерно по параметру, 32..256, без arc-length | Длинные/изломанные кривые могут быть грубыми |

### 5.3 Python: query/cache/tiles

```mermaid
flowchart TB
  Q["query(artifact, layout, bbox, limit)"] --> V{"viewport LRU"}
  V -->|hit| OUT["payload"]
  V -->|miss| FL["for_layout(layout)"]:::hot
  FL --> IDX["spatial grid"]:::hot
  IDX --> CAND["candidates"]
  CAND --> FIL["filter_bbox + sort + limit"]:::hot
  FIL --> STATS["stats/extents"]:::hot
  STATS --> V
  V --> OUT
  OUT --> HTTP["/scene or /tiles"]
  classDef hot fill:#ffe1e1,stroke:#c62828,stroke-width:2px;
```

| ID | Sev | Находка | Влияние |
|---|---|---|---|
| AL16 | **S1** | Tile bbox считается от полных extents, не от layout | Пустые/чужие тайлы |
| AL17 | **S1** | `for_layout` теряет `plot_dpi`/layer ACI; `filter_bbox` теряет extents/stats | Тихая порча контракта |
| AL18 | **S1** | Spatial grid без ограничения ячеек; при вырожденных extents/огромном bbox — миллионы ячеек | OOM/зависание |
| AL19 | S2 | Per-tile: SHA файла + JSON.parse всей сцены + валидация всех entity | Доминирующая latency; индексы не спасают от parse |
| AL20 | S2 | Byte-LRU оценивает только длину строк, не points/paths/loops | Лимит 64 MB не работает |
| AL21 | S2 | `filter_bbox` сортирует всех кандидатов, нет cursor/offset | Хвост недостижим, сортировка O(n log n) |
| AL22 | S3 | `query` cache miss инкрементится даже при отключённом кэше; precision float в ключе | Метрики/попадания вводят в заблуждение |
| AL23 | S3 | SHX-парсер: рекурсия code 7 без depth-limit, нет лимита размера, имя шрифта не проверяется на path traversal | DoS/безопасность |

### 5.4 Frontend: render

```mermaid
flowchart LR
  OPEN["open(docId)"] --> META["GET /meta"]
  META --> FULL["GET /scene limit=200k"]:::hot
  FULL --> CONTRACT["assertScene"]
  CONTRACT --> FIT["fit + rAF"]
  FIT --> FILTER["filter: visible + bbox"]
  FILTER --> SORT["sort draw_order"]:::hot
  SORT --> DRAW["drawEntity"]
  DRAW --> CLIP["entity.clip / viewport clip"]
  CLIP --> GEOM["fill/hatch/text/spline"]
  PAN["pan/zoom"] --> RAF["_draw rAF"]
  RAF --> FILTER
  PAN --> VIS["_scheduleVisible 220 ms"]
  VIS --> MERGE["GET bbox + merge"]:::hot
  MERGE --> FILTER
  classDef hot fill:#ffe1e1,stroke:#c62828,stroke-width:2px;
```

| ID | Sev | Находка | Влияние |
|---|---|---|---|
| AL24 | **S1** | Full redraw: filter+sort+draw всех до 250k сущностей каждый кадр | Низкий FPS, лаги pan/zoom |
| AL25 | **S1** | Нет Path2D/OffscreenCanvas/кэша геометрии; каждый polyline/loop пересобирается | CPU/GC |
| AL26 | **S1** | Merge не удаляет ушедшие сущности и режет `slice(-250000)` по порядку ключей | Потеря данных/рост памяти |
| AL27 | **S1** | Старый tile-ответ может прийти после `_setLayout` и домешаться в новый layout | Смешение layout'ов |
| AL28 | **S1** | Hatch O(lines × segments) каждый кадр; stipple по имени `FP_` — vendor-эвристика | Тормоза/неверная штриховка |
| AL29 | S2 | Hit-test только по bbox, не по геометрии; выбор минимальной площади, не topmost | Неверное выделение |
| AL30 | S2 | CTB применяется только при `plotStyle==="ctb"`, ACI 0=BYBLOCK трактуется как BYLAYER, lineweight через `plot_dpi` | CTB неполный |
| AL31 | S2 | Нет loading/cancel/retry; ошибка layout оставляет новый `STATE.layout` при старой сцене | Путаница состояния |
| AL32 | S2 | `resize` слушатель `{once:true}`; нет ResizeObserver | После одного resize canvas не перестраивается |
| AL33 | S3 | Inverted wipeout для model захардкожен `#0b1220`, не следует теме | Тёмные маски в светлой теме |
| AL34 | S3 | `measureText` каждый кадр; нет кэша метрик | Текст тормозит |

### 5.5 HATCH/SPLINE pipeline

```mermaid
flowchart TB
  H["HATCH paths"] --> E{"BoundaryEdge"}
  E -->|Line| L["points"]
  E -->|Polyline| P["vertices<br/>bulge ignored"]:::hot
  E -->|CircularArc| A["24 samples"]
  E -->|Ellipse/Spline| X["ignored"]:::hot
  L --> LOOP["fill_loops"]
  P --> LOOP
  A --> LOOP
  X --> LOOP
  LOOP --> G["geometry.kind=fill"]
  PAT["HatchPattern<br/>name/scale/angle/lines"] --> JS["JS pattern renderer"]:::hot
  JS --> DASH["dashes / _canvasDash"]
  JS --> STIP["FP_* stipple"]:::hot
  SPL["SPLINE control/knots/weights"] --> DB["de Boor"]:::ok
  DB --> POLY["polyline scene"]
  classDef hot fill:#ffe1e1,stroke:#c62828,stroke-width:2px;
  classDef ok fill:#e3f2e3,stroke:#2e7d32;
```

### 5.6 Профиль стоимости (факты)

| Сценарий | Факт |
|---|---|
| SDD-001 Layout1 `/scene?limit=200000` | ~5.97 MB JSON, 0.43 s (cache hit), gzip ~0.88 MB |
| SDD-004 Layout1 | ~1.80 MB, 0.20 s |
| SDD-005 Model | ~0.44 MB, 0.45 s |
| App metrics после audit | extract cache hits 102/misses 10, query hits 12/misses 87, entities returned 265 705 |
| Full unit suite | 1 395 tests / ~56 s |
| Smoke | 109 tests / ~95 s |
| Targeted DWG coverage | 84% (router 72, SHX enricher 63) |

Вывод: **JSON+gzip приемлем для 10 демо-документов**, но per-tile parse и full redraw не масштабируются на 200k/4.5M entities, заявленные в ADR-036.

---

## 6. Полнота реализации

### 6.1 Оценка: 3.5/10

Viewer закрывает базовый просмотр и часть CAD-геометрии, но не является CAD-complete. Ниже — честная матрица.

| Категория | Поддержано | Частично | Отсутствует |
|---|---|---|---|
| Примитивы | LINE, LWPOLYLINE, POLYLINE2D/3D (XY), CIRCLE, ARC, TEXT, MTEXT | HATCH, SPLINE (NURBS→polyline), LEADER, WIPEOUT, TABLE | ELLIPSE, SOLID, FACE3D, MLINE, MULTILEADER, REGION, MESH, RAY/XLINE, POINT, HELIX, 3D SURFACE |
| Блоки | INSERT explode | атрибуты/ByBlock/ByLayer inheritance | ATTRIB в scene, MINSERT, dynamic block properties |
| Размеры | DIMENSION anonymous block | tolerance/prefix/suffix/`<>`/style | полноценный dimension engine |
| Ссылки | — | — | XREF, PDF/DWF/DGN underlay, OLE/IMAGE pixels |
| Fill/hatch | solid/pattern, even-odd, inverted wipeout | pattern scale/angle, dashes, stipple heuristic | full hatch boundaries, islands/associativity, gradient modes |
| Table | cells/merged ranges/borders | text alignment, backgrounds/styles | table style engine |
| CTB/STB | ACI styles, ByLayer fallback | ByLayer after for_layout broken, STB UI absent | full plot style per viewport, transparency/line types |
| DPI | `DDS_PLOT_DPI`, lineweight | UI DPI selection | print/export DPI |
| Layers | visibility/opacity/isolate | per-viewport freeze/override, plottable | full layer states |
| UI | fit/zoom/pan/ruler/select/props/layers/search | loading/cancel/export/mobile | full a11y, export, search navigation |
| API | meta/scene/tiles/plotstyles/metrics | pagination/cursor, ETag | official binary wire, auth granularity |

### 6.2 Что важно для пользователя

- Просмотр реальных 10 документов/42 layout'ов проходит.
- Штампы, подписи (SPLINE), логотипы, базовые hatch, CTB, SHX — работают после серии фиксов.
- Но **XREF/underlay/raster** — типичные источники сканов/подложек — не отображаются.
- **ELLIPSE/SOLID** молча `unsupported`: часть геометрии просто исчезает без индикатора.
- Нет **loading/error/truncated** индикатора: пользователь не знает, что сцена обрезана/таймаут.
- Нет **export/print**.

### 6.3 Вердикт по полноте

Это **viewer 60–70% типового архитектурного DWG**, но не «CAD completeness». Для инженерного просмотра достаточно; для замены PDF/чертежа — нет.

---

## 7. Тесты, observability, delivery

### 7.1 Оценка: 4.5/10

Сильная сторона: тестов много, они быстрые, unit-часть зелёная, архитектурные гейты проходят. Слабая: **всё DWG-хозяйство не в git**, а smoke-тесты часто проверяют baseline, а не семантику.

### 7.2 Факты

| Проверка | Результат |
|---|---|
| DWG unit (запрошенный набор) | 66 collected: 61 passed, 5 skipped |
| Все DWG unit | 102 passed, 5 skipped |
| Smoke | 109 passed |
| Rust | 9 passed |
| Targeted coverage | 84% (router 72%, SHX 63%) |
| CI | ruff, mypy, lint-imports, coverage 80/68, bundle; **нет cargo test**, нет schema payload validation |
| Git | `git ls-files` не содержит `tools/dwg_extract`, `dwg_viewer.js`, `test_dwg_viewer.py`, `schemas/`, baselines |

### 7.3 Находки

| ID | Sev | Находка |
|---|---|---|
| T1 | **Critical** | DWG-код/тесты/baseline/schema/JS untracked: чистый checkout не соберёт viewer и не запустит DWG-тесты |
| T2 | High | 5 probe-тестов skip из-за дефолтного пути `tools/dwg_probe/target/release`, хотя бинарь есть в `.dwg-research/target/release` |
| T3 | High | `Pillow` не объявлен в requirements-dev; baseline-файлы untracked; baseline-тесты могут падать `FileNotFoundError` |
| T4 | High | 4 smoke-теста — только pixel-diff с фиксированными `wait_for_timeout`; нет DOM/семантики |
| T5 | High | Нет JS unit-тестов для 1313 строк viewer; contract-тесты не покрывают negative/merge/race |
| T6 | High | Rust tests не в CI; schema freshness skip при отсутствии binary |
| T7 | S2 | Per-module coverage: router 72%, SHX 63%; глобальный coverage gate это скрывает |
| T8 | S2 | Smoke мокает DWG API (`page.route`) → нет e2e с sidecar/CTB/SHX |
| T9 | S2 | Фиксированный порт 8765, session server, retry ×3 маскирует flaky |
| T10 | S3 | `test_dwg_scene.py` использует магические версии 3/31 в 10 местах |
| T11 | S3 | Нет тестов на C1/C2/C3/C5/C10/C11, G1 grid OOM, G5 bytes, P4 timeout |

### 7.4 Почему это важнее алгоритмов

Если завтра сделать clean clone:
- не будет `dwg_viewer.js`;
- не будет `tools/dwg_extract`;
- не будет `schemas/dwg_scene.schema.json`;
- не будет smoke baselines;
- CI не запустит ни одного DWG-теста.

Поэтому **delivery score 2/10**, независимо от качества алгоритмов.

---

## 8. Точки оптимизации

Приоритеты: **P0** — блокер поставки/корректности, **P1** — production hardening, **P2** — развитие.

| ID | P | Область | Действие | Impact | Effort/Risk |
|---|---|---|---|---|---|
| O1 | P0 | Delivery | Добавить в git весь DWG-код, JS, schema, tests, baselines; включить cargo test/schema в CI | Включает все гейты | низкий |
| O2 | P0 | Contract | Исправить `for_layout`: сохранять `aci`, `plot_dpi`, `extents`, `stats`; тесты на каждый layout | Устраняет C1/C2 | низкий |
| O3 | P0 | Tiles | Считать tile bbox от `for_layout(layout).extents` | Устраняет пустые/чужие тайлы | низкий |
| O4 | P0 | Rust | finite/empty validation + fail-soft per entity с diagnostic, а не reject всей сцены | Устраняет B3 | средний |
| O5 | P0 | HATCH | Поддержать Ellipse/Spline edge и bulge polyline; применить `pattern.scale`/`angle`; убрать vendor stipple | Сложные полигоны/логотипы | высокий |
| O6 | P1 | Clip | Исправить closed segment/разрывы; concave/multi-interval clip; viewport freeze | Корректность paper | средний |
| O7 | P1 | Cache | In-memory artifact LRU по SHA; убрать hash/JSON.parse на каждый tile | ×10–100 latency | низкий |
| O8 | P1 | Spatial | Ограничить число ячеек/entity, fallback на линейный скан, не индексировать bbox=None | DoS | низкий |
| O9 | P1 | Frontend | Path2D/OffscreenCanvas, 2 canvas (static/overlay), Map вместо объектов, LOD во время pan | FPS ×N | средний |
| O10 | P1 | Frontend | Единый layout-token, abort старого sceneController, LRU merge вместо slice | Нет смешения layout/потери данных | средний |
| O11 | P1 | API | Таймаут из `DwgLimits`, отменяемый subprocess, 413/422/500/504, не отдавать stderr клиенту | Надёжность/безопасность | средний |
| O12 | P1 | Schema | Один source of truth (Rust schema → codegen Python/JS), `additionalProperties:false`, required, enum/minItems, payload validation | Устраняет дрейф | высокий |
| O13 | P1 | Cache | Общий atomic JSON cache, GC старых версий/вариантов, version check на cache-hit | Диск/корректность | низкий |
| O14 | P1 | SHX | Лимит размера, allowlist пути, depth-limit code 7, byte-LRU | DoS/security | низкий |
| O15 | P1 | Tests | Negative contract, merge/race, SHX, router errors, Rust CI, e2e sidecar | Регрессии | средний |
| O16 | P2 | API/UI | Pagination/cursor, loading/truncated/error UI, export PNG/PDF, ResizeObserver, a11y | UX/масштаб | средний |
| O17 | P2 | Geometry | ATTRIB, XREF/MINSERT, ELLIPSE/SOLID/MLINE/MLDR, table styles, CTB full | CAD completeness | высокий |
| O18 | P2 | Architecture | ADR/architecture-rules, split JS modules, builder for SceneEntity, merge dual extraction stacks | Сопровождаемость | высокий |
| O19 | P2 | Observability | Per-doc metrics, cache bytes/evictions, extraction durations, payload bytes, tile hit rate | Эксплуатация | низкий |
| O20 | P2 | Wire | Binary/columnar (MessagePack/quantized arrays) вместо JSON+gzip для больших сцен | Трафик/CPU | высокий |

### 8.1 Диаграмма горячего пути с оптимизациями

```mermaid
flowchart LR
  A["/scene request"] --> B["resolve + SHA"]:::hot
  B --> C["artifact cache?"]:::ok
  C -->|miss| D["subprocess extract"]:::hot
  C -->|hit| E["for_layout"]
  D --> E
  E --> F["spatial candidates"]:::hot
  F --> G["filter/sort/limit"]:::hot
  G --> H["payload + gzip"]
  H --> I["browser parse"]:::hot
  I --> J["contract + fit"]
  J --> K["full redraw"]:::hot
  K --> L["visible merge"]:::hot
  L --> K

  O2["O2 preserve fields"] -.-> E
  O3["O3 layout tile extents"] -.-> F
  O7["O7 in-memory artifact LRU"] -.-> C
  O8["O8 bounded grid"] -.-> F
  O9["O9 Path2D/overlay"] -.-> K
  O10["O10 layout token/LRU"] -.-> L
  O12["O12 schema codegen"] -.-> J
  classDef hot fill:#ffe1e1,stroke:#c62828,stroke-width:2px;
  classDef ok fill:#e3f2e3,stroke:#2e7d32;
```

---

## 9. План исправлений

### P0 — «можно передавать» (1–2 дня)

1. **O1** — tracked DWG tree, tests, baselines, schema, JS; CI cargo/schema.
2. **O2** — `for_layout` fields; tests per layout.
3. **O3** — tile bbox from layout extents.
4. **O4** — Rust finite/empty guard + diagnostics.
5. **T2/T3** — probe path, Pillow, baseline asserts.

### P1 — «можно масштабировать» (1–2 недели)

1. **O5** — hatch boundary completeness + scale/angle.
2. **O6** — clip correctness.
3. **O7/O8/O9/O10** — artifact cache, bounded grid, frontend render, layout race.
4. **O11/O12/O13/O14** — timeouts/API/schema/cache GC/SHX.
5. **O15** — negative/race/Rust/e2e tests.

### P2 — «CAD completeness» (2–6 недель)

- O17: ATTRIB/XREF/underlay/raster/ellipse/solid/table styles.
- O18: decomposition/ADR.
- O19/O20: observability/wire.

---

## 10. Итог

**Сильные стороны:** рабочая end-to-end цепочка, хороший Python-каркас, immutable-контракт, sidecar-изоляция, кэш по SHA, NURBS, реальные тесты и 42 layout'а без падений.

**Главный вывод:** viewer уже можно показывать и использовать, но **нельзя считать production-ready**. Самые опасные проблемы не в том, что «чего-то не хватает», а в том, что система **тихо теряет поля и геометрию**, а её код и тесты **не находятся в репозитории**. Сначала O1–O4, затем O5–O10, только потом расширять CAD-полноту.

**Независимые оценки:** clean code 5.5 · contracts 4.0 · architecture 6.0 · algorithms 5.0 · completeness 3.5 · tests 4.5 · delivery 2.0 · **overall 4.7/10**.
