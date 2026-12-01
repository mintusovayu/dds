# Очистка мёртвого кода и CI-проверки

Дата: 2026-11-29
Статус: выполнено

## 1. Удалено

### `DwgPdfAuditService`

Удалён:

```text
dds_core/application/dwg_pdf_audit_service.py
```

Причина: не подключался в bootstrap; production использует
audit-логику `NativeFileService`. Сервис-тесты удалены.

Схемные тесты v19/v20 сохранены в:

```text
tests/test_dwg_pdf_schema.py
```

### `set_key_from_family`

Удалён из:

```text
dds_core/domain/document_set.py
```

Соответствующий тест удалён; остальные тесты `document_set` проходят.

## 2. `parse_file_name` оставлен

`parse_file_name` **используется в production**:

```text
dds_core/application/document_metadata_service.py
```

`DocumentMetadataService` использует его как parser по умолчанию
для metadata-этапа. Удаление сломало бы secondary scan, поэтому
функция оставлена.

## 3. CI

Добавлен workflow:

```text
.github/workflows/code-quality.yml
```

Проверки:

```text
vulture dds_core dds_web tools run.py --min-confidence 80
python tools/check_markdown_links.py
```

`vulture` добавлен в `requirements-dev.txt`.
Для Markdown добавлен воспроизводимый скрипт:

```text
tools/check_markdown_links.py
```

## 4. Ссылки

Исправлено 6 битых Markdown-ссылок.
Проверка:

```text
Markdown links OK (166 files)
```

## 5. Проверка

```text
unit/API .......................... 1076 passed, 2 warnings
smoke/Playwright .................. 58 passed
ruff .............................. passed
mypy .............................. 216 files, strict
vulture (80) ...................... passed
Markdown links .................... passed
```

## 6. Release

```text
dist/dds-1.1.12.zip
SHA-256: 4b20be8f6762fa6a76361906b0d6a9f9b4add4cf53f9bc69517ffeb49a9c9c7d
files: 210
verify: OK
```

## 7. Ограничения

Target недоступен; release не развёрнут.
`DwgPdfAuditService` остаётся упомянут в исторических отчётах
Stage 3 как evidence, но в runtime-коде его больше нет.
