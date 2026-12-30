"""The test questions: the file is sound, scoring is fair, and a run talks to the real API."""

import json
from pathlib import Path

import pytest

from app.api.routes.search import get_answer_router, get_answer_runner, get_search_embedder
from app.core.config import get_settings
from app.distillation.application.model_runner import FakeRunner, ModelRunner
from app.evals.run import answerable, evaluate, events, shelf_slugs
from app.evals.scoring import (
    Question,
    Result,
    changed,
    load_questions,
    score_answer,
    score_search,
    summary,
)
from app.retrieval.application.router import QueryRouter
from tests.conftest import API_KEY, AUTH
from tests.discovery.factories import OVERVIEW, make_paper
from tests.retrieval.conftest import collections, embedder, indexed, para, qdrant, shelf

__all__ = ["collections", "embedder", "indexed", "qdrant", "shelf"]

ASKED = Question(
    "loops", "what do balancing loops do?", ("meadows-systems",), ("ch02",), (("goal", "aim"),)
)


def response(*groups):
    return {
        "groups": [
            {"document": {"slug": slug}, "hits": [{"anchor": a} for a in anchors]}
            for slug, *anchors in groups
        ]
    }


def reply(text, *slugs, dropped=()):
    sources = {f"{s}:ch01": {"document": {"slug": s}, "anchor": "ch01"} for s in slugs}
    return {"blocks": [para(text)], "sources": sources, "dropped_cites": list(dropped)}


def test_the_question_file_is_sound():
    questions = load_questions()
    assert len(questions) >= 30 and any(q.refuse for q in questions)
    assert all(q.question.strip() for q in questions)


def test_a_question_needs_a_document_or_a_refusal(tmp_path: Path):
    file = tmp_path / "q.yaml"
    file.write_text("- {id: a, question: Why}\n")
    with pytest.raises(ValueError, match="either `documents` or `refuse`"):
        load_questions(file)


@pytest.mark.parametrize(
    ("anchor", "hit"),
    [("ch02", True), ("ch02/p001", True), ("ch020", False), ("ch01", False), (None, False)],
)
def test_a_passage_counts_at_or_inside_the_expected_place(anchor, hit):
    result = score_search(ASKED, response(("other", "ch02"), ("meadows-systems", anchor)))
    assert (result.rank, result.passage) == (2, hit)


def test_an_answer_is_scored_by_facts_and_cites():
    result = Result("loops", "")
    score_answer(ASKED, result, reply("They seek an AIM.", "meadows-systems", dropped=["x:ch09"]))
    assert (result.facts, result.cited, result.dropped, result.missing) == (1.0, True, 1, [])
    score_answer(ASKED, result, reply("They grow.", "senge"))
    assert (result.facts, result.cited, result.missing) == (0.0, False, ["goal / aim"])


@pytest.mark.parametrize(
    ("text", "refused"),
    [("The library doesn\u2019t say.", True), ("It costs 20 dollars.", False)],
)
def test_admitting_ignorance_is_the_right_answer_when_the_shelf_is_silent(text, refused):
    result = Result("x", "")
    score_answer(Question("x", "?", refuse=True), result, reply(text))
    assert result.refused is refused


def test_what_changed_compares_search_when_only_one_run_had_answers():
    before = [Result("a", "", rank=1, facts=1.0).as_json(), Result("b", "", rank=3).as_json()]
    after = [Result("a", "", rank=1), Result("b", "", rank=1)]
    assert changed(before, after) == {"better": ["b"], "worse": []}
    assert changed([after[1].as_json()], [Result("b", "")]) == {"better": [], "worse": ["b"]}


def test_the_summary_leaves_unanswerable_questions_out_of_the_search_numbers():
    silent = Question("x", "?", refuse=True)
    numbers = summary([Result("loops", "", rank=2), Result("x", "", refused=True)], [ASKED, silent])
    assert (numbers["found"], numbers["first"], numbers["mrr"]) == (1.0, 0.0, 0.5)
    assert numbers["refused"] == 1.0


def test_events_are_read_from_a_stream():
    lines = iter(["event: status", 'data: {"a": 1}', "", ": ping", "data: {}", ""])
    assert list(events(lines)) == [("status", {"a": 1}), ("message", {})]


def test_a_run_against_the_api_is_kept_and_shown(client, session, indexed, embedder, tmp_path):
    made = json.dumps({"blocks": [para("It seeks a goal.", "meadows-systems:ch02/p001")]})

    def answer_runner() -> ModelRunner:
        return FakeRunner(made)

    client.app.dependency_overrides |= {
        get_search_embedder: lambda: embedder,
        get_answer_router: lambda: QueryRouter(),
        get_answer_runner: answer_runner,
    }
    client.base_url = client.base_url.join("/api/v1")
    questions = answerable([ASKED, Question("elsewhere", "?", ("not-here",))], shelf_slugs(client))
    folder = get_settings().run_logs_dir / "evals"
    said: list[str] = []

    for _ in range(2):
        report = evaluate(
            client, questions, answers=True, api_key=API_KEY, folder=folder, say=said.append
        )

    assert report["summary"] | {"questions": 1, "facts": 1.0, "cited": 1.0} == report["summary"]
    assert report["results"][0]["rank"] == 1 and report["results"][0]["passage"] is True
    paper = make_paper(session, overview=OVERVIEW, overview_version="overview-paper@3")
    body = {"source_key": "overview", "problem": "wrong", "note": "No."}
    client.put(f"/discovery/papers/{paper.id}/reports", json=body, headers=AUTH)
    shown = client.get("/quality").json()
    assert len(shown["runs"]) == 2 and shown["runs"][0]["failed"] == []
    assert shown["writers"] == [{"version": "overview-paper@3", "written": 1, "reported": 1}]
    assert [r["note"] for r in shown["reports"]] == ["No."]
