"""The §7 state machine: what to enqueue next when a job finishes or a human reviews.

Three lookup tables drive everything, so the pipeline reads top to bottom:

    AFTER_JOB[kind](state, job)            -> Plan  (worker, after every terminal job)
    AFTER_APPROVAL[type](state, artifact)  -> Plan  (review API, approve / edit / human write)
    AFTER_REJECTION[type](state, artifact) -> Plan  (review API, reject)

A rule only *reads* (`State`) and returns a `Plan`; `_apply` runs the plan's effects (graph
writes, which may hand back more jobs), enqueues, and moves the document status forward.
Enqueueing is always safe to repeat: the queue dedupes queued work and the handler skips
unchanged inputs, so rules may over-enqueue but never pay twice.

Pipeline order per document:

    parse → describe_figure · explain_code · describe_math · explain_table · summarize
          → (all element jobs finished) distil_section per section scope
          → (all section notes of a chapter) distil_chapter
          → (every chapter distilled) brief + the book guide (derive: write-guide)
          → human approves the brief → embed
          → link_concepts → linked
          → (concept_links applied to the idea graph) dedup: link_concepts, mode=dedup

Pills (docs/PILLS.md §4) follow every entry point: a job that stored a harvestable artifact,
or a review that moved the preferred version, queues the document's `harvest_pills`
(`app.pills.application.triggers`), whatever the profile. It is queued beside the pipeline, so the
entry points' return values (the pipeline's own jobs) leave it out.

A paper (`genre = paper`) runs its own profile, `app.papers.application.profile` (docs/PAPERS.md
§3):
`rules_for(document)` picks the tables, so book rules stay as they are. A document added as it
is (`as_is`) keeps its profile without the jobs that need a model
(`app.distillation.application.as_is`).
"""

import logging

from sqlmodel import Session

from app.distillation.application.transitions import (
    BOOK_RULES,
    ON_FAILURE,
    Plan,
    Rules,
    State,
    links_reviewed,
)
from app.distillation.domain.stages import (
    BLOCKED,
    RANK,
)
from app.distillation.domain.vocabulary import ArtifactType, Review
from app.jobs import queue
from app.jobs.vocabulary import JobKind, JobState
from app.library.domain.vocabulary import DocumentStatus, Genre
from app.models import Artifact, Document, Job
from app.pills.application import triggers as pill_triggers
from app.retrieval.application.points import INDEXED_TYPES

logger = logging.getLogger(__name__)


# --- Rules -----------------------------------------------------------------------------


def rules_for(document: Document) -> Rules:
    """The document's profile: a paper's lives in `app.papers.application.profile`."""
    rules = BOOK_RULES
    if document.genre is Genre.PAPER:
        from app.papers.application.profile import (
            RULES,  # lazy: the profile is built on State and Plan
        )

        rules = RULES
    if not document.as_is:
        return rules
    from app.distillation.application import as_is  # lazy, as above

    return as_is.rules(rules)


# --- Entry points ---------------------------------------------------------------------


def _state(session: Session, document_id: object) -> State | None:
    document = session.get(Document, document_id)
    if document is None or document.status in BLOCKED:
        return None
    return State.load(session, document)


def _advance(document: Document, target: DocumentStatus) -> bool:
    if RANK[target] > RANK.get(document.status, -1):
        document.status = target
        return True
    return False


def _apply(state: State, plan: Plan) -> list[Job]:
    held = state.document.as_is  # no AI step on its own: no distilling, no jobs for a model
    if held and plan.status is not DocumentStatus.INDEXED:
        plan.status = None
    if plan.status is not None and _advance(state.document, plan.status):
        state.session.add(state.document)
        state.session.commit()
    specs = list(plan.jobs)
    for effect in plan.effects:
        specs.extend(effect(state.session))
    if held:
        from app.distillation.application import as_is  # lazy: built on State and Plan

        specs = [spec for spec in specs if as_is.allowed(spec)]
    queued = [job for spec in specs if (job := queue.enqueue(state.session, spec))]
    if specs or plan.status:
        logger.info(
            "Pipeline advanced",
            extra={
                "document_id": str(state.document.id),
                "status": state.document.status.value,
                "enqueued": [f"{j.kind.value}:{j.anchor or '-'}" for j in queued],
            },
        )
    return queued


def on_job_done(session: Session, job: Job) -> list[Job]:
    """Advance the document after a terminal job. Returns the jobs it enqueued."""
    document = session.get(Document, job.document_id) if job.document_id is not None else None
    rule = rules_for(document).after_job.get(job.kind) if document is not None else None
    # A job cancelled by a person (or of a kind turned off) produced nothing: like a failure,
    # it only releases barriers (a cancelled embed must not make the document `indexed`).
    cancelled = job.state is JobState.SKIPPED and job.error in queue.NOT_RUN
    finished = job.state is JobState.DONE or (job.state is JobState.SKIPPED and not cancelled)
    pill_triggers.after_job(session, job)  # docs/PILLS.md §4, queued beside the pipeline
    if rule is None:
        return []
    if not finished and not (
        (job.state is JobState.FAILED or cancelled) and job.kind in ON_FAILURE
    ):
        return []
    state = _state(session, job.document_id)
    return _apply(state, rule(state, job)) if state is not None else []


def on_review(session: Session, artifact: Artifact) -> list[Job]:
    """Propagate a review: an approval (approve, edit, or a human-authored artifact) moves
    the pipeline upward (§7); a rejection lets the rules that consumed the artifact undo it."""
    document = session.get(Document, artifact.document_id)
    rules = rules_for(document) if document is not None else BOOK_RULES
    tables = {Review.APPROVED: rules.after_approval, Review.REJECTED: rules.after_rejection}
    rule = tables[artifact.review].get(artifact.type) if artifact.review in tables else None
    pill_triggers.after_artifact(session, artifact)  # the preferred version may have moved
    if rule is None:
        return []
    state = _state(session, artifact.document_id)
    return _apply(state, rule(state, artifact)) if state is not None else []


def on_reopen(session: Session, artifact: Artifact, *, was_approved: bool) -> list[Job]:
    """A verdict was undone (approved/rejected → draft). Deliberately conservative:

    * nothing built on the approval is withdrawn: a reopened section note keeps its chapter
      distillation, a reopened brief leaves the document `distilled` and its links alone;
    * `concept_links`: the graph follows the effective version, which just changed;
    * an approved, indexed type on an already indexed document queues `embed`, so search
      (approved content only) drops it; its previous approved version, if any, comes back.
    """
    pill_triggers.after_artifact(session, artifact)  # the preferred version moved
    state = _state(session, artifact.document_id)
    if state is None:
        return []
    plan = (
        links_reviewed(state, artifact) if artifact.type is ArtifactType.CONCEPT_LINKS else Plan()
    )
    indexed = RANK.get(state.document.status, -1) >= RANK[DocumentStatus.INDEXED]
    if was_approved and indexed and artifact.type in INDEXED_TYPES:
        plan.jobs.append(state.spec(JobKind.EMBED))
    rule = rules_for(state.document).after_reopen.get(artifact.type)
    if rule is not None:  # a profile's own reaction (papers: re-materialize the claims)
        extra = rule(state, artifact)
        plan.jobs.extend(extra.jobs)
        plan.effects.extend(extra.effects)
    return _apply(state, plan)


def on_document_parsed(session: Session, document: Document) -> list[Job]:
    """Start the pipeline for a `parsed` document (e.g. after a human fixed the outline)."""
    state = _state(session, document.id)
    return _apply(state, rules_for(document).start(state)) if state is not None else []
