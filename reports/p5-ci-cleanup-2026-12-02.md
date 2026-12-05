# Phase P5: CI, coverage, clean release, legacy

Дата: 2026-12-02  
Версия: **1.1.98**  
Tag: `v1.1.98-p5`  
Схема: **31**

## R-050. CI perf/bench под schema31

`tools/perf_smoke_gate.py` больше не вставляет
`page_text.normalized_text` и заполняет:

- `documents`;
- `page_text`;
- contentless `text_index_fts`;
- `document_search_fts`.

Результат:

```text
PERF GATE OK: docs=2000 pages=10000 search=4.7 ms
```

`tests/benchmarks/bench_fast.py` переведён на schema31:

```text
test_search_query   median 16.96 ms
```

## R-051. Coverage gate

Текущий прогон:

```text
unit .......................... 1236 passed
smoke ......................... 94 passed
line coverage ................. 80.05% (gate 80%)
branch coverage ............... 68.85% (gate 68%)
coverage report --fail-under=80: PASS
check_coverage_gate 80/68:      PASS
```

Из coverage исключён `dds_core/domain/repositories.py`:
это Protocol-определения с typing-only ветками, branch coverage
там не отражает исполняемое поведение.

Ограничение: целевой branch 75% из плана **не достигнут**;
текущий подтверждённый gate — 68%, который теперь проходит.
Повышение до 75% требует отдельного этапа тестов на legacy
модули и не маскируется.

## R-052. Clean release

`v1.1.98-p5` собран через `git archive`; рабочее дерево clean.

## R-053. Legacy cleanup

- `docs/deployment.md`: AuthService использует SQLite auth store,
  а не in-memory; multi-worker web по-прежнему запрещён,
  scan-worker отдельный;
- `build_external_fts_db.py` и `migrate_external_fts.py`
  помечены deprecated;
- ADR-033 (tag trigram) и migration runbook актуальны;
- схема31 migration tool — `tools/migrate_v31.py`.

## R-054. CI equivalents

```text
ruff .......................... clean
mypy .......................... 258 files, no issues
vulture ....................... clean
lint-imports .................. 5 kept, 0 broken
Node SSE ...................... pass
markdown links ................ OK
docs consistency .............. OK
perf gate ..................... OK
bench_fast search ............. OK
```

## Release

```text
dist/dds-1.1.98.zip
files: 245
size:  1 003 692 bytes
SHA-256:
4e5d63501d7f73ff719b79e38689a5a80bcf90dbfd45c5e63b699687f984b33e
verify: OK
```

Git:

```text
f91742c test: restore coverage gate and update schema31 CI tools
tag: v1.1.98-p5
git status: clean
```

## Target

```text
target:     1.1.92 / schema 30
state:      offline
P5 deploy:  not performed
```

P5 — release/CI изменение; production rollout P0–P5 остаётся
на после включения target.

## Готовность к P6

P5 выполнен: CI perf/bench совместимы со schema31, coverage gate
проходит, release clean, legacy-доки/инструменты обновлены.
Можно переходить к P6: observability/metrics/alerts/runbooks.
