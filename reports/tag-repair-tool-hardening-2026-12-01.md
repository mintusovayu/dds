# Доработка repair_tag_evidence: почему было долго и что изменено

Дата: 2026-12-01

## 1. Почему старый запуск «висел»

У `tag_evidence` был только индекс по `tag`:

```text
idx_tag_evidence_tag (tag, confidence DESC)
```

Индекса по `doc_id` не было. Запрос поиска документов без evidence:

```sql
SELECT d.doc_id FROM documents d
WHERE NOT EXISTS (SELECT 1 FROM tag_evidence e WHERE e.doc_id = d.doc_id)
```

Для каждого из 154 000 документов фактически перебиралась таблица
`tag_evidence` (1,3 млн строк). Это давало очень долгий старт без
единой строки прогресса.

После этого старый инструмент одной транзакцией вызывал
`refresh_incremental()` по всем найденным документам — тоже без
промежуточных коммитов и вывода.

## 2. Что изменено

### 2.1. Схема v28

Добавлены индексы:

```sql
CREATE INDEX idx_tag_evidence_doc ON tag_evidence(doc_id);
CREATE INDEX idx_tag_relation_doc ON tag_relation(doc_id);
```

Это ускоряет:

- поиск документов без evidence;
- `related_tags` в карточке документа;
- пакетный ремонт.

### 2.2. Пакетная обработка

`refresh_incremental()` теперь принимает `doc_ids`:

```python
service.refresh_incremental({"doc-1", "doc-2"})
```

Инструмент обрабатывает пачки по `--batch-size` (по умолчанию 250)
и коммитит каждую пачку отдельно.

### 2.3. Обратная связь

Пример:

```text
Проверка схемы и подготовка tag-индекса…
Поиск документов без tag_evidence…
Кандидатов: 115760; batch_size=250; dry_run=False
[250/115760] 169.8 docs/s  ETA 00:11  evidence=1304408  failed=0
[500/115760] 171.2 docs/s  ETA 00:11  evidence=1304791  failed=0
```

Выводится:

- число кандидатов;
- сколько обработано;
- скорость;
- ETA;
- число evidence;
- ошибки.

### 2.4. Надёжность

- **нет глобального `DELETE tag_doc_state`**;
- каждая пачка фиксируется отдельно;
- `Ctrl+C` безопасен: обработанные пачки остаются, повторный запуск
  продолжит с оставшихся;
- ошибка пачки повторяется по одному документу;
- `--dry-run` показывает объём без записи;
- `--limit` ограничивает прогон;
- `--batch-size` настраивается.

## 3. Замер

На копии:

```text
кандидатов: 115 760
batch-size: 250
скорость:   ~170 docs/s
оценка:     ~11 минут
```

Старый вариант на этом объёме не давал прогресса и работал
одной транзакцией.

## 4. Как запускать на target

Остановить DDS, затем:

```powershell
python tools\repair_tag_evidence.py --db dds_base\dds_database.db
```

Сначала полезно посмотреть объём:

```powershell
python tools\repair_tag_evidence.py --db dds_base\dds_database.db --dry-run
```

Прервать можно `Ctrl+C` — повторный запуск продолжит.

## 5. Release

Изменения входят в `1.1.75`:

- schema28;
- индексы `doc_id`;
- пакетный `refresh_incremental`;
- новый `repair_tag_evidence.py`;
- исправления анимации и ревизий.
