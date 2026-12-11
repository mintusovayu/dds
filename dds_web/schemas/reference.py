"""Schemas for filter reference metadata."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ReferenceAliasResponse(BaseModel):
    alias: str
    code: str


class ReferenceCategoryResponse(BaseModel):
    codes: list[str] = Field(default_factory=list)
    aliases_en: list[ReferenceAliasResponse] = Field(default_factory=list)
    aliases_ru: list[ReferenceAliasResponse] = Field(default_factory=list)


class ReferenceMetadataResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    objects: ReferenceCategoryResponse
    disciplines: ReferenceCategoryResponse
    document_types: ReferenceCategoryResponse = Field(alias="documentTypes")
