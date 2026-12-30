"""Which descriptions are the same work, and what the merged paper says.

Two descriptions are one work when they share an arXiv id, a DOI or an OpenAlex id; else when
they have the same distinctive title, a common author, and no ids that contradict it (two
papers may both be called "A Survey of Large Language Models").

Who wins per field, when several sources give one:

    title, authors, abstract, categories, PDF   arXiv, then Hugging Face, then OpenAlex
    code and project links                      the first that has one (only Hugging Face does)
    venue, OpenAlex id                          the peer reviewed record, then the most cited
    DOI                                         the venue's before arXiv's own (10.48550/…)
    published_on                                `publication_date`
    peer_reviewed, is_survey                    true when any source says so
    signals                                     per source, the highest number of each kind
"""

import calendar
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from app.discovery.domain.paper import FoundPaper, Signals
from app.papers.domain.works import title_key

SOURCE_ORDER = ("arxiv", "huggingface", "openalex")
FIRST_HAND = frozenset({"arxiv", "huggingface"})  # they know the day of the first version
MIN_TITLE_WORDS, MIN_TITLE_CHARS = 3, 16  # shorter titles do not identify a work

_ARXIV_MONTH = re.compile(r"^(?:[a-z\-]+(?:\.[A-Z]{2})?/)?(\d{2})(0[1-9]|1[0-2])")
_ARXIV_DOI = "10.48550/arxiv."
_SURVEY = re.compile(
    r"\bsurvey\b(?!\s+(?:data|response|question|respondent|participant|simulation|item))"
    r"|\b(?:systematic|scoping|literature|comprehensive|critical|narrative)\s+(?:\w+\s+)?review\b"
    r"|(?<!peer )(?<!code )\breview of\b"
    r"|:\s*an?\s+(?:[\w-]+\s+){0,3}(?<!peer )(?<!code )review\b",
    re.IGNORECASE,
)


class Identified(Protocol):
    """What identifies a work: a `FoundPaper` or a stored row."""

    @property
    def arxiv_id(self) -> str | None: ...
    @property
    def doi(self) -> str | None: ...
    @property
    def openalex_id(self) -> str | None: ...
    @property
    def title(self) -> str: ...
    @property
    def authors(self) -> Sequence[str]: ...


@dataclass(frozen=True, slots=True)
class MergedPaper:
    """One work as all its sources describe it."""

    title: str
    published_on: date
    sources: tuple[str, ...]
    arxiv_id: str | None = None
    doi: str | None = None
    openalex_id: str | None = None
    authors: tuple[str, ...] = ()
    abstract: str | None = None
    categories: tuple[str, ...] = ()
    topics: tuple[str, ...] = ()
    venue: str | None = None
    peer_reviewed: bool = False
    is_survey: bool = False
    pdf_url: str | None = None
    code_url: str | None = None
    project_url: str | None = None
    signals: Mapping[str, Signals] = field(default_factory=dict)  # by source


# --- dates and titles ---------------------------------------------------------------


def arxiv_month(arxiv_id: str | None) -> date | None:
    """The first day of the month an arXiv id was given in: `2510.00615` → 2025-10-01."""
    match = _ARXIV_MONTH.match(arxiv_id or "")
    if match is None:
        return None
    year = int(match.group(1))
    return date(year + (1900 if year >= 91 else 2000), int(match.group(2)), 1)


