# Phase 0 — UI stabilization: отчёт

Дата: 2026-12-04  
Статус: **выполнено**, готово к Phase 1.

## Задачи фазы

| Задача | Статус |
|---|---|
| Убрать VIEWPORT outline | done |
| Тонкая ГОСТ-рамка (0.13 мм) | done |
| Screenshot regression title/table | done |
| Проверка всех layout на demo-наборе | done |
| Smoke 102+ | done (103) |

## Изменения

- `dds_web/static/js/dwg_viewer.js`:
  - `VIEWPORT` не рисуется (`kind === "VIEWPORT"` skip);
  - proxy-рамка рисуется с lineweight `0.13`;
  - page-extents clip для paper.
- `tests/smoke/test_dwg_viewer.py`:
  - `test_dwg_paper_frame_visual_regression`;
  - baseline `tests/smoke/baselines/dwg-paper.png`.

## Layout audit

`reports/dwg-viewer-text-plan-2026-12-03/layout-audit.json`:

```text
documents  10
layouts    42
failures   0
```

Все layout открываются через API. Три paper layout пустые/почти пустые
в исходном DWG:

- `SDD-001-0 / Layout2` — 1 entity (пустой viewport);
- `SDD-003-0 / Layout2` — 0 entities;
- `SDD-005-0 / Layout2` — 0 entities.

Это не ошибка viewer: в source layout нет содержимого.

## Проверки

```text
unit              1379 passed, 5 skipped
smoke             103 passed
Rust               6 passed
ruff / mypy / lint clean
bundle             актуален
app                127.0.0.1:8122 ready
```

## Критерии выхода

- [x] нет VIEWPORT outline на paper screenshots;
- [x] ГОСТ-рамка тонкая;
- [x] screenshot regression для paper;
- [x] 42/42 layout без ошибок API;
- [x] smoke >= 102.

## Следующая фаза

Phase 1 — Scene contract v2: optional `aci`, `font`, `clip`,
`hatch_loops`, `text_paths`, version/cache invalidation.
