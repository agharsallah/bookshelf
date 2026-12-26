"""What papers are compared with by meaning: the topics you follow, the goals you work on, and
the gaps your answers showed (docs/DISCOVERY.md §12)."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.discovery.domain.interests import Interests


class FocusKind(StrEnum):
    TOPIC = "topic"
    GOAL = "goal"
    GAP = "gap"


@dataclass(frozen=True, slots=True)
class Gap:
    """An idea an answer showed you do not have yet."""

    concept: str
    text: str


@dataclass(frozen=True, slots=True)
class Focus:
    name: str  # shown, and unique over all kinds
    text: str  # embedded
    kind: FocusKind


def focuses(interests: Interests, gaps: Sequence[Gap] = ()) -> tuple[Focus, ...]:
    """Topics, then goals, then the gaps that do not carry a name already taken."""
    out = [Focus(t.name, t.text, FocusKind.TOPIC) for t in interests.topics]
    out += [Focus(g.title, g.text, FocusKind.GOAL) for g in interests.goals]
    taken = {f.name.casefold() for f in out}
    for gap in gaps:
        if gap.concept.casefold() not in taken:
            taken.add(gap.concept.casefold())
            out.append(Focus(gap.concept, f"{gap.concept}. {gap.text}", FocusKind.GAP))
    return tuple(out)
