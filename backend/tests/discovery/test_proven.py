"""Best of the last months: a ranking of stored papers, without any model."""

from datetime import date

import pytest

from app.discovery.application.proven import best_of
from app.discovery.domain.vocabulary import DiscoveryFeedbackKind, DiscoverySource
from app.models import DiscoveryFeedback
from app.retrieval.infrastructure.embedding import set_embedder
from tests.discovery.factories import make_paper, make_pick, make_run, make_signal, save

TODAY = date(2026, 12, 23)


@pytest.fixture(autouse=True)
def no_embedder():
    set_embedder(None)  # one would have to be loaded, which tests cannot do
    yield
    set_embedder(None)


def cited(session, title, citations, published=date(2026, 9, 15), **fields):
    paper = make_paper(session, title, published_on=published, **fields)
    make_signal(session, paper, citations=citations)
    return paper


def titles(session, papers, **asked):
    asked = {"months": 6, "topic": None, "limit": 20, "offset": 0} | asked
    names = {p.id: p.title for p in papers}
    ranked, total = best_of(session, today=TODAY, **asked)
    return [names[r.paper_id] for r in ranked], total


def test_papers_rank_by_citations_for_their_age_within_the_period(session):
    papers = [
        cited(session, "Older", 100, date(2026, 7, 1)),
        cited(session, "Younger", 100, date(2026, 11, 1)),
        cited(session, "Last spring", 900, date(2026, 4, 1)),
        cited(session, "Never cited", 0),
        make_paper(session, "Unknown citations", published_on=date(2026, 9, 1)),
    ]
    assert titles(session, papers) == (["Younger", "Older"], 2)
    assert titles(session, papers, months=12)[0][0] == "Last spring"
    assert titles(session, papers, months=1) == ([], 0)


def test_delivered_papers_stay_and_dismissed_ones_go(session):
    papers = [cited(session, t, 100) for t in ("Delivered", "Dismissed")]
    make_pick(session, make_run(session, TODAY), papers[0])
    kind = DiscoveryFeedbackKind.DISMISS
    save(session, DiscoveryFeedback(paper_id=papers[1].id, kind=kind))
    assert titles(session, papers) == (["Delivered"], 1)


def test_a_topic_filters_and_a_paper_without_abstract_is_listed(session):
    papers = [
        cited(session, "On agents", 50, topics=["LLM agents"], abstract=None),
        cited(session, "On vision", 90),
    ]
    assert titles(session, papers, topic="llm agents") == (["On agents"], 1)


def test_pages_continue_the_ranking(session):
    papers = [cited(session, f"Paper {n}", 100 - n * 20) for n in range(5)]
    first, second = (
        best_of(session, months=6, topic=None, limit=2, offset=o, today=TODAY)[0] for o in (0, 2)
    )
    assert [r.rank for r in first + second] == [1, 2, 3, 4]
    assert [r.paper_id for r in first + second] == [p.id for p in papers[:4]]
    assert first[0].score == pytest.approx(sum(first[0].parts.values()))


def test_the_newest_citation_count_is_used(session):
    papers = [cited(session, "Rising", 5), cited(session, "Steady", 60)]
    make_signal(session, papers[0], observed_on=date(2026, 12, 23), citations=200)
    make_signal(
        session, papers[0], observed_on=date(2026, 12, 24),
        source=DiscoverySource.HUGGINGFACE, upvotes=3,
    )  # fmt: skip
    assert titles(session, papers)[0] == ["Rising", "Steady"]


def test_stored_vectors_bring_papers_close_to_saved_ones_up(session):
    stored = {"embedding_model": "m"}
    saved = cited(session, "Saved", 1, date(2024, 1, 1), embedding=[1.0, 0.0], **stored)
    save(session, DiscoveryFeedback(paper_id=saved.id, kind=DiscoveryFeedbackKind.SAVE))
    papers = [
        cited(session, "Far", 50, embedding=[0.0, 1.0], **stored),
        cited(session, "Near", 50, embedding=[1.0, 0.1], **stored),
        cited(session, "Not embedded", 50),
    ]
    assert titles(session, papers)[0][0] == "Near"


def test_a_saved_paper_is_not_close_to_itself(session):
    saved = cited(session, "Saved", 50, embedding=[1.0, 0.0], embedding_model="m")
    save(session, DiscoveryFeedback(paper_id=saved.id, kind=DiscoveryFeedbackKind.SAVE))
    [ranked], _ = best_of(session, months=6, topic=None, limit=1, offset=0, today=TODAY)
    assert ranked.parts["affinity"] == 0


def test_a_paper_a_run_graded_does_not_outrank_an_equal_one_it_never_saw(session):
    grades = {"novelty": 5, "evidence": 5, "usefulness": 5, "clarity": 5, "note": ""}
    papers = [cited(session, "Graded", 50, triage=grades), cited(session, "Never graded", 50)]
    ranked, _ = best_of(session, months=6, topic=None, limit=2, offset=0, today=TODAY)
    assert len(papers) == 2 and ranked[0].score == ranked[1].score


def test_a_cited_document_nobody_reviewed_is_not_listed(session):
    alone = cited(session, "Self-published", 300, arxiv_id=None)
    journal = cited(session, "Journal", 30, arxiv_id=None, peer_reviewed=True)
    preprint = cited(session, "Preprint", 20)
    assert titles(session, [alone, journal, preprint]) == (["Journal", "Preprint"], 2)
