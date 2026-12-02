# Независимый структурный аудит DDS 1.1.92

Дата: 2026-12-02  
Версия: **1.1.92**  
Схема БД: **30**  
Target: `192.168.0.151`, 154 311 документов, 2 294 601 страница
текста.

## 1. Итоговая оценка

**Функциональное состояние — рабочее.  
Production readiness — AMBER: есть один P0 и несколько P1,
которые нельзя игнорировать при следующем stable-релизе.**

Что подтверждено:

- target работает на 1.1.92 / schema 30;
- поиск, cursor, page-size, темы и UI работают;
- D-04 завершён: `page_text.normalized_text` удалён, БД уменьшилась
  с 19.27 до 14.49 ГБ;
- unit 1220 passed, smoke 94 passed;
- D-01 doc-level FTS и keyset cursor работают.

Что не подтверждено как «закрытое»:

- P0: startup читает всю БД в память ради 16-байтовой сигнатуры;
- P1: FTS-диагностика скрывает рассинхронизацию page/doc FTS;
- P1: автоматическая миграция не делает backup;
- P1: page-size тегов ограничен 100, хотя UI разрешает 500;
- P1: coverage gate падает (line 79.58% < 80, branch 67.14% < 68);
- P1: CI performance gate использует устаревшую схему и падает;
- P1: релиз 1.1.92 собран из грязного рабочего дерева;
- P1: tag rebuild не полностью streaming, риск памяти;
- P1: target открыт напрямую через supervisor без reverse proxy/TLS.

## 2. Структурные схемы

- [Компоненты и взаимодействие](diagrams/components.png)
- [Startup / shutdown lifecycle](diagrams/startup-shutdown.png)
- [HTTP-запрос и авторизация](diagrams/request.png)
- [Scan pipeline и события](diagrams/scan-events.png)
- [БД и FTS schema30](diagrams/database.png)
- [Frontend state / pagination](diagrams/frontend-state.png)

## 3. Что проверялось

- статический разбор `dds_core`, `dds_web`, `run.py`, bootstrap,
  routers, workers;
- startup/shutdown и ResourceStack;
- HTTP/SSE/supervisor/auth;
- SQLite/FTS/query plans/migrations/backup;
- scan pipeline, process workers, отмена, journal/outbox;
- frontend search/tag state, cursor, page size;
- unit/smoke/coverage;
- target HTTP/API benchmark;
- CI-скрипты и релизная воспроизводимость.

## 4. Выполнение remediation-plan-v2

| Пункт | Статус | Комментарий |
|---|---|---|
| A-01…A-05 security | 🟢 | canonical IP, API auth, token fail-closed, security tests |
| B-01/B-02/B-04/B-05/B-06 lifecycle | 🟢 | ResourceStack, scan-worker tree, effective DB, leases, registry |
| B-03 multi-worker | 🟡 | осознанно заменён на «один web-worker + scan-worker»; plan-текст устарел |
| C-01…C-05 scan/events | 🟢 | cancel, terminal, gap, SSE, status authority; покрыто тестами |
| D-01 doc-level FTS | 🟢 | doc-level count/top-N + keyset cursor; temp B-tree остался (см. AUD-10) |
| D-02/D-05/D-06/D-07 | 🟢 | tag_evidence, startup probes, cleanup, query plans |
| D-03 tag rebuild | 🟡 | `_extract_all_tags` streaming, но evidence/relations/statements копятся |
| D-04 contentless FTS | 🟢 | schema30, normalized удалён, target 14.49 ГБ |
| E-01…E-04 frontend | 🟢 | search state, chips, SSE, cards; page size изменён по требованию |
| E-05 load tests | 🟡 | smoke есть, полноценного нагрузочного gate нет |
| F-01 clean checkout | 🔴 | текущее дерево грязное, 89 изменений, релиз 1.1.92 из него |
| F-02 CI gates | 🔴 | line 79.58%/branch 67.14% < gate; perf gate падает |
| F-03 architecture rules | 🟢 | budgets, layer contracts, docs checks |
| F-04 legacy cleanup | 🟡 | старые tools/доки не соответствуют v30 |
| F-05 observability | 🟡 | request/disk/backup/scan; нет FTS latency, lease age, event gap в metrics |
| G target rollout | 🟢 | target 1.1.92 / schema30, quick/integrity ok |

## 5. Ключевые находки

### AUD-01 — P0: startup читает всю БД в память

`run.py:134`:

```python
header = candidate.read_bytes()[:16]
```

На target БД 14.49 ГБ. Это загружает весь файл в RAM, чтобы проверить
16 байт. На машине с 8 ГБ это OOM/аномальный старт. Сигнатура уже
правильно читается в `database_diagnostics.py`; здесь осталась
регрессия.

