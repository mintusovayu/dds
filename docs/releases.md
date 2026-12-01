# Версионированные релизы DDS

## Раскладка production

```text
/opt/dds/
├── config.json          # не входит в release
├── dds_base/            # БД и backup, не входит в release
├── dds_logs/            # логи, не входит в release
├── releases/
│   ├── 1.1.0/
│   ├── 1.2.0/
│   └── current -> 1.2.0
└── release-state.json
```

Release содержит **только код**. `config.json`, БД, логи и `.venv`
в архив не попадают.

## Сборка

```bash
python tools/dds_release.py build \
    --root /opt/dds \
    --version 1.2.0 \
    --output /opt/dds/dist
```

Создаются:

```text
dds-1.2.0.zip
dds-1.2.0.zip.sha256
dds-1.2.0.zip.manifest.json
```

Архив содержит `release_manifest.json` с SHA-256 каждого файла.

Проверка:

```bash
python tools/dds_release.py verify dds-1.2.0.zip
```

## Установка

```bash
python tools/dds_release.py stage dds-1.2.0.zip \
    --releases-dir /opt/dds/releases
python tools/dds_release.py switch \
    --releases-dir /opt/dds/releases \
    --version 1.2.0
```

`stage` распаковывает только проверенные файлы и отвергает
zip-slip/незаявленные файлы.

## Обновление

**Сначала остановить сервис.**

```bash
systemctl stop dds
python tools/dds_release.py update dds-1.2.0.zip \
    --root /opt/dds \
    --config /opt/dds/config.json \
    --releases-dir /opt/dds/releases
systemctl start dds
```

`update`:

1. проверяет архив;
2. проверяет instance lock (DDS должен быть остановлен);
3. распаковывает релиз;
4. создаёт DDS backup БД;
5. переключает `releases/current`;
6. пишет `release-state.json`.

Миграция схемы выполняется при следующем старте приложения.
Backup создаётся **до** миграции.

## Rollback

```bash
systemctl stop dds
python tools/dds_release.py rollback \
    --root /opt/dds \
    --config /opt/dds/config.json \
    --releases-dir /opt/dds/releases
systemctl start dds
```

Rollback:

1. переключает `current` на previous;
2. восстанавливает БД из backup, созданного update;
3. очищает state sidecars;
4. пишет состояние.

## Ограничения

- `switch_current` использует symlink; на Windows требуется
  привилегия symlink/junction или замена на junction-механизм.
- CLI не запускает/не останавливает сервис: это делает service manager.
- Runtime venv обновляется отдельно; release содержит только код.
- Перед update всегда проверьте свободное место и backup.
