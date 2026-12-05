# DDS: UI refinements 2026-12-02

## 1. Login: no "too many attempts"

- `security.login_max_attempts` disabled (`0`) in the active config
  and in the default security settings.
- Login still reports only "Неверный логин или пароль".
- Verified: six consecutive failed attempts keep the normal error,
  no lockout state.

Security note: this is a deliberate local-product decision. The
limiter remains configurable; set `login_max_attempts > 0` to
re-enable it.

## 2. Tag type names

Audit sources:

- `docs/` — no complete normative tag-type dictionary;
- `reports/tag_research/tag_types.json` — 254 instrument codes with
  canonical descriptions;
- live `tag_entity` — 1707 codes, including equipment.

Implemented `dds_web/static/js/tag_type_labels.js`:

1. canonical description → Russian label;
2. curated mapping for common codes;
3. honest `Прибор`/`Оборудование` fallback.

Examples:

| Code | Source description | UI |
|---|---|---|
| FIT | Flow, Ind Trans, Magnetic | **Расходомер** |
| XV | Knife Gate On/Off Valve | **Ножевой затвор** |
| PG | Pressure, Gauge | **Манометр** |
| PUM | — | **Насос** |

Full catalog: [docs/tag-type-catalog.md](../docs/tag-type-catalog.md).

## 3. Unified tag results

- Tag table uses the same card/table frame and row rhythm as
  document results.
- Pagination uses the same `.pagination` markup:
  `← Пред. · 1 · 2 · 3 · … · N · След. →`.
- Page size is shared through `window.DDSResultsLayout`.
- Tag type is shown as a human label with the code as a secondary
  mono line.

## 4. Loading animation

The large loading block was replaced with a compact **circular DDS
sonar orb** in the lower-right corner:

- 64 px circle above the status bar;
- central Depth Lens mark;
- rotating sonar sweep;
- pulsing inner ring;
- small cancel button;
- no skeleton or full-width loading bar.

Screenshot: `reports/design-implementation-2026-12-02/renders/live-loading-orb.png`.

## 5. Date placement and colour

- Download icons are top-aligned.
- Date is moved under the document name, left of the icons.
- Date uses the same `--fg-primary` colour as the "Фрагмент" text.
- The left edge is aligned to the filename at runtime
  (`alignDateToFileName`), not by a magic offset.
- Row bottom padding reserves space; no overlap.

## 5a. File-type extension chips

- Filename no longer includes its extension in the results panel.
- A compact theme-aware extension chip is the leftmost element of
  the row, before the download actions.
- Chip height is 18 px — not taller than the filename line.
- Supported types: PDF, DOC/DOCX, XLS/XLSX, DWG/DXF, TXT/MD,
  ZIP/RAR/7Z, generic.
- Chip label shows the extension; colour comes from theme semantic
  roles (`--fg-error`, `--fg-link`, `--fg-success`, `--fg-warning`,
  `--fg-accent`, `--fg-muted`).

![File-type badges](reports/design-implementation-2026-12-02/renders/live-file-types.png)

## 6. Scrollbars

Global and container scrollbars reduced to 6 px, transparent track,
muted thumb, accent on hover. Sidebar/editor/settings keep the same
treatment.

## 7. Viewport-fitted page size

`computeResultsPageSize()` measures the actual result viewport,
form, pagination, status bar and row height.

At 1440 × 900 in the live database:

- documents: **12 rows**, `scrollHeight == clientHeight` (no scrollbar);
- tags: **11 rows**, `scrollHeight == clientHeight` (no scrollbar).

Resize triggers a re-fetch with the new page size.

## Verification

- unit: **1212 passed**
- smoke: **94 passed**
- ruff: clean
- mypy: clean
- bundle check: current
- live UI: document/tag tables fit without scrollbars.
- file-type badge regression test: **passed**

Screenshots:

- `reports/design-implementation-2026-12-02/renders/live-document-results.png`
- `reports/design-implementation-2026-12-02/renders/live-tag-results.png`

## 8. Nord

Nord дополнительно затемнена: фон `#12151B`, панели `#191E25`,
поверхности `#222831`. Контраст text/bg — 15.9:1. Скриншот:
`reports/design-implementation-2026-12-02/renders/nord-dark.png`.

## 9. ObjectCode (O)

Колонка O расширена с 20 до 52 px. Код объекта отображается
моноширинным шрифтом 11.5 px, без отрицательного letter-spacing.
На мобильном — 36 px / 10.5 px. Скриншот:
`reports/design-implementation-2026-12-02/renders/live-object-code.png`.
