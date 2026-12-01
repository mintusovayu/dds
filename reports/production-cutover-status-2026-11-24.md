# Production cutover Stage 3: статус

Дата: 2026-11-24
Статус: **выполнен пользователем; target работает на schema18**

## 1. Выполнено

- Stage 3 runtime schema v18;
- writer переведён на `page_text` + triggers;
- search q2 читает оригинал из `page_text`;
- миграции/тесты;
- Stage 2 staging DB: 16.7 ГБ, schema18;
- release v18:
  `dist/dds-1.1.0-minimal.zip`
  SHA-256 `958e9c8d23bb080c16865a0497636ce61105346700e5b9c40c4c4b057226f343`;
- Stage2 DB SHA-256:
  `36e976cc3e1feda8001482924e68e88201edc463fc4a54055296f9eedbd8087f`.

## 2. Очистка

Удалены:

```text
stage3-config.json
stage3_logs/
stage3_rd/
dds-startup-status.json
.pytest_cache/
.mypy_cache/
.ruff_cache/
.import_linter_cache/
.benchmarks/
.render-cache/
__pycache__/ (кроме .venv)
runtime sidecars stage2_db.db.auth.sqlite*
runtime sidecars stage2_db.db.scan_events.sqlite*
```

Сохранены:

```text
stage2_db.db + .sha256    — cutover artifact
dist/                     — release
reports/                  — evidence
dds_logs_target/          — исходные логи
dds_base/                 — локальная рабочая БД
```

## 3. Блокер production cutover (исторически)

Целевой узел `192.168.0.151`:

```text
SSH 22       closed
WinRM 5985   open, SMB credentials rejected
SMB C$/D$    ACCESS_DENIED (включая SERVERMIBAIM\fulledit и .\fulledit)
SMB Share    доступен (D:\doc), fulledit
RDP 3389     open; fulledit проходит проверку пароля,
              но сервер запрещает Remote Desktop
```

Целевое приложение:

```text
C:\DDS\app
C:\DDS\app\dds_base\dds_database.db
```

SMB-доступ позволяет писать только в `D:\doc` (Share), но **не в
C:\DDS\app**. Поэтому заменить код и БД и перезапустить supervisor
с текущего рабочего места нельзя.

На target share подготовлен каталог:

```text
D:\doc\DDS_CUTOVER
  dds-1.1.0-minimal-v18.zip
  dds-1.1.0-minimal-v18.zip.sha256
  README.txt
  stage2_db.db (16 704 339 968 bytes, загружен)
  stage2_db.db.sha256
```

Пакет на target проверен: размеры и SHA-256 совпадают с локальными.
Production DB target пока остаётся schema16; приложение не изменялось.

## 4. Ручной cutover на target (выполнен)

1. Остановить DDS/supervisor.
2. Сделать backup:
   ```powershell
   Copy-Item C:\DDS\app\dds_base\dds_database.db `
     C:\DDS\app\dds_base\dds_database.db.pre-stage3 -Force
   ```
3. Скопировать:
   ```powershell
   Copy-Item D:\doc\DDS_CUTOVER\stage2_db.db `
     C:\DDS\app\dds_base\dds_database.db -Force
   Remove-Item C:\DDS\app\dds_base\dds_database.db-wal,
     C:\DDS\app\dds_base\dds_database.db-shm -ErrorAction SilentlyContinue
   ```
4. Развернуть `dds-1.1.0-minimal-v18.zip` поверх
   `C:\DDS\app`, сохранив `config.json` и `dds_base`.
5. Запустить DDS.
6. Проверить:
   - `/api/healthz`;
   - `/api/readyz`;
   - schema version18;
   - поиск `гидро`;
   - карточку;
   - lazy pages.
7. Rollback: вернуть `.pre-stage3` DB и предыдущий release.

## 5. Stage 4

Stage 4 (hypercare) не начат, потому что production cutover
не выполнен. Нужен доступ к `C:\DDS\app` (RDP/SMB-admin) либо
выполнение команд выше на target.
