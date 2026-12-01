# Загрузка реестра TQR с компьютера пользователя

Дата: 2026-11-23
Приложение: `http://127.0.0.1:8000`

## 1. Что добавлено

### Endpoint

```text
POST /api/system/tqr-registry/upload
Content-Type: multipart/form-data
```

Поведение:

1. принимает только `.xlsx`;
2. ограничение размера — 100 МБ;
3. имя файла очищается от пути (`Path(name).name`);
4. файл сохраняется в:

```text
<каталог config.json>/docs/
```

Для production:

```text
/home/amin/workspace/dds/docs/
```

5. `config.json → dds.tqr_registry_path` обновляется на
   относительный путь:

```text
docs/<имя>.xlsx
```

6. реестр сразу импортируется в `tqr_registry_entries`.

### Безопасность

- endpoint требует `AdminSessionDep`;
- расширение проверяется;
- путь формируется только как basename;
- временный файл и атомарная замена;
- размер ограничен;
- инфраструктурный импорт выполняется через
  composition-root callback, а не прямым импортом из router
  (архитектурные тесты проходят).

## 2. UI

В `Настройки → Система` добавлен блок:

```text
Загрузить реестр с компьютера
[Выбрать .xlsx]
[Загрузить реестр]
```

После загрузки:

- путь в поле «Реестр TQR» обновляется;
- показывается результат импорта;
- файл сохраняется в `docs/`.

## 3. Проверка на реальном файле

Загружен реальный файл:

```text
docs/Реестр TQR сводный по всем дисциплинам с вкладками.xlsx
```

Через UI:

```text
Реестр загружен и импортирован: 219 строк.
path = docs/Реестр TQR сводный по всем дисциплинам с вкладками.xlsx
```

В БД:

```text
tqr_registry_entries = 219
documents = 41 395
```

`/healthz` после загрузки → `200`.

## 4. Тесты

```text
test_upload_tqr_registry_saves_to_docs
test_upload_tqr_registry_rejects_non_xlsx
test_system_settings_has_tqr_upload
test_default_export_directory_prefers_database
```

Полный прогон:

```text
unit/API .................................. 947 passed
smoke ..................................... 39 passed
bench_fast ................................ 6 passed
bench_slow (1000 PDFs) .................... 1 passed
ruff ...................................... passed
mypy ...................................... 192 files, strict
```

## 5. Текущее состояние

```text
db_path = database/dds_database_restored_20261120_0208.db
tqr_registry_path = docs/Реестр TQR сводный по всем дисциплинам с вкладками.xlsx
tqr_registry_entries = 219
```

Файл реестра лежит в `docs/`, как и требуется по умолчанию.
