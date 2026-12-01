# Оценка external-content FTS5 для DDS

Дата: 2026-11-24

## 1. Вывод

Предложение хранить **одну копию исходного и одну копию
нормализованного текста** — правильное.

Но сам переход на `content='page_text'` ещё не гарантирует этого.
Нужно одновременно:

- убрать `text_content` из индексируемых колонок FTS;
- хранить `text_content` и `normalized_text` один раз в `page_text`;
- индексировать только `normalized_text`;
- строить сниппеты из `page_text.text_content`, а не из FTS.

Иначе FTS external-content с двумя колонками может сохранить
двойной индекс и часть дублирования.

## 2. Что сейчас

Схема:

```sql
CREATE TABLE page_text (
    doc_id TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    text_content TEXT NOT NULL,
    PRIMARY KEY (doc_id, page_number)
);

CREATE VIRTUAL TABLE text_index_fts USING fts5(
    doc_id,
    page_number,
    text_content,
    normalized_text,
    tokenize='unicode61'
);
```

Фактически:

| Данные | page_text | FTS content | FTS index |
|---|---:|---:|---:|
| Исходный текст | 1 | 1 | индексируется |
| Нормализованный текст | 0 | 1 | индексируется |

Итого:

- две копии исходного текста;
- одна копия нормализованного;
- **оба текста ещё и индексируются**.

Именно двойной FTS-индекс по `text_content` и `normalized_text`
является скрытым резервом: индекс строится не только по
нормализованному, но и по исходному тексту.

## 3. Целевая схема

```sql
CREATE TABLE page_text (
    page_id INTEGER PRIMARY KEY,
    doc_id TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    text_content TEXT NOT NULL,
    normalized_text TEXT NOT NULL,
    UNIQUE (doc_id, page_number)
);

CREATE VIRTUAL TABLE text_index_fts USING fts5(
    normalized_text,
    content='page_text',
    content_rowid='page_id',
    tokenize='unicode61',
    detail=full
);
```

Что получаем:

| Данные | page_text | FTS |
|---|---:|---:|
| Исходный текст | 1 | 0 |
| Нормализованный текст | 1 | 0 |
| Индекс | — | только normalized |

То есть ровно **одна копия исходного + одна копия
нормализованного + FTS-индекс**.

`detail=full` нужен, потому что DDS использует:

- фразовые запросы;
- позиции токенов для подсветки;
- сниппеты.

`detail=none` даст меньший индекс, но сломает фразы/позиции;
для DDS это нежелательный компромисс.

## 4. Почему нормализация нужна

`normalize_text()` приводит текст к нижнему регистру и заменяет
визуально похожие кириллические символы на латинские:

```text
ЕС-423-1  → ec-423-1
EC-423-1  → ec-423-1
```

Это требование поиска, нечувствительного к раскладке.
Нормализованный текст должен индексироваться и храниться один раз:
его нельзя вычислять на лету для готового FTS-индекса.

Исходный текст нужен для:

- читаемых сниппетов;
- отображения страницы;
- подсветки в исходной раскладке.

Поэтому две колонки в `page_text` — правильный минимум.

## 5. Что изменится в запросах

### Поиск

```sql
SELECT p.doc_id, p.page_number, p.text_content
FROM text_index_fts f
JOIN page_text p ON p.page_id = f.rowid
WHERE text_index_fts MATCH ?
ORDER BY rank
LIMIT ? OFFSET ?;
```

### Сниппеты

Сниппет строится из `p.text_content` существующим
`build_snippet`/серверным экстрактором терминов, без
`fts.snippet()` и без чтения `fts.text_content`.

### Обновление

`page_text` — content-таблица. Нужны triggers или явные
FTS delete/insert операции при:

- вставке страницы;
- обновлении нормализованного текста;
- удалении документа.

`page_id` стабилен; текущий rowid на `(doc_id,page_number)` для
этого неудобен, поэтому вводится целочисленный PK.

## 6. Ожидаемый эффект

Должно уменьшиться:

- число копий текста;
- размер FTS-индекса (исчезает индекс по `text_content`);
- рабочий набор ОС/page cache;
- время холодного поиска и backup.

Не следует обещать конкретный процент без benchmark: индекс FTS
зависит от частоты терминов и detail. Правильная оценка — только
на копии 28 ГБ.

## 7. Риски и ограничения

1. **Миграция большая**: 2.29 млн страниц, 28 ГБ.
   Нужен backup, свободное место и окно обслуживания.
2. **Сниппеты**: нельзя использовать `fts.snippet()`; нужен
   собственный builder из `page_text`.
3. **Фразы**: обязательно `detail=full`.
4. **Нормализация**: при изменении `normalize_text` придётся
   переиндексировать обе колонки.
5. **Триггеры**: external-content FTS требует аккуратной
   синхронизации; batch-writer должен быть протестирован.
6. **Регрессия поиска**: сравнить recall/precision и подсветку
   на корпусе, особенно A9PK/A9PKS300 и TQR.
7. **Роллбэк**: держать старую БД/индекс до приёмки.

## 8. План миграции

1. Сделать backup.
2. Создать новую `page_text_v2` с `page_id`, original и normalized.
3. Заполнить normalized из текущего FTS или пересчитать из original.
4. Создать `text_index_fts_v2` external-content.
5. Прогнать benchmark на копии:
   - поиск;
   - phrase;
   - highlight;
   - A9PK/A9PKS300/TQR;
   - пустой запрос;
   - карточки/комплекты.
6. Сравнить размер БД, latency, корректность.
7. Переключить writer/search, сохранить старую БД для rollback.

## 9. Вердикт

**Да, архитектурно это правильный шаг**, и ваша формула
«одна копия исходного + одна копия нормализованного» точна.

Но реализовывать нужно как:

```text
page_text: original + normalized (по одной копии)
FTS: только индекс по normalized
snippets: original из page_text
```

Именно удаление `text_content` из индексируемых колонок FTS даёт
основной выигрыш; простая замена таблицы на external-content без
этого может не дать ожидаемого эффекта.
