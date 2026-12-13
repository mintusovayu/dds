# DDS: аспектно-управляемый план рефакторинга query understanding

Дата: 2026-12-14  
Новый аспект: `query_understanding`  
Основание: аудит [DDS-QUERY-TAGS-AUDIT.md](DDS-QUERY-TAGS-AUDIT.md) и
разбор [QUERY-NORMALIZATION-BOUNDARIES.md](QUERY-NORMALIZATION-BOUNDARIES.md).

---

## 1. Новый аспект

```yaml
id: query_understanding
title: Query understanding and lexical semantics
```

Владеет:

```text
dds_core/domain/query*.py
dds_core/application/search/query*.py
dds_core/infrastructure/query/**/*.py
tests/test_query*.py
```

Не владеет:

```text
FTS5 backend
match builder
ranking
snippets
tags
suggestions
search UI
```

Это принципиально: аспект отвечает за **семантику запроса**, а не за
исполнение поиска.

---

## 2. Проверенное состояние аспектов

После введения:

```text
aspects OK: 34 aspects, every scoped file claimed
behavior OK: 34 contracts
lint-imports: 5 contracts kept, 0 broken
```

Новый аспект:

```yaml
entrypoint: dds_core/domain/query_tokenizer.py::tokenize_search_query
depends_on: [domain_contracts]
influences:
  - search_retrieval
  - documents_preview
  - web_ui_shell
  - observability
```

Проверки:

```text
tests/test_aspect_catalog.py
tests/test_behavior_catalog.py
tests/test_aspect_interaction.py
tests/test_aspect_ownership_semantics.py
tests/test_query_understanding_boundaries.py
```

---

## 3. Карта взаимодействия аспектов

| Аспект | Роль в рефакторинге |
|---|---|
| `query_understanding` | lead: canonicalization, tokens, identifiers, intent, filters, synonyms, morphology |
| `domain_contracts` | shared low-level canonicalizer and immutable models |
| `search_retrieval` | consumer: match builder, backend, ranking, snippets, suggestions |
| `documents_preview` | consumer of `highlight_terms` |
| `web_ui_shell` | debug view «как понят запрос» |
| `database_queries` | query plans/metrics; no query semantics |
| `database_storage` | dictionary/reference storage |
| `scan_indexing` | index-time canonicalization remains separate |
| `observability` | metrics: zero-result, analysis, latency |
| `test_quality` | boundary/regression tests |
| `architecture_unification` | ownership/overlap checks |

Правило:

```text
query_understanding → search_retrieval
domain_contracts    → query_understanding
```

Не наоборот.

---

## 4. Принципы рефакторинга

1. **Strangler**: новый путь включается feature flag, старый остаётся.
2. **Один QueryAnalysis** на запрос.
3. **Один SearchPlan** для backend/snippets/highlights.
4. **Коды защищены** до любых лингвистических операций.
5. **Domain не знает FTS/SQL/HTTP/pymorphy** — только порты.
6. **Infrastructure не реализует query-политику**, только адаптеры.
7. **Index-time и tag-time нормализация отдельны**.
8. **Никаких ML/эмбеддингов** на этом этапе.
9. **Каждое изменение — с тестом и метрикой**.
10. **Один writer на аспект**.

---

## 5. Этапы

### Этап 0. Baseline (сделано / продолжить)

- [x] Новый аспект и behavior contract.
- [x] Aspect/behavior/import checks.
- [ ] 200 реальных запросов: typo, synonym, code, morphology, filters, follow-up.
- [ ] Зафиксировать baseline `search_quality_eval`.
- [ ] Feature flag `DDS_QUERY_UNDERSTANDING=0`.

**Lead:** `test_quality`  
**Не меняет поведение.**

### Этап 1. Доменные контракты

Файлы:

```text
dds_core/domain/query/
  analysis.py
  protocols.py
  canonicalizer.py
  tokenizer.py
  identifiers.py
```

`QueryAnalysis`:

```text
raw, canonical, tokens, phrases, identifiers,
intent, entities, filters, expansions,
highlight_terms, fixes, confidence
```

`QueryPlan`/`SearchPlan`:

```text
match_terms, exclusions, filters,
identifiers, highlight_terms, debug
```

Проверки:

- identifiers preserved;
- immutable dataclasses;
- no SQL/FTS/HTTP;
- canonicalizer idempotent;
- tokenizer structural only.

**Lead:** `query_understanding`  
**Зависит:** `domain_contracts`.

### Этап 2. Application analyzer/planner

Файлы:

```text
dds_core/application/search/query_analyzer.py
dds_core/application/search/query_planner.py
```

Порты:

```python
ILemmatizer
IDictionaryProvider
IIdentifierPolicy
```

Проверки:

- analyzer не импортирует infrastructure;
- planner не знает FTS5;
- `QueryAnalysis` создаётся один раз;
- debug-представление доступно.

**Lead:** `query_understanding`  
**Consumers:** `search_retrieval`, `web_ui_shell`, `observability`.

### Этап 3. Infrastructure adapters

Файлы:

```text
dds_core/infrastructure/query/
  pymorphy_lemmatizer.py
  dictionary_provider.py
  identifier_policy.py
```

