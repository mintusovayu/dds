# DocCard: данные для всех ревизий и backfill WBS

Дата: 2026-12-01
Копия: `stage4_db_copy.db`
Схема: 25
ADR: [ADR-022](../docs/architecture-decisions/ADR-022-doccard-family-wbs-backfill.md)

## 1. Проблема

RB_DocCard содержит только актуальные ревизии. Импорт обновлял
найденный головной документ, но старые ревизии того же семейства
оставались без `doc_title`/`building_object_code`.

Кроме того, 17 WBS-кодов из DocCard отсутствовали в
`object_reference`.

## 2. Алгоритм семейства

```text
DocCardName → нормализованный код → документ
        ↓
document_family_members.family_id
        ↓
все члены family, кроме role='tqr'
        ↓
если несколько DocCard-строк дают разные данные → ambiguous, пропуск
        ↓
apply, повторный apply = 0 изменений
```

TQR не затрагивается.

## 3. Фактический результат на копии

```text
DocCard rows             59 419
matched rows             51 096
missing rows              8 323
matched documents       136 865
ambiguous families             5
updated documents        60 819
second apply                   0
```

До/после:

```text
doc_title пустой         77 428 → 16 609
building_object_code     122 129 → 117 110 пустых
```

`building_object_code` заполнен только там, где DocCard содержит
ObjectCode; пустые ObjectCode не выдумываются.

## 4. WBS backfill

Из DocCard добавлены 17 кодов:

```text
0000  General / Project-wide
2810  Radio coverage
3142  Coarse ore reclaim
3250  HPGR building
3511  Moly roughing flotation
5360  Stormwater reclaim pipeline
7260  Pevek operations complex
7415  Raw water pipeline
7812  Inter-site roads
7813  Fencing
7814  Perimeter security lighting
7842  Warehouse area marine cargo front (HVAC)
7852  Seawater intake cost estimates
7853  Seawater intake pumping station
7854  Watchman at gangway module
8215  Vehicle maintenance inspection pit
8225  Support facilities metal structures
```

Результат:

```text
object_reference          584 → 601
object_reference_alias         → 1 078
schema_version            25
```

Описания выведены из DocTitle и **требуют подтверждения владельцем
WBS**.

## 5. Новые файлы при индексации

В `DocumentMetadataService` добавлена регистрация 4-значного WBS,
которого нет в справочнике:

```text
9999 → object_reference(9999, description='')
```

Это предотвращает `unmatched` для новых WBS. Описание остаётся
пустым до ручного/миграционного пополнения.

## 6. Проверки

```text
unit/API .......................... 1133 passed
smoke/Playwright .................. 94 passed
ruff .............................. passed
mypy .............................. 224 files, strict
```

Добавлены тесты:

- семейство получает DocCard-данные;
- TQR не изменяется;
- повторный apply идемпотентен;
- конфликтные семейства пропускаются;
- WBS 9999 регистрируется при индексации;
- v25 добавляет 17 кодов и aliases;
- default_references содержит их.

## 7. Ограничения

- 5 семейств требуют ручного разбора;
- описания WBS предварительные;
- новые WBS без описания регистрируются автоматически;
- исходная рабочая БД не изменялась.

## 8. Release

```text
dist/dds-1.1.59.zip
SHA-256: e8da6f41ab96fbdcc1ccd5d1764f0480b8fd51613c7aa9bfd0e55172f0d4c9a7
files: 226
verify: OK
```

Копия приложения: `http://127.0.0.1:8013`, version 1.1.59,
schema 25. Target SMB недоступен, релиз на target не скопирован.
