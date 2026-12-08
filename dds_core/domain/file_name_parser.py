"""
Парсинг имени файла для извлечения кодов фильтрации.

Модуль содержит чистую функцию :func:`parse_file_name`, которая
разбирает имя PDF-файла в соответствии с принятым форматом:

    <общий_шифр>-<шифр_объекта>-<номер_дисциплины>-<тип_документа>-<порядковый_номер>-<ревизия>[произвольный текст].pdf

Пример: ``"1800-7350-265-DTL-007-5 - копия.pdf"``.

Из имени извлекаются коды, используемые для фильтрации:
- ``object_code`` — второй сегмент (например, ``"7350"``).
- ``discipline_code`` — третий сегмент (например, ``"265"``).
- ``document_type_code`` — четвёртый сегмент (например, ``"DTL"``).

Псевдонимы и ревизия не сохраняются. Если имя не соответствует
формату (недостаточно сегментов, ревизия не является одиночной
буквой или цифрой и т.п.), функция возвращает объект
:class:`ParsedFileName` с ``is_valid=False`` и пустыми значениями.

Модуль не зависит от базы данных, справочников и других
компонентов системы, что обеспечивает инверсию зависимостей
и лёгкость тестирования.

Принципы:
- Чистая функция без побочных эффектов.
- Не содержит бизнес-логики, кроме разбора строки.
- Полностью типизирована.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ParsedFileName:
    """Результат парсинга имени файла.

    Attributes:
        object_code: Код объекта (второй сегмент имени).
            ``None``, если имя невалидно или код отсутствует.
        discipline_code: Код дисциплины (третий сегмент).
            ``None``, если имя невалидно или код отсутствует.
        document_type_code: Код типа документа (четвёртый сегмент).
            ``None``, если имя невалидно или код отсутствует.
        is_valid: ``True``, если имя файла соответствует ожидаемому
            формату и все три кода были извлечены. ``False`` в
            противном случае.
    """

    object_code: str | None = None
    discipline_code: str | None = None
    document_type_code: str | None = None
    is_valid: bool = False


# Регулярное выражение для разбора имени файла.
# Формат: <seg1>-<seg2>-<seg3>-<seg4>-<seg5>-<rev>[suffix]
# где seg1..seg5 не содержат пробелов и дефисов,
# rev — ровно один алфавитно-цифровой символ,
# suffix — любой текст (включая пустоту), который игнорируется.
_FILE_NAME_PATTERN = re.compile(
    r"^([^\s-]+)-([^\s-]+)-([^\s-]+)-([^\s-]+)-([^\s-]+)-([A-Za-z0-9])(.*)$"
)


def parse_file_name(file_path: str) -> ParsedFileName:
    """Разбирает имя файла и извлекает коды для фильтрации.

    Операции:

    +---+-----------------------------------------------------+
    | № | Описание                                            |
    +===+=====================================================+
    | 1 | Получение базового имени файла из полного пути      |
    |   | (``file_path``) через ``Path(file_path).name``.     |
    +---+-----------------------------------------------------+
    | 2 | Удаление расширения (``.pdf`` и т.п.) через          |
    |   | ``Path(basename).stem``.                            |
    +---+-----------------------------------------------------+
    | 3 | Применение регулярного выражения                     |
    |   | :data:`_FILE_NAME_PATTERN` к имени без расширения.  |
    +---+-----------------------------------------------------+
    | 4 | Если шаблон не совпал или какие-либо извлечённые    |
    |   | коды пусты, возвращается ``ParsedFileName`` с        |
    |   | ``is_valid=False``.                                  |
    +---+-----------------------------------------------------+
    | 5 | В случае успеха формируется и возвращается объект    |
    |   | ``ParsedFileName`` с заполненными полями             |
    |   | ``object_code``, ``discipline_code``,                |
    |   | ``document_type_code`` и ``is_valid=True``.          |
    +---+-----------------------------------------------------+

    Args:
        file_path: Полный или относительный путь к файлу.
            Может содержать каталоги.

    Returns:
        Объект :class:`ParsedFileName` с извлечёнными кодами
        и признаком валидности.

    Examples:
        >>> parse_file_name("/data/1800-7350-265-DTL-007-5 - копия.pdf")
        ParsedFileName(object_code='7350', discipline_code='265',
                       document_type_code='DTL', is_valid=True)

        >>> parse_file_name("bad_name.pdf")
        ParsedFileName(object_code=None, discipline_code=None,
                       document_type_code=None, is_valid=False)
    """
    # 1. Базовое имя файла. Windows-пути могут содержать ``\``,
    # который на POSIX не является разделителем для pathlib.
    basename = Path(str(file_path).replace("\\", "/")).name
    # 2. Имя без расширения
    stem = Path(basename).stem

    # 3. Сопоставление с шаблоном
    match = _FILE_NAME_PATTERN.match(stem)
    if not match:
        return ParsedFileName()

    # Группы: 1=общий шифр, 2=объект, 3=дисциплина, 4=тип, 5=номер, 6=ревизия
    object_code = match.group(2)
    discipline_code = match.group(3)
    document_type_code = match.group(4)

    # Дополнительная проверка: коды не должны быть пустыми (хотя шаблон
    # гарантирует непустоту, но оставлено для ясности).
    if not object_code or not discipline_code or not document_type_code:
        return ParsedFileName()

    return ParsedFileName(
        object_code=object_code,
        discipline_code=discipline_code,
        document_type_code=document_type_code,
        is_valid=True,
    )


@dataclass(frozen=True)
class ParsedDocumentName:
    """Расширенный разбор имени для семейств, AS/FD и TQR."""

    file_name: str
    standard_name: str = ""
    family_key: str | None = None
    role: str = "unknown"
    object_code: str | None = None
    discipline_code: str | None = None
    document_type_code: str | None = None
    sequence_code: str | None = None
    official_revision: str | None = None
    construction_kind: str | None = None
    construction_number: str | None = None
    construction_revision: str | None = None
    is_compound: bool = False
    is_valid: bool = False


_DOCUMENT_NAME_RE = re.compile(
    r"^(?P<project>[A-Za-z0-9]+)-(?P<object>[A-Za-z0-9]{4})-"
    r"(?P<discipline>\d{3})-(?P<type>[A-Za-z]{2,6})-"
    r"(?P<sequence>\d{3})-(?P<revision>[A-Za-z0-9]+)(?P<tail>.*)$"
)
_CONSTRUCTION_RE = re.compile(
    r"^(?P<base>[A-Za-z0-9]+-[A-Za-z0-9]{4}-\d{3}-[A-Za-z]{2,6}-\d{3})-"
    r"(?P<official_revision>\d+)-(?P<kind>AS|FD)"
    r"(?P<number>\d{3})-(?P<sheet_revision>[A-Za-z0-9]+)(?P<tail>.*)$",
    re.IGNORECASE,
)
_CONSTRUCTION_SIMPLE_RE = re.compile(
    r"^(?P<family>[A-Za-z0-9]+-[A-Za-z0-9]{4}-\d{3}-[A-Za-z]{2,6}-\d{3})"
    r"(?:-(?P<official_revision>\d+))?[-_](?P<kind>AS|FD)"
    r"(?P<number>\d{3})?[-_ ](?P<sheet_revision>[A-Za-z0-9]+)(?P<tail>.*)$",
    re.IGNORECASE,
)
_A9PK_RE = re.compile(
    r"^(?P<family>A9PK[A-Za-z0-9]*(?:-[A-Za-z0-9]+)+)-"
    r"(?P<revision>[A-Za-z0-9]+)(?P<tail>.*)$",
    re.IGNORECASE,
)
_SGC_RE = re.compile(
    r"^(?P<family>\d{4}-[A-Za-z]{2,6}-[A-Za-z0-9]+-\d{2})-"
    r"(?P<revision>[A-Za-z0-9]+)(?P<tail>.*)$",
    re.IGNORECASE,
)
_SGC_NO_REVISION_RE = re.compile(
    r"^(?P<family>\d{4}-[A-Za-z]{2,6}-[A-Za-z0-9]+-\d{2})(?P<tail>.*)$",
    re.IGNORECASE,
)
_TQR_RE = re.compile(
    r"^(?P<project>[A-Za-z0-9]+)-(?P<object>[A-Za-z0-9]{4})-"
    r"(?P<discipline>\d{3})-TQR-(?P<sequence>\d{3})-"
    r"(?P<revision>[A-Za-z0-9]+)$",
    re.IGNORECASE,
)


def _standard_name(stem: str, match: object) -> str:
    """Отрезает нестандартный хвост, сохраняя стандартный код."""
    groups: dict[str, object] = getattr(match, "groupdict", lambda: {})()
    tail = str(groups.get("tail") or "")
    if tail and stem.endswith(tail):
        return stem[: -len(tail)]
    return stem


def parse_document_name(file_path: str) -> ParsedDocumentName:
    """Разбирает имя на семейство, роль и строительную/запросную часть.

    Поддерживаются:

    - ``1800-object-discipline-type-sequence-revision``;
    - ``1800-object-discipline-type-sequence-revision-ASnnn-rev``;
    - ``1800-object-discipline-type-sequence-revision-FDnnn-rev``;
    - ``1800-object-discipline-TQR-sequence-revision``.

    TQR проверяется до обычного типа, а ``PAS`` не считается AS.
    """
    normalized_path = str(file_path).replace("\\", "/")
    file_name = Path(normalized_path).name
    stem = Path(file_name).stem

    tqr_match = _TQR_RE.match(stem)
    if tqr_match:
        family_key = (
            f"{tqr_match.group('project')}-{tqr_match.group('object')}-"
            f"{tqr_match.group('discipline')}-TQR-{tqr_match.group('sequence')}"
        )
        return ParsedDocumentName(
            file_name=stem,
            standard_name=stem,
            family_key=family_key,
            role="tqr",
            object_code=tqr_match.group("object"),
            discipline_code=tqr_match.group("discipline"),
            document_type_code="TQR",
            sequence_code=tqr_match.group("sequence"),
            official_revision=tqr_match.group("revision"),
            is_valid=True,
        )

    construction_match = _CONSTRUCTION_RE.match(stem)
    if construction_match:
        base = construction_match.group("base")
        return ParsedDocumentName(
            file_name=stem,
            standard_name=_standard_name(stem, construction_match),
            family_key=base,
            role=construction_match.group("kind").lower(),
            object_code=base.split("-")[1],
            discipline_code=base.split("-")[2],
            document_type_code=base.split("-")[3],
            sequence_code=base.split("-")[4],
            official_revision=construction_match.group("official_revision"),
            construction_kind=construction_match.group("kind").upper(),
            construction_number=construction_match.group("number"),
            construction_revision=construction_match.group("sheet_revision"),
            is_valid=True,
        )

    construction_simple = _CONSTRUCTION_SIMPLE_RE.match(stem)
    if construction_simple:
        base = construction_simple.group("family")
        return ParsedDocumentName(
            file_name=stem,
            standard_name=_standard_name(stem, construction_simple),
            family_key=base,
            role=construction_simple.group("kind").lower(),
            object_code=base.split("-")[1],
            discipline_code=base.split("-")[2],
            document_type_code=base.split("-")[3],
            sequence_code=base.split("-")[4],
            official_revision=construction_simple.group("official_revision"),
            construction_kind=construction_simple.group("kind").upper(),
            construction_number=construction_simple.group("number"),
            construction_revision=construction_simple.group("sheet_revision"),
            is_valid=True,
        )

    a9pk_match = _A9PK_RE.match(stem)
    if a9pk_match:
        return ParsedDocumentName(
            file_name=stem,
            standard_name=_standard_name(stem, a9pk_match),
            family_key=a9pk_match.group("family"),
            role="official",
            official_revision=a9pk_match.group("revision"),
            is_valid=True,
        )

    sgc_match = _SGC_RE.match(stem)
    if sgc_match:
        return ParsedDocumentName(
            file_name=stem,
            standard_name=_standard_name(stem, sgc_match),
            family_key=sgc_match.group("family"),
            role="official",
            official_revision=sgc_match.group("revision"),
            is_valid=True,
        )
    sgc_no_revision = _SGC_NO_REVISION_RE.match(stem)
    if sgc_no_revision:
        return ParsedDocumentName(
            file_name=stem,
            standard_name=_standard_name(stem, sgc_no_revision),
            family_key=sgc_no_revision.group("family"),
            role="official",
            is_valid=True,
        )

    document_match = _DOCUMENT_NAME_RE.match(stem)
    if document_match:
        family_key = (
            f"{document_match.group('project')}-{document_match.group('object')}-"
            f"{document_match.group('discipline')}-{document_match.group('type')}-"
            f"{document_match.group('sequence')}"
        )
        tail = document_match.group("tail")
        return ParsedDocumentName(
            file_name=stem,
            standard_name=_standard_name(stem, document_match),
            family_key=family_key,
            role="official",
            object_code=document_match.group("object"),
            discipline_code=document_match.group("discipline"),
            document_type_code=document_match.group("type"),
            sequence_code=document_match.group("sequence"),
            official_revision=document_match.group("revision"),
            is_compound=bool(tail and tail.startswith("-")),
            is_valid=True,
        )

    return ParsedDocumentName(file_name=stem, standard_name=stem)
