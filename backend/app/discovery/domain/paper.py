"""The values the discovery rules work on. Built by the infrastructure layer."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

GRADES = ("novelty", "evidence", "usefulness", "clarity")  # triage-papers, each 1-5


@dataclass(frozen=True, slots=True)
class Signals:
    """The latest number known for each signal; None when no source gave one."""

    upvotes: int | None = None
    stars: int | None = None
    citations: int | None = None
    citation_percentile: float | None = None  # 0-1, among works of the same age and field


@dataclass(frozen=True, slots=True)
class FoundPaper:
    """One paper as one source describes it, before it is matched to a stored row."""

    source: str  # a `DiscoverySource` value
    title: str
    published_on: date
    arxiv_id: str | None = None  # without version
    doi: str | None = None  # bare, lower-case
    openalex_id: str | None = None
    authors: tuple[str, ...] = ()
    abstract: str | None = None
    categories: tuple[str, ...] = ()
    topic: str | None = None  # the interests topic whose search found it
    venue: str | None = None
    peer_reviewed: bool = False
    is_survey: bool = False
    pdf_url: str | None = None
    code_url: str | None = None
    project_url: str | None = None
    signals: Signals = Signals()


@dataclass(frozen=True, slots=True)
class Grades:
    novelty: int
    evidence: int
    usefulness: int
    clarity: int
    note: str = ""  # one sentence: why these grades
    is_survey: bool = False


@dataclass(frozen=True, slots=True)
class PaperFacts:
    """Everything the rules may look at for one stored paper."""

    id: UUID
    title: str
    published_on: date
    first_seen_on: date
    abstract: str | None = None
    authors: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    topics: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    venue: str | None = None
    peer_reviewed: bool = False
    on_arxiv: bool = False
    is_survey: bool = False
    has_code: bool = False
    signals: Signals = Signals()
    embedding: tuple[float, ...] | None = None
    grades: Grades | None = None
