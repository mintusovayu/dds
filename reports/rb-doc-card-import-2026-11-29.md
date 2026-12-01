# Импорт RB_DocCard: алгоритм, схема и интерфейс

Дата: 2026-11-29
Статус: реализовано, проверено на копии production-БД

## 1. Входная выгрузка

`RB_DocCard.xlsx`:

```text
строк             59 419
WBS-кодов            302
дисциплин             47
DocTitle          45 156 уникальных
ObjectCode        25 167 пустых, 37 уникальных
```

Используемые колонки:

```text
DocCardName  — код документа без ревизии
WBScode      — WBS
Discipline   — дисциплина
DocTitle     — полное наименование
ObjectCode   — строительный объект
```

## 2. Схема: v20

Добавлены поля:

```text
documents.doc_title             TEXT NOT NULL DEFAULT ''
documents.building_object_code  TEXT
```

Существующее `documents.object_code` используется как **WBS**
(совместимость с фильтрами); оно обновляется из `WBScode`.
`building_object_code` — новый ObjectCode для столбца O.

Миграция:

```text
v19 → v20
```

## 3. Алгоритм сопоставления

1. `DocCardName` нормализуется: upper, удаляются все не-алфанумерические
   символы.
2. Для PDF-пути строятся кандидаты:
   - полный stem;
   - без `_Z\d+`;
   - без завершающей ревизии `-\d+`.
3. Совпадение только exact-normalized; fuzzy для RB не применяется.
4. Один код может соответствовать нескольким ревизиям PDF — обновляются
   все найденные документы.
5. Нет PDF на диске → строка попадает в `missing`, ничего не пишется.
6. TQR-документы не затрагиваются: в выгрузке TQR отсутствуют.

## 4. Preview/apply

API:

```text
POST /api/system/rb-doc-card/preview
POST /api/system/rb-doc-card/apply
```

Оба принимают `.xlsx` с компьютера администратора.

Preview:

```text
rows                 59 419
matched_rows         51 096
missing_rows          8 323
matched_documents    76 635
ambiguous_rows             0
```

На копии production-БД:

```text
apply                 5.4 s
updated_documents    76 635
WBS changes          31 628
discipline changes   32 880
DocTitle writes      76 635
ObjectCode writes    37 267
```

Повторный apply идемпотентен: `updated_documents=0`.

## 5. Интерфейс

В настройках администратора:

```text
Настройки → RB_DocCard
```

Элементы:

- выбор `RB_DocCard.xlsx`;
- «Проверить без записи»;
- preview со счётчиками;
- «Применить»;
- список отсутствующих кодов.

Файл загружается с рабочего компьютера через браузер.

## 6. Отображение

- В результатах поиска добавлен столбец **O** слева от T/A/F,
  такой же ширины, как T/A/F.
- Для пустого поискового запроса в колонке «Фрагмент» показывается
  полный `DocTitle`.
- Для непустого запроса отображается обычный сниппет.
- O показывает `building_object_code`, если он определён.

## 7. Фильтры

Существующий фильтр «Объект» переименован в **WBS**;
он фильтрует по `documents.object_code`, который теперь
синхронизируется из `WBScode`.

## 8. Проверка

```text
unit/API .......................... 1077 passed, 2 warnings
smoke/Playwright .................. 58 passed
ruff .............................. passed
mypy .............................. 216 files, strict
lint-imports ...................... 5 kept, 0 broken
```

Скриншоты:

- `reports/rb-search-empty.png`
- `reports/rb-settings.png`

## 9. Release

```text
dist/dds-1.1.8.zip
SHA-256: bae32f0ad1c2b5fa2092d7bac3a6ee02330a6555fd515906aa24d382521c5a83
files:   211
verify:  OK
```

## 10. Deployment

Target на момент сборки был недоступен:

```text
445/tcp closed
8000/tcp closed
```

Release 1.1.8 на target ещё не развёрнут; target работает на 1.1.6
(schema19). Для активации нужны:

1. deploy 1.1.8;
2. миграция v19 → v20 при старте;
3. импорт RB_DocCard (preview → apply).

До этого production не содержит DocTitle/ObjectCode и столбца O.
