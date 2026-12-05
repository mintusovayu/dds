# DWG viewer — цикл исправлений 1

Дата: 2026-12-04  
Источник: [DEEP-AUDIT-2026-12-04.md](DEEP-AUDIT-2026-12-04.md)  
Коммит: `65ea06f fix(dwg): harden extents, CTB redraw, viewport clip and scene limits`

## 1. Закрытые blocker/high

| ID | Что исправлено | Где | Проверка |
|---|---|---|---|
| B1 | bbox `min<=max`, `|v|<1e30`; extents только по supported; unsupported не клонируется в paper; Python/JS контракт отвергает сентинелы; viewer fallback | `scene.rs` `plausible_bbox`, `sanitize_entity`, extents; `viewport.rs`; `dwg_scene.py`; `dwg_scene_contract.js`; `dwg_viewer.js` `_extents` | реальный `210-PLN`: extents `[-845961, -68189, ...]`, bad bbox=0; Rust/Python/JS tests |
| B2 | `plotStyle` в staticKey; сброс при change; CTB baseline перегенерирован; smoke проверяет red ACI 1 | `dwg_viewer.js:353-357/846`; `tests/smoke` | CTB baseline: red 1082 px; CTB test |
| B5 | `viewportClip` → `clipRect`; renderer test; paper smoke handles `viewport:1`/`vp1:*` | `dwg_render.js:286-287`; `tests/js/dwg_render.test.mjs` | Node 14 tests; paper smoke |
| H-1 | cache key `None` sentinel вместо `0.0`; zero bbox test | `dwg_scene_service.py`; `dwg_scene_viewport_cache.py` | test zero vs None |
| H-2 | `replace_document` одним `execute_write_many`; FTS delete by rowid subselect; transaction rollback test | `sqlite_dwg_text_repository.py` | injected trigger rollback test |
| H-3 | SHA memo `(path,size,mtime_ns)` | `dwg_scene_service.py` | hasher called once test |
| H-4 | `for_layout` один раз передаётся в spatial index | `dwg_scene_service.py` | tests |
| H-8 | ошибки: 404/413/504/500 generic; contract 500; no stderr/path leak in detail | `routers/dwg.py` | router tests |
| H-10 | memory: artifact budget 512 MB / 4 KiB per entity; viewport cache 4 KiB estimate; locks | `dwg_scene_service.py`, `dwg_scene_viewport_cache.py` | tests; no OOM path |
| H-11 | query/to_payload/for_layout в executor; initial limit 50k | `routers/dwg.py`, `dwg_viewer.js` | router tests |
| H-12 | SHX caches locks; partial enrichment no longer skipped | `shx_text_service.py`, `shx_font_reader.py` | SHX tests |
| layer visible | `visible = !off && !frozen`, plottable отдельно | `scene.rs` | no layer mismatch |
| for_layout | убрана locale-эвристика `"таблица"`/`"vp"`: `kind=TABLE`, `viewport_id` | `dwg_scene.py` | tests |

## 2. Осталось

- **B4**: `DwgTextIndexService` всё ещё не подключён к scan/production; CLI untracked.
- **B6/Delivery**: локальный коммит, `origin/main` не содержит DWG; push не выполнялся.
- **B3**: tiles не используются frontend; full scene limit 50k/partial LOD; нужен tile/progressive.
- **H-6**: legacy v1/v2 relabel.
- **H-9**: FTS triggers/orphans.
- **Hatch**: pattern scale/angle, viewport clipping, 2000×lines.
- **Table**: `table.rs` dead.
- **MLeader/proxy text** в text artifact.
- **CI**: smoke не в workflow; corpus skip; release Linux sidecar.
- **A11y/mobile**.

## 3. Проверки

```text
local unit        1416 passed
local smoke       110 passed
Node              14 passed
Rust              11 passed
ruff/mypy         clean
scene contract    generated OK
bundle            fresh
clean worktree    1374 passed, 12 skipped
clean smoke       106 passed
app               127.0.0.1:8166 ready
release           1.2.35
```

## 4. Переоценка (независимо)

| Критерий | До | После |
|---|---:|---:|
| Чистота кода | 5.0 | **5.2** |
| Строгость контрактов | 5.5 | **5.9** |
| Архитектура | 5.0 | **5.3** |
| Алгоритмы | 4.5 | **5.7** |
| Полнота | 5.0 | **5.1** |
| Тесты | 5.5 | **6.0** |
| Delivery | 1.5 | **2.0** |

Blocker B1/B2/B5 закрыты, H-1/H-2/H-3/H-4/H-8/H-10/H-11 частично/закрыты.
B4 (text index) и delivery (push/CI) остаются блокерами для 8/10.

## 5. Следующий цикл

1. Подключить текстовый индекс к scan pipeline (или удалить dead stack).
2. Tiles/progressive + LOD на drag; уменьшить full payload.
3. FTS lifecycle/legacy contract.
4. Hatch/table/MLeader text.
5. CI smoke/corpus/release sidecar.
6. Новый аудит.
