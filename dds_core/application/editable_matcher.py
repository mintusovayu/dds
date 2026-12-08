"""Role-aware PDF ↔ editable-file matcher.

The matcher separates the document identity from role/variant suffixes
(``_NATIVE``, ``_SIG``, ``_REFERENCE``, ``_TRANSLATION2``, ``_EN`` ...).
Only primary/variant native files become native links; signature,
reference, attachment and support bundles are classified separately.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from ..domain.native_formats import NATIVE_EXTENSION_PRIORITY

PRIMARY = "primary_native"
VARIANT = "variant_native"
REFERENCE = "reference_bundle"
ATTACHMENT = "attachment_bundle"
SUPPORT = "support_bundle"
ARCHIVE = "archive"
SIGNATURE = "signature_only"
AMBIGUOUS = "ambiguous"
NO_PDF = "no_pdf"

_ROLE_TOKENS = {
    "sig": SIGNATURE,
    "signature": SIGNATURE,
    "reference": REFERENCE,
    "references": REFERENCE,
    "attachment": ATTACHMENT,
    "attachments": ATTACHMENT,
    "graphics": SUPPORT,
    "comments": SUPPORT,
    "application": SUPPORT,
    "protocols": SUPPORT,
    "supporting": SUPPORT,
    "letters": SUPPORT,
}
_VARIANT_WORDS = {
    "translation": "translation",
    "en": "en",
    "eng": "en",
    "ru": "ru",
    "rus": "ru",
    "env": "en",
}
_NATIVE_TOKENS = {
    "native", "original", "editable", "edit", "source", "archive", "архив",
}
_SIGNATURE_ARCHIVE_RE = re.compile(r"\.(?:pdf\.)?sig\.(?:zip|7z|rar)$", re.I)


@dataclass(frozen=True)
class EditableMatch:
    doc_id: str
    file_path: str
    extension: str
    identity: str
    role: str
    variant: str
    confidence: float
    method: str

    @property
    def match_kind(self) -> str:
        return "exact" if self.confidence >= 0.95 else "similar"


def _parts(path: str) -> tuple[str, str]:
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    stem = name.rsplit(".", 1)[0] if "." in name else name
    # A signature archive may be ``x.pdf.sig.zip``; collapse the inner suffix.
    while True:
        value = re.sub(r"\.(?:pdf|sig)$", "", stem, flags=re.I)
        if value == stem:
            break
        stem = value
    return stem, (("." + name.rsplit(".", 1)[-1].casefold()) if "." in name else "")


def _role_and_variant(stem: str) -> tuple[str, str, bool]:
    words = [part for part in re.split(r"[^a-zа-я0-9]+", stem.casefold()) if part]
    role = PRIMARY
    variant = ""
    native_marker = False
    for index, word in enumerate(words):
        if word in _ROLE_TOKENS:
            mapped = _ROLE_TOKENS[word]
            if mapped in {SIGNATURE, REFERENCE, ATTACHMENT, SUPPORT}:
                return mapped, "", False
        if word in _NATIVE_TOKENS:
            native_marker = True
        if word == "translation":
            variant = "translation"
        elif word in _VARIANT_WORDS:
            variant = _VARIANT_WORDS[word]
        elif re.fullmatch(r"v\d+", word) and index == len(words) - 1:
            variant = word
    return role, variant, native_marker


def _identity(stem: str) -> str:
    lowered = stem.casefold()
    lowered = re.sub(
        r"(?:[ _-]+(?:native|original|editable|source)[ _-]+\d+)$", "", lowered
    )
    tokens = [part for part in re.split(r"[^a-zа-я0-9]+", lowered) if part]
    kept = []
    for token in tokens:
        if token in _ROLE_TOKENS or token in _VARIANT_WORDS or token in _NATIVE_TOKENS:
            continue
        if re.fullmatch(r"v\d+", token):
            continue
        kept.append(token)
    return "".join(kept)


def _parent(path: str) -> str:
    return str(PurePosixPath(path.replace("\\", "/")).parent)


def _variant_compatible(pdf_variant: str, editable_variant: str) -> float:
    if pdf_variant == editable_variant:
        return 1.0
    if pdf_variant == "translation" and editable_variant in {"en", "translation"}:
        return 0.97
    if pdf_variant in {"en", "ru"} and editable_variant in {pdf_variant, "translation"}:
        return 0.95
    if not pdf_variant and editable_variant in {"translation", "en", "ru"}:
        return 0.72
    if pdf_variant and not editable_variant:
        return 0.78
    return 0.55


def match_editable_files(pdf_paths: dict[str, str], native_paths: list[str]) -> list[EditableMatch]:
    """Return classified matches for PDF documents.

    Signature/reference/attachment/support archives are intentionally not
    returned as native links; callers can inspect them separately.
    """
    pdfs: dict[str, list[dict[str, object]]] = {}
    for path, doc_id in pdf_paths.items():
        stem, _ = _parts(path)
        identity = _identity(stem)
        if len(identity) < 8:
            continue
        _, variant, _ = _role_and_variant(stem)
        pdfs.setdefault(identity, []).append(
            {
                "doc_id": doc_id,
                "path": path,
                "parent": _parent(path),
                "variant": variant,
            }
        )
    if not pdfs:
        return []

    best: dict[str, tuple[float, EditableMatch]] = {}
    for path in native_paths:
        stem, extension = _parts(path)
        if extension not in NATIVE_EXTENSION_PRIORITY:
            continue
        role, variant, native_marker = _role_and_variant(stem)
        if role in {SIGNATURE, REFERENCE, ATTACHMENT, SUPPORT}:
            continue
        if extension in {".zip", ".7z", ".rar"}:
            role = ARCHIVE
        identity = _identity(stem)
        if len(identity) < 8:
            continue
        candidates = pdfs.get(identity, [])
        if not candidates:
            continue
        parent = _parent(path)
        scored: list[tuple[float, dict[str, object]]] = []
        for pdf in candidates:
            score = _variant_compatible(str(pdf["variant"]), variant)
            if pdf["parent"] == parent:
                score += 0.02
            if native_marker:
                score += 0.01
            score += NATIVE_EXTENSION_PRIORITY.get(extension, 0) / 1000.0
            scored.append((min(0.99, score), pdf))
        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored:
            continue
        score, pdf = scored[0]
        if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.01:
            continue
        if score < 0.75:
            continue
        doc_id = str(pdf["doc_id"])
        match = EditableMatch(
            doc_id=doc_id,
            file_path=path,
            extension=extension,
            identity=identity,
            role=(
                ARCHIVE
                if role == ARCHIVE
                else (VARIANT if variant and variant != "translation" else PRIMARY)
            ),
            variant=variant,
            confidence=round(score, 3),
            method="role_variant" if variant else "identity",
        )
        current = best.get(doc_id)
        if current is None or (match.confidence, NATIVE_EXTENSION_PRIORITY.get(extension, 0)) > (
            current[1].confidence,
            NATIVE_EXTENSION_PRIORITY.get(current[1].extension, 0),
        ):
            best[doc_id] = (match.confidence, match)
    return sorted((item[1] for item in best.values()), key=lambda item: item.doc_id)


def match_editable_candidates(
    pdf_paths: dict[str, str], native_paths: list[str]
) -> list[EditableMatch]:
    """Return every eligible editable candidate for each PDF.

    Signature/reference/attachment/support bundles are deliberately excluded
    from native links. The caller decides which candidate is primary.
    """
    pdfs: dict[str, list[dict[str, object]]] = {}
    for path, doc_id in pdf_paths.items():
        stem, _ = _parts(path)
        identity = _identity(stem)
        if len(identity) < 8:
            continue
        _, variant, _ = _role_and_variant(stem)
        pdfs.setdefault(identity, []).append(
            {
                "doc_id": doc_id,
                "parent": _parent(path),
                "variant": variant,
            }
        )
    if not pdfs:
        return []

    result: list[EditableMatch] = []
    seen: set[tuple[str, str]] = set()
    for path in native_paths:
        name = path.replace("\\", "/").rsplit("/", 1)[-1]
        if _SIGNATURE_ARCHIVE_RE.search(name):
            continue
        stem, extension = _parts(path)
        if extension not in NATIVE_EXTENSION_PRIORITY:
            continue
        role, variant, native_marker = _role_and_variant(stem)
        if role in {SIGNATURE, REFERENCE, ATTACHMENT, SUPPORT}:
            continue
        if extension in {".zip", ".7z", ".rar"}:
            role = ARCHIVE
        identity = _identity(stem)
        if len(identity) < 8:
            continue
        candidates = pdfs.get(identity, [])
        if not candidates:
            continue
        parent = _parent(path)
        scored: list[tuple[float, dict[str, object]]] = []
        for pdf in candidates:
            score = _variant_compatible(str(pdf["variant"]), variant)
            if pdf["parent"] == parent:
                score += 0.02
            if native_marker:
                score += 0.01
            score += NATIVE_EXTENSION_PRIORITY.get(extension, 0) / 1000.0
            scored.append((min(0.99, score), pdf))
        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored:
            continue
        score, pdf = scored[0]
        if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.01:
            # Ambiguous identity: keep the candidate out rather than guessing.
            continue
        if score < 0.75:
            continue
        doc_id = str(pdf["doc_id"])
        key = (doc_id, path)
        if key in seen:
            continue
        seen.add(key)
        match_role = (
            ARCHIVE
            if role == ARCHIVE
            else (VARIANT if variant and variant != "translation" else PRIMARY)
        )
        result.append(
            EditableMatch(
                doc_id=doc_id,
                file_path=path,
                extension=extension,
                identity=identity,
                role=match_role,
                variant=variant,
                confidence=round(score, 3),
                method="role_variant" if variant else "identity",
            )
        )
    return sorted(result, key=lambda item: (item.doc_id, item.role, item.file_path))
