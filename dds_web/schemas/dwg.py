"""Response models for DWG viewer metadata endpoints."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, RootModel


class PlotStyleResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    available: bool
    styles: list[str] = Field(default_factory=list)


class DwgMetricsResponse(RootModel[dict[str, object]]):
    """Scene service metric counters (implementation-specific keys)."""


class DwgPayloadResponse(RootModel[dict[str, object]]):
    """Extractor-specific DWG scene/bootstrap/meta payload."""
