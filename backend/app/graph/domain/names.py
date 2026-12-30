"""When two names mean one concept: case, spacing and surrounding punctuation never matter."""

from collections.abc import Iterable


def normalize(name: str) -> str:
    """The comparison key: lowercase, single spaces, no surrounding punctuation."""
    return " ".join(name.lower().split()).strip(" .,:;")


def merged_aliases(current: Iterable[str], extra: Iterable[str], canonical: str) -> list[str]:
    """`current` plus the new names in `extra`, never repeating one or the canonical."""
    seen = {normalize(canonical)}
    out: list[str] = []
    for alias in [*current, *extra]:
        key = normalize(alias)
        if key and key not in seen:
            seen.add(key)
            out.append(alias.strip())
    return out
