"""Reading artifacts: the review queue, one artifact, and every version of a scope."""

import typing
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import cast, exists, func, literal, or_
from sqlalchemy.dialects.postgresql import JSONPATH
from sqlalchemy.orm import QueryableAttribute, aliased, defer
from sqlmodel import Session, col, select

from app.distillation.domain.vocabulary import ArtifactType, Review
from app.models import Artifact
from app.schemas.artifact import ArtifactListItem, ArtifactPublic, CalloutTone
from app.shared.errors import NotFoundError

# Any callout of the given tone, at any depth of the body (write-brief nests blocks).
# `strict`: lax mode auto-unwraps arrays under `.**` and returns each match twice.
_TONE_PATH = 'strict $.** ? (@.type == "callout" && @.tone == $tone)'


_Newer = aliased(Artifact)
# A newer live (non-rejected) version of the same scope exists: e.g. a human edit, or a
# re-run. Scope = (document, anchor, type, note, variant), so two notes on one anchor, or
# two episodes of one book's audio summary, stay apart.
SUPERSEDED = exists().where(
    col(_Newer.document_id) == col(Artifact.document_id),
    col(_Newer.type) == col(Artifact.type),
    col(_Newer.anchor).is_not_distinct_from(Artifact.anchor),
    col(_Newer.note_id).is_not_distinct_from(Artifact.note_id),
    col(_Newer.variant).is_not_distinct_from(Artifact.variant),
    col(_Newer.version) > col(Artifact.version),
    col(_Newer.review) != Review.REJECTED,
)


@dataclass(frozen=True, slots=True)
class ArtifactFilter:
    """Which artifacts a list shows; what is None does not narrow it."""

    document_id: uuid.UUID | None = None
    type: ArtifactType | None = None
    review: Review | None = None
    tone: CalloutTone | None = None  # only those containing a callout of this tone
    anchor_prefix: str | None = None
    latest: bool = False  # hide superseded rows

    def conditions(self) -> list[Any]:
        found: list[Any] = []
        if self.document_id is not None:
            found.append(Artifact.document_id == self.document_id)
        if self.type is not None:
            found.append(Artifact.type == self.type)
        if self.review is not None:
            found.append(Artifact.review == self.review)
        if self.anchor_prefix is not None:
            below = col(Artifact.anchor).startswith(self.anchor_prefix + "/")
            found.append(or_(col(Artifact.anchor) == self.anchor_prefix, below))
        if self.tone is not None:
            found.append(func.jsonb_path_exists(Artifact.body, *_tone(self.tone)))
        if self.latest:
            found.append(~SUPERSEDED)
        return found


def _tone(tone: CalloutTone) -> tuple[Any, Any]:
    return cast(literal(_TONE_PATH), JSONPATH), func.jsonb_build_object("tone", tone)


def get_artifact(session: Session, artifact_id: uuid.UUID) -> Artifact:
    artifact = session.get(Artifact, artifact_id)
    if artifact is None:
        raise NotFoundError(f"Artifact {artifact_id} does not exist.")
    return artifact


# SQLModel types the columns as their Python values; they are the mapped attributes `defer` takes.
_HEAVY = [typing.cast(QueryableAttribute[Any], c) for c in (Artifact.body, Artifact.citations)]


def _columns(artifact: Artifact, **override: Any) -> dict[str, Any]:
    """The artifact's public fields; an overridden one (a deferred body) is never read."""
    fields = (name for name in ArtifactPublic.model_fields if name not in override)
    return {name: getattr(artifact, name) for name in fields} | override


def _light(confidence: str | None) -> dict[str, Any]:
    """What a list without bodies sends in their place: no citations, and of the body only
    the confidence the review queue filters by."""
    return {"body": {} if confidence is None else {"confidence": confidence}, "citations": []}


def page(
    session: Session, wanted: ArtifactFilter, *, bodies: bool, limit: int, offset: int
) -> tuple[list[ArtifactListItem], int]:
    """Newest first, with how many there are in all."""
    filters = wanted.conditions()
    total = session.exec(select(func.count()).select_from(Artifact).where(*filters)).one()
    matched = (
        func.jsonb_path_query_array(Artifact.body, *_tone(wanted.tone))
        if wanted.tone
        else literal(None)
    )
    confidence = literal(None) if bodies else col(Artifact.body)["confidence"].astext
    query = select(Artifact, matched, SUPERSEDED.label("superseded"), confidence)
    if not bodies:
        query = query.options(*(defer(c, raiseload=True) for c in _HEAVY))
    rows = session.exec(
        query.where(*filters)
        .order_by(col(Artifact.created_at).desc(), col(Artifact.version).desc())
        .offset(offset)
        .limit(limit)
    ).all()
    items = [
        ArtifactListItem.model_validate(
            {
                **_columns(artifact, **({} if bodies else _light(said))),
                "matched_blocks": blocks,
                "superseded": superseded,
            }
        )
        for artifact, blocks, superseded, said in rows
    ]
    return items, int(total)


def versions(session: Session, artifact: Artifact) -> list[Artifact]:
    """Every version of the artifact's scope, oldest first. Two notes on one anchor each have
    their own history."""
    return list(
        session.exec(
            select(Artifact)
            .where(
                Artifact.document_id == artifact.document_id,
                Artifact.type == artifact.type,
                col(Artifact.anchor).is_not_distinct_from(artifact.anchor),
                col(Artifact.note_id).is_not_distinct_from(artifact.note_id),
                col(Artifact.variant).is_not_distinct_from(artifact.variant),
            )
            .order_by(col(Artifact.version))
        ).all()
    )
