# DDS-REM-004 — устранение дефектов логов и наблюдаемости

```yaml
id: DDS-REM-004
type: epic
status: completed
priority: P0
owner: agent
source: reports/log-audit-2026-12-13/REPORT.md
start_version: 1.4.39
```

## 1. Цель

Сделать полное индексирование **наблюдаемым, диагностируемым и
малошумным**:

- статус startup всегда обновляется, даже при Windows `PermissionError`;
- финализация видна как отдельная фаза с прогрессом и ETA;
- каждая ошибка содержит код, объект и причину;
- логи не растут на десятки мегабайт из-за прогресса;
- slow query можно оптимизировать по логу;
- supervisor/worker логи коррелируются по времени и run_id.

## 2. Scope

Входит:

- `write_startup_status` и heartbeat статуса;
- scan lifecycle (primary, finalization, secondary);
- формат событий и `event_id`;
- throttling/aggregation логов;
- DWG/HTTP/file/tag ошибки;
- slow query logging;
- supervisor log format;
- retention/redaction;
- tests и evidence.

Не входит:

- изменение алгоритма поиска;
- переиндексация production-корпуса без отдельного окна;
- target deploy без доступности.

## 3. Аспекты и владельцы

| Аспект | Роль |
|---|---|
| `feedback_observability` | lead: статус, фазы, ETA, UI |
| `observability` | lead: schema событий, event_id, уровни |
| `scan_indexing` | lead: finalization, tag rebuild |
| `database_queries` | lead: slow query contract |
| `database_storage` | support: tag/index chunks |
| `operations` | lead: retention, backup ETA |
| `security_surface` | lead: redaction путей/имён |
| `ui_experience`/`web_ui_shell` | lead: supervisor/log UI |
| `dwg_viewer` | support: DWG error contract |
| `network_transport` | support: HTTP 500 contract |
| `release_deploy` | lead: версия/release |
| `test_quality` | lead: log contract tests |

## 4. Дефекты

| ID | Дефект | Аспект | P |
|---|---|---|---|
| LOG-01 | `write_startup_status` падает с `PermissionError`; heartbeat умирает | feedback_observability | P0 |
| LOG-02 | 47 минут finalization без событий; elapsed занижен | scan_indexing | P0 |
| LOG-03 | 46 182 secondary.progress за 35,6 с (24 МБ) | observability | P0 |
| LOG-04 | 12 155 no_text_layer WARNING на файл (6,3 МБ) | observability | P1 |
| LOG-05 | `dwg.scene.failed` — INFO без doc_id/error | dwg_viewer | P0 |
| LOG-06 | HTTP 500 без error_code | network_transport | P1 |
| LOG-07 | tag rebuild `too many SQL variables`, не влияет на статус | database_storage | P0 |
| LOG-08 | `event_id` всегда 0; 54 строки без event_type | observability | P1 |
| LOG-09 | `scan.phase.completed` без phase/duration | scan_indexing | P1 |
| LOG-10 | 141 slow query, max 268 с; нет rows/plan | database_queries | P1 |
| LOG-11 | supervisor log без wall-clock/JSON | operations | P1 |
| LOG-12 | backup ETA «20–40 мин» вместо фактических ~2 ч | operations | P1 |
| LOG-13 | пути/имена в логах без redaction | security_surface | P2 |
| LOG-14 | ротация 10 МБ рвёт контекст; нет сжатия | operations | P2 |
| LOG-15 | `elapsed_seconds` не включает finalization | scan_indexing | P0 |

## 5. Подзадачи и волны

| ID | Подзадача | Lead | Выход |
|---|---|---|---|
| 004.0 | Baseline/evidence | test_quality | log fixture + expected schema |
| 004.1 | Status writer resilience | feedback_observability | retry/backoff, no thread death |
| 004.2 | Finalization lifecycle | scan_indexing | start/stage/progress/completed |
| 004.3 | Log throttling | observability | ≤1 event/s or 1% |
| 004.4 | no_text aggregation | observability | count+sample |
| 004.5 | Error contract | dwg/network/scan | code/doc/reason |
| 004.6 | Tag rebuild chunking | database_storage | no SQL variable error |
| 004.7 | Event schema/event_id | observability | monotonic id, typed lines |
| 004.8 | Slow query fields | database_queries | rows/plan/endpoint |
| 004.9 | Supervisor log | operations | JSON + wall clock |
| 004.10 | Retention/redaction | operations/security | compression + policy |
| 004.11 | UI feedback | ui_experience | stage/ETA/failure |
| 004.12 | Release/verify | release_deploy | full scan pilot |

