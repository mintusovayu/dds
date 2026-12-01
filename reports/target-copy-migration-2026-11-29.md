# Локальная копия target: миграция и запуск DDS

Дата: 2026-11-29
Статус: миграция v19 → v20 выполнена; DDS запущен

## 1. Идентификация копии

Рабочая копия target:

```text
stage2_db.db
16 704 339 968 bytes
schema 19
documents 154 060
```

Перед миграцией создан rollback-снимок:

```text
stage2_db.pre-v20.db
16 704 339 968 bytes
schema 19
```

Снимок сохранён; это страховка, а не рабочий файл.

## 2. Миграция

Запуск DDS 1.1.8:

```text
http://127.0.0.1:8012
```

Проверка:

```text
/api/readyz
  status         ready
  schema_version 20
  documents      154 060
```

Новые поля:

```text
documents.doc_title
documents.building_object_code
```

Миграция v19 → v20 применилась при старте приложения.
Никаких изменений в target/production не выполнялось.

## 3. Очистка

Удалены только явно сгенерированные артефакты:

```text
rb_rehearsal.db + sidecars   — наш rehearsal-дубль
rb-ui-config.json            — временный конфиг
mobile-ui-config.json        — временный конфиг
dds_database.db.* sidecars   — orphan без основной БД
stage2_db_v19.db.* sidecars  — orphan без основной БД
.mypy_cache / .pytest_cache / .ruff_cache / __pycache__
```

Сохранено намеренно:

```text
stage2_db.db              — рабочая копия target
stage2_db.pre-v20.db      — rollback-снимок v19
dds_base/                 — старые данные, на которые указывает config.json
dist/                     — release-пакеты для rollback/деплоя
dds_logs/                 — рабочие логи
reports/                  — отчёты и доказательства
RB_DocCard.xlsx           — исходная выгрузка
target-copy-config.json   — конфиг текущего запуска
```

Старые `dds_base` и `dist` **не удалялись**: они могут быть нужны
для восстановления/сверки.

## 4. Что сейчас запущено

```text
DB:       /home/amin/workspace/dds/stage2_db.db
schema:   20
version:  1.1.8
URL:      http://127.0.0.1:8012
```

RB_DocCard ещё не применялся к этой копии: для этого нужно
загрузить файл через настройки и выполнить preview → apply.

## 5. Ограничения

- `rd_directory` указывает на тестовый пустой каталог,
  поэтому рендер PDF из файлов недоступен; поиск/метаданные работают.
- target остаётся отдельным production-контуром.
