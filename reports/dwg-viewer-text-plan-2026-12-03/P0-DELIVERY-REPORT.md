# P0 — «можно передавать»: отчёт

Дата: 2026-12-04  
Статус: **O1–O4 и T2/T3 выполнены**. O1 staged в git index, но **не закоммичен** (по правилу «без явной просьбы не коммитить»).

---

## O1 — tracked DWG tree, tests, baselines, schema, JS, CI

### Что сделано

В git index добавлены **93 файла DWG-подсистемы**:

- `tools/dwg_extract/**` — Rust sidecar, `Cargo.lock`, README, examples;
- `tools/dwg_probe/**` — probe/contract tests;
- `dds_core/domain/dwg*.py`, `application/dwg*.py`, `infrastructure/dwg*.py`, `shx*`, `acadctb.py`;
- `dds_web/bootstrap/dwg.py`, `dds_web/routers/dwg.py`;
- `dds_web/static/js/dwg_viewer.js`, `dwg_scene_contract.js`;
- `dds_web/static/css/dwg_viewer.css` + token/theme dependencies;
- `tests/dwg/**`, `tests/test_dwg_*.py`, `tests/test_scene_schema.py`, `tests/test_shx_*.py`;
- `tests/smoke/test_dwg_viewer.py`, `tests/smoke/baselines/*.png`;
- `schemas/dwg_scene.schema.json`, `schemas/README.md`;
- ADR-034…ADR-038;
- `.github/workflows/code-quality.yml`, `requirements-dev.txt`;
- `dds_web/context.py`, `dds_web/templates/base.html`, `document_card.js`, `dds-core.bundle.js`, `tools/build_frontend_bundle.py`.

**Не staged:** `tools/dwg_extract/bin/dds-dwg-extract.exe` (23 MB Windows binary) — его нельзя коммитить; собирается CI.

`git diff --cached --stat`: **91→93 файла, ~17 300 строк**.  
`git status`: файлы имеют `A`/`M` в index, но **коммита нет**.

### CI cargo/schema

В `.github/workflows/code-quality.yml` добавлен job-step:

```yaml
- name: Setup Rust
  uses: dtolnay/rust-toolchain@stable
  with:
    components: rustfmt
- name: Rust tests and schema
  env:
    CARGO_TARGET_DIR: ${{ github.workspace }}/target
  run: |
    cargo fmt --manifest-path tools/dwg_extract/Cargo.toml -- --check
    cargo test --manifest-path tools/dwg_extract/Cargo.toml --locked
    cargo build --release --manifest-path tools/dwg_extract/Cargo.toml --locked
    DDS_DWG_EXTRACTOR_BIN="$PWD/target/release/dds-dwg-extract" python tools/check_scene_schema.py
```

Локальная симуляция CI:

```text
cargo test --locked  → 10 passed (release build ok)
schema freshness     → scene schema OK
```

**Важно:** workflow попадёт в CI только после коммита staged index.

---

## O2 — for_layout сохраняет aci/plot_dpi/extents/stats

### Исправлено

`DwgSceneArtifact.for_layout()`:

- сохраняет `DwgSceneLayer.aci`;
- передаёт `plot_dpi`;
- сохраняет `paper_unit_mm`, `drawing_units`;
- layout extents по-прежнему вычисляются от page viewport;
- `stats` сохраняются.

`DwgSceneArtifact.filter_bbox()`:

- **больше не подменяет `extents` bbox'ом запроса** — возвращает `self.extents`;
- `stats` сохраняет исходные ключи и добавляет:
  - `returned`;
  - `truncated`;
- не теряет `plot_dpi`.

`/dwg/meta` дополнительно отдаёт:

```text
aci
paper_unit_mm
drawing_units
plot_dpi
```

### Проверка

API SDD-005:

```text
meta:  plot_dpi=96, paper_unit_mm=1.0, layer 0 aci=7
scene: plot_dpi=96, extents=полные extents, stats:
       {entities: 1850, invalid_entities: 0, returned: 10, truncated: 1, ...}
```

