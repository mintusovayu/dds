# DWG viewer — цикл исправлений 8

Дата: 2026-12-05  
Коммит: `db49ba6 refactor(dwg): extract and test tile planning`

## 1. Tile planning выделен и покрыт тестами

- новый чистый модуль `dds_web/static/js/dwg_tile_plan.js`;
- viewer больше не содержит 50 строк расчёта сетки;
- модуль включён в `dds-core.bundle.js`;
- добавлены Node-тесты:
  - full view — bounded набор тайлов;
  - zoomed view — z ≥ 2 и ≤ 6 тайлов;
  - invalid extents/bbox → null.

Ранее tile-код проверялся только косвенно smoke-тестом запроса.

## 2. Проверки

```text
local unit        1422 passed
local smoke       111 passed
Node               17 passed
Rust               12 passed
ruff/mypy          clean
clean worktree     1381 passed, 12 skipped
clean smoke        107 passed
bundle             fresh
```

## 3. Переоценка

| Критерий | Цикл 7 | Цикл 8 |
|---|---:|---:|
| Чистота кода | 5.8 | **6.0** |
| Строгость контрактов | 6.6 | **6.6** |
| Архитектура | 6.8 | **7.0** |
| Алгоритмы | 6.8 | **6.8** |
| Полнота | 7.0 | **7.0** |
| Тесты | 7.1 | **7.3** |
| CI | 5.0 | **5.0** |
| Delivery | 2.5 | **2.5** |

## 4. Остаток

- Delivery: push/origin/main/CI.
- Table/hatch/font fidelity.
- FTS end-to-end: точная пагинация DWG и merge total.
- Corpus-fidelity harness.
- Target на 1.2.41 не передеплоен после новых коммитов.
