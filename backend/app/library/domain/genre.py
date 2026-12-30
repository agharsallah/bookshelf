"""Who chose a document's genre: a genre a person chose is never replaced by a guess."""

from typing import Any

# `documents.meta` key: set when a human chose the genre, so detection never overrides it.
GENRE_SOURCE = "genre_source"


def human_genre_meta(meta: dict[str, Any]) -> dict[str, Any]:
    """`meta` marked as carrying a human-chosen genre (a new dict: jsonb needs reassigning)."""
    return {**meta, GENRE_SOURCE: "human"}
