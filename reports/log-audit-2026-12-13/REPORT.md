# Аудит логов полного индексирования DDS

Дата анализа: 2026-12-13  
Источник: `dds_logs.zip`  
Период: **2026-12-12 10:38:40 — 2026-12-13 07:25:57 +03:00**

## 1. Краткий вывод

Логи **достаточны, чтобы восстановить общую картину полного сканирования**, но
**недостаточны для эксплуатационной диагностики**:

- общий итог скана есть;
- причины ошибок файлов есть;
- причины DWG-ошибок и HTTP 500 — **нет**;
- финализация 47 минут **не логируется**;
- 99,2% объёма логов — два шумовых потока, а не полезные события;
- supervisor не смог обновлять `dds-startup-status.json` на Windows,
  из-за чего UI показывал «database» вместо реального прогресса;
- `event_id` всегда 0, часть строк вообще без `event_type`.

Итоговая оценка: **AMBER по полноте, RED по шуму и диагностируемости сбоев**.

---

## 2. Объём и структура

| Файл | Строк | Период |
|---|---:|---|
| `dds.log.2` | 20 062 | 10:38:40 — 18:56:26 |
| `dds.log.1` | 20 191 | 18:56:26 — 18:56:30 |
| `dds.log` | 18 461 | 18:56:30 — 07:25:57 |
| `dds-supervisor-worker.log` | 3 594 | startup/worker stdout |

JSON-логов: **58 714**, без битых строк.  
Supervisor-лог: plain text, без wall-clock timestamp у большинства строк.

### Версии

| app_version | строк |
|---|---:|
| `1.4.15` | 58 617 |
| `1.4.37` | 97 |

Полное сканирование выполнялось на **1.4.15 / schema 37**; затем приложение
перезапущено на **1.4.37 / schema 38**. Логи не относятся к 1.4.38.

### Объём по типам

| Тип | Строк | Байт | Доля |
|---|---:|---:|---:|
| `scan.secondary.progress` | 46 182 | 23,98 МБ | **78,5%** |
| `pdf.no_text_layer` | 12 155 | 6,32 МБ | **20,7%** |
| `db.query_slow` | 141 | 0,14 МБ | 0,5% |
| `http.request_completed` | 86 | 41 КБ | 0,1% |
| `file.processing_failed` | 46 | 29 КБ | 0,1% |
| `dwg.scene.failed` | 36 | 13 КБ | 0,04% |
| `text` без `event_type` | 54 | 31 КБ | 0,1% |
| остальные lifecycle | 8 | 4 КБ | <0,1% |

**99,2% объёма — два шумовых потока.** Полезных событий — менее 1%.

---

## 3. Что произошло: полный скан

| Время | Событие |
|---|---|
| 10:38:40 | app.started |
| 10:39:12 | scan.started #1, каталог `D:\doc` |
| 10:39:25 | обход каталога: **160 216 файлов за 12,72 с** |
| 18:08:16 | хеширование завершено: дубликатов 3 426, ошибок 46, за 26 944 с |
| 18:09:05 | извлечение и запись: indexed 156 744, errors 46, 160 216/160 216 |
| 18:55:59 | `scan.completed`: `completed_with_errors`, elapsed 26 992 с |
| 18:56:01 | `scan.secondary.started` #2 |
| 18:56:37 | `scan.secondary.completed`: 156 744/156 744, errors 0 |

Фактическое окно от `scan.started` до `scan.completed` — **8 ч 16 мин**,
но `elapsed_seconds` в событии — **7 ч 30 мин**. Разница ≈ **46 мин 54 с** —
финализация, которая **не покрыта событиями прогресса**.

### Итоговые показатели

| Показатель | Значение |
|---|---:|
| Файлов | 160 216 |
| Проиндексировано | 156 744 (**97,82%**) |
| Дубликатов | 3 426 (2,14%) |
| Ошибок файлов | 46 (0,029%) |
| Страниц `page_text` / FTS | 2 324 375 / 2 324 375 |
| PDF без text layer | 12 155 (**7,76%**) |
| Вторичная фаза | 36 с |

Супервизор после рестарта подтвердил:
`документов=156744, FTS=156744, страниц=2324375, FTS=2324375`.

---

## 4. Ошибки и предупреждения

### 4.1 Файловые ошибки — 46

