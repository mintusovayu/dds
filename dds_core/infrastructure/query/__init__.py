"""Infrastructure adapters for query understanding."""

from .dictionary import StaticSynonymProvider
from .lemmatizer import PymorphyLemmatizer

__all__ = ["PymorphyLemmatizer", "StaticSynonymProvider"]
