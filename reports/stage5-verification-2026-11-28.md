# Stage 5 verification: production target

Дата: 2026-11-28
Target: `192.168.0.151:8000`

## 1. Подтверждено

```text
/api/readyz            200 ready
schema_version         19
documents              154 284
app_version            1.1.6
build_hash             1.1.6
```

В таблицах присутствует:

```text
document_dwg_pdf_links
```

Новый endpoint работает:

```text
/api/system/logs       200
```

Последний scan:

```text
phase                secondary/done
total_files          157 570
processed_files      157 570
error_files          46
native found         44 060
native matched       40 263
```

Это подтверждает, что новый native/audit-код выполнялся.

## 2. Критическое расхождение: backup отсутствует

На момент проверки:

```text
/api/system/metrics:
  backup.latest = null
  backup.count  = 0

/api/database/restore/candidates:
  []
```

То есть после cutover на target нет ни одного валидного backup.

Причина требует проверки: старые backup удалены, backup-каталог
очищен или backup-процесс не завершился.

Запущен новый backup:

```text
POST /api/database/backup
```

API вернул `502` (как и раньше, из-за таймаута HTTP), но процесс
создания snapshot стартовал: свободное место уменьшилось примерно
на 16 ГБ. Нужно дождаться:

```text
C:\DDS\app\dds_base\backups\dds_backup_*.db.xz.json
```

и проверить:

```text
quick_check = ok
schema_version = 19
```

До этого Stage 5 нельзя считать полностью закрытым по hypercare.

## 3. Аудит

Наличие audit-таблицы подтверждено.

Точное число строк `document_dwg_pdf_links` через текущий API не
отдаётся; на target нужно выполнить:

```powershell
C:\DDS\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect(r'C:\DDS\app\dds_base\dds_database.db'); print(c.execute('select count(*), sum(pdf_path is null) from document_dwg_pdf_links').fetchone())"
```

Ожидается заполненная таблица; native scan уже дал 40 263
сопоставления, но это не заменяет проверку audit.

## 4. Дополнительные наблюдения

- scan завершён с 46 ошибками (`completed_with_errors`);
- `/api/scan/status` в логах отвечал 1–7 секунд;
- поиск `гидро` отвечал около 1.25 с;
- backup после cutover отсутствовал.

## 5. Статус

Deployment кода и schema19: **подтверждён**.
Production hypercare: **не завершён**, пока не создан и не проверен
backup, а также не подтверждён count audit-таблицы.

После завершения backup и запроса count можно закрывать Stage 5.
