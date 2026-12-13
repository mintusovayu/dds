# DDS-AUDIT-006 — аудит и устранение остатков миграции

```yaml
id: DDS-AUDIT-006
type: remediation
status: completed
priority: P1
lead_aspect: query_understanding
```

## Findings

| ID | Finding | Severity | Status |
|---|---|---|---|
| F-01 | `SearchEngine.search()` обходил `SearchPlan.filters` | P0 | fixed |
| F-02 | mixed identifier + words мог уйти в identifier path без слов | P1 | fixed |
| F-03 | filter words (`объект 2510`, `последняя`) оставались в FTS | P1 | fixed |
| F-04 | legacy analyzer branch/feature flag | P1 | removed |
| F-05 | неиспользуемый `protected_identifiers` | P2 | removed |
| F-06 | `SearchPlan.highlight_terms` не передаётся отдельным параметром backend | P2 | accepted debt |
| F-07 | target deploy/release | — | excluded: target unavailable |

## Fixes

- `search()` delegates to `search_with_plan`;
- plan filters merged into `SearchFilters`;
- identifier path only for a pure code query;
- `QueryPlanner` removes extracted filter phrases from `match_query`;
- `protected_identifiers` deleted;
- all public search always uses analyzer/planner.

## Acceptance

- [x] no legacy search branch;
- [x] plan filters applied;
- [x] mixed identifier query not misrouted;
- [x] filter terms removed from FTS;
- [x] 34 aspects health;
- [x] full pytest;
- [x] dead-code audit documented.

## Evidence

[FULL-AUDIT-2026-12-14.md](FULL-AUDIT-2026-12-14.md)
