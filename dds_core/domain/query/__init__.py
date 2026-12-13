"""Query-understanding domain contracts."""

from .canonical import canonicalize, lexicalize
from .identifiers import find_identifiers, is_protected
from .models import QueryAnalysis, QueryFix, QueryIdentifier, SearchPlan
from .protocols import ILemmatizer, ISynonymProvider

__all__ = [
    "ILemmatizer",
    "ISynonymProvider",
    "QueryAnalysis",
    "QueryFix",
    "QueryIdentifier",
    "SearchPlan",
    "canonicalize",
    "find_identifiers",
    "is_protected",
    "lexicalize",
]
