"""Artifacts (§13): the review queue, version history, human writes, interactive imports.

Reads are open; writes need `X-API-Key`. Every approval (approve, edit, human write)
propagates upward through the orchestrator, e.g. a corrected section note re-queues its
chapter distillation (§7).
"""

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import LimitDep, OffsetDep, SessionDep
from app.api.encoded import kept
from app.api.pipeline import SkillsDirDep, pipeline_errors
from app.core.security import require_api_key
from app.distillation.application import artifact_queries, authoring, interactive
from app.distillation.domain.vocabulary import ArtifactType, Review
from app.models import Document
from app.schemas.artifact import (
    ArtifactCreate,
    ArtifactImport,
    ArtifactListItem,
    ArtifactPublic,
    CalloutTone,
    ReviewRequest,
)
from app.schemas.common import Page
from app.shared.errors import NotFoundError

router = APIRouter(prefix="/artifacts", tags=["artifacts"])


@router.get("", response_model=Page[ArtifactListItem], summary="List artifacts (review queue)")
@kept
def list_artifacts(
    session: SessionDep,
    limit: LimitDep = 50,
    offset: OffsetDep = 0,
    document_id: uuid.UUID | None = Query(default=None),
    type: ArtifactType | None = Query(default=None),
    review: Review | None = Query(default=None),
    tone: CalloutTone | None = Query(
        default=None, description="Only artifacts containing a callout of this tone."
    ),
    anchor_prefix: str | None = Query(
        default=None, max_length=200, pattern=r"^[a-z]+[0-9]+(/[a-z]+[0-9]+)*$"
    ),
    latest: bool = Query(
        default=False,
        description="Hide superseded rows: only versions no newer live version replaces.",
    ),
    body: bool = Query(
        default=True,
        description="`false` leaves the bodies out, and `citations` with them (the body's cites), "
        "for lists that only show what exists (a review queue, a book's chapters): they are "
        "most of the payload. `body` then holds only the skill's top-level `confidence`, when "
        "it reported one.",
    ),
) -> Page[ArtifactListItem]:
    """Newest first. Each item says whether it is `superseded` by a newer live version of
    its scope; `?latest=true&review=draft` is the work still to do."""
    wanted = artifact_queries.ArtifactFilter(
        document_id=document_id,
        type=type,
        review=review,
        tone=tone,
        anchor_prefix=anchor_prefix,
        latest=latest,
    )
    items, total = artifact_queries.page(session, wanted, bodies=body, limit=limit, offset=offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{artifact_id}", response_model=ArtifactPublic, summary="Get one artifact")
def get_artifact(artifact_id: uuid.UUID, session: SessionDep) -> ArtifactPublic:
    return ArtifactPublic.model_validate(artifact_queries.get_artifact(session, artifact_id))


@router.get(
    "/{artifact_id}/versions",
    response_model=list[ArtifactPublic],
    summary="Every version of this artifact's scope, oldest first",
)
def list_versions(artifact_id: uuid.UUID, session: SessionDep) -> list[ArtifactPublic]:
    rows = artifact_queries.versions(session, artifact_queries.get_artifact(session, artifact_id))
    return [ArtifactPublic.model_validate(row) for row in rows]


@router.post(
    "",
    response_model=ArtifactPublic,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_key)],
    summary="Write an artifact by hand (origin = human)",
)
def create_artifact(
    body: ArtifactCreate, session: SessionDep, skills_dir: SkillsDirDep
) -> ArtifactPublic:
    document = session.get(Document, body.document_id)
    if document is None:
        raise NotFoundError(f"Document {body.document_id} does not exist.")
    with pipeline_errors():
        artifact = authoring.create_human_artifact(
            session,
            document,
            body.type,
            body.body,
            anchor=body.anchor,
            note_id=body.note_id,
            skills_dir=skills_dir,
        )
    return ArtifactPublic.model_validate(artifact)


@router.post(
    "/import",
    response_model=ArtifactPublic,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_key)],
    summary="Import an interactive-mode skill result",
)
def import_artifact(
    body: ArtifactImport, session: SessionDep, skills_dir: SkillsDirDep
) -> ArtifactPublic:
    with pipeline_errors():
        artifact = interactive.import_output(
            session,
            skill=body.skill,
            document=body.document,
            anchor=body.anchor,
            input_hash=body.input_hash,
            output=body.output,
            note_id=body.note_id,
            params=body.params,
            model=body.model,
            force=body.force,
            skills_dir=skills_dir,
        )
    return ArtifactPublic.model_validate(artifact)


@router.post(
    "/{artifact_id}/review",
    response_model=ArtifactPublic,
    dependencies=[Depends(require_api_key)],
    summary="Approve, reject, edit (a new human version) or reopen (back to draft)",
    description=(
        "`reopen` undoes a verdict: approved or rejected → `draft`, `reviewed_at` cleared. "
        "`409` when the artifact is not approved/rejected, or when reopening a rejected row "
        "would give its input a second live artifact. Nothing built on the verdict is "
        "undone, except that the idea graph follows reopened concept links and search "
        "drops a reopened approved distillation at the next (queued) embed."
    ),
)
def review_artifact(
    artifact_id: uuid.UUID, body: ReviewRequest, session: SessionDep, skills_dir: SkillsDirDep
) -> ArtifactPublic:
    artifact = artifact_queries.get_artifact(session, artifact_id)
    with pipeline_errors():
        result = authoring.review(
            session, artifact, body.action, body=body.body, skills_dir=skills_dir
        )
    return ArtifactPublic.model_validate(result)
