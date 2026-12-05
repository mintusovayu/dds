"""Uvicorn import-string target для multi-worker режима."""

from __future__ import annotations

import os

from dds_web.lifespan import create_app_with_lifespan

app = create_app_with_lifespan(os.environ.get("DDS_CONFIG", "config.json"))
