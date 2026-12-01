# Полный цикл DDS 2026-11-23

## 1. Исходная ревизия

Пользователь удалил все копии БД и переместил реестр TQR.

До старта:

```text
database/                 пусто
database/backups/         пусто
config db_path            database/dds_database_restored_20261120_0208.db
config tqr_registry_path  docs/Реестр TQR сводный по всем дисциплинам с вкладками.xlsx
PDF в RD                  44 346
```

RD смонтирован NTFS read-only.

## 2. Запуск и создание БД

```text
DDS_BUILD_HASH=full-cycle-2026-11-23
```

- схема создана автоматически: **v16**;
- supervisor `/healthz` готов через **29,5 с**;
- создана `database/dds_database_restored_20261120_0208.db`;
- scan-worker запущен;
- TQR-реестр импортирован: **219 строк**.

## 3. Primary-сканирование

| Параметр | Значение |
|---|---:|
| Начало | 05:54:23 |
| Конец | 06:23:14 |
| Wall time | **28 мин 51,6 с** |
| Файлов | 44 346 |
| Indexed | **41 395** |
| Duplicates | **2 951** |
| Errors | **0** |
| Throughput all | **25,61 файла/с** |
| Throughput indexed | **23,91 документа/с** |

### Метрики этапов

| Этап | Время | Файлов |
|---|---:|---:|
| directory_scan | 0,442 с | 44 346 |
| hashing | 1 585,423 с | 44 346 |
| extracting | 1 589,462 с | 41 395 |
| writing | 200,857 с | 41 395 |
| total metric | 1 589,463 с | 44 346 |

Extraction:

```text
avg 454,998 мс
p50 382,229 мс
p95 685,538 мс
queue wait avg 4 438,331 мс
queue wait p95 7 904,250 мс
queue wait max 18 400,846 мс
process overhead avg 333,166 мс
```

Разница между scan_metrics (1 589 с) и wall time (1 731 с)
≈ **142 с** — финализация и перестройка identifier-index.

## 4. Статусная строка primary

Статус API и UI показывали:

```text
процент
этап
processed/total
indexed/duplicates/errors
elapsed
ETA
current_file
```

Пример:

```text
Сканирование: 55,9% · извлечение текста · 24 771/44 346 ·
инд. 22 700 · дубл. 2 071 · прошло 12:36 · ~9:57
```

ETA была рабочей и снижалась по мере обработки.

## 5. Secondary

| Параметр | Значение |
|---|---:|
| Начало | 06:23:14 |
| Конец | 06:28:07 |
| Длительность | **4 мин 52,8 с** |
| Metadata | 41 395 |
| Relations | **2 632** |
| Families | **22 160** |
| Native files | **1 940** |
| Errors | 0 |

### Информативность secondary

Добавленные stage-события работают:

```text
metadata_update
document_relations
native_files
```

Но **процент внутри document_relations остаётся 0 %**
до самого завершения. Пользователь видит этап, но не прогресс
внутри тяжёлой стадии.

Оценка: **частично удовлетворительно**. Этап понятен, но
ETA/процента для relations/native по-прежнему нет.

## 6. Предупреждения о PDF без текста

В этом прогоне проявился дефект:

```text
textless_with_annotations = 0
textless_without_annotations = 5330
pdf.no_text_layer events = 5330
```

Причина: `build_index_plan_in_subprocess` не передавал
`has_annotations`/`annotation_count` в итоговый `IndexPlanResult`.
Поля терялись после subprocess.

Дефект исправлен:

```python
return IndexPlanResult(..., has_annotations=result.has_annotations,
                       annotation_count=result.annotation_count)
```

Проверка исправления на реальном PDF:

```text
PLN-002: pages=0, has_annotations=true, annotation_count=347
```

Полный диагностический проход по 5 332 PDF:

