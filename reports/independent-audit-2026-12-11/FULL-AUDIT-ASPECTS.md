# Full DDS audit by aspects — 2026-12-12

## Scope

Аудит read-only по исходному коду, конфигурации, шаблонам, статике,
тестам и aspect/behavior-каталогу. Дополнительно использованы
независимые read-only аудиты сети/async, БД/locks, security/UX и
DWG/scan. Runtime-код в рамках аудита не менялся; каталог аспектов
расширен.

Ограничение: это статический аудит. Для P0/P1 ниже указаны тесты,
которые нужно добавить/расширить; часть находок не воспроизводилась
под нагрузкой.

## Aspect catalog

В `architecture/aspects.yaml` теперь **25 аспектов**. Полный перечень:

| # | Aspect | Назначение | Behavior contract |
|---:|---|---|---|
| 1 | `startup_lifecycle` | entrypoint, config, preflight, recovery, lifespan | yes |
| 2 | `supervisor_control` | supervisor process/admin/maintenance UI | yes |
| 3 | `backup_restore` | snapshot/compress/verify/restore/lock | yes |
| 4 | `database_storage` | SQLite schema/migrations/repositories | yes |
| 5 | `scan_indexing` | scan phases/state/leases/indexer | yes |
| 6 | `search_retrieval` | FTS5/query/ranking/snippets/tags | yes |
| 7 | `documents_preview` | card/metadata/relations/office/PDF | yes |
| 8 | `dwg_viewer` | DWG sidecar/scene/tiles/cache/viewer | yes |
| 9 | `auth_access` | users/sessions/password policy | yes |
| 10 | `web_ui_shell` | FastAPI web shell/templates/static | yes |
| 11 | `observability` | metrics/health/telemetry/logs | yes |
| 12 | `release_deploy` | release archive/target/deploy | yes |
| 13 | `platform_tooling` | CLI/checks/governance | yes |
| 14 | `domain_contracts` | domain models/protocols/events | yes |
| 15 | `platform_shared` | shared caches/helpers/pools | yes |
| 16 | `network_transport` | HTTP/SSE/WS/proxy/timeouts | yes |
| 17 | `async_runtime` | event loop/executors/processes/timeouts | yes |
| 18 | `feedback_observability` | progress/status/errors/loading/SSE | yes |
| 19 | `concurrency_locks` | maintenance/scan/cache/leader locks | yes |
| 20 | `database_queries` | tables/indexes/query plans/FTS parity | yes |
| 21 | `security_surface` | auth/CSRF/headers/token/secrets/path | yes |
| 22 | `ui_experience` | tokens/layout/loading/empty/error/a11y | yes |
| 23 | `dwg_quality` | reader completeness/geometry/quality | yes |
| 24 | `usage_scenarios` | admin/user journeys | yes |
| 25 | `architecture_unification` | layers/interfaces/models/symmetry | yes |

Проверки каталога:

```text
aspects OK: 25 aspects, every scoped file claimed
behavior OK: 25 contracts
```

`behavior` contracts теперь есть для **всех 25 аспектов**; они
перечислены в `architecture/behavior/required.yaml` и проверяются
`tools/check_behavior.py --check`. Контракт фиксирует baseline
поведения и traceability, но не заменяет тесты: часть контрактов
(особенно scan/network/async) требует синхронизации с кодом в рамках
P1-исправлений.

## Requested dimensions → aspects

| Запрошенная область | Аспекты |
|---|---|
| сеть клиент/сервер | `network_transport`, `supervisor_control`, `auth_access` |
| синхронность/асинхронность | `async_runtime`, `concurrency_locks` |
| обратная связь в любой ситуации | `feedback_observability`, `ui_experience` |
| взаимная работа/блокировки | `concurrency_locks`, `backup_restore`, `scan_indexing` |
| БД/таблицы/запросы | `database_storage`, `database_queries` |
| архитектура/унификация/интерфейсы/модели | `architecture_unification`, `domain_contracts` |
| безопасность | `security_surface`, `auth_access` |
| интерфейс/унификация | `ui_experience`, `web_ui_shell` |
| DWG reader/полнота/качество | `dwg_viewer`, `dwg_quality` |
| сценарии admin/user | `usage_scenarios` |
| индексация/сканирование | `scan_indexing`, `search_retrieval` |