Тест `test_scene_for_layout_exposes_clip_and_units` теперь проверяет
`plot_dpi=300` и `aci=7`; `filter_bbox`-тест — сохранение extents/stats.

---

## O3 — tile bbox от layout extents

`dwg_tile()` теперь делает:

```python
bbox = scene.for_layout(layout).tile_bbox(z, x, y)
```

а не `scene.tile_bbox(...)` от полных model+paper extents.

Добавлен тест:

```text
test_tile_bbox_uses_layout_extents
```

Проверяет: для paper layout `tile(0,0,0)` = page bbox `(10,20,30,40)`,
а не общий `(0,0,100,100)`.

---

## O4 — Rust finite/empty guard + fail-soft per entity

Добавлен `sanitize_entity()`:

- `bbox`: невалидный → `None`;
- `clip`: <3 точек/NaN → `None`;
- `model_units_per_paper`: NaN/≤0 → `None`;
- `lineweight`: NaN/<0 → `None`;
- `fill_loops` / `hatch_loops`: невалидные loops удаляются;
- `fill_pattern`: невалидные scale/angle/base/offset/dashes → pattern удаляется;
- геометрия:
  - line/polyline ≥2 finite;
  - fill/wipeout/wipeout_inverted ≥3 finite;
  - rect ≥2;
  - image ≥3;
  - circle/arc: finite center + radius >0;
  - text: finite anchor + height >0;
  - unsupported — допустим.

Порядок extraction изменён:

```text
collect/transform
→ sanitize + retain
→ truncate
→ draw_order/handles
→ layer counts
→ extents (по финальному payload)
→ stats
```

Новые stats:

```text
invalid_entities
truncated_entities
```

В реальной SDD-005:

```text
invalid_entities = 0
```

Rust test:

```text
sanitize_rejects_empty_and_non_finite_geometry
```

Rust tests: **10 passed**.

---

## T2 — probe path

`tests/dwg/helpers.py::probe_path()` теперь ищет probe в:

```text
DDS_DWG_PROBE
.dwg-research/target/release/dds-dwg-probe
tools/dwg_probe/target/release/dds-dwg-probe
```

Все probe/corpus/pdf-differential тесты используют helper.

Результат: **5 skip → 0 skip**; `test_probe_contract`, `test_probe_corpus`,
`test_pdf_differential` прошли.

---

## T3 — Pillow, baseline asserts

- `Pillow>=10.0.0` добавлен в `requirements-dev.txt`.
- В hatch/ctb baseline-тесты добавлен `assert baseline.is_file()`.
- Baselines добавлены в git index:
  - `dwg-paper.png`
  - `dwg-shx.png`
  - `dwg-hatch.png`
  - `dwg-ctb.png`
- Smoke baseline обновлён после появления кнопок калибровки/сброса (UI toolbar).

---

## Проверки

```text
unit              1402 passed, 0 skipped
smoke             110 passed
Rust               10 passed
ruff / mypy         clean (290 files)
lint-imports        5 kept, 0 broken
cargo fmt           clean
schema              freshness OK
app                 127.0.0.1:8154  ready
layout audit        10 docs / 42 layouts / 0 failures
```

Release:

```text
dist/dds-1.2.18.zip
sha256 72ea19126da22407995da372d9dc738badc0ab075ba7e5670d29157a29ab0276
manifest 405b06776ca7c5efc31ae2d2969040de9e80e9147014d7f0234e3c26b49f8bea
verify ok
```

---

## Что осталось за P0

Из аудита не входят в этот этап:

- O5 hatch boundary (Ellipse/Spline/bulge) и pattern scale/angle;
- O6 корректность concave/closed clip;
- O7 in-memory artifact cache;
- O8 bounded spatial grid;
- O9/O10 frontend Path2D/LOD/layout race;
- O11 timeouts/cancel;
- O12 schema single-source/codegen;
- O13–O20 cache GC, SHX hardening, CAD completeness.

## Готовность к следующему этапу

P0-критерии закрыты, кроме **фактического commit** staged index.
После коммита CI увидит DWG-код, тесты, baselines, schema, JS и
Rust/schema job. До коммита код «tracked» (в index), но не в HEAD.