**Действие:** читать ровно 16 байт:

```python
with candidate.open("rb") as stream:
    header = stream.read(16)
```

Добавить regression test на большой/разреженный файл.

### AUD-02 — P1: FTS-диагностика скрывает рассинхронизацию

`DatabaseManager.index_status()` использует `page_text` как признак
FTS и выставляет `fts_documents = page_text_pages`. Проверка на
временной БД: после удаления всех строк `document_search_fts`
`index_status()` всё равно вернул `requires_reindex=False`.

`database_diagnostics.py` также выставляет `fts_rows = page_text`,
поэтому `fts_parity` всегда true. `tools/scan_invariants.py` — то же.

Contentless FTS поддерживает `COUNT(*)`, поэтому проверка возможна:

```sql
SELECT COUNT(*) FROM text_index_fts;          -- 2 293 577
SELECT COUNT(*) FROM document_search_fts;     -- 154 060
SELECT COUNT(*) FROM page_text;               -- 2 293 577
```

**Действие:** проверять оба FTS count/presence; при рассинхроне
`requires_reindex=True` или degraded-режим; добавить тест.

### AUD-03 — P1: автоматическая миграция без backup

`run.py` по умолчанию `migration_mode=auto`; печатает
«рекомендуется backup», но не создаёт его. Target-скрипт 1.1.91
делал backup вручную. При следующем обновлении схемы обычный рестарт
снова выполнит destructive migration без точки отката.

**Действие:** обязательный backup перед migratable-миграцией либо
`migration-mode=ask`, либо fail-fast без backup.

### AUD-04 — P1: page-size тегов не соответствует API

UI разрешает 1–500. `SqliteTagRepository.search_tags` делает
`limit = min(int(limit), 100)`.

Проверка target:

```text
limit 50  -> 50 items
limit 100 -> 100 items
limit 500 -> 100 items, но total=136024
```

При выборе 500 UI строит пагинацию от 500, а получает 100 строк.
Это функциональный баг нового page-size.

**Действие:** либо разрешить 500 в tag service, либо ограничить
page-size тегов до 100 и явно показывать предел.

### AUD-05 — P1: coverage gate не проходит

Независимый прогон (coverage.py, branch=True):

```text
line coverage:   79.58% (gate 80%)
branch coverage: 67.14% (gate 68%)
COVERAGE GATE FAILED
```

CI `.github/workflows/code-quality.yml` выполняет
`coverage report --fail-under=80` и `check_coverage_gate --line 80
--branch 68`. Текущий CI quality job будет красным.

**Действие:** либо поднять покрытие тестами, либо явно пересмотреть
gate; текущее состояние «зелёное» не подтверждается.

### AUD-06 — P1: CI performance gate сломан schema30

`.github/workflows/code-quality.yml` вызывает
`tools/perf_smoke_gate.py`. Скрипт вставляет
`page_text.normalized_text`:

```text
sqlite3.OperationalError: table page_text has no column named normalized_text
```

То же относится к `tests/benchmarks/bench_fast.py` (старые колонки
`text_index_fts`). CI bench/perf gates несовместимы с текущей schema30.

### AUD-07 — P1: релиз собран из грязного дерева

Текущее состояние:

```text
git branch: agent/phase-f-clean-checkout
modified/untracked: 89
release: dist/dds-1.1.92.zip
```

`dds-1.1.92.zip` собран из рабочего дерева, а не из чистого
commit/tag. План F-01 требует clean checkout. Сейчас release
не воспроизводим из HEAD.

**Действие:** commit/tag, пересобрать release из clean checkout,
сравнить SHA.

### AUD-08 — P1: tag rebuild остаётся memory-heavy

`SqliteTagRepository.rebuild()` читает все документы, накапливает
`entities`, `evidence`, `relations`, затем строит полный список
`statements` и выполняет его одной транзакцией. При target
`tag_evidence` ~414 МБ, 136k тегов и 154k документов это может
дать большой пик RSS/OOM. D-03 в плане требовал streaming; сейчас
streaming только чтение страниц, но не запись.

**Действие:** писать evidence/relations батчами с controlled
transaction/checkpoint; измерить RSS full rebuild.

### AUD-09 — P1: target открыт напрямую через supervisor

Target отвечает на `0.0.0.0:8000` через
`DDS_SUPERVISOR_ALLOW_REMOTE=1`, без reverse proxy/TLS. Supervisor
сам проксирует запросы и SSE. Административные действия fail-closed
по токену — это хорошо, но весь пользовательский трафик и пароли
идут по HTTP в LAN.