Проверки:

- adapter не содержит правил ранжирования;
- словарь версионирован;
- pymorphy не вызывается из domain;
- query dictionary не смешивается с reference data.

**Lead:** `query_understanding`  
**Depends:** `database_storage` (если словарь в БД).

### Этап 4. FTS5/snippets/highlights

Изменения:

- `match_builder` принимает `SearchPlan`, не raw query;
- `normalize_search_query` удаляется;
- `fts5_search_backend` не нормализует;
- `snippet_builder` принимает `highlight_terms`;
- `highlights_service` принимает `highlight_terms`.

Проверки:

- `snippet.highlight_terms == plan.highlight_terms`;
- code query `1161-FSC-1021` → те же 2;
- `Кран`/`кран` → 2;
- no normalize imports в match/snippet/highlights.

**Lead:** `search_retrieval`  
**Depends:** `query_understanding`.

### Этап 5. PyBot-inspired расширения

#### Что берём

| PyBot | DDS-адаптация |
|---|---|
| `clean/plain/norm` | три представления запроса |
| `fixes` | chips «исправлено» |
| `kinds.classify` | 6–8 интентов |
| `topics.detect_*` | сущности DDS |
| `references.resolve` | follow-up, только с чипами |
| `Entry`/score | FAQ, не весь поиск |
| fallback | «не понял» вместо плохого ответа |
| priority | безопасность/точные коды выше |

#### Что не берём

- 80-ключевой `understood`;
- 8k английских Entry;
- 636k строк;
- агрессивные опечатки;
- английскую морфологию;
- ML/LLM.

#### Функции

- синонимы: `резервная копия → backup`;
- леммы: `армированию → армирован*`;
- фильтры: `object=1800`, `latest=true`;
- защита кодов;
- follow-up с явным контекстом.

**Lead:** `query_understanding`  
**Consumers:** search/snippets/UI.

### Этап 6. Cleanup

- удалить старые обёртки;
- перевести тесты;
- обновить behavior contract;
- обновить ownership rules для новых каталогов;
- удалить `normalize_search_query`;
- зафиксировать метрики.

**Lead:** `architecture_unification` + `query_understanding`.

---

## 6. Ownership rules, которые нужно добавить по мере появления файлов

Сейчас:

```yaml
- - dds_core/domain/query*.py
  - query_understanding
```

При создании каталогов добавить:

```yaml
- - dds_core/domain/query/**/*.py
  - query_understanding
- - dds_core/application/search/query*.py
  - query_understanding
- - dds_core/infrastructure/query/**/*.py
  - query_understanding
```

Важно: каждый новый pattern должен матчить хотя бы один файл, иначе
`check_aspects` упадёт. Добавлять правило одновременно с первым файлом.

---

## 7. Проверки и гейты

### Обязательные

```bash
python tools/check_aspects.py --check
python tools/check_behavior.py --check
lint-imports
ruff check <changed>
mypy dds_core dds_web tools
pytest tests/test_aspect*.py tests/test_behavior_catalog.py -q
pytest tests -q
```

### Boundary

`tools/check_query_boundaries.py` (новый):

- `normalize_text` разрешён только в canonicalizer/index;
- `match_builder` не импортирует normalization;
- `snippet_builder` не вызывает tokenizer;
- `highlights_service` не нормализует raw query;
- `routers/search.py` не строит MATCH.

### Behavior

- `query.tokenize`;
- `query.analyze` (после этапа 2);
- `search.plan` (после этапа 2);
- `search.run` (потребляет plan);
- `snippet.highlight`.

### Metrics

```text
Recall@10
MRR@10
zero-result rate
code-preservation 100%
correction precision >= 0.95
latency p95
```

---

## 8. Ожидаемые результаты

| Запрос | Сейчас | После |
|---|---:|---:|
| `армированию` | 0 | 20 |
| `резервная копия` | 0 | 3 |
| `последняя ревизия по объекту 1800` | 0 | 1 |
| `1161-FSC-1021` | 2 | 2 |
| `Кран` | 2 | 2 |

Snippets/highlights должны использовать те же `highlight_terms`, что и
поиск, а не повторно разбирать raw query.

---

## 9. Риски

| Риск | Митигация |
|---|---|
| Сломать коды | identifier protection + golden tests |
| Потерять precision от синонимов | OR-expansion с низким весом |
| Дублировать аспекты | ownership rules + aspect checks |
| Снизить скорость | p50/p95 gates |
| Смешать index-time и query-time | отдельные canonicalizers |
| Сломать snippet/highlight | golden tests на terms |
| Не завершить миграцию | feature flag + strangler |

---

## 10. Definition of Done

- [ ] `query_understanding` behavior расширен `query.analyze`/`search.plan`.
- [ ] `QueryAnalysis`/`SearchPlan` используются search/snippets/highlights.
- [ ] `match_builder` не нормализует.
- [ ] Все 34 аспекта health-check проходят.
- [ ] `lint-imports` 5/5.
- [ ] Full pytest зелёный.
- [ ] Benchmark не хуже baseline; zero-result снижен.
- [ ] Code-preservation 100%.
- [ ] Ownership rules обновлены.
