"""Boundary contract for the query-understanding aspect."""

from __future__ import annotations

import ast
from pathlib import Path

from dds_core.domain.query_tokenizer import PhraseToken, WordToken, tokenize_search_query
from tools.check_aspects import load_catalog, owner_map


def test_tokenizer_is_owned_by_query_understanding() -> None:
    owners = owner_map(load_catalog(), Path.cwd())
    assert owners["dds_core/domain/query_tokenizer.py"] == "query_understanding"


def test_identifier_stays_one_token_and_keeps_spelling() -> None:
    assert tokenize_search_query("EC-423-1") == [WordToken(text="EC-423-1")]
    assert tokenize_search_query('"EC-423-1"') == [PhraseToken(text="EC-423-1")]


def test_query_domain_has_no_backend_imports() -> None:
    source = Path("dds_core/domain/query_tokenizer.py").read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    forbidden = ("sqlite3", "fastapi", "dds_web", "dds_core.infrastructure")
    assert not any(
        name == banned or name.startswith(f"{banned}.") for name in imported for banned in forbidden
    )
