"""arXiv: the day's announcements (RSS) and the papers of missed days (API).

    GET https://rss.arxiv.org/rss/cs.AI+cs.CL
        <item> <title> <link>…/abs/2612.35591 <description>arXiv:… Announce Type: new
        Abstract: … <category>… <arxiv:announce_type> <arxiv:DOI> <dc:creator>
    GET https://export.arxiv.org/api/query?search_query=(cat:…) AND submittedDate:[… TO …]
        Atom <entry> <id>…/abs/2612.37735v1 <published> <summary> <category term=…>
        <arxiv:primary_category> <author><name>; <opensearch:totalResults>

The feed holds only the latest announcement day (its `pubDate`) and is empty at weekends. A
bad category gives a feed titled "Feed error …" with status 200. arXiv asks for one request
every 3 seconds on one connection; an `Arxiv` keeps to that and tries a failed request once
more. `sleep` and `clock` are injected so tests never wait.
"""

import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from email.utils import parsedate_to_datetime

import httpx
from lxml import etree

from app.discovery.domain.identity import arxiv_month, last_day_of_month, looks_like_survey
from app.discovery.domain.paper import FoundPaper
from app.discovery.domain.vocabulary import DiscoverySource
from app.discovery.infrastructure.http import SourceError, get
from app.discovery.infrastructure.tex import author_names
from app.papers.domain.works import arxiv_pdf_url, normalize_arxiv_id, normalize_doi

RSS_URL = "https://rss.arxiv.org/rss/"
API_URL = "https://export.arxiv.org/api/query"
SECONDS_BETWEEN = 3.0
PAGE_SIZE = 500
MAX_SUBMITTED = 8000  # newest first; two weeks of the default categories (about 720 a day)

_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
_NS = {
    "a": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
    "dc": "http://purl.org/dc/elements/1.1/",
    "os": "http://a9.com/-/spec/opensearch/1.1/",
}
_KEPT_TYPES = {"new", "cross"}
_ANNOUNCE_TYPE = re.compile(r"Announce Type:\s*(\S+)")


@dataclass(frozen=True, slots=True)
class Feed:
    """One announcement day; `day` is None when the feed is empty."""

    day: date | None = None
    papers: list[FoundPaper] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Submitted:
    papers: list[FoundPaper]
    truncated: bool = False  # older papers of the window were left out


