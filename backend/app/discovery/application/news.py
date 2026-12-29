"""The digest's news (docs/DISCOVERY.md §14), kept in `run.digest["news"]`: written with the digest,
or alone when you ask.

    feeds → headlines not shown on an earlier day → write-news → `NewsPage`: what holds, and where

    discovery_write → `write_news`   an extra: whatever goes wrong, the papers' digest is kept
    POST …/news → `refresh_news` job → `run_refresh`   only the news of today's digest
"""

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from sqlmodel import Session, col, select

from app.db.session import release
from app.discovery.application.runs import local_today
from app.discovery.application.skillrun import Metered, discovery_skill, run_skill
from app.discovery.domain.interests import Interests
from app.discovery.domain.news import url_key
from app.discovery.domain.newspage import NewsPage
from app.discovery.infrastructure import newsfeeds
from app.jobs.queue import JobSpec
from app.jobs.registry import PermanentJobError
from app.models import DiscoveryRun, Job
from app.models.enums import DiscoveryStage, JobKind
from app.pipeline.runner import ModelRunner, OutputError
from app.services.errors import InvalidInputError
from app.services.jobs import enqueue_or_live

logger = logging.getLogger(__name__)

SKILL = "write-news"
REMEMBERED_DAYS = 7  # a link is shown on one day only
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
    client: httpx.Client,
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
    run.digest = {**(run.digest or {}), "news": news}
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
    client: httpx.Client,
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
    client: httpx.Client,
    runner: ModelRunner,
    now: datetime | None,
) -> dict[str, Any] | None:
    now = now or datetime.now(UTC)
    told = _told_before(session, today)
    release(session)  # no transaction stays open during the requests
    found, missing = newsfeeds.collect(client, now)
    seen = {url_key(link["url"]) for news in told for link in _links(news)}
    listed = {url_key(k["url"]) for news in told for s in news["sections"] for k in s["links"]}
    items = [i for i in found if url_key(i.url) not in seen]
    if not items:
        return None
    page = NewsPage(items, listed)
    output = run_skill(
        session,
        discovery_skill(SKILL),
        {
            "topics": [t.model_dump() for t in interests.topics],
            "goals": [g.model_dump() for g in interests.goals],
            "told": [s["headline"] for news in told for s in news["stories"]],
            "items": page.shown(),
        },
        runner=runner,
        should=page.problems,
    )
    body = page.build(output)
    if not any(body.values()):
        return None
    return {**body, "missing": missing, "read_at": now.isoformat()}


def _told_before(session: Session, today: date) -> list[dict[str, Any]]:
    """The news pages of the last days; today's own may be told again by "Find more"."""
    digests = session.exec(
        select(DiscoveryRun.digest).where(
            col(DiscoveryRun.run_date) >= today - timedelta(days=REMEMBERED_DAYS),
            col(DiscoveryRun.run_date) < today,
        )
    )
    return [news for digest in digests if (news := (digest or {}).get("news"))]


def _links(news: dict[str, Any]) -> list[dict[str, Any]]:
    """What was among the highlights: a headline that was only listed may grow into a story."""
    single = [*news["talked_about"], *([news["worth_reading"]] if news["worth_reading"] else [])]
    return [k for s in news["stories"] for k in s["links"]] + [entry["link"] for entry in single]
