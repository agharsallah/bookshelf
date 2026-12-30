"""The life of a run: one per day, "Find more", resuming, and stages that move once."""

from datetime import date, timedelta

import pytest

from app.discovery.application import runs
from app.discovery.domain.vocabulary import DiscoveryStage, DiscoveryTrigger
from app.jobs.registry import PermanentJobError
from app.jobs.vocabulary import JobKind, JobState
from app.models import Job

TODAY = date(2026, 12, 23)


def start(session, today=TODAY):
    return runs.start_run(session, DiscoveryTrigger.MANUAL, today=today)


def set_job(session, run, state):
    job = session.get(Job, run.job_id)
    job.state = state
    session.add(job)
    session.commit()
    return job


def test_a_run_starts_with_its_collect_job_and_is_not_started_twice(session):
    run, started = start(session)
    again, started_again = start(session)

    job = session.get(Job, run.job_id)
    assert started and not started_again and again.id == run.id
    assert (job.kind, job.payload) == (JobKind.DISCOVERY_COLLECT, {"run_id": str(run.id)})
    assert run.sequence == 0 and run.interests["topics"]


def test_a_finished_day_gives_find_more_and_the_next_day_a_new_digest(session):
    first, _ = start(session)
    runs.advance(session, first, DiscoveryStage.DONE)
    more, _ = start(session)
    runs.advance(session, more, DiscoveryStage.DONE)
    tomorrow, _ = start(session, TODAY + timedelta(days=1))

    assert (more.run_date, more.sequence) == (TODAY, 1)
    assert (tomorrow.run_date, tomorrow.sequence) == (TODAY + timedelta(days=1), 0)


def test_a_failed_run_of_today_resumes_at_its_stage(session):
    run, _ = start(session)
    runs.advance(session, run, DiscoveryStage.RANK)
    failed = set_job(session, run, JobState.FAILED)
    assert runs.state_of(session, run) == "failed"

    resumed, started = start(session)

    assert started and resumed.id == run.id and resumed.job_id != failed.id
    assert session.get(Job, resumed.job_id).kind == JobKind.DISCOVERY_RANK


def test_yesterdays_failed_run_does_not_block_today(session):
    run, _ = start(session)
    set_job(session, run, JobState.FAILED)
    today, started = start(session, TODAY + timedelta(days=1))
    assert started and today.id != run.id and today.sequence == 0


def test_a_repeated_job_of_a_past_stage_has_nothing_to_do(session):
    run, _ = start(session)
    collect = session.get(Job, run.job_id)
    assert runs.run_for_job(session, collect).id == run.id
    runs.advance(session, run, DiscoveryStage.RANK)
    assert runs.run_for_job(session, collect) is None


def test_a_job_without_a_run_fails_for_good(session):
    with pytest.raises(PermanentJobError):
        runs.run_for_job(session, Job(kind=JobKind.DISCOVERY_COLLECT, payload={"run_id": "x"}))
