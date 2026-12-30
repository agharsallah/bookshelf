"""Hugging Face daily papers: what readers voted for, with repositories and stars.

    GET https://huggingface.co/api/daily_papers?date=2026-12-21&limit=100&p=0
    GET https://huggingface.co/api/daily_papers?sort=trending&limit=50
        [{"paper": {"id": "2612.12272", "title": …, "summary": …, "authors": [{"name": …}],
                    "publishedAt": "2026-12-08T00:00:00.000Z", "upvotes": 154,
                    "githubRepo": …, "githubStars": 3, "projectPage": …}, "numComments": 5}]

A page past the end is `[]`, as are most weekend days; a date after today in UTC is a 400.
Links are typed in by users, so only http(s) URLs are kept.
"""

import json
import re
from datetime import date
from typing import Any

import httpx

from app.discovery.domain.identity import looks_like_survey
from app.discovery.domain.paper import FoundPaper, Signals
from app.discovery.domain.vocabulary import DiscoverySource
from app.discovery.infrastructure.http import SourceError, get, web_url
from app.papers.domain.works import arxiv_pdf_url, normalize_arxiv_id

URL = "https://huggingface.co/api/daily_papers"
PAGE_SIZE = 100
MAX_PAGES = 3  # a day has about 40 papers
TRENDING = 50
MAX_COUNT = 2**31 - 1  # the int columns of discovery_signals


def daily(client: httpx.Client, day: date) -> list[FoundPaper]:
    """The papers submitted to the page of `day`."""
    papers: list[FoundPaper] = []
    for page in range(MAX_PAGES):
        items = _page(client, {"date": day.isoformat(), "limit": PAGE_SIZE, "p": page})
        papers.extend(p for item in items if (p := _paper(item)) is not None)
        if len(items) < PAGE_SIZE:
            break
    return papers


def trending(client: httpx.Client) -> list[FoundPaper]:
    items = _page(client, {"sort": "trending", "limit": TRENDING})
    return [p for item in items if (p := _paper(item)) is not None]


def _page(client: httpx.Client, params: dict[str, str | int]) -> list[Any]:
    try:
        body = json.loads(get(client, URL, params, name="Hugging Face"))
    except ValueError:
        body = None
    if not isinstance(body, list):
        raise SourceError("Hugging Face sent something that is not a list of papers.")
    return body


def _paper(item: Any) -> FoundPaper | None:
    data = item.get("paper") if isinstance(item, dict) else None
    if not isinstance(data, dict):
        return None
    title = _text(data.get("title"))
    try:
        arxiv_id = normalize_arxiv_id(str(data.get("id")))
        published_on = date.fromisoformat(str(data.get("publishedAt"))[:10])
    except ValueError:
        return None
    if not title:
        return None
    authors = [_text(a.get("name")) for a in data.get("authors") or [] if isinstance(a, dict)]
    code_url = web_url(data.get("githubRepo"))
    return FoundPaper(
        source=DiscoverySource.HUGGINGFACE.value,
        title=title,
        published_on=published_on,
        arxiv_id=arxiv_id,
        authors=tuple(a for a in authors if a),
        abstract=_text(data.get("summary")) or None,
        is_survey=looks_like_survey(title),
        pdf_url=arxiv_pdf_url(arxiv_id),
        code_url=code_url,
        project_url=web_url(data.get("projectPage")),
        signals=Signals(
            upvotes=_count(data.get("upvotes")),
            stars=_count(data.get("githubStars")) if code_url else None,
        ),
    )


def _text(value: object) -> str:
    return re.sub(r"\s+", " ", value).strip() if isinstance(value, str) else ""


def _count(value: object) -> int | None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        return None
    return min(value, MAX_COUNT)
