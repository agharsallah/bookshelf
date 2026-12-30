"""The digest's news (docs/DISCOVERY.md §14), kept in `run.digest["news"]`: written with the digest,
or alone when you ask.

    feeds → headlines not shown on an earlier day → write-news → `NewsPage`: what holds, and where

    discovery_write → `write_news`   an extra: whatever goes wrong, the papers' digest is kept
    POST …/news → `refresh_news` job → `run_refresh`   only the news of today's digest
"""

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlmodel import Session, col, select

from app.db.session import release
from app.discovery.application.runs import local_today
from app.discovery.application.skillrun import Metered, discovery_skill, run_skill
from app.discovery.domain.interests import Interests
from app.discovery.domain.news import Shown
from app.discovery.domain.newspage import NewsPage
from app.discovery.domain.vocabulary import DiscoveryStage
from app.discovery.infrastructure import newsfeeds, newssearch
from app.distillation.application.job_requests import enqueue_or_live
from app.distillation.application.model_runner import ModelRunner, OutputError
from app.jobs.queue import JobSpec
from app.jobs.registry import PermanentJobError
from app.jobs.vocabulary import JobKind
from app.models import DiscoveryRun, Job
from app.shared.errors import InvalidInputError

if TYPE_CHECKING:
    import httpx

logger = logging.getLogger(__name__)

SKILL = "write-news"
REMEMBERED_DAYS = 30  # an article is shown on one day only; feeds go back less than this
TOLD_DAYS = 7  # the model gets the titles of these, so that no other article tells them again
PRIORITY = 20  # someone is waiting on the result


def ask(session: Session, run: DiscoveryRun) -> Job:
    """Queue the news of today's digest, or return the live job already writing it. Commits."""
    if run.stage is not DiscoveryStage.DONE or not run.digest:
        raise InvalidInputError("This digest is not written yet; its news comes with it.")
    if run.run_date != local_today():
        raise InvalidInputError("The feeds hold today's news only, and this digest is older.")
    spec = JobSpec(
        kind=JobKind.REFRESH_NEWS,
        input_hash=str(run.id),
        payload={"run_id": str(run.id)},
        priority=PRIORITY,
    )
    return enqueue_or_live(session, spec)[0]


def request_of(session: Session, job: Job) -> DiscoveryRun:
    raw = (job.payload or {}).get("run_id")
    try:
        run = session.get(DiscoveryRun, uuid.UUID(str(raw)))
    except ValueError:
        run = None
    if run is None or not run.digest:
        raise PermanentJobError(
            f"{job.kind} needs payload.run_id of a written digest, got {raw!r}."
        )
    return run


def run_refresh(
    session: Session,
    run: DiscoveryRun,
    *,
    client: "httpx.Client",
    runner: ModelRunner,
    now: datetime | None = None,
) -> tuple[dict[str, Any], int | None]:
    """Write the news alone; the papers' digest is not touched, and old news stays on a failure."""
    meter = Metered(runner)
    interests = Interests.model_validate(run.interests)
    try:
        news = _tell(session, run.run_date, interests, client=client, runner=meter, now=now)
    except OutputError as exc:
        raise PermanentJobError(f"{SKILL} gave no usable reply: {exc}") from exc
    if news is None:
        raise PermanentJobError("The sources gave nothing new to tell.")
    session.refresh(run, with_for_update=True)
    digest = run.digest or {}
    if old := digest.get("news"):  # was on the page today, so it is not news tomorrow
        news["replaced"] = [{"url": k["url"], "title": k["title"]} for k in _links(old)]
    run.digest = {**digest, "news": news}
    session.add(run)
    session.commit()
    counts = {"stories": len(news["stories"]), "missing": news["missing"]}
    return counts | {"headlines": sum(len(s["links"]) for s in news["sections"])}, meter.tokens


def write_news(
    session: Session,
    run_id: uuid.UUID,
    today: date,
    interests: Interests,
    *,
    client: "httpx.Client",
    runner: ModelRunner,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """The news of a digest being written, or None when there is nothing to show."""
    try:
        return _tell(session, today, interests, client=client, runner=runner, now=now)
    except Exception:
        session.rollback()
        logger.exception("The digest goes without news", extra={"run": str(run_id)})
        return None


def _tell(
    session: Session,
    today: date,
    interests: Interests,
    *,
    client: "httpx.Client",
    runner: ModelRunner,
    now: datetime | None,
) -> dict[str, Any] | None:
    now = now or datetime.now(UTC)
    before = _shown_before(session, today)
    release(session)  # no transaction stays open during the requests
    found, missing = newsfeeds.collect(client, now)
    seen = Shown((k["url"], k["title"]) for _, news in before for k in _links(news))
    fresh = [i for i in found if not seen.has(i)]
    searched, silent = newssearch.search(client, _queries(before, interests), now)
    known = Shown((i.url, i.title) for i in fresh)
    # A search often finds what a feed gave: that is one source telling it, not two.
    items = [*known.new(i for i in searched if not seen.has(i)), *fresh]
    missing = list(dict.fromkeys([*missing, *silent]))
    if not items:
        return None
    page = NewsPage(items)
    output = run_skill(
        session,
        discovery_skill(SKILL),
        {
            "topics": [t.model_dump() for t in interests.topics],
            "goals": [g.model_dump() for g in interests.goals],
            "told": _told(
                [news for day, news in before if day >= today - timedelta(days=TOLD_DAYS)]
            ),
            "items": page.shown(),
        },
        runner=runner,
        should=page.problems,
    )
    body = page.build(output)
    if not any(body.values()):
        return None
    return {**body, "searches": output["searches"], "missing": missing, "read_at": now.isoformat()}


def _queries(before: list[tuple[date, dict[str, Any]]], interests: Interests) -> list[str]:
    """What the last page asked to look for; until there is one, the names of the topics."""
    last = max(before, key=lambda page: page[0], default=None)
    return (last[1].get("searches") if last else None) or [f'"{t.name}"' for t in interests.topics]


def _shown_before(session: Session, today: date) -> list[tuple[date, dict[str, Any]]]:
    """The news of earlier days; today's own may be told again by "Find more"."""
    digests = session.exec(
        select(col(DiscoveryRun.run_date), col(DiscoveryRun.digest)).where(
            col(DiscoveryRun.run_date) >= today - timedelta(days=REMEMBERED_DAYS),
            col(DiscoveryRun.run_date) < today,
        )
    )
    return [(day, news) for day, digest in digests if (news := (digest or {}).get("news"))]


def _links(news: dict[str, Any]) -> list[dict[str, Any]]:
    """Every link that was on the page, those a later one of the same day replaced included."""
    single = [*news["talked_about"], *([news["worth_reading"]] if news["worth_reading"] else [])]
    groups = [*news["stories"], *news["sections"]]
    return [
        *(k for group in groups for k in group["links"]),
        *(entry["link"] for entry in single),
        *news.get("replaced", []),
    ]


def _told(pages: list[dict[str, Any]]) -> list[str]:
    stories = [s["headline"] for news in pages for s in news["stories"]]
    return list(dict.fromkeys([*stories, *(k["title"] for news in pages for k in _links(news))]))