```text
textless_total               = 5 332
textless_with_annotations    = 2 109 (39,5 %)
textless_without_annotations = 3 223
annotation_count_total       = 543 262
```

Два PDF имеют 0 страниц и не попали в warning-события;
их нужно классифицировать как `corrupt`.

Текст аннотаций **не извлекался** — только счётчики.

## 7. Backup

Штатный supervisor backup:

```text
POST /api/bootstrap/backup
```

Файл:

```text
database/backups/dds_backup_20261123_063858.db.xz
```

| Параметр | Значение |
|---|---:|
| Исходная БД | 3 003 547 648 байт |
| Сжатый backup | **332 246 768 байт** |
| Коэффициент | **9,040 : 1** |
| Сжатие | **88,94 %** |
| Формат | xz |
| Создание | 06:38:58–06:48:44, **9 мин 46 с** |
| `xz -t` | OK |
| schema | 16 |
| documents | 41 395 |

## 8. Удаление и восстановление

Удалены основная БД и все sidecar-файлы. Восстановление выполнено
DDS-функцией `restore_from_backup`.

Результат:

```json
{
  "restored": true,
  "schema_version": 16,
  "documents": 41395
}
```

Проверка:

```text
PRAGMA quick_check       → ok
PRAGMA foreign_key_check → 0
documents                → 41 395
FTS pages                → 128 402
relations                → 2 632
identifiers              → 3 121 277
TQR entries              → 219
scan_errors              → 0
```

Восстановленная БД: **3 005 112 320 байт**.

## 9. Проверка после restore

```text
http://127.0.0.1:8000/
/healthz → 200 ready
```

Индекс:

```text
fully_indexed
41 395 документов
2 951 дубликат
search_available = true
```

Поиск:

```text
"гидро" → 30 документов
```

Скриншот:

`reports/full-cycle-restored-search.png`

## 10. Тесты

```text
unit/API .................................. 951 passed
smoke ..................................... 40 passed
bench_fast ................................ 6 passed
bench_slow (1000 PDFs) .................... 1 passed
ruff ...................................... passed
mypy ...................................... 192 files, strict
```

## 11. Ошибки и оценки

### P1. Потеря has_annotations/annotation_count в subprocess

- обнаружено при анализе результатов;
- исправлено;
- покрыто проверкой на реальном PDF;
- в текущей БД scan_metrics содержит старые нулевые значения;
  корректная статистика получена отдельным diagnostic pass:
  2 109 / 3 223.

### P1. Secondary не показывает процент внутри relations/native

- stage-события есть;
- 0 % до завершения;
- ETA для secondary отсутствует.

### P1. 0-page PDF

Два PDF не вошли в warning `no_text_layer`:

```text
TQR из OT/1800-7430-250-TQR-035-C.pdf
.../1800-3220-270-DIA-007-1.pdf
```

Их нужно классифицировать как `corrupt` и показывать отдельно.

### P2. 39,5 % textless PDF имеют аннотации

Но это только статистика; текст аннотаций не индексируется
по принятому решению.

## 12. Артефакты

```text
reports/full-cycle-metrics.jsonl        195 сэмплов
reports/full-cycle-primary.png           UI primary
reports/full-cycle-restored-search.png   поиск после restore
reports/textless-annotation-counts.json  полный подсчёт аннотаций
database/backups/dds_backup_20261123_063858.db.xz
database/backups/...xz.json
```

## 13. Итог

- БД создана: 41 395 документов, schema16.
- Primary: 28 мин 51,6 с, 25,61 файла/с, 0 ошибок.
- Secondary: 4 мин 52,8 с.
- Backup: 332,2 МБ, коэффициент 9,04:1, сжатие 88,94 %.
- БД удалена и восстановлена; integrity/FK OK.
- Поиск и TQR работают.
- Полный набор тестов и benchmark-ов пройден.
- Найдена и исправлена ошибка статистики аннотаций;
  текущая БД хранит старые нулевые значения до следующего скана.