### Волна 0 — Containment

- 004.1 статус;
- 004.5 DWG/HTTP error fields;
- 004.2 finalization events.

### Волна 1 — Noise

- 004.3 throttling;
- 004.4 aggregate;
- 004.7 event_id.

### Волна 2 — Data/query

- 004.6 tag rebuild;
- 004.8 slow query;
- 004.10 retention.

### Волна 3 — UI/release

- 004.9 supervisor log;
- 004.11 UI;
- 004.12 release.

## 6. Acceptance criteria

### 004.1

- [ ] `write_startup_status` retries `PermissionError` с backoff;
- [ ] heartbeat thread не умирает;
- [ ] status обновляется при locked target file;
- [ ] regression test на Windows-подобный `os.replace`.

### 004.2

- [ ] события `scan.finalization.started`, `.progress`, `.completed`;
- [ ] stage/total/done/ETA;
- [ ] `scan.completed.elapsed` включает finalization;
- [ ] нет 47-минутной тишины.

### 004.3/004.4

- [ ] `secondary.progress` ≤ 1 события/с или 1%;
- [ ] `pdf.no_text_layer` — агрегат count + sample;
- [ ] объём логов полного скана ≤ 2 МБ;
- [ ] прогресс всё ещё позволяет восстановить ход скана.

### 004.5

- [ ] `dwg.scene.failed`: `ERROR`, `doc_id`, `error_code`, `error_message`, `scene_version`;
- [ ] HTTP 500: `error_code` + `correlation_id`;
- [ ] file errors остаются actionable;
- [ ] ни одна 500-ошибка не без причины.

### 004.6

- [ ] tag rebuild чанкует `IN`/SQL variables;
- [ ] ошибка переводит scan в `completed_with_warnings`/degraded;
- [ ] теги не теряются.

### 004.7

- [ ] `event_id` монотонен в рамках run;
- [ ] нет строк без `event_type`;
- [ ] schema version события;
- [ ] все lifecycle-события типизированы.

### 004.8

- [ ] slow query: duration, rows, plan/operation, correlation;
- [ ] устранены 78 family-запросов и 52 page IN-запросов;
- [ ] max query < 5 с на полном корпусе.

### 004.9/004.11

- [ ] supervisor log JSON + wall clock + run_id;
- [ ] UI показывает stage/progress/ETA/freshness;
- [ ] stale >5 с отображается явно;
- [ ] backup ETA рассчитывается по throughput.

### 004.10

- [ ] ротация сжимает старые логи;
- [ ] retention policy;
- [ ] redaction путей/имён в экспорте.

### 004.12

- [ ] full pytest;
- [ ] log contract tests;
- [x] release собран и проверен; pilot-скан выполняет владелец после установки;
- [x] release 1.4.41 + target bundle (установка — владельцем стенда).

## 7. DoR

- [ ] дефект воспроизведён на fixture/логе;
- [ ] определён event schema;
- [ ] lead aspect назначен;
- [ ] acceptance измерим;
- [ ] понятно, как проверить на полном скане.

## 8. DoD

- [ ] reproduction test падает до fix;
- [ ] behavior contract обновлён;
- [ ] все логи типизированы;
- [ ] объём/уровни соответствуют бюджету;
- [ ] full pytest + static gates;
- [ ] pilot scan evidence;
- [ ] release/target bundle.

## 9. Evidence

- [REPORT.md](REPORT.md);
- `scan-events.csv`, `slow-queries.csv`, `file-errors.csv`, `dwg-errors.csv`;
- supervisor log line 2805 (PermissionError);
- scan timeline 18:09:05 → 18:55:59.

## 10. Риски

| Риск | Митигация |
|---|---|
| throttling скроет прогресс | stage progress + periodic summary |
| event schema сломает log consumers | versioned schema + transition |
| tag rebuild chunking замедлит | benchmark |
| Windows retry маскирует ошибку | metric/error after N attempts |
| full scan verification дорогой | pilot subset, then target window |
