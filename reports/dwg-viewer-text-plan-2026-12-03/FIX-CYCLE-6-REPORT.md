# DWG viewer — цикл исправлений 6

Дата: 2026-12-05  
Коммит: `2bf156b feat(dwg): load panned viewport through cached scene tiles`

## 1. B3: tiles/progressive

До этого `/tiles/{z}/{x}/{y}` существовал на сервере, но frontend его не использовал.

Теперь:

- при pan/zoom выбирается z по отношению extents/viewport;
- загружается **не более 6 тайлов**, покрывающих видимую область;
- тайлы кэшируются в памяти (64 записи, ключ doc/layout/z/x/y);
- сущности сливаются по `_entityKey`, LRU ограничен 250k;
- initial layout по-прежнему 15k + `min_span`;
- при невалидных extents остаётся bbox-fallback;
- лимит одного тайла — 12k.

## 2. Проверки

```text
local unit        1422 passed
local smoke       110 passed
Node               14 passed
Rust               12 passed
ruff/mypy          clean
clean worktree     1380 passed, 12 skipped
clean smoke        106 passed
bundle             fresh
```

## 3. Остаток

- Delivery: origin/main/push/CI.
- Table/hatch/font fidelity, FTS end-to-end.
- Client tile path покрыт smoke частично: synthetic scenes не форсируют >15k initial/truncated, поэтому нужен отдельный browser test на tile request (следующий цикл).
- Corpus-fidelity harness — отдельная цель.

## 4. Переоценка

| Критерий | Цикл 5 | Цикл 6 |
|---|---:|---:|
| Чистота кода | 5.7 | **5.8** |
| Строгость контрактов | 6.6 | **6.6** |
| Архитектура | 6.3 | **6.6** |
| Алгоритмы | 6.7 | **6.8** |
| Полнота | 6.7 | **6.9** |
| Тесты | 6.8 | **6.9** |
| CI | 5.0 | **5.0** |
| Delivery | 2.5 | **2.5** |

До 8/10 не достигнуто.

## 5. Следующий цикл

1. Browser test для tile request/cache.
2. Table/hatch fidelity или FTS end-to-end.
3. CI smoke/corpus gates.
4. Delivery.
