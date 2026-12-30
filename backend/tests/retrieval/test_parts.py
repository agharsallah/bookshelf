"""Long artifacts are indexed, found and quoted in parts."""

from typing import Any

from qdrant_client import QdrantClient
from sqlmodel import Session, select

from app.distillation.domain.render_markdown import body_blocks
from app.distillation.domain.vocabulary import ArtifactType
from app.jobs.vocabulary import JobKind
from app.models import Artifact, Job
from app.retrieval.application import search
from app.retrieval.application.evidence import gather
from app.retrieval.application.indexing import index_document
from app.retrieval.application.layout import queue_rebuild_if_outdated
from app.retrieval.application.router import QueryRouter
from app.retrieval.domain.evidence import DISTILLATION_CHARS
from app.retrieval.domain.parts import PART_WORDS, block_text, parts_of
from app.retrieval.infrastructure.embedding import FakeEmbedder
from app.schemas.search import SearchRequest
from tests.api.factories import make_artifact
from tests.retrieval.conftest import Shelf, para

FILLER = "The chapter keeps going with ordinary prose about nothing in particular."


def _heading(text: str) -> dict[str, Any]:
    return {"type": "heading", "level": 3, "text": text}


def _long_body(tail: str) -> dict[str, Any]:
    """About 900 words, with `tail` in the last paragraph."""
    blocks = [_heading("Opening"), *[para(FILLER * 5, "ch01/s01/p001") for _ in range(16)]]
    return {"blocks": [*blocks, _heading("Ending"), para(tail, "ch01/s01/p002")]}


def test_a_short_body_is_one_part() -> None:
    body = {"blocks": [_heading("Stocks"), para("A stock remembers flows.")]}
    parts = parts_of(body)
    assert [(p.text, p.first, p.last) for p in parts] == [
        ("Stocks\nA stock remembers flows.", 0, 1)
    ]


def test_parts_fit_the_model_and_lose_nothing() -> None:
    body = _long_body("Zebras close the chapter.")
    parts = parts_of(body)

    assert len(parts) > 2
    assert all(len(p.text.split()) <= PART_WORDS + 1 for p in parts)
    joined = "\n".join(p.text for p in parts)
    for block in body_blocks(body):
        assert block_text(block) in joined
    # A part that starts mid-section says which section it is in.
    assert parts[1].text.startswith("Opening\n")


def test_one_huge_paragraph_is_cut_too() -> None:
    parts = parts_of({"blocks": [para("word " * 1000)]})
    assert sum(len(p.text.split()) for p in parts) == 1000
    assert max(len(p.text.split()) for p in parts) <= PART_WORDS


def test_a_body_without_text_has_no_parts() -> None:
    assert parts_of({"blocks": []}) == []


def _with_long_note(session: Session, shelf: Shelf, embedder: FakeEmbedder) -> Artifact:
    artifact = make_artifact(
        session,
        shelf.meadows,
        anchor="ch01",
        type=ArtifactType.CHAPTER_DISTILLATION,
        body=_long_body("Zebras migrate across savannah grasslands."),
    )
    index_document(session, shelf.meadows, embedder=embedder)
    return artifact


def test_the_end_of_a_long_note_is_found_quoted_and_counted_once(
    session: Session, shelf: Shelf, embedder: FakeEmbedder, collections: QdrantClient
) -> None:
    artifact = _with_long_note(session, shelf, embedder)

    request = SearchRequest(query="zebras migrate savannah grasslands", mode="discovery")
    outcome = search.run(session, request, router=QueryRouter(), embedder=embedder)

    hits = [h for g in outcome.response.groups for h in g.hits if h.artifact_id == artifact.id]
    assert len(hits) == 1
    assert hits[0].part == len(parts_of(artifact.body)) - 1

    item = next(
        i for i in gather(session, outcome.response).items
        if i.kind == "distillation" and i.anchor == "ch01"
    )  # fmt: skip
    assert "Zebras migrate across savannah grasslands. [meadows-systems:ch01/s01/p002]" in item.text
    assert len(item.text) <= DISTILLATION_CHARS


def test_parts_of_a_shortened_note_leave_the_index(
    session: Session, shelf: Shelf, embedder: FakeEmbedder, collections: QdrantClient
) -> None:
    artifact = _with_long_note(session, shelf, embedder)
    extra = len(parts_of(artifact.body)) - 1
    artifact.body = {"blocks": [para("Short now.")]}
    session.add(artifact)
    session.commit()

    counts = index_document(session, shelf.meadows, embedder=embedder)

    assert counts["distillations"]["deleted"] == extra
    assert counts["distillations"]["embedded"] == 1


def test_a_new_index_layout_queues_one_rebuild(session: Session, shelf: Shelf) -> None:
    assert queue_rebuild_if_outdated(session) is True
    assert queue_rebuild_if_outdated(session) is False
    jobs = session.exec(select(Job).where(Job.kind == JobKind.EMBED)).all()
    assert [j.document_id for j in jobs] == [None]


def test_an_empty_library_needs_no_rebuild(session: Session) -> None:
    assert queue_rebuild_if_outdated(session) is False
