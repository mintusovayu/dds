# Behavior contracts

Один YAML на аспект.  Схема:

```yaml
aspect: <aspect id from architecture/aspects.yaml>
version: 1

commands:
  - id:
    entrypoint:
    preconditions: []
    lock: optional-lock-id
    effects: []
    failure_modes: [{code: 409, when: "..."}]
    tests: [tests/...]

state_machines:
  - id:
    initial:
    states: []
    transitions:
      - {id: T1, from: idle, to: running, event: start, tests: [tests/...]}

invariants:
  - id:
    statement:
    enforcement:
    tests: [tests/...]

locks:
  - id:
    scope:
    order: 10
    stale_after: 6h
    release: finally
    tests: [tests/...]

events:
  - id:
    producer:
    consumers: []
    ordering:
    tests: [tests/...]

conditions:
  - id:
    table:
      - {role: admin, token: valid, maintenance: idle, action: backup, result: allow}
```

Правила:

- `aspect` обязателен и должен существовать в `architecture/aspects.yaml`;
- у каждого transition/command/invariant/lock/event/condition есть test;
- состояния transition должны быть объявлены;
- `event` — имя события, не `on` (YAML 1.1 превращает `on` в boolean);
- condition table должна содержать `result` в каждой строке;
- `required.yaml` перечисляет аспекты, для которых контракт обязателен.
