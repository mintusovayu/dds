# ADR-027: Architecture guardrails and module budgets

**Статус:** accepted
**Дата:** 2026-12-01

## Контекст

Аудит выявил, что часть архитектурных правил проверялась только
декларативно: SQL-строки в application, рост giant-модулей,
отсутствие CI-гейтов и неактуальные bundle-артефакты.

## Решение

1. Application layer не содержит SQL-литералов (`SELECT`, `UPDATE`,
   `INSERT`, `DELETE`, `CREATE`, `DROP`, `ALTER`, `WITH`) вне
   явного legacy-allowlist.
2. Размер ключевых модулей ограничен бюджетом:
   - `dds_web/routers/system.py` ≤ 750 строк;
   - `dds_web/bootstrap/supervisor.py` ≤ 1250;
   - `dds_core/application/scan_pipeline.py` ≤ 1100.
3. Database routes вынесены из `system.py` в
   `dds_web/routers/database.py`; URL не изменены.
4. CI обязательно запускает:
   `ruff`, `mypy`, `lint-imports`, unit, bundle build/check.
5. Build-hash статики считается по содержимому JS/CSS.
6. Route-inventory тест проверяет auth на всех `/api` routes.

## Последствия

- новые SQL-строки в application ловятся тестом;
- рост модулей сверх бюджета ломает CI;
- сгенерированные bundles должны собираться перед тестами;
- изменение статики меняет cache-busting URL.

## Rollback

Правила и бюджеты можно ослабить отдельным ADR; код и URL
обратно совместимы.
