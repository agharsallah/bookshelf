"""Run one skill-backed job end to end (§7 sequence diagram).

    select inputs → input_hash → live artifact for (type, hash, version)? → skip
                                                         else → render → claude -p
    → hard gates (schema, anchors; retry once) → soft gates → insert artifact

Interactive imports reuse `prepare` and `build_artifact`, so both run modes produce the
same rows through the same gates.
"""

import dataclasses
import logging
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlmodel import Session, select

from app.core.config import get_settings
from app.db.session import release
from app.distillation.application import artifacts, ceiling
from app.distillation.application.model_runner import ModelRunner, OutputError, run_structured
from app.distillation.application.selectors.registry import select_inputs
from app.distillation.domain import gates
from app.distillation.domain.bodies import plain_text
from app.distillation.domain.hashing import input_hash
from app.distillation.domain.repair import repair_blocks
from app.distillation.domain.selection import Selection, SelectorError
from app.distillation.domain.skill import (
    ParamError,
    ParamValue,
    Skill,
    render_prompt,
    skill_for_job_kind,
)
from app.distillation.domain.vocabulary import ArtifactType, Origin, RunMode, Tier
from app.distillation.infrastructure.skills import load_catalogue
from app.jobs.registry import HandlerResult, PermanentJobError
from app.jobs.vocabulary import JobKind, JobState
from app.library.application.outline_tree import read_tree
from app.models import Artifact, Document, Job
from app.papers.domain import checks

logger = logging.getLogger(__name__)

# Every JobKind whose work is a skill run (parse, embed, export are plain Python).
SKILL_JOB_KINDS = frozenset(
    {
        JobKind.DESCRIBE_FIGURE,
        JobKind.EXPLAIN_CODE,
        JobKind.DESCRIBE_MATH,
        JobKind.EXPLAIN_TABLE,
        JobKind.SUMMARIZE,
        JobKind.DISTIL_SECTION,
        JobKind.DISTIL_CHAPTER,
        JobKind.BRIEF,
        JobKind.STRUCTURE_NOTE,
        JobKind.LINK_CONCEPTS,
        JobKind.DERIVE,
        JobKind.DISTIL_PAPER_SECTION,  # papers (app.papers.application.profile)
        JobKind.DISSECT_PAPER,
        JobKind.LINK_PAPER_CONCEPTS,
    }
)


@dataclass(frozen=True, slots=True)
class Prepared:
    """A skill bound to one scope: its exact inputs and their hash."""

    skill: Skill
    document: Document
    anchor: str | None
    note_id: uuid.UUID | None
    selection: Selection
    input_hash: str
    # Resolved run parameters (every declared one), and the episode they name.
    params: Mapping[str, ParamValue] = dataclasses.field(default_factory=dict)
    variant: str | None = None

    @property
    def tier(self) -> Tier:
        return self.skill.meta.tier_for(self.anchor, self.note_id)

    @property
    def artifact_type(self) -> ArtifactType:
        if self.skill.meta.artifact_type is None:
            raise SelectorError(f"{self.skill.name} is interactive-only and stores no artifact")
        return self.skill.meta.artifact_type


def find_document(session: Session, ref: str | uuid.UUID) -> Document | None:
    """A document by id or slug."""
    if isinstance(ref, uuid.UUID):
        return session.get(Document, ref)
    try:
        return session.get(Document, uuid.UUID(ref))
    except ValueError:
        return session.exec(select(Document).where(Document.slug == ref)).first()


