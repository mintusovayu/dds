# DDS: миграция на query understanding и аудит остатков

Дата: 2026-12-14  
Задача: DDS-REF-005  
Версия: 1.4.42

---

## 1. Что переведено

`SearchEngine` больше не имеет legacy-ветки:

- каждый публичный `search`/`search_with_count` строит
  `QueryAnalysis` и `SearchPlan`;
- `search_with_plan` используется production-путём;
- `components.py` всегда создаёт `QueryAnalyzer` с
  `StaticSynonymProvider` и `PymorphyLemmatizer`;
- feature flag `DDS_QUERY_UNDERSTANDING` удалён;
- фильтры `object`/`latest`, извлечённые анализатором, применяются
  к `SearchFilters`;
- identifier-план проходит в identifier repository;
- snippets используют тот же `plan.match_query`, что и FTS.

Поток:

```text
query
  → QueryAnalyzer
  → QueryAnalysis
  → QueryPlanner
  → SearchPlan
  → SearchEngine.search_with_plan
  → SearchFilters + FTS5
  → snippets/highlight terms
```

---

## 2. Удалённые остатки

| Остаток | Статус |
|---|---|
| `DDS_QUERY_UNDERSTANDING` | удалён из кода/документации |
| optional analyzer branch | удалён; analyzer обязателен |
| `query_analyzer is not None` | удалён |
| `search_with_plan` без production-вызова | теперь вызывается из `search_with_count` |
| legacy `search` → backend.search | заменён на plan-путь |
| `QueryAnalysis.phrases` без потребителя | используется в `SearchPlan.debug` |
| `QueryAnalysis.canonical` без потребителя | используется в debug |
| `protected_identifiers` без потребителя | удалён |

`normalize_search_query` **не удалён специально**:

- это FTS5-компилятор, а не query-семантика;
- он вызывается в 3 местах backend;
- после `SearchPlan` он получает уже канонизированный запрос;
- удаление потребовало бы перенести FTS-экранирование в application,
  что нарушило бы слой.

---

## 3. Аудит мёртвого кода

Проверки:

```text
vulture dds_core/domain/query ... --min-confidence 70
```

Новых подтверждённых мёртвых функций нет.  
Vulture на 60% даёт ложные срабатывания на dataclass-поля
(`QueryFix.reason`, `QueryAnalysis.confidence`, `SearchPlan.debug`) —
они являются частью публичного контракта/диагностики.

Реальные остатки, которые не являются мёртвым кодом:

| Компонент | Почему остаётся |
|---|---|
| `normalize_search_query` | FTS5-компилятор |
| `dds_core/domain/query_tokenizer.py` | структурный парсер, используется FTS/snippet |
| `text_normalization.py` | index-time canonicalizer |
| `TermNormalizer` | лемматизация suggestions, отдельный путь |
| `HighlightsService` | принимает готовые terms от клиента/поиска |
| `SearchPlan.debug` | диагностика, не участвует в FTS |

---

## 4. Что осталось техническим долгом

1. `SearchPlan.highlight_terms` пока не передаётся в backend
   отдельным параметром: snippets парсят `plan.match_query`, который
   уже содержит expansions. Термины совпадают, но явный параметр
   был бы чище; это единственный оставшийся интерфейсный долг.
2. `QueryAnalysis.canonical`/`phrases` используются только в debug —
   это осознанный контракт для UI «как понят запрос».
3. `normalize_search_query` остаётся FTS-компилятором; его нельзя
   путать с семантической нормализацией.
4. Полный synonym dictionary пока небольшой (backup, logs, scan,
   vacuum); расширять по мере аудита запросов.

---

## 5. Проверки

```text
pytest: 1903 passed (final)
quality gates: PASS
aspects: 34/34
behavior: 34/34
lint-imports: 5/5
```

Аспект `query_understanding`:

```text
files: domain/query, application/search/query_*, infrastructure/query
external: domain_contracts
undeclared: none
```
