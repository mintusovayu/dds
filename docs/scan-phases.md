# Фазы сканирования и восстановление после сбоя

## Primary и secondary

### Primary

Заполняет:

- `documents`;
- `page_text`;
- `text_index_fts`;
- identifiers (пост-обработка).

После primary уже работает **полнотекстовый поиск**. Но фильтры:

- объект;
- дисциплина;
- тип документа;
- FD/AS/TQR;
- T/A/F;

ещё не гарантированы: metadata и семейства/связи заполняет secondary.

### Secondary

Выполняется после primary:

1. `DocumentMetadataService.update_all_documents()` — object/discipline/type/unmatched;
2. `DocumentRelationService.rebuild()` — families, members, AS/FD/TQR relations;
3. модули — дополнительные данные.

Вторичная фаза **создаёт отдельную запись в `scan_state`** с `phase='secondary'`.
Это позволяет отличить:

```text
primary completed, secondary не начинался
primary completed, secondary running/interrupted/error
primary completed, secondary completed
```

## Когда фильтры начинают работать

| Фильтр | Когда доступен |
|---|---|
| Полнотекстовый поиск | после primary |
| Объект/дисциплина/тип | после secondary metadata |
| FD/AS/TQR | после secondary relation rebuild |
| T/A/F | после secondary relation rebuild |
| identifiers | после primary + identifier finalizing |

## Частичный primary

Если процесс упал во время primary:

- документы, попавшие в зафиксированные батчи, остаются;
- незавершённая транзакция откатывается;
- `scan_state` primary остаётся `running`;
- при старте она становится `interrupted`.

При следующем старте:

- `secondary_recovery_required()` проверяет metadata, relation pending и последнюю secondary-запись;
- если заполнение неполное, запускается фоновая secondary recovery;
- `/api/scan/status` отдаёт `secondary_pending=true`;
- после успешного завершения — `false`.

## Secondary после ошибок

Вторичная фаза запускается также после:

```text
primary = completed_with_errors
```

Если relation rebuild завершился ошибкой, запись secondary получает
`completed_with_errors`/`error`; следующий старт повторит secondary.

## Гарантии

- secondary metadata выполняется одной транзакцией;
- relation builder сериализован отдельной блокировкой;
- secondary recovery не блокирует запуск веб-сервера;
- при `SIGKILL` незавершённая secondary остаётся `running` и после
  рестарта становится `interrupted`;
- повторный secondary идемпотентен.