**Действие:** nginx/IIS reverse proxy с TLS либо firewall только
на доверенную подсеть; проверить `DDS_TRUSTED_PROXY_CIDRS`.

### AUD-10 — P2: doc-level FTS всё ещё сортирует через temp B-tree

Query plan:

```text
SCAN document_search_fts ... MATCH
SEARCH d USING INTEGER PRIMARY KEY
USE TEMP B-TREE FOR ORDER BY
```

Count больше не группирует страницы (D-01 работает), но top-N
по BM25 сортирует совпавшие документы. Для широкого термина
(9700+ документов) это остаётся ценой. D-01 acceptance «no temp
B-tree» формально не выполнено.

**Действие:** materialized doc rank/keyset-friendly index либо
явно принять temp-sort с бюджетом p95.

### AUD-11 — P2: HTTP upload буферизуется в supervisor

`supervisor_http._proxy()` читает весь `Content-Length` в `body`
до отправки worker. Импорт XLSX допускает 100 МБ; неаутентифицированный
клиент может отправить большой Content-Length и занять память
supervisor. Нужен streaming/proxy limit.

### AUD-12 — P2: прочие риски

- `BackgroundTaskRegistry.stop()` после timeout делает cancel и
  очищает список, не дожидаясь завершения задач; возможен доступ
  к закрываемым ресурсам.
- `ConnectionPool.acquire_read()` ждёт соединение без timeout.
- `system/metrics` не публикует event gap/dropped, FTS latency,
  lease age, tag rebuild RSS (F-05 закрыт частично).
- `docs/deployment.md` говорит о сессиях в памяти, хотя используется
  SQLite auth store; `workers.py`/run.py/docs противоречат друг другу
  по multi-worker.
- `supervisor_http` в ветке `/api/bootstrap/backups` дважды вызывает
  `_send_json(403)`.
- `.pre-v30` plain backup не попадает в список backup-кандидатов UI;
  rollback возможен только вручную.

## 6. Замеры производительности target

Read-only, авторизованная сессия, 10 последовательных запросов:

```text
search «гидро» limit=50     p50 25.3 ms, p95 32.6 ms
search «корпус» limit=50    p50 23.8 ms, p95 31.6 ms
tags empty limit=50        p50 15.7 ms, p95 26.8 ms
tags «1550» limit=50       p50 125.2 ms, p95 131.3 ms
suggest «гид» limit=8       p50 8.7 ms, p95 17.4 ms
40 concurrent search / 8:  p50 87.8 ms, max 119.7 ms
```

Вывод: API/search не является главным узким местом. Tag substring
search — самый заметный пользовательский запрос; 125 ms приемлемо,
но `%LIKE%` сканирует 136k тегов.

## 7. План действий

### P0 — до следующего stable

1. Исправить AUD-01 (`read_bytes` → `read(16)`), regression test.

### P1 — до следующего production-релиза

1. AUD-02: реальная проверка page/doc FTS parity.
2. AUD-03: backup перед любой migratable-миграцией.
3. AUD-04: согласовать page-size тегов UI/API.
4. AUD-05/AUD-06: вернуть coverage и perf/bench gates в зелёное.
5. AUD-07: commit/tag и release из clean checkout.
6. AUD-08: streaming write для tag rebuild.
7. AUD-09: reverse proxy/TLS или firewall-ограничение.

### P2 — плановое улучшение

1. AUD-10: temp B-tree/ranks.
2. AUD-11: streaming upload.
3. AUD-12: shutdown/pool/metrics/docs/legacy tools.
4. Tag prefix index/trigram для substring search.
5. Решение по multi-worker зафиксировать в одном ADR и убрать
   противоречия из plan/docs.

## 8. Ограничения аудита

- Полный GitHub Actions не запускался; проверены локальные
  эквиваленты и coverage gate.
- Не воспроизводился OOM на 8 ГБ; AUD-01 подтверждён кодом и
  размером БД.
- Не выполнялся полный scan на target; использованы существующие
  stage-тесты и исторические метрики.
- Target-процессный RSS не измерялся.

## 9. Заключение

DDS после D-01/D-04 стал заметно лучше: поиск doc-level, schema30,
target 14.49 ГБ, cursor/page-size работают, тесты и smoke зелёные.
Но текущее состояние **не является полностью «закрытым» по
remediation-plan-v2**: есть P0 в startup, провал coverage/CI,
устаревшие CI-tools, грязный release и несколько P1 по
надёжности/памяти. Перед следующим stable-релизом нужно закрыть
P0 и P1, а не только functional UI.
