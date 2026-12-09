# UI/UX rules

## R-UI-01. Filters stretch only inside search

The compact search filter rail must stretch to the results panel bottom and
must never overlap the status bar. When a document tab is active, the rail is
not rendered.

## R-UI-02. Set navigation opens the target set

Clicking a document name in the `Комплект документов` rail opens the target
document with the `Комплект документов` section open. The clicked document is
the active item and is scrolled into view.

## R-UI-03. Native/DWG failure has one recovery path

A failed DWG/native preview shows an error code and a single action:
`Открыть PDF`. The action switches the same document tab to the normal
`pdf` render mode. It must not open a new tab, fullscreen viewer, or inline
PDF image. Dead PDF-preview code is not allowed.

## R-UI-04. Pagination stays visible and auto sizing uses rendered rows

Changing rows per page must keep the pager visible inside the results viewport.
The first page in `авто` mode must size itself from the first rendered row, not
from the empty-table fallback.

## R-UI-05. Render mode is labelled `pdf`

The document view switch uses the exact label `pdf` for the render mode.

## R-UI-06. One search gutter

Every search surface uses `--space-3` (10px): outer left, outer right,
outer top, filters↔results gap, and the gap above the status bar. Filters
end exactly at the results panel bottom. The settings button is inset by
the same 10px from the filter panel and status bar.

## R-UI-07. Filter labels match result-name typography

`WBS`, `Дисциплина`, `Тип документа`, `Имя файла` use the same font family,
size and weight as the file name in the results table. Color remains the
filter-label color.

## R-UI-08. View switch typography is shared

`pdf`, `Текст` and `DWG` use identical font family, size, weight and line
height. The active state changes color only.

## R-UI-09. Settings button inset

The settings button is inset by the search gutter from the filter panel
border and status bar; it must not cross panel lines.

R-UI-06 also covers the document card: editor outer padding, card padding/margin,
`.doc-body`, `.doc-header`, title block, `.doc-card`, section headings,
`.doc-nav-controls`, `.doc-view-row`, `.doc-set-panel`, page controls and
page text padding.

R-UI-06 also covers the name-only filter gap, the fullscreen settings
button inset (10px from the fullscreen frame and status bar), and the
white filter-label colour matching the active `Поиск` tab.
