"""Defects a review confirmed: each test fails when its fix is removed."""

import json
from datetime import date, datetime, timedelta

import httpx
import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.db.session import get_engine
from app.discovery.application import collect, library, pool, runs
from app.discovery.application.profile import save_interests
from app.discovery.application.triage import triage
from app.discovery.domain.interests import DEFAULT_INTERESTS
from app.discovery.domain.vocabulary import DiscoveryStage, DiscoveryTrigger
from app.discovery.infrastructure import repository
from app.discovery.infrastructure.duplicates import absorb
from app.distillation.application.model_runner import FakeRunner, RunnerError
from app.jobs import discovery_schedule
from app.jobs.vocabulary import JobState
from app.models import DiscoveryPaper, DiscoveryPick, DiscoveryRun, Job
from tests.discovery.factories import make_paper, make_pick, make_run
from tests.discovery.test_collect import Web
from tests.discovery.test_write import GOOD, add_picks, digest, write

TODAY = date(2026, 12, 23)
TOMORROW = TODAY + timedelta(days=1)


def start(session: Session, day: date = TODAY) -> DiscoveryRun:
    return runs.start_run(session, DiscoveryTrigger.MANUAL, today=day)[0]


def at_stage(session: Session, stage: DiscoveryStage) -> DiscoveryRun:
    run = start(session)
    runs.advance(session, run, stage)
    return run


def fail_job(session: Session, run: DiscoveryRun) -> None:
    job = session.get(Job, run.job_id)
    job.state = JobState.FAILED
    session.add(job)
    session.commit()


def refuse(_prompt: str) -> str:
    raise RunnerError("API Error: unable to respond to this request")


def refuse_paper_1(prompt: str) -> dict:
    return refuse(prompt) if '"Paper 1"' in prompt else GOOD


def test_a_paper_the_model_refuses_does_not_cost_the_day_its_digest(session):
    run = at_stage(session, DiscoveryStage.WRITE)
    add_picks(session, run, 3)
    result, _ = write(
        session, run, FakeRunner(refuse_paper_1), FakeRunner(digest(["P1", "P2", "P3"]))
    )
    assert run.stage is DiscoveryStage.DONE and run.digest
    assert (result["overviews"], result["without_overview"]) == (2, 1)


def test_a_refused_digest_text_still_ends_the_run(session):
    run = at_stage(session, DiscoveryStage.WRITE)
    add_picks(session, run, 1)
    result, _ = write(session, run, FakeRunner(GOOD), FakeRunner(refuse))
    assert run.stage is DiscoveryStage.DONE and run.digest is None and result["note"]


def test_a_model_that_answers_for_nothing_fails_the_job(session):
    run = at_stage(session, DiscoveryStage.WRITE)
    add_picks(session, run, 2)
    with pytest.raises(RunnerError):
        write(session, run, FakeRunner(refuse), FakeRunner(refuse))
    assert run.stage is DiscoveryStage.WRITE


def test_a_refused_batch_stays_ungraded_and_the_others_are_graded(session):
    papers = [make_paper(session, f"Graded paper {n:02}") for n in range(12)]

    def grade(prompt: str) -> str:
        if "Graded paper 00" in prompt:
            return refuse(prompt)
        entry = {"novelty": 3, "evidence": 3, "usefulness": 3, "clarity": 3, "note": "Measured."}
        papers = [{"id": i, "is_survey": False, **entry} for i in ("P1", "P2")]
        return json.dumps({"papers": papers})

    triage(session, papers, DEFAULT_INTERESTS, runner=FakeRunner(grade))
    assert [p.title for p in papers if p.triage] == ["Graded paper 10", "Graded paper 11"]
    with pytest.raises(RunnerError):
        triage(session, papers[:10], DEFAULT_INTERESTS, runner=FakeRunner(refuse))


def test_picks_nobody_saw_are_given_back_the_next_day(session):
    run = at_stage(session, DiscoveryStage.WRITE)
    (paper, *_) = add_picks(session, run, 1)
    paper_id = paper.id
    fail_job(session, run)

    start(session, TOMORROW)

    assert paper_id not in pool.settled(session)[0]


def test_a_finished_digest_keeps_its_picks_the_next_day(session):
    run = at_stage(session, DiscoveryStage.WRITE)
    (paper, *_) = add_picks(session, run, 1)
    runs.advance(session, run, DiscoveryStage.DONE)
    start(session, TOMORROW)
    assert paper.id in pool.settled(session)[0]


def test_a_paper_delivered_while_duplicates_merge_stays_delivered(session):
    kept, gone = make_paper(session, "Kept"), make_paper(session, "Gone")
    gone_id = gone.id
    with Session(get_engine()) as other:  # delivered after the merge was decided
        make_pick(other, make_run(other, TODAY), other.get(DiscoveryPaper, gone_id))

    assert absorb(session, kept.id, gone_id) is False
    session.commit()

    assert session.exec(select(DiscoveryPick.paper_id)).all() == [gone_id]


def test_the_database_refuses_to_delete_a_delivered_paper(session):
    paper = make_paper(session)
    make_pick(session, make_run(session, TODAY), paper)
    session.delete(paper)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_a_late_copy_of_collect_leaves_a_finished_run_alone(session):
    run = start(session)
    run_id, web, finished = run.id, Web(), []

    def respond(request: httpx.Request) -> httpx.Response:
        if not finished:  # the other copy of the job did everything meanwhile
            finished.append(True)
            with Session(get_engine()) as other:
                runs.advance(other, other.get(DiscoveryRun, run_id), DiscoveryStage.DONE)
        return web(request)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    result = collect.run_collect(session, run, client, sleep=lambda _: None)

    session.expire_all()
    assert "skipped" in result
    assert session.get(DiscoveryRun, run_id).stage is DiscoveryStage.DONE
    assert not repository.has_papers(session)


def test_the_schedule_waits_until_you_have_used_discover_here(session):
    eight = datetime(2026, 12, 23, 8).astimezone()
    assert not discovery_schedule.tick(session, eight)
    assert library.today(session, eight).next_run_at is None
    save_interests(session, DEFAULT_INTERESTS)
    assert library.today(session, eight).next_run_at == eight
    assert discovery_schedule.tick(session, eight)
