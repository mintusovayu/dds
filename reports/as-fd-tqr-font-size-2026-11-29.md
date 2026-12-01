# AS/FD/TQR: размер шрифта и отсутствие переноса

Дата: 2026-11-29
Статус: исправлено

## 1. Исходное состояние

Три колонки карточки при ширине 1094 px:

```text
columns: 358 / 358 / 358 px
font-size: 15 px
```

Имя вида:

```text
1800-1410-214-DTL-001-3-AS001-0.pdf
```

при 15 px переносилось внутри колонки.

## 2. Выбранный размер

Для ссылок в AS/FD/TQR:

```css
font-size: 12px;
white-space: nowrap;
letter-spacing: -0.1px;
```

Проверка:

```text
column width: 358 px
text width:   207.4 px
height:        16 px (одна строка)
```

Имя `1800-1410-214-DTL-001-3-AS001-0.pdf` полностью помещается
в одну строку. TQR-коды также отображаются одной строкой.

Скриншот:

- `reports/as-font-size.png`

## 3. Дополнительно

Ранее AS/FD-ссылки показывали полный путь. Метка теперь
формируется через `_docBaseName(item.file_path)`:

```text
1800-1410-214-DTL-001-3-AS001-0.pdf
```

## 4. Проверка

```text
smoke/Playwright .................. 58 passed
frontend/css tests ................ 32 passed
ruff .............................. passed
```

## 5. Release

```text
dist/dds-1.1.18.zip
SHA-256: ab8a34eaf46f762d101d57505f5166e8df9d54fcc731757e33ff8d11c42e810e
files: 214
verify: OK
```

Release загружен:

```text
D:\doc\DDS_CUTOVER\dds-1.1.18.zip
```

Target онлайн, но `C:\DDS\app` недоступен; production остаётся
на старом release до ручного deploy.

Локальная DDS:

```text
http://127.0.0.1:8012
version 1.1.18
schema 20
```
