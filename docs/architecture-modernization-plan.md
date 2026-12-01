# DDS: план архитектурной модернизации БД и поиска

Дата: 2026-11-24
Статус: proposed

## 1. Цель

Снизить объём БД и время реакции на запросы без потери качества
поиска, подсветки и карточек документов.

Целевая архитектура хранения:

```text
page_text:
  page_id           стабильный целочисленный ключ
  doc_id            документ
  page_number       страница
  text_content      ОДНА копия исходного текста
  normalized_text   ОДНА копия нормализованного текста

text_index_fts:
  FTS-индекс ТОЛЬКО по normalized_text
  content='page_text'
  content_rowid='page_id'
  detail=full
```

Сниппеты и подсветка используют `page_text.text_content`.
Поиск и фразы — `normalized_text`.

## 2. Текущее состояние

База:

```text
documents               154 060
document_families        59 277
document_family_members  153 081
page_text              2 293 577
размер                    28 GB
journal_mode              WAL
```

Текущая схема:

```sql
page_text(doc_id, page_number, text_content)
text_index_fts(doc_id, page_number, text_content, normalized_text)
```

Проблемы:

1. исходный текст хранится дважды;
2. FTS индексирует и исходный, и нормализованный текст;
3. рабочий набор не помещается в page cache;
4. карточки/комплекты и поиск используют тяжёлые запросы;
5. широкий поиск возвращает слишком много страниц/сниппетов.

## 3. Принципы

- Сначала измерить, потом менять.
- Одна копия каждого вида текста.
- FTS хранит индекс, а не вторую копию текста.
- `detail=full` обязателен: DDS использует фразы и подсветку.
- Миграции — только с backup и rollback.
- Не запускать `VACUUM`/`integrity_check` на живой 28-ГБ БД.
- Не давать произвольный SQL API.
- Любое изменение проверять на копии целевой БД.

## 4. Этапы

### Этап 0. Baseline и защита от регрессий

Срок: 1 день.

Действия:

1. Зафиксировать текущий baseline:
   - размер БД и WAL;
   - `page_text`/FTS/counts;
   - p50/p95 для:
     - `/api/database/health`;
     - `/api/documents/{id}/card`;
     - `/api/search` (гидро, корпус, пустой запрос);
     - `/api/readyz`;
   - холодный и тёплый поиск;
   - 8/16 конкурентных читателей.
2. Сделать эталонный backup:
   ```bash
   sqlite3 dds_database.db ".backup 'backup/pre-fts2.db'"
   ```
3. Сохранить 100–200 реальных поисковых запросов и эталонные
   top-N результаты.
4. Зафиксировать SLO:
   - health p95 < 100 мс;
   - card p95 < 300 мс;
   - warm search p95 < 500 мс;
   - broad search p95 < 2 с;
   - ошибки 0;
   - размер БД — цель после P2, уточнить по benchmark.

Выход: baseline-отчёт и backup.

### Этап 1. Low-risk оптимизации без смены FTS

Срок: 2–3 дня.

1. Partial index для official-членов:
   ```sql
   CREATE INDEX IF NOT EXISTS idx_family_official
   ON document_family_members(family_id, official_revision)
   WHERE role = 'official';
   ```
2. NOCASE-индекс для имени/пустого списка:
   ```sql
   CREATE INDEX IF NOT EXISTS idx_documents_path_nocase
   ON documents(file_path COLLATE NOCASE);
   ```
3. Ленивые сниппеты:
   - первый ответ: список страниц + сниппет только для первой/видимой;
   - остальные — отдельным запросом.
4. Кэш карточек/комплектов:
   - TTL 30–60 с;
   - инвалидация после scan.
5. Увеличить TTL/размер кэша результатов поиска после замера.
6. `ANALYZE` после крупного scan, не при старте.
7. Проверить query plans:
   ```sql
   EXPLAIN QUERY PLAN ...;
   ```
   Не должно быть `SCAN` по 150k+ строк на типовых запросах.

Выход:

- без ошибок unit/API и smoke;
- query plans без полных сканов;
- baseline p95 не хуже.

### Этап 2. Storage v2: external-content FTS

Срок: 1–2 недели, включая репетицию.

#### 2.1. Проектирование

Целевые таблицы:

```sql
CREATE TABLE page_text_v2 (
    page_id INTEGER PRIMARY KEY,
    doc_id TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    text_content TEXT NOT NULL,
    normalized_text TEXT NOT NULL,
    UNIQUE (doc_id, page_number),
    FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON DELETE CASCADE
);

CREATE VIRTUAL TABLE text_index_fts_v2 USING fts5(
    normalized_text,
    content='page_text_v2',
    content_rowid='page_id',
    tokenize='unicode61',
    detail=full
);
```

Триггеры:

