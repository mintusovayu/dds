"""Acceptance/DR: воспроизводимый drill."""

from __future__ import annotations

import json

from tools.dr_drill import main


def test_dr_drill_end_to_end(tmp_path, capsys) -> None:
    workdir = tmp_path / "dr"
    assert main(["--workdir", str(workdir)]) == 0
    output = capsys.readouterr().out
    result = json.loads(output)
    assert result["ok"] is True
    assert result["documents"] == 1
    assert result["quick_check"] == "ok"
    assert result["auth_preserved"] is True
    assert result["removed_sidecars"]
