"""Opaque keyset cursor for document-level search pagination."""

from __future__ import annotations

import base64
import json
import math
from typing import Any


def encode_cursor(rank: float, doc_id: str) -> str:
    """Кодирует последнюю позицию ``(rank, doc_id)`` в URL-safe token."""
    payload = json.dumps(
        {"rank": float(rank), "doc_id": str(doc_id)},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_cursor(token: str | None) -> tuple[float, str] | None:
    """Декодирует cursor; ``None``/невалидный token → ``None``."""
    if not token:
        return None
    try:
        padded = token + "=" * ((4 - len(token) % 4) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        data: Any = json.loads(raw.decode("utf-8"))
        rank = float(data["rank"])
        doc_id = str(data["doc_id"])
    except (KeyError, TypeError, ValueError, UnicodeDecodeError):
        return None
    if not math.isfinite(rank) or not doc_id:
        return None
    return rank, doc_id
