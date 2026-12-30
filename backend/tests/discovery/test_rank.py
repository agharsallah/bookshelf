"""The rank stage on stored papers: what is delivered, once, with its counts and reasons."""

import itertools
import math
from datetime import date, datetime, timedelta
from hashlib import sha256

import pytest
from sqlalchemy import event
from sqlmodel import Session, select

from app.db.session import engine
from app.discovery.application import paper_vectors, pool, rank, runs
from app.discovery.domain.interests import DEFAULT_INTERESTS
from app.discovery.domain.vocabulary import (
    DiscoveryFeedbackKind,
    DiscoverySource,
    DiscoveryStage,
    DiscoveryTrack,
)
from app.jobs.vocabulary import JobKind
from app.library.domain.vocabulary import DocumentKind, Genre
from app.models import (
    DiscoveryFeedback,
    DiscoveryPaper,
    DiscoveryPick,
    Document,
    Job,
    PaperMeta,
    PaperRating,
)
from app.papers.domain.works import title_key
from app.retrieval.infrastructure.embedding import FakeEmbedder
from tests.conftest import idle_transactions
from tests.discovery.factories import make_paper, make_pick, make_run, make_signal, save

TODAY = date(2026, 12, 23)
OLD_RUN = TODAY - timedelta(days=40)
GRADES = {"novelty": 4, "evidence": 4, "usefulness": 4, "clarity": 4, "note": "Solid.",
          "is_survey": False}  # fmt: skip


class Axes(FakeEmbedder):
    """Texts about agents are close to the topic "LLM agents" and to nothing else; every
    text has a direction of its own, so no two papers are near-duplicates."""

    def __init__(self):
        super().__init__()
        self._own = itertools.count(2)
        self.idle = 0

    def dense(self, texts):
        self.idle = max(self.idle, idle_transactions())
        return super().dense(texts)

    def _vector(self, text):
        out = [0.0] * self.dense_dim
        if text.startswith("LLM agents."):
            return [1.0, *out[1:]]
        close = 0.80 if "agent" in text.lower() else 0.30
        out[0], out[next(self._own)] = close, math.sqrt(1 - close**2)
        return out


@pytest.fixture
def embedder():
    return Axes()


@pytest.fixture(autouse=True)
def graded(monkeypatch):
    """`triage` gives every paper good grades; returns the papers of each call."""
    calls = []

    def triage(session, papers, interests, *, runner, activity=None):
        calls.append([p.id for p in papers])
        for paper in papers:
            paper.triage = GRADES
            session.add(paper)
        session.commit()
        return 100

    monkeypatch.setattr(rank, "triage", triage)
    return calls


def interests(**changes):
    changes = {"new_per_run": 2, "proven_per_run": 1, "wildcard": False} | changes
    return DEFAULT_INTERESTS.model_copy(update=changes).model_dump(mode="json")


def start(session, day=TODAY, sequence=0, counts=None, **changes):
    return make_run(session, day, sequence, stage=DiscoveryStage.RANK,
                    interests=interests(**changes), counts=counts or {})  # fmt: skip


def run_rank(session, run, embedder):
    return rank.run_rank(session, run, embedder=embedder, runner=None)


def finish(session, run):
    runs.advance(session, run, DiscoveryStage.DONE)


def picks(session, run):
    query = select(DiscoveryPick).where(DiscoveryPick.run_id == run.id)
    return session.exec(query.order_by(DiscoveryPick.position)).all()


def titles(session, run):
    return [session.get(DiscoveryPaper, p.paper_id).title for p in picks(session, run)]


def new_paper(session, title, upvotes=None, **fields):
    paper = make_paper(session, title, **fields)
    if upvotes is not None:
        make_signal(session, paper, source=DiscoverySource.HUGGINGFACE, upvotes=upvotes)
    return paper


