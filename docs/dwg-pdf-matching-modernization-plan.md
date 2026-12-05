# План модернизации алгоритма DWG → PDF

Дата: 2026-11-27
Статус: **план утверждён к реализации; код ещё не менялся**

## 1. Исходная точка

Текущий анализ на полном реестре РД:

```text
файлов в РД             222 271
DWG                     39 847
PDF                    157 213
DWG с PDF               39 622  (99.44%)
DWG без PDF                225
PDF, используемых двумя DWG 129
```

Текущий DDS-матчер:

```text
dds_core/application/native_file_matcher.py
```

Он работает в направлении **PDF → native** и хранит не более одной
native-копии на PDF через `document_native_files(doc_id PRIMARY KEY)`.
Это важное ограничение: полная карта DWG → PDF не эквивалентна
текущей таблице DDS.

Текущий DDS на том же реестре:

```text
DWG с PDF       37 598
DWG без PDF      2 249
совпало с предлагаемым  37 593
отличается               2 029
есть только в DDS            0
есть только в предлагаемом 2 024
```

Базовые артефакты:

- [ассоциации](../reports/dwg-pdf/README.md)
- [текущий прототип](../tools/dwg_pdf_association.py)
- [реестр РД](../reports/rd-inventory/README.md)

## 2. Цели

1. Дать каждому DWG не более одной PDF-ассоциации.
2. Повысить покрытие без роста ложных связей.
3. Сделать алгоритм детерминированным и объяснимым.
4. Сохранить совместимость с текущим UI/API DDS.
5. Отделить полную карту DWG → PDF от «лучшей native-копии»
   для конкретного PDF.
6. Получить аудит: метод, confidence, кандидаты, версия политики.
7. Обеспечить безопасный rollout с теневым сравнением и откатом.

## 3. Не цели первого этапа

- чтение/парсинг содержимого DWG;
- OCR PDF;
- изменение поисковой выдачи;
- автоматическое изменение `documents`/`document_families`;
- удаление текущего `native_file_matcher` до acceptance;
- переписывание UI карточки.

## 4. Целевая модель данных

### 4.1. Сохраняем существующий контракт

`document_native_files` остаётся таблицей **лучшей native-копии
на PDF** для текущего UI:

```text
doc_id PRIMARY KEY
file_path UNIQUE
extension
file_size
match_kind
confidence
updated_at
```

### 4.2. Новая таблица полной карты

Предлагается отдельная audit-таблица, не влияющая на UI:

```sql
CREATE TABLE document_dwg_pdf_links (
    dwg_path TEXT PRIMARY KEY,
    pdf_path TEXT,
    method TEXT NOT NULL,
    confidence REAL NOT NULL,
    variant TEXT,
    candidates_count INTEGER NOT NULL DEFAULT 0,
    ambiguous INTEGER NOT NULL DEFAULT 0,
    policy_version TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_dwg_pdf_links_pdf ON document_dwg_pdf_links(pdf_path);
```

Почему отдельная таблица:

- один PDF может иметь несколько DWG-вариантов
  (`_NATIVE`, `_NATIVE_EN`, `_TRANSLATION`);
- текущий UI ожидает одну native-копию на PDF;
- можно откатить/пересобрать карту, не ломая карточки и поиск.

Если по итогам review потребуется один PDF на DWG **и** один DWG
на PDF, это отдельное продуктовое решение и отдельная миграция.

## 5. Целевой алгоритм

### 5.1. Нормализация

