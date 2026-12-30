"""`discovery_collect`: ask the sources what is new and what is proven, and store it.

    arXiv          the latest announcement day (RSS), and the API for days missed since
    Hugging Face   the last 3 days (more after a pause, 30 the first time) and what is trending
    OpenAlex       per topic and period, the most cited works, each search once in 7 days

What was collected before is read from the runs themselves: each stores, in the same commit
as its papers, `counts.collected`:

    arxiv_through    every announcement day up to this one was read
    huggingface_on   the last run that read every day it wanted
    searches         {"<query>|<from>-<to months>": day searched}

A fact is recorded only when its requests succeeded, so the next run makes up for a source
that failed. The five browsable periods are searched as bands that do not overlap (0-1, 1-3,
3-6, 6-12 and 12-24 months): the best of the last 6 months is among the best of the first three
bands, so every period is covered by one search per band, those of the digest's period first.
"""

import logging
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from sqlmodel import Session, col, select

from app.core.config import get_settings
from app.db.session import release
from app.discovery.application import runs
from app.discovery.application.activity import Activity
from app.discovery.domain.eligibility import months_before
from app.discovery.domain.interests import PROVEN_MONTHS, Interests
from app.discovery.domain.paper import FoundPaper
from app.discovery.domain.vocabulary import DiscoverySource, DiscoveryStage
from app.discovery.infrastructure import huggingface, openalex, repository
from app.discovery.infrastructure.arxiv import Arxiv, Feed
from app.discovery.infrastructure.http import SourceError
from app.models import DiscoveryRun
from app.papers.infrastructure.openalex import OpenAlex, OpenAlexError, OpenAlexRateLimitedError
from app.papers.infrastructure.openalex import OpenAlexUnavailableError as OpenAlexUnavailable
from app.shared.errors import AppError, UpstreamError

if TYPE_CHECKING:
    import httpx

logger = logging.getLogger(__name__)

MAX_MISSED_DAYS = 14
RECENT_DAYS = 3  # votes on Hugging Face keep coming for a few days
BACKFILL_DAYS = 30
SEARCH_DAYS = 7  # a search is repeated after this many days
MAX_SEARCHES = 40  # a run; the free OpenAlex budget is 100 a day, shared with Papers
_HISTORY = 60  # past runs read for what was collected
_BANDS = tuple(pairwise((0, *PROVEN_MONTHS)))
_NAMES = {
    DiscoverySource.ARXIV: "arXiv",
    DiscoverySource.HUGGINGFACE: "Hugging Face",
    DiscoverySource.OPENALEX: "OpenAlex",
}


@dataclass(frozen=True, slots=True)
class Collected:
    """What earlier runs already have."""

    arxiv_through: date | None = None
    huggingface_on: date | None = None
    searches: dict[str, date] = field(default_factory=dict)


@dataclass(slots=True)
class Harvest:
    """What this run gets: papers, facts for the next run, and one message per failed source."""

    activity: Activity
    papers: list[FoundPaper] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)

    @contextmanager
    def attempt(self, source: DiscoverySource, asked: str) -> Iterator[None]:
        """A failure in the block is noted for `source`, and the run goes on."""
        try:
            yield
        except AppError as exc:
            self.failed(source, exc.message, asked)
        except Exception:
            logger.exception("Paper source failed", extra={"source": source.value})
            self.failed(source, f"{_NAMES[source]} sent something unexpected.", asked)

    def take(self, source: DiscoverySource, asked: str, papers: Sequence[FoundPaper]) -> None:
        self.papers += papers
        self.activity.searched(source, asked, len(papers))

    def failed(self, source: DiscoverySource, message: str, asked: str) -> None:
        logger.warning("Paper source failed", extra={"source": source.value, "reason": message})
        self.errors.setdefault(source.value, message)
        self.activity.searched(source, asked, 0, ok=False)


