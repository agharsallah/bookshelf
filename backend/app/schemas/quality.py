"""How good what the model writes is, as you marked it and as the test questions found it
(docs/QUALITY.md)."""

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.discovery.domain.vocabulary import ReportProblem


class WriterQuality(BaseModel):
    """What one version of a skill wrote, and how much of it you marked."""

    version: str  # <skill>@<version>
    written: int  # texts there now
    reported: int  # ever, including those written again since


class ReportedText(BaseModel):
    paper_id: uuid.UUID
    paper_title: str
    source_key: str
    problem: ReportProblem
    note: str
    version: str
    created_at: datetime
    resolved_at: datetime | None


class EvalRun(BaseModel):
    """One run of the test questions (`python -m app.evals`)."""

    at: datetime
    answers: bool  # whether answers were written, or only the search tested
    note: str
    summary: dict[str, float]
    failed: list[str]  # questions whose document was not found, or that failed


class QualityPublic(BaseModel):
    writers: list[WriterQuality]
    reports: list[ReportedText]  # the newest
    answers_saved: int
    answers_marked: int
    runs: list[EvalRun]  # newest first
