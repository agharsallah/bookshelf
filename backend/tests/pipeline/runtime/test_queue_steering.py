"""Steering the queue: kinds that go first, wait or are skipped, and books that go first."""

import uuid

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.jobs import queue
from app.jobs.queue_controls import QueueControls, set_queue_controls
from app.jobs.queue_listing import positions
from app.jobs.registry import HandlerResult, JobContext
from app.jobs.spec import JobSpec
from app.jobs.vocabulary import JobKind, JobState
from app.jobs.worker import Worker
from app.library.domain.vocabulary import DocumentStatus
from app.models import Document, Job
from tests.conftest import AUTH
from tests.pipeline.runtime.conftest import add_document

URL = "/api/v1/jobs/queue"


def enqueue(
    session: Session, kind: JobKind, anchor: str, *, doc: Document | None = None, priority: int
) -> Job:
    spec = JobSpec(kind=kind, anchor=anchor, document_id=doc.id if doc else None, priority=priority)
    job = queue.enqueue(session, spec)
    assert job is not None
    return job


def steer(session: Session, **values: object) -> None:
    set_queue_controls(session, QueueControls(**values))  # type: ignore[arg-type]


def claimed_anchors(session: Session) -> list[str | None]:
    anchors = []
    while (job := queue.claim(session)) is not None:
        anchors.append(job.anchor)
    return anchors


def test_a_kind_set_first_goes_before_work_the_pipeline_ranks_higher(session: Session):
    enqueue(session, JobKind.DESCRIBE_FIGURE, "figure", priority=40)
    enqueue(session, JobKind.EMBED, "embed", priority=110)
    steer(session, kinds={JobKind.EMBED: "first"})

    assert claimed_anchors(session) == ["embed", "figure"]


def test_a_first_book_goes_first_and_a_first_kind_of_it_before_either(session: Session):
    shelf, wanted = add_document(session, slug="shelf"), add_document(session, slug="wanted")
    enqueue(session, JobKind.DESCRIBE_FIGURE, "other book", doc=shelf, priority=40)
    enqueue(session, JobKind.EMBED, "first kind only", doc=shelf, priority=110)
    enqueue(session, JobKind.SUMMARIZE, "first book only", doc=wanted, priority=60)
    enqueue(session, JobKind.EMBED, "both", doc=wanted, priority=110)
    steer(session, kinds={JobKind.EMBED: "first"}, first_documents=(wanted.id,))

    order = claimed_anchors(session)

    assert order[0] == "both"
    assert order[-1] == "other book"
    assert positions(session) == {}  # all claimed


def test_a_held_kind_waits_last_in_line_until_a_person_runs_one_now(session: Session):
    held = enqueue(session, JobKind.DESCRIBE_FIGURE, "figure", priority=40)
    other = enqueue(session, JobKind.SUMMARIZE, "summary", priority=60)
    steer(session, kinds={JobKind.DESCRIBE_FIGURE: "hold"})

    assert positions(session) == {other.id: 1, held.id: 2}
    assert queue.claim(session) == other
    assert queue.claim(session) is None

    queue.run_now(session, held.id)
    assert queue.claim(session) == held


def test_a_skipped_kind_is_dropped_without_running_and_ignores_the_cap(session: Session):
    figure = enqueue(session, JobKind.DESCRIBE_FIGURE, "figure", priority=40)
    steer(session, kinds={JobKind.DESCRIBE_FIGURE: "skip"}, max_running=1)
    running = enqueue(session, JobKind.EXPORT, "busy", priority=10)
    assert queue.claim(session, [JobKind.EXPORT]) == running  # the one capped slot is taken
    ran: list[str] = []
    done: list[tuple[JobState, str | None]] = []

    def describe(ctx: JobContext) -> HandlerResult:
        ran.append(ctx.job.anchor or "")
        return HandlerResult()

    worker = Worker(concurrency=1, poll_seconds=0.01, handlers={JobKind.DESCRIBE_FIGURE: describe},
                    on_done=lambda _db, job: done.append((job.state, job.error)))  # fmt: skip
    worker.run(once=True)

    session.refresh(figure)
    assert ran == []
    assert (figure.state, figure.error) == (JobState.SKIPPED, queue.TURNED_OFF)
    assert done == [(JobState.SKIPPED, queue.TURNED_OFF)]


def test_skipping_the_last_figure_releases_the_section_notes(session: Session, book: Document):
    book.status = DocumentStatus.ENRICHING
    session.add(book)
    session.commit()
    code = queue.enqueue(session, JobSpec(kind=JobKind.EXPLAIN_CODE, document_id=book.id,
                                          anchor="ch02/c001"))  # fmt: skip
    assert code is not None
    queue.complete(session, code)
    figure = queue.enqueue(session, JobSpec(kind=JobKind.DESCRIBE_FIGURE, document_id=book.id,
                                            anchor="ch01/s01/f001"))  # fmt: skip
    assert figure is not None
    steer(session, kinds={JobKind.DESCRIBE_FIGURE: "skip"})

    Worker(concurrency=1, poll_seconds=0.01, handlers={JobKind.DESCRIBE_FIGURE: lambda _c: None},
           only=[JobKind.DESCRIBE_FIGURE]).run(once=True)  # type: ignore[dict-item]  # fmt: skip

    notes = session.exec(select(Job).where(Job.kind == JobKind.DISTIL_SECTION)).all()
    assert sorted(j.anchor or "" for j in notes) == ["ch01/s01", "ch01/s02", "ch02"]


