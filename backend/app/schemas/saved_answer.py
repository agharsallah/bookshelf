"""Wire shapes for the search answers you keep."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.discovery.domain.vocabulary import ReportProblem
from app.schemas.search import CiteSource, Query


class SaveAnswerRequest(BaseModel):
    """An `answer` event as it came, with the question it answers."""

    model_config = ConfigDict(extra="forbid")

    question: Query
    blocks: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=60)]
    sources: Annotated[dict[str, CiteSource], Field(max_length=200)]
    model: Annotated[str | None, Field(max_length=200)] = None


class SavedAnswerPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question: str
    blocks: list[dict[str, Any]]
    sources: dict[str, CiteSource]
    model: str | None
    problem: ReportProblem | None
    note: str
    created_at: datetime


class AnswerMark(BaseModel):
    """What is wrong with a saved answer; `problem` null takes it back."""

    model_config = ConfigDict(extra="forbid")

    problem: ReportProblem | None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""

    @model_validator(mode="after")
    def _note_with_problem(self) -> Self:
        if self.problem is None and self.note:
            raise ValueError("`note` goes with a `problem`")
        return self
