# ZIP-архивы в хранилище РД: скан и ассоциация с PDF

Дата: 2026-11-28
Статус: реализовано сопоставление ZIP как native-формата

## 1. Полный скан хранилища

Скан `\\192.168.0.151\Share` (RD `D:/doc`):

```text
entries          223 598
files            222 782
dirs                 816
bytes            862.2 GB
errors                 0
elapsed           28.9 s
```

Артефакты:

- `reports/rd-inventory-2026-11-28/rd_files.csv`
- `reports/rd-inventory-2026-11-28/summary.json`

## 2. Архивы

```text
.zip             6 039   (194.19 GB)
.rar               878
.7z                651
```

Основная масса ZIP — `TDM` (5 985).

Содержимое ZIP (по central directory):

```text
с PDF             1 106
с XLS/DOC         3 016
с DWG/DXF         2 440
не ZIP            531  (RAR/7z/повреждённые)
```

## 3. Сопоставление имён ZIP ↔ PDF

Нормализация имени без расширения:

```text
_NATIVE, _ARCHIVE, _АРХИВ
пробелы/дефисы/подчёркивания
Unicode/casefold
```

Результат на текущем скане:

```text
точных ZIP→PDF      3 436
без пары            2 603
несколько PDF         26
```

Непáры — в основном:

- проектные архивы (`Объект ...zip`, `PDF.zip`);
- архивы с PDF, которых нет на диске separately;
- RAR/7z, переименованные в `.zip`;
- архивы без PDF (только XLS/DOC/DWG).

## 4. Алгоритм

1. ZIP включается в `NATIVE_FILE_EXTENSIONS`.
2. Имя нормализуется и сравнивается с PDF:
   - exact normalized stem;
   - предпочтение same parent;
   - variants `_NATIVE`, `_ARCHIVE`, `_АРХИВ`;
   - для ZIP fuzzy-похожесть **не применяется**: только exact
     normalized stem (иначе EDS/TBE и подобные коды дают ложные связи).
3. Приоритет native:
   ```text
   DWG/DXF
   ZIP
   XLSX/XLS/DOCX/DOC/...
   ```
   ZIP предпочтительнее отдельного office-файла, но не DWG.
   На текущем скане exact-связей ZIP→PDF — **3 428**;
   fuzzy-связей ZIP нет.
4. Один ZIP может быть выбран для нескольких PDF с одинаковым stem;
   `document_native_files` хранит одну связь на PDF.
5. Содержимое ZIP **не распаковывается** при native-rebuild:
   - это дорого для 194 ГБ и 6 тыс. архивов;
   - проектные архивы содержат десятки PDF и не должны
     ассоциироваться с одним документом.
6. Content-aware audit (отдельный инструмент):
   - читает только central directory;
   - предлагает связь только если в архиве ровно один PDF
     и он однозначно совпадает с внешним PDF;
   - multi-PDF архивы классифицируются как collection и не связываются.

## 5. Изменения в программе

- `NATIVE_FILE_EXTENSIONS` дополнен `.zip`.
- `native_file_matcher._EXTENSIONS`: `.zip` = 90.
- `_SUFFIX_RE`: добавлены `archive`/`архив`.
- ZIP проходит через существующий native download/UI:
  `application/zip` уже поддерживается.
- Добавлены тесты:
  - `test_zip_archive_is_editable_package`;
  - `test_zip_is_preferred_over_office_but_not_over_dwg`;
  - `test_zip_archive_suffix_is_normalized`;
  - `test_zip_archive_is_matched_as_native`.

## 6. Ограничения

- `.rar`/`.7z` не включены в native-форматы; их 1 529 шт.
- 531 `.zip` не являются ZIP-контейнерами (RAR/7z/повреждены).
- Content-aware fallback не включён в production native-rebuild:
  цена чтения central directory всех архивов ~225 с на SMB.
- Проектные архивы-коллекции не ассоциируются с одним PDF.

## 7. Проверка

```text
unit/API .......................... 1072 passed, 1 skipped
smoke/Playwright .................. 57 passed
ruff .............................. passed
mypy .............................. 215 files, strict
```

## 8. Release

```text
dist/dds-1.1.7.zip
SHA-256: 9cbe4a4ec45bb8d1fff8c976b399f7c121bbcfe8f04214eba6b2de1c2d031b6c
```

Пакет загружен на target:

```text
D:\doc\DDS_CUTOVER\dds-1.1.7.zip
```

Для появления ZIP в native-таблице target нужен deploy 1.1.7
и повторный scan. На target пока работает 1.1.6.
