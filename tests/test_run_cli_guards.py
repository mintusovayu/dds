"""CLI guards for unsupported multi-worker web mode."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import run as run_module


def test_workers_greater_than_one_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(
        "sys.argv",
        ["run.py", "--workers", "2", "--config", "config.json"],
    )
    monkeypatch.setattr(
        run_module,
        "load_and_validate_config",
        lambda *_args, **_kwargs: SimpleNamespace(
            ok=True,
            resolved={"dds": {}},
            warnings=[],
        ),
    )
    with pytest.raises(SystemExit) as exc:
        run_module.main()
    assert exc.value.code == 2
