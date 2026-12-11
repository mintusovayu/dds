"""Схемы документов и предпросмотра."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocumentResponse(BaseModel):
    """Ответ на запрос информации о документе."""

    doc_id: str
    file_path: str
    file_hash: str
    file_size: int
    page_count: int
    indexed_at: str
    last_modified: str


class CardEditable(BaseModel):
    """Одна редактируемая/нативная копия документа."""

    id: int | None = None
    doc_id: str | None = None
    file_path: str | None = None
    file_name: str | None = None
    extension: str | None = None
    role: str | None = None
    variant: str | None = None
    is_primary: bool = False
    file_size: int | None = None
    match_kind: str | None = None
    confidence: float | None = None
    updated_at: str | None = None


class CardDocument(BaseModel):
    native_file_path: str | None = None
    native_file_name: str | None = None
    native_extension: str | None = None
    editable_files: list[CardEditable] = Field(default_factory=list)
    doc_id: str
    file_path: str
    file_hash: str
    file_size: int
    page_count: int
    indexed_at: str


class CardDwg(BaseModel):
    """Optional DWG capability descriptor for the document card."""

    available: bool = False
    native_file_name: str | None = None
    native_file_path: str | None = None


class CardSheet(BaseModel):
    native_file_path: str | None = None
    native_file_name: str | None = None
    native_extension: str | None = None
    editable_files: list[CardEditable] = Field(default_factory=list)
    doc_id: str
    role: str | None = None
    revision: str | None = None
    file_path: str | None = None
    file_hash: str | None = None
    file_size: int | None = None
    page_count: int | None = None


class CardTqrLink(BaseModel):
    native_file_path: str | None = None
    native_file_name: str | None = None
    native_extension: str | None = None
    doc_id: str | None = None
    family_key: str | None = None
    raw_code: str | None = None
    source: str | None = None
    confidence: float | None = None
    review_status: str | None = None
    file_path: str | None = None
    tqr_code: str | None = None


class CardFamily(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    family_key: str | None = None
    official_revisions: list[CardSheet] = Field(default_factory=list)
    as_: list[CardSheet] = Field(default_factory=list, alias="as")
    fd: list[CardSheet] = Field(default_factory=list)
    tqr: list[CardTqrLink] = Field(default_factory=list)


class CardBase(BaseModel):
    native_file_path: str | None = None
    native_file_name: str | None = None
    native_extension: str | None = None
    family_key: str | None = None
    doc_id: str | None = None
    file_path: str | None = None


class CardRelated(BaseModel):
    base: CardBase | None = None
    affected_documents: list[CardTqrLink] = Field(default_factory=list)
    unresolved: list[CardTqrLink] = Field(default_factory=list)


class CardDiagnostics(BaseModel):
    status: str = "built"
    indexing: bool = False


class CardResolution(BaseModel):
    customer_resolution: str = ""
    as_resolution: str = ""
    source: str = "none"
    extracted_at: str = ""
    confidence: float = 0.0
    pages: list[int] = Field(default_factory=list)


class CardSetCounts(BaseModel):
    """Счётчики комплекта документации."""

    positions: int = 0
    documents: int = 0
    listed_in_gen: int = 0
    missing: int = 0


class CardSetItem(BaseModel):
    """Позиция комплекта: семейство документа и его ревизии."""

    family_key: str
    type_code: str = ""
    sequence_code: str = ""
    revisions: list[CardSheet] = Field(default_factory=list)
    missing: bool = False
    source: str = "actual"
    current: bool = False


class CardSet(BaseModel):
    """Комплект документации, собранный по префиксу и GEN."""

    set_key: str
    active_doc_id: str | None = None
    gen_doc_id: str | None = None
    gen_revision: str | None = None
    counts: CardSetCounts = Field(default_factory=CardSetCounts)
    items: list[CardSetItem] = Field(default_factory=list)
    related_tags: list[str] = Field(default_factory=list)


class DocumentCardResponse(BaseModel):
    document: CardDocument
    role: str
    family: CardFamily
    related: CardRelated
    diagnostics: CardDiagnostics
    resolutions: CardResolution | None = None
    document_set: CardSet | None = None
    dwg: CardDwg | None = None


class PageTextResponse(BaseModel):
    """Ответ на запрос текста страницы."""

    doc_id: str
    page_number: int
    text: str


class PageTextBatchRequest(BaseModel):
    """Запрос на пакетную загрузку текста страницы.

    Используется UI при пустом поисковом запросе (режим «показать
    все»): вместо N отдельных GET-запросов к
    ``/api/documents/{id}/pages/{n}`` клиент отправляет один
    POST с массивом ``doc_ids``.

    Ограничение ``max_length=20`` выбрано с учётом размера пула
    ``api_executor`` (4 воркера) и типичного количества документов
    на страницу пагинации (16). Пакеты больше 20 дают лишь
    незначительный выигрыш по сравнению с риском исчерпания пула
    при массовых таймаутах.

    Attributes:
        doc_ids: Список идентификаторов документов (1–20).
        page_number: Номер страницы (0-based). По умолчанию 0.
    """

    doc_ids: list[str] = Field(
        min_length=1,
        max_length=20,
        description="Список идентификаторов документов (1–20).",
    )
    page_number: int = Field(
        default=0,
        ge=0,
        description="Номер страницы (0-based).",
    )


class PageTextBatchResponse(BaseModel):
    """Ответ на пакетную загрузку текста страницы.

    Документы и страницы, для которых текст получен, попадают в
    ``pages``. Отсутствующие документы и страницы вне диапазона
    попадают в ``errors`` — клиент может отобразить «текст
    недоступен» с указанием причины.

    Attributes:
        pages: Словарь ``doc_id → текст``. Отсутствующие документы
            не включаются.
        errors: Словарь ``doc_id → сообщение об ошибке``. Пустой,
            если все документы обработаны успешно.
    """

    pages: dict[str, str] = Field(
        default_factory=dict,
        description="doc_id → текст. Отсутствующие doc_id не включены.",
    )
    errors: dict[str, str] = Field(
        default_factory=dict,
        description="doc_id → сообщение об ошибке.",
    )


class HighlightsRequest(BaseModel):
    """Запрос на получение подсветки для страницы документа.

    Attributes:
        terms: Список терминов для поиска. Каждый термин может быть
            одним словом или фразой. Регистр и раскладка не важны —
            нормализация выполняется на сервере.
        apply_transform: Управление трансформацией координат для
            страниц с аномальной системой координат. Три режима:

            - ``None`` (по умолчанию) — авто-диагностика;
            - ``True`` — применить трансформацию принудительно;
            - ``False`` — не применять трансформацию.
    """

    terms: list[str] = Field(
        default_factory=list,
        max_length=200,
        description="Термины для поиска (до 200 терминов)",
    )
    apply_transform: bool | None = Field(
        default=None,
        description=(
            "Управление трансформацией координат: "
            "null — авто-диагностика, "
            "true — применить, "
            "false — не применять."
        ),
    )

    @field_validator("terms")
    @classmethod
    def _validate_term_shape(cls, value: list[str]) -> list[str]:
        """Проверяет длину и количество слов в каждом термине.

        Защита от abuse: термины длиной более 500 символов или
        содержащие более 20 слов отклоняются с ``422``.

        Args:
            value: Список терминов.

        Returns:
            Тот же список, если все термины валидны.

        Raises:
            ValueError: Если какой-либо термин слишком длинный
                или содержит слишком много слов.
        """
        for term in value:
            if len(term) > 500:
                raise ValueError(f"Термин длиной {len(term)} символов превышает лимит 500.")
            if len(term.split()) > 20:
                raise ValueError("Термин содержит более 20 слов.")
        return value


class HighlightBox(BaseModel):
    """Один прямоугольник подсветки в нормализованных координатах.

    Attributes:
        x: Левая граница (доля от ширины страницы, ``0..1``).
        y: Верхняя граница (доля от высоты страницы, ``0..1``).
        w: Ширина (доля от ширины страницы, ``0..1``).
        h: Высота (доля от высоты страницы, ``0..1``).
        term: Термин, породивший подсветку. Используется для
            всплывающей подсказки (``title``) на элементе подсветки.
    """

    x: float
    y: float
    w: float
    h: float
    term: str


class HighlightsResponse(BaseModel):
    """Ответ на запрос подсветки для страницы.

    Attributes:
        highlights: Список прямоугольников подсветки. Порядок не
            определён — клиент не должен полагаться на конкретный
            порядок.
        applied_transform: Фактически применённая трансформация
            координат. ``True``, если координаты bbox были
            преобразованы из аномальной системы в top-left.
        transform_confidence: Уровень уверенности диагностики:

            - ``"high"`` — сработали оба признака аномалии.
            - ``"medium"`` — сработал ровно один признак.
            - ``"none"`` — аномалия не обнаружена, диагностика
              не выполнялась или отключена.
            - ``"manual"`` — флаг задан явно через
              ``apply_transform`` запроса.
            - ``"rotation"`` — координаты пересчитаны для
              повёрнутой страницы (90/180/270).
    """

    highlights: list[HighlightBox]
    applied_transform: bool = Field(
        default=False,
        description="Была ли применена трансформация координат.",
    )
    transform_confidence: str = Field(
        default="none",
        description=(
            "Уровень уверенности диагностики: 'high' | 'medium' | 'none' | 'manual' | 'rotation'."
        ),
    )


class EditableFileResponseItem(BaseModel):
    id: int | None = None
    doc_id: str | None = None
    file_path: str | None = None
    file_name: str | None = None
    extension: str | None = None
    role: str | None = None
    variant: str | None = None
    is_primary: bool = False
    file_size: int | None = None
    match_kind: str | None = None
    confidence: float | None = None
    updated_at: str | None = None


class EditableFilesResponse(BaseModel):
    files: list[EditableFileResponseItem] = Field(default_factory=list)


NativeFileResponseItem = EditableFileResponseItem
NativeFilesResponse = EditableFilesResponse


class ArchiveEntryResponse(BaseModel):
    path: str
    size: int = 0
    kind: str = "file"


class EditableArchiveTreeResponse(BaseModel):
    available: bool
    count: int = 0
    entries: list[ArchiveEntryResponse] = Field(default_factory=list)


class EditableSheetResponse(BaseModel):
    name: str
    html: str


class OfficePdfPageResponse(BaseModel):
    page: int
    url: str


class EditablePreviewResponse(BaseModel):
    kind: str
    provider: str
    html: str = ""
    sheets: list[EditableSheetResponse] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    page_count: int = 0
    pages: list[OfficePdfPageResponse] = Field(default_factory=list)
    pdf_url: str | None = None


NativePreviewResponse = EditablePreviewResponse
