# DWG viewer — цикл исправлений 3

Дата: 2026-12-05  
Коммит: `c93c8a4 feat(dwg): auto-index pending text and bound initial scene payload`

## 1. Продвинуто

| ID | Результат | Проверка |
|---|---|---|
| B4 | Автоматическая индексация pending DWG-текста при старте (до 100 документов) через `native_refresh_task`; endpoint остаётся | В demo DB: 10/10 документов `extractor_version=4`, 9666 units/FTS |
| B3 | initial layout: `min_span` по extents/viewport + limit 50k; `filter_bbox(None, min_span)` keeps text; LOD on drag | tests; smoke |
| B4 | MLeader text + table production path (цикл 2) | SDD-004 136 units |
| Tests | `min_span` regression; indexing pending; clean checkout | tests |
| CI | smoke-dwg job + path filters | YAML; local 110/106 smoke |

## 2. Проверки

```text
local unit        1420 passed
local smoke       110 passed
Node               14 passed
Rust               11 passed
ruff/mypy          clean
clean worktree     1378 passed, 12 skipped
clean smoke        106 passed
app                127.0.0.1:8169 ready
layout audit       10 docs / 42 layouts / 0 failures
release            1.2.38
```

## 3. Переоценка

| Критерий | Цикл 2 | Цикл 3 |
|---|---:|---:|
| Чистота кода | 5.4 | **5.5** |
| Строгость контрактов | 6.1 | **6.3** |
| Архитектура | 5.7 | **6.1** |
| Алгоритмы | 6.1 | **6.4** |
| Полнота | 5.8 | **6.4** |
| Тесты | 6.3 | **6.6** |
| CI | 4.5 | **5.0** |
| Delivery | 2.5 | **2.5** |

## 4. Остаток

- **Delivery**: origin/main не содержит DWG; push/CI не выполнены.
- **B3**: tiles API всё ещё не используется frontend; full redraw; payload 50k.
- **H-6**: legacy v1/v2.
- **H-9**: FTS orphan triggers.
- **Hatch**: scale/angle/viewport clip/complexity.
- **Table styles**, a11y/mobile.
- **Linux sidecar** и воспроизводимость release.

## 5. Следующий цикл

1. Tiles/progressive/LOD.
2. FTS triggers/legacy.
3. Hatch/table styles.
4. Push/CI/release sidecar.
5. Новый аудит.
