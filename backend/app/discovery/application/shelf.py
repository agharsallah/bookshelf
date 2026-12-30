"""Deep read: a discovery paper becomes a reading candidate and is put on the shelf.

The candidate is the one the rest of Papers uses (`reading_candidates`), so the existing
`paper_fetch` job downloads the PDF and the paper pipeline does the rest.
"""

from sqlmodel import Session

from app.discovery.application.views import ShelfStates
from app.models import DiscoveryPaper, Job, ReadingCandidate
from app.papers.application import candidate_store
from app.papers.application.reading_queue import queue_ingest
from app.papers.domain.vocabulary import CandidateSource, CandidateStatus
from app.shared.errors import ConflictError, InvalidInputError


def deep_read(session: Session, paper: DiscoveryPaper) -> Job:
    """Queue the download, or return the live job that already does it. Commits."""
    state = ShelfStates(session, [paper]).of(paper)
    if state.state == "on_shelf":
        raise ConflictError(
            "This paper is already on the shelf.", details=[{"slug": state.document_slug}]
        )
    if not paper.arxiv_id and not paper.pdf_url:
        raise InvalidInputError("This paper has no open-access PDF to download.")
    candidate = _candidate(session, paper)
    paper.candidate_id = candidate.id
    session.add(paper)
    session.flush()
    return queue_ingest(session, candidate.id)


def _candidate(session: Session, paper: DiscoveryPaper) -> ReadingCandidate:
    """The candidate that is this work, or a new one; queued, so a rebuild keeps it."""
    row = session.get(ReadingCandidate, paper.candidate_id) if paper.candidate_id else None
    if row is None:
        _, index = candidate_store.load_index(session)
        row = index.find(
            title=paper.title,
            openalex_id=paper.openalex_id,
            doi=paper.doi,
            arxiv_id=paper.arxiv_id,
        ) or ReadingCandidate(title=paper.title)
    source = {"kind": CandidateSource.DISCOVERY.value, "document_id": None}
    if source not in row.sources:
        row.sources = [*row.sources, source]
    row.openalex_id = row.openalex_id or paper.openalex_id
    row.doi = row.doi or paper.doi
    row.arxiv_id = row.arxiv_id or paper.arxiv_id
    row.authors = row.authors or list(paper.authors)
    row.year = row.year or paper.published_on.year
    row.venue = row.venue or paper.venue
    row.abstract = row.abstract or paper.abstract
    row.pdf_url = row.pdf_url or paper.pdf_url
    if row.status is not CandidateStatus.INGESTED:
        row.status = CandidateStatus.QUEUED
    session.add(row)
    session.flush()
    return row
