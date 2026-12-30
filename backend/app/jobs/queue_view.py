"""What the queue looks like from outside: each job's place in line, whether any worker
is there to run it, and whether it is paused or capped (`GET /jobs/queue`, the `queue`
event of `/jobs/stream`)."""

import uuid
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import text
from sqlmodel import Session, col, or_, select

from app.core.config import get_settings
from app.jobs import presence, steering
from app.jobs.queue_controls import queue_controls
from app.jobs.queue_listing import positions
from app.jobs.vocabulary import JobKind, JobState
from app.models import Job, ModelRun
from app.schemas.job import JobPublic, QueueStatus, WorkerPublic

MAX_RECENT = 500


def recent_jobs(session: Session, document_id: uuid.UUID | None, since: datetime) -> list[Job]:
    """Live jobs plus anything that finished or was created since `since`, newest first."""
    query = select(Job).where(
        or_(
            col(Job.state).in_([JobState.QUEUED, JobState.RUNNING]),
            col(Job.finished_at) >= since,
            col(Job.created_at) >= since,
        )
    )
    if document_id is not None:
        query = query.where(Job.document_id == document_id)
    return list(session.exec(query.order_by(col(Job.created_at).desc()).limit(MAX_RECENT)).all())


def model_runs(session: Session, job_id: uuid.UUID) -> list[ModelRun]:
    """Every model call the job made, over all its attempts, oldest first."""
    return list(
        session.exec(
            select(ModelRun)
            .where(ModelRun.job_id == job_id)
            .order_by(col(ModelRun.created_at), col(ModelRun.attempt), col(ModelRun.call))
        ).all()
    )


def public_jobs(session: Session, jobs: Iterable[Job]) -> list[JobPublic]:
    """`JobPublic`s with `queue_position` filled in for the queued ones, and `run_now`."""
    jobs = list(jobs)
    places = positions(session) if any(j.state is JobState.QUEUED for j in jobs) else {}
    return [
        JobPublic.model_validate(j).model_copy(
            update={
                "queue_position": places.get(j.id),
                "run_now": j.priority <= steering.RUN_NOW_PRIORITY,
            }
        )
        for j in jobs
    ]


def public_job(session: Session, job: Job) -> JobPublic:
    return public_jobs(session, [job])[0]


def queue_status(session: Session) -> QueueStatus:
    from app.distillation.application.transitions import ON_FAILURE

    workers = presence.alive(session)
    rows = session.execute(
        text(
            "select state::text, count(*) from jobs "
            "where state in ('queued', 'running') group by state"
        )
    ).all()
    counts: dict[str, int] = {str(state): int(n) for state, n in rows}
    runnable = {
        JobKind(row[0])
        for row in session.execute(
            text(
                "select distinct kind::text from jobs where state = 'queued' and run_after <= now()"
            )
        ).all()
    }
    claimed = {kind for w in workers for kind in w.kinds}
    queued_kinds = {
        JobKind(kind): int(n)
        for kind, n in session.execute(
            text("select kind::text, count(*) from jobs where state = 'queued' group by kind")
        ).all()
    }
    uncapped = {k.value for k in steering.own_slot_kinds(get_settings())}
    controls = queue_controls(session)
    return QueueStatus(
        workers=[WorkerPublic.model_validate(w) for w in workers],
        queued=counts.get("queued", 0),
        running=counts.get("running", 0),
        unclaimed_kinds=sorted(k for k in runnable if k.value not in claimed),
        paused=controls.paused,
        paused_reason=controls.paused_reason,
        max_running=controls.max_running,
        slots=sum(w.concurrency for w in workers if set(w.kinds) - uncapped),
        kinds=dict(controls.kinds),
        first_documents=list(controls.first_documents),
        held_documents=list(controls.held_documents),
        focus_documents=list(controls.focus_documents),
        skippable_kinds=sorted(ON_FAILURE),
        queued_kinds=queued_kinds,
    )
