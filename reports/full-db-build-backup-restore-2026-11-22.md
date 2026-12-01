# Полный цикл: создание БД, backup, restore, проверка

Дата: 2026-11-22
Рабочий каталог: `/home/amin/workspace/dds`
RD: `/run/media/amin/Shared/РД/` (NTFS, ro)

## 1. Ревизия рабочего каталога перед стартом

На момент начала работы:

- `dds_database_restored_20261120_0208.db` отсутствовала;
- `backups/` был пуст (остались только временные `-shm/-wal`
  от прерванной операции);
- `dds_file_names.db` (17 МБ) остался как отдельный экспорт;
- XLSX-реестр TQR пользователь переместил, в рабочем каталоге его нет;
- `dds_modules/` пуст;
- RD смонтирован: NTFS, read-only, 111 ГБ;
- PDF в RD: **44 346**, суммарно **34,943 ГиБ** (37 520 282 454 байт);
- `config.json`:
  - `db_path = dds_database_restored_20261120_0208.db`;
  - `rd_directory = /run/media/amin/Shared/РД/`;
  - `tqr_registry_path = null`;
  - auth: 15 пользователей, auto-login включён;
  - host/port: `0.0.0.0:8000`.

Перед стартом вручную очищены `backups/`, `.cleanup-backup-temp`,
старые runtime-файлы и сокет.

## 2. Создание БД и запуск

Запуск:

```bash
DDS_SCAN_QUEUE=1 \
DDS_RENDER_SOCKET=/home/amin/workspace/dds/.render.sock \
DDS_BUILD_HASH=scan-create-1.1.0 \
DDS_LOG_FILE=/home/amin/workspace/dds/dds-scan.log \
.venv/bin/python run.py --config config.json
```

Факты:

- схема создана автоматически: **v16**;
- supervisor `/healthz` готов через **25,4 с**;
- после восстановления — **35,1 с**;
- создан `dds_database_restored_20261120_0208.db`;
- scan-worker запущен автоматически (`DDS_SCAN_QUEUE=1`);
- стартовые native-файлы: найдено 4299, сопоставлено 0.

## 3. Первичное сканирование

Запуск через API:

```json
{"task_id": "command-1", "message": "Сканирование поставлено в очередь."}
```

Параметры:

| Параметр | Значение |
|---|---:|
| PDF в каталоге | 44 346 |
| Объём PDF | 34,943 ГиБ |
| Начало primary | 2026-11-22 22:26:01 |
| Конец primary | 2026-11-22 22:50:34 |
| Wall time primary | **1 472,2 с = 24 мин 32 с** |
| Indexed | **41 395** |
| Duplicates | **2 951** |
| Skipped | 0 |
| Errors | **0** |
| Throughput (all files) | **30,12 файла/с** |
| Throughput (indexed) | **28,12 документа/с** |

### Метрики этапов

`scan_metrics` (primary scan_id=1):

| Этап | Время | Файлов | Комментарий |
|---|---:|---:|---|
| directory_scan | 0,397 с | 44 346 | обход каталога |
| hashing | 1 323,81 с | 44 346 | параллельно с extracting |
| extracting | 1 328,115 с | 41 395 | p50 345,9 мс, p95 524,1 мс |
| writing | 192,89 с | 41 395 | запись батчей/FTS |
| total (метрика) | 1 328,116 с | 44 346 | без финализации/identifier rebuild |

Дополнительно:

```text
avg_file_ms      379,44
p50_file_ms      345,92
p95_file_ms      524,14
queue_wait_avg   3 704,54 мс
queue_wait_p95   4 669,17 мс
queue_wait_max  16 671,80 мс
```

Вывод: extracting был основным ограничением; writing занял
192,9 с, но шёл параллельно. Очередь ожидания в среднем 3,7 с —
заметный, но не критический overhead.

### UI/статусная строка primary

Статусная строка оказалась информативной. Примеры:

```text
Сканирование: 9.1% · извлечение текста · 4022/44346 ·
инд. 3500 · дубл. 522 · прошло 2:18 · ~23:04

Сканирование: 35.4% · хеширование · 15685/44346 ·
инд. 14100 · дубл. 1585 · прошло 7:37 · ~13:54

Сканирование: 92.4% · извлечение текста · 40996/44346 ·
инд. 38100 · дубл. 2896 · прошло 20:48 · ~1:42
```

Что работает:

- проценты;
- этап;
- processed/total;
- indexed/duplicates/errors;
- elapsed;
- ETA;
- текущий файл в `title`.

Точность ETA: на 9,1 % прогноз был 23:04, фактический primary
занял 24:32; на 35,4 % прогноз 13:54, осталось около 14 мин.
Оценка адекватная.

## 4. Вторичное сканирование

