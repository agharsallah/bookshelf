"""Industry news (docs/DISCOVERY.md §14): what the feeds gave, and which of the model's stories
hold. The model says which headlines tell one story; Python counts who told it and refuses
a group whose headlines have nothing in common."""

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

Use = Literal["news", "talked_about", "worth_reading"]

REPEATED = 2  # a story told by this many sources comes before the others
MAX_STORIES = 5
STORY_DAYS = 3  # blogs are read further back, and an old post is no event of today
MAX_TALKED = 2
MAX_HEADLINES = 10  # a section, so that it stays on one screen
MAX_FROM_SOURCE = 4  # of them
MIN_COMMENTS = 100  # what makes a link "talked about"
MIN_POINTS = 100  # or, for a post on a social network, this many who passed it on or liked it
SAME_TITLE = 0.8  # this share of two titles' words, and they are one article under two addresses
RARE = 4  # one shared word is enough when at most this many headlines have it

_POST_HOSTS = {"x.com", "bsky.app", "linkedin.com", "threads.net", "threads.com"}
_TRACKING = re.compile(r"^(utm_\w+|ref|source|fbclid|gclid)$")
_WORD = re.compile(r"[a-z0-9][a-z0-9.+#-]*[a-z0-9+#]|[a-z0-9]")
_NUMBER = re.compile(r"(?!\b[23]D\b)\d+(?:[.,]\d+)*")  # "3D" is a word
_COMMON = frozenset(
    re.findall(
        r"\w+",
        """
    about after again all also and any are back been before being best but can could did does down
    for from get gets had has have her here his how into its just know last like made make makes may
    more most new news not now off one only our out over own said says see she should show some
    still than that the their them then there these they this those through time top two use used
    users uses using very was way week were what when where which while who why will with without
    work would year years yet you your
    """,
    )
)


@dataclass(frozen=True, slots=True)
class NewsItem:
    source: str  # the feed, as it is shown
    title: str
    url: str
    published_at: datetime
    summary: str = ""
    discussion_url: str | None = None
    points: int | None = None
    comments: int | None = None
    section: str = ""  # the part of the news its source belongs to
    readable: bool = False  # the feed publishes articles worth reading in full
    post: bool = False  # the source is a social network
    home: str = ""  # the publisher's site, when `url` is a redirect

    @property
    def site(self) -> str:
        return self.home or _host(self.url)

    @property
    def is_post(self) -> bool:
        """A post on a social network."""
        return self.post or any(self.site == h or self.site.endswith(f".{h}") for h in _POST_HOSTS)

    @property
    def uses(self) -> list[Use]:
        """Where on the page it may go."""
        talked = self.discussion_url and (
            (self.comments or 0) >= MIN_COMMENTS
            or (self.is_post and (self.points or 0) >= MIN_POINTS)
        )
        return [
            "news",
            *(("talked_about",) if talked else ()),
            *(("worth_reading",) if self.readable else ()),
        ]


def _host(url: str) -> str:
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    return "x.com" if host in {"twitter.com", "mobile.twitter.com"} else host


def url_key(url: str) -> str:
    """The same page, whatever its scheme, `www.`, escapes or tracking parameters."""
    parts = urlsplit(url)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if not _TRACKING.match(k)])
    return f"{_host(url)}{unquote(parts.path).rstrip('/')}{'?' + query if query else ''}"


def words(text: str) -> set[str]:
    """The words of `text` that say what it is about."""
    return {w for w in _WORD.findall(text.lower()) if len(w) > 2 and w not in _COMMON}


class Shown:
    """What the reader saw on earlier days: an article comes once, wherever it is found again."""

    def __init__(self, links: Iterable[tuple[str, str]]) -> None:
        """`links` are addresses and titles."""
        self._pages: set[str] = set()
        self._titles: list[set[str]] = []
        for url, title in links:
            self._add(url, title)

    def _add(self, url: str, title: str) -> None:
        self._pages.add(url_key(url))
        if len(found := words(title)) >= 3:  # fewer do not tell one article from another
            self._titles.append(found)

    def new(self, items: Iterable[NewsItem]) -> list[NewsItem]:
        """Those not seen yet; each counts as seen for the ones after it."""
        found: list[NewsItem] = []
        for item in items:
            if not self.has(item):
                found.append(item)
                self._add(item.url, item.title)
        return found

    def has(self, item: NewsItem) -> bool:
        title = words(item.title)
        return url_key(item.url) in self._pages or any(
            len(title & other) >= SAME_TITLE * len(title | other) for other in self._titles
        )


class Likeness:
    """Whether two headlines can be about one thing, judged among all of the day's."""

    def __init__(self, items: Sequence[NewsItem]) -> None:
        self._words = {id(i): words(f"{i.title} {i.summary}") for i in items}
        self._seen = Counter(w for found in self._words.values() for w in found)

    def alike(self, a: NewsItem, b: NewsItem) -> bool:
        if url_key(a.url) == url_key(b.url):
            return True
        shared = self._words[id(a)] & self._words[id(b)]
        return len(shared) >= 2 or any(self._seen[w] <= RARE for w in shared)

    def together(self, items: Sequence[NewsItem]) -> list[NewsItem]:
        """The largest part of `items` in which each is like another one."""
        left, best = list(items), list[NewsItem]()
        while left:
            group = [left.pop(0)]
            for member in group:  # grows while it is read
                joined = [i for i in left if self.alike(member, i)]
                group += joined
                left = [i for i in left if i not in joined]
            best = max(best, group, key=len)
        return best


def sources_of(items: Iterable[NewsItem]) -> list[str]:
    return list(dict.fromkeys(i.source for i in items))


def one_a_page(items: Iterable[NewsItem]) -> list[NewsItem]:
    """Sources often lead to the same page: it is listed once, with its discussion if it has one."""
    pages: dict[str, NewsItem] = {}
    for item in items:
        kept = pages.get(key := url_key(item.url))
        if kept is None or (item.discussion_url and not kept.discussion_url):
            pages[key] = item
    return list(pages.values())


def unknown_numbers(text: str, items: Iterable[NewsItem]) -> list[str]:
    """Numbers in `text` that none of `items` gives."""
    known = {
        n
        for i in items
        for n in _NUMBER.findall(f"{i.title} {i.summary} {i.points or ''} {i.comments or ''}")
    }
    return [n for n in _NUMBER.findall(text) if n not in known]