def test_the_api_merges_kind_modes_and_says_which_kinds_may_be_skipped(
    session: Session, client: TestClient
):
    enqueue(session, JobKind.DESCRIBE_FIGURE, "a", priority=40)
    enqueue(session, JobKind.DESCRIBE_FIGURE, "b", priority=40)

    client.patch(URL, json={"kinds": {"embed": "first", "describe_figure": "skip"}}, headers=AUTH)
    status = client.patch(URL, json={"kinds": {"embed": None}}, headers=AUTH).json()

    assert status["kinds"] == {"describe_figure": "skip"}
    assert "describe_figure" in status["skippable_kinds"]
    assert "embed" not in status["skippable_kinds"]
    assert status["queued_kinds"] == {"describe_figure": 2}


def test_the_api_refuses_to_skip_a_kind_its_stage_waits_for(client: TestClient):
    response = client.patch(URL, json={"kinds": {"embed": "skip"}}, headers=AUTH)

    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "kinds.embed"


def test_the_api_sets_the_first_books_and_refuses_unknown_ones(
    session: Session, client: TestClient
):
    wanted = add_document(session, slug="wanted")

    status = client.patch(URL, json={"first_documents": [str(wanted.id)]}, headers=AUTH)
    unknown = client.patch(URL, json={"first_documents": [str(uuid.uuid4())]}, headers=AUTH)
    cleared = client.patch(URL, json={"first_documents": []}, headers=AUTH)

    assert status.json()["first_documents"] == [str(wanted.id)]
    assert unknown.status_code == 422
    assert cleared.json()["first_documents"] == []


def test_a_held_book_waits_last_in_line_until_a_person_runs_one_now(session: Session):
    shelf, held = add_document(session, slug="shelf"), add_document(session, slug="held")
    waiting = enqueue(session, JobKind.DESCRIBE_FIGURE, "held figure", doc=held, priority=40)
    other = enqueue(session, JobKind.SUMMARIZE, "other summary", doc=shelf, priority=60)
    steer(session, held_documents=(held.id,))

    assert positions(session) == {other.id: 1, waiting.id: 2}
    assert queue.claim(session) == other
    assert queue.claim(session) is None

    queue.run_now(session, waiting.id)
    assert queue.claim(session) == waiting


def test_a_focus_runs_only_its_books_and_never_holds_work_a_person_started(session: Session):
    shelf, wanted = add_document(session, slug="shelf"), add_document(session, slug="wanted")
    enqueue(session, JobKind.DESCRIBE_FIGURE, "other book", doc=shelf, priority=40)
    enqueue(session, JobKind.PAPER_WATCH, "no book", priority=100)
    enqueue(session, JobKind.SUMMARIZE, "focused", doc=wanted, priority=60)
    enqueue(session, JobKind.GRADE_RECALL, "recall elsewhere", doc=shelf, priority=50)
    steer(session, focus_documents=(wanted.id,))

    assert sorted(a or "" for a in claimed_anchors(session)) == ["focused", "recall elsewhere"]

    steer(session)  # the focus lifted: everything runs again
    assert sorted(a or "" for a in claimed_anchors(session)) == ["no book", "other book"]


def test_the_api_keeps_a_book_from_being_both_held_and_focused(
    session: Session, client: TestClient
):
    a, b = add_document(session, slug="a"), add_document(session, slug="b")

    client.patch(URL, json={"held_documents": [str(a.id), str(b.id)]}, headers=AUTH)
    focused = client.patch(URL, json={"focus_documents": [str(a.id)]}, headers=AUTH).json()
    held = client.patch(URL, json={"held_documents": [str(a.id)]}, headers=AUTH).json()
    both = client.patch(
        URL, json={"held_documents": [str(b.id)], "focus_documents": [str(b.id)]}, headers=AUTH
    )
    unknown = client.patch(URL, json={"focus_documents": [str(uuid.uuid4())]}, headers=AUTH)

    assert (focused["focus_documents"], focused["held_documents"]) == ([str(a.id)], [str(b.id)])
    assert (held["focus_documents"], held["held_documents"]) == ([], [str(a.id)])
    assert both.status_code == 422
    assert unknown.status_code == 422
    assert unknown.json()["error"]["details"][0]["field"] == "focus_documents"


def test_deleting_a_focused_book_lifts_its_focus(session: Session, client: TestClient):
    gone = add_document(session, slug="gone")
    client.patch(URL, json={"focus_documents": [str(gone.id)]}, headers=AUTH)

    assert client.delete(f"/api/v1/documents/{gone.slug}", headers=AUTH).status_code == 204

    assert client.get(URL).json()["focus_documents"] == []
