"""L5: text recall against paired PDF renderings (real corpus only)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import unicodedata
from pathlib import Path

import pytest
from tests.dwg.helpers import probe_path

ROOT = Path(__file__).resolve().parents[2]
PROBE = probe_path()
CORPUS = Path(os.environ.get("DDS_DWG_CORPUS", ROOT / ".dwg-samples"))
PDF_DIR = Path(os.environ.get("DDS_DWG_PDF_DIR", CORPUS / "pdf"))
TOKEN = re.compile(r"[A-Za-zА-Яа-яЁё0-9]{3,}")


def _tokens(text: str) -> set[str]:
    return set(TOKEN.findall(unicodedata.normalize("NFKC", text).lower()))


@pytest.mark.skipif(not PROBE.is_file() or not PDF_DIR.is_dir(), reason="DWG probe/PDF corpus not available")
def test_paired_pdf_text_recall() -> None:
    pymupdf = pytest.importorskip("pymupdf")
    pairs = [
        (path, PDF_DIR / (path.name[: -len("_NATIVE.dwg")] + ".pdf"))
        for path in sorted(CORPUS.glob("*_NATIVE.dwg"))
    ]
    pairs = [(dwg, pdf) for dwg, pdf in pairs if pdf.is_file()]
    assert pairs, "no DWG/PDF pairs"
    recalls = []
    for dwg, pdf in pairs:
        result = subprocess.run(
            [str(PROBE), str(dwg)],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        doc = json.loads(result.stdout)
        dwg_tokens: set[str] = set()
        for entity in doc["entities"]:
            dwg_tokens |= _tokens(entity["text"])
        pdf_doc = pymupdf.open(pdf)
        try:
            pdf_tokens: set[str] = set()
            for page in pdf_doc:
                pdf_tokens |= _tokens(page.get_text())
        finally:
            pdf_doc.close()
        assert pdf_tokens, f"no PDF text: {pdf.name}"
        recall = len(pdf_tokens & dwg_tokens) / len(pdf_tokens)
        recalls.append(recall)
    # PoC gate: mean recall >=85%, no pair below 70%.
    # The 60% hard No-Go threshold is recorded in TEST-PLAN.md.
    assert sum(recalls) / len(recalls) >= 0.85, [round(value, 3) for value in recalls]
    assert min(recalls) >= 0.70, [round(value, 3) for value in recalls]
