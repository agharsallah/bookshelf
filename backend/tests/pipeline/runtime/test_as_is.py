"""Documents added as they are: no job for a model until a person starts the AI steps."""

import pytest
from sqlmodel import Session, select

from app.distillation.application import orchestrator
from app.jobs import queue
from app.jobs.model_free import MODEL_FREE_KINDS
from app.jobs.vocabulary import JobKind, JobState
from app.library.domain.vocabulary import DocumentStatus, Genre
from app.models import Document, Job
from tests.conftest import AUTH
from tests.pipeline.runtime.conftest import BOOK, add_document, add_nodes

ELEMENTS = {
    (JobKind.DESCRIBE_FIGURE, "ch01/s01/f001"),
    (JobKind.EXPLAIN_CODE, "ch02/c001"),
}
SUMMARIES = {(JobKind.SUMMARIZE, "ch01"), (JobKind.SUMMARIZE, "ch02")}


@pytest.fixture
def plain(session: Session) -> Document:
    """A book on the shelf as it is."""
    doc = add_document(session, slug="as-it-is")
    add_nodes(session, doc, BOOK)
    doc.as_is = True
    session.add(doc)
    session.commit()
    return doc


def queued(session: Session) -> set[tuple[JobKind, str | None]]:
    rows = session.exec(select(Job).where(Job.state == JobState.QUEUED)).all()
    return {(j.kind, j.anchor) for j in rows}


def finish(session: Session, job: Job) -> None:
    queue.complete(session, job, state=JobState.DONE)
    orchestrator.on_job_done(session, job)


def only(session: Session, kind: JobKind) -> Job:
    return session.exec(select(Job).where(Job.kind == kind, Job.state == JobState.QUEUED)).one()


def start(api, doc: Document, step: str | None = None):
    body = {"step": step} if step else None
    return api.post(f"/api/v1/documents/{doc.slug}/ai", json=body, headers=AUTH)


def test_a_parsed_book_is_indexed_for_search_and_stops_there(session, plain, make_job):
    finish(session, make_job(JobKind.PARSE, plain))
    assert queued(session) == {(JobKind.EMBED, None)}

    finish(session, only(session, JobKind.EMBED))

    assert queued(session) == set()
    session.refresh(plain)
    assert plain.status is DocumentStatus.INDEXED


def test_a_paper_keeps_only_the_steps_that_need_no_model(session, plain, make_job):
    plain.genre = Genre.PAPER
    session.add(plain)
    session.commit()

    finish(session, make_job(JobKind.PARSE, plain))
    finish(session, only(session, JobKind.PAPER_STRUCTURE))

    kinds = {kind for kind, _ in queued(session)}
    assert kinds == {JobKind.EMBED, JobKind.PAPER_ENRICH}
    assert kinds <= set(MODEL_FREE_KINDS)


@pytest.mark.parametrize(("step", "jobs"), [("explanations", ELEMENTS), ("summaries", SUMMARIES)])
def test_one_step_runs_alone_and_leaves_the_rest_waiting(api, session, plain, step, jobs):
    response = start(api, plain, step)

    assert response.status_code == 200
    assert response.json()["document"]["as_is"] is True
    assert queued(session) == jobs
    for job in session.exec(select(Job)).all():
        finish(session, job)
    assert queued(session) == set()  # no section notes follow on their own


def test_everything_starts_the_pipeline_even_after_the_book_was_indexed(api, session, plain):
    plain.status = DocumentStatus.INDEXED
    session.add(plain)
    session.commit()

    response = start(api, plain)

    assert response.json()["document"]["as_is"] is False
    assert queued(session) == ELEMENTS | SUMMARIES
    session.refresh(plain)
    assert plain.status is DocumentStatus.ENRICHING
    assert start(api, plain).status_code == 409


def test_an_index_that_ends_after_the_start_links_no_concepts(api, session, plain, make_job):
    finish(session, make_job(JobKind.PARSE, plain))
    start(api, plain)

    finish(session, only(session, JobKind.EMBED))

    assert JobKind.LINK_CONCEPTS not in {kind for kind, _ in queued(session)}
    session.refresh(plain)
    assert plain.status is DocumentStatus.ENRICHING


def test_starting_before_the_parse_lets_the_parse_start_the_pipeline(api, session, plain, make_job):
    plain.status = DocumentStatus.PARSING
    session.add(plain)
    session.commit()
    assert start(api, plain, "summaries").status_code == 409

    assert start(api, plain).json()["jobs"] == []

    session.refresh(plain)
    plain.status = DocumentStatus.PARSED
    session.add(plain)
    session.commit()
    finish(session, make_job(JobKind.PARSE, plain))
    assert queued(session) == ELEMENTS | SUMMARIES
