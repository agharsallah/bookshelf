"""Documents added as they are: on the shelf, readable and searchable, with no AI skill run.

`documents.as_is` keeps the pipeline (`app.distillation.application.orchestrator`) to the work that
needs no
model: a parsed document is indexed for search (a paper also gets its structure and its
published details) and stops there. What a person asks for by hand still runs, one job at a
time: nothing follows it on its own.

`start` runs the AI steps later. A single step (`explanations`, `summaries`) leaves the
document as it is; `everything` hands it to the pipeline, as if it had just been parsed.
"""

from dataclasses import replace

from sqlmodel import Session

from app.distillation.application import orchestrator
from app.distillation.application.transitions import (
    Plan,
    Rules,
    State,
    element_specs,
    summary_specs,
)
from app.distillation.domain.stages import BLOCKED, ON_ARRIVAL
from app.distillation.domain.vocabulary import AiStep
from app.jobs import queue
from app.jobs.model_free import MODEL_FREE_KINDS
from app.jobs.queue import JobSpec
from app.jobs.vocabulary import JobKind
from app.library.domain.vocabulary import DocumentStatus, Genre
from app.models import Document, Job
from app.shared.errors import ConflictError, InvalidInputError

# `narrate` speaks a script a person asked for; it runs no skill.
_ALLOWED = frozenset({*MODEL_FREE_KINDS, JobKind.NARRATE})


def rules(profile: Rules) -> Rules:
    """`profile` for a document that is as it is: it is also indexed as soon as it is parsed
    (otherwise that waits for the approved brief). `allowed` drops the model's jobs."""

    def start(state: State) -> Plan:
        index = replace(state.spec(JobKind.EMBED), payload={ON_ARRIVAL: True})
        return Plan(jobs=[*profile.start(state).jobs, index])

    after_job = {**profile.after_job, JobKind.PARSE: lambda state, job: start(state)}
    return replace(profile, start=start, after_job=after_job)


def allowed(spec: JobSpec) -> bool:
    """Whether the pipeline may queue this job on its own for a document that is as it is."""
    return spec.kind in _ALLOWED


def start(session: Session, document: Document, step: AiStep) -> list[Job]:
    """Run `step` for a document that is as it is. Returns the jobs it queued."""
    if not document.as_is:
        raise ConflictError("The AI steps of this document are already running or done.")
    if step is AiStep.EVERYTHING:
        return _everything(session, document)
    if document.status in BLOCKED:
        raise ConflictError("The document is not ready yet: wait until it is parsed.")
    state = State.load(session, document)
    if step is AiStep.EXPLANATIONS:
        specs = element_specs(state)
    elif document.genre is Genre.PAPER:
        raise InvalidInputError("Papers have no chapter summaries.", field="body.step")
    else:
        specs = summary_specs(state)
    return [job for spec in specs if (job := queue.enqueue(session, spec))]


def _everything(session: Session, document: Document) -> list[Job]:
    """Back to `parsed`, where the pipeline starts. A document still being parsed, or whose
    outline waits for a person, starts when that is done."""
    document.as_is = False
    if document.status not in BLOCKED:
        document.status = DocumentStatus.PARSED
    session.add(document)
    session.commit()
    return orchestrator.on_document_parsed(session, document)
