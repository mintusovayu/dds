# Аудит production-готовности DDS — 2026-11-28

Фокус: только критические риски стабильности и работоспособности.

## 1. Вердикт

**Production deployment: активен, но production-ready для следующего
релиза — НЕТ.**

Target работает:

```text
schema_version   19
app_version      1.1.6
documents        154 284
```

Но остаются критические риски:

1. backup не подтверждён как валидный;
2. ZIP-релиз 1.1.7 не развёрнут;
3. индекс/статус индекса неполный и противоречивый;
4. audit/native нельзя независимо проверить через API;
5. часть `.zip` — не ZIP.

## 2. P0 — критические

### P0-1. Backup существует, но не валидирован

На target:

```text
backup.latest.path = C:\DDS\app\dds_base\backups\dds_backup_20261128_080442.db.xz
backup.count       = 1
size               = 1 654 191 703 bytes
```

`POST /api/database/backup` снова вернул **502** по HTTP-таймауту,
хотя файл создаётся.

Критично:

- рядом нет `.json` metadata;
- `/api/database/restore/candidates` возвращает только путь и размер,
  без `quick_check`, `schema_version`, `documents`, `sha256`;
- backup всё ещё растёт;
- нет подтверждения, что restore из него возможен.

До появления metadata и `quick_check=ok` production не имеет
проверенной точки восстановления.

### P0-2. ZIP-функциональность не развёрнута

Локально:

```text
release 1.1.7
ZIP native support
```

На target:

```text
1.1.6
```

Следовательно, 6 039 ZIP-архивов на target **не участвуют** в
native-связях. Release 1.1.7 лежит в `D:\doc\DDS_CUTOVER`, но
требуется ручной deploy + полный scan.

### P0-3. Индекс и его статус неполные

```text
/api/index/status:
  state            unknown
  search_available false
  message          "Состояние индекса ещё не рассчитано"

scan:
  total_files      157 570
  documents        154 284
  error_files           46
  status           completed_with_errors
```

Разница до 3 286 файлов требует reconciliation. При этом API
показывает `search_available=false`, хотя поиск фактически работает.
Это критично для диагностики и для доверия к статусу.

## 3. P1 — важные

### Audit/native не измеряются через API

Таблица `document_dwg_pdf_links` есть, native scan дал:

```text
найдено native   44 060
сопоставлено     40 263
```

Но count audit-таблицы, unmatched и число native-связей через API
не отдаются. Нельзя независимо подтвердить Stage 5 hypercare.

### Качество архивов

Из 6 039 `.zip`:

```text
531 — не ZIP (RAR/7z/повреждены)
878 — .rar
651 — .7z
```

Native matcher считает их ZIP по расширению; пользователь может
получить файл с неверным типом. Нужна magic-проверка или явная
классификация.

### Производительность

В target-логах:

```text
/api/scan/status   1–7 s
/api/search        ~1.25 s
```

Для административных проверок это медленно; `/api/scan/status`
используется UI polling.

## 4. Архитектура

Сильные стороны:

- schema19 и `document_dwg_pdf_links` присутствуют;
- native и audit разделены;
- ZIP exact-only, без fuzzy-ложных связей;
- feature flag политики native;
- release 1.1.7 собран и проверен локально.

Архитектурно критических дефектов нет. Основные риски —
**операционные**: backup, ручной deploy, индекс и отсутствие
наблюдаемости audit/native.

## 5. Что делать до следующего production-изменения

P0:

1. Дождаться `.json` backup и проверить:
   ```text
   quick_check=ok, schema19, sha256
   ```
2. Выполнить restore drill на копии.
3. Развернуть 1.1.7 и выполнить полный scan.
4. Проверить count:
   ```sql
   SELECT COUNT(*) FROM document_dwg_pdf_links;
   SELECT COUNT(*) FROM document_native_files;
   ```
5. Пересчитать `/api/index/status` и reconciliation 3 286 файлов.
6. Добавить read-only endpoint диагностики audit/native.

P1:

- ZIP magic-проверка для 531 файла;
- решение по `.rar`/`.7z`;
- ускорить `/api/scan/status`.

## 6. Статус

```text
Deployment 1.1.6/schema19     активен
Backup                        не валидирован
ZIP 1.1.7                     не развёрнут
Индекс                        требует reconciliation
Audit/native                  нет API-подтверждения
Production readiness          условно, до P0
```

Отчёт не подтверждает полную production-готовность, пока P0-1..3
не закрыты.
