"""Search use cases (transitional package facade)."""

from .engine import SearchEngine
from .suggestion_service import SearchSuggestionService

__all__ = ["SearchEngine", "SearchSuggestionService"]
