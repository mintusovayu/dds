# Индекс неполный: разбор логов и исправление

Дата: 2026-11-29
Статус: исправлено

## 1. Что в логах target

Последний primary scan #24:

```text
processed_files = 157570 / 157570
indexed_files   = 0
duplicate_files = 3271
skipped_files   = 154253
error_files     = 46
status          = completed_with_errors
```

Ошибки:

```text
too_big  — 264 за всё время, в scan #24 — часть из 46
empty    — 96
corrupt  — 8
```

Это не сбой сканера:

- `too_big` — PDF больше лимита 500 МБ;
- `empty_file` — файл 0 байт;
- `corrupt` — PDF не открывается.

Повторное сканирование такие файлы не исправит.

## 2. Почему индекс считался неполным

`IndexStatusService._excluded_file_paths()` брал ошибки по
`last_scan_state()`. После primary всегда выполняется secondary,
поэтому последним оказывался scan_id secondary, у которого
**нет ошибок primary**.

В результате `too_big`/`empty`/`corrupt` файлы не попадали
в `excluded_paths` и учитывались как новые/непроиндексированные.
Отсюда сообщение:

```text
Индекс неполный. ... Запустите сканирование для оставшихся N файлов.
```

Но эти N файлов при повторном сканировании снова дают те же ошибки.

Дополнительно `too_big`-документы могли уже иметь запись
в `documents`, и проверка excluded выполнялась только для файлов,
которых нет в БД.

## 3. Исправление

- добавлен `last_scan_state_for_phase("primary")`;
- `_excluded_file_paths()` берёт ошибки последнего primary,
  даже если последним записан secondary;
- пути нормализуются (`\\` → `/`);
- excluded-проверка выполняется **до** проверки наличия в `documents`;
- `excluded_files` учитываются отдельно и не входят
  в `unindexed_files`;
- если все файлы исключены — состояние `no_source_files`
  с сообщением, что индексировать нечего.

Теперь при 46 ошибках:

```text
unindexed_files = 0
excluded_files  = 46
state           = fully_indexed
message         = индекс готов · ... · исключено 46
```

## 4. Проверка

Добавлен тест:

```text
test_excluded_files_come_from_primary_scan_after_secondary
```

Он проверяет secondary как последний scan_state, primary-ошибки,
`too_big`-файл в БД и отсутствие ложного `PARTIALLY_INDEXED`.

```text
unit/API .......................... 1083 passed, 1 skipped
smoke/Playwright .................. 61 passed
ruff .............................. passed
mypy .............................. 218 files, strict
```

## 5. Наблюдения по логам

- `/api/index/status` на target исторически занимал 7–10 минут;
  это отдельная проблема скорости, не признак сбоя.
- В старых версиях были `504` на 600 секундах; в 1.1.21+
  supervisor не обрывает refresh на 60 секундах.
- `indexed=0`, `skipped=154253` — нормальный инкрементальный
  результат: файлы уже были в индексе.

## 6. Release

```text
dist/dds-1.1.24.zip
SHA-256: 0682d04db56a34c65da4c0a1324bdf862061009d78db4586b2cf5068b65ea3a2
files: 214
verify: OK
```

Release загружен:

```text
D:\doc\DDS_CUTOVER\dds-1.1.24.zip
```

Target онлайн, но `C:\DDS\app` недоступен; production изменится
после ручного deploy.
