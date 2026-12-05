"""Проверка multi-worker guard."""

from __future__ import annotations

import pytest
from dds_web.workers import (
    MultiWorkerUnsupportedError,
    ensure_single_worker,
    requested_worker_count,
)


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, 1),
        ({"WEB_CONCURRENCY": "2"}, 2),
        ({"UVICORN_WORKERS": "3"}, 3),
        ({"GUNICORN_CMD_ARGS": "--workers 4"}, 4),
        ({"GUNICORN_CMD_ARGS": "--workers=5"}, 5),
        ({"WEB_CONCURRENCY": "bad"}, 1),
    ],
)
def test_requested_worker_count(env, expected) -> None:
    assert requested_worker_count(env) == expected


def test_single_worker_allowed() -> None:
    ensure_single_worker({})


def test_multi_worker_rejected() -> None:
    with pytest.raises(MultiWorkerUnsupportedError, match="multi-worker"):
        ensure_single_worker({"WEB_CONCURRENCY": "2"})


def test_multi_worker_can_be_explicitly_allowed() -> None:
    ensure_single_worker({"WEB_CONCURRENCY": "2", "DDS_ALLOW_MULTI_WORKER": "1"})
