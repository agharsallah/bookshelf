"""What a document is, where it stands, and what it is made of.

Each enum mirrors a `check (... in (...))` constraint in `supabase/migrations/`; change both in
the same commit.
"""

from enum import StrEnum


class DocumentKind(StrEnum):
    PDF = "pdf"
    EPUB = "epub"
    ARTICLE = "article"


class Genre(StrEnum):
    """What a document is, as opposed to its file format (`DocumentKind`). Papers P1."""

    BOOK = "book"
    PAPER = "paper"
    ARTICLE = "article"


class DocumentStatus(StrEnum):
    """Pipeline state machine (§7)."""

    REGISTERED = "registered"
    PARSING = "parsing"
    PARSE_FAILED = "parse_failed"
    PARSED = "parsed"
    NEEDS_REVIEW = "needs_review"
    ENRICHING = "enriching"
    DISTILLING = "distilling"
    DISTILLED = "distilled"
    INDEXED = "indexed"
    LINKED = "linked"
    DERIVING = "deriving"


class NodeKind(StrEnum):
    PART = "part"
    CHAPTER = "chapter"
    SECTION = "section"
    PARAGRAPH = "paragraph"
    LIST = "list"
    TABLE = "table"
    FIGURE = "figure"
    CODE = "code"
    MATH = "math"
    ASIDE = "aside"
    QUOTE = "quote"

    @property
    def is_container(self) -> bool:
        return self in _CONTAINERS


_CONTAINERS = frozenset({NodeKind.PART, NodeKind.CHAPTER, NodeKind.SECTION})

CONTAINER_KINDS = [k for k in NodeKind if k.is_container]

LEAF_KINDS = [k for k in NodeKind if not k.is_container]
