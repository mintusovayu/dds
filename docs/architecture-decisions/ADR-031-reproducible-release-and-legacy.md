# ADR-031: Reproducible release and legacy cleanup

| Поле | Значение |
|---|---|
| Дата | 2026-12-02 |
| Автор | DDS team |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-027, ADR-030 |
| Фаза внедрения | F |

## Контекст

Рабочее дерево долго содержит незакоммиченные изменения; CI не
проверяет coverage, subprocess scan-worker не измеряется, а
`config.json.example`, systemd unit и deployment docs расходятся.
Нужны воспроизводимая сборка и защита от возврата legacy.

## Альтернативы

### Альтернатива 1: оставить ручную сборку

**Плюсы.** Нет изменений.

**Минусы.** Релиз не воспроизводим, CI не ловит регрессии.

**Причина отказа.** Не соответствует Phase F.

### Альтернатива 2: запретить CI без coverage

**Плюсы.** Строго.

**Минусы.** Текущий baseline branch 68%, цель 75% ещё не достигнута;
жёсткий 75% заблокирует сборку.

**Причина отказа.** Нужен baseline gate с постепенным повышением.

### Альтернатива 3: CI gates + config contract + docs

**Описание.** Clean checkout, coverage/subprocess, Node SSE,
config example validation, единый `/opt/dds`, observability gap
metric.

**Плюсы.** Воспроизводимость и защита от дрейфа.

**Минусы.** Требует поддержки CI.

**Причина выбора.** Практично и проверяемо.

## Решение

1. CI: checkout, coverage gate (line80/branch68), subprocess
   coverage, Node SSE, bundle freshness.
2. `config.json.example` валидируется тестом; `tqr_registry_path`
   добавлен.
3. systemd/deployment используют `/opt/dds`; startup status —
   внутри writable `dds_base`.
4. Удалены неиспользуемые auth aliases.
5. Event bus отдаёт `subscriber_gap_total` в metrics.
6. Coverage branch 75% остаётся целью; gate 68% — baseline.

## Последствия

- Релиз можно проверять из чистого checkout.
- Config/deploy drift ловится тестами.
- Gap-события наблюдаемы.
- Branch 75% ещё не достигнут.

## Ссылки

- ADR-027: guardrails.
- `tests/test_phaseF_reproducibility.py`
- `.github/workflows/code-quality.yml`
