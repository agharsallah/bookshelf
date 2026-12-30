"""Discover (docs/DISCOVERY.md §3, §11): seen papers, their signals, daily runs, your feedback,
explanations you asked for and the cards you keep."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Column
from sqlalchemy.dialects.postgresql import ARRAY, REAL
from sqlmodel import Field, SQLModel

from app.discovery.domain.vocabulary import (
    AnswerVerdict,
    DiscoveryFeedbackKind,
    DiscoverySource,
    DiscoveryStage,
    DiscoveryTrack,
    DiscoveryTrigger,
    ExplanationKind,
    QuestionKind,
    ReportProblem,
)
from app.models._columns import enum_type, jsonb, text_array, timestamptz, utcnow


class DiscoveryProfile(SQLModel, table=True):
    __tablename__ = "discovery_profiles"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    name: str = Field(unique=True)
    interests: dict[str, Any] = Field(sa_column=jsonb(server_default=None))
    proposal: dict[str, Any] | None = Field(
        default=None, sa_column=jsonb(nullable=True, server_default=None)
    )
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())
    updated_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())


class DiscoveryPaper(SQLModel, table=True):
    __tablename__ = "discovery_papers"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    arxiv_id: str | None = Field(default=None, unique=True)
    doi: str | None = Field(default=None, unique=True)
    openalex_id: str | None = Field(default=None, unique=True)
    title: str
    title_key: str
    authors: list[str] = Field(default_factory=list, sa_column=text_array())
    abstract: str | None = None
    categories: list[str] = Field(default_factory=list, sa_column=text_array())
    topics: list[str] = Field(default_factory=list, sa_column=text_array())
    sources: list[str] = Field(default_factory=list, sa_column=text_array())
    published_on: date
    venue: str | None = None
    peer_reviewed: bool = False
    is_survey: bool = False
    pdf_url: str | None = None
    code_url: str | None = None
    project_url: str | None = None
    embedding: list[float] | None = Field(
        default=None, sa_column=Column(ARRAY(REAL), nullable=True)
    )
    embedding_model: str | None = None
    # {pool.topic_keys: cosine}, from `embedding`
    topic_scores: dict[str, float] = Field(default_factory=dict, sa_column=jsonb())
    triage: dict[str, Any] | None = Field(
        default=None, sa_column=jsonb(nullable=True, server_default=None)
    )
    triage_version: str | None = None
    overview: dict[str, Any] | None = Field(
        default=None, sa_column=jsonb(nullable=True, server_default=None)
    )
    overview_version: str | None = None
    # {relations: [{relation, text, known}], try_this}: `application.connections`
    connections: dict[str, Any] | None = Field(
        default=None, sa_column=jsonb(nullable=True, server_default=None)
    )
    connections_version: str | None = None
    candidate_id: uuid.UUID | None = Field(
        default=None, foreign_key="reading_candidates.id", ondelete="SET NULL"
    )
    first_seen_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())
    updated_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())


class DiscoverySignal(SQLModel, table=True):
    """One source's numbers for a paper on one day; a second read that day overwrites it."""

    __tablename__ = "discovery_signals"

    paper_id: uuid.UUID = Field(
        foreign_key="discovery_papers.id", ondelete="CASCADE", primary_key=True
    )
    source: DiscoverySource = Field(sa_type=enum_type(DiscoverySource), primary_key=True)
    observed_on: date = Field(primary_key=True)
    upvotes: int | None = None
    stars: int | None = None
    citations: int | None = None
    citation_percentile: float | None = Field(default=None, sa_type=REAL)


