# Visual design audit — supervisor interface

## Aspect

`visual_design` — единый design system, типографика, spacing, цветовые
семантики, компонентная унификация, лаконичность и визуальная иерархия.

Аспект — support/meta для `web_ui_shell`, `ui_experience`,
`ui_optimization`: он не владеет runtime, а задаёт критерии качества.

## Findings

| ID | Finding | Severity |
|---|---|---|
| VD-01 | Два конкурирующих progress bar на startup: «Ход запуска» и «Текущая операция» показывали один и тот же процент | P1 |
| VD-02 | Supervisor sidebar 236 px против 170 px в основном приложении; другой ритм | P2 |
| VD-03 | Микротипографика 9–10 px (`boot-operation__kicker`, `boot-card__eyebrow`) ниже читаемого минимума | P2 |
| VD-04 | Spacing использует 2/5/7/9 px вне token scale | P2 |
| VD-05 | Статус дублируется в sidebar, phase badge, hero, status bar и operation card | P2 |
| VD-06 | На failed состоянии progress выглядел как «100% (оценка)»; теперь явная ошибка и красный bar | fixed |
| VD-07 | «Нет активной операции» при startup вводило в заблуждение; startup operation card скрыт, статус — в Live | fixed |
| VD-08 | Семь тем используют tokens; контраст и семантика статусов в целом едины | good |

## Renders

Startup — один primary progress, стадия, ETA и freshness:

![startup](<renders/supervisor-startup.png>)

Backup — отдельная operation card с stage/progress/ETA:

![backup](<renders/supervisor-backup.png>)

Error — явное состояние, красный progress, причина без утечки путей:

![failed](<renders/supervisor-failed.png>)

## Recommendations

1. Оставить один primary progress на экран: startup progress в Live;
   operation card показывать только при активной admin-операции.
2. Свести статус к трём уровням: sidebar state (навигация), hero
   (общий статус), status bar (технический). Убрать дублирующую
   карточку «Состояние» из sidebar, если hero уже объясняет статус.
3. Ввести `--supervisor-sidebar-width` и выровнять с `--sidebar-width`
   либо документировать отличие.
4. Заменить 9/10 px на `--font-size-2xs` (11 px); убрать произвольные
   spacing 2/5/7/9 px.
5. Сохранить семантику: running — accent, success — green,
   warning — amber, error — red; не использовать accent для error.
6. Проверять `no-duplicate-primary-progress` в smoke: на startup
   `#operation-card` hidden, на action — visible.

## Verdict

**AMBER**: визуальный язык в целом един, но дублирование прогресса
и микротипографика/спейсинг нарушают лаконичность и однородность.
Критические состояния (failed) теперь читаются явно.
