"""The digest's news page (docs/DISCOVERY.md §14): stories several sources tell, what people are
talking about, one article to read and the headlines that matter, kept in `run.digest["news"]`.

    feeds → headlines not shown on an earlier day → write-news → groups checked, counted, ordered

It is an extra: whatever goes wrong here, a usage limit included, the papers' digest is kept.
"""

import logging
import uuid
from collections import Counter
from collections.abc import Sequence, Set
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from sqlmodel import Session, col, select

from app.db.session import release
from app.discovery.application.skillrun import discovery_skill, run_skill
from app.discovery.domain.interests import Interests
from app.discovery.domain.news import (
    MAX_FROM_SOURCE,
    MAX_HEADLINES,
    MAX_STORIES,
    MAX_TALKED,
    MIN_SOURCES,
    Likeness,
    NewsItem,
    Use,
    one_a_page,
    sources_of,
    unknown_numbers,
    url_key,
)
from app.discovery.infrastructure import newsfeeds
from app.models import DiscoveryRun
from app.pipeline.runner import ModelRunner

logger = logging.getLogger(__name__)

SKILL = "write-news"
REMEMBERED_DAYS = 7  # a link is shown on one day only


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
    """The news of the day, or None when there is nothing to show."""
    now = now or datetime.now(UTC)
    try:
        told = _told_before(session, today)
        release(session)  # no transaction stays open during the requests
        found, missing = newsfeeds.collect(client, now)
        seen = {url_key(link["url"]) for news in told for link in _links(news)}
        listed = {url_key(k["url"]) for news in told for s in news["sections"] for k in s["links"]}
        items = [i for i in found if url_key(i.url) not in seen]
        if not items:
            return None
        page = _Page(items, listed)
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
    except Exception:
        session.rollback()
        logger.exception("The digest goes without news", extra={"run": str(run_id)})
        return None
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


class _Page:
    """The items under the short ids the prompt uses, and what may be done with them."""

    def __init__(self, items: Sequence[NewsItem], listed: Set[str]) -> None:
        self._items = {f"N{n}": item for n, item in enumerate(items, 1)}
        self._likeness = Likeness(items)
        self._listed = listed  # pages that an earlier day had among its headlines

    def _uses(self, item: NewsItem) -> list[Use]:
        if url_key(item.url) in self._listed:
            return ["news"]
        return item.uses

    def shown(self) -> list[dict[str, Any]]:
        return [
            {
                "id": key,
                "source": i.source,
                "section": i.section,
                "site": i.site,
                "title": i.title,
                "summary": i.summary,
                "points": i.points,
                "comments": i.comments,
                "uses": self._uses(i),
            }
            for key, i in self._items.items()
        ]

    def problems(self, output: dict[str, Any]) -> list[str]:
        """What the model is asked to mend, once."""
        found: list[str] = []
        for story in output["stories"]:
            name = story["headline"]
            if unknown := [k for k in story["item_ids"] if k not in self._items]:
                found.append(f"story '{name}': not in the input: {', '.join(unknown)}")
            elif len(sources_of(self._told_by(story))) < MIN_SOURCES:
                found.append(
                    f"story '{name}': its items must tell the same event in at least "
                    f"{MIN_SOURCES} different sources; leave it out otherwise"
                )
            text = f"{name} {story['text']}"
            found += self._numbers(name, text, self._told_by(story))
        singles: list[tuple[Use, dict[str, Any]]] = [
            *(("talked_about", entry) for entry in output["talked_about"]),
            *((("worth_reading", output["worth_reading"]),) if output["worth_reading"] else ()),
        ]
        for use, entry in singles:
            item = self._items.get(entry["id"])
            if item is None or use not in self._uses(item):
                found.append(f"{use}: {entry['id']} does not have this use")
            else:
                found += self._numbers(use, entry["text"], [item])
        if unknown := [k for k in output["headlines"] if k not in self._items]:
            found.append(f"headlines: not in the input: {', '.join(unknown)}")
        if found:
            found.append("keep the rest of the answer as it was, all `headlines` included")
        return found

    @staticmethod
    def _numbers(where: str, text: str, items: Sequence[NewsItem]) -> list[str]:
        unknown = unknown_numbers(text, items)
        return [f"{where}: {', '.join(unknown)} is not in its items"] if unknown else []

    def _told_by(self, story: dict[str, Any]) -> list[NewsItem]:
        given = dict.fromkeys(story["item_ids"])
        return self._likeness.together([self._items[k] for k in given if k in self._items])

    def build(self, output: dict[str, Any]) -> dict[str, Any]:
        """What holds, in the order the model gave it; an item is shown in one place only."""
        used: set[str] = set()

        def fresh(items: Sequence[NewsItem]) -> list[NewsItem]:
            return [i for i in items if url_key(i.url) not in used]

        def take(items: Sequence[NewsItem]) -> None:
            used.update(url_key(i.url) for i in items)

        stories: list[dict[str, Any]] = []
        first: list[NewsItem] = []  # headlines of the stories there was no room for
        for story in output["stories"]:
            items = fresh(self._told_by(story))
            invented = unknown_numbers(f"{story['headline']} {story['text']}", items)
            if len(sources_of(items)) < MIN_SOURCES or invented:
                continue
            if len(stories) == MAX_STORIES:
                listed = [self._items.get(k) for k in output["headlines"]]
                mine = [i for i in items if "headline" in self._uses(i)]
                first += sorted(mine, key=lambda i: i not in listed)[:1]
                continue
            take(items)
            stories.append(
                {
                    "headline": story["headline"],
                    "text": story["text"],
                    "sources": sources_of(items),
                    "links": [_link(i) for i in one_a_page(items)],
                }
            )

        def single(use: Use, entry: dict[str, Any]) -> dict[str, Any] | None:
            item = self._items.get(entry["id"])
            if item is None or use not in self._uses(item) or not fresh([item]):
                return None
            if unknown_numbers(entry["text"], [item]):
                return None
            take([item])
            return {"text": entry["text"], "link": _link(item)}

        talked = [t for e in output["talked_about"] if (t := single("talked_about", e))]
        read = output["worth_reading"]
        return {
            "stories": stories,
            "talked_about": talked[:MAX_TALKED],
            "worth_reading": single("worth_reading", read) if read else None,
            "sections": self._sections(output["headlines"], first, used),
        }

    def _sections(
        self, ids: Sequence[str], first: Sequence[NewsItem], used: Set[str]
    ) -> list[dict[str, Any]]:
        """The chosen headlines under their sections, in the order the sources are read; `first`
        lead theirs, so that no limit drops them."""
        chosen = [i for key, i in self._items.items() if key in ids and "headline" in self._uses(i)]
        free = [i for i in [*first, *chosen] if url_key(i.url) not in used]
        taken: Counter[str] = Counter()
        sections: dict[str, list[dict[str, Any]]] = {}
        for item in one_a_page(free):
            links = sections.setdefault(item.section, [])
            if taken[item.source] < MAX_FROM_SOURCE and len(links) < MAX_HEADLINES:
                taken[item.source] += 1
                links.append(_link(item))
        order = list(dict.fromkeys(i.section for i in self._items.values()))
        return [{"name": name, "links": sections[name]} for name in order if name in sections]


def _link(item: NewsItem) -> dict[str, Any]:
    return {
        "source": item.source,
        "site": item.site,
        "title": item.title,
        "url": item.url,
        "summary": item.summary,
        "discussion_url": item.discussion_url,
        "points": item.points,
        "comments": item.comments,
    }