class DiscoveryRun(SQLModel, table=True):
    __tablename__ = "discovery_runs"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    run_date: date
    sequence: int = 0
    trigger: DiscoveryTrigger = Field(sa_type=enum_type(DiscoveryTrigger))
    stage: DiscoveryStage = Field(default=DiscoveryStage.COLLECT, sa_type=enum_type(DiscoveryStage))
    job_id: uuid.UUID | None = Field(default=None, foreign_key="jobs.id", ondelete="SET NULL")
    interests: dict[str, Any] = Field(sa_column=jsonb(server_default=None))
    counts: dict[str, Any] = Field(default_factory=dict, sa_column=jsonb())
    source_errors: dict[str, str] = Field(default_factory=dict, sa_column=jsonb())
    shortlist: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=jsonb(server_default="[]")
    )
    digest: dict[str, Any] | None = Field(
        default=None, sa_column=jsonb(nullable=True, server_default=None)
    )
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())
    finished_at: datetime | None = Field(default=None, sa_column=timestamptz(nullable=True))


class DiscoveryPick(SQLModel, table=True):
    """A delivered paper. `paper_id` is unique, so no run can deliver it again."""

    __tablename__ = "discovery_picks"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    run_id: uuid.UUID = Field(foreign_key="discovery_runs.id", ondelete="CASCADE")
    paper_id: uuid.UUID = Field(foreign_key="discovery_papers.id", ondelete="RESTRICT", unique=True)
    track: DiscoveryTrack = Field(sa_type=enum_type(DiscoveryTrack))
    position: int
    wildcard: bool = False
    score: float = Field(sa_type=REAL)
    score_parts: dict[str, float] = Field(default_factory=dict, sa_column=jsonb())
    why: list[str] = Field(default_factory=list, sa_column=text_array())
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())


class DiscoveryFeedback(SQLModel, table=True):
    __tablename__ = "discovery_feedback"

    paper_id: uuid.UUID = Field(
        foreign_key="discovery_papers.id", ondelete="CASCADE", primary_key=True
    )
    kind: DiscoveryFeedbackKind = Field(sa_type=enum_type(DiscoveryFeedbackKind), primary_key=True)
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())


class DiscoveryExplanation(SQLModel, table=True):
    __tablename__ = "discovery_explanations"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    paper_id: uuid.UUID = Field(foreign_key="discovery_papers.id", ondelete="CASCADE")
    kind: ExplanationKind = Field(sa_type=enum_type(ExplanationKind))
    question: str = ""  # only for kind `question`
    body: dict[str, Any] = Field(sa_column=jsonb(server_default=None))
    version: str
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())


class DiscoveryCard(SQLModel, table=True):
    """Something about a paper you chose to remember, on an FSRS schedule."""

    __tablename__ = "discovery_cards"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    paper_id: uuid.UUID = Field(foreign_key="discovery_papers.id", ondelete="CASCADE")
    source_key: str
    prompt: str
    answer: str
    card: dict[str, Any] = Field(sa_column=jsonb(server_default=None))
    due: datetime = Field(sa_column=timestamptz())
    last_rating: int | None = None
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())


class DiscoveryAnswer(SQLModel, table=True):
    """Your answer to a digest's question, and its grade. No `answer`: you skipped it."""

    __tablename__ = "discovery_answers"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    paper_id: uuid.UUID = Field(foreign_key="discovery_papers.id", ondelete="CASCADE")
    kind: QuestionKind = Field(sa_type=enum_type(QuestionKind))
    source_key: str
    question: str
    expected: str
    answer: str | None = None
    verdict: AnswerVerdict | None = Field(default=None, sa_type=enum_type(AnswerVerdict))
    feedback: str | None = None
    gap: dict[str, Any] | None = Field(
        default=None, sa_column=jsonb(nullable=True, server_default=None)
    )
    version: str | None = None
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())


class DiscoveryReport(SQLModel, table=True):
    """Something the model wrote about a paper that you marked as wrong."""

    __tablename__ = "discovery_reports"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    paper_id: uuid.UUID = Field(foreign_key="discovery_papers.id", ondelete="CASCADE")
    source_key: str  # "overview", "connections" or an explanation's id
    problem: ReportProblem = Field(sa_type=enum_type(ReportProblem))
    note: str = ""
    version: str
    snapshot: dict[str, Any] = Field(sa_column=jsonb(server_default=None))
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())
    resolved_at: datetime | None = Field(default=None, sa_column=timestamptz(nullable=True))