| Параметр | Значение |
|---|---:|
| Начало secondary | 2026-11-22 22:50:34 |
| Конец secondary | 2026-11-22 22:54:59 |
| Длительность | **265,6 с = 4 мин 26 с** |
| Metadata processed | **41 395 / 41 395** |
| Errors | 0 |
| Relations | 2 391 |
| Families | 22 160 |
| Family members | 40 167 |
| Native files | 1 939 |
| TQR registry entries | 0 |
| TQR resolutions | 2 656 |

Скриншот завершения:

`reports/scan-stage-02.png`

### Информативность secondary — неудовлетворительно

В журнале событий за весь secondary есть только:

```text
scan.secondary.started
scan.secondary.progress  processed=0 / 41395
scan.secondary.progress  processed=41395 / 41395
scan.secondary.completed
```

Нет промежуточных событий для:

- `metadata_update`;
- `document_relations`;
- `native_files`;
- `modules`.

В течение примерно 4,5 минут пользователь видит «вторичная
обработка 0 %», затем сразу «завершено». Это главный UX-дефект
этапа.

## 5. Итоговая БД

Размер: **3 001 765 888 байт** (2,8 ГиБ).

| Показатель | Значение |
|---|---:|
| schema_version | 16 |
| documents | 41 395 |
| FTS pages | 128 402 |
| page_text rows | 128 402 |
| documents with pages | 36 063 |
| documents without pages | **5 332 (12,88 %)** |
| relations | 2 391 |
| families | 22 160 |
| family members | 40 167 |
| identifiers | 3 121 277 |
| identifier_fts | 3 121 277 |
| native files | 1 939 |
| TQR resolutions | 2 656 |
| scan_errors | **0** |
| scan_metrics | 5 |

### Документы без текстовых страниц

5332 документа не попали в FTS:

| Верхний каталог | Документов без страниц |
|---|---:|
| Сторонние проекты | 4 765 |
| Проекты механ обр | 365 |
| TQR из OT | 156 |
| Объект 22 | 46 |

Распределение page_count:

```text
1 page  — 4 882 документа
2 pages —   152
3 pages —   110
4 pages —    47
5 pages —    66
...
0 pages —     2
```

Вероятная причина — PDF без текстового слоя (сканы/изображения).
Это **не ошибки индексатора**, но существенный пробел поисковой
полноты: поиск не найдёт текст в этих 12,88 % документов.

## 6. Ошибки и предупреждения

### `scan_errors` = 0

Ошибок уровня файла/сканирования в БД нет.

### MuPDF warnings

В `dds-supervisor-worker.log`:

```text
MuPDF error lines: 1 746
уникальных сообщений: 51
```

Топ:

```text
1082  syntax error: invalid key in dict
  46  cannot find XObject resource 'R73'
  46  cannot find XObject resource 'R70'
  46  cannot find XObject resource 'R67'
  44  cannot find XObject resource 'R61'
  ...
```

Оценка:

- это предупреждения библиотеки рендера/разбора PDF;
- они не помешали извлечь текст из 36 063 документов;
- они не попали в `scan_errors`;
- 1746 строк — шум в stderr, который стоит подавлять/агрегировать,
  иначе он маскирует реальные ошибки;
- связь с 5332 документами без текста требует отдельного
  разбора на уровне конкретных файлов.

### Slow query

В `dds-scan.log` один `db.query_slow`:

```text
INSERT OR REPLACE INTO tqr_resolutions ... — 1 229,97 мс
```

Не критично, но TQR-вставки стоит оптимизировать батчем.

## 7. Backup штатными средствами DDS

Создан через supervisor API:

```text
POST /api/bootstrap/backup
```

Файл:

```text
backups/dds_backup_20261122_225831.db.xz
```

| Параметр | Значение |
|---|---:|
| Исходная БД | 3 001 765 888 байт |
| Сжатый backup | **333 109 520 байт** |
| Коэффициент | **9,016 : 1** |
| Сжатие | **88,91 %** |
| Формат | xz |
| Создание | 22:58:31–23:08:21, около 9 мин 50 с |
| Валидация | `xz -t` — OK |
| Метаданные | schema 16, documents 41 395 |

Метаданные:

```json
{
  "source": "dds_database_restored_20261120_0208.db",
  "backup": ".../dds_backup_20261122_225831.db.xz",
  "created_at": "20261122_225831",
  "schema_version": 16,
  "documents": 41395,
  "size_bytes": 333109520,
  "compression": "xz"
}
```

Скорость backup ≈ 5,1 МБ исходной БД/с или 0,56 МБ
сжатого/с в среднем; узкое место — xz-компрессия и проверка
целостности.

## 8. Удаление и восстановление

После остановки приложения удалены:

