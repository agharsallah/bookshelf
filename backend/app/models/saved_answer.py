"""HUMAN layer: a cited search answer you kept (docs/ARCHITECTURE.md, search)."""

import uuid
from datetime import datetime
from typing import Any

from sqlmodel import Field, SQLModel

from app.discovery.domain.vocabulary import ReportProblem
from app.models._columns import enum_type, jsonb, timestamptz, utcnow


class SavedAnswer(SQLModel, table=True):
    __tablename__ = "saved_answers"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    question: str
    blocks: list[dict[str, Any]] = Field(sa_column=jsonb(server_default=None))
    sources: dict[str, Any] = Field(sa_column=jsonb(server_default=None))
    model: str | None = None
    problem: ReportProblem | None = Field(default=None, sa_type=enum_type(ReportProblem))
    note: str = ""
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())