def run_collect(
    session: Session,
    run: DiscoveryRun,
    client: "httpx.Client",
    *,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """Collect for `run` and move it to the rank stage. Raises when no source gave anything
    and there is nothing stored to rank, so the worker tries again."""
    interests = Interests.model_validate(run.interests)
    today = run.run_date
    before = collected_before(session)
    empty = not repository.has_papers(session)
    release(session)  # no transaction stays open during the requests

    harvest = Harvest(Activity(run, DiscoveryStage.COLLECT, clock=clock))
    arxiv = Arxiv(client, sleep=sleep, clock=clock)
    _collect_arxiv(harvest, arxiv, interests.categories, before.arxiv_through, today)
    _collect_huggingface(harvest, client, None if empty else before.huggingface_on, today)
    api = OpenAlex.from_settings(client, get_settings(), sleep=sleep)
    _collect_openalex(harvest, api, due_searches(interests, before.searches, today), today)

    if empty and harvest.errors and not harvest.papers:
        run.source_errors = harvest.errors
        session.add(run)
        session.commit()  # the page says why while the job waits for its next try
        raise UpstreamError(f"No paper source answered. {' '.join(harvest.errors.values())}")
    harvest.activity.step("storing", total=len(harvest.papers))
    if not runs.hold(session, run, DiscoveryStage.COLLECT):
        return dict(runs.PAST)
    saved = repository.save(session, harvest.papers, today)
    counts = {"found": saved.found, "new": saved.new}
    run.source_errors = harvest.errors
    run.counts = {**(run.counts or {}), **counts, "collected": harvest.facts}
    runs.advance(session, run, DiscoveryStage.RANK)
    logger.info("Papers collected", extra={**counts, "failed_sources": sorted(harvest.errors)})
    return {**counts, "collected": harvest.facts, "source_errors": harvest.errors}


def collected_before(session: Session) -> Collected:
    """The newest fact of each kind over the past runs."""
    arxiv: list[date] = []
    hugging: list[date] = []
    searches: dict[str, date] = {}
    for counts in session.exec(
        select(DiscoveryRun.counts)
        .order_by(col(DiscoveryRun.run_date).desc(), col(DiscoveryRun.sequence).desc())
        .limit(_HISTORY)
    ):
        facts = (counts or {}).get("collected") or {}
        arxiv += _dates([facts.get("arxiv_through")])
        hugging += _dates([facts.get("huggingface_on")])
        for key, day in (facts.get("searches") or {}).items():
            for searched in _dates([day]):
                searches[key] = max(searched, searches.get(key, searched))
    return Collected(max(arxiv, default=None), max(hugging, default=None), searches)


# --- arXiv --------------------------------------------------------------------------


def _collect_arxiv(
    harvest: Harvest, arxiv: Arxiv, categories: tuple[str, ...], through: date | None, today: date
) -> None:
    source = DiscoverySource.ARXIV
    asked = ", ".join(categories)
    feed: Feed | None = None
    harvest.activity.step("arxiv", detail=asked)
    with harvest.attempt(source, asked):
        feed = arxiv.announced(categories)
        harvest.take(source, asked, feed.papers)
    # The days before `horizon` are over; its own announcement is in the feed or still to come.
    horizon = (feed.day if feed else None) or today
    if through is None:  # the first time: Hugging Face fills the past
        if feed is not None:
            harvest.facts["arxiv_through"] = _iso(feed.day or today - timedelta(days=1))
        return
    if missed := missed_days(through, horizon):
        caught_up = False
        asked = f"{len(missed)} earlier {'day' if len(missed) == 1 else 'days'}"
        harvest.activity.step("arxiv", detail=asked)
        with harvest.attempt(source, asked):
            window = arxiv.submitted(
                categories, submissions_start(missed[0]), missed[-1] - timedelta(days=1)
            )
            harvest.take(source, asked, window.papers)
            caught_up = True
            if window.truncated:
                logger.warning("arXiv catch-up cut", extra={"papers": len(window.papers)})
        if not caught_up:
            return
    read = feed.day if feed is not None and feed.day else horizon - timedelta(days=1)
    harvest.facts["arxiv_through"] = _iso(max(through, read))


def missed_days(through: date, horizon: date) -> list[date]:
    """Announcement days (Monday to Friday) after `through` and before `horizon`, at most the
    last two weeks."""
    first = max(through + timedelta(days=1), horizon - timedelta(days=MAX_MISSED_DAYS))
    days = (first + timedelta(days=n) for n in range((horizon - first).days))
    return [day for day in days if day.weekday() < 5]


def submissions_start(announced: date) -> date:
    """The first submission day of an announcement: two days before, or before the weekend."""
    return announced - timedelta(days=4 if announced.weekday() < 2 else 2)


# --- Hugging Face -------------------------------------------------------------------


def _collect_huggingface(
    harvest: Harvest, client: "httpx.Client", last: date | None, today: date
) -> None:
    source = DiscoverySource.HUGGINGFACE
    days = BACKFILL_DAYS
    if last is not None:
        days = min(max(RECENT_DAYS, (today - last).days + 1), MAX_MISSED_DAYS)
    asked = f"Daily Papers of the last {days} days"
    harvest.activity.step("huggingface", total=days, detail=asked)
    with harvest.attempt(source, asked):
        for ago in range(days):  # newest first, so a failure costs the oldest
            papers = _huggingface_day(client, today - timedelta(days=ago), today)
            harvest.take(source, asked, papers)
            harvest.activity.advance(ago + 1, detail=asked)
        harvest.facts["huggingface_on"] = _iso(today)
    if source.value not in harvest.errors:
        with harvest.attempt(source, "Trending papers"):
            harvest.take(source, "Trending papers", huggingface.trending(client))


def _huggingface_day(client: "httpx.Client", day: date, today: date) -> list[FoundPaper]:
    try:
        return huggingface.daily(client, day)
    except SourceError as exc:
        if day == today and exc.status == 400:  # today has not begun in UTC
            return []
        raise


# --- OpenAlex -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DueSearch:
    key: str  # in `counts.collected.searches`
    period: str  # "3 to 6 months old"
    search: openalex.Search


def due_searches(interests: Interests, searched: dict[str, date], today: date) -> list[DueSearch]:
    """The searches not made in the last week, nearest period first."""
    due: dict[str, DueSearch] = {}
    for newer, older in _BANDS:
        start = months_before(today, older)
        end = months_before(today, newer) - timedelta(days=1) if newer else today
        for topic in interests.topics:
            query = openalex.search_text(topic.name).lower()
            key = f"{query}|{newer}-{older}"
            last = searched.get(key)
            fresh = last is not None and (today - last).days < SEARCH_DAYS
            if key in due or fresh or not any(c.isalnum() for c in query):
                continue
            due[key] = DueSearch(
                key, f"{newer} to {older} months old", openalex.Search(topic.name, start, end)
            )
    return list(due.values())[:MAX_SEARCHES]


def _collect_openalex(
    harvest: Harvest, api: OpenAlex, due: Sequence[DueSearch], today: date
) -> None:
    source = DiscoverySource.OPENALEX
    done: dict[str, str] = {}
    if not due:
        harvest.activity.searched(source, "Most cited papers, asked again once a week", None)
        return
    harvest.activity.step("openalex", total=len(due))
    asked = "Most cited papers"
    with harvest.attempt(source, asked):
        for at, item in enumerate(due):
            asked = item.search.topic
            harvest.activity.advance(at, detail=f"{asked}, {item.period}")
            try:
                harvest.take(source, asked, openalex.search(api, item.search))
            except (OpenAlexRateLimitedError, OpenAlexUnavailable):
                raise  # the next search would fail too
            except OpenAlexError as exc:  # this topic only
                harvest.failed(source, f"{item.search.topic}: {exc.message}", item.search.topic)
                continue
            done[item.key] = _iso(today)
    if done:
        harvest.facts["searches"] = done


# --- dates --------------------------------------------------------------------------


def _iso(day: date) -> str:
    return day.isoformat()


def _dates(values: Iterable[object]) -> list[date]:
    found: list[date] = []
    for value in values:
        try:
            found.append(date.fromisoformat(str(value)))
        except ValueError:
            continue
    return found
