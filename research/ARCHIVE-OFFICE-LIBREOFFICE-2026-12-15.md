# DDS: LibreOffice для Office-файлов из архива

Версия: 1.4.51

## Проблема

При выборе документа Office внутри архива (например
`1800-1430-202-ASO-001-1_NATIVE.7z`) кнопка редактируемого формата показывала
DOCX, но открывался встроенный HTML/табличный просмотрщик, а не LibreOffice PDF.
Прямые DOC/DOCX/XLS/XLSX уже использовали LibreOffice.

## Исправление

- `GET .../entries/preview` теперь сначала пытается получить PDF через
  `OfficePdfPreviewService` (LibreOffice); native-просмотр остаётся fallback.
- Добавлены:
  - `GET .../entries/pages/{page}/render` — PNG-страница LibreOffice;
  - `GET .../entries/preview.pdf` — итоговый PDF.
- URL страниц привязаны к архиву и пути записи, а не к временному файлу.
- `native_preview.js` умеет отображать `kind: office_pdf` для архивных записей.
- Архивные Office-маршруты вынесены в
  `dds_web/routers/document_archive_preview.py`, чтобы не расти по бюджету
  `document_preview.py`.
- Добавлен behavior invariant `archive-office-libreoffice`.

## Проверка

Реальный архив `1800-1430-202-ASO-001-1_NATIVE.7z`, doc id
`395bbca2-2f73-4980-8e87-96652ca2bc36`:

- API `entries/preview` вернул `kind: office_pdf`, `provider: libreoffice`,
  3 страницы;
- PNG-страница вернулась `200 image/png`;
- в Chromium после выбора DOCX в архиве открылись 3 `.native-office-pdf__page`.

```text
full pytest: 1917 passed
quality gates: PASS
aspects: 34/34
behavior: 34/34
version consistency: PASS
release verify: PASS
```

## Release 1.4.51

```text
release:
b24fe0e415af30a12fdac69d82a690ac300c0c089af4a6fbdaeaa0cd9469bde6

target bundle:
9c5902dd02ae8ac6a3497790892b5ec71de62cadd11c1df0e0e9659391d5b0f0
```
