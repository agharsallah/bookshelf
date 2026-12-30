"""What follows what, for a book: the rules `orchestrator` looks up and applies.

A rule only *reads* (`State`) and returns a `Plan`; nothing here enqueues or changes a row.
Papers have a profile of their own, built on the same pieces (`app.papers.application.profile`).
"""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from sqlmodel import Session, col, func, select

from app.audio.application import narration
from app.core.config import get_settings
from app.distillation.application import artifacts
from app.distillation.domain.stages import (
    ELEMENT_KINDS,
    GUIDE_PRIORITY,
    GUIDE_SKILL,
    ON_ARRIVAL,
    PRIORITY,
    RANK,
    element_job,
)
from app.distillation.domain.vocabulary import ArtifactType, Review
from app.distillation.infrastructure.skills import load_catalogue
from app.graph.application import pipeline as graph
from app.jobs.queue import JobSpec
from app.jobs.vocabulary import JobKind, JobState
from app.library.application.outline_tree import read_tree
from app.library.domain.tree import Tree
from app.library.domain.vocabulary import DocumentStatus
from app.models import Artifact, Document, Job, Node
from app.settings.application.auto_derive import derive_spec, eligible, group_of, stored_auto_derive

# A side effect a rule asks for: runs inside `_apply`, may return more jobs to enqueue.
Effect = Callable[[Session], list[JobSpec]]


@dataclass(slots=True)
class Plan:
    jobs: list[JobSpec] = field(default_factory=list)
    status: DocumentStatus | None = None
    effects: list[Effect] = field(default_factory=list)


@dataclass(slots=True)
class State:
    """What rules may look at: the document, its tree, its live artifacts and jobs."""

    session: Session
    document: Document
    tree: Tree
    _scopes: dict[ArtifactType, set[str | None]] = field(default_factory=dict)

    @classmethod
    def load(cls, session: Session, document: Document) -> "State":
        return cls(session=session, document=document, tree=read_tree(session, document))

    def has(self, kind: ArtifactType, anchor: str | None) -> bool:
        """A live (non-rejected) artifact of `kind` exists for this scope."""
        if kind not in self._scopes:
            found = artifacts.preferred(self.session, self.document.id, [kind])
            self._scopes[kind] = {scope for _, scope in found}
        return anchor in self._scopes[kind]

    def live_jobs(self, kinds: frozenset[JobKind]) -> int:
        return int(
            self.session.exec(
                select(func.count())
                .select_from(Job)
                .where(
                    Job.document_id == self.document.id,
                    col(Job.kind).in_(list(kinds)),
                    col(Job.state).in_([JobState.QUEUED, JobState.RUNNING]),
                )
            ).one()
        )

    def spec(self, kind: JobKind, anchor: str | None = None) -> JobSpec:
        return JobSpec(
            kind=kind, document_id=self.document.id, anchor=anchor, priority=PRIORITY[kind]
        )

    def guide_spec(self) -> JobSpec:
        """The `derive` job for the book guide, keyed like a manual run (`skill:<name>`) so
        the queue dedupes the two."""
        return JobSpec(
            kind=JobKind.DERIVE,
            document_id=self.document.id,
            skill=GUIDE_SKILL,
            input_hash=f"skill:{GUIDE_SKILL}",
            priority=GUIDE_PRIORITY,
        )

    def node(self, anchor: str | None) -> Node | None:
        return self.tree.by_anchor.get(anchor) if anchor is not None else None


def _section_jobs(state: State) -> list[JobSpec]:
    return [
        state.spec(JobKind.DISTIL_SECTION, scope.anchor)
        for chapter in state.tree.chapters()
        for scope in state.tree.section_scopes(chapter)
    ]


def element_specs(state: State) -> list[JobSpec]:
    return [
        state.spec(kind, leaf.anchor)
        for leaf in state.tree.leaves()
        if (kind := element_job(leaf)) is not None
    ]


def summary_specs(state: State) -> list[JobSpec]:
    return [state.spec(JobKind.SUMMARIZE, ch.anchor) for ch in state.tree.chapters()]


