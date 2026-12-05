# Этап 4. Версионированные релизы, update и rollback

Дата: 2026-11-23

## 1. Цель

- версионированные релизы;
- immutable zip + manifest;
- проверка SHA-256;
- безопасная распаковка;
- переключение `current`;
- backup БД перед обновлением;
- rollback кода и БД;
- запрет update при работающем DDS;
- тесты и документация.

## 2. Release manager

Модуль:

```text
dds_web/bootstrap/release_manager.py
```

Функции:

```text
collect_release_files
build_release
verify_archive
stage_release
read_current
switch_current
list_releases
```

Архив:

```text
dds-<version>.zip
dds-<version>.zip.sha256
dds-<version>.zip.manifest.json
```

Внутри:

```text
release_manifest.json
  format
  version
  created_at
  files
    <path>
      sha256
      size_bytes
```

Исключаются:

```text
config.json
.env
dds_base/
dds_logs/
.venv/
.git/
tests/
reports/
dist/
*.db
*.log
*.pyc
```

## 3. Безопасность архива

- проверка SHA-256 архива;
- проверка `release_manifest.json`;
- проверка каждого файла по sha256;
- запрет zip-slip;
- запрет незаявленных файлов;
- отказ при уже установленной версии.

## 4. CLI

```bash
.venv/bin/python tools/dds_release.py build \
    --root /opt/dds \
    --version 1.2.0 \
    --output /opt/dds/dist

.venv/bin/python tools/dds_release.py verify /opt/dds/dist/dds-1.2.0.zip
```

Обновление:

```bash
systemctl stop dds
.venv/bin/python tools/dds_release.py update \
    /opt/dds/dist/dds-1.2.0.zip \
    --root /opt/dds \
    --config /opt/dds/config.json \
    --releases-dir /opt/dds/releases
systemctl start dds
```

Rollback:

```bash
systemctl stop dds
.venv/bin/python tools/dds_release.py rollback \
    --root /opt/dds \
    --config /opt/dds/config.json \
    --releases-dir /opt/dds/releases
systemctl start dds
```

## 5. Update

Порядок:

1. проверить архив;
2. проверить instance lock;
3. stage релиза;
4. backup БД;
5. переключить `releases/current`;
6. записать `release-state.json`.

Если DDS запущен:

```text
ERROR: DDS запущен (lock ...instance.lock).
Остановите сервис перед update/rollback.
```

Миграция схемы выполняется при следующем старте; backup создан
до миграции.

## 6. Rollback

Порядок:

1. переключить `current` на previous;
2. восстановить БД из backup update;
3. очистить state sidecars;
4. записать состояние.

При ошибке restore выполняется попытка вернуть предыдущий current.

## 7. Реальный rehearsal

Собран архив текущего проекта:

```text
version          1.1.0-demo
archive          /tmp/dds-release-demo/dist/dds-1.1.0-demo.zip
files            310
sha256           51af797a...
manifest_sha256  f9d74051...
```

Проверено:

```text
build      OK
verify     OK
stage      OK
switch     OK
status     current=1.1.0-demo
```

Архив не содержит `config.json`, `dds_base`, `dds_logs`, `.venv`,
`tests`, `reports`.

Update/rollback на временной БД:

```text
update 2.0.0  → current=2.0.0, backup создан
rollback      → current=1.0.0, БД восстановлена
```

## 8. Тесты

Добавлены:

```text
test_build_excludes_data_secrets_and_caches
test_verify_rejects_tampered_archive
test_stage_and_switch
test_update_and_rollback
test_zip_slip_manifest_is_rejected
test_update_requires_stopped_instance
```

Результат:

```text
unit/API .................................. 988 passed, 2 warnings
smoke ..................................... 41 passed
ruff ...................................... passed
mypy ...................................... 196 files, strict
```

## 9. Ограничения

- `switch_current` использует symlink; на Windows нужен
  junction/привилегия symlink или отдельный адаптер.
- CLI не управляет сервисом: stop/start выполняет systemd/WinSW.
- Runtime venv обновляется отдельно; архив содержит только код.
- Автоматический production-update не выполнялся; проверен
  rehearsal на временной БД.
- Для полноценного production нужен Windows/сервисный smoke.

## 10. Готовность к этапу 5

Этап 4 закрыт:

- релизы версионированы;
- manifest/checksum/zip-slip защита есть;
- stage/switch работают;
- update делает backup до миграции;
- rollback возвращает код и БД;
- работающий DDS блокирует update;
- тесты и документация есть.

**К этапу 5 — scan/performance hardening — готов.**
