"""Goals and gaps steer what is picked and what is said about it (docs/DISCOVERY.md §12)."""

import json
from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.discovery.application.connections import connect
from app.discovery.application.gaps import open_gaps
from app.discovery.domain.explain import explain
from app.discovery.domain.focus import FocusKind, Gap, focuses
from app.discovery.domain.interests import DEFAULT_INTERESTS, Interests
from app.discovery.domain.paper import PaperFacts, Signals
from app.discovery.domain.scoring import PoolStats, Similarity, relevance_of, score
from app.discovery.domain.vocabulary import AnswerVerdict, DiscoveryTrack, QuestionKind
from app.distillation.application.model_runner import FakeRunner, OutputError
from app.distillation.domain.vocabulary import ArtifactType
from app.library.domain.vocabulary import NodeKind
from app.models import DiscoveryAnswer
from app.models.paper import Claim
from app.papers.domain.vocabulary import ClaimKind, ClaimStrength
from app.retrieval.infrastructure.embedding import FakeEmbedder
from tests.api.factories import make_artifact, make_document, make_node
from tests.discovery.factories import OVERVIEW, make_paper, make_pick, make_run, save
from tests.discovery.test_write import shown

TODAY = date(2026, 12, 24)
GOAL = {"title": "Support agent", "detail": "An agent that answers tickets."}


def interests(**changes) -> Interests:
    return Interests.model_validate(DEFAULT_INTERESTS.model_dump() | {"goals": [GOAL]} | changes)


def facts(paper) -> PaperFacts:
    return PaperFacts(
        id=paper.id, title=paper.title, published_on=TODAY, first_seen_on=TODAY,
        abstract="", authors=(), categories=(), topics=(), sources=(), venue=None,
        peer_reviewed=False, on_arxiv=True, is_survey=False, has_code=False, signals=Signals(),
        grades=None,
    )  # fmt: skip


def test_a_goal_cannot_share_a_name_with_a_topic():
    with pytest.raises(ValidationError, match="name of another goal or of a topic"):
        interests(goals=[{"title": "llm  Agents"}])


def test_settings_stored_before_goals_existed_still_load():
    stored = DEFAULT_INTERESTS.model_dump(mode="json")
    del stored["goals"]
    assert Interests.model_validate(stored).goals == ()


def test_the_goal_is_the_reason_even_when_a_topic_is_closer(session):
    paper = facts(make_paper(session))
    near = Similarity(topics={"LLM agents": 0.82, "Support agent": 0.76})

    relevance = relevance_of(paper, interests(), near)

    assert (relevance.topic, relevance.kind) == ("Support agent", FocusKind.GOAL)
    assert relevance.strength == pytest.approx(1.0)  # still the best match


def test_a_paper_for_a_goal_outranks_an_equal_one_on_a_topic(session):
    paper = facts(make_paper(session))
    pool = PoolStats.of([paper], TODAY)

    def ranked(name):
        near = Similarity(topics={name: 0.76})
        return score(paper, DiscoveryTrack.NEW, interests(), pool, today=TODAY, similarity=near)

    topic, goal, gap = (ranked(n) for n in ("LLM agents", "Support agent", "tool errors"))
    assert goal.score > topic.score and gap.score == goal.score
    assert explain(goal, today=TODAY)[0] == "May help with your goal Support agent"
    assert explain(gap, today=TODAY)[0] == "Explains what you were missing: tool errors"


def test_a_gap_named_like_a_topic_is_not_compared_twice():
    wanted = focuses(interests(), [Gap("llm agents", "x"), Gap("tool errors", "y")])
    assert [f.name for f in wanted if f.kind is FocusKind.GAP] == ["tool errors"]


def answered(session, paper, verdict, concept, days_ago=0):
    gap = None if verdict is AnswerVerdict.KNEW else {"concept": concept, "text": "Why."}
    when = datetime.now(UTC) - timedelta(days=days_ago)
    row = DiscoveryAnswer(
        paper_id=paper.id, kind=QuestionKind.RECALL, source_key="overview", question="q",
        expected="e", answer="a", verdict=verdict, gap=gap, created_at=when,
    )  # fmt: skip
    return save(session, row)


def test_a_gap_closes_when_you_answer_well_and_fades_with_time(session):
    first, second, old = (make_paper(session, t) for t in ("One", "Two", "Three"))
    answered(session, first, AnswerVerdict.MISSED, "tool errors", days_ago=5)
    answered(session, second, AnswerVerdict.PARTLY, "reranking", days_ago=4)
    answered(session, old, AnswerVerdict.MISSED, "attention", days_ago=60)
    assert [g.concept for g in open_gaps(session)] == ["reranking", "tool errors"]

    answered(session, first, AnswerVerdict.KNEW, "")
    assert [g.concept for g in open_gaps(session)] == ["reranking"]


