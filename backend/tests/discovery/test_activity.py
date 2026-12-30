"""What the page can say while a run works, and comparisons that are made once."""

from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.discovery.application import activity as activity_module
from app.discovery.application import collect, pool, runs
from app.discovery.application.activity import Activity
from app.discovery.application.paper_vectors import embed_missing
from app.discovery.application.proven import best_of
from app.discovery.domain.focus import focuses
from app.discovery.domain.interests import DEFAULT_INTERESTS, Topic
from app.discovery.domain.paper import PaperFacts
from app.discovery.domain.vocabulary import DiscoverySource, DiscoveryStage, DiscoveryTrigger
from app.distillation.application.model_runner import FakeRunner
from app.models import DiscoveryPaper, DiscoveryRun
from app.retrieval.infrastructure.embedding import FakeEmbedder
from tests.discovery.factories import make_paper, make_signal
from tests.discovery.test_collect import Web
from tests.discovery.test_write import GOOD, add_picks, digest, write

TODAY = date(2026, 12, 23)


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def run(session) -> DiscoveryRun:
    return runs.start_run(session, DiscoveryTrigger.MANUAL, today=TODAY)[0]


def told(session, run) -> dict:
    session.expire_all()
    return session.get(DiscoveryRun, run.id).counts["activity"]


def test_a_step_reports_at_most_once_a_second_but_always_its_end(session, run):
    clock = Clock()
    doing = Activity(run, DiscoveryStage.RANK, clock=clock)
    doing.step("comparing", done=10, total=100)
    doing.advance(20)
    assert told(session, run)["step"]["done"] == 10
    clock.now = 1.5
    doing.advance(30)
    assert told(session, run)["step"]["done"] == 30
    doing.advance(100)
    step = told(session, run)["step"]
    assert (step["done"], step["base"], step["total"]) == (100, 10, 100)


def test_collect_leaves_a_record_of_every_search(session, run):
    client = httpx.Client(transport=httpx.MockTransport(Web()))
    collect.run_collect(session, run, client, sleep=lambda _: None)
    searches = told(session, run)["searches"]
    assert {s["source"] for s in searches} == {"arxiv", "huggingface", "openalex"}
    topics = [s["query"] for s in searches if s["source"] == "openalex"]
    assert topics == [t.name for t in DEFAULT_INTERESTS.topics]  # five periods, one line each
    assert "collected" in session.get(DiscoveryRun, run.id).counts


def test_a_failed_search_is_marked_and_the_next_stage_keeps_the_record(session, run):
    doing = Activity(run, DiscoveryStage.COLLECT)
    doing.searched(DiscoverySource.ARXIV, "cs.AI", 12)
    doing.searched(DiscoverySource.OPENALEX, "LLM agents", 0, ok=False)
    doing.step("storing")
    session.refresh(run)
    Activity(run, DiscoveryStage.RANK).step("filtering")
    assert [(s["query"], s["found"], s["ok"]) for s in told(session, run)["searches"]] == [
        ("cs.AI", 12, True),
        ("LLM agents", 0, False),
    ]


def test_the_page_sees_which_pick_is_being_read(client: TestClient, session, run):
    runs.advance(session, run, DiscoveryStage.WRITE)
    add_picks(session, run, 2)
    seen = []

    def read(prompt: str) -> dict:
        body = client.get(f"/api/v1/discovery/runs/{run.id}/progress").json()
        seen.append([p["state"] for p in body["activity"]["reading"]])
        return GOOD

    write(session, run, FakeRunner(read), FakeRunner(digest(["P1", "P2"])))
    assert seen[0] == ["reading", "waiting"]
    done = client.get(f"/api/v1/discovery/runs/{run.id}").json()
    assert done["activity"]["reading"][0]["state"] == "done"


def test_a_report_that_cannot_be_written_never_stops_the_run(run, monkeypatch):
    class Away:
        def connect(self):
            from sqlalchemy.exc import OperationalError

            raise OperationalError("update", {}, Exception("connection lost"))

    monkeypatch.setattr(activity_module, "get_engine", lambda: Away())
    monkeypatch.setattr(activity_module, "Session", lambda engine: engine.connect())
    Activity(run, DiscoveryStage.RANK).step("filtering")


def facts(row: DiscoveryPaper) -> PaperFacts:
    return PaperFacts(row.id, row.title, row.published_on, TODAY, abstract=row.abstract)


def test_a_paper_is_compared_with_a_topic_once(session, monkeypatch):
    embedder, model = FakeEmbedder(), FakeEmbedder().model_id
    papers = [facts(make_paper(session, f"Agents and memory {n}")) for n in range(3)]
    anchors = pool.load_anchors(session, embedder, DEFAULT_INTERESTS)
    embed_missing(session, embedder, papers)
    first = pool.compare(session, papers, anchors, model)
    session.commit()

    compared = []
    real = pool.cosine
    monkeypatch.setattr(pool, "cosine", lambda a, b: compared.append(1) or real(a, b))
    again = pool.compare(session, papers, anchors, model)
    assert compared == []
    for paper in papers:
        assert again[paper.id].topics == pytest.approx(first[paper.id].topics, abs=1e-4)

    more = DEFAULT_INTERESTS.model_copy(
        update={"topics": (*DEFAULT_INTERESTS.topics, Topic(name="AI safety"))}
    )
    pool.compare(session, papers, pool.load_anchors(session, embedder, more), model)
    assert len(compared) == 3  # only the new topic, once per paper


def test_the_best_of_view_ranks_by_the_stored_match_with_your_topics(session):
    keys = pool.topic_keys(focuses(DEFAULT_INTERESTS))
    rows = {}
    for title, score in (("Close", 0.82), ("Far", 0.60)):
        rows[title] = make_paper(
            session, title, published_on=TODAY - timedelta(days=60), embedding=[1.0, 0.0],
            embedding_model="m", topic_scores={keys["LLM agents"]: score},
        )  # fmt: skip
        make_signal(session, rows[title], citations=50)
    ranked, _ = best_of(session, months=6, topic=None, limit=5, offset=0, today=TODAY)
    assert [r.paper_id for r in ranked] == [rows["Close"].id, rows["Far"].id]
    assert ranked[0].parts["interest"] > ranked[1].parts["interest"]