class Arxiv:
    def __init__(
        self,
        client: httpx.Client,
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._sleep = sleep
        self._clock = clock
        self._last: float | None = None  # when the last request ended

    def announced(self, categories: Sequence[str]) -> Feed:
        """The latest announcement day: new papers and cross-lists, never replacements."""
        channel = self._xml(RSS_URL + "+".join(categories), {}).find("channel")
        if channel is None:
            raise SourceError("arXiv sent a feed without a channel.")
        if _text(channel, "title").startswith("Feed error"):
            reason = _text(channel, "description").split(". ")[0][:200]
            raise SourceError(f"arXiv refused the categories: {reason}.")
        items = channel.findall("item")
        day = _rss_date(_text(channel, "pubDate")) if items else None
        papers = [p for item in items if (p := _announced_paper(item, day)) is not None]
        return Feed(day=day, papers=papers)

    def submitted(
        self, categories: Sequence[str], start: date, end: date, *, limit: int = MAX_SUBMITTED
    ) -> Submitted:
        """Papers first submitted from `start` to `end` (GMT days, inclusive), newest first."""
        anywhere = " OR ".join(f"cat:{c}" for c in categories)
        query = f"({anywhere}) AND submittedDate:[{start:%Y%m%d}0000 TO {end:%Y%m%d}2359]"
        papers: list[FoundPaper] = []
        offset = total = 0
        while offset == 0 or offset < min(total, limit):
            feed = self._xml(
                API_URL,
                {
                    "search_query": query,
                    "start": offset,
                    "max_results": min(PAGE_SIZE, limit - offset),
                    "sortBy": "submittedDate",
                    "sortOrder": "descending",
                },
            )
            entries = feed.findall("a:entry", _NS)
            total = int(_text(feed, "os:totalResults") or 0)
            if not entries:
                if offset < total:  # a known API fault: a page comes back empty
                    raise SourceError("arXiv sent an incomplete list.")
                break
            papers.extend(p for entry in entries if (p := _submitted_paper(entry)) is not None)
            offset += len(entries)
        return Submitted(papers=papers, truncated=offset < total)

    def _xml(self, url: str, params: Mapping[str, str | int]) -> etree._Element:
        try:
            body = self._paced(url, params)
        except SourceError as exc:
            if not exc.passing:
                raise
            body = self._paced(url, params)
        try:
            return etree.fromstring(body, _PARSER)
        except (etree.XMLSyntaxError, ValueError):
            raise SourceError("arXiv sent something that is not XML.") from None

    def _paced(self, url: str, params: Mapping[str, str | int]) -> bytes:
        if self._last is not None:
            wait = self._last + SECONDS_BETWEEN - self._clock()
            if wait > 0:
                self._sleep(wait)
        try:
            return get(self._client, url, params, name="arXiv")
        finally:
            self._last = self._clock()


def _announced_paper(item: etree._Element, day: date | None) -> FoundPaper | None:
    description = _text(item, "description")
    stated = _ANNOUNCE_TYPE.search(description)
    kind = _text(item, "arxiv:announce_type") or (stated.group(1) if stated else "")
    arxiv_id = _arxiv_id(_text(item, "link"))
    published = _rss_date(_text(item, "pubDate")) or day
    title = _text(item, "title")
    if kind not in _KEPT_TYPES or arxiv_id is None or published is None or not title:
        return None
    month = arxiv_month(arxiv_id)
    if kind == "cross" and month is not None:  # may be an old paper: no later than its id
        published = min(published, last_day_of_month(month))
    return _paper(
        arxiv_id,
        title,
        published,
        authors=author_names(_text(item, "dc:creator")),
        abstract=description.partition("Abstract:")[2].strip(),
        categories=[_squeeze(c.text) for c in item.findall("category")],
        doi=_text(item, "arxiv:DOI"),
    )


def _submitted_paper(entry: etree._Element) -> FoundPaper | None:
    arxiv_id = _arxiv_id(_text(entry, "a:id"))
    title = _text(entry, "a:title")
    try:
        published = datetime.fromisoformat(_text(entry, "a:published")).date()
    except ValueError:
        return None
    if arxiv_id is None or not title:
        return None
    primary = entry.find("arxiv:primary_category", _NS)
    terms = [c.get("term") or "" for c in entry.findall("a:category", _NS)]
    if primary is not None:
        terms.insert(0, primary.get("term") or "")
    names = [_squeeze(name.text) for name in entry.findall("a:author/a:name", _NS)]
    return _paper(
        arxiv_id,
        title,
        published,
        authors=tuple(n for n in names if n),
        abstract=_text(entry, "a:summary"),
        categories=terms,
        doi=_text(entry, "arxiv:doi"),
    )


def _paper(
    arxiv_id: str,
    title: str,
    published_on: date,
    *,
    authors: tuple[str, ...],
    abstract: str,
    categories: Sequence[str],
    doi: str,
) -> FoundPaper:
    return FoundPaper(
        source=DiscoverySource.ARXIV.value,
        title=title,
        published_on=published_on,
        arxiv_id=arxiv_id,
        doi=_doi(doi),
        authors=authors,
        abstract=abstract or None,
        categories=tuple(dict.fromkeys(c for c in categories if c)),
        is_survey=looks_like_survey(title),
        pdf_url=arxiv_pdf_url(arxiv_id),
    )


def _text(node: etree._Element, path: str) -> str:
    return _squeeze(node.findtext(path, namespaces=_NS))


def _squeeze(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _arxiv_id(url: str) -> str | None:
    try:
        return normalize_arxiv_id(url)
    except ValueError:
        return None


def _doi(value: str) -> str | None:
    try:
        return normalize_doi(value.split()[0]) if value else None
    except ValueError:
        return None


def _rss_date(value: str) -> date | None:
    """`Wed, 23 Dec 2026 00:00:00 -0500` → the day arXiv means, in its own time zone."""
    try:
        return parsedate_to_datetime(value).date()
    except ValueError:
        return None
