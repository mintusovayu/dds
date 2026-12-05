# DWG viewer — цикл исправлений 2

Дата: 2026-12-05  
Коммиты: `dff66ff`, `f24e69c`  
Основание: [DEEP-AUDIT-2026-12-04.md](DEEP-AUDIT-2026-12-04.md)

## 1. Закрыто/продвинуто

| ID | Результат | Проверка |
|---|---|---|
| B4 | Появился production `DwgTextIndexingService` + `POST /documents/{id}/dwg/index-text`; CLI `dwg_text_index.py`/`dwg_text_correlate.py` теперь tracked | API вернул `{"indexed": true}` на реальном PLN; FTS: 9613 units/9613 rows |
| H-5 | MLeader text теперь попадает в text artifact через `EntityType::explode` | SDD-004 artifact: 136 text units, MLeader MTEXT присутствует |
| Table | `table.rs` снова используется: Table больше не уходит в общий explode; merged cells/текст/видимость слоя | Rust table tests |
| Layer visible | `visible = !off && !frozen`; `plottable` отдельно | no layer mismatch |
| Versioning | scene extractor 41, text artifact extractor 4 | generated contract, cache tests |
| CI | добавлен `smoke-dwg` job (Playwright) и path-фильтры `pyproject/schemas/assets/run.py/deploy` | YAML parse + job list |
| Text transaction | один `execute_write_many`, FTS delete by rowid subselect | rollback test |
| B2/B5 | CTB redraw + viewport clip (цикл 1) | CTB baseline red 1082 px; renderer tests |
| B1 | extents/bbox sanitization (цикл 1) | real PLN extents valid; bad bbox=0 |
| SHA/memory/locks | SHA memo, artifact budget, LRU locks, executor query | unit tests; clean checkout |

## 2. Проверки

```text
local unit        1419 passed
local smoke       110 passed
Node               14 passed
Rust               11 passed
ruff/mypy          clean
clean worktree    1377 passed, 12 skipped
clean smoke       106 passed
app               127.0.0.1:8168 ready
layout audit      10 docs / 42 layouts / 0 failures
release           1.2.37
```

## 3. Остаток

- **B6/Delivery**: `origin/main` не содержит DWG; push не выполнялся; реальный CI не запускался.
- **B4-automatic**: endpoint есть, но scan pipeline сам DWG-текст не индексирует.
- **B3**: frontend не использует `/tiles`; полный layout 50k + redraw; нужен progressive/LOD.
- **H-6**: legacy v1/v2 relabel.
- **H-9**: FTS orphan triggers.
- **Hatch**: pattern scale/angle, viewport clip, complexity.
- **H-14/H-15**: visual comparator/CI corpus/clippy.
- **Release**: Linux sidecar, reproducibility, dev artifacts.
- **A11y/mobile**.

## 4. Переоценка

| Критерий | Цикл 1 | Цикл 2 |
|---|---:|---:|
| Чистота кода | 5.2 | **5.4** |
| Строгость контрактов | 5.9 | **6.1** |
| Архитектура | 5.3 | **5.7** |
| Алгоритмы | 5.7 | **6.1** |
| Полнота | 5.1 | **5.8** |
| Тесты | 6.0 | **6.3** |
| CI | 4.0 | **4.5** |
| Delivery | 2.0 | **2.5** |

До 8/10 не достигнуто.

## 5. Следующий цикл

1. Scan hook для text index (или удалить endpoint-only).
2. Tiles/progressive/LOD; payload budget.
3. FTS triggers/legacy.
4. Hatch/table styles.
5. Push/CI/release sidecar.
6. Повторный аудит.
