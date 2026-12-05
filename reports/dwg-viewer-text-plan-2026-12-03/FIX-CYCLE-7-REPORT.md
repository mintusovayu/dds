# DWG viewer — цикл исправлений 7

Дата: 2026-12-05  
Коммит: `6cebcf5 test(dwg): cover tile loading for truncated scenes`

## 1. Проверка tile-контура

Добавлен smoke-тест, который:

- отдаёт initial scene с `truncated=true`;
- ждёт появления tile-запросов;
- проверяет, что URL содержит `/dwg/tiles/` и `layout=Model`;
- отдаёт валидный tile payload.

Это закрывает главный пробел цикла 6: tile-код был реализован, но не проверялся браузером.

## 2. Проверки

```text
local unit        1422 passed
local smoke       111 passed (было 110)
Node               14 passed
Rust               12 passed
ruff/mypy          clean
clean worktree     1380 passed, 12 skipped
clean smoke        106 passed
bundle             fresh
```

## 3. Переоценка

| Критерий | Цикл 6 | Цикл 7 |
|---|---:|---:|
| Чистота кода | 5.8 | **5.8** |
| Строгость контрактов | 6.6 | **6.6** |
| Архитектура | 6.6 | **6.8** |
| Алгоритмы | 6.8 | **6.8** |
| Полнота | 6.9 | **7.0** |
| Тесты | 6.9 | **7.1** |
| CI | 5.0 | **5.0** |
| Delivery | 2.5 | **2.5** |

До 8/10 не достигнуто.

## 4. Остаток

- Delivery: origin/main/push/CI.
- Table/hatch/font fidelity.
- FTS end-to-end pagination/merge для DWG.
- Corpus fidelity harness — отдельная цель.
- Target на 1.2.41 не передеплоен после новых коммитов.
