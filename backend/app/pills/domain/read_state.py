"""Which chapters a feed may show pills of, given how far you have read."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from app.pills.application.feed.config import FeedMode
from app.reader_stats.domain.facts import FINISHED

PREVIEW_UNITS = 2


@dataclass(slots=True)
class ReadState:
    """Your reading of one document: finished, per-unit progress, the latest unit."""

    finished: bool = False
    progress: dict[str, float] = field(default_factory=dict)
    read_at: dict[str, datetime] = field(default_factory=dict)
    current: str | None = None  # the most recently read unit

    @property
    def started(self) -> bool:
        return self.finished or bool(self.progress)


def read_units(order: Sequence[str], state: ReadState) -> set[str]:
    """Units read: all of a finished document, finished units, and those before the latest."""
    if state.finished:
        return set(order)
    done = {unit for unit, p in state.progress.items() if p >= FINISHED}
    if state.current in order:
        done |= set(order[: order.index(state.current)])
    return done & set(order)


def allowed_units(
    mode: FeedMode, order: Sequence[str], state: ReadState, *, spoilers: bool
) -> set[str]:
    """The units of one document (in reading `order`) a mode serves pills from."""
    read = read_units(order, state)
    if mode is FeedMode.CONSOLIDATE:
        return read
    if mode is FeedMode.PREVIEW:
        return set([u for u in order if u not in read][:PREVIEW_UNITS])
    if mode is FeedMode.EXPLORE:
        if spoilers or not state.started:
            return set(order)
        return read | ({state.current} & set(order) if state.current else set())
    return set()
