"""API schemas for tag cards."""

from __future__ import annotations

from pydantic import BaseModel, Field


class TagEvidenceResponse(BaseModel):
    kind: str = Field(description="Тип источника")
    field: str = Field(description="Поле/атрибут")
    value: str = Field(description="Значение")
    doc_id: str = Field(default="", description="Идентификатор документа")
    page: int = Field(default=0, description="Номер страницы (0-based)")
    doc_title: str = Field(default="", description="Название документа")
    file_path: str = Field(default="", description="Путь к документу")
    snippet: str = Field(default="", description="Фрагмент текста")
    confidence: float = Field(default=0.5, description="Уверенность источника")


class TagRelationResponse(BaseModel):
    relation_type: str = Field(description="Тип связи")
    target_tag: str = Field(description="Связанный тег")
    doc_id: str = Field(default="", description="Документ-источник")
    page: int = Field(default=0, description="Страница-источник")
    confidence: float = Field(default=0.5, description="Уверенность связи")


class TagCardResponse(BaseModel):
    tag: str = Field(description="Канонический тег")
    alias_of: str = Field(default="", description="Исходный локальный тег, если был alias")
    kind: str = Field(default="unknown", description="Класс сущности")
    wbs: str = Field(default="", description="WBS")
    type_code: str = Field(default="", description="Код типа тега")
    service: str = Field(default="", description="Назначение/сервис")
    instrument_type: str = Field(default="", description="Тип прибора/оборудования")
    equipment: str = Field(default="", description="Оборудование")
    panel: str = Field(default="", description="Панель/контроллер")
    pid: str = Field(default="", description="P&ID")
    location_drawing: str = Field(default="", description="Чертёж расположения")
    datasheet: str = Field(default="", description="Datasheet")
    io_type: str = Field(default="", description="Тип I/O")
    line: str = Field(default="", description="Линия/трубопровод")
    manufacturer: str = Field(default="", description="Производитель")
    model: str = Field(default="", description="Модель")
    building: str = Field(default="", description="Здание/сооружение")
    cable_from: str = Field(default="", description="Кабель: откуда")
    cable_to: str = Field(default="", description="Кабель: куда")
    cable_brand: str = Field(default="", description="Марка кабеля")
    cable_size: str = Field(default="", description="Сечение кабеля")
    cable_length: str = Field(default="", description="Длина кабеля")
    source_doc_id: str = Field(default="", description="Основной документ-источник")
    source_page: int = Field(default=0, description="Основная страница-источник")
    source_title: str = Field(default="", description="Название основного документа")
    source_path: str = Field(default="", description="Путь основного документа")
    confidence: str = Field(default="C", description="A/B/C")
    evidence: list[TagEvidenceResponse] = Field(default_factory=list)
    relations: list[TagRelationResponse] = Field(default_factory=list)


class TagSearchItemResponse(BaseModel):
    tag: str
    kind: str = "unknown"
    wbs: str = ""
    type_code: str = ""
    service: str = ""
    instrument_type: str = ""
    equipment: str = ""
    panel: str = ""
    location_drawing: str = ""
    source_title: str = ""
    confidence: str = "C"


class TagSearchResponse(BaseModel):
    query: str
    total: int
    items: list[TagSearchItemResponse] = Field(default_factory=list)
