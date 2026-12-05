# DWG viewer — независимый аудит цикла 10

Дата: 2026-12-05  
Объект: `dds_core`, `dds_web`, `tools/dwg_extract`, тесты, CI, delivery.

## 1. Доказательная база

Проверено на текущем HEAD `85681df` + `5120466`:

```text
local unit        1424 passed
local smoke       111 passed
Node               17 passed
Rust               12 passed
ruff/mypy          clean
clean worktree     1382 passed, 12 skipped
clean smoke        107 passed
bundle             fresh
```

Компонентные проверки:

- реальный `210-PLN`: extents/bbox валидны, unsupported не клонируется в paper;
- CTB smoke: red ACI 1, baseline перегенерирован;
- `viewportClip`/renderer: Node regression + paper smoke;
- legacy scene v1/v2: parametrized reject test;
- DWG text: production service/API + startup auto-index + FTS triggers;
- tiles: Node-тест planning + browser smoke tile request;
- search: DWG document-grouped pagination + exact total page.

## 2. Независимые оценки

### Чистота кода — 6.2/10

Плюсы: строгий codec, отдельный tile-plan модуль, тесты, меньше дублей.
Минусы: `dwg_viewer.js`/`search.js` остаются крупными; часть legacy/QA-скриптов не отделена; есть высокая когнитивная нагрузка.

### Строгость контрактов — 6.8/10

Плюсы: scene v3 strict, unknown-field checks, legacy reject, typed API, tile payload.
Минусы: tile payload не имеет отдельной schema; `pages[].page_number=0` для всех DWG-хитов; merged total приблизительный.

### Архитектура — 7.1/10

Плюсы: tile planning вынесен; sidecar/application/infrastructure разделены; corpus tools отделены.
Минусы: viewer-состояние и загрузка сцены всё ещё в одном модуле; app/target delivery не формализован как единый pipeline.

### Алгоритмы — 6.8/10

Плюсы: guard’ы углов/de Boor, min_span, tile LOD, bbox sanitization, MLeader/table.
Минусы: hatch/table/font fidelity не проверены эталоном AutoCAD; concave/3D/proxy не закрыты; corpus-level unknown/unsupported остаётся.

### Полнота — 7.2/10

Плюсы: viewer, meta/scene, text index, search, layers, CTB, MLeader, table, tiles.
Минусы: XREF/underlay/raster/3D/ACIS/часть proxy; DWG merge total; SHX/font fidelity.

### Тесты — 7.5/10

Плюсы: 111 smoke, tile browser test, Node 17, Rust 12, clean checkout.
Минусы: нет AutoCAD-oracle; corpus sweep не является гейтом; tile test синтетический; реальный CI не запускался.

### CI — 5.5/10

Плюсы: workflow содержит unit/coverage/Rust/Node/bundle/full smoke.
Минусы: workflow не в `origin/main`; push не выполнялся; реальный GitHub run отсутствует.

### Delivery — 2.5/10

Плюсы: release/DB deploy отработаны вручную на target.
Минусы: нет origin/main, нет push, нет воспроизводимого Linux/Windows release pipeline, target-состояние зависит от ручных действий.

## 3. Blocker/high статус

| ID | Статус |
|---|---|
| B1 extents/bbox | **closed** |
| B2 CTB redraw | **closed** |
| B3 payload/LOD | **closed for code**: tiles/min_span + tests; остаточная производительность |
| B4 text index | **closed for code**: API/startup/CLI; full corpus index не завершён |
| B5 viewport clip | **closed** |
| H-6 legacy | **closed** |
| H-FTS triggers | **closed** |
| B6 delivery | **open** |
| DWG merge total | **open, approximate** |
| AutoCAD fidelity | **not measured** |
| XREF/underlay/raster/3D | **out of scope** |

## 4. Итог

Цель **не достигнута**: ни один из пяти критериев не ≥8/10, B6 открыт,
реальный CI не подтверждён. Код-гейты локально зелёные, но это не то же
самое, что цель.

Следующий цикл должен быть либо:

1. **code-quality**: delivery/push, merge total, table/hatch/font, CI run;
2. **fidelity**: corpus/autocad oracle по отдельной методике.

Смешивать их в одном score нельзя.
