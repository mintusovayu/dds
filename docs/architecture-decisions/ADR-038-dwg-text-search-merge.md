# ADR-038: Merge effective DWG text into document search

| Поле | Значение |
|---|---|
| Дата | 2026-12-03 |
| Автор | lead |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-035, ADR-036 |
| Фаза внедрения | E |

---

## Контекст

Phase B создала `dwg_text_units`/`dwg_text_fts`, но они не были
доступны в `/api/search`; пользователь не видел DWG-текст.
Нужно добавить source/provenance, не ломая PDF-поиск, пагинацию и
фильтры.

## Альтернативы

### Альтернатива 1: отдельный endpoint `/api/search/dwg`

Плюсы: просто. Минусы: пользователь должен искать в двух местах;
нет unified ranking; UI fragmentation.

### Альтернатива 2: писать DWG text в PDF page_text/FTS

Плюсы: один индекс. Минусы: смешивает PDF-страницы и DWG entities,
ломает preview/page semantics и схему.

### Альтернатива 3: optional merge in SearchEngine

Плюсы: unified response; source badge; PDF search остаётся authoritative;
DWG-only docs добавляются; фильтры/пустой запрос не затрагиваются.
Минусы: total для DWG-only приблизительный; фильтры PDF не применяются
к DWG; кэш PDF не включает DWG.

**Принята альтернатива 3.**

## Решение

1. `PageHit`/API получают `source`, `layout`, `handle`.
2. `DwgTextSearchService` группирует FTS hits в `SearchResult`,
   использует `build_snippet`/terms.
3. `SearchEngine.search_with_count` после PDF-результата мержит DWG:
   - совпавший doc — добавляет DWG page hit с `source=dwg`;
   - новый doc — DWG-only;
   - при наличии фильтров DWG не мержится;
   - кэшированные PDF objects не мутируются (копии).
4. `total` остаётся PDF-authoritative + DWG-only текущей страницы;
   это явно документировано.
5. `tools/dwg_text_index.py` заполняет schema32 из native DWG и
   PDF/DB correlation.
6. UI поиска показывает `· DWG` у страницы.

## Последствия

Плюсы:

- DWG-текст появляется в общем поиске;
- provenance в API/UI;
- PDF поиск не блокируется сбоем DWG (fail-open к PDF);
- индексирование отдельным job.

Минусы:

- total при DWG-only неполный для пагинации;
- PDF-фильтры не применяются к DWG;
- FTS индекс нужно наполнять job'ом;
- full corpus data-run длительный.

## Ссылки

- ADR-035, ADR-036
- `reports/dwg-viewer-text-plan-2026-12-03/PHASE-E-COMPLETE.md`

Status: Superseded by DWG-text removal (2026-12-09)
