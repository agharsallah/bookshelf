"""A job someone wants done, before it is in the queue."""

import uuid
from dataclasses import dataclass
from typing import Any

from app.distillation.domain.vocabulary import RunMode
from app.jobs.steering import RUN_NOW_PRIORITY
from app.jobs.vocabulary import JobKind
from app.models import Job


@dataclass(frozen=True, slots=True)
class JobSpec:
    kind: JobKind
    document_id: uuid.UUID | None = None
    anchor: str | None = None
    skill: str | None = None
    skill_version: str | None = None
    input_hash: str | None = None
    payload: dict[str, Any] | None = None
    priority: int = 100
    run_mode: RunMode = RunMode.BATCH


def retry_spec(job: Job) -> JobSpec:
    """The same work again (kind, scope, skill, dedupe key, payload), without `force`, and
    without a run-now: the new job waits its turn and is held by a pause like any other."""
    payload = {k: v for k, v in (job.payload or {}).items() if k != "force"}
    return JobSpec(
        kind=job.kind,
        document_id=job.document_id,
        anchor=job.anchor,
        skill=job.skill,
        input_hash=job.input_hash,
        payload=payload or None,
        priority=max(job.priority, RUN_NOW_PRIORITY + 1),
        run_mode=job.run_mode or RunMode.BATCH,
    )
