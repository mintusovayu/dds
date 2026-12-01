# Скачивание логов DDS через веб-интерфейс

Дата: 2026-11-28
Статус: реализовано и проверено

## 1. API

Только для администратора:

```text
GET /api/system/logs
GET /api/system/logs/download?name=<file>
GET /api/system/logs/archive
```

### Список

```json
{
  "log_directory": "/path/to/dds_logs",
  "files": [
    {
      "name": "dds.log",
      "size_bytes": 21362,
      "mtime_utc": "2026-11-28T03:06:38+00:00",
      "download_url": "/api/system/logs/download?name=dds.log"
    }
  ],
  "total_bytes": 1620000
}
```

### Скачивание

- один файл — `FileResponse`;
- все файлы — ZIP (`dds_logs.zip`), лимит 512 МБ;
- временный ZIP удаляется после отправки.

## 2. Безопасность

- endpoints требуют `AdminSessionDep`;
- имя не может содержать `/`, `\`, `.`/`..`;
- resolved path обязан иметь родителем каталог логов;
- symlink отклоняется;
- каталог логов берётся из `dds.log_directory` конфигурации;
- в ZIP попадают только regular files из каталога.

## 3. UI

В настройках администратора добавлен раздел **«Логи»**:

- путь к каталогу;
- список файлов: имя, размер, время изменения;
- кнопка «Скачать» у каждого файла;
- кнопка «Скачать всё ZIP»;
- «Обновить».

Скачивание запускается браузером на локальный компьютер пользователя.

## 4. Проверка

На локальном DDS:

```text
GET /api/system/logs         200
GET /api/system/logs/archive 200 ZIP
```

В UI:

```text
dds-supervisor-worker.log  1.5 МБ  → Скачать
dds.log                    20.9 КБ → Скачать
Скачать всё ZIP             → dds_logs.zip
```

Playwright download: успешно.

## 5. Тесты

```text
test_logs_list_download_and_traversal_are_safe
test_logs_download_does_not_accept_symlink
test_settings_logs_section_renders
```

Итог:

```text
unit/API .......................... 1067 passed, 2 warnings
smoke/Playwright .................. 57 passed
ruff .............................. passed
mypy .............................. 214 files, strict
lint-imports ...................... 5 kept, 0 broken
```

## 6. Release

```text
dist/dds-1.1.6.zip
version: 1.1.6
files:   210
SHA-256: 25e51cefb12fa402b35642811a25bc1d475cc91ef6388e75f59cb759650d549d
verify:  OK
```

## 7. Ограничения

- логи доступны только администратору;
- архив ограничен 512 МБ; большие наборы скачиваются по файлам;
- target недоступен; production deployment не выполнялся.
