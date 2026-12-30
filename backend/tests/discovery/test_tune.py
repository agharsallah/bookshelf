"""Proposed interests: only from enough feedback, only the tunable fields, never applied."""

import json

import pytest

from app.discovery.application.profile import (
    get_interests,
    get_profile,
    save_interests,
    update_interests,
)
from app.discovery.application.tune import run_tune
from app.discovery.domain.interests import DEFAULT_INTERESTS
from app.discovery.domain.vocabulary import DiscoveryFeedbackKind as Kind
from app.distillation.application.model_runner import FakeRunner
from app.jobs.registry import PermanentJobError
from app.models import DiscoveryFeedback, ReadingCandidate
from app.schemas.discovery import InterestsProposal
from tests.discovery.factories import make_paper, save

CHANGE = {"change": "Added the boosted keyword 'process reward'.", "because": "You saved two."}


def reply(changes=(CHANGE,), base=DEFAULT_INTERESTS, **fields):
    lists = base.model_dump(
        mode="json", include={"topics", "boost_keywords", "block_keywords", "authors"}
    )
    return json.dumps({"interests": lists | fields, "changes": list(changes)})


BOOSTED = reply(boost_keywords=["process reward"])


def react(session, kind, title, **fields):
    paper = make_paper(session, title, **fields)
    save(session, DiscoveryFeedback(paper_id=paper.id, kind=kind))
    return paper


@pytest.fixture
def feedback(session):
    react(session, Kind.SAVE, "Saved one", topics=["LLM reasoning"], authors=["Ada Byron"])
    react(session, Kind.DISMISS, "Dismissed one")
    react(session, Kind.MORE_LIKE_THIS, "Liked one")


def shown(call):
    return json.JSONDecoder().raw_decode(call["prompt"].split("## Input\n\n", 1)[1])[0]


@pytest.mark.usefixtures("feedback")
def test_a_proposal_waits_and_changes_nothing_by_itself(session):
    result, tokens = run_tune(session, runner=FakeRunner(BOOSTED))

    proposal = InterestsProposal.model_validate(get_profile(session).proposal)
    assert (result, tokens) == ({"feedback": 3, "changes": 1}, 10)
    assert proposal.interests.boost_keywords == ("process reward",)
    assert proposal.changes[0].because == "You saved two."
    assert get_interests(session) == DEFAULT_INTERESTS


@pytest.mark.usefixtures("feedback")
def test_the_other_settings_are_kept_and_not_shown(session):
    mine = DEFAULT_INTERESTS.model_copy(update={"run_at": "21:45", "new_per_run": 9})
    save_interests(session, mine)
    runner = FakeRunner(BOOSTED)

    run_tune(session, runner=runner)

    proposed = InterestsProposal.model_validate(get_profile(session).proposal).interests
    assert proposed == mine.model_copy(update={"boost_keywords": ("process reward",)})
    assert "21:45" not in runner.calls[0]["prompt"]


@pytest.mark.usefixtures("feedback")
def test_the_model_sees_what_you_did_with_each_paper(session):
    candidate = save(session, ReadingCandidate(title="Shelved"))
    shelved = make_paper(session, "Shelved", candidate_id=candidate.id)
    save(session, DiscoveryFeedback(paper_id=shelved.id, kind=Kind.SAVE))
    make_paper(session, "Never touched")
    runner = FakeRunner(BOOSTED)

    run_tune(session, runner=runner)

    papers = {p["title"]: p for p in shown(runner.calls[0])["papers"]}
    assert {title: p["feedback"] for title, p in papers.items()} == {
        "Saved one": ["saved"],
        "Dismissed one": ["dismissed"],
        "Liked one": ["more_like_this"],
        "Shelved": ["saved", "on_shelf"],
    }
    assert papers["Saved one"]["topics"] == ["LLM reasoning"]
    assert papers["Saved one"]["authors"] == ["Ada Byron"]


def test_too_little_feedback_fails_with_a_clear_message(session):
    react(session, Kind.SAVE, "One")
    react(session, Kind.SAVE, "Two")
    runner = FakeRunner(BOOSTED)
    with pytest.raises(PermanentJobError, match="at least 3"):
        run_tune(session, runner=runner)
    assert runner.calls == []


@pytest.mark.usefixtures("feedback")
def test_nothing_to_change_is_a_valid_answer(session):
    topics = [t.model_dump() for t in DEFAULT_INTERESTS.topics]
    result, _ = run_tune(session, runner=FakeRunner(reply(changes=(), topics=topics[::-1])))

    proposal = InterestsProposal.model_validate(get_profile(session).proposal)
    assert result["changes"] == 0 and proposal.changes == []
    assert proposal.interests == DEFAULT_INTERESTS  # the stored order, not the model's


@pytest.mark.usefixtures("feedback")
@pytest.mark.parametrize(
    ("bad", "problem"),
    [
        (reply(changes=(), boost_keywords=["x"]), "`changes` is empty"),
        (reply(), "the same as the input"),
        (reply(boost_keywords=[f"w{n}" for n in range(11)]), "small steps"),
        (reply(boost_keywords=["RAG"], block_keywords=["rag"]), "both boosted and blocked"),
        (reply(topics=[{"name": "A", "description": ""}] * 2), "topic names must be different"),
        (reply(run_at="09:00"), "run_at"),
    ],
    ids=["unexplained", "no difference", "too much", "both lists", "invalid", "not tunable"],
)
def test_an_invalid_proposal_is_sent_back_and_never_stored(session, bad, problem):
    runner = FakeRunner(bad)
    with pytest.raises(PermanentJobError):
        run_tune(session, runner=runner)
    assert problem in runner.calls[1]["prompt"].split("previous reply was rejected")[1]
    assert get_profile(session) is None


@pytest.mark.usefixtures("feedback")
def test_a_proposal_for_interests_you_changed_meanwhile_is_dropped(session):
    def edit_then_reply(_):
        update_interests(session, {"boost_keywords": ["mine"]})
        return BOOSTED

    result, _ = run_tune(session, runner=FakeRunner(edit_then_reply))

    assert "skipped" in result and get_profile(session).proposal is None
    assert get_interests(session).boost_keywords == ("mine",)
