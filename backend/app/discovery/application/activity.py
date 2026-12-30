"""What a run is doing right now, for the page that waits for it (docs/DISCOVERY.md §2).

Kept in `discovery_runs.counts.activity`, written on a connection of its own: the stages
hold no transaction while they download, embed or wait for a model, and this must not open
one for them. It stays after the run, as the record of what was searched. Reporting never
fails a run: a write that does not work is logged and forgotten.

    step      {key, done, total, base, detail, started_at}: `base` was done before it started
    searches  one per source and query, with the papers it gave
    graded    the newest abstracts graded, newest first
    reading   the picks, and how far each one is
"""

import json
import logging
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.db.session import get_engine
from app.discovery.domain.paper import GRADES
from app.discovery.domain.vocabulary import DiscoverySource, DiscoveryStage
from app.models import DiscoveryRun

logger = logging.getLogger(__name__)

Step = Literal[
    "arxiv", "huggingface", "openalex", "storing",
    "filtering", "comparing", "grading", "choosing",
    "reading", "connecting", "digest", "news",
]  # fmt: skip
ReadingState = Literal["waiting", "reading", "done", "failed"]

MIN_SECONDS = 1.0  # between two writes of the same step
GRADED_SHOWN = 6
_MERGE = text(
    "update discovery_runs set counts = counts || cast(:patch as jsonb) where id = :run_id"
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


class Activity:
    """One stage's reporter. `clock` is injectable: tests do not wait."""

    def __init__(
        self,
        run: DiscoveryRun,
        stage: DiscoveryStage,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._run_id: uuid.UUID = run.id
        self._clock = clock
        self._written: float | None = None
        before = (run.counts or {}).get("activity") or {}
        # A stage that starts again reports afresh, and keeps what the earlier ones did.
        self._state: dict[str, Any] = {
            "step": None,
            "searches": [] if stage is DiscoveryStage.COLLECT else before.get("searches", []),
            "graded": before.get("graded", []) if stage is DiscoveryStage.WRITE else [],
            "reading": [],
        }

    @property
    def current(self) -> dict[str, Any] | None:
        step: dict[str, Any] | None = self._state["step"]
        return step

    def step(
        self, key: Step, *, done: int = 0, total: int | None = None, detail: str | None = None
    ) -> None:
        """A new step starts."""
        self._state["step"] = {
            "key": key,
            "done": done,
            "base": done,
            "total": total,
            "detail": detail,
            "started_at": _now(),
        }
        self._write()

    def advance(self, done: int, *, detail: str | None = None) -> None:
        """The current step got to `done`. Something new to name, or the end, is told at once."""
        step = self._state["step"]
        told = detail == step["detail"] and done != step["total"]
        step |= {"done": done, "detail": detail}
        self._write(soon=told)

    def counted(self, counts: Mapping[str, Any]) -> None:
        """Numbers of `run.counts` that are known before the stage ends."""
        self._write(counts)

    def searched(
        self, source: DiscoverySource, query: str, found: int | None, *, ok: bool = True
    ) -> None:
        """`query` gave `found` more papers; None: nothing had to be asked again."""
        rows = self._state["searches"]
        row = next((r for r in rows if (r["source"], r["query"]) == (source.value, query)), None)
        if row is None:
            rows.append({"source": source.value, "query": query, "found": found, "ok": ok})
        else:
            row["found"] = (row["found"] or 0) + (found or 0)
            row["ok"] = row["ok"] and ok
        self._write(soon=True)

    def graded(self, papers: Sequence[tuple[str, Mapping[str, Any]]]) -> None:
        """Titles and grades of the batch just graded."""
        rows = [
            {
                "title": title,
                "grade": round(sum(grades[g] for g in GRADES) / len(GRADES), 1),
                "note": grades["note"],
            }
            for title, grades in papers
        ]
        self._state["graded"] = [*reversed(rows), *self._state["graded"]][:GRADED_SHOWN]

    def reading(self, papers: Sequence[tuple[str, ReadingState]]) -> None:
        self._state["reading"] = [{"title": title, "state": state} for title, state in papers]

    def read(self, index: int, state: ReadingState) -> None:
        self._state["reading"][index]["state"] = state

    def _write(self, counts: Mapping[str, Any] | None = None, *, soon: bool = False) -> None:
        now = self._clock()
        if soon and self._written is not None and now - self._written < MIN_SECONDS:
            return  # the next write carries it
        self._written = now
        patch = {**(counts or {}), "activity": {**self._state, "updated_at": _now()}}
        try:
            with Session(get_engine()) as session:
                session.execute(_MERGE, {"patch": json.dumps(patch), "run_id": self._run_id})
                session.commit()
        except SQLAlchemyError as exc:
            logger.warning("Could not report what the run is doing: %s", exc)
