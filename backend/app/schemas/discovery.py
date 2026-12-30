"""Discover over HTTP (docs/DISCOVERY.md §7)."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.discovery.application.activity import ReadingState, Step
from app.discovery.domain.interests import Interests
from app.discovery.domain.vocabulary import (
    AnswerVerdict,
    DiscoveryFeedbackKind,
    DiscoverySource,
    DiscoveryTrack,
    DiscoveryTrigger,
    ExplanationKind,
    QuestionKind,
    ReportProblem,
)

RunState = Literal["queued", "running", "done", "failed"]
ShelfState = Literal["none", "adding", "failed", "on_shelf"]
AnswerState = Literal["grading", "graded", "failed", "skipped"]
OverviewPart = Literal["problem", "idea", "key_result", "limits"]


class OverviewQuote(BaseModel):
    text: str  # verbatim from the paper, checked
    supports: OverviewPart


class Term(BaseModel):
    term: str
    meaning: str


class SelfCheck(BaseModel):
    """A question that makes you recall the point, and what a good answer says."""

    question: str
    answer: str


class PaperOverview(BaseModel):
    problem: str
    idea: str
    key_result: str
    limits: str
    for_whom: str
    quotes: list[OverviewQuote]
    basis: Literal["full_text", "abstract"]  # what the skill could read
    # Absent from overviews written before overview-paper@2.
    takeaway: str | None = None
    terms: list[Term] = []
    check: SelfCheck | None = None


class KnownItem(BaseModel):
    """Something you knew before: in the reader (`slug`, `anchor`) or on Discover (`paper_id`)."""

    kind: Literal["claim", "chapter", "digest", "note"]
    title: str
    text: str
    slug: str | None = None
    anchor: str | None = None
    paper_id: uuid.UUID | None = None


class PaperRelation(BaseModel):
    relation: Literal["contradicts", "supports", "extends", "repeats"]
    text: str
    known: KnownItem


class TryThis(BaseModel):
    goal: str
    text: str


class PaperConnections(BaseModel):
    """What a paper changes about what you know and work on."""

    relations: list[PaperRelation]
    try_this: TryThis | None


class ReportRef(BaseModel):
    """A text about this paper that you marked as wrong, until it is written again."""

    source_key: str  # "overview", "connections" or an explanation's id
    problem: ReportProblem
    note: str


class ExplanationRef(BaseModel):
    """An explanation that exists; its body is loaded when it is opened."""

    id: uuid.UUID
    kind: ExplanationKind
    question: str | None


class PaperGrades(BaseModel):
    novelty: int
    evidence: int
    usefulness: int
    clarity: int
    note: str


class PaperSignals(BaseModel):
    upvotes: int | None = None
    stars: int | None = None
    citations: int | None = None
    citation_percentile: float | None = None
    citations_per_month: float | None = None


class PaperShelfState(BaseModel):
    state: ShelfState
    document_slug: str | None = None  # once ingested
    job_id: uuid.UUID | None = None  # while adding, or the failed one


class DiscoveryPaperPublic(BaseModel):
    id: uuid.UUID
    title: str
    authors: list[str]
    abstract: str | None
    categories: list[str]
    topics: list[str]
    sources: list[str]
    published_on: date
    venue: str | None
    peer_reviewed: bool
    is_survey: bool
    arxiv_id: str | None
    doi: str | None
    url: str | None  # the paper's page: arXiv, else DOI, else OpenAlex
    pdf_url: str | None
    code_url: str | None
    project_url: str | None
    signals: PaperSignals
    grades: PaperGrades | None
    overview: PaperOverview | None
    connections: PaperConnections | None  # null: not looked for yet
    reports: list[ReportRef]
    feedback: list[DiscoveryFeedbackKind]
    shelf: PaperShelfState
    explanations: list[ExplanationRef]
    remembered: list[str]  # "overview" and explanation ids that have a review card
    delivered_on: date | None  # the digest that showed it
    delivered_run_id: uuid.UUID | None


class PickPublic(BaseModel):
    position: int
    track: DiscoveryTrack
    wildcard: bool
    score: float
    score_parts: dict[str, float]
    why: list[str]
    paper: DiscoveryPaperPublic


class ShortlistItem(BaseModel):
    """A paper that was considered and not delivered."""

    paper_id: uuid.UUID
    title: str
    url: str | None
    track: DiscoveryTrack
    score: float
    reason: str  # why it was not picked


class RunCounts(BaseModel):
    found: int = 0  # by the sources, after merging
    new: int = 0  # never seen before
    eligible: int = 0
    triaged: int = 0
    picked: int = 0
    rejected: dict[str, int] = {}  # reason → papers


class DigestTheme(BaseModel):
    title: str
    text: str
    paper_ids: list[uuid.UUID]


class Primer(BaseModel):
    """The one idea to know before reading the day's papers."""

    concept: str
    text: str


