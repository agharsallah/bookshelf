"""Discover, learning, over HTTP (docs/DISCOVERY.md §11): explanations, search, review cards."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.discovery.domain.vocabulary import ExplanationKind, QuestionKind, ReportProblem
from app.schemas.discovery import DiscoveryPaperPublic, SelfCheck

MAX_QUESTION = 500

Within = Literal["all", "digests", "saved"]
Match = Literal["words", "meaning", "both"]
Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=3, max_length=MAX_QUESTION)
]
# "overview", "connections" or an explanation's id
SourceKey = Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,80}$")]


class ExplainRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"kind": "question", "question": "Why does it work?"}]},
    )

    kind: ExplanationKind
    question: Question | None = None

    @model_validator(mode="after")
    def _question_when_asked(self) -> Self:
        if (self.kind is ExplanationKind.QUESTION) != (self.question is not None):
            raise ValueError("`question` goes with kind `question`, and only with it")
        return self


class ExplanationPublic(BaseModel):
    id: uuid.UUID
    kind: ExplanationKind
    question: str | None
    title: str
    blocks: list[dict[str, Any]]  # contracts/render-blocks.schema.json, without cites
    check: SelfCheck | None
    basis: Literal["full_text", "abstract"]
    created_at: datetime


class FoundPaper(BaseModel):
    paper: DiscoveryPaperPublic
    match: Match | None  # null when nothing was searched for


class RememberRequest(BaseModel):
    """What to keep: the overview's point, or an explanation's when its id is given."""

    model_config = ConfigDict(extra="forbid")

    explanation_id: uuid.UUID | None = None


class RefreshRequest(BaseModel):
    """Write the overview (and with it the connections), or the connections, again."""

    model_config = ConfigDict(extra="forbid")

    part: Literal["overview", "connections"]


class ReportRequest(BaseModel):
    """What is wrong with a text the model wrote."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [{"source_key": "overview", "problem": "wrong", "note": "It was 28%."}]
        },
    )

    source_key: SourceKey
    problem: ReportProblem
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class AnswerRequest(BaseModel):
    """Your answer to a digest's question; without `answer`, it is skipped for today."""

    model_config = ConfigDict(extra="forbid")

    paper_id: uuid.UUID
    kind: QuestionKind
    source_key: SourceKey
    answer: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
        | None
    ) = None