def shelve(session, title):
    fields = {
        "kind": DocumentKind.PDF,
        "genre": Genre.PAPER,
        "slug": title_key(title).replace(" ", "-"),
    }
    return save(
        session,
        Document(
            title=title, sha256=sha256(title.encode()).hexdigest(), source_path="a.pdf", **fields
        ),
    )


def cited_paper(session, title, citations, **fields):
    fields = {"published_on": date(2026, 9, 15), "sources": ["openalex"]} | fields
    paper = make_paper(session, title, **fields)
    make_signal(session, paper, citations=citations, citation_percentile=0.99)
    return paper


def test_runs_in_a_row_never_repeat_a_paper_and_each_gives_the_next_best(session, embedder):
    for n in range(8):
        new_paper(session, f"Agent paper {n}", upvotes=100 - 10 * n)
    for n in range(4):
        cited_paper(session, f"Cited agent paper {n}", 300 - 60 * n)
    digests = []
    for day, sequence in ((TODAY, 0), (TODAY, 1), (TODAY + timedelta(days=1), 0)):
        run = start(session, day, sequence)
        run_rank(session, run, embedder)
        digests.append(titles(session, run))
        finish(session, run)

    assert digests == [
        ["Agent paper 0", "Agent paper 1", "Cited agent paper 0"],
        ["Agent paper 2", "Agent paper 3", "Cited agent paper 1"],
        ["Agent paper 4", "Agent paper 5", "Cited agent paper 2"],
    ]


def test_a_paper_delivered_as_new_does_not_come_back_as_proven(session, embedder):
    paper = new_paper(session, "Agent paper", upvotes=50)
    first = start(session)
    run_rank(session, first, embedder)
    assert [p.track for p in picks(session, first)] == [DiscoveryTrack.NEW]
    finish(session, first)

    make_signal(session, paper, observed_on=date(2027, 3, 20), citations=400)
    later = start(session, date(2027, 3, 22))
    run_rank(session, later, embedder)

    assert picks(session, later) == []
    assert later.counts["rejected"] == {"delivered": 1}
    assert later.stage is DiscoveryStage.WRITE


def test_picks_counts_shortlist_and_the_next_job_are_stored(session, embedder):
    make_run(session, OLD_RUN)
    best = new_paper(session, "Agent paper", upvotes=90, code_url="https://github.com/a/b")
    new_paper(session, "Second agent paper", upvotes=10)
    new_paper(session, "Agents without abstract", abstract=None)
    collected = {"found": 9, "new": 4, "collected": {"arxiv_through": "2026-12-22"}}
    run = start(session, counts=collected, new_per_run=1, proven_per_run=0)

    result, tokens = run_rank(session, run, embedder)
    session.expire_all()

    [pick] = picks(session, run)
    assert (pick.paper_id, pick.position, pick.wildcard) == (best.id, 0, False)
    assert pick.score == pytest.approx(sum(pick.score_parts.values()), abs=1e-5)
    assert pick.score_parts["triage"] > 0
    assert pick.why[0] == "Matches your topic LLM agents"
    counts = dict(run.counts)
    assert counts.pop("activity")["step"]["key"] == "choosing"
    assert counts == collected | {
        "eligible": 2, "triaged": 2, "picked": 1, "rejected": {"no_abstract": 1},
    }  # fmt: skip
    [item] = run.shortlist
    assert (item["title"], item["track"], item["reason"]) == (
        "Second agent paper", "new", "Other papers scored higher",
    )  # fmt: skip
    assert run.stage is DiscoveryStage.WRITE
    assert session.get(Job, run.job_id).kind == JobKind.DISCOVERY_WRITE
    assert (result["picked"], tokens) == (1, 100)


def test_a_day_without_papers_still_moves_on(session, embedder, graded):
    run = start(session)
    result, tokens = run_rank(session, run, embedder)
    assert (run.stage, result["picked"], tokens) == (DiscoveryStage.WRITE, 0, None)
    assert graded == [] and run.shortlist == []


