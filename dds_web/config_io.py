"""Чтение/атомарная запись config.json."""

from __future__ import annotations

import json
import os
import tempfile


def read_config_file(config_path: str) -> dict:
    try:
        with open(config_path, encoding="utf-8") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def write_config_file(config_path: str, config_data: dict) -> None:
    config_dir = os.path.dirname(os.path.abspath(config_path))
    os.makedirs(config_dir, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        dir=config_dir,
        suffix=".tmp",
        delete=False,
        encoding="utf-8",
    ) as tmp:
        json.dump(config_data, tmp, ensure_ascii=False, indent=4)
        tmp_path = tmp.name
    os.replace(tmp_path, config_path)
