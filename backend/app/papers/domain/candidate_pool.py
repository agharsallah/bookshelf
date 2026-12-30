"""Papers worth adding, gathered from every source and merged when they are the same work."""

import uuid
from dataclasses import dataclass, field

from app.papers.domain.scoring import CandidateFacts, Source
from app.papers.domain.works import Work, title_key


@dataclass(slots=True)
class Entry:
    """A candidate being assembled from every path that reaches it."""

    key: str
    title: str
    openalex_id: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    abstract: str | None = None
    pdf_url: str | None = None
    cited_by_count: int | None = None
    sources: set[tuple[str, uuid.UUID | None]] = field(default_factory=set)
    citers: set[uuid.UUID] = field(default_factory=set)
    intents: list[str] = field(default_factory=list)
    similarity: float | None = None
    title_from_raw: bool = False  # a placeholder from the raw reference string

    def absorb(self, work: Work) -> None:
        """Fill blanks from OpenAlex; its counts and OA link always win."""
        if self.title_from_raw:
            self.title, self.title_from_raw = work.title, False
        self.openalex_id = self.openalex_id or work.openalex_id
        self.doi = self.doi or work.doi
        self.arxiv_id = self.arxiv_id or work.arxiv_id
        self.authors = self.authors or list(work.authors)
        self.year = self.year or work.year
        self.venue = self.venue or work.venue
        self.abstract = self.abstract or work.abstract
        self.pdf_url = work.pdf_url or self.pdf_url
        self.cited_by_count = work.cited_by_count

    def facts(self) -> CandidateFacts:
        return CandidateFacts(
            key=self.key,
            sources=tuple(Source(kind, doc) for kind, doc in sorted(self.sources, key=str)),
            shelf_citers=len(self.citers),
            intents=tuple(sorted(self.intents)),
            cited_by_count=self.cited_by_count,
            year=self.year,
            similarity=self.similarity,
        )


def aliases(
    *, openalex_id: str | None, doi: str | None, arxiv_id: str | None, title: str | None
) -> list[str]:
    """Every key a work is known by, strongest first: OpenAlex id, DOI, arXiv id, title."""
    keys = [
        openalex_id or "",
        f"doi:{doi.lower()}" if doi else "",
        f"arxiv:{arxiv_id}" if arxiv_id else "",
        f"title:{t}" if (t := title_key(title or "")) else "",
    ]
    return [k for k in keys if k]


class Pool:
    """Entries by any alias, so one work reached by id in one place and by title in another
    is a single candidate."""

    def __init__(self) -> None:
        self.entries: dict[str, Entry] = {}
        self._aliases: dict[str, Entry] = {}

    def get(self, *, title: str, openalex_id: str | None = None, doi: str | None = None,
            arxiv_id: str | None = None) -> Entry | None:  # fmt: skip
        keys = aliases(openalex_id=openalex_id, doi=doi, arxiv_id=arxiv_id, title=title)
        if not keys:
            return None
        entry = next((self._aliases[k] for k in keys if k in self._aliases), None)
        if entry is None:
            entry = Entry(key=keys[0], title=title)
            self.entries[entry.key] = entry
        entry.openalex_id = entry.openalex_id or openalex_id
        entry.doi = entry.doi or doi
        entry.arxiv_id = entry.arxiv_id or arxiv_id
        for key in keys:
            self._aliases.setdefault(key, entry)
        return entry

    def add_work(self, work: Work, kind: str, document_id: uuid.UUID) -> Entry | None:
        entry = self.get(
            title=work.title, openalex_id=work.openalex_id, doi=work.doi, arxiv_id=work.arxiv_id
        )
        if entry is not None:
            entry.absorb(work)
            entry.sources.add((kind, document_id))
        return entry
