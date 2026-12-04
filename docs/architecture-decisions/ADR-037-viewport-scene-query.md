# ADR-037: Viewport scene queries and client-side LOD priorities

| Поле | Значение |
|---|---|
| Дата | 2026-12-03 |
| Автор | lead |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-036, ADR-030 |
| Фаза внедрения | D |

---

## Контекст

ADR-036 отдаёт сцену целиком. Для DWG 200 MB / 4.5M entities это
неприемлемо: JSON, память браузера и первая отрисовка деградируют.
Нужен Phase D механизм ограничения и приоритизации без смены
scene contract.

## Альтернативы

### Альтернатива 1: предварительные immutable tiles

Плюсы: кэш, параллельная загрузка. Минусы: нужен tile builder,
LRU, сложная инвалидация, пока нет viewer hotspots.

### Альтернатива 2: viewport bbox + limit + priority

Плюсы: использует существующий scene/cache; простой API; можно
добавить tiles позже; текст приоритетнее линий.
Минусы: каждый pan/zoom делает запрос; нужен debounce; при cap
часть геометрии отсутствует.

### Альтернатива 3: отдавать всё и LOD в браузере

Плюсы: нет запросов. Минусы: initial payload/parse memory; не
решает 4.5M entities.

**Принята альтернатива 2**, с явным `truncated` и последующим
tiles builder при необходимости.

## Решение

1. `DwgSceneArtifact.filter_bbox(bbox, limit)`:
   - пересечение bbox;
   - приоритет text → площадь bbox → handle;
   - cap + `truncated`.
2. API scene принимает `min_x/min_y/max_x/max_y/limit`.
3. Frontend запрашивает viewport после fit/pan/zoom с debounce 220 ms.
4. Layer opacity/isolate и shift-rectangle selection — клиентские,
   без изменения DWG.
5. Полный scene остаётся cache-артефактом; API не пишет source.

## Последствия

Плюсы:

- initial response ограничен;
- текст не теряется при cap;
- no schema change;
- tiles можно добавить как второй слой.

Минусы:

- pan/zoom network requests;
- bbox cap может пропускать мелкие entities;
- нужен debounce/abort;
- tile cache пока отсутствует.

## Ссылки

- ADR-036
- `reports/dwg-viewer-text-plan-2026-12-03/VIEWER-PLAN.md`
