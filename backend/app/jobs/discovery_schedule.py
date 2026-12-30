"""The daily Discover run (docs/DISCOVERY.md §8): a small clock beside the API's worker.

Every minute it asks whether today's run is due and starts it. Nothing is remembered
between ticks, so a machine that was asleep at `run_at` catches up on its next tick, and
several processes are safe: a day's run is unique in the database. It waits until you saved your
interests or ran Discover once: opening a database must not spend model calls unasked.
"""

import logging
import threading
from collections.abc import Callable
from datetime import datetime

from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.db.session import get_engine
from app.discovery.application.profile import get_interests, is_set_up
from app.discovery.application.runs import latest_run, start_run
from app.discovery.domain.schedule import is_due
from app.discovery.domain.vocabulary import DiscoveryTrigger

logger = logging.getLogger(__name__)

TICK_SECONDS = 60.0


def _local_now() -> datetime:
    return datetime.now().astimezone()


def tick(session: Session, now: datetime) -> bool:
    """Start today's run when it is due; True when this call started it."""
    last = latest_run(session)
    if not is_set_up(session, last) or not is_due(
        get_interests(session), last.run_date if last else None, now
    ):
        return False
    _, started = start_run(session, DiscoveryTrigger.SCHEDULE, today=now.date())
    return started


class DiscoverySchedule:
    """One daemon thread calling `tick` every `seconds` until `stop()`."""

    def __init__(
        self, *, seconds: float = TICK_SECONDS, now: Callable[[], datetime] = _local_now
    ) -> None:
        self._seconds, self._now = seconds, now
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._failing = False

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="discovery-schedule", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def _run(self) -> None:
        while not self._stop.is_set():
            self.check()
            self._stop.wait(self._seconds)

    def check(self) -> None:
        """One tick; a database that is away or not migrated yet is logged once, not raised."""
        try:
            with Session(get_engine()) as session:
                if tick(session, self._now()):
                    logger.info("Daily Discover run started")
            self._failing = False
        except SQLAlchemyError as exc:
            if not self._failing:
                logger.warning("Discover schedule cannot read the database: %s", exc)
            self._failing = True
        except Exception:  # the clock must outlive one bad tick
            logger.exception("Discover schedule tick failed")
