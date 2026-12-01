# DWG → PDF matcher: Stage 2 — shadow evaluation

Дата: 2026-11-27
Статус: **completed — ready for Stage 3**

## 1. Что проверено

Полный реестр РД:

```text
DWG                      39 847
PDF                     157 213
```

Сравнение нового matcher-а v1 с текущим DDS:

```text
v1 matched                39 622
v1 unmatched                 225
DDS matched               37 598
DDS unmatched              2 249
совпало                   37 596
diff с DDS                     2
есть только в DDS              0
новых связей v1             2 024
```

Из 2 024 новых:

```text
variant_exact             2 010
similar                      11
exact_same_parent              1
exact_same_top                 2
```

Новые связи по вариантам:

```text
native_en                 1 861
native_v1                   100
translation_2                29
native_2                     10
translation                   1
native_env                    6
native                        3
base                        239
```

## 2. Классификация 2 расхождений

Оба расхождения — одна и та же ситуация: два PDF с одинаковой
нормализованной базой, один в `Обменник/.../PDF`, другой в
`Листы АН/...`.

DWG находится в:

```text
Обменник\Попов\1800-5500-265-TQR-001-C1\Листы АН\RU
```

v1 выбирает PDF в том же top-level:

```text
Обменник\...\RU\PDF\...
```

DDS выбирает:

```text
Листы АН\...
```

Решение: **v1 предпочтителен** — он сохраняет контекст каталога
DWG и выбирает более близкий путь. Оба случая отмечены
`review_priority=high` в `diffs.csv`.

## 3. Новые связи

Все 2 024 новых PDF существуют в реестре.
2 010 из них — exact/variant exact; 11 — similarity fallback
с confidence 0.923–0.99.

Все 11 similarity-случаев вынесены в high-priority review:

```text
_TRANSLATION2v → _TRANSLATION1v
A9PK ... - RUS/- ENG → базовый PDF
A9PK ... -P2 → -P PDF
_EN → базовый PDF
```

Они не блокируют Stage 3, но должны быть проверены перед
production-включением.

## 4. 225 DWG без PDF

Все 225 строк сохранены как `unmatched`; они не получают
искусственную пару. Причины:

```text
нет PDF с той же базой
похожесть ниже порога / неоднозначно
```

Это в основном исходные/рабочие DWG без PDF-пары.

## 5. Golden review

Сформирован набор **300** строк со всеми рискованными случаями:

```text
dds_diff                       2
new_similar                   11
unmatched                    225
new_exact (sample)            30
dds_same (sample)             32
```

Файл:

- [golden_review.csv](../reports/dwg-pdf-stage2/golden_review.csv)
- [golden_manifest.json](../reports/dwg-pdf-stage2/golden_manifest.json)

Манифест:

```text
sha256 b7bb8176e7bb32bb82b8c333cdae85e7dad290e3bcfb639cb880024b5508feeb
```

Все 225 unmatched и 11 similarity включены в golden — выборочная
проверка не скрывает самые рискованные случаи.

## 6. Артефакты Stage 2

- [summary.json](../reports/dwg-pdf-stage2/summary.json)
- [diffs.csv](../reports/dwg-pdf-stage2/diffs.csv)
- [new_matches.csv](../reports/dwg-pdf-stage2/new_matches.csv)
- [same_dds.csv](../reports/dwg-pdf-stage2/same_dds.csv)
- [only_dds.csv](../reports/dwg-pdf-stage2/only_dds.csv)
- [golden_review.csv](../reports/dwg-pdf-stage2/golden_review.csv)

Скрипт:

```text
tools/dwg_pdf_shadow.py
```

## 7. Тесты и производительность

Stage 1 matcher:

```text
unit/API .......................... 1056 passed, 1 skipped
smoke/Playwright .................. 53 passed
ruff .............................. passed
mypy .............................. 210 files, strict
lint-imports ...................... 5 kept, 0 broken
```

Matcher на полном реестре:

```text
2.45 s
440.7 MiB max RSS
```

## 8. Acceptance gates

- [x] v1 покрывает все 37 598 текущих DDS-связей;
- [x] нет `only_dds`;
- [x] только 2 расхождения DDS/v1, оба объяснены;
- [x] все 225 unmatched явно сохранены;
- [x] все 2 024 новых PDF существуют;
- [x] 11 similarity-случаев выделены в high-priority review;
- [x] golden 300 строк сформирован;
- [x] производительность < 5 s;
- [x] production-код DDS/схема/UI не изменялись.

## 9. Готовность к Stage 3

Stage 3 — persistence:

1. миграция v19;
2. таблица `document_dwg_pdf_links`;
3. repository;
4. rebuild/audit;
5. feature flag `legacy|v1`;
6. без изменения UI на этом шаге.

**Stage 2 закрыт. Готов к Stage 3.**

Перед production-включением остаются:
- просмотреть 11 similarity-случаев;
- подтвердить политику `_NATIVE_EN → _TRANSLATION`;
- просмотреть 225 unmatched;
- подписать 2 расхождения v1/DDS.
