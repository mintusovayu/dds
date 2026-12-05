# DWG viewer — цикл исправлений 4

Дата: 2026-12-05  
Коммит: `65de841 fix(dwg): clean FTS rows when text units or documents are deleted`

## 1. Продвинуто

| ID | Результат | Проверка |
|---|---|---|
| H-9 | FTS triggers: DELETE unit → DELETE FTS row; DELETE document → DELETE FTS by doc_id | orphan regression test |
| B4 | startup auto-index pending DWG (100) + endpoint + tracked CLI | demo DB 10/10 v4, 9666 units/FTS |
| B3 | initial `min_span` + limit 50k; LOD on drag | tests/smoke |
| Text/version | MLeader text; table production path; scene41/text4 | SDD-004 136 units |
| CI | smoke-dwg job/path filters | local 110/106 smoke |
| Contracts | bbox/extents/zero-bbox/transaction/locks from cycles1–3 | regression tests |

## 2. Проверки

```text
local unit        1421 passed
local smoke       110 passed
Node               14 passed
Rust               11 passed
ruff/mypy          clean
clean worktree     1379 passed, 12 skipped
clean smoke        106 passed
app                127.0.0.1:8170 ready
layout audit       10 docs / 42 layouts / 0 failures
release            1.2.39
```

## 3. Переоценка

| Критерий | Цикл 3 | Цикл 4 |
|---|---:|---:|
| Чистота кода | 5.5 | **5.6** |
| Строгость контрактов | 6.3 | **6.4** |
| Архитектура | 6.1 | **6.2** |
| Алгоритмы | 6.4 | **6.5** |
| Полнота | 6.4 | **6.6** |
| Тесты | 6.6 | **6.7** |
| CI | 5.0 | **5.0** |
| Delivery | 2.5 | **2.5** |

## 4. Остаток

- Delivery: origin/main без DWG, нет push/CI.
- B3: frontend не использует /tiles; full redraw.
- Legacy v1/v2 relabel.
- Hatch scale/angle/viewport clip.
- Table styles, a11y/mobile.
- Linux sidecar/reproducible release.

## 5. Следующий цикл

1. Tiles/progressive/LOD.
2. Legacy contract.
3. Hatch/table styles.
4. Push/CI/release sidecar.
5. Новый аудит.
