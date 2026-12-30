"""Grading abstracts: batches, what the model is shown, and what a bad or broken run leaves."""

import json
import re

import pytest

from app.discovery.application.triage import triage
from app.discovery.domain.interests import DEFAULT_INTERESTS
from app.distillation.application.model_runner import FakeRunner, UsageLimitError
from tests.conftest import idle_transactions
from tests.discovery.factories import make_paper, make_signal


def grades(*ids, **fields):
    entry = {
        "novelty": 3, "evidence": 4, "usefulness": 2, "clarity": 5,
        "note": "Names a benchmark.", "is_survey": False,
    }  # fmt: skip
    return json.dumps({"papers": [{"id": i} | entry | fields for i in ids]})


def shown(prompt):
    """The papers of the prompt's input JSON."""
    given = json.JSONDecoder().raw_decode(prompt.split("## Input\n\n", 1)[1])[0]
    return given["papers"]


def grade_all(prompt):
    return grades(*(p["id"] for p in shown(prompt)))


def fail(_prompt):
    raise UsageLimitError("usage limit reached")


def run(session, papers, runner):
    return triage(session, papers, DEFAULT_INTERESTS, runner=runner)


def test_grades_are_stored_with_the_skill_version_and_not_paid_for_twice(session):
    paper = make_paper(session)
    runner = FakeRunner(grade_all)

    assert run(session, [paper], runner) == 10
    session.refresh(paper)

    assert paper.triage == {
        "novelty": 3, "evidence": 4, "usefulness": 2, "clarity": 5,
        "note": "Names a benchmark.", "is_survey": False,
    }  # fmt: skip
    assert re.fullmatch(r"triage-papers@\d+", paper.triage_version)
    assert run(session, [paper], runner) is None and len(runner.calls) == 1


def test_grades_of_an_older_skill_version_are_replaced(session):
    paper = make_paper(session, triage={"novelty": 1}, triage_version="triage-papers@0")
    run(session, [paper], FakeRunner(grade_all))
    assert paper.triage["novelty"] == 3


def test_papers_go_in_tens_and_each_gets_its_own_grades(session):
    papers = [make_paper(session, f"Paper number {n}") for n in range(12)]

    def by_title(prompt):
        entries = [json.loads(grades(p["id"], note=p["title"]))["papers"][0] for p in shown(prompt)]
        return json.dumps({"papers": entries[::-1]})  # the order of the reply does not matter

    runner = FakeRunner(by_title)
    run(session, papers, runner)

    assert [len(shown(c["prompt"])) for c in runner.calls] == [10, 2]
    assert [p.triage["note"] for p in papers] == [p.title for p in papers]


def test_the_model_sees_the_topics_but_never_the_popularity(session):
    paper = make_paper(session, venue="ICLR", categories=["cs.AI"])
    make_signal(session, paper, upvotes=98765, stars=87654, citations=76543)
    runner = FakeRunner(grade_all)

    run(session, [paper], runner)

    prompt = runner.calls[0]["prompt"]
    assert shown(prompt) == [
        {
            "id": "P1", "title": paper.title, "abstract": paper.abstract,
            "categories": ["cs.AI"], "venue": "ICLR",
        }
    ]  # fmt: skip
    assert DEFAULT_INTERESTS.topics[0].description in prompt
    assert not re.search("98765|87654|76543", prompt)


def test_a_reply_that_skips_or_repeats_a_paper_is_sent_back(session):
    papers = [make_paper(session, f"Paper {n}") for n in range(2)]
    runner = FakeRunner(grades("P1", "P1"), grade_all)

    assert run(session, papers, runner) == 20  # the refused reply is counted too

    retry = runner.calls[1]["prompt"]
    assert "missing: P2" in retry and "more than once: P1" in retry
    assert all(p.triage for p in papers)


def test_an_unusable_batch_stays_ungraded_and_the_next_one_goes_on(session):
    papers = [make_paper(session, f"Paper {n}") for n in range(11)]
    runner = FakeRunner("nonsense", grades("P1", novelty=9), grade_all)

    run(session, papers, runner)

    assert [p.triage is None for p in papers] == [True] * 10 + [False]


def test_a_usage_limit_stops_the_run_and_keeps_the_batches_already_graded(session):
    papers = [make_paper(session, f"Paper {n}") for n in range(11)]

    with pytest.raises(UsageLimitError):
        run(session, papers, FakeRunner(grade_all, fail))
    session.rollback()

    retry = FakeRunner(grade_all)
    run(session, papers, retry)
    assert [p["title"] for p in shown(retry.calls[0]["prompt"])] == ["Paper 10"]


def test_no_transaction_is_open_while_the_model_works(session):
    papers = [make_paper(session, f"Paper {n}") for n in range(11)]
    seen = []

    def watch(prompt):
        seen.append(idle_transactions())
        return grade_all(prompt)

    run(session, papers, FakeRunner(watch))
    assert seen == [0, 0]


def test_a_survey_is_marked_and_a_source_that_knew_is_not_overruled(session):
    found, known = make_paper(session, "A"), make_paper(session, "B", is_survey=True)
    reply = json.loads(grades("P1", "P2"))
    reply["papers"][0]["is_survey"] = True
    run(session, [found, known], FakeRunner(json.dumps(reply)))
    assert found.is_survey and known.is_survey


def test_a_paper_without_an_abstract_is_not_graded(session):
    runner = FakeRunner(grade_all)
    assert run(session, [make_paper(session, abstract=None)], runner) is None
    assert runner.calls == []
