"""The digest's daily question and its grade, and texts you mark as wrong."""

import json
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlmodel import select

from app.discovery.application import cards, quiz, refresh, reports
from app.discovery.application.explanations import run_explain
from app.discovery.application.library import today
from app.discovery.domain.vocabulary import (
    AnswerVerdict,
    ExplanationKind,
    QuestionKind,
    ReportProblem,
)
from app.discovery.infrastructure.duplicates import absorb
from app.distillation.application.model_runner import FakeRunner
from app.jobs.registry import PermanentJobError
from app.jobs.vocabulary import JobKind, JobState
from app.models import DiscoveryAnswer, DiscoveryCard, DiscoveryReport, Job
from app.models._columns import utcnow
from app.retrieval.infrastructure.embedding import FakeEmbedder
from tests.conftest import AUTH
from tests.discovery.factories import OVERVIEW, make_paper, make_pick, make_run
from tests.discovery.test_write import ABSTRACT, GOOD, NOTHING, shown

DAY = date(2026, 12, 24)
CHECK = {"question": "Why does memory help an agent?", "answer": "It loses what it read."}
ASKED = OVERVIEW | {"check": CHECK, "takeaway": "Memory helps."}


def now():
    return datetime.now().astimezone()


def digest_with(session, *titles, on=DAY, **fields):
    run = make_run(session, on)
    papers = [make_paper(session, t, **({"overview": ASKED} | fields)) for t in titles]
    for position, paper in enumerate(papers):
        make_pick(session, run, paper, position=position)
    return papers


def question(session):
    return today(session, now()).question


def graded(verdict, concept="tool errors"):
    gap = None if verdict == "knew" else {"concept": concept, "text": "It is not there yet."}
    return json.dumps({"verdict": verdict, "feedback": "You have half of it.", "gap": gap})


def test_the_first_digest_asks_for_a_guess_about_its_first_paper(session):
    first, _ = digest_with(session, "First", "Second")
    asked = question(session)
    assert (asked.kind, asked.paper_id) == (QuestionKind.GUESS, first.id)
    assert asked.question == CHECK["question"] and asked.answer is None


def test_an_earlier_paper_is_asked_before_todays_and_a_due_card_before_both(session):
    old, _ = digest_with(session, "Old one", "Old two", on=DAY - timedelta(days=1))
    (new,) = digest_with(session, "New")
    assert (question(session).kind, question(session).paper_id) == (QuestionKind.RECALL, old.id)

    cards.remember(session, new, None)
    card = session.exec(select(DiscoveryCard)).one()
    card.due = utcnow() - timedelta(hours=1)
    session.add(card)
    session.commit()
    assert question(session).paper_id == new.id


def test_without_a_check_there_is_no_question_until_there_is_a_paper(session):
    assert question(session) is None
    digest_with(session, "No overview", overview=None)
    assert question(session) is None


def test_a_missed_answer_comes_back_tomorrow_and_leaves_a_gap(client, session):
    (paper,) = digest_with(session, "Old", on=DAY - timedelta(days=1))
    digest_with(session, "New")
    body = {
        "paper_id": str(paper.id), "kind": "recall", "source_key": "overview",
        "answer": "no idea",
    }  # fmt: skip
    given = client.post("/api/v1/discovery/answers", json=body, headers=AUTH).json()
    assert (given["state"], given["expected"]) == ("grading", None)
    job = session.exec(select(Job).where(Job.kind == JobKind.GRADE_ANSWER)).one()

    runner = FakeRunner(graded("missed"))
    quiz.run_grade(session, quiz.uuid.UUID(job.payload["answer_id"]), runner=runner)

    prompt = shown(runner.calls[0])
    assert (prompt["answer"], prompt["expected"]) == ("no idea", CHECK["answer"])
    seen = client.get("/api/v1/discovery/today").json()["question"]
    assert seen["paper_id"] == str(paper.id)  # the same one all day
    assert (seen["answer"]["state"], seen["answer"]["verdict"]) == ("graded", "missed")
    assert seen["answer"]["expected"] == CHECK["answer"]
    due = datetime.fromisoformat(seen["answer"]["due"])
    assert timedelta(hours=12) < due - datetime.now(UTC) < timedelta(days=2)


def test_knowing_it_pushes_the_card_further_than_missing_it(session):
    dues = {}
    for verdict in ("knew", "partly", "missed"):
        paper = make_paper(session, verdict, overview=ASKED)
        row = quiz.give(session, paper, QuestionKind.RECALL, "overview", "an answer")
        quiz.run_grade(session, row.id, runner=FakeRunner(graded(verdict)))
        dues[verdict] = session.exec(
            select(DiscoveryCard.due).where(DiscoveryCard.paper_id == paper.id)
        ).one()
    assert dues["knew"] - dues["missed"] > timedelta(hours=12)


def test_a_repeated_grade_does_not_rate_the_card_twice(session):
    paper = make_paper(session, overview=ASKED)
    row = quiz.give(session, paper, QuestionKind.RECALL, "overview", "an answer")
    runner = FakeRunner(graded("knew"))
    quiz.run_grade(session, row.id, runner=runner)
    due = session.exec(select(DiscoveryCard.due)).one()
    quiz.run_grade(session, row.id, runner=runner)
    assert len(runner.calls) == 1 and session.exec(select(DiscoveryCard.due)).one() == due


