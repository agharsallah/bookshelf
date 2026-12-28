"""The glossary over HTTP (docs/GLOSSARY.md)."""

import uuid

from pydantic import BaseModel, ConfigDict


class GlossaryWord(BaseModel):
    """A hard word: every spelling it is recognised by, and what it means in easy words."""

    model_config = ConfigDict(from_attributes=True)

    key: str  # stable: the word's address on the glossary page
    term: str
    names: list[str]
    meaning: str
    example: str


class GlossaryPaper(BaseModel):
    """A paper that uses the word: on Discover (`paper_id`) or on the shelf (`slug`)."""

    title: str
    paper_id: uuid.UUID | None
    slug: str | None


class GlossaryEntry(GlossaryWord):
    papers: list[GlossaryPaper]  # the first few
    paper_count: int


class GlossaryPublic(BaseModel):
    entries: list[GlossaryEntry]
    unread: int  # papers whose words were not looked at yet
