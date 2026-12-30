"""Finding a concept's names in a text, and what a mention weighs."""

import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from app.graph.domain.names import normalize

ACRONYM_MAX = 4


def mention_weight(count: int) -> float:
    """0.25 for a single mention, rising 0.05 per further block, capped at 0.6."""
    return round(min(0.6, 0.25 + 0.05 * max(count - 1, 0)), 2)


@dataclass(frozen=True, slots=True)
class Matcher:
    """Finds concept names in text. Build once per scan with `matcher`."""

    words: re.Pattern[str] | None
    acronyms: re.Pattern[str] | None
    by_term: dict[str, uuid.UUID]

    def find(self, body: str) -> set[uuid.UUID]:
        found: set[uuid.UUID] = set()
        taken: list[tuple[int, int]] = []  # a longer name owns its words (`WIP limit`)
        for m in self.words.finditer(body) if self.words is not None else ():
            if (concept := self.by_term.get(normalize(m.group(1)))) is not None:
                found.add(concept)
                taken.append(m.span())
        for m in self.acronyms.finditer(body) if self.acronyms is not None else ():
            inside = any(a <= m.start() and m.end() <= b for a, b in taken)
            if not inside and (concept := self.by_term.get(m.group(1).lower())) is not None:
                found.add(concept)
        return found


def is_acronym(term: str) -> bool:
    return len(term) <= ACRONYM_MAX and term.isalnum()


def alternation(terms: Iterable[str]) -> str:
    # Longest first, so the regex engine prefers `work in progress limit` to `work in progress`.
    ordered = sorted(set(terms), key=lambda t: (-len(t), t))
    return "|".join(r"\s+".join(re.escape(w) for w in t.split()) for t in ordered)
