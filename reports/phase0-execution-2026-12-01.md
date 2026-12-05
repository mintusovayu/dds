# Phase 0: статус выполнения

Дата: 2026-12-01
Версия кода: 1.1.78
Схема: 28

## 1. Итог

| Операция | Статус |
|---|---|
| API auth (1.1.77) | выполнено |
| Route-inventory тест | выполнено |
| Supervisor fail closed | выполнено |
| Supervisor auth тесты | выполнено |
| Сборка 1.1.78 | выполнено |
| Upload на target | **не выполнено: target недоступен** |
| Deploy/restart target | **не выполнено: target недоступен** |
| Проверка 401 на target | **не выполнена** |

**Phase 0 нельзя считать завершённой, пока target не поднят и
1.1.78 не развёрнут.**

## 2. Что сделано в коде

### API auth

Все `/api/*`, кроме `/api/healthz` и `/api/readyz`, требуют
валидную сессию. Проверено:

```text
без cookie → 401
после логина → 200
healthz/readyz → 200
```

Добавлен route-inventory тест: новый route без auth dependency
валит CI.

### Supervisor fail closed

`_action_allowed()` теперь:

- требует `DDS_SUPERVISOR_ACTION_TOKEN`;
- не разрешает действия с loopback при пустом токене;
- сравнивает через `hmac.compare_digest`;
- без токена возвращает 403 для всех admin mutations.

Тесты:

```text
нет токена + 127.0.0.1 → 403
неверный токен → 403
верный токен → 202
```

### Документация

- `docs/security.md` — обязательный токен supervisor, fail closed;
- `docs/deployment.md` — env-переменная токена.

## 3. Проверки

```text
unit/API .......................... 1161 passed
smoke/Playwright .................. 95 passed
ruff .............................. clean
mypy .............................. 242 files, strict
bundle check ...................... актуален
```

## 4. Release

```text
dist/dds-1.1.78.zip
SHA-256: ddb8048993f774a5d05f1d912b13fd4c4b6e3da5794a9371f6220e564d71f4ad
files: 235
verify: OK
```

## 5. Блокер target

Проверки с рабочей машины:

```text
ping 192.168.0.151          → 100% packet loss
http://192.168.0.151:8000   → connection refused
SMB \\192.168.0.151\Share   → NT_STATUS_CONNECTION_REFUSED
```

Причина: target выключен или недоступен по сети.

Невозможно:

- загрузить `dds-1.1.78.zip` в `DDS_CUTOVER`;
- выполнить deploy/restart;
- проверить 401 и вход;
- проверить SSE/карточки;
- выполнить backup/rollback target.

## 6. Что нужно для завершения Phase 0

1. Включить target и проверить сеть/порт 8000/SMB.
2. Выставить `DDS_SUPERVISOR_ACTION_TOKEN`.
3. Загрузить `dds-1.1.78.zip` в SMB-share.
4. Остановить DDS, сделать backup БД.
5. Развернуть 1.1.78, выполнить `pip install -r requirements.txt`.
6. Запустить DDS.
7. Проверить:
   ```bash
   curl -i /api/search?q=test      # 401
   curl -i /api/healthz            # 200
   curl -i /api/readyz             # 200
   ```
8. Войти в UI, выполнить поиск, открыть карточку, проверить SSE.
9. Проверить supervisor: без токена `POST /api/bootstrap/retry`
   → 403, с токеном → 202.

## 7. Готовность к Phase 1

**Локальный код готов.**
**Переход к Phase 1 не подтверждаю**, пока target не поднят и
1.1.78 не развёрнут: цель Phase 0 — не только код, но и
проверенный production target.