```sql
CREATE TRIGGER page_text_ai AFTER INSERT ON page_text_v2 BEGIN
  INSERT INTO text_index_fts_v2(rowid, normalized_text)
  VALUES (new.page_id, new.normalized_text);
END;

CREATE TRIGGER page_text_ad AFTER DELETE ON page_text_v2 BEGIN
  INSERT INTO text_index_fts_v2(text_index_fts_v2, rowid, normalized_text)
  VALUES ('delete', old.page_id, old.normalized_text);
END;

CREATE TRIGGER page_text_au AFTER UPDATE ON page_text_v2 BEGIN
  INSERT INTO text_index_fts_v2(text_index_fts_v2, rowid, normalized_text)
  VALUES ('delete', old.page_id, old.normalized_text);
  INSERT INTO text_index_fts_v2(rowid, normalized_text)
  VALUES (new.page_id, new.normalized_text);
END;
```

Ключевые решения:

- `text_content` **не входит** в FTS-индекс;
- `normalized_text` — единственная индексируемая колонка;
- сниппет из `page_text_v2.text_content`;
- `page_id` стабилен, не implicit rowid;
- `detail=full` сохраняет фразы и позиции.

#### 2.2. Миграция данных

На копии/стенде:

1. Создать `page_text_v2`.
2. Перенести `doc_id`, `page_number`, `text_content`.
3. Заполнить `normalized_text`:
   - из текущего FTS, если запись есть;
   - иначе пересчитать `normalize_text` из оригинала.
4. Создать FTS v2 и выполнить rebuild.
5. Проверить counts:
   ```text
   page_text_v2.rows == old page_text.rows
   FTS rows == page_text_v2.rows
   документы/страницы совпадают
   ```
6. Проверить, что `text_content` v2 совпадает с оригиналом
   выборочно и по хэшам.

#### 2.3. Код

Изменить:

- writer: писать `page_text_v2` + normalized, FTS через triggers;
- reader: `get_page_text` — page_text_v2;
- search q1/q2: join `page_text_v2` по `page_id`;
- snippets: `build_snippet(text_content)`, без `fts.snippet()`;
- удаление документа: page_text cascade + FTS triggers;
- `text_index_page_map`: либо адаптировать, либо удалить после проверки.

#### 2.4. Обязательные тесты

- поиск: обычные термины, фразы, префиксы, пустой запрос;
- нормализация раскладки: `ЕС`/`EC`;
- подсветка: одиночные слова, фразы, пунктуация;
- A9PK/A9PKS300/TQR;
- карточка/комплект;
- удаление и повторная индексация;
- конкурентные читатели;
- 500 SSE-клиентов;
- unit/API + smoke.

### Этап 3. Cutover

Срок: окно обслуживания.

1. Остановить scan/writer, не допускать записи.
2. Сделать backup.
3. Переключить v2-таблицы:
   - `page_text` → `page_text_legacy`;
   - `page_text_v2` → `page_text`;
   - `text_index_fts` → `text_index_fts_legacy`;
   - `text_index_fts_v2` → `text_index_fts`.
4. Обновить `schema_version` (например, v17).
5. Запустить приложение.
6. Прогнать smoke/acceptance.
7. Оставить legacy-таблицы до подтверждения; затем удалить
   отдельной maintenance-операцией.

Rollback:

- остановить приложение;
- вернуть старые таблицы/файл БД;
- запустить предыдущую версию;
- проверить counts и поиск.

### Этап 4. Post-cutover и hypercare

Срок: 1 неделя.

Мониторить:

- p50/p95 health/card/search;
- размер БД и WAL;
- page cache hit;
- медленные запросы (`db.query_slow`);
- ошибки;
- memory/disk.

Критерии успеха:

- нет регрессий поиска/подсветки;
- p95 card/search не хуже baseline;
- размер БД и FTS уменьшился;
- backup укладывается в окно.

### Этап 5. Решение о внешнем search engine

Только после этапов 1–4 и если не достигнуты SLO:

- Tantivy/Meilisearch для FTS;
- отдельная search-БД;
- PostgreSQL при multi-writer/HA.

Не делать одновременно с миграцией FTS.

## 5. Риски

| Риск | Вероятность | Влияние | Мера |
|---|---|---|---|
| Повреждение/потеря БД при миграции | средняя | высокое | backup, staging, rollback |
| Потеря фраз/подсветки | средняя | высокое | test matrix, detail=full |
| Долгая переиндексация 28 ГБ | высокая | среднее | окно, отдельный диск, staging |
| Нехватка места | средняя | высокое | проверить 2× размер |
| Регрессия карточек | низкая | среднее | golden queries |
| FTS triggers замедляют scan | средняя | среднее | batch insert, benchmark |
| Некорректная нормализация | средняя | высокое | parity-тесты |

## 6. Что не делать

- не давать `sql=` API;
- не делать `VACUUM` на живой 28-ГБ БД;
- не запускать `integrity_check` в обычном health;
- не использовать `detail=none` при фразах/подсветке;
- не добавлять массовые covering-индексы без замера;
- не хранить текст в трёх местах.

## 7. Результаты

Ожидаемый результат:

```text
1 копия original + 1 копия normalized + FTS index
меньше БД и page cache
быстрее холодный поиск/backup
без потери фраз, подсветки и карточек
```

Точные цифры (размер, p95) определяются benchmark на копии целевой
БД и фиксируются в отчёте перед cutover.