def test_a_repeated_job_adds_nothing(session, embedder):
    new_paper(session, "Agent paper", upvotes=5)
    new_paper(session, "Other agent paper", upvotes=5)
    run = start(session, new_per_run=1, proven_per_run=0)
    run_rank(session, run, embedder)
    before = [p.id for p in picks(session, run)]
    result, _ = run_rank(session, run, embedder)  # the same job, run a second time
    assert "skipped" in result
    assert [p.id for p in picks(session, run)] == before


@pytest.mark.parametrize("seen", [True, False], ids=["seen before", "only at the insert"])
def test_a_paper_delivered_meanwhile_gives_its_place_to_the_next(
    session, embedder, monkeypatch, seen
):
    taken = new_paper(session, "Agent paper", upvotes=90)
    new_paper(session, "Next agent paper", upvotes=50)
    other = make_run(session, TODAY, 1)
    grade = rank.triage

    def triage_while_another_run_delivers(session, papers, interests, *, runner, activity=None):
        make_pick(session, other, taken)
        return grade(session, papers, interests, runner=runner)

    monkeypatch.setattr(rank, "triage", triage_while_another_run_delivers)
    if not seen:
        monkeypatch.setattr(pool, "settled", lambda session: (set(), set()))
    run = start(session, new_per_run=1, proven_per_run=0)
    run_rank(session, run, embedder)
    assert titles(session, run) == ["Next agent paper"]


def test_the_first_run_looks_back_a_month_and_later_ones_two_weeks(session, embedder):
    seen = datetime.now().astimezone() - timedelta(days=400)
    new_paper(session, "Agent paper", published_on=date(2026, 11, 28), first_seen_at=seen)
    first = start(session)
    result, _ = run_rank(session, first, embedder)
    assert result["eligible"] == 1

    make_run(session, OLD_RUN)
    second = start(session, sequence=1)
    session.delete(picks(session, first)[0])
    session.commit()
    result, _ = run_rank(session, second, embedder)
    assert result["eligible"] == 0


def test_papers_on_the_shelf_are_out_by_id_or_by_a_close_title(session, embedder):
    by_id = new_paper(session, "Agents that remember")
    new_paper(session, "Planning agents: a study")
    new_paper(session, "Unrelated agent paper")
    document = shelve(session, "Another name")
    save(session, PaperMeta(document_id=document.id, arxiv_id=by_id.arxiv_id))
    shelve(session, "Planning Agents - A Study")
    run = start(session)
    run_rank(session, run, embedder)
    assert titles(session, run) == ["Unrelated agent paper"]
    assert run.counts["rejected"] == {"on_shelf": 2}


def test_dismissed_and_blocked_papers_are_out(session, embedder):
    dismissed = new_paper(session, "Agent paper")
    save(session, DiscoveryFeedback(paper_id=dismissed.id, kind=DiscoveryFeedbackKind.DISMISS))
    new_paper(session, "Medical agent paper")
    run = start(session, block_keywords=("medical",))
    run_rank(session, run, embedder)
    assert picks(session, run) == []
    assert run.counts["rejected"] == {"blocked_keyword": 1, "dismissed": 1}


def test_a_strong_paper_outside_the_topics_is_the_marked_wildcard(session, embedder):
    for n in range(3):
        new_paper(session, f"Agent paper {n}", upvotes=5)
    new_paper(session, "Protein folding", upvotes=500, published_on=TODAY)
    run = start(session, wildcard=True, proven_per_run=0)
    run_rank(session, run, embedder)
    assert titles(session, run)[-1] == "Protein folding"
    assert [p.wildcard for p in picks(session, run)] == [False, True]


def test_papers_are_embedded_once_without_an_open_transaction(session, embedder):
    paper = new_paper(session, "Agent paper", topics=["Set by a source"])
    new_paper(session, "Protein folding")
    run = start(session, new_per_run=1, proven_per_run=0)
    run_rank(session, run, embedder)
    session.expire_all()
    assert paper.embedding_model == embedder.model_id
    assert paper.topics == ["Set by a source", "LLM agents"]
    assert embedder.idle == 0

    finish(session, run)
    embedder.dense_calls.clear()
    run_rank(session, start(session, sequence=1), embedder)
    assert not [t for t in embedder.dense_calls if "paper" in t or "Protein" in t]


