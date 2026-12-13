# DDS-REF-005 — query understanding refactor

```yaml
id: DDS-REF-005
type: epic
status: completed
priority: P1
lead_aspect: query_understanding
start_version: 1.4.42
```

## Goal

Вынести обработку запроса в отдельную сущность
`QueryAnalysis`/`SearchPlan`, убрать повторную нормализацию из
FTS/snippets/highlights и использовать идеи PyBot:
`clean/plain/norm`, `fixes`, intent, entities, synonyms, morphology,
explicit fallback.

## Scope

- новый пакет `dds_core/domain/query/`;
- `dds_core/application/search/query_analyzer.py`;
- `dds_core/application/search/query_planner.py`;
- адаптеры `dds_core/infrastructure/query/`;
- optional `SearchEngine.search_with_plan`;
- behavior/invariants и тесты;
- без изменения UI и без включения по умолчанию до пилота.

## Non-goals

- замена FTS5;
- LLM/эмбеддинги;
- автогенерация 640k строк;
- изменение tag extraction в этой задаче.

## Waves

| Wave | Result |
|---|---|
| W0 | baseline, aspect health, feature flag |
| W1 | domain QueryAnalysis/SearchPlan, canonicalizer, identifiers |
| W2 | analyzer/planner, synonyms, lemmas, intents, filters |
| W3 | SearchEngine.search_with_plan and snippet terms |
| W4 | full search/snippets migration, default rollout, cleanup — выполнено |

## Acceptance

- [x] QueryAnalysis immutable and one per request.
- [x] identifiers never lemmatized/corrected.
- [x] `резервная копия` plan includes backup expansion.
- [x] `армированию` plan includes lemma.
- [x] `SearchPlan.match_query` is FTS-safe.
- [x] full search/snippets migration; page highlights already receive prepared terms.
- [x] 34 aspects health; full pytest; gates.


## Implementation evidence

```text
dds_core/domain/query/
  models.py, canonical.py, identifiers.py, protocols.py, __init__.py
dds_core/application/search/
  query_analyzer.py, query_planner.py
dds_core/infrastructure/query/
  dictionary.py, lemmatizer.py
```

`SearchEngine.search_with_plan` and mandatory analyzer/planner injection
are in `dds_core/application/search/engine.py`; production search always
uses the analysed plan. Feature flag and legacy branch removed.

Tests:

```text
pytest: 1903 passed
quality gates: PASS
aspects: 34/34
behavior: 34/34
lint-imports: 5/5
version: 1.4.42
```

## Migration audit

See [QUERY-MIGRATION-AUDIT.md](QUERY-MIGRATION-AUDIT.md).
