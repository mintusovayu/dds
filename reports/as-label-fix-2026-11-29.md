# AS/FD: имя файла вместо полного пути

Дата: 2026-11-29
Статус: исправлено

## Причина

В `document_card.js` для ссылок AS и FD в `_cardLink()` передавался
`item.file_path` в качестве отображаемой метки:

```js
_cardLink(item.doc_id, item.file_path, item.file_path || item.doc_id, item)
```

Поэтому карточка показывала:

```text
Листы АН\1800-2840-270-BKD-005-0-AS001-0.pdf
```

вместо имени файла.

## Исправление

Метка теперь вычисляется через `_docBaseName(item.file_path)`:

```text
1800-2840-270-BKD-005-0-AS001-0.pdf
```

Исправлены оба столбца — AS и FD.

Проверка на локальной карточке:

```text
AS:
  1800-1410-214-DTL-001-3-AS001-0.pdf
  1800-1410-214-DTL-001-3-AS001-1.pdf

полный путь больше не отображается
```

Скриншот:

- `reports/as-fix.png`

## Проверка

```text
frontend static ................... 30 passed
smoke/Playwright .................. 58 passed
bundle check ...................... актуален
```

## Release

```text
dist/dds-1.1.17.zip
SHA-256: 1ccf61f1773c53775121024eb871b0ffc56665a2bf6b2c42fda35c6348dce9b4
files: 214
verify: OK
```

Target снова онлайн, но `C$`/`C:\DDS\app` недоступны (только Share).
Release загружен в `D:\doc\DDS_CUTOVER\dds-1.1.17.zip`;
production остаётся на старом release до ручного deploy. Локальная DDS
работает с исправлением.
