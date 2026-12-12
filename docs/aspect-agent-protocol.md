# Aspect Agent Protocol

Протокол связывает аспектный анализ, behavior contracts и работу
нейросетевых агентов.  Агент получает **ограниченный контекст**, а не
весь репозиторий, и обязан оставить проверяемый след в репозитории.

## Артефакты

```text
AGENTS.md                         — команды, gotchas, запреты
architecture/aspects.yaml         — владение, entrypoints, tests, влияния
architecture/behavior/*.yaml      — контракты для всех 25 аспектов
tools/check_aspects.py            — полнота аспекта
tools/check_behavior.py           — полнота поведения
tools/agent_context.py            — контекстный пакет для агента
```

`architecture/behavior/required.yaml` перечисляет все аспекты, для
которых контракт обязателен; `check_behavior --check` проверяет
наличие, transitions, locks, events и traceability.

## Роли

| Роль | Вход | Выход | Не делает |
|---|---|---|---|
| Planner | aspect + behavior contract | план, acceptance, boundaries | не пишет код |
| Implementer | context pack | diff + обновлённый behavior contract | не меняет чужие аспекты |
| Reviewer | diff без объяснений автора | найденные пропуски transitions/guards/locks | не правит код |
| Verifier | diff + команды | полный pytest, coverage, release evidence | не правит код |

Один аспект — **один writer**. Параллельно можно читать/ревьюить
независимые аспекты, но не менять общий DB/lock-контур.

## Цикл

1. Выбрать `aspect_id`.
2. Сгенерировать пакет:

   ```bash
   python tools/agent_context.py --aspect backup_restore
   python tools/agent_context.py --aspect backup_restore --json
   ```

3. Проверить границы:

   ```bash
   python tools/check_aspects.py --aspect backup_restore
   python tools/check_behavior.py --aspect backup_restore
   ```

4. Если меняется поведение — сначала обновить behavior contract:
   transition, guard, invariant, lock, event или condition table.
5. Реализовать изменение только в файлах slice.
6. Прогнать aspect tests, затем полный pytest/coverage/ruff/mypy.
7. Передать diff независимому reviewer с behavior contract, но без
   объяснений автора.
8. Verifier фиксирует команды и результаты.

## Правила контекста

- Не загружать весь репозиторий. Карта — `agent_context.py`.
- JIT-чтение: сначала entrypoint/behavior, затем конкретные файлы.
- Внешние импорты из отчёта — граница; менять её можно только с
  обновлением `influences`/`depends_on`.
- Решения и найденные gotchas — в behavior contract/ADR, не только в чате.
- Перед compaction/новой сессией сохранять прогресс в файлы.

## Guardrails

```bash
python tools/check_aspects.py --check
python tools/check_behavior.py --check
pytest tests/test_db_recovery.py tests/test_system_api.py -q
pytest tests -q
python tools/check_coverage_gate.py ...
ruff check ...
mypy ...
lint-imports
python tools/dds_release.py verify dist/dds-<version>.zip
```

Агент не может считать задачу выполненной без фактического вывода
команд. «Я проверил» не является evidence.

## Когда нужен TLA+/Alloy

- maintenance commands (`idle/backup/restore`);
- startup/recovery;
- scan lease/ownership;
- lock ordering и атомарная замена.

Для UI, документов и release scripts достаточно statechart + tests.

## Изменение поведения

Любое изменение transition/guard/lock/event обязано:

1. обновить `architecture/behavior/<aspect>.yaml`;
2. добавить/изменить test в `tests`;
3. обновить invariant/acceptance;
4. пройти `check_behavior --check`;
5. отразить aspect id в commit/report.

## Definition of done

- `check_aspects --check` — green;
- `check_behavior --check` — green;
- behavior contract соответствует diff;
- aspect tests и полный прогон — green;
- reviewer не нашёл пропущенных переходов/guards/locks;
- evidence приложен.
