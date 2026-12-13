"""Exported log archives redact absolute Windows paths."""

from __future__ import annotations

from dds_web.routers.logs import _redact_log_text


def test_redacts_windows_and_unc_paths() -> None:
    text = r'file="D:\doc\TDM\a.pdf" share="\\server\share\b.pdf"'
    redacted = _redact_log_text(text)
    assert "D:\\doc" not in redacted
    assert "\\\\server" not in redacted
    assert redacted.count("<path>") == 2
