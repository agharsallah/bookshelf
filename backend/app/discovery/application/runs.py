"""The life of a run (docs/DISCOVERY.md §2): start or resume it, and move it between stages.

`run.stage` is the stage to do next, `run.job_id` the job doing it. A run has no `failed`
column: it failed when its job did, and it resumes when that job is retried, from the
pipeline page or by starting a run again.
"""

import uuid
from datetime import date, datetime
from typing import Literal

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, delete, select

from app.discovery.application.profile import get_interests
from app.discovery.domain.vocabulary import DiscoveryStage, DiscoveryTrigger
from app.distillation.application.job_requests import enqueue_or_live
from app.jobs.queue import JobSpec
from app.jobs.registry import PermanentJobError
from app.jobs.vocabulary import JobKind, JobState
from app.models import DiscoveryPick, DiscoveryRun, Job

RunState = Literal["queued", "running", "done", "failed"]

STAGE_KINDS = {
    DiscoveryStage.COLLECT: JobKind.DISCOVERY_COLLECT,
    DiscoveryStage.RANK: JobKind.DISCOVERY_RANK,
    DiscoveryStage.WRITE: JobKind.DISCOVERY_WRITE,
}
PAST = {"skipped": "the run is already past this stage"}
_KIND_STAGES = {kind: stage for stage, kind in STAGE_KINDS.items()}


def local_today() -> date:
    return datetime.now().astimezone().date()


def run_state(run: DiscoveryRun, job: Job | None) -> RunState:
    """`job` is the row of `run.job_id`."""
    if run.stage is DiscoveryStage.DONE:
        return "done"
    if job is None or job.state in (JobState.FAILED, JobState.SKIPPED):
        return "failed"
    # A stage's job is done a moment before the next one is recorded on the run.
    return "queued" if job.state is JobState.QUEUED else "running"


def state_of(session: Session, run: DiscoveryRun) -> RunState:
    return run_state(run, session.get(Job, run.job_id) if run.job_id else None)


def latest_run(session: Session) -> DiscoveryRun | None:
    return session.exec(
        select(DiscoveryRun)
        .order_by(col(DiscoveryRun.run_date).desc(), col(DiscoveryRun.sequence).desc())
        .limit(1)
    ).first()


def start_run(
    session: Session, trigger: DiscoveryTrigger, *, today: date | None = None
) -> tuple[DiscoveryRun, bool]:
    """Start the next run of the day; returns `(run, started)`.

    A run in progress is returned as it is. A failed run of today resumes at its stage;
    one of an earlier day gives its unseen picks back.
    Otherwise the day's digest starts, or, when there is one, the next "Find more".
    """
    today = today or local_today()
    last = latest_run(session)
    if last is not None:
        state = state_of(session, last)
        if state in ("queued", "running"):
            return last, False
        if state == "failed" and last.run_date == today:
            queue_stage(session, last)
            return last, True
        if state == "failed":
            _give_back_picks(session, last)
    sequence = last.sequence + 1 if last is not None and last.run_date >= today else 0
    run = DiscoveryRun(
        run_date=max(today, last.run_date) if last is not None else today,
        sequence=sequence,
        trigger=trigger,
        interests=get_interests(session).model_dump(mode="json"),
    )
    session.add(run)
    try:
        session.flush()
    except IntegrityError:  # another process started it first
        session.rollback()
        current = latest_run(session)
        if current is None:  # pragma: no cover - the row that conflicted was deleted
            raise
        return current, False
    queue_stage(session, run)
    return run, True


def queue_stage(session: Session, run: DiscoveryRun) -> None:
    """Queue the job of `run.stage`. Commits, with whatever else the session holds."""
    session.add(run)
    job, _ = enqueue_or_live(
        session,
        JobSpec(
            kind=STAGE_KINDS[run.stage], input_hash=str(run.id), payload={"run_id": str(run.id)}
        ),
    )
    run.job_id = job.id
    session.add(run)
    session.commit()


def advance(session: Session, run: DiscoveryRun, stage: DiscoveryStage) -> None:
    """The current stage's work is in the session: commit it with the move to `stage`."""
    run.stage = stage
    if stage is DiscoveryStage.DONE:
        run.finished_at = datetime.now().astimezone()
        session.add(run)
        session.commit()
    else:
        queue_stage(session, run)


def hold(session: Session, run: DiscoveryRun, stage: DiscoveryStage) -> bool:
    """Lock the run before storing a stage's result; False (and rolled back) when another copy
    of the job got there first. Call it before changing `run`: it is read again."""
    session.refresh(run, with_for_update=True)
    if run.stage is stage:
        return True
    session.rollback()
    return False


def _give_back_picks(session: Session, run: DiscoveryRun) -> None:
    """A digest that failed before it was written was never shown: its papers may be picked
    again, instead of being used up unseen."""
    session.exec(delete(DiscoveryPick).where(col(DiscoveryPick.run_id) == run.id))


def run_for_job(session: Session, job: Job) -> DiscoveryRun | None:
    """The run this job works on, or None when it is already past the job's stage."""
    raw = (job.payload or {}).get("run_id")
    try:
        run = session.get(DiscoveryRun, uuid.UUID(str(raw)))
    except ValueError:
        run = None
    if run is None:
        raise PermanentJobError(f"{job.kind} needs payload.run_id of a run, got {raw!r}.")
    if run.stage is not _KIND_STAGES[job.kind]:
        return None
    if run.job_id != job.id:
        run.job_id = job.id
        session.add(run)
        session.commit()
    return run