## P0 — требуют исправления до следующего production-релиза

### P0.1 IP-автологин выдаёт admin-сессию без пароля

`auth.auto_login` включён, а в `ip_user_map` есть admin-учётки.
`auto_login.py:365-372` резолвит пользователя по IP, `:532` создаёт
сессию; проверки устройства/MAC нет. Любой хост, получивший этот
LAN-IP, получает admin-доступ к settings/scan/DB.

Затронуты: `auth_access`, `security_surface`.
Нужно: убрать admin из IP-map, требовать step-up/пароль для admin,
зафиксировать риск в security docs.

### P0.2 Restore уничтожает WAL повреждённой БД

`_restore_from_backup_locked` копирует только основной файл
(`database_recovery.py:252-258`), затем заменяет original (`:261`) и
удаляет `-wal`/`-shm` и scan-sidecar WAL (`:155-179`, `:269`).
Именно WAL часто содержит последние целые данные для `.recover`.

Затронуты: `backup_restore` (`restore-atomic`).
Нужно: сохранять WAL/SHM рядом с `*.corrupt.*` (fsync) или
переносить их в preservation-set до replace.

## P1 — корректность, наблюдаемость, безопасность

### Scan/indexing

- **Heartbeat умирает молча.** `_heartbeat_loop` без try/except
  (`scan_orchestrator.py:788-800`); один `database is locked` убивает
  задачу, через 120 с UI видит `interrupted`, хотя scan продолжает
  писать. Инвариант `scan-lease` нарушен.
- **Terminal write может упасть.** `complete_scan` вызывает
  `validate_scan_transition` (`sqlite_scan_state_repository.py:144-161`);
  если состояние уже `interrupted`, бросается ошибка до публикации
  `ScanCompleted`; `_on_scan_done` молча извлекает exception
  (`routers/scan.py:76-90`).
- **Контракт состояний разошёлся с кодом.** В `ScanStatus`
  нет `stopping/cancelled/failed` (`domain/models.py:130-150`), а
  behavior-контракт их объявляет; `check_behavior` проверяет только
  YAML, не код.
- **CAS отсутствует.** `complete_scan` — read-then-write без
  условия по status; гонка с cancel/stale-recovery.
- **Cancellation не останавливает finalization.** `remove_missing_documents`
  (`scan_finalization.py:53-96`) не проверяет `cancel_requested`.
- **SSE дубли/scan_id=0.** Подписка создаётся до replay, replay идёт
  из журнала; relay публикует те же события. Snapshot жёстко
  `scan_id: 0` (`routers/scan.py:547`, `:583`, `:610-634`).

### Search/DB

- **FTS теряет `doc_title`.** Writer строит doc-body без doc_title
  (`sqlite_index_writer.py:144-148`), а v30 migration индексирует
  `COALESCE(d.doc_title,'')` (`database.py:1905-1912`). RB_DocCard
  обновляет `documents.doc_title` без refresh FTS; parity-проверка
  сравнивает только COUNT и не видит рассинхрон.
- **Два migration-пути индексируют разный text.** Migrated DB —
  `normalized_text`, legacy rebuild — raw page text (`database.py:2110-2116`);
  результаты зависят от истории установки.
- **Module filters дают дубли и неверный total.** Count `COUNT(*)`
  без DISTINCT, q1 join module views (`fts5_search_backend.py:325-354`);
  empty-query path использует DISTINCT, paths асимметричны.
- **Relation rebuild держит один transaction на весь корпус.**
  `write_batch` копит все statements и коммитит один раз
  (`sqlite_document_relation_repository.py:21-36`); foreign writes
  во время rebuild могут быть потеряны, память растёт.
- **Maintenance lock не identity-safe.** Stale по mtime >6h может
  удалить живой долгий backup; release удаляет lock безусловно;
  при retry возможен `FileExistsError`.
- **Backup оставляет финальный partial `.xz`.** xz пишется сразу
  в `dds_backup_*.db.xz`; timeout оставляет файл, candidates его
  видят. Restore stage создаётся вне try (`database_recovery.py:244-245`).