def test_a_guess_is_kept_for_tomorrow_whatever_the_verdict(session):
    paper = make_paper(session, overview=ASKED)
    row = quiz.give(session, paper, QuestionKind.GUESS, "overview", "a guess")
    quiz.run_grade(session, row.id, runner=FakeRunner(graded("missed")))
    card = session.exec(select(DiscoveryCard)).one()
    assert card.last_rating is None and card.due > utcnow() + timedelta(hours=20)


def test_skipping_is_quiet_for_the_day(client, session):
    (paper,) = digest_with(session, "Only")
    body = {"paper_id": str(paper.id), "kind": "guess", "source_key": "overview"}
    given = client.post("/api/v1/discovery/answers", json=body, headers=AUTH).json()
    assert given["state"] == "skipped"
    assert session.exec(select(Job)).all() == [] and session.exec(select(DiscoveryCard)).all() == []
    assert question(session).answer.state == "skipped"


def test_a_failed_grade_says_so_and_can_be_tried_again(client, session):
    (paper,) = digest_with(session, "Only")
    row = quiz.give(session, paper, QuestionKind.GUESS, "overview", "a guess")
    job = session.exec(select(Job)).one()
    job.state, job.error = JobState.FAILED, "claude is away"
    session.add(job)
    session.commit()
    url = f"/api/v1/discovery/answers/{row.id}"
    assert (client.get(url).json()["state"], client.get(url).json()["error"]) == (
        "failed",
        "claude is away",
    )
    assert client.post(f"{url}/grade", headers=AUTH).json()["state"] == "grading"


# --- Marked as wrong -----------------------------------------------------------------


class Reader:
    def read(self, **_):
        return None


def test_a_report_is_told_to_the_model_and_closed_by_the_new_text(client, session):
    paper = make_paper(
        session, abstract=ABSTRACT, overview=ASKED, overview_version="overview-paper@3"
    )
    url = f"/api/v1/discovery/papers/{paper.id}/reports"
    body = {"source_key": "overview", "problem": "wrong", "note": "It was 28%."}
    seen = client.put(url, json=body, headers=AUTH).json()
    assert seen["reports"] == [
        {"source_key": "overview", "problem": "wrong", "note": "It was 28%."}
    ]
    client.put(url, json=body | {"problem": "unclear"}, headers=AUTH)  # replaces it
    runner = FakeRunner(GOOD, NOTHING)
    session.refresh(paper)

    refresh.run_refresh(
        session, paper, "overview", reader=Reader(), embedder=FakeEmbedder(), runner=runner
    )

    given = shown(runner.calls[0])
    assert given["correction"] == "It is hard to understand. It was 28%."
    assert given["previous"]["takeaway"] == "Memory helps."
    (row,) = session.exec(select(DiscoveryReport)).all()
    assert row.resolved_at is not None and row.version == "overview-paper@3"
    assert row.snapshot["check"] == CHECK
    assert paper.overview["idea"] == "The idea." and paper.connections is not None


def explanation():
    spans = [{"text": "Agents lose what they read.", "cites": []}]
    blocks = [{"type": "paragraph", "spans": spans}]
    return json.dumps({"title": "Memory", "blocks": blocks, "check": None})


def test_an_explanation_made_again_gets_the_report_too(session, monkeypatch):
    paper = make_paper(session, abstract=ABSTRACT)

    def explain(runner):
        kind, asked = ExplanationKind.QUESTION, "Does it work?"
        return run_explain(session, paper, kind, asked, reader=Reader(), runner=runner)[0]

    key = explain(FakeRunner(explanation()))["explanation_id"]
    reports.report(session, paper, key, ReportProblem.MISSING, "")
    again = FakeRunner(explanation())
    assert explain(again)["explanation_id"] == key
    assert "leaves out" in shown(again.calls[0])["correction"]
    assert reports.open_reports(session, [paper.id]) == {}


@pytest.mark.parametrize("key", ["connections", "nonsense", "00000000-0000-0000-0000-000000000000"])
def test_only_a_text_that_exists_can_be_reported(client, session, key):
    paper = make_paper(session, overview=ASKED)
    url = f"/api/v1/discovery/papers/{paper.id}/reports"
    body = {"source_key": key, "problem": "wrong"}
    assert client.put(url, json=body, headers=AUTH).status_code == 422


def test_a_refused_overview_keeps_the_old_one_and_the_report(session):
    paper = make_paper(session, abstract=ABSTRACT, overview=ASKED)
    reports.report(session, paper, "overview", ReportProblem.WRONG, "")
    with pytest.raises(PermanentJobError):
        refresh.run_refresh(
            session, paper, "overview", reader=Reader(), embedder=FakeEmbedder(),
            runner=FakeRunner("no", "no"),
        )  # fmt: skip
    assert paper.overview == ASKED and reports.open_reports(session, [paper.id])


def test_answers_and_reports_follow_a_merged_paper(session):
    kept, gone = make_paper(session, "Kept"), make_paper(session, "Gone", overview=ASKED)
    quiz.give(session, gone, QuestionKind.RECALL, "overview", None)
    reports.report(session, gone, "overview", ReportProblem.WRONG, "")
    absorb(session, kept.id, gone.id)
    session.commit()
    assert session.exec(select(DiscoveryAnswer.paper_id)).one() == kept.id
    assert session.exec(select(DiscoveryReport.paper_id)).one() == kept.id


def test_verdicts_match_the_skills_vocabulary():
    schema = quiz.discovery_skill("grade-answer").schema
    assert schema["properties"]["verdict"]["enum"] == [v.value for v in AnswerVerdict]
