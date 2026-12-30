"""A person's change of how the queue runs, checked before it is stored."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from sqlmodel import Session, col, select

from app.jobs.queue_controls import QueueControls, queue_controls, set_queue_controls
from app.jobs.vocabulary import JobKind
from app.models import Document
from app.schemas.job import KindMode
from app.shared.errors import InvalidInputError

_BOOK_LISTS = ("first_documents", "held_documents", "focus_documents")


def change_queue(session: Session, given: Mapping[str, Any]) -> QueueControls:
    """Store the fields in `given` and keep the others. `None` means "leave it", but for the
    cap, where it means "no cap". A person's pause or resume replaces the queue's own reason."""
    changes = {
        key: value
        for key, value in given.items()
        if value is not None or key not in ("paused", "kinds", *_BOOK_LISTS)
    }
    if "paused" in changes:
        changes["paused_reason"] = None
    current = queue_controls(session)
    if "kinds" in changes:
        changes["kinds"] = merged_kinds(current.kinds, changes["kinds"])
    for key in _BOOK_LISTS:
        if key in changes:
            changes[key] = _known_documents(session, changes[key], field=key)
    changes |= held_or_focused(current, changes)
    return set_queue_controls(session, replace(current, **changes))


def merged_kinds(
    current: Mapping[JobKind, KindMode], given: Mapping[JobKind, KindMode | None]
) -> dict[JobKind, KindMode]:
    from app.distillation.application.transitions import ON_FAILURE

    for kind, mode in given.items():
        if mode == "skip" and kind not in ON_FAILURE:
            raise InvalidInputError(
                f"{kind.value} cannot be skipped: the stage after it waits for its output. "
                "Put it on hold instead.",
                field=f"kinds.{kind.value}",
            )
    merged = {**current, **given}
    return {kind: mode for kind, mode in merged.items() if mode is not None}


def held_or_focused(current: QueueControls, changes: Mapping[str, Any]) -> dict[str, Any]:
    """A book is held or focused, never both: the list given wins over the stored other.
    Returns what the other list becomes."""
    held, focus = changes.get("held_documents"), changes.get("focus_documents")
    if held is not None and focus is not None:
        if set(held) & set(focus):
            raise InvalidInputError(
                "A book cannot be both held and focused.", field="held_documents"
            )
        return {}
    if held is not None:
        return {"focus_documents": tuple(d for d in current.focus_documents if d not in held)}
    if focus is not None:
        return {"held_documents": tuple(d for d in current.held_documents if d not in focus)}
    return {}


def _known_documents(
    session: Session, ids: Sequence[uuid.UUID], *, field: str
) -> tuple[uuid.UUID, ...]:
    unique = tuple(dict.fromkeys(ids))
    found = set(session.exec(select(Document.id).where(col(Document.id).in_(unique))))
    if missing := [str(d) for d in unique if d not in found]:
        raise InvalidInputError(
            f"No document has the id {missing[0]}.", field=field, missing=missing
        )
    return unique
