# Phase F: production/UAT rollout — preparation status

Дата: 2026-12-03  
Статус: **release + deploy/UAT kit ready; target execution pending admin**  
Версия: **1.2.0**  
Schema: **32**

## 1. Релиз

```text
dist/dds-1.2.0.zip
sha256 1676d0bc0853faf7e1edaf01f92eebb7307106937ddeb87b0ef70ca6700a2122
files  489
```

Проверка:

```text
dds_release verify: ok
version: 1.2.0
```

`APP_VERSION=1.2.0`, `pyproject.toml=1.2.0`.

Релиз включает:

- schema32 migration;
- DWG sidecar sources/build script;
- `tools/dwg_text_index.py`;
- viewer/search/FTS code.

## 2. Deploy kit

Загружено в target:

```text
D:\doc\DDS_CUTOVER\dds-1.2.0.zip
D:\doc\DDS_CUTOVER\dds-1.2.0.zip.sha256
D:\doc\DDS_CUTOVER\dds-1.2.0.zip.manifest.json
D:\doc\DDS_CUTOVER\DEPLOY-1.2.0.md
D:\doc\DDS_CUTOVER\UAT-1.2.0.md
C:\DDS\app\deploy-1.2.0.ps1
C:\DDS\app\target-index-dwg.ps1
C:\DDS\app\target-uat-1.2.0.ps1
```

`deploy-1.2.0.ps1`:

- admin check;
- SHA check;
- requires latest schema31 backup `quick_check=ok`;
- stops DDS;
- saves `dds_core/dds_web/tools/run.py`;
- deploys;
- sets DWG env;
- starts, waits `ready` + schema32;
- rolls back code on failure.

DB rollback: restore schema31 backup separately.

## 3. UAT

Checklist: [UAT-1.2.0.md](../UAT-1.2.0.md)

Local evidence:

```text
unit                                     1373 passed, 5 skipped
smoke                                    101 passed
end-to-end index job                     passed
viewer smoke                             passed
search merge tests                       passed
release verify                           ok
source mutation                          0
```

## 4. Остаточные блокеры

1. **Windows sidecar binary собран**:
   `tools/dwg_extract/bin/dds-dwg-extract.exe`
   PE32+ x86-64, 23 380 992 bytes, включён в release.
2. **Target deploy/UAT** не выполнен: требуется администратор,
   свежий schema31 backup и окно миграции 31→32.
3. **Full effective corpus 128 GB** data-run **завершён**:
   39 981 файл, 39 959 parse_ok (99.945%), 22 failed;
   target indexing job надо запускать отдельно.
4. **P4 TLS/reverse proxy** остаётся отдельной сетевой задачей.

## 5. Критерии завершения F

```text
[ ] Windows binary built/uploaded
[ ] schema31 backup verified
[ ] deploy-1.2.0.ps1 returns ready/schema32
[ ] dwg_text_index subset produces FTS hits
[ ] UAT-1.2.0 checklist signed
[ ] rollback drill on canary DB
[ ] full corpus run complete
```

Code/release kit готов; production execution требует admin-окна.

Windows binary SHA-256: `ff3443f61b42253a4ca6a32c851e2314c3e33b7a045b0eaca3f7b83f5357f623`

## 6. Локальный запуск

См. [phase-f-screenshots/README.md](../phase-f-screenshots/README.md). Приложение
запущено на `http://127.0.0.1:8096/`, schema32, demo DB 10 docs / 9613
DWG text units.