def start_distillation(state: State) -> Plan:
    """A parsed document: explain its elements, summarize chapters, then distil."""
    if state.document.status is not DocumentStatus.PARSED:
        return Plan()
    elements, summaries = element_specs(state), summary_specs(state)
    if elements:  # section notes wait for the element explanations they will cite
        return Plan(jobs=elements + summaries, status=DocumentStatus.ENRICHING)
    return Plan(jobs=summaries + _section_jobs(state), status=DocumentStatus.DISTILLING)


def element_finished(state: State, job: Job) -> Plan:
    """The last element explanation (done, skipped or failed) releases the section notes."""
    if state.live_jobs(ELEMENT_KINDS):
        return Plan()
    return Plan(jobs=_section_jobs(state), status=DocumentStatus.DISTILLING)


def _chapter_if_complete(state: State, anchor: str | None) -> Plan:
    node = state.node(anchor)
    chapter = state.tree.chapter_of(node) if node is not None else None
    if chapter is None:
        return Plan()
    scopes = state.tree.section_scopes(chapter)
    if all(state.has(ArtifactType.SECTION_NOTE, s.anchor) for s in scopes):
        return Plan(jobs=[state.spec(JobKind.DISTIL_CHAPTER, chapter.anchor)])
    return Plan()


def _brief_if_complete(state: State) -> Plan:
    chapters = state.tree.chapters()
    if chapters and all(state.has(ArtifactType.CHAPTER_DISTILLATION, c.anchor) for c in chapters):
        return Plan(jobs=[state.spec(JobKind.BRIEF), state.guide_spec()])
    return Plan()


def section_finished(state: State, job: Job) -> Plan:
    return _chapter_if_complete(state, job.anchor)


def chapter_finished(state: State, job: Job) -> Plan:
    return _brief_if_complete(state)


def brief_finished(state: State, job: Job) -> Plan:
    """A brief run that was an idempotency hit on an *approved* brief (e.g. after a re-parse
    changed nothing it reads) counts as that approval: index again, as `brief_approved`.
    A new brief waits for a human, as always."""
    covering = (job.result or {}).get("artifact_id") if job.state is JobState.SKIPPED else None
    brief = state.session.get(Artifact, uuid.UUID(covering)) if isinstance(covering, str) else None
    if brief is None or brief.review is not Review.APPROVED:
        return Plan()
    return brief_approved(state, brief)


def derive_finished(state: State, job: Job) -> Plan:
    """A narrated skill's script (new, or an unchanged input's existing one) is voiced by
    the cast the job asked for (`payload.voices`, set by `POST /jobs`)."""
    voices = job.payload.get("voices")
    made = (job.result or {}).get("artifact_id")
    if not isinstance(voices, list) or not isinstance(made, str):
        return Plan()
    script = state.session.get(Artifact, uuid.UUID(made))
    if script is None or script.type is not ArtifactType.AUDIO_SUMMARY:
        return Plan()
    return Plan(jobs=[narration.narrate_spec(script, [str(v) for v in voices])])


def indexed_on_arrival(state: State, job: Job) -> bool:
    """An `embed` queued while the document was as it is, ending after its AI steps started
    but before it is distilled: the concept links must wait for the brief's own embed."""
    early = RANK.get(state.document.status, -1) < RANK[DocumentStatus.DISTILLED]
    return early and not state.document.as_is and bool((job.payload or {}).get(ON_ARRIVAL))


def embed_finished(state: State, job: Job) -> Plan:
    if indexed_on_arrival(state, job):
        return Plan()
    return Plan(jobs=[state.spec(JobKind.LINK_CONCEPTS)], status=DocumentStatus.INDEXED)


def _refresh_graph(state: State) -> Effect:
    """Sync the idea graph with the document's effective `concept_links` (§11)."""
    document_id = state.document.id
    return lambda session: graph.refresh_document(session, document_id)


def link_finished(state: State, job: Job) -> Plan:
    """The link job's artifact (unless it waits in `needs_review`) enters the graph."""
    if graph.is_graph_job(job):  # merge and bridge proposals wait for a human; nothing follows
        return Plan()
    return Plan(status=DocumentStatus.LINKED, effects=[_refresh_graph(state)])