### Network/async

- **SSE без event_bus отдаёт `{}` и закрывает поток** (`routers/scan.py:540`);
  клиент трактует отсутствие `status` как completed (`sse.js:486`),
  рисует ложный success.
- **Нет гарантии терминального события** при падении scan task;
  `_scan_coroutine` ловит только `CancelledError`, SSE не проверяет
  `task.done()`, поток живёт heartbeat’ом.
- **Supervisor retry после max_restarts мёртв.** `monitor()` делает
  `return` (`supervisor.py:397`), retry только ставит
  `restart_requested`; потребителя больше нет.
- **Supervisor рвёт синхронные долгие операции через 60 с**,
  кроме двух allowlist-путей (`supervisor_http.py:437`): backup,
  build_zip, export могут продолжиться после 502.
- **`GET /api/scan/progress` без сессии** (`routers/scan.py:510`)
  отдаёт `current_file` (путь РД) и тайминги.
- **`DdsApi` без timeout** (`dds_api.js:28`); `settings_api` теряет
  `status/code`; `search.js` использует raw fetch.
- **Sync upload в event loop:** `_save_rb_upload` читает до 64 МБ
  синхронно в async-хендлере (`routers/imports.py:107`).
- **Timeout не отменяет поток/процесс** (`timeout_guard.py:404`):
  после 504 работа продолжает занимать executor.

### Security/UI

- **Stored XSS через `escapeHtml` в атрибутах.**
  `escapeHtml` не экранирует кавычки (`document_utils.js:92-95`),
  используется в `data-card-file-name`, `data-layer`, `style`
  (`document_card.js:78-79`, `document_rail.js:73-84`); CSP разрешает
  inline handlers (`security.py:77`).
- **Brute-force защита отключена конфигом.** `login_max_attempts=0`;
  `LoginRateLimiter` при `<=0` всегда разрешает (`security.py:197-202`);
  ключ только IP, NAT блокирует всех.
- **`X-DDS-Client-IP` доверяется любому loopback** (`security.py:143-163`);
  при схеме nginx → worker клиент может подделать IP и получить
  чужой auto-login.
- **Supervisor не отдаёт security headers** (CSP/XFO/nosniff/HSTS),
  token-file ACL проверяется только на POSIX.
- **Нет `Cache-Control: no-store` / `Vary: Cookie`** для
  аутентифицированных HTML/JSON.
- **Recovery banner доступен обычному пользователю** (`main.html:370-383`),
  API admin-only → 403 и невнятная ошибка.
- **`GET /api/index/status?refresh=true` доступен любой сессии**
  и выполняет дорогой пересчёт (до 600 с) без rate limit.
- **Install-скрипты пишут admin-пароль в config.json и консоль**
  (`deploy/windows/install.ps1:195-196,236`;
  `tools/target_prepare_windows.ps1:811,868`).

### DWG

- **`color_gray` теряется** в `filter_bbox` и `for_layout`
  (`dwg_scene.py:679-694`, `798-812`): печатный цвет применяется
  только fallback, не к серверным сценам.
- **Underlay лимиты после растеризации** (`dwg_asset_renderer.py:112-120,148-196`);
  `lru_cache(maxsize=8)` держит PNG вне byte-budget; `dpi` молча
  режется до 144.
- **Усечение сцены не показывается пользователю:** `truncated`
  только включает tile loading (`dwg_viewer.js:1239`), нет текста
  «показано частично».
- **Layout cache hit не обогащается SHX** (`scene_service.py:126-145`).
- **`SidecarRunner` без лимита stdout/stderr и JSON payload**
  (`sidecar_runner.py:35-79`).
- **Bootstrap без payload-кэша** (`routers/dwg_scene.py:115-116`).
- **Layout cache: коллизии `A/B` и `A_B`**, проверка только SHA
  (`file_dwg_scene_cache.py:39-61`).
- **Клиентский cache не по content hash** (`dwg_client.js:82-99`);
  после замены DWG видит старую сцену.

## P2 — техдолг