@pytest.mark.parametrize(
    "stored",
    [{"embedding": [1.0, 0.0], "embedding_model": "old"}, {"embedding_model": Axes().model_id}],
    ids=["another model", "cleared"],
)
def test_a_vector_that_is_not_usable_is_made_again(session, embedder, stored):
    paper = new_paper(session, "Agent paper", **stored)
    run_rank(session, start(session), embedder)
    session.expire_all()
    assert paper.embedding_model == embedder.model_id and len(paper.embedding) == 384


def test_a_paper_merged_away_while_embedding_does_not_stop_the_run(session):
    kept = new_paper(session, "Agent paper")
    gone = new_paper(session, "Same agent paper")

    class Merging(Axes):
        def dense(self, texts):
            with Session(engine) as other:
                if row := other.get(DiscoveryPaper, gone_id):
                    other.delete(row)
                    other.commit()
            return super().dense(texts)

    gone_id = gone.id
    run = start(session)
    run_rank(session, run, Merging())
    assert [p.paper_id for p in picks(session, run)] == [kept.id]


def test_papers_over_the_embedding_limit_wait_and_are_counted(session, embedder, monkeypatch):
    """Not compared yet is not "outside your topics": it must not become the wildcard."""
    monkeypatch.setattr(paper_vectors, "MAX_EMBEDDED", 1)
    noticed = new_paper(session, "Agent paper", upvotes=50)
    later = new_paper(session, "Quiet agent paper", upvotes=40)
    run = start(session, wildcard=True)
    run_rank(session, run, embedder)
    session.expire_all()
    assert noticed.embedding is not None and later.embedding is None
    assert titles(session, run) == ["Agent paper"]
    assert (run.counts["eligible"], run.counts["rejected"]) == (1, {"waiting": 1})
    finish(session, run)

    tomorrow = start(session, TODAY + timedelta(days=1))
    run_rank(session, tomorrow, embedder)
    assert titles(session, tomorrow) == ["Quiet agent paper"]


class Near(Axes):
    """Papers named "twin" share a direction, next to what you liked."""

    def _vector(self, text):
        if "twin" not in text.lower():
            return super()._vector(text)
        return [0.80, 0.60, *[0.0] * (self.dense_dim - 2)]


@pytest.mark.parametrize("source", ["saved", "rated"])
def test_papers_close_to_what_you_liked_come_first(session, source):
    if source == "saved":
        liked = new_paper(session, "Liked twin agent", published_on=date(2025, 1, 1))
        save(session, DiscoveryFeedback(paper_id=liked.id, kind=DiscoveryFeedbackKind.SAVE))
    else:
        document = shelve(session, "Liked twin agent")
        save(session, PaperRating(document_id=document.id, stars=5))
    new_paper(session, "Agent paper")
    twin = new_paper(session, "Twin agent that is new")
    run = start(session, new_per_run=1, proven_per_run=0)
    run_rank(session, run, Near())
    [pick] = picks(session, run)
    assert pick.paper_id == twin.id and pick.score_parts["affinity"] > 0
    assert "Close to papers you liked" in pick.why


def test_a_big_pool_takes_a_fixed_number_of_queries(session, embedder):
    def queries(sequence):
        seen = []
        listener = lambda *args: seen.append(args[2])  # noqa: E731
        event.listen(engine, "before_cursor_execute", listener)
        try:
            run_rank(session, start(session, sequence=sequence, new_per_run=0), embedder)
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        return len(seen)

    for n in range(3):
        cited_paper(session, f"Agent paper {n}", 1)
    few = queries(0)
    for n in range(3, 40):
        cited_paper(session, f"Agent paper {n}", 1)
    assert queries(1) <= few + 45  # the fake triage writes each graded paper
