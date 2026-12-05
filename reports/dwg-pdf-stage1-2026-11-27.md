# DWG → PDF matcher: Stage 1

Дата: 2026-11-27
Статус: **completed — ready for Stage 2**

## 1. Что реализовано

Новый чистый domain-модуль:

```text
dds_core/domain/dwg_pdf_matching.py
```

Не зависит от БД, HTTP и файловой системы. Содержит:

- `NameProfile` — база + variant kind/lang/version;
- `DwgPdfIndex` — индекс PDF по base и prefix-bucket;
- `MatchPolicy` — пороги и ограничения;
- `DwgPdfMatch` / `MatchSummary`;
- `parse_profile`;
- `match_dwg_to_pdf`;
- `summarize_matches`;
- `validate_matches`.

CLI:

```text
tools/dwg_pdf_match.py
```

Запуск:

```bash
PYTHONPATH=. .venv/bin/python tools/dwg_pdf_match.py \
  --inventory reports/rd-inventory/rd_files.csv \
  --output reports/dwg-pdf-stage1
```

## 2. Алгоритм

```text
NFKC + casefold
→ variant-суффикс: _NATIVE, _NATIVE_v1, _NATIVE_EN,
  _TRANSLATION, _TRANSLATION1, _TRANSLATION2
→ base_key = только alnum
→ exact base + variant compatibility
→ same parent / same top-level
→ constrained similarity (>=0.90, margin >=0.02, bucket <=256)
→ unmatched
```

Правила вариантов:

```text
_NATIVE / _NATIVE_v1   → базовый PDF
_NATIVE_EN / _NATIVE_ENv → translation PDF, если есть
_TRANSLATION*         → translation PDF, если есть
base                  → базовый PDF
```

Инварианты:

```text
1 DWG → 0 или 1 PDF
повторный запуск → тот же результат
PDF не из реестра не появляется
DWG без пары не получает искусственную PDF
```

## 3. Полный прогон

```text
DWG                    39 847
PDF                   157 213
matched                39 622  (99.44%)
unmatched                 225
ambiguous                   3
PDF с несколькими DWG     129
время                    2.45 s
max RSS                 440.7 MiB
```

Методы:

```text
variant_exact          26 299
exact_same_parent       13 276
exact_same_top              14
similar                      33
unmatched                   225
```

Артефакты:

- [associations](../reports/dwg-pdf-stage1/dwg_pdf_associations.csv)
- [unmatched](../reports/dwg-pdf-stage1/dwg_pdf_unmatched.csv)
- [summary](../reports/dwg-pdf-stage1/summary.json)

## 4. Отличие от прототипа

На полном реестре отличие от `tools/dwg_pdf_association.py` — **3 строки**:

```text
A9PKS300-3500-250-GAD-001-C1.DWG
A9PKS300-3500-250-GAD-002-C1.DWG
A9PKS300-3500-250-GAD-003-C1.DWG
```

Прототип при равном весе выбирал PDF с `_C1`, новый matcher —
PDF с точным дефисом `-C1`; оба кандидата имеют одинаковую
нормализованную базу. Новый результат детерминирован по пути.

## 5. Тесты

```text
unit/API .......................... 1056 passed, 1 skipped
smoke/Playwright .................. 53 passed
ruff .............................. passed
mypy .............................. 210 files, strict
lint-imports ...................... 5 kept, 0 broken
```

Новые тесты:

```text
tests/test_dwg_pdf_matching.py
```

Покрыто:

- 9 вариантов профиля;
- case/Unicode/разделители;
- сохранение ревизии;
- native/translation выбор;
- exact same-parent/exact same-top;
- deterministic tie-break;
- similarity fallback;
- unmatched;
- короткие имена;
- fuzzy bucket cap;
- дедупликация PDF;
- идемпотентность;
- permutation invariance;
- duplicate DWG rejection;
- summary;
- unknown PDF validation.

## 6. Предварительное сравнение с DDS

DDS-матчер не изменялся.

```text
DDS matched                 37 598
new matched                 39 622
совпало                     37 596
отличается                       2
есть только в DDS               0
есть только в новом          2 024
```

То есть новый matcher покрывает все текущие DDS-связи;
2 расхождения и 2 024 новых связи должны быть разобраны
на Stage 2 (shadow evaluation).

## 7. Что НЕ изменено

- `dds_core/application/native_file_matcher.py` — без изменений;
- `document_native_files` — без изменений;
- схема БД — без миграций;
- UI/API — без изменений;
- production-конфигурация — без изменений.

## 8. Готовность к Stage 2

- [x] чистый matcher и policy;
- [x] CLI;
- [x] полный прогон по 39 847 DWG / 157 213 PDF;
- [x] 1056 unit/API + 53 smoke;
- [x] performance 2.45 s / 440.7 MiB;
- [x] все DDS-связи покрыты;
- [x] предварительный diff готов;
- [x] артефакты и отчёт.

**Stage 1 закрыт. Готов к Stage 2: shadow evaluation,
классификация 2 расхождений и 2 024 новых связей, golden review,
подготовка схемы v19 и интеграции за feature flag.**