```text
dds_database_restored_20261120_0208.db
... .db-wal
... .db-shm
... .auth.sqlite + -wal/-shm
... .scan_commands.sqlite + -wal/-shm
... .scan_events.sqlite + -wal/-shm
... .leader.lock
```

Восстановление выполнено DDS-функцией:

```python
restore_from_backup(
    "dds_database_restored_20261120_0208.db",
    "backups/dds_backup_20261122_225831.db.xz",
)
```

Результат:

```json
{
  "restored": true,
  "schema_version": 16,
  "documents": 41395,
  "preserved_original": ""
}
```

Проверка после restore:

```text
PRAGMA integrity_check  → ok (21,67 с)
PRAGMA foreign_key_check → 0 нарушений
documents               → 41 395
FTS pages               → 128 402
page_text               → 128 402
relations               → 2 391
families                → 22 160
identifiers             → 3 121 277
native files            → 1 939
scan_errors             → 0
```

Восстановленная БД: **3 003 359 232 байт** (на 1,6 МБ больше
исходной из-за checkpoint/WAL-состояния).

## 9. Проверка после восстановления

Приложение запущено на `http://127.0.0.1:8000`:

```text
/healthz → 200 ready
/        → 303
/api/themes → 200, 7 тем
```

Индекс:

```text
state = fully_indexed
indexed_files = 41 395
duplicate_files_on_disk = 2 951
new/modified = 0
search_available = true
```

Поиск:

```text
запрос: "гидро"
результат: 30 документов
status bar: "Индекс готов · 41395 док. · дубл. 2951"
```

Скриншот:

`reports/restored-search.png`

## 10. Полное тестирование

```text
unit/API .................................. 942 passed
smoke ..................................... 38 passed
bench_fast ................................ 6 passed
bench_slow (1000 PDFs) .................... 1 passed
ruff ...................................... passed
mypy ...................................... 192 files, strict
import-linter ............................. 5/5 kept
```

Benchmarks после восстановления:

```text
highlights_500_words   median 474,2 мкс
word_index_small       median 998,0 мкс
fork_latency           median 24,5 мс
search_query           median 91,5 мс
render_page_a4         median 124,7 мс
render_page_a1         median 192,5 мс
scan_full (1000 PDFs)  median 17,82 с
```

## 11. Найденные дефекты и оценки

### P1. `/api/scan/status` не отражает progress при queue-режиме

Во время primary API возвращал:

```text
processed_files=0, total=44346, status=running
```

тогда как UI SSE показывал 35–98 %. Причина: web-процесс читает
`scan_orchestrator`, а скан выполняется в отдельном scan-worker.
Статус обновляется только по завершении в `scan_state`.

Влияние: внешние мониторы/резервный polling не видят прогресс.

### P1. Secondary почти не даёт прогресса

Только 0 % и 100 %. Нет обновлений по metadata/relations/native/
modules, хотя secondary занял 4,5 минуты.

### P1. Финальный статус-бар не обновляется автоматически

После завершения secondary статус-бар показал:

```text
Состояние индекса неизвестно — обновите · поиск недоступен
```

Только после ручного `?refresh=true`:

```text
fully_indexed, 41395 док., 2951 дубл.
```

### P2. 5332 документа без текста

12,88 % индекса не имеет FTS-страниц. Нужна классификация:
сканы без OCR, пустые страницы, ошибки извлечения. Это влияет
на полноту поиска.

### P2. MuPDF-шум

1746 предупреждений в stderr. Нужна агрегация и отдельный
счётчик «PDF с предупреждениями», не смешивая с `scan_errors`.

### P3. TQR registry отсутствует

`tqr_registry_path=null`, `tqr_registry_entries=0`; при этом
`tqr_resolutions=2656`. Если TQR-реестр нужен, его надо
подключить и пересчитать.

## 12. Артефакты

```text
reports/scan-live-metrics.jsonl    282 сэмпла статус-бара/БД
reports/scan-stage-01.png          early primary
reports/scan-stage-02.png          secondary завершена
reports/restored-search.png        поиск после restore
backups/dds_backup_20261122_225831.db.xz
backups/...xz.json
dds-supervisor-worker.log          MuPDF warnings/scanner log
dds-scan.log                       app events + slow query
```

## 13. Итог

- БД создана с нуля: **41 395 документов**, schema v16.
- Primary: **24 мин 32 с**, 30,1 файла/с, 0 ошибок.
- Secondary: **4 мин 26 с**, 2 391 relation, 22 160 families,
  1 939 native.
- Backup: **333,1 МБ**, коэффициент **9,016:1**, сжатие 88,91 %.
- БД удалена и успешно восстановлена; integrity/foreign keys OK.
- Поиск после восстановления работает.
- Полный набор тестов и benchmark-ов пройден.
- Основные проблемы — не создание БД, а информативность
  статуса при queue/secondary и 12,88 % документов без текста.
