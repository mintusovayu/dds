# DDS 1.1.6: production cutover runbook

Дата: 2026-11-28
Целевой узел: `192.168.0.151`
Приложение: `C:\DDS\app`
БД: `C:\DDS\app\dds_base\dds_database.db`
Release: `D:\doc\DDS_CUTOVER\dds-1.1.6.zip`

Статус: **ожидает ручного выполнения на target**

## 0. Зафиксировать исходное состояние

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/readyz |
  ConvertTo-Json -Depth 5
```

Ожидается:

```text
schema_version: 18
documents: ~154273
```

Проверить release:

```powershell
Get-FileHash D:\doc\DDS_CUTOVER\dds-1.1.6.zip -Algorithm SHA256
```

Должно быть:

```text
25e51cefb12fa402b35642811a25bc1d475cc91ef6388e75f59cb759650d549d
```

## 1. Дождаться свежего backup

Текущий backup создаётся в:

```text
C:\DDS\app\dds_base\backups\
```

Признак завершения — наличие рядом с `.db.xz` файла:

```text
dds_backup_20261128_061644.db.xz.json
```

Проверить metadata:

```powershell
Get-Content C:\DDS\app\dds_base\backups\dds_backup_20261128_061644.db.xz.json |
  ConvertFrom-Json |
  Select-Object quick_check, schema_version, documents, sha256
```

Требуется:

```text
quick_check = ok
schema_version = 18
```

Если JSON нет — backup ещё идёт. **Не останавливать DDS и не начинать
cutover до завершения backup.**

## 2. Остановить DDS

Использовать штатный способ target (WinSW/scheduled task/supervisor).
Примеры:

```powershell
# WinSW
Stop-Service DDS -Force

# Task Scheduler
Stop-ScheduledTask -TaskName DDS
```

Проверить, что порт свободен:

```powershell
Test-NetConnection 127.0.0.1 -Port 8000
```

## 3. Сделать локальную копию БД перед v19

```powershell
Copy-Item C:\DDS\app\dds_base\dds_database.db `
  C:\DDS\app\dds_base\dds_database.db.pre-v19 -Force
```

Если есть WAL/SHM — удалить только после остановки:

```powershell
Remove-Item C:\DDS\app\dds_base\dds_database.db-wal,
  C:\DDS\app\dds_base\dds_database.db-shm -ErrorAction SilentlyContinue
```

## 4. Сохранить старый код

```powershell
$old = 'C:\DDS\app.pre-1.1.6'
New-Item -ItemType Directory -Path $old -Force | Out-Null
robocopy C:\DDS\app $old dds_web dds_core run.py requirements.txt /E
```

`config.json` и `dds_base` не копировать.

## 5. Развернуть release

```powershell
Expand-Archive D:\doc\DDS_CUTOVER\dds-1.1.6.zip `
  -DestinationPath C:\DDS\app -Force
```

Архив не содержит `config.json` и `dds_base`; они сохраняются.

Проверить, что конфиг на месте:

```powershell
Test-Path C:\DDS\app\config.json
Test-Path C:\DDS\app\dds_base\dds_database.db
```

## 6. Первый запуск: schema19 + shadow

Установить режим `shadow` для процесса DDS. Если сервис запускается
через wrapper `.bat`, добавить в него:

```bat
set DDS_DWG_PDF_POLICY=shadow
```

Если через WinSW — добавить переменную в XML/сервисное окружение.
Не использовать `setx` вслепую, если сервис работает под другой учёткой.

Запустить DDS и дождаться:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/readyz |
  ConvertTo-Json -Depth 5
```

Ожидается:

```text
schema_version: 19
```

Проверить таблицу:

```powershell
C:\DDS\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect(r'C:\DDS\app\dds_base\dds_database.db'); print(c.execute('select count(*) from document_dwg_pdf_links').fetchone())"
```

Сразу после старта — `0`; это нормально.

## 7. Полный scan в shadow

В UI:

```text
Настройки → Сканирование → Запустить
```

Или API:

```powershell
# Сначала войти в UI, затем в DevTools/HTTP-клиенте:
# POST /api/scan/start с cookie сессии
```

Ждать завершения. Ориентир:

```text
total_files ~157 000
elapsed ~13–20 мин
secondary scan завершён
```

Проверить audit:

```powershell
C:\DDS\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect(r'C:\DDS\app\dds_base\dds_database.db'); print(c.execute('select count(*), sum(pdf_path is null) from document_dwg_pdf_links').fetchone())"
```

Ожидается около:

```text
(39847, 225)
```

Точное число зависит от текущего РД; главное — таблица заполнена,
unmatched не равен нулю.

В shadow UI должен остаться прежним: native-иконки не появляются
массово.

## 8. Включить v1

Остановить DDS, изменить режим:

```bat
set DDS_DWG_PDF_POLICY=v1
```

Запустить снова, убедиться:

```text
/api/readyz → schema19
```

Запустить **ещё один полный scan** — именно он заполняет
`document_native_files` по правилам v1.

После scan проверить:

```powershell
C:\DDS\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect(r'C:\DDS\app\dds_base\dds_database.db'); print('links',c.execute('select count(*) from document_dwg_pdf_links').fetchone()[0]); print('native',c.execute('select count(*) from document_native_files').fetchone()[0])"
```

Проверить в UI:

- native-иконки у PDF;
- карточку документа;
- скачивание PDF/РЕД;
- поиск `гидро`;
- пагинацию и вкладки.

## 9. Rollback

Немедленный rollback UI:

```bat
set DDS_DWG_PDF_POLICY=legacy
```

и перезапуск.

Полный rollback:

1. Остановить DDS.
2. Вернуть старый код:
   ```powershell
   robocopy C:\DDS\app.pre-1.1.6 C:\DDS\app dds_web dds_core run.py requirements.txt /E
   ```
3. Вернуть БД:
   ```powershell
   Copy-Item C:\DDS\app\dds_base\dds_database.db.pre-v19 `
     C:\DDS\app\dds_base\dds_database.db -Force
   Remove-Item C:\DDS\app\dds_base\dds_database.db-wal,
     C:\DDS\app\dds_base\dds_database.db-shm -ErrorAction SilentlyContinue
   ```
4. Запустить DDS, проверить schema18/ready.

## 10. Отчёт после выполнения

Прислать:

```text
/api/readyz
размер/JSON backup
audit: count + unmatched
native: count
результат поиска/карточки
```

До этого Stage 5 не считается завершённым.
