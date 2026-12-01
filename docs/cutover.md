# Cutover и hypercare

## Go/No-Go

До cutover должны быть закрыты:

- acceptance/DR (этап 8);
- backup за последние 24 ч;
- release archive проверен;
- конфигурация прошла preflight;
- maintenance window согласовано;
- ответственный за rollback назначен.

Если 50k/72h/Windows/ACL не проверены — только
**conditional pilot**, не полный production.

## Окно обслуживания

```text
T-30 мин  уведомление пользователей
T-10 мин  freeze изменений
T-0       stop DDS
T+1       preflight + backup
T+2       update release
T+3       start DDS
T+5       health/ready/search smoke
T+15      решение: продолжить или rollback
```

## Автоматизированный cutover

```bash
# 1. Проверка без изменений
python tools/dds_cutover.py preflight dds-1.2.0.zip \
    --root /opt/dds --config /opt/dds/config.json

# 2. Dry-run
python tools/dds_cutover.py execute dds-1.2.0.zip \
    --root /opt/dds --config /opt/dds/config.json \
    --dry-run

# 3. Реальный cutover
python tools/dds_cutover.py execute dds-1.2.0.zip \
    --root /opt/dds --config /opt/dds/config.json \
    --stop-command "systemctl stop dds" \
    --start-command "systemctl start dds" \
    --verify-url http://127.0.0.1:8000 \
    --yes
```

`execute`:

1. verify archive;
2. config preflight;
3. проверяет instance lock;
4. останавливает сервис;
5. создаёт backup и переключает release;
6. запускает сервис;
7. проверяет `/api/healthz` и `/api/readyz`;
8. пишет `cutover-state.json`.

## Rollback

```bash
python tools/dds_cutover.py execute ... --rollback-on-failure --yes
```

Или вручную:

```bash
python tools/dds_release.py rollback \
    --root /opt/dds --config /opt/dds/config.json
systemctl start dds
```

Rollback обязателен, если:

- health/ready не прошли;
- search smoke не прошёл;
- schema migration error;
- ошибки в логах;
- пользователи не могут войти.

## Hypercare (этап 10)

Первые 2 недели:

- ежедневно: backup, `/api/readyz`, metrics, alerts;
- ежедневно: поиск по контрольным запросам;
- ежедневно: scan errors/очередь;
- раз в неделю: restore drill на копии;
- запрет новых функций, только исправления;
- критерий выхода: 14 дней без потери данных,
  backup ежедневно, restore rehearsal успешен.

## Ответственные

| Роль | Ответственность |
|---|---|
| Владелец продукта | Go/No-Go, окно |
| Ops | stop/start, service |
| Разработчик | release, migration, fix |
| Ответственный за данные | backup/restore |
