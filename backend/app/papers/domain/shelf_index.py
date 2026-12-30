"""Which paper of the shelf a reference or a candidate is, if any."""

import uuid
from dataclasses import dataclass

from app.papers.domain.works import titles_match


@dataclass(frozen=True, slots=True)
class ShelfPaper:
    document_id: uuid.UUID
    title: str
    year: int | None
    openalex_id: str | None
    doi: str | None
    arxiv_id: str | None
    abstract: str | None


@dataclass(frozen=True, slots=True)
class ShelfIndex:
    papers: tuple[ShelfPaper, ...]

    def match(
        self,
        *,
        openalex_id: str | None = None,
        doi: str | None = None,
        arxiv_id: str | None = None,
        title: str | None = None,
        year: int | None = None,
        exclude: uuid.UUID | None = None,
    ) -> uuid.UUID | None:
        """The shelf paper this work is, or None. `exclude`: never match that document."""
        papers = [p for p in self.papers if p.document_id != exclude]
        for paper in papers:
            if (
                (openalex_id and paper.openalex_id == openalex_id)
                or (doi and paper.doi and paper.doi.lower() == doi.lower())
                or (arxiv_id and paper.arxiv_id == arxiv_id)
            ):
                return paper.document_id
        if title:
            for paper in papers:
                if _years_agree(year, paper.year) and titles_match(title, paper.title):
                    return paper.document_id
        return None

    def by_id(self, document_id: uuid.UUID) -> ShelfPaper | None:
        return next((p for p in self.papers if p.document_id == document_id), None)


def _years_agree(a: int | None, b: int | None) -> bool:
    return a is None or b is None or abs(a - b) <= 1