- Redundant indexes: `idx_documents_file_hash` + 3 path indexes.
- Stale-lock query с `COALESCE` не использует индекс.
- 17 connections × 64 MB cache + 256 MB mmap → ~1.1 GB potential.
- `execute_write` per statement; identifier rebuild delete-then-partial.
- N+1 schema probes; unbounded q2 page fetch; leading-wildcard LIKE.
- `iter_rows` can leak pooled connection; `close_all` only queued.
- No WAL checkpoint on close; diagnostics pin read snapshot.
- Supervisor `Content-Length` parse outside try; deque read without lock;
  no socket timeout/thread cap; tick without in-flight guard.
- `events_middleware` finishes span before body; telemetry ignores
  shutdown_event; shutdown early return skips resource close.
- Accessibility: skip-link target missing on login/monitor; modal focus
  trap/return; noisy live regions; login no pending state; monitor page
  inline styles; toast auto-dismiss.
- CSRF residual: SameSite=Lax + OriginGuard, but no token; requests
  without Origin/Referer pass.
- PBKDF2 100k iterations; session tokens stored plaintext in auth.sqlite.

## Aspect completeness assessment

| Aspect | Entry/tests | Behavior | Assessment |
|---|---|---|---|
| startup_lifecycle | yes | yes | coverage good; no-backup policy tested |
| supervisor_control | yes | yes | retry/max-restarts and proxy timeout gaps |
| backup_restore | yes | yes | P0 WAL preservation; lock identity |
| database_storage | yes | yes | indexes/transactions/pool debt |
| scan_indexing | yes | yes | heartbeat/terminal/cancel/SSE gaps |
| search_retrieval | yes | yes | FTS title/body parity, dedup |
| documents_preview | yes | yes | XSS attribute, preview fallback |
| dwg_viewer | yes | yes | color_gray, limits, cache, truncation |
| auth_access | yes | yes | auto-login admin, brute-force |
| web_ui_shell | yes | yes | supervisor headers/cache, monitor |
| observability | yes | yes | span/body/shutdown telemetry |
| release_deploy | yes | yes | plaintext passwords in scripts |
| platform_tooling | yes | yes | quality gates present |
| domain_contracts | yes | yes | layer contracts enforced |
| platform_shared | yes | yes | shared utilities unowned only by aspect |
| network_transport | yes | yes | contract present; needs timeout enforcement |
| async_runtime | yes | yes | contract present; needs cancellation enforcement |
| feedback_observability | yes | yes | contract present; needs operation-state tests |
| concurrency_locks | yes | yes | contract present; needs lock identity tests |
| database_queries | yes | yes | contract present; needs query-plan/FTS parity tests |
| security_surface | yes | yes | contract present; needs policy tests |
| ui_experience | yes | yes | contract present; needs a11y/error-state tests |
| dwg_quality | yes | yes | contract present; needs completeness enforcement |
| usage_scenarios | yes | yes | contract present; needs journey matrix tests |
| architecture_unification | yes | yes | contract present; layer rules pass; symmetry partial |

## Recommended remediation order

1. **P0**: disable admin auto-login; preserve WAL/SHM on restore.
2. **P1 scan**: heartbeat resilience, CAS terminal transition,
   terminal SSE guarantee, cancel-aware finalization, state enum parity.
3. **P1 search/DB**: FTS doc-title/body parity and content parity,
   module-filter dedup, relation batch isolation, lock identity,
   atomic backup artifact.
4. **P1 network/security**: SSE error semantics, supervisor timeout table,
   scan progress auth, DdsApi timeout, escapeAttr, admin-only recovery UI,
   supervisor headers/no-store.
5. **P1 DWG**: color_gray propagation, pre-raster limits/byte budget,
   truncation notice, SHX cache enrichment, bounded sidecar output.
6. **P2**: indexes, pool/cache budgets, N+1, WAL checkpoint, a11y.

## Verification

```text
aspects OK: 25 aspects, every scoped file claimed
behavior OK: 25 contracts
pytest tests/test_aspect_catalog.py tests/test_behavior_catalog.py: 10 passed
quality gates: PASS
```

Полный pytest после добавления контрактов: **1842 passed, 4 skipped,
8 warnings** (`pytest-all-behavior.log`). Аудит не менял runtime-код.
