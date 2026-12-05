# DWG viewer — цикл исправлений 9

Дата: 2026-12-05  
Коммит: `5120466 fix(dwg): paginate DWG text search by document`

## 1. DWG text search: точная пагинация

До этого `DwgTextSearchService` брал `limit*4` строк FTS, группировал их и
делал offset уже по документам. На больших offset это могло терять документы.

Теперь:

- `SqliteDwgTextRepository.search_documents(query, limit, offset)`:
  - группирует FTS-строки по `doc_id`;
  - использует скрытую колонку `rank` (FTS5 запрещает `bm25()` в агрегате,
    но `MIN(rank)` допустим);
  - применяет `LIMIT/OFFSET` к документам;
  - отдельным запросом достаёт все hits только для выбранной страницы;
  - считает точный `total` документов.
- `DwgTextSearchService.search_with_count` использует этот метод;
- `SearchEngine` вызывает `search_with_count`, если он есть;
- UI для DWG-страниц показывает `DWG · layout · handle` вместо ложного
  «Стр. 1», terms объединяются без потери.

## 2. Проверки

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

## 3. Переоценка

| Критерий | Цикл 8 | Цикл 9 |
|---|---:|---:|
| Чистота кода | 6.0 | **6.1** |
| Строгость контрактов | 6.6 | **6.8** |
| Архитектура | 7.0 | **7.1** |
| Алгоритмы | 6.8 | **6.8** |
| Полнота | 7.0 | **7.2** |
| Тесты | 7.3 | **7.4** |
| CI | 5.0 | **5.0** |
| Delivery | 2.5 | **2.5** |

## 4. Остаток

- `_merge_dwg` total остаётся PDF-authoritative + DWG-only approximate.
- Delivery: push/origin/main/CI.
- Table/hatch/font fidelity.
- Corpus-fidelity harness.
- Target на 1.2.41 не передеплоен после новых коммитов.