| Тип | Кол-во | Смысл |
|---|---:|---|
| `IndexPlanBuildError / too_big` | 33 | файл больше 500 МБ |
| `HashError` | 12 | пустой файл 0 байт |
| `IndexPlanBuildError / corrupt` | 1 | повреждённый файл |

Это корректно объяснённые, actionable ошибки: есть `file_path`,
`error_type`, `error_message`, `stage`, `scan_id`.

### 4.2 PDF без текстового слоя — 12 155

- 7,76% всех документов;
- это **WARNING на каждый файл**;
- сообщение одинаковое, без агрегата;
- именно этот поток дал 6,3 МБ логов.

Для scanned PDF это ожидаемо, но уровень/частота создают warning fatigue.

### 4.3 DWG scene failures — 36

Все 36:

- `event_type=dwg.scene.failed`;
- `level=INFO`;
- **нет** `doc_id`, `file_path`, `error_code`, `error_message`;
- соответствующие HTTP-запросы вернули **500**;
- `http.request_completed` тоже без `error_code`.

По этим логам нельзя понять, какой DWG и почему упал. Это **P0 по
диагностируемости**.

### 4.4 HTTP

| Статус | Кол-во |
|---|---:|
| 200 | 38 |
| 500 | 36 |
| 401 | 9 |
| 404 | 2 |
| 304 | 1 |

36 из 36 HTTP 500 — DWG scene/overlay-check. `client_ip` в событиях
отсутствует.

### 4.5 Tag index rebuild — ошибка после скана

```text
Не удалось перестроить индекс тегов: too many SQL variables
```

- время: 18:56:01;
- уровень: WARNING;
- следствие: теги/подсказки могли быть неполными до следующего rebuild;
- после рестарта 1.4.37 supervisor записал `Индекс тегов построен: 136634 записей`.

Ошибка не попала в `scan.completed` и не сделала статус
`completed_with_errors`, хотя это деградация индекса.

### 4.6 Slow queries — 141

| Bucket | Кол-во |
|---|---:|
| 1–10 с | 134 |
| 10–60 с | 5 |
| >60 с | 2 |

Максимум — **268,2 с**. Основные запросы:

- 78× `SELECT ... FROM documents LEFT JOIN document_family_members
  WHERE m.doc_id IS NULL`;
- 52× `SELECT ... FROM page_text WHERE doc_id IN (?,...100...)`;
- отдельные запросы до 63 с / 268 с.

Нет `rows`, `plan`, endpoint/operation context — сложно оптимизировать
без отдельного профилирования.

### 4.7 Тихие 47 минут

18:09:05 → 18:55:59:

- нет `scan.*` событий;
- нет стадии finalization;
- есть только `db.query_slow`;
- в 18:56:01 — ошибка tag rebuild.

Пользователь не может отличить «идёт финализация» от «зависло».

---

## 5. Supervisor: критическая ошибка статуса

В `dds-supervisor-worker.log` на 90-й секунде:

```text
Exception in thread Thread-1 (run):
...
File "C:\DDS\app\dds_web\bootstrap\startup_status.py", line 70,
in write_startup_status
PermissionError: [WinError 5] Отказано в доступе:
'dds-startup-status.json.tmp' -> 'dds-startup-status.json'
```

Следствия:

- поток обновления startup status умер;
- `dds-startup-status.json` перестал обновляться;
- maintenance UI показывал `phase=database` и «0%» почти всё время;
- backup 20,5 ГБ реально продолжался: снимок 227 с, сжатие до 6 633 с,
  миграция на 7 179 с, worker ready на 7 191 с;
- фактически startup занял ~2 часа, а не «20–40 минут».

Это одновременно:

- **P0 observability**;
- **P0 feedback_observability**;
- причина, почему пользователь не понимал, что происходит.

---

## 6. Удобство использования логов

### Сильные стороны

- NDJSON, машиночитаемый;
- есть `correlation_id`, `run_id`, `scan_id`, `app_version`,
  `build_hash`, `db_schema_version`, `db_id`;
- `scan.completed` содержит полный итог;
- ошибки файлов содержат понятные `error_type`/`error_message`;
- backup/migration хорошо видны в supervisor-логе;
- timestamp с явным `+03:00`.

### Дефекты