class NewsLink(BaseModel):
    source: str  # the feed it came from
    site: str  # the website it leads to
    title: str
    url: str
    summary: str = ""  # the source's own words
    discussion_url: str | None = None  # Hacker News
    points: int | None = None
    comments: int | None = None


class NewsStory(BaseModel):
    """An event that several sources report."""

    headline: str
    text: str
    why: str | None = None  # what it means for a goal or topic; absent before write-news@3
    sources: list[str]
    links: list[NewsLink]


class NewsEntry(BaseModel):
    text: str
    link: NewsLink


class NewsSection(BaseModel):
    name: str
    links: list[NewsLink]


class DigestNews(BaseModel):
    stories: list[NewsStory]  # what several sources tell, then the best of the rest
    talked_about: list[NewsEntry]
    worth_reading: NewsEntry | None
    sections: list[NewsSection]  # the headlines that matter to you
    missing: list[str]  # sources that did not answer
    read_at: datetime


class DigestBody(BaseModel):
    headline: str
    intro: str
    primer: Primer | None = None  # absent before write-digest@2
    themes: list[DigestTheme]
    news: DigestNews | None = None  # absent from digests written before there was one


class ActivityStep(BaseModel):
    key: Step
    done: int
    total: int | None  # null: it cannot be counted
    base: int  # already done when the step started, so a rate leaves it out
    detail: str | None
    started_at: datetime


class ActivitySearch(BaseModel):
    source: DiscoverySource
    query: str
    found: int | None  # null: nothing had to be asked again
    ok: bool


class GradedPaper(BaseModel):
    title: str
    grade: float  # mean of the four, 1-5
    note: str


class ReadingPaper(BaseModel):
    title: str
    state: ReadingState


class RunActivity(BaseModel):
    """What the run is doing, or did."""

    step: ActivityStep | None
    searches: list[ActivitySearch]
    graded: list[GradedPaper]
    reading: list[ReadingPaper]
    updated_at: datetime


class RunSummary(BaseModel):
    id: uuid.UUID
    run_date: date
    sequence: int
    trigger: DiscoveryTrigger
    state: RunState
    stage: Literal["collect", "rank", "write", "done"]
    error: str | None  # when failed
    job_id: uuid.UUID | None
    headline: str | None
    paper_titles: list[str]
    counts: RunCounts
    created_at: datetime
    finished_at: datetime | None


class RunProgress(RunSummary):
    activity: RunActivity | None  # null until its first job starts


class RunDetail(RunProgress):
    digest: DigestBody | None
    picks: list[PickPublic]
    shortlist: list[ShortlistItem]
    source_errors: dict[str, str]
    interests: Interests


class Gap(BaseModel):
    concept: str
    text: str


class AnswerPublic(BaseModel):
    """What you answered, and once it is graded, how it compares."""

    id: uuid.UUID
    state: AnswerState
    error: str | None
    answer: str | None
    verdict: AnswerVerdict | None
    feedback: str | None
    gap: Gap | None
    expected: str | None  # null while it is being graded
    due: datetime | None  # when the question comes back


class DigestQuestion(BaseModel):
    kind: QuestionKind
    paper_id: uuid.UUID
    paper_title: str
    source_key: str
    question: str
    answer: AnswerPublic | None  # today's, once given


class TodayPublic(BaseModel):
    """`run`: the newest run with papers to show; `live`: one in progress, or a newer one
    that failed. Both null before the first run."""

    run: RunDetail | None
    live: RunProgress | None
    next_run_at: datetime | None  # null when the daily run is off
    cards_due: int  # papers' cards waiting for a review
    question: DigestQuestion | None  # one a day; null when there is nothing to ask yet


class ProvenPaper(BaseModel):
    rank: int
    score: float
    score_parts: dict[str, float]
    paper: DiscoveryPaperPublic


class FeedbackCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: DiscoveryFeedbackKind


class InterestChange(BaseModel):
    """One proposed change, in words, with what in your feedback suggests it."""

    change: str
    because: str


class InterestsProposal(BaseModel):
    interests: Interests
    changes: list[InterestChange]
    created_at: datetime


class InterestsPublic(BaseModel):
    interests: Interests
    proposal: InterestsProposal | None
    updated_at: datetime | None


class InterestsUpdate(BaseModel):
    """`PATCH`: only the fields given change; each is validated with the rest."""

    model_config = ConfigDict(extra="forbid")

    interests: dict[str, Any]
