# DWG viewer — цикл исправлений 5

Дата: 2026-12-05  
Коммит: `cebab1d fix(dwg): guard arc geometry and reject legacy scene contracts`

## 1. Закрыто/продвинуто

| Находка | Исправление | Проверка |
|---|---|---|
| H-6 legacy v1/v2 | `scene_from_payload` больше не принимает v1/v2 и не переклеивает их в v3; ошибка `explicit migration` | parametrized regression test v1/v2 |
| H-angle/de Boor | нормализация углов дуг/эллипсов без потенциально бесконечных `while`; guard нефинитных значений; de Boor: `degree < count`, finite `u`/knots | Rust test `arc_angles_are_normalized_and_guarded` |
| B3 (частично) | initial scene limit 50k→15k, visible bbox limit 50k→20k; duplicate `body.appendChild(props)` удалён | Node/smoke |
| Windows sidecar | пересобран из текущего source под `x86_64-pc-windows-gnu` | `file` + Rust build |
| Contract | текущий scene JSON остаётся v3/41; legacy теперь только explicit migration | Python/Rust tests |

## 2. Проверки

```text
local unit        1422 passed
local smoke       110 passed
Node               14 passed
Rust               12 passed
ruff/mypy          clean
clean worktree     1380 passed, 12 skipped
clean smoke        106 passed
bundle             fresh
```

## 3. Остаток

- B3: полноценные tiles/progressive и LOD при drag всё ещё не сделаны; только снижены лимиты и min_span.
- Delivery: origin/main/push/CI не обновлены.
- Hatches/table styles/proxy text, FTS legacy etc.
- Fidelity/corpus harness не начат — отдельная цель после code-quality.

## 4. Переоценка

| Критерий | Цикл 4 | Цикл 5 |
|---|---:|---:|
| Чистота кода | 5.6 | **5.7** |
| Строгость контрактов | 6.4 | **6.6** |
| Архитектура | 6.2 | **6.3** |
| Алгоритмы | 6.5 | **6.7** |
| Полнота | 6.6 | **6.7** |
| Тесты | 6.7 | **6.8** |
| CI | 5.0 | **5.0** |
| Delivery | 2.5 | **2.5** |

До 8/10 по всем критериям не достигнуто.

## 5. Следующий цикл

1. Tiles/progressive/LOD или table/hatch fidelity.
2. FTS/text index end-to-end consistency.
3. CI smoke/corpus gates.
4. Delivery.
5. Отдельная corpus-fidelity цель (по плану из предыдущего аудита).