def prepare(
    session: Session,
    skill: Skill,
    document: Document,
    anchor: str | None,
    *,
    note_id: uuid.UUID | None = None,
    media_dir: Path | None = None,
    params: Mapping[str, object] | None = None,
) -> Prepared:
    """Bind `skill` to one scope. `params` are the run's parameters (defaults filled in;
    `ParamError` for unknown ones or values outside their choices): they join the inputs
    as `params`, so each set has its own `input_hash` and its own `variant`."""
    resolved = skill.meta.resolve_params(params)
    selection = select_inputs(
        session,
        skill.meta.selector_for(anchor, note_id),
        document,
        anchor,
        note_id=note_id,
        media_dir=media_dir,
        section_scope=skill.meta.scope == "section",
    )
    if anchor is None and note_id is not None:  # a note's scope is the passage it annotates
        anchor = selection.inputs.get("scope", {}).get("anchor")
    if resolved:
        selection = dataclasses.replace(selection, inputs={**selection.inputs, "params": resolved})
    return Prepared(
        skill=skill,
        document=document,
        anchor=anchor,
        note_id=note_id,
        selection=selection,
        input_hash=input_hash(skill.name, skill.version, selection.inputs),
        params=resolved,
        variant=skill.meta.variant_of(resolved),
    )


def sibling_texts(session: Session, prepared: Prepared) -> dict[str, str]:
    """Other section notes of the same chapter, for the duplication gate."""
    if prepared.artifact_type is not ArtifactType.SECTION_NOTE or prepared.anchor is None:
        return {}
    tree = read_tree(session, prepared.document)
    node = tree.by_anchor.get(prepared.anchor)
    chapter = tree.chapter_of(node) if node is not None else None
    if chapter is None:
        return {}
    kind = ArtifactType.SECTION_NOTE
    notes = artifacts.preferred(session, prepared.document.id, [kind])
    return {
        scope.anchor: plain_text(notes[(kind, scope.anchor)].body)
        for scope in tree.section_scopes(chapter)
        if scope.anchor != prepared.anchor and (kind, scope.anchor) in notes
    }


def output_problems(prepared: Prepared, output: dict[str, Any]) -> list[str]:
    """Hard gates: schema and anchors, then (once the shape holds) the skill's cross-field
    rules (`app.papers.domain.checks`)."""
    problems = gates.output_problems(
        prepared.skill.schema, output, prepared.selection.valid_anchors
    )
    if problems:
        return problems
    return checks.problems(prepared.skill.name, output, prepared.selection)


def build_artifact(
    session: Session,
    prepared: Prepared,
    output: dict[str, Any],
    *,
    run_mode: RunMode,
    model: str | None,
    schema_retry: bool = False,
    repairs: Sequence[str] = (),
) -> Artifact:
    """Score an output that passed the hard gates and wrap it in an unsaved artifact."""
    report = gates.evaluate(
        output,
        config=prepared.skill.meta.gates,
        valid_anchors=prepared.selection.valid_anchors,
        source_words=prepared.selection.source_words,
        element=prepared.selection.element,
        siblings=sibling_texts(session, prepared),
        schema_retry=schema_retry,
        visible_anchors=prepared.selection.visible_anchors,
        repairs=repairs,
        chapters=prepared.selection.chapters,
        minutes=_minutes(prepared.params),
        sources=gates.block_texts(prepared.selection.inputs),
    )
    return Artifact(
        document_id=prepared.document.id,
        anchor=prepared.anchor,
        note_id=prepared.note_id,
        variant=prepared.variant,
        type=prepared.artifact_type,
        version=0,  # assigned on insert
        origin=Origin.SKILL,
        skill=prepared.skill.name,
        skill_version=prepared.skill.version,
        model=model,
        run_mode=run_mode,
        tier=prepared.tier,
        input_hash=prepared.input_hash,
        body=output,
        citations=artifacts.citations_of(output),
        gates=report.as_json(),
        review=report.review,
    )


def _minutes(params: Mapping[str, ParamValue]) -> float | None:
    """How long a spoken output should last, for the `words_per_minute` gate."""
    minutes = params.get("minutes")
    return float(minutes) if isinstance(minutes, int) else None


# --- The batch handler body ---------------------------------------------------------


def resolve_skill(catalogue: dict[str, Skill], job: Job) -> Skill:
    if job.kind is JobKind.DERIVE:
        name = job.skill or job.payload.get("skill")
        skill = catalogue.get(name) if isinstance(name, str) else None
        if skill is None:
            raise PermanentJobError(f"derive job names no known skill (got {name!r})")
        return skill
    skill = skill_for_job_kind(catalogue, job.kind)
    if skill is None:
        raise PermanentJobError(f"no skill package declares job_kind {job.kind.value}")
    return skill


