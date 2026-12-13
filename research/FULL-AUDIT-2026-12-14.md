# DDS: полный аудит и устранение остатков

Дата: 2026-12-14  
Основание: аспекты DDS, миграция query understanding, vulture,
полный pytest.

---

## 1. Здоровье аспектов

```text
aspects OK: 34 aspects, every scoped file claimed
behavior OK: 34 contracts
lint-imports: 5 kept, 0 broken
quality gates: PASS
```

Новый аспект `query_understanding`:

```text
files: domain/query, application/search/query_*, infrastructure/query
depends_on: domain_contracts
influences: search_retrieval, documents_preview, web_ui_shell, observability
external aspects: domain_contracts
undeclared: none
```

Связанные аспекты:

- `search_retrieval` зависит от `query_understanding`;
- `web_ui_shell`, `database_queries`, `test_quality`,
  `architecture_unification` объявляют влияние нового аспекта.

---

## 2. Состояние программы

Публичный поиск теперь всегда идёт через:

```text
QueryAnalyzer → QueryAnalysis → QueryPlanner → SearchPlan
→ SearchEngine.search_with_plan → FTS5 → snippets
```

Legacy-ветки и feature flag нет.

---

## 3. Найденные дефекты

### F-01. `search()` обходил plan filters

`SearchEngine.search()` вызывал `_search_with_count_cached` напрямую,
поэтому `filters`, извлечённые из запроса, терялись.

**Fix:** `search()` делегирует в `search_with_plan()`.

### F-02. Mixed identifier query

Запрос `1161-FSC-1021 boiler` содержит один identifier, но не является
чистым кодом. Identifier path мог отбросить слово `boiler`.

**Fix:** identifier routing только при точном совпадении запроса с
кодом.

### F-03. Filter words оставались в FTS

`объект 2510` извлекался в фильтр, но слова `объект 2510` оставались
в MATCH, давая ложный ноль.

**Fix:** planner удаляет извлечённые filter-фразы из `match_query`.

### F-04. Legacy/flag остатки

Удалены optional analyzer branch и `DDS_QUERY_UNDERSTANDING`.

### F-05. Мёртвый helper

Удалён неиспользуемый `protected_identifiers`.

---

## 4. Аудит мёртвого кода

Vulture:

```text
--min-confidence 80: новых подтверждённых мёртвых функций нет
--min-confidence 60: ложные срабатывания на dataclass-поля/класс,
                     создаваемый через DI
```

Оставлено осознанно:

| Компонент | Причина |
|---|---|
| `normalize_search_query` | FTS5-компилятор, 3 вызова |
| `query_tokenizer` | структурный парсер FTS/snippet |
| `text_normalization` | index-time canonicalizer |
| `TermNormalizer` | лемматизация suggestions |
| `HighlightsService` | принимает готовые terms |
| `SearchPlan.debug` | диагностика |
| `SearchPlan.highlight_terms` | теперь передаётся в backend и snippet builder |

Vulture не является единственным критерием: публичные entrypoints,
dataclass-поля и DI-классы не считаются мёртвыми.

---

## 5. Проверки

```text
pytest: 1905 passed
quality gates: PASS
aspects: 34/34
behavior: 34/34
lint-imports: 5/5
mypy: no issues
```

---

## 6. Итог

- программа полностью на новой query-системе;
- plan filters/identifier routing исправлены;
- legacy/flag/мёртвый helper удалены;
- аспекты и поведение консистентны;
- target deploy не рассматривался по условию задачи.

---

## 7. Матрица всех аспектов

Проверены **все 34** аспекта, не только `query_understanding`.

```text
aspects: 34
catalog errors: 0
undeclared external aspects: 0
scoped files claimed: 100%
behavior contracts: 34
```

Наибольшее число внешних зависимостей (все объявлены):

| Аспект | Файлов | Тестовых паттернов | Внешних аспектов |
|---|---:|---:|---:|
| `test_quality` | 307 | 3 | 16 |
| `architecture_unification` | 76 | 4 | 11 |
| `platform_tooling` | 119 | 2 | 10 |
| `startup_lifecycle` | 11 | 8 | 9 |
| `web_ui_shell` | 166 | 27 | 9 |
| `async_runtime` | 7 | 5 | 9 |
| `network_transport` | 7 | 5 | 7 |
| `security_surface` | 7 | 10 | 7 |
| `usage_scenarios` | 7 | 4 | 7 |
| `backup_restore` | 10 | 3 | 6 |

Все внешние связи объявлены через `depends_on`/`influences`;
`undeclared external aspects = 0` для каждого аспекта.

### Общие выводы по всем аспектам

- нет аспектов без behavior contract;
- нет scoped-файлов без владельца;
- нет неизвестных зависимостей;
- все invariants ссылаются на существующие тесты;
- layer contracts `lint-imports` 5/5;
- для нового аспекта владение и влияния объявлены.

Единственные найденные проблемы касались `query_understanding` и
связанного `search_retrieval`; они перечислены в разделах 3–4 и
исправлены.
