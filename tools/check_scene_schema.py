"""Check that the committed scene schema and generated constants are fresh."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    return subprocess.run(
        [sys.executable, str(ROOT / "tools" / "generate_scene_contract.py"), "--check"],
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
