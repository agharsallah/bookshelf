"""The glossary (docs/GLOSSARY.md): hard words of your papers' texts, each explained once."""

import uuid
from datetime import datetime

from sqlmodel import Field, SQLModel

from app.models._columns import text_array, timestamptz, utcnow


class GlossaryTerm(SQLModel, table=True):
    __tablename__ = "glossary_terms"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    key: str = Field(unique=True)  # `app.glossary.domain.names.key` of `term`
    term: str
    names: list[str] = Field(sa_column=text_array())  # every spelling, `term` first
    meaning: str
    example: str
    version: str
    created_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())


class GlossaryReading(SQLModel, table=True):
    """The texts of one paper, on Discover or on the shelf, read for hard words."""

    __tablename__ = "glossary_readings"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    paper_id: uuid.UUID | None = Field(
        default=None, foreign_key="discovery_papers.id", ondelete="CASCADE", unique=True
    )
    document_id: uuid.UUID | None = Field(
        default=None, foreign_key="documents.id", ondelete="CASCADE", unique=True
    )
    text_hash: str
    version: str
    read_at: datetime = Field(default_factory=utcnow, sa_column=timestamptz())


class GlossaryUse(SQLModel, table=True):
    __tablename__ = "glossary_uses"

    term_id: uuid.UUID = Field(
        foreign_key="glossary_terms.id", ondelete="CASCADE", primary_key=True
    )
    reading_id: uuid.UUID = Field(
        foreign_key="glossary_readings.id", ondelete="CASCADE", primary_key=True
    )