def _note_id(job: Job) -> uuid.UUID | None:
    raw = job.payload.get("note_id")
    if raw is None:
        return None
    try:
        return uuid.UUID(str(raw))
    except ValueError as exc:
        raise PermanentJobError(f"payload.note_id is not a uuid: {raw!r}") from exc


def execute_skill_job(
    session: Session,
    job: Job,
    *,
    runner: ModelRunner,
    skills_dir: Path | None = None,
    media_dir: Path | None = None,
    max_runs: int | None = None,
) -> HandlerResult:
    settings = get_settings()
    skill = resolve_skill(load_catalogue(skills_dir or settings.skills_dir), job)
    if skill.meta.job_kind is None or skill.meta.artifact_type is None:
        return HandlerResult(
            state=JobState.SKIPPED, result={"reason": f"{skill.name} is interactive-only"}
        )
    document = session.get(Document, job.document_id) if job.document_id else None
    if document is None:
        raise PermanentJobError("skill jobs need an existing document_id")
    job.skill, job.skill_version = skill.name, skill.version

    params = job.payload.get("params")
    try:
        prepared = prepare(
            session,
            skill,
            document,
            job.anchor,
            note_id=_note_id(job),
            media_dir=media_dir,
            params=params if isinstance(params, dict) else None,
        )
    except SelectorError as exc:
        raise PermanentJobError(f"cannot select inputs: {exc}") from exc
    except ParamError as exc:
        raise PermanentJobError(f"bad params: {exc}") from exc

    force = bool(job.payload.get("force"))
    existing = artifacts.find_live(
        session, prepared.artifact_type, prepared.input_hash, skill.version
    )
    if existing is not None and not force:
        return _skipped(existing, prepared)

    prompt = render_prompt(skill.prompt, prepared.selection.prompt_inputs())
    release(session)  # no transaction open through the CLI run(s)
    limit = max_runs or settings.max_runs_per_document
    counted = ceiling.metered(runner, session, job, document, SKILL_JOB_KINDS, limit)
    try:
        run = run_structured(
            counted,
            prompt,
            tier=prepared.tier,
            validate=lambda output: output_problems(prepared, output),
            images=prepared.selection.images if skill.meta.vision else (),
            repair=repair_blocks,
        )
    except OutputError as exc:
        raise PermanentJobError(f"output rejected after one retry: {exc}") from exc

    artifact = build_artifact(
        session,
        prepared,
        run.output,
        run_mode=RunMode.BATCH,
        model=run.model,
        schema_retry=run.retried,
        repairs=run.repairs,
    )
    try:
        artifact = artifacts.insert(session, artifact, supersede=force)
    except artifacts.ArtifactExistsError as exc:  # a concurrent worker got there first
        return _skipped(exc.existing, prepared)
    from app.distillation.application import (
        auto_approval,  # lazy: the orchestrator imports the graph, then us
    )

    artifact = auto_approval.settle(session, artifact)
    logger.info(
        "Artifact stored",
        extra={
            "skill": skill.name,
            "artifact_id": str(artifact.id),
            "review": artifact.review.value,
            "grounding": artifact.gates.get("grounding"),
            "repairs": run.repairs,
        },
    )
    return HandlerResult(
        result={
            "artifact_id": str(artifact.id),
            "version": artifact.version,
            "review": artifact.review.value,
            "input_hash": prepared.input_hash,
            "variant": artifact.variant,
            "gates": artifact.gates,
            "model": run.model,
        },
        cost_tokens=run.cost_tokens,
    )


def _skipped(existing: Artifact, prepared: Prepared) -> HandlerResult:
    return HandlerResult(
        state=JobState.SKIPPED,
        result={
            "reason": "unchanged input",
            "artifact_id": str(existing.id),
            "input_hash": prepared.input_hash,
        },
    )