# --- What a paper changes for you ----------------------------------------------------


@pytest.fixture
def shelf(session):
    """A claim, a chapter summary and an earlier digest's paper about agent errors, and a chapter
    about bread."""
    book = make_document(session, slug="agents-book", title="Agents Book")
    node = make_node(session, book, "ch01", NodeKind.CHAPTER, ordinal=1, heading="Errors")
    bread = make_node(session, book, "ch02", NodeKind.CHAPTER, ordinal=2, heading="Bread")

    def summary(anchor, text):
        spans = [{"text": text, "cites": [anchor]}]
        body = {"blocks": [{"type": "paragraph", "spans": spans}]}
        return make_artifact(
            session, book, anchor=anchor, type=ArtifactType.CHAPTER_SUMMARY, body=body
        )

    made = summary(node.anchor, "coding agents ignore tool errors in failed runs")
    summary(bread.anchor, "sourdough needs flour water salt and patience")
    claim = Claim(
        document_id=book.id, artifact_id=made.id, key="C1", kind=ClaimKind.RESULT,
        strength=ClaimStrength.MEASURED, evidence=["ch01/p001"],
        text="agents recover from tool errors in failed runs",
    )  # fmt: skip
    save(session, claim)
    return book


def relating(session):
    overview = OVERVIEW | {"takeaway": "coding agents ignore tool errors in failed runs"}
    return make_paper(session, "agents tool errors", overview=overview)


def reply(*relations, try_this=None):
    out = [{"id": i, "relation": r, "text": f"This paper {r} it, plainly."} for i, r in relations]
    return json.dumps({"relations": out, "try_this": try_this})


def test_a_paper_is_related_to_what_is_near_it_on_the_shelf(session, shelf):
    paper = relating(session)
    tried = {"goal": "Support agent", "text": "Show the last error to the agent again."}
    runner = FakeRunner(reply(("K1", "contradicts"), try_this=tried))

    connect(session, paper, interests(), embedder=FakeEmbedder(), runner=runner)

    given = shown(runner.calls[0])
    assert {k["kind"] for k in given["known"]} == {"claim", "chapter"}
    assert not any("sourdough" in k["text"] for k in given["known"])
    (relation,) = paper.connections["relations"]
    known = relation["known"]
    assert (relation["relation"], known["slug"]) == ("contradicts", "agents-book")
    assert known["text"] == given["known"][0]["text"]
    assert paper.connections["try_this"] == tried


@pytest.mark.parametrize(
    "bad",
    [
        reply(("K9", "supports")),
        reply(("K1", "supports"), ("K1", "extends")),
        reply(try_this={"goal": "Another goal", "text": "Do something about it now."}),
    ],
)
def test_an_invented_source_or_goal_is_refused(session, shelf, bad):
    paper = relating(session)
    with pytest.raises(OutputError):
        connect(session, paper, interests(), embedder=FakeEmbedder(), runner=FakeRunner(bad))
    assert paper.connections is None


def test_papers_of_the_same_digest_and_the_papers_own_copy_are_not_news(session):
    run, earlier = make_run(session, TODAY), make_run(session, TODAY - timedelta(days=1))
    paper = relating(session)
    peer = make_paper(session, "peer", overview=paper.overview)
    met = make_paper(session, "met", overview=paper.overview)
    embedder = FakeEmbedder()
    for row, of in ((paper, run), (peer, run), (met, earlier)):
        make_pick(session, of, row, position=0 if row is not peer else 1)
        row.embedding = embedder.dense(["agents tool errors coding agents ignore failed runs"])[0]
        row.embedding_model = embedder.model_id
        save(session, row)
    own = make_document(session, title=paper.title, year=2026, genre="paper")
    node = make_node(session, own, "ch01", NodeKind.CHAPTER, ordinal=1, heading="Us")
    make_artifact(
        session, own, anchor=node.anchor, type=ArtifactType.CHAPTER_SUMMARY,
        body={"blocks": [{"type": "paragraph", "spans": [
            {"text": "coding agents ignore tool errors in failed runs", "cites": ["ch01"]}]}]},
    )  # fmt: skip
    runner = FakeRunner(reply(("K1", "repeats")))

    connect(session, paper, interests(), embedder=embedder, runner=runner, run_id=run.id)

    assert [k["from"] for k in shown(runner.calls[0])["known"]] == ["met"]
    assert paper.connections["relations"][0]["known"]["paper_id"] == str(met.id)


def test_with_nothing_known_and_no_goal_no_model_runs(session):
    paper = relating(session)
    runner = FakeRunner(reply())
    connect(session, paper, DEFAULT_INTERESTS, embedder=FakeEmbedder(), runner=runner)
    assert runner.calls == [] and paper.connections == {"relations": [], "try_this": None}
