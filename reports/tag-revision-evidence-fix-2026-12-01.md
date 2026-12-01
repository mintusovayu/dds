# Почему у ревизии 4 не было «Связанных тегов»

Дата: 2026-12-01
Документ: `TDM\1800-0000-220-LST-002`

## 1. Факты

Все ревизии одного документа:

```text
LST-002-0   0 тегов
LST-002-1   73 тега (146 evidence)
LST-002-2   0 тегов
LST-002-3   0 тегов
LST-002-4   0 тегов
```

У всех ревизий есть `tag_doc_state`, то есть индекс считал их
обработанными.

## 2. Причина

В fallback-экстракторе `_extract_all_tags()` стоял глобальный
счётчик:

```python
seen_snippets: dict[str, int] = {}
...
if seen_snippets.get(tag, 0) >= 2:
    continue
```

Лимит «не более 2 сниппетов на тег» применялся **ко всему индексу**,
а не к документу.

`page_text` обходится по порядку. Первой попадалась ревизия 1:
для каждого из 73 тегов записывались 2 evidence (итого 146).
Для ревизий 0/2/3/4 те же теги уже достигали глобального лимита 2,
и fallback не добавлял ничего.

Структурные extractor'ы (IND/cable/title) для LST ничего не дали,
поэтому у ревизии 4 не осталось ни одного evidence.

Дополнительно `tag_doc_state` уже существовал, поэтому
`refresh_incremental()` не переобрабатывал эти документы.

## 3. Исправление

Лимит теперь привязан к паре **(doc_id, tag)**:

```python
seen_snippets: dict[tuple[str, str], int] = {}
cap_key = (str(doc_id), tag)
if seen_snippets.get(cap_key, 0) >= 2:
    continue
```

Это даёт evidence каждой ревизии, а не только первой.

## 4. Проверка на копии

После сброса состояния только для `LST-002-4` и
`refresh_incremental()`:

```text
LST-002-1 evidence = 146
LST-002-4 evidence = 146
related_tags(-4)   = 73
```

API карточки ревизии 4:

```json
{"document_set":{"related_tags":["1550-BLD-001", ...]}}
```

## 5. Восстановление на target

Полный rebuild не обязателен. В release добавлен инструмент:

```powershell
python tools\repair_tag_evidence.py --db dds_base\dds_database.db
```

Инструмент работает пакетами по 250 документов с прогрессом,
ETA и безопасным Ctrl+C. Схема v28 добавляет индексы
`tag_evidence(doc_id)` и `tag_relation(doc_id)`, из-за отсутствия
которых старый запуск так долго искал кандидатов.

Он:

1. находит документы без `tag_evidence`;
2. удаляет их `tag_doc_state`;
3. запускает `refresh_incremental()` только по ним.

Для полной переоценки всех тегов можно выполнить полный rebuild:

```powershell
python tools\build_tag_index.py --db dds_base\dds_database.db
```

## 6. Release

Исправление входит в `1.1.77`. Target работает на `1.1.72`;
после deploy нужно выполнить repair/rebuild.