def last_day_of_month(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def first_published(stated: date, arxiv_id: str | None) -> date:
    """A venue's date, or the arXiv id's month when that is an earlier one."""
    month = arxiv_month(arxiv_id)
    return month if month is not None and last_day_of_month(month) < stated else stated


def publication_date(stated: Iterable[tuple[Iterable[str], date]]) -> date:
    """The earliest date among `(sources, date)`; a first-hand date beats OpenAlex's, which is
    the venue's, or only a month."""
    known = [(not FIRST_HAND.isdisjoint(sources), day) for sources, day in stated]
    exact = [day for first_hand, day in known if first_hand]
    return min(exact or [day for _, day in known])


def identifying_title(title: str) -> str | None:
    """The key a title is matched by, or None when it is too short to identify a work."""
    key = title_key(title)
    distinctive = len(key.split()) >= MIN_TITLE_WORDS and len(key) >= MIN_TITLE_CHARS
    return key if distinctive else None


def looks_like_survey(title: str) -> bool:
    return _SURVEY.search(title) is not None


def is_arxiv_doi(doi: str) -> bool:
    return doi.startswith(_ARXIV_DOI)


def preferred_doi(dois: Iterable[str | None]) -> str | None:
    """The first DOI a venue gave, else the first."""
    known = [doi for doi in dois if doi]
    return next((doi for doi in known if not is_arxiv_doi(doi)), known[0] if known else None)


# --- grouping -----------------------------------------------------------------------


def group(items: Sequence[Identified]) -> list[list[int]]:
    """Indices of `items` that are the same work, in order of first appearance."""
    parent = list(range(len(items)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def join(a: int, b: int) -> None:
        low, high = sorted((find(a), find(b)))
        parent[high] = low

    owners: dict[tuple[str, str], int] = {}
    for i, item in enumerate(items):
        ids = (("arxiv", item.arxiv_id), ("doi", item.doi), ("openalex", item.openalex_id))
        for kind, value in ids:
            if value:
                join(owners.setdefault((kind, value), i), i)

    works: dict[int, _Work] = defaultdict(_Work)
    titles: dict[str, list[int]] = defaultdict(list)
    for i, item in enumerate(items):
        works[find(i)].add(item)
        if key := identifying_title(item.title):
            titles[key].append(i)
    for members in titles.values():
        distinct: list[int] = []
        for root in dict.fromkeys(find(i) for i in members):
            same = next((d for d in distinct if works[find(d)].may_be(works[root])), None)
            if same is None:
                distinct.append(root)
                continue
            kept, gone = sorted((find(same), root))
            join(kept, gone)
            works[kept].absorb(works.pop(gone))

    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(items)):
        groups[find(i)].append(i)
    return list(groups.values())


class _Work:
    """The ids and author names collected for one group."""

    def __init__(self) -> None:
        self.arxiv_ids: set[str] = set()
        self.dois: set[str] = set()  # venues' only: an arXiv DOI never contradicts one
        self.names: set[str] = set()

    def add(self, item: Identified) -> None:
        if item.arxiv_id:
            self.arxiv_ids.add(item.arxiv_id)
        if item.doi and not is_arxiv_doi(item.doi):
            self.dois.add(item.doi)
        self.names.update(w for a in item.authors for w in title_key(a).split() if len(w) > 1)

    def absorb(self, other: "_Work") -> None:
        self.arxiv_ids |= other.arxiv_ids
        self.dois |= other.dois
        self.names |= other.names

    def may_be(self, other: "_Work") -> bool:
        """With the same title: a common author, and no contradicting ids."""
        return bool(self.names & other.names) and not any(
            mine and theirs and mine.isdisjoint(theirs)
            for mine, theirs in ((self.arxiv_ids, other.arxiv_ids), (self.dois, other.dois))
        )


# --- merging ------------------------------------------------------------------------


def merge(papers: Sequence[FoundPaper]) -> list[MergedPaper]:
    """One `MergedPaper` per work."""
    return [combine([papers[i] for i in members]) for members in group(papers)]


def combine(papers: Sequence[FoundPaper]) -> MergedPaper:
    """Merge descriptions of one work, field by field (module docstring)."""
    ordered = sorted(
        papers,
        key=lambda p: (
            SOURCE_ORDER.index(p.source),
            not p.peer_reviewed,
            -(p.signals.citations or 0),
        ),
    )
    reviewed = [p for p in ordered if p.peer_reviewed]
    signals: dict[str, Signals] = {}
    for paper in ordered:
        known = signals.get(paper.source)
        signals[paper.source] = (
            _highest(known, paper.signals) if known is not None else paper.signals
        )
    return MergedPaper(
        title=ordered[0].title,
        published_on=publication_date(((p.source,), p.published_on) for p in ordered),
        sources=_union((p.source,) for p in ordered),
        arxiv_id=_first(ordered, lambda p: p.arxiv_id),
        doi=preferred_doi(p.doi for p in ordered),
        openalex_id=_first(ordered, lambda p: p.openalex_id),
        authors=_first(ordered, lambda p: p.authors) or (),
        abstract=_first(ordered, lambda p: p.abstract),
        categories=_first(ordered, lambda p: p.categories) or (),
        topics=_union((p.topic,) for p in ordered if p.topic),
        venue=_first([*reviewed, *ordered], lambda p: p.venue),
        peer_reviewed=bool(reviewed),
        is_survey=any(p.is_survey for p in ordered),
        pdf_url=_first(ordered, lambda p: p.pdf_url),
        code_url=_first(ordered, lambda p: p.code_url),
        project_url=_first(ordered, lambda p: p.project_url),
        signals=signals,
    )


def _first[T](papers: Iterable[FoundPaper], get: Callable[[FoundPaper], T | None]) -> T | None:
    return next((value for p in papers if (value := get(p))), None)


def _union(groups: Iterable[Iterable[str]]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for values in groups for value in values))


def _highest(a: Signals, b: Signals) -> Signals:
    return Signals(
        upvotes=_max(a.upvotes, b.upvotes),
        stars=_max(a.stars, b.stars),
        citations=_max(a.citations, b.citations),
        citation_percentile=_max(a.citation_percentile, b.citation_percentile),
    )


def _max[N: (int, float)](a: N | None, b: N | None) -> N | None:
    return max((v for v in (a, b) if v is not None), default=None)