def section_approved(state: State, artifact: Artifact) -> Plan:
    """A corrected section note changes the chapter's inputs: re-distil the chapter."""
    return _chapter_if_complete(state, artifact.anchor)


def chapter_approved(state: State, artifact: Artifact) -> Plan:
    return _brief_if_complete(state)


def _auto_derive(document: Document) -> Effect:
    """The study material the settings ask a distilled book to make on its own."""

    def specs(session: Session) -> list[JobSpec]:
        catalogue = load_catalogue(get_settings().skills_dir)
        allowed = eligible(catalogue, group_of(document.genre))
        chosen = stored_auto_derive(session).get("book", [])
        return [derive_spec(allowed[name], document.id) for name in chosen if name in allowed]

    return specs


def brief_approved(state: State, artifact: Artifact) -> Plan:
    return Plan(
        jobs=[state.spec(JobKind.EMBED)],
        status=DocumentStatus.DISTILLED,
        effects=[_auto_derive(state.document)],
    )


def guide_approved(state: State, artifact: Artifact) -> Plan:
    """The guide usually lands after the brief's embed ran: re-index an indexed document
    so search sees it. Before that, the brief's own embed picks it up."""
    if RANK.get(state.document.status, -1) >= RANK[DocumentStatus.INDEXED]:
        return Plan(jobs=[state.spec(JobKind.EMBED)])
    return Plan()


def links_reviewed(state: State, artifact: Artifact) -> Plan:
    """Approve, edit or reject of a `concept_links`: the graph follows the effective version
    (a rejection falls back to the previous one, or withdraws the document's links)."""
    return Plan(effects=[_refresh_graph(state)])


def element_approved(state: State, artifact: Artifact) -> Plan:
    """An approved (possibly low-confidence) explanation now feeds its section note."""
    node = state.node(artifact.anchor)
    scope = state.tree.scope_of(node) if node is not None else None
    if scope is None:
        return Plan()
    return Plan(jobs=[state.spec(JobKind.DISTIL_SECTION, scope.anchor)])


JobRule = Callable[[State, Job], Plan]

ReviewRule = Callable[[State, Artifact], Plan]

AFTER_JOB: dict[JobKind, JobRule] = {
    JobKind.PARSE: lambda state, job: start_distillation(state),
    **dict.fromkeys(ELEMENT_KINDS, element_finished),
    JobKind.DISTIL_SECTION: section_finished,
    JobKind.DISTIL_CHAPTER: chapter_finished,
    JobKind.BRIEF: brief_finished,
    JobKind.DERIVE: derive_finished,
    JobKind.EMBED: embed_finished,
    JobKind.LINK_CONCEPTS: link_finished,
}

# Failed (or cancelled) jobs only unblock barriers; they never count as the stage's output.
ON_FAILURE = ELEMENT_KINDS

AFTER_APPROVAL: dict[ArtifactType, ReviewRule] = {
    ArtifactType.SECTION_NOTE: section_approved,
    ArtifactType.CHAPTER_DISTILLATION: chapter_approved,
    ArtifactType.BOOK_BRIEF: brief_approved,
    ArtifactType.BOOK_GUIDE: guide_approved,
    ArtifactType.CONCEPT_LINKS: links_reviewed,
    **dict.fromkeys(artifacts.ELEMENT_TYPES, element_approved),
}

AFTER_REJECTION: dict[ArtifactType, ReviewRule] = {
    ArtifactType.CONCEPT_LINKS: links_reviewed,
}


@dataclass(frozen=True, slots=True)
class Rules:
    """A pipeline profile (Papers P2): how a parsed document starts, and the tables.
    `after_reopen` runs when an approved or rejected verdict is undone (`on_reopen`)."""

    start: Callable[[State], Plan]
    after_job: Mapping[JobKind, JobRule]
    after_approval: Mapping[ArtifactType, ReviewRule]
    after_rejection: Mapping[ArtifactType, ReviewRule]
    after_reopen: Mapping[ArtifactType, ReviewRule] = field(default_factory=dict)


BOOK_RULES = Rules(start_distillation, AFTER_JOB, AFTER_APPROVAL, AFTER_REJECTION)
