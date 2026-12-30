"""Which papers a digest may consider, and why the others are out (docs/DISCOVERY.md §5).

A closed set of reasons, counted in `runs.counts.rejected`. What you or a past digest decided
comes first, then what the paper lacks, then the track's own window.
"""

import re
from calendar import monthrange
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from functools import lru_cache

from app.discovery.domain.paper import PaperFacts
from app.discovery.domain.vocabulary import DiscoverySource, DiscoveryTrack

NEW_DAYS = 14
FIRST_RUN_DAYS = 30
# A paper a daily source shows late still counts as new, but not one from long ago: every
# well-cited paper is "first seen" today when its topic is searched for the first time.
LATE_DAYS = 60
MIN_CITATIONS = 10  # Proven: a handful in a first month tops its age group and proves little
FUTURE_DAYS = 2  # time zones; journals date issues months ahead
_DAILY_SOURCES = frozenset({DiscoverySource.ARXIV.value, DiscoverySource.HUGGINGFACE.value})


class Out(StrEnum):
    DELIVERED = "delivered"
    ON_SHELF = "on_shelf"
    DISMISSED = "dismissed"
    BLOCKED_KEYWORD = "blocked_keyword"
    NOT_PUBLISHED = "not_published"  # dated in the future
    TOO_OLD = "too_old"
    NOT_CITED = "not_cited"  # fewer than MIN_CITATIONS
    SELF_PUBLISHED = "self_published"  # cited, but neither peer reviewed nor on arXiv
    NO_ABSTRACT = "no_abstract"


@dataclass(frozen=True, slots=True)
class Standing:
    """What already happened to a paper."""

    delivered: bool = False
    on_shelf: bool = False
    dismissed: bool = False


@dataclass(frozen=True, slots=True)
class Window:
    """The dates a run looks at."""

    today: date
    new_days: int
    proven_months: int

    @property
    def new_since(self) -> date:
        return self.today - timedelta(days=self.new_days)

    @property
    def late_since(self) -> date:
        return self.today - timedelta(days=max(LATE_DAYS, self.new_days))

    @property
    def proven_since(self) -> date:
        return months_before(self.today, self.proven_months)


def why_out(
    paper: PaperFacts,
    track: DiscoveryTrack,
    standing: Standing,
    window: Window,
    *,
    blocked: Iterable[str] = (),
) -> Out | None:
    """The first reason this paper cannot be picked for `track`, or None when it can."""
    if standing.delivered:
        return Out.DELIVERED
    if standing.on_shelf:
        return Out.ON_SHELF
    if standing.dismissed:
        return Out.DISMISSED
    if mentioned(blocked, paper):
        return Out.BLOCKED_KEYWORD
    if paper.published_on > window.today + timedelta(days=FUTURE_DAYS):
        return Out.NOT_PUBLISHED
    if track is DiscoveryTrack.NEW:
        if not _is_new(paper, window):
            return Out.TOO_OLD
    elif paper.published_on < window.proven_since:
        return Out.TOO_OLD
    elif (paper.signals.citations or 0) < MIN_CITATIONS:
        return Out.NOT_CITED
    elif not (paper.peer_reviewed or paper.on_arxiv):
        return Out.SELF_PUBLISHED
    if not (paper.abstract or "").strip():
        return Out.NO_ABSTRACT
    return None


def _is_new(paper: PaperFacts, window: Window) -> bool:
    if paper.published_on >= window.new_since:
        return True
    shown_late = paper.first_seen_on >= window.new_since and paper.published_on >= window.late_since
    return shown_late and not _DAILY_SOURCES.isdisjoint(paper.sources)


def months_before(day: date, months: int) -> date:
    """The same day `months` earlier, or that month's last day."""
    index = day.year * 12 + day.month - 1 - months
    year, month = index // 12, index % 12 + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def mentioned(keywords: Iterable[str], paper: PaperFacts) -> tuple[str, ...]:
    """The keywords found in the title or abstract as whole words, in any case."""
    text = f"{paper.title}\n{paper.abstract or ''}"
    return tuple(k for k in keywords if _pattern(k).search(text))


@lru_cache(maxsize=512)
def _pattern(keyword: str) -> re.Pattern[str]:
    words = r"\s+".join(re.escape(word) for word in keyword.split())
    # Not \b: it would never match after "C++".
    return re.compile(rf"(?<!\w){words}(?!\w)", re.IGNORECASE)
