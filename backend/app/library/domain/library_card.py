"""The library card as the shelf shows it, and when two themes are the same one."""

from collections.abc import Mapping
from typing import Any

FACT_KEYS = ("publisher", "published", "edition", "isbn", "language", "series")

MAX_THEME_CHARS = 48


def theme_key(name: str) -> str:
    """Themes match regardless of case and spacing ("Machine  learning" = "machine learning")."""
    return " ".join(name.split()).casefold()


def clean_theme(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    name = " ".join(value.split())[:MAX_THEME_CHARS]
    return name or None


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return " ".join(value.split()) or None


def card(body: dict[str, Any], *, draft: bool) -> dict[str, Any]:
    """A card body as the library shows it: every key present, unknowns None or []."""
    theme = body.get("theme")
    facts = body.get("facts")
    facts = facts if isinstance(facts, dict) else {}
    subjects = body.get("subjects")
    return {
        "theme": clean_theme(theme.get("name") if isinstance(theme, dict) else None),
        "subjects": [s for s in subjects if isinstance(s, str)]
        if isinstance(subjects, list)
        else [],
        "form": _text(body.get("form")),
        "audience": _text(body.get("audience")),
        "level": _text(body.get("level")),
        "description": _text(body.get("description")),
        **{key: facts.get(key) for key in FACT_KEYS},
        "draft": draft,
    }


def usual_spelling(uses: Mapping[str, int]) -> str:
    """The spelling most documents have; between equals always the same one."""
    return min(uses, key=lambda name: (-uses[name], name))
