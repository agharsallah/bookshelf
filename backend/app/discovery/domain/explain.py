"""Why a paper was picked, in one to three short sentences built from its strongest facts.

Only facts that are present are stated. What links the paper to you comes first; the rest
follows the size of its score parts.
"""

import math
from datetime import date

from app.discovery.domain.focus import FocusKind
from app.discovery.domain.paper import GRADES, Grades
from app.discovery.domain.scoring import DAYS_PER_MONTH, WEIGHTS, Scored
from app.discovery.domain.vocabulary import DiscoverySource, DiscoveryTrack

MAX_REASONS = 3
WILDCARD = "Outside your topics, picked for its strong evidence"
_LINKS = {
    FocusKind.TOPIC: "Matches your topic",
    FocusKind.GOAL: "May help with your goal",
    FocusKind.GAP: "Explains what you were missing:",
}
_TOP_SHARE = 0.10  # a percentile worth a mention
_GOOD_GRADE = 4
_LIKED_SHARE = 0.4  # of the affinity part


def explain(scored: Scored, *, today: date, wildcard: bool = False) -> list[str]:
    link = WILDCARD if wildcard else _link(scored)
    parts = scored.parts
    facts = [
        (parts.get("citations", 0.0), _citations(scored, today)),
        (parts.get("community", 0.0), _upvotes(scored)),
        (parts.get("triage", 0.0), _grades(scored.facts.grades)),
        (parts["affinity"], _affinity(scored)),
        (parts.get("venue", 0.0), _venue(scored)),
        (parts.get("code", 0.0), _code(scored)),
        (0.0, _age(scored, today)),
    ]
    ranked = sorted((f for f in facts if f[1]), key=lambda f: -f[0])  # stable: ties keep order
    return [text for text in (link, *(text for _, text in ranked)) if text][:MAX_REASONS]


def _link(scored: Scored) -> str | None:
    relevance = scored.relevance
    if relevance.authors:
        return f"By {relevance.authors[0]}, whom you follow"
    if relevance.topic:
        return f"{_LINKS[relevance.kind]} {relevance.topic}"
    if relevance.keywords:
        return f"Mentions {_joined(list(relevance.keywords[:2]))}"
    return None


def _citations(scored: Scored, today: date) -> str | None:
    signals = scored.facts.signals
    if scored.track is not DiscoveryTrack.PROVEN or not signals.citations:
        return None
    months = max(1, round((today - scored.facts.published_on).days / DAYS_PER_MONTH))
    text = f"{_count(signals.citations, 'citation')} in {_count(months, 'month')}"
    percentile = signals.citation_percentile
    if percentile is not None and percentile >= 1 - _TOP_SHARE:
        # Rounded up, so the claim is never stronger than the number.
        text += f", top {max(1, math.ceil(round((1 - percentile) * 100, 4)))}% for its age"
    return text


def _upvotes(scored: Scored) -> str | None:
    upvotes = scored.facts.signals.upvotes
    if not upvotes or DiscoverySource.HUGGINGFACE.value not in scored.facts.sources:
        return None
    return f"{_count(upvotes, 'upvote')} on Hugging Face"


def _grades(grades: Grades | None) -> str | None:
    if grades is None:
        return None
    best = max(getattr(grades, name) for name in GRADES)
    if best < _GOOD_GRADE:
        return None
    names = [name for name in GRADES if getattr(grades, name) == best]
    return f"Graded {best} of 5 for {_joined(names[:2])}"


def _affinity(scored: Scored) -> str | None:
    enough = _LIKED_SHARE * WEIGHTS[scored.track].affinity
    return "Close to papers you liked" if scored.parts["affinity"] >= enough else None


def _venue(scored: Scored) -> str | None:
    if not scored.facts.peer_reviewed:
        return None
    return f"Peer reviewed ({scored.facts.venue})" if scored.facts.venue else "Peer reviewed"


def _code(scored: Scored) -> str | None:
    if not scored.facts.has_code:
        return None
    stars = scored.facts.signals.stars
    return f"Code is public ({_count(stars, 'star')})" if stars else "Code is public"


def _age(scored: Scored, today: date) -> str:
    days = (today - scored.facts.published_on).days
    if days <= 0:
        return "Published today"
    return "Published yesterday" if days == 1 else f"Published {days} days ago"


def _count(number: int, noun: str) -> str:
    return f"{number:,} {noun}{'' if number == 1 else 's'}"


def _joined(words: list[str]) -> str:
    return " and ".join(words)