| ID | Дефект | Влияние |
|---|---|---|
| LOG-01 | `event_id` всегда `0` | нельзя упорядочить события |
| LOG-02 | 54 строки без `event_type`/`correlation_id` | смешанный формат, grep неоднороден |
| LOG-03 | `scan.phase.completed` без phase/name/duration | нельзя понять, какая фаза завершилась |
| LOG-04 | нет finalization-событий | 47 минут «тишины» |
| LOG-05 | `dwg.scene.failed` без причины, level INFO | 36 ошибок не диагностируются |
| LOG-06 | HTTP 500 без `error_code` | нельзя связать с ошибкой |
| LOG-07 | `pdf.no_text_layer` на каждый файл | 6,3 МБ шума |
| LOG-08 | `scan.secondary.progress` на каждый документ | 24 МБ за 36 с, 1 296 событий/с |
| LOG-09 | `scan.completed.elapsed` не включает финализацию | занижает длительность на 47 минут |
| LOG-10 | supervisor-лог без wall-clock timestamp | сложно сопоставить с JSON |
| LOG-11 | tag rebuild warning не меняет scan status | деградация индекса незаметна |
| LOG-12 | абсолютные пути и usernames в логах | чувствительные данные при передаче архива |

---

## 7. Аспектная оценка

| Аспект | Оценка | Комментарий |
|---|---|---|
| `observability` | **AMBER** | структура хорошая, но event_id/фазы/ошибки неполны |
| `feedback_observability` | **RED** | status writer упал; UI не знал реальный прогресс |
| `scan_indexing` | **AMBER** | итог полный; финализация невидима; tag rebuild warning |
| `database_queries` | **AMBER** | 141 slow query, максимум 268 с |
| `operations` | **AMBER** | backup/migration видны, но ETA/статус ненадёжны |
| `ui_experience` | **RED** | 2 часа «database/0%» без объяснения |
| `security_surface` | **WARN** | пути/имена в логах, нет политики redaction |
| `context_strategy` | **RED** | 99,2% объёма — шум; сигнал <1% |
| `database_storage` | **WARN** | tag rebuild failed; slow family query |
| `release_deploy` | **WARN** | логи 1.4.15, затем 1.4.37; версии смешаны |

---

## 8. Рекомендации

### P0

1. **Исправить `write_startup_status` на Windows**:
   - retry с backoff на `PermissionError`;
   - писать в файл с уникальным temp-именем;
   - не убивать heartbeat-поток;
   - тест с locked target file.
2. **Добавить finalization-события**:
   `scan.finalization.started`, stage, progress, `scan.finalization.completed`;
   включать это время в `elapsed`.
3. **Троттлить progress**:
   - `scan.secondary.progress` не чаще 1 раза/сек или 1%;
   - `pdf.no_text_layer` — агрегат `count + sample`, не per-file.
4. **Починить DWG/HTTP error logging**:
   - `level=ERROR`;
   - `doc_id`, `error_code`, `error_message`, `scene_version`;
   - HTTP 500 с `correlation_id` и `error_code`.
5. **Tag rebuild**:
   - chunk `IN`/SQL variables;
   - ошибка должна попадать в `scan.completed` как degraded/warning.

### P1

6. `scan.phase.completed`: phase, name, duration, counters.
7. Реальный монотонный `event_id`; schema version события.
8. Slow query: rows, plan, endpoint, threshold.
9. Supervisor log: wall-clock timestamp, JSON, run_id.
10. ETA backup по фактическому throughput, не «20–40 минут» константа.
11. Rotation: сжимать старые JSON-логи; хранить 30 дней.

### P2

12. Redaction путей/имён в экспортируемых логах.
13. `module_name` в secondary progress.
14. `client_ip`/`error_code` в HTTP событиях.
15. Дашборд «последний скан»: duration, stages, errors, slow queries.

---

## 9. Итог

Полный скан **успешен на 97,82%**: 156 744 документа, 2,32 млн страниц,
3 426 дубликатов, 46 объяснённых ошибок. Но логи плохо помогают
эксплуатации:

- 99,2% объёма — шум;
- 47 минут финализации невидимы;
- 36 DWG-ошибок без причины;
- status writer упал, и UI два часа показывал неверное состояние.

Приоритет исправлений: **status writer → finalization events →
throttling → error fields → slow queries**.
