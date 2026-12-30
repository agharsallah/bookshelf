"""`queue`: whether the job queue is paused, how many jobs may run at once, and what goes first.

`app.jobs.queue.claim` reads it in SQL, so every worker obeys a change on its next claim.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import get_args

from sqlmodel import Session

from app.jobs.vocabulary import JobKind
from app.schemas.job import KindMode
from app.settings.application.store import read, save

KIND_MODES: tuple[KindMode, ...] = get_args(KindMode)


@dataclass(frozen=True, slots=True)
class QueueControls:
    """`paused`: claim nothing (running jobs finish). `max_running`: jobs running at once
    across every worker (`None`: as many as the workers have slots). `paused_reason`: why
    the queue paused itself (a usage limit), `None` when a person paused it; a resume
    clears it. `kinds`: a kind's mode, `first`, `hold` or `skip` (`app.jobs.queue`);
    kinds left out run as usual. `first_documents`: books whose jobs go first.
    `held_documents`: books whose jobs wait. `focus_documents`: when set, the only books
    whose jobs run. A book is never both held and focused (`PATCH /jobs/queue`)."""

    paused: bool = False
    max_running: int | None = None
    paused_reason: str | None = None
    kinds: Mapping[JobKind, KindMode] = field(default_factory=dict)
    first_documents: tuple[uuid.UUID, ...] = ()
    held_documents: tuple[uuid.UUID, ...] = ()
    focus_documents: tuple[uuid.UUID, ...] = ()


def _kind_modes(stored: object) -> dict[JobKind, KindMode]:
    if not isinstance(stored, dict):
        return {}
    known = {k.value for k in JobKind}
    return {JobKind(k): v for k, v in stored.items() if k in known and v in KIND_MODES}


def _document_ids(stored: object) -> tuple[uuid.UUID, ...]:
    ids: list[uuid.UUID] = []
    for value in stored if isinstance(stored, list) else []:
        try:
            ids.append(uuid.UUID(str(value)))
        except ValueError:
            continue
    return tuple(dict.fromkeys(ids))


def queue_controls(session: Session) -> QueueControls:
    stored = read(session, "queue")
    if not isinstance(stored, dict):
        return QueueControls()
    cap = stored.get("max_running")
    paused = stored.get("paused") is True
    reason = stored.get("paused_reason")
    return QueueControls(
        paused=paused,
        max_running=cap if isinstance(cap, int) and cap > 0 else None,
        paused_reason=reason if paused and isinstance(reason, str) else None,
        kinds=_kind_modes(stored.get("kinds")),
        first_documents=_document_ids(stored.get("first_documents")),
        held_documents=_document_ids(stored.get("held_documents")),
        focus_documents=_document_ids(stored.get("focus_documents")),
    )


def set_queue_controls(session: Session, controls: QueueControls) -> QueueControls:
    reason = controls.paused_reason if controls.paused else None
    save(
        session,
        "queue",
        {
            "paused": controls.paused,
            "max_running": controls.max_running,
            "paused_reason": reason,
            # `claim()` reads these in SQL: kind values as keys, ids as strings.
            "kinds": {kind.value: mode for kind, mode in controls.kinds.items()},
            "first_documents": [str(d) for d in controls.first_documents],
            "held_documents": [str(d) for d in controls.held_documents],
            "focus_documents": [str(d) for d in controls.focus_documents],
        },
    )
    return controls


def forget_document(session: Session, document_id: uuid.UUID) -> None:
    """Drop a deleted book from the queue's book lists. Left in the focus, a book that no
    longer exists would keep every other book waiting. Commits when anything changed."""
    current = queue_controls(session)

    def without(ids: tuple[uuid.UUID, ...]) -> tuple[uuid.UUID, ...]:
        return tuple(d for d in ids if d != document_id)

    left = replace(
        current,
        first_documents=without(current.first_documents),
        held_documents=without(current.held_documents),
        focus_documents=without(current.focus_documents),
    )
    if left != current:
        set_queue_controls(session, left)


def pause_queue(session: Session, reason: str) -> None:
    """Pause every worker, saying why; the cap is kept. A resume (`paused: false`) lifts it."""
    current = queue_controls(session)
    set_queue_controls(session, replace(current, paused=True, paused_reason=reason))
