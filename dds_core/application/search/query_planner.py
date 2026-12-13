"""Turn QueryAnalysis into a backend-neutral SearchPlan."""

from __future__ import annotations

import re

from ...domain.query import QueryAnalysis, SearchPlan


class QueryPlanner:
    """Build a SearchPlan without knowing the search backend."""

    def plan(self, analysis: QueryAnalysis) -> SearchPlan:
        match_text = _without_extracted_filters(analysis)
        return SearchPlan(
            match_query=match_text
            + (" OR " + " OR ".join(analysis.expansions) if analysis.expansions else ""),
            highlight_terms=analysis.highlight_terms,
            identifiers=analysis.identifiers,
            filters=analysis.filters,
            debug={
                "intent": analysis.intent,
                "canonical": analysis.canonical,
                "expansions": ",".join(analysis.expansions),
                "fixes": ",".join(f"{fix.original}->{fix.replacement}" for fix in analysis.fixes),
                "phrases": ",".join(analysis.phrases),
                "confidence": str(analysis.confidence),
                "fix_reasons": ",".join(fix.reason for fix in analysis.fixes),
            },
        )


__all__ = ["QueryPlanner"]


def _without_extracted_filters(analysis: QueryAnalysis) -> str:
    """Keep filter words out of the full-text part of the plan."""
    text = analysis.lexical
    if "object" in analysis.filters:
        text = re.sub(r"\bобъект[а-я]*\s*\d{4}\b", " ", text, flags=re.IGNORECASE)
    if analysis.filters.get("latest") == "true":
        text = re.sub(r"\b(последн\w*|актуальн\w*|latest)\b", " ", text, flags=re.IGNORECASE)
    return " ".join(text.split())
