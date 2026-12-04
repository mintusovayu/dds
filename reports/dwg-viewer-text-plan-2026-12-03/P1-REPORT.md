# P1 — декомпозиция и типы

Дата: 2026-12-04  
Статус: **ядро P1 выполнено**, JS остаётся IIFE (осознанно).

## 1. Rust: декомпозиция scene

`scene.rs` уменьшен с 1679 до 1420 строк.

Вынесены модули:

```text
tools/dwg_extract/src/scene/proxy.rs   308 строк
tools/dwg_extract/src/scene/table.rs   223 строки
```

`scene.rs` теперь:

- layout/model/paper orchestration;
- SceneArtifact;
- viewport transform/clip;
- hatch/proxy dispatch;
- schema command.

`collect_proxy`/`collect_table` доступны как `pub(super)`.
`bbox_of_points`, `color_hex` — `pub(super)` helpers.

## 2. Python: typed ports

Добавлены Protocols:

```text
ISceneEnricher
IDwgSceneService
IPlotStyleService
IShxFontReader
IPlotStyleLoader
```

Убраны `Any`/`getattr`:

- `DwgSceneService(text_renderer: ISceneEnricher | None)`;
- `ShxTextService(reader: IShxFontReader)`;
- `PlotStyleService(loader: IPlotStyleLoader)`;
- `DocumentDeps.dwg_scene_service: IDwgSceneService | None`;
- `DocumentDeps.plot_style_service: IPlotStyleService | None`;
- router `_service` больше не `getattr`;
- `/dwg/plotstyles` typed.

## 3. JS: runtime contract + JSDoc types

Добавлен:

```text
dds_web/static/js/dwg_scene_contract.js  135 строк
```

Содержит:

- JSDoc typedefs SceneEntity/SceneClip/ScenePoint;
- `formatVersion = 3`, `extractorVersion = 24`;
- `geometryKinds`;
- `entityError`;
- `sceneError`;
- `assertScene` — unique handles, finite bbox/points, geometry invariants.

Viewer вызывает `assertScene` в `_setLayout`.

Модуль включён в `dds-core.bundle.js` перед viewer.

## 4. Tests

```text
unit              1394 passed, 5 skipped
smoke             107 passed
Rust               8 passed
ruff / mypy / lint clean
bundle             актуален
app                127.0.0.1:8142  ready
layout audit       10 docs / 42 layouts / 0 failures
```

## 5. Release

```text
dist/dds-1.2.5.zip
sha256 fe4aaadf8aeb23b0d1079b78f81b3b0a97a52bd1ce5e2592ffa7eefcfa4b122f
manifest e5c2f89fb1005338879ef0f28581c108533636f2ca08bb46cd465c0cd9d82582
verify ok
```

## 6. Ограничения P1

- `dwg_viewer.js` остаётся IIFE ~1200 строк; полноценный ES/TS split
  не выполнен, вынесен только contract.
- `SceneEntityBuilder` не внедрён; Rust literals остаются в scene.rs.
- Schema → Python/TS codegen не автоматизирован.
- Hatch/SHX advanced refinements не входили в этот инкремент.
- Content hashes и polygon clip — из P0.1.

## 7. Следующий шаг

P2: server tiles/R-tree, binary/columnar wire, caches/metrics,
incremental Canvas; затем P3 CAD completeness.
