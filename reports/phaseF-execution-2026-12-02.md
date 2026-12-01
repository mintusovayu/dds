# Phase F: Reproducibility and legacy — завершена

Дата: 2026-12-02
Версия: 1.1.89
Схема: 29

## Статус

| Стадия | Статус | Результат |
|---|---|---|
| F-01 commit/clean checkout | 🟢 | branch `agent/phase-f-clean-checkout`; clean archive verified |
| F-02 CI gates | 🟢 | clean checkout, coverage, Node SSE, bundle |
| F-03 architecture rules | 🟢 | бюджеты, create_task rule, coverage gate |
| F-04 legacy cleanup | 🟢 | config/systemd/docs/auth aliases |
| F-05 observability | 🟢 | `subscriber_gap_total` |

## F-01. Reproducible checkout — выполнено

Создана ветка:

```text
branch: agent/phase-f-clean-checkout
commit: 8cddd5c feat: harden architecture, scans, data and UI state
commit: fd8f2dc test: make scan-worker e2e independent of local config
```

В коммит включены исходники, тесты, tools, docs, deploy, CI и
отчёты; большие generated-артефакты и локальные config/DB/логи
исключены через `.gitignore`.

Clean checkout проверен через `git archive HEAD` (без рабочего
дерева):

```text
ruff ...................... clean
mypy ...................... 253 files, strict
lint-imports .............. 5/5
bundle check .............. актуален
unit/API .................. 1209 passed
smoke/Playwright .......... 95 passed
```

Первый прогон clean checkout выявил зависимость e2e-теста от
локального `config.json`; тест исправлен отдельным коммитом
`fd8f2dc`.

## F-02. CI gates

`.github/workflows/code-quality.yml`:

- checkout;
- setup Python/Node;
- ruff/mypy/lint-imports;
- coverage run с `COVERAGE_PROCESS_START`;
- `coverage combine/json`;
- `coverage report --fail-under=80`;
- `tools/check_coverage_gate.py --line 80 --branch 68`;
- Node SSE tests;
- bundle build/check.

Локальный эквивалент:

```text
line coverage ....... 80.96%
branch coverage ..... 68.58%
unit/API ............ 1209 passed
```

Branch 75% — цель, но не достигнута; gate 68% — baseline.

## F-03. Architecture rules

- module budgets расширены;
- `startup.py` не использует `asyncio.create_task`;
- coverage gate;
- route/auth/SQL/layer guards остаются;
- `test_architecture_rules.py` — 10 тестов.

## F-04. Legacy cleanup

- `config.json.example`:
  - добавлен `tqr_registry_path`;
  - валидируется тестом config-contract.
- systemd:
  - `DDS_STARTUP_STATUS_FILE=/opt/dds/dds_base/startup-status.json`;
  - writable path внутри `dds_base`.
- deployment docs:
  - единый `/opt/dds` вместо `/opt/dds/python`;
  - multi-worker wording обновлён.
- удалены неиспользуемые:
  - `CurrentSessionDep`;
  - `AdminPageDep`;
  - `OptionalSessionDep`.
- ADR-031 добавлен.

## F-05. Observability

Event bus stats:

```json
{
  "subscriber_dropped_total": N,
  "subscriber_gap_total": M
}
```

`subscriber_gap_total` позволяет видеть gap-события в
`/api/system/metrics`.

## Проверки

```text
unit/API .......................... 1209 passed
smoke/Playwright .................. 95 passed
Node SSE tests .................... 2 passed
ruff .............................. clean
mypy .............................. 253 files, strict
lint-imports ...................... 5/5 kept
docs consistency .................. 0 errors
```

## Release

```text
dist/dds-1.1.89.zip
SHA-256: 8bdea1e6a7b6ad535a460de51a49b5d7123b4700b6305f478d62eba482157e05
files: 244
verify: OK
```

## Вывод

F-01…F-05 закрыты.
Clean checkout и release-from-git проверены.

**Phase F завершена. К Phase G можно переходить.**

Ограничения: D-01/D-04 и branch 75% остаются незавершёнными;
target `192.168.0.151` недоступен.
