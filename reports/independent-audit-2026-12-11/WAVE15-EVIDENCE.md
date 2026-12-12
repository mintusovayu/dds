# Wave 15 evidence — remaining P1/P2

## Changes

- Relation rebuild flushes bounded 500-statement batches instead of
  buffering the whole corpus in one list.
- SQLite mmap budget reduced from 256 MiB to 64 MiB.
- Timeout test documents that the awaited coroutine is cancelled;
  synchronous executor work remains non-preemptible by Python threads.
- Tests: `tests/test_document_relation_batch.py`,
  `tests/test_timeout_cancels_awaitable.py`.
- Behavior contracts updated for bounded batch/mmap and timeout
  cancellation.

## Verification

```text
pytest tests: 1862 passed, 4 skipped, 8 warnings
ruff: PASS
mypy: PASS
aspects: 25/25
behavior: 25/25
```