1. Привести Unicode к NFKC.
2. Отделить расширение; сравнивать только basename без extension.
3. Привести к casefold.
4. Разделители `\`, `/`, `_`, `-`, пробелы — нормализовать.
5. Распознать **хвостовой** variant-суффикс:
   - `native`, `original`, `source`, `editable`, `edit`;
   - `translation`, `translated`;
   - языки `en`, `eng`, `ru`, `rus`, `env`;
   - версии `v1`, `1`, `2`, `rev1`.
6. Удалить variant-суффикс, сохранить:
   ```text
   base_key, variant_kind, variant_lang, variant_version
   ```
7. Не удалять ревизию документа (`-0`, `-1`, `-C`) и
   последовательность (`-001`).

### 5.2. Стадии выбора PDF

Для каждого DWG:

1. **Exact variant**: PDF с тем же `base_key` и совместимым
   variant-профилем.
2. **Scoped exact**: тот же `base_key`, тот же каталог; затем
   тот же top-level.
3. **Constrained fuzzy**: SequenceMatcher/token similarity,
   только в ограниченном prefix-bucket (≤256 PDF), с порогом
   `>=0.90` и отрывом `>=0.02`.
4. **Unmatched**: без PDF; причина сохраняется.

Правила variant-совместимости:

```text
DWG _NATIVE          → PDF base
DWG _NATIVE_v1       → PDF base
DWG _NATIVE_EN/ENv   → PDF _TRANSLATION, если есть; иначе base
DWG _TRANSLATION*    → PDF _TRANSLATION*, иначе base
DWG base             → PDF base
```

### 5.3. Tie-break

При равенстве score:

1. тот же каталог;
2. тот же top-level;
3. более короткий путь;
4. лексикографически меньший путь.

Никаких случайных/зависящих от порядка обхода решений.

### 5.4. Инварианты

```text
для каждого DWG: 0 или 1 PDF
повторный запуск даёт тот же результат
DWG без PDF не получает искусственную пару
PDF без DWG не появляется в таблице DWG
все matched pdf_path существуют в реестре
```

## 6. Архитектура реализации

### 6.1. Новый чистый модуль

```text
dds_core/domain/dwg_pdf_matching.py
```

Содержит:

- `DwgPdfProfile`
- `DwgPdfCandidate`
- `DwgPdfMatch`
- `DwgPdfMatchPolicy`
- `parse_profile(path)`
- `build_candidate_index(pdf_paths)`
- `match_dwg_to_pdf(dwg_paths, pdf_paths, policy)`

Модуль не знает о БД, HTTP и UI.

### 6.2. Application-сервис

Расширить `NativeFileService`:

- старый `match_native_files` оставить как `legacy` на время shadow;
- новый `policy=v1` вызывать через feature flag;
- строить полную карту DWG → PDF;
- для `document_native_files` выбирать одну лучшую native-копию
  на PDF, не меняя контракт UI.

### 6.3. Repository

Новый `SqliteDwgPdfLinkRepository`:

- `replace_all(rows)`;
- `for_dwg(path)`;
- `for_pdf(path)`;
- `stats()`.

### 6.4. Schema

Миграция `v19`:

- таблица `document_dwg_pdf_links`;
- индекс по `pdf_path`;
- проверка существующих таблиц/индексов;
- идемпотентность;
- rollback-план: drop только новой таблицы/индекса.

## 7. Этапы

### Этап 0. Baseline и golden set

- зафиксировать текущий снимок реестра и SHA;
- зафиксировать 39 847 DWG / 225 unmatched;
- сформировать golden-набор: 300 стратифицированных пар
  (variant, ambiguous, no-pair, fuzzy);
- зафиксировать DDS baseline 37 598/2 249.

Выход: неизменяемый golden manifest.

### Этап 1. Чистый matcher

- реализовать profile/candidate/index/policy;
- unit + property-based тесты;
- CLI-прогон на реестре;
- покрытие и методы совпадают с текущим прототипом
  или улучшены с объяснением.

### Этап 2. Shadow evaluation

- запустить v1 рядом с DDS на полном реестре;
- сформировать diff-отчёт;
- проверить 2 029 расхождений с DDS;
- проверить 225 unmatched;
- подтвердить precision на golden-наборе.

### Этап 3. Persistence

- миграция v19;
- репозиторий;
- rebuild без UI-изменений;
- stats/observability.

### Этап 4. Интеграция с DDS

- feature flag `DDS_DWG_PDF_POLICY=legacy|v1`;
- `NativeFileService` в shadow, затем active;
- `document_native_files` продолжает хранить одну native на PDF;
- API/UI regression.

### Этап 5. Cutover и hypercare

- включение v1 в production;
- 24h мониторинг;
- сравнение counts/ошибок;
- rollback: policy=legacy + очистка новой таблицы.

## 8. Тест-план

### 8.1. Unit-тесты профиля

Файл `tests/test_dwg_pdf_profile.py`:

- `_NATIVE`, `_NATIVE_1`, `_NATIVE_v1`, `_NATIVE_EN`, `_NATIVE_ENv`;
- `_TRANSLATION`, `_TRANSLATION1`, `_TRANSLATION2`;
- `RUS/ENG`, `- RUS`, `- ENG`;
- регистр, пробелы, дефисы, подчёркивания;
- двойное расширение, отсутствие расширения;
- Unicode: `Й`/`й`, `Ё`/`ё`;
- сохранение ревизии `-0/-1/-C`;
- невалидные/слишком короткие имена.

Ожидание: profile содержит правильный base и variant.

### 8.2. Unit-тесты кандидатов

`tests/test_dwg_pdf_candidates.py`:

- один PDF;
- два PDF (base/translation);
- два PDF в разных top-level;
- один PDF в том же каталоге;
- нет PDF;
- более 256 кандидатов в prefix-bucket;
- одинаковые base с разными ревизиями;
- пустые/нечитаемые пути.

### 8.3. Unit-тесты matcher

`tests/test_dwg_pdf_matcher.py`:

- exact → confidence 1.0;
- variant translation → translation PDF;
- native_en → translation PDF;
- base → base PDF;
- same-parent tie-break;
- same-top tie-break;
- deterministic order;
- unmatched reason;
- 0/1 PDF invariant.

### 8.4. Property-based

Если добавляем `hypothesis`:

- `parse_profile` идемпотентен;
- case/separator invariance;
- нет DWG с >1 PDF;
- перестановка PDF не меняет результат;
- одинаковый вход → одинаковый выход;
- `unmatched` не имеет `pdf_path`.

### 8.5. Golden dataset

`tests/test_dwg_pdf_golden.py`:

- 300 размеченных пар;
- отдельно 50 ambiguous;
- отдельно 25 unmatched;
- проверка каждой пары, не только counts;
- проверка `method`/`variant`;
- контроль SHA реестра.

### 8.6. DDS integration

`tests/test_native_file_service_v2.py`:

- `document_native_files` одна запись на PDF;
- существующий UI-контракт не сломан;
- `has_native`/download берут правильную копию;
- policy legacy/v1 переключается флагом;
- rebuild идемпотентен;
- ошибки файлов не роняют rebuild.

### 8.7. API/UI regression

- поиск: `has_native`, `native_file_name`;
- карточка: native download;
- старая ревизия: native icon на открытую ревизию;
- отсутствие PDF/native не ломает карточку.

### 8.8. Performance

`tests/benchmarks/test_dwg_pdf_perf.py`:

- 39 847 DWG + 157 213 PDF;
- цель: matcher < 5 s в текущем окружении;
- память < 512 MB;
- fuzzy ограничен bucket ≤256;
- нет O(N × M) на полном наборе.

### 8.9. Safety

- path traversal `..\`;
- UNC/диски/кириллица;
- очень длинные пути;
- symlink/reparse не следуется;
- duplicate DWG path;
- PDF path, отсутствующий в реестре;
- case-insensitive duplicate PDF.

## 9. Критерии приёмки

Функциональные:

```text
[DWG total]             39 847
[matched] + [unmatched] = total
у каждого DWG ≤ 1 PDF
у каждого matched PDF существует путь
0 duplicate DWG
0 invalid path
```

Качество:

- golden 300/300;
- precision на ручной выборке ≥ 98%;
- все 2 029 diff-строк классифицированы;
- 225 unmatched не содержат ложных «обязательных» пар;
- DDS native UI: 0 регрессий.

Производительность:

- matcher < 5 s;
- rebuild без блокировки UI > 1 s;
- память < 512 MB.

Совместимость:

- все существующие тесты DDS;
- schema v19 up/down;
- feature flag legacy/v1.

## 10. Риски и решения

| Риск | Решение |
|---|---|
| `_NATIVE_EN` может означать не translation, а английский оригинал | golden review + language sampling |
| Один PDF на несколько DWG | разрешено; отдельный audit |
| DDS ожидает одну native на PDF | не менять `document_native_files` |
| Ложная fuzzy-пара | порог + margin + bucket cap |
| Разные top-level с одинаковым именем | same-top/tie-break + ambiguous flag |
| NFKC/casefold меняет редкие имена | golden edge cases |
| Большой объём | индекс base, без stat/чтения файлов |
| Ошибки миграции | идемпотентная v19 + rollback drop table |

## 11. Решения, которые нужно подтвердить перед кодом

1. **Variant policy**: считать `_NATIVE_EN/ENv` английской версией,
   то есть предпочитать `_TRANSLATION.pdf`. Это заложено в план.
2. **DDS UI**: оставляем одну native-копию на PDF, а полную карту
   DWG → PDF храним отдельно. Это рекомендация.
3. **Порог precision**: 98% на ручной выборке; иначе снижаем
   fuzzy/языковые правила.
4. **Схема**: миграция v19 с новой audit-таблицей.

## 12. Готовность

План, архитектура, схема данных и тест-матрица готовы.

**Готов приступить к этапу 1 (чистый matcher + тесты) после
подтверждения четырёх решений выше.** Реализация ещё не начата:
текущий production-код DDS и `native_file_matcher` не изменялись.

Ближайший ожидаемый результат этапа 1:

```text
новый domain-модуль + 100% unit/property/golden тестов
+ CLI-отчёт по полному реестру
```

Без изменения UI и production-схемы на этом этапе.
