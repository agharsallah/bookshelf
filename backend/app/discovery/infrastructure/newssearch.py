"""A free search for news on your topics (docs/DISCOVERY.md §14), so that a story none of the feeds
has can still be found.

    GET https://news.google.com/rss/search?q=<query> when:2d&hl=en-US&gl=US&ceid=US:en
        RSS items: title "Headline - Publisher", link a redirect, source the publisher and its site

Hacker News' own search found nothing on eight topics that its front page did not have, and Bing
answered in the language of the place it was asked from (30 December 2026).
"""

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
from itertools import chain
from urllib.parse import urlsplit

import httpx
from lxml import etree

from app.discovery.domain.news import NewsItem
from app.discovery.infrastructure.http import SourceError
from app.discovery.infrastructure.newsfeeds import entries

NAME = "Google News"
URL = "https://news.google.com/rss/search"
SECTION = "Your topics"
DAYS = 2
MOST = 10  # a query, best match first
PARALLEL = 2  # it refuses some when more come at once
_PRESS = frozenset(  # they publish what companies pay for
    [
        "prnewswire.com",
        "globenewswire.com",
        "businesswire.com",
        "einpresswire.com",
        "einnews.com",
        "openpr.com",
        "accesswire.com",
        "newswire.com",
        "prweb.com",
        "prlog.org",
        "marketsandmarkets.com",
    ]
)


def search(
    client: httpx.Client, queries: Sequence[str], now: datetime
) -> tuple[list[NewsItem], list[str]]:
    """What was found for each query, and the search's name when it did not answer one."""

    def ask(query: str) -> list[NewsItem] | None:
        asked = {"q": f"{query} when:{DAYS}d", "hl": "en-US", "gl": "US", "ceid": "US:en"}
        try:
            pairs = entries(NAME, client, URL, asked)
        except SourceError:
            return None
        since = now - timedelta(days=DAYS)
        found = [item for node, entry in pairs if (item := _published(node, entry))]
        return [i for i in found if since <= i.published_at <= now][:MOST]

    with ThreadPoolExecutor(PARALLEL) as pool:
        answers = list(pool.map(ask, queries))
    return list(chain.from_iterable(a or [] for a in answers)), [NAME] if None in answers else []


def _published(node: etree._Element, entry: NewsItem) -> NewsItem | None:
    """The publisher is the source; the summary only repeats the title."""
    origin = node.find("{*}source")
    publisher = (origin.text or "").strip() if origin is not None else ""
    if origin is None or not publisher:
        return None
    site = (urlsplit(origin.get("url") or "").hostname or "").removeprefix("www.")
    if site in _PRESS:
        return None
    title = entry.title.removesuffix(f" - {publisher}")
    return replace(entry, source=publisher, title=title, summary="", home=site, section=SECTION)
