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

Every search surface uses `--space-3` (12px): outer left, outer right,
outer top, filters↔results gap, and the gap above the status bar. Filters
end exactly at the results panel bottom.
