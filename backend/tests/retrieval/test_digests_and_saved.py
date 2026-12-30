"""One memory: papers of your digests and answers you saved are found by the library's search,
and answers may rest on the papers but never on earlier answers."""

import json

import pytest

from app.discovery.application import feedback, reports
from app.discovery.domain.vocabulary import DiscoveryFeedbackKind, ExplanationKind, ReportProblem
from app.distillation.application.model_runner import FakeRunner
from app.models import DiscoveryExplanation
from app.retrieval.application import answer, search
from app.retrieval.application.router import QueryRouter
from app.schemas.search import SearchRequest
from tests.conftest import AUTH
from tests.discovery.factories import OVERVIEW, make_paper, save
from tests.retrieval.conftest import para

QUESTION = "what do I know about reranking short lists?"


def overview(takeaway):
    return OVERVIEW | {"takeaway": takeaway}


@pytest.fixture
def paper(session):
    row = make_paper(
        session, "Cheaper reranking", overview=overview("Reranking short lists is enough.")
    )
    feedback.give(session, row, DiscoveryFeedbackKind.SAVE)
    make_paper(session, "Reranking short lists, never met")
    return row


@pytest.fixture
def drawn(session, paper):
    body = {"title": "Windows", "blocks": [para("A sliding window compares neighbours.")]}
    body |= {"check": None, "basis": "abstract"}
    return save(
        session,
        DiscoveryExplanation(
            paper_id=paper.id, kind=ExplanationKind.SIMPLE, body=body, version="explain-paper@2"
        ),
    )


def run(session, embedder, query, **fields):
    request = SearchRequest(query=query, **fields)
    return search.run(session, request, router=QueryRouter(), embedder=embedder)


def test_a_paper_you_met_is_found_and_one_you_did_not_is_not(session, collections, embedder, paper):
    (hit,) = run(session, embedder, QUESTION).response.papers
    assert hit.paper.id == paper.id and hit.snippet == "Reranking short lists is enough."


def test_the_words_of_an_explanation_find_its_paper(session, collections, embedder, drawn):
    (hit,) = run(session, embedder, "sliding window neighbours").response.papers
    assert [e.id for e in hit.explanations] == [drawn.id]


def test_one_shared_word_is_not_enough(session, collections, embedder, paper):
    assert run(session, embedder, "short stories about winter gardens").response.papers == []


def test_a_search_inside_documents_leaves_them_out(session, indexed, embedder, paper):
    narrowed = {"document_ids": [indexed.meadows.id]}
    assert run(session, embedder, QUESTION, filters=narrowed).response.papers == []


def stream(session, embedder, runner, query=QUESTION):
    return list(
        answer.stream(
            session, SearchRequest(query=query), router=QueryRouter(), embedder=embedder,
            runner=runner,
        )
    )  # fmt: skip


def test_an_answer_rests_on_a_paper_and_its_cite_opens_it(session, collections, embedder, drawn):
    paper_id = drawn.paper_id
    cite = f"digest-{paper_id.hex[:8]}:p1"
    runner = FakeRunner(json.dumps({"blocks": [para("Short lists are enough.", cite)]}))

    name, event = stream(session, embedder, runner)[-1]

    assert name == "answer" and event.dropped_cites == []
    source = event.sources[cite]
    assert (source.document, source.paper.id) == (None, paper_id)
    assert "takeaway: Reranking short lists is enough." in runner.calls[0]["prompt"]


def test_a_text_marked_as_wrong_is_no_evidence(session, collections, embedder, paper):
    reports.report(session, paper, "overview", ReportProblem.WRONG, "")
    runner = FakeRunner(json.dumps({"blocks": [para("Short lists.")]}))
    stream(session, embedder, runner)
    assert "Reranking short lists is enough" not in runner.calls[0]["prompt"]


# --- Saved answers -------------------------------------------------------------------

URL = "/api/v1/search/answers"


def answered(paper, text="Yes: a short list is enough."):
    ref = {"id": str(paper.id), "title": paper.title, "authors": [], "url": None}
    source = {"document": None, "anchor": None, "paper": ref}
    return {
        "question": "Is a short list enough for reranking?",
        "blocks": [para(text, "digest-1:p1")],
        "sources": {"digest-1:p1": source, "unused:p1": source},
        "model": "m",
    }


def test_a_saved_answer_is_found_later_but_never_evidence(
    client, session, collections, embedder, paper
):
    saved = client.post(URL, json=answered(paper), headers=AUTH).json()
    twin = client.post(URL, json=answered(paper), headers=AUTH).json()
    assert twin["id"] == saved["id"] and list(saved["sources"]) == ["digest-1:p1"]

    outcome = run(session, embedder, "short list reranking enough")
    assert [str(a.id) for a in outcome.response.answers] == [saved["id"]]
    assert all("Yes: a short" not in e.text for e in outcome.paper_evidence)
    assert client.get(URL).json()["total"] == 1

    url = f"{URL}/{saved['id']}"
    marked = client.put(f"{url}/mark", json={"problem": "wrong", "note": "No."}, headers=AUTH)
    assert marked.json()["problem"] == "wrong"
    assert run(session, embedder, "short list reranking enough").response.answers == []
    assert client.delete(url, headers=AUTH).status_code == 204
    assert client.get(url).status_code == 404


@pytest.mark.parametrize(
    "broken", [{"blocks": [{"type": "nonsense"}]}, {"sources": {}}, {"question": " "}]
)
def test_something_that_is_no_answer_is_not_saved(client, paper, broken):
    assert client.post(URL, json=answered(paper) | broken, headers=AUTH).status_code == 422
