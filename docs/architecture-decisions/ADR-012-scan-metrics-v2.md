# ADR-012: Scan Metrics v2

| Поле | Значение |
|---|---|
| Дата | 2026-11-17 |
| Автор | mintusovayu |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-011 (scan diagnostics & metrics) |
| Фаза внедрения | 12 |

---

## Контекст

Первый полный прогон (44 346 PDF) показал, что `scan_metrics`
(ADR-011) недостаточно точен для решений по производительности:

- `files` и `errors` не привязаны к этапу: `hashing.errors`
  включал ошибки индексации, `extracting.files` — все обработанные
  файлы, а не извлечённые документы;
- нет `processed/indexed/skipped/duplicate` — нельзя понять, сколько
  документов реально извлечено и записано;
- только p50/p95, нет p99 и max — хвост распределения скрыт;
- нет разделения `bytes_read`/`bytes_written`;
- не сохраняется конфигурация прогона (workers, лимиты,
  commit interval), поэтому прогоны трудно сравнивать.

## Решение

Миграция **v10** добавляет в `scan_metrics`:

- `processed_files`, `indexed_files`, `skipped_files`,
  `duplicate_files`;
- `max_file_ms`, `p99_file_ms`;
- `bytes_read`, `bytes_written`;
- `config` — JSON-снимок параметров прогона.

Семантика по этапам:

| Этап | processed | indexed | skipped | duplicate | errors |
|---|---|---|---|---|---|
| `directory_scan` | найдено | 0 | 0 | 0 | 0 |
| `hashing` | все исходы | `TO_INDEX` | пропущено | дубликаты | ошибки хеша |
| `extracting` | попытки | планы | 0 | 0 | ошибки извлечения |
| `writing` | планы | записано | 0 | 0 | не записано |
| `total` | все файлы | документы | пропущено | дубликаты | все ошибки |

`bytes_read` — реально прочитанные файлы (хеширование новых и
дубликатов). `bytes_written` — суммарный размер успешно записанных
планов. `bytes` в `total` остаётся размером всего корпуса.

`ScanPipeline` ведёт отдельные счётчики этапов; глобальный
`ScanProgress.error_files` больше не используется как stage-ошибка.
Время файла измеряется для всех попыток, включая timeout/ошибки;
p99/max считаются по этому списку.

## Последствия

- Метрики пригодны для сравнения прогонов и поиска узких мест.
- +9 колонок в `scan_metrics`; запись выполняется в конце скана,
  накладные расходы пренебрежимы.
- API `/api/scan/{id}/metrics` расширяется полями.
- Исторические строки v9 получают значения по умолчанию (`0`/`NULL`).

## Результаты

Холодный baseline 44 346 PDF (2026-11-17): `total` 437,9 с.
После A/B конфигурации (8 hash / 10 extract / 16 executor / 1M):
`total` **323,2 с**, 41 395 документов, 2 951 дубликат, 0 ошибок;
avg 69,4 мс, p95 154,5, p99 672,1, max 19 781 мс; `bytes_read`
37,52 ГБ, `bytes_written` 33,78 ГБ; queue wait avg 815 мс,
process overhead avg 12,1 мс. Детали — `docs/scan-diagnostics-2026-11-17.md`.

## Ссылки

`dds_core/domain/models.py`, `dds_core/infrastructure/database.py`,
`dds_core/infrastructure/sqlite_scan_metrics_repository.py`,
`dds_core/application/scan_pipeline.py`, `dds_web/api.py`,
ADR-011, `docs/scan-diagnostics-2026-11-17.md`.
