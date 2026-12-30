"""The free news sources (docs/DISCOVERY.md §14): Hacker News' front page, what a Mastodon server
for software people passes on most, and RSS or Atom feeds.

    GET https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=50
        {"hits": [{"objectID", "title", "url" (absent on a text post), "points",
                   "num_comments", "created_at_i"}]}
    GET https://fosstodon.org/api/v1/trends/statuses?limit=20
        [{"url", "content" (HTML), "language", "sensitive", "created_at", "replies_count",
          "reblogs_count", "favourites_count"}]
    GET <feed>   RSS <item> or Atom <entry>

Techmeme's items link to Techmeme; the article is the first other link of the description. No key
is needed anywhere. Only headlines and the feeds' own summaries are read, never the articles.
"""

import json
import re
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from textwrap import shorten
from typing import Any

import httpx
from lxml import etree, html

from app.discovery.domain.news import NewsItem
from app.discovery.infrastructure.http import SourceError, get, web_url

HN_URL = "https://hn.algolia.com/api/v1/search"
HN_ITEM = "https://news.ycombinator.com/item?id="
MASTODON_URL = "https://fosstodon.org/api/v1/trends/statuses"
MAX_ITEMS = 12  # a source, newest first
MAX_SUMMARY = 200
MAX_POST = 280
PARALLEL = 12  # sources read at once

_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, recover=True)
_BYLINE = re.compile(r"\s+\([^()]*\)$")  # Techmeme: "Headline (Author/Publisher)"
_FOOTER = re.compile(r"\s*The post .* appeared first on .*$")  # what WordPress adds to a summary
_LINK = re.compile(r"https?://\S+")
_FEEDS = ("rss", "feed", "RDF")
_BLOCKS = ("p", "br", "div", "li", "blockquote", "h1", "h2", "h3", "h4")


@dataclass(frozen=True, slots=True)
class Source:
    name: str
    section: str
    read: Callable[[str, httpx.Client], list[NewsItem]]
    days: float = 2  # how far back it is read
    most: int = MAX_ITEMS
    readable: bool = False  # its articles may be the day's one to read


def collect(client: httpx.Client, now: datetime) -> tuple[list[NewsItem], list[str]]:
    """What every source gave, and the names of those that did not answer."""

    def read(source: Source) -> list[NewsItem] | None:
        try:
            return source.read(source.name, client)
        except SourceError:
            return None

    items: list[NewsItem] = []
    missing: list[str] = []
    with ThreadPoolExecutor(PARALLEL) as pool:
        answers = list(pool.map(read, SOURCES))
    for source, found in zip(SOURCES, answers, strict=True):
        if found is None:
            missing.append(source.name)
            continue
        since = now - timedelta(days=source.days)
        recent = [i for i in found if since <= i.published_at <= now]  # some list events to come
        recent.sort(key=lambda i: i.published_at, reverse=True)
        items += [
            replace(i, section=source.section, readable=source.readable)
            for i in recent[: source.most]
        ]
    return items, missing


def hacker_news(name: str, client: httpx.Client) -> list[NewsItem]:
    body = get(client, HN_URL, {"tags": "front_page", "hitsPerPage": 50}, name=name)
    try:
        hits = json.loads(body)["hits"]
    except (ValueError, KeyError, TypeError):
        hits = None
    if not isinstance(hits, list):
        raise SourceError(f"{name} sent something that is not a list of stories.")
    return [item for hit in hits if isinstance(hit, dict) and (item := _hit(name, hit))]


def _hit(name: str, hit: dict[str, Any]) -> NewsItem | None:
    title, number, at = hit.get("title"), hit.get("objectID"), hit.get("created_at_i")
    if not isinstance(title, str) or not str(number).isdigit() or not isinstance(at, int):
        return None
    discussion = f"{HN_ITEM}{number}"
    return NewsItem(
        source=name,
        title=_squeeze(title),
        url=web_url(hit.get("url")) or discussion,
        published_at=datetime.fromtimestamp(at, UTC),
        discussion_url=discussion,
        points=_count(hit.get("points")),
        comments=_count(hit.get("num_comments")),
    )


def mastodon(name: str, client: httpx.Client) -> list[NewsItem]:
    try:
        posts = json.loads(get(client, MASTODON_URL, {"limit": 20}, name=name))
    except ValueError:
        posts = None
    if not isinstance(posts, list):
        raise SourceError(f"{name} sent something that is not a list of posts.")
    return [item for post in posts if isinstance(post, dict) and (item := _post(name, post))]


def _post(name: str, post: dict[str, Any]) -> NewsItem | None:
    text = _squeeze(_LINK.sub("", _plain(str(post.get("content") or ""))[0]))
    url, at = web_url(post.get("url")), _when(str(post.get("created_at") or ""))
    if not text or url is None or at is None or post.get("sensitive"):
        return None
    if post.get("language") not in ("en", None):
        return None
    shared = (_count(post.get("reblogs_count")) or 0) + (_count(post.get("favourites_count")) or 0)
    return NewsItem(
        source=name,
        title=_cut(text, MAX_POST),
        url=url,
        published_at=at,
        discussion_url=url,
        points=shared,
        comments=_count(post.get("replies_count")),
        post=True,
    )


def feed(url: str) -> Callable[[str, httpx.Client], list[NewsItem]]:
    def read(name: str, client: httpx.Client) -> list[NewsItem]:
        return [item for _, item in entries(name, client, url, {})]

    return read


def entries(
    name: str, client: httpx.Client, url: str, query: Mapping[str, str | int]
) -> list[tuple[etree._Element, NewsItem]]:
    """The entries of a feed that can be shown, each with its XML."""
    try:
        root = etree.fromstring(get(client, url, query, name=name), _PARSER)
    except (etree.XMLSyntaxError, ValueError):
        root = None
    if root is None or etree.QName(root).localname not in _FEEDS:  # a page instead, say
        raise SourceError(f"{name} sent something that is not a feed.")
    return [(n, i) for n in root.iter("{*}item", "{*}entry") if (i := _entry(name, n))]


def techmeme(name: str, client: httpx.Client) -> list[NewsItem]:
    items = feed("https://www.techmeme.com/feed.xml")(name, client)
    return [replace(i, title=_BYLINE.sub("", i.title)) for i in items]


def lobsters(name: str, client: httpx.Client) -> list[NewsItem]:
    """Its description is only a link to the discussion."""
    return [replace(i, summary="") for i in feed("https://lobste.rs/rss")(name, client)]


def _entry(name: str, node: etree._Element) -> NewsItem | None:
    title, _ = _plain(_child(node, "title"))
    summary, links = _plain(_child(node, "description", "summary", "encoded", "content"))
    link = _child(node, "link") or next(
        (
            n.get("href") or ""
            for n in node.findall("{*}link")
            if n.get("rel", "alternate") == "alternate"
        ),
        "",
    )
    if name == "Techmeme":
        link = next((u for u in links if "techmeme.com" not in u), link)
    url = web_url(link)
    at = _when(_child(node, "pubDate", "published", "updated", "date"))
    if not title or url is None or at is None:
        return None
    discussion = next((u for u in links if "//lobste.rs/s/" in u), None)
    summary = _cut(_FOOTER.sub("", summary), MAX_SUMMARY)
    return NewsItem(name, title, url, at, summary, discussion_url=discussion)


def _cut(text: str, most: int) -> str:
    """Ends at a word."""
    return shorten(text, most, placeholder="…")


def _child(node: etree._Element, *names: str) -> str:
    for name in names:
        if text := (node.findtext(f"{{*}}{name}") or "").strip():
            return text
    return ""


def _plain(text: str) -> tuple[str, list[str]]:
    """The words of a piece of HTML, and its links."""
    if "<" not in text and "&" not in text:
        return _squeeze(text), []
    try:
        node = html.fromstring(f"<div>{text}</div>")
    except (etree.ParserError, ValueError):
        return "", []
    for block in node.iter(*_BLOCKS):  # only these part two words
        block.tail = f" {block.tail or ''}"
    return _squeeze("".join(str(t) for t in node.itertext())), [
        a.get("href") or "" for a in node.iter("a")
    ]


def _when(text: str) -> datetime | None:
    for parse in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            at = parse(text)
        except ValueError:
            continue
        return at if at.tzinfo else at.replace(tzinfo=UTC)
    return None


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _count(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


AI, COMPANIES, PROGRAMMING = "AI", "Engineering blogs", "Programming"


def _blog(name: str, section: str, url: str) -> Source:
    """It posts now and then, so it is read far back; what was shown once does not come back."""
    return Source(name, section, feed(url), days=21, most=5, readable=section != AI)


# To follow another feed, add a line. The sections are shown in this order.
SOURCES = (
    Source("Hacker News", "Discussions", hacker_news, days=4, most=30),
    Source("Lobsters", "Discussions", lobsters, days=3),
    Source("Mastodon", "Discussions", mastodon, days=3),
    Source("Techmeme", "Tech news", techmeme, most=15),
    Source("TechCrunch", "Tech news", feed("https://techcrunch.com/feed/")),
    Source("Ars Technica", "Tech news", feed("https://feeds.arstechnica.com/arstechnica/index")),
    Source("The Verge", "Tech news", feed("https://www.theverge.com/rss/index.xml")),
    Source("The Register", "Tech news", feed("https://www.theregister.com/headlines.atom")),
    Source("The New Stack", "Tech news", feed("https://thenewstack.io/feed/")),
    Source("LWN", "Tech news", feed("https://lwn.net/headlines/rss")),
    Source("Phoronix", "Tech news", feed("https://www.phoronix.com/rss.php"), most=6),
    Source("BleepingComputer", "Tech news", feed("https://www.bleepingcomputer.com/feed/")),
    Source("The Hacker News", "Tech news", feed("https://feeds.feedburner.com/TheHackersNews")),
    Source("Dark Reading", "Tech news", feed("https://www.darkreading.com/rss.xml"), most=6),
    Source("Krebs on Security", "Tech news", feed("https://krebsonsecurity.com/feed/"), days=7),
    Source("Schneier on Security", "Tech news", feed("https://www.schneier.com/feed/atom/")),
    Source("SD Times", "Tech news", feed("https://sdtimes.com/feed/")),
    Source("The Decoder", AI, feed("https://the-decoder.com/feed/")),
    Source("Wired", AI, feed("https://www.wired.com/feed/tag/ai/latest/rss")),
    Source("OpenAI", AI, feed("https://openai.com/news/rss.xml"), days=7),
    Source("Google DeepMind", AI, feed("https://deepmind.google/blog/rss.xml"), days=7),
    Source("Google AI", AI, feed("https://blog.google/technology/ai/rss/"), days=7),
    Source("Hugging Face", AI, feed("https://huggingface.co/blog/feed.xml"), days=7),
    Source("Latent Space", AI, feed("https://www.latent.space/feed"), days=3),
    Source(
        "MIT Technology Review",
        AI,
        feed("https://www.technologyreview.com/topic/artificial-intelligence/feed/"),
        days=7,
    ),
    _blog("Google Research", AI, "https://research.google/blog/rss/"),
    _blog("Microsoft Research", AI, "https://www.microsoft.com/en-us/research/feed/"),
    _blog("Apple Machine Learning", AI, "https://machinelearning.apple.com/rss.xml"),
    _blog("Amazon Science", AI, "https://www.amazon.science/index.rss"),
    _blog("Berkeley AI Research", AI, "https://bair.berkeley.edu/blog/feed.xml"),
    _blog("Mistral", AI, "https://mistral.ai/rss.xml"),
    _blog("Together AI", AI, "https://www.together.ai/blog/rss.xml"),
    _blog("PyTorch", AI, "https://pytorch.org/feed/"),
    _blog("NVIDIA", AI, "https://developer.nvidia.com/blog/feed"),
    _blog("Interconnects", AI, "https://www.interconnects.ai/feed"),
    _blog("Ahead of AI", AI, "https://magazine.sebastianraschka.com/feed"),
    _blog("Import AI", AI, "https://importai.substack.com/feed"),
    _blog("Netflix", COMPANIES, "https://netflixtechblog.com/feed"),
    _blog("Meta", COMPANIES, "https://engineering.fb.com/feed/"),
    _blog("Stripe", COMPANIES, "https://stripe.com/blog/feed.rss"),
    _blog("GitHub", COMPANIES, "https://github.blog/feed/"),
    _blog("Cloudflare", COMPANIES, "https://blog.cloudflare.com/rss/"),
    _blog("AWS", COMPANIES, "https://aws.amazon.com/blogs/aws/feed/"),
    _blog("AWS Architecture", COMPANIES, "https://aws.amazon.com/blogs/architecture/feed/"),
    _blog("Microsoft", COMPANIES, "https://devblogs.microsoft.com/engineering-at-microsoft/feed/"),
    _blog("Shopify", COMPANIES, "https://shopify.engineering/blog.atom"),
    _blog("Airbnb", COMPANIES, "https://medium.com/feed/airbnb-engineering"),
    _blog("Pinterest", COMPANIES, "https://medium.com/feed/pinterest-engineering"),
    _blog("Spotify", COMPANIES, "https://engineering.atspotify.com/feed/"),
    _blog("Slack", COMPANIES, "https://slack.engineering/feed/"),
    _blog("Discord", COMPANIES, "https://discord.com/blog/rss.xml"),
    _blog("Dropbox", COMPANIES, "https://dropbox.tech/feed"),
    _blog("DoorDash", COMPANIES, "https://careersatdoordash.com/feed/"),
    _blog("Grab", COMPANIES, "https://engineering.grab.com/feed.xml"),
    _blog("Zalando", COMPANIES, "https://engineering.zalando.com/atom.xml"),
    _blog("Canva", COMPANIES, "https://www.canva.dev/blog/engineering/feed.xml"),
    _blog("Figma", COMPANIES, "https://www.figma.com/blog/feed/atom.xml"),
    _blog("Jane Street", COMPANIES, "https://blog.janestreet.com/feed.xml"),
    _blog("Fly.io", COMPANIES, "https://fly.io/blog/feed.xml"),
    _blog("Tailscale", COMPANIES, "https://tailscale.com/blog/index.xml"),
    _blog("PlanetScale", COMPANIES, "https://planetscale.com/blog/feed.atom"),
    _blog("Honeycomb", COMPANIES, "https://www.honeycomb.io/rss/blog.xml"),
    _blog("Grafana", COMPANIES, "https://grafana.com/blog/index.xml"),
    _blog("Sentry", COMPANIES, "https://blog.sentry.io/feed.xml"),
    _blog("Docker", COMPANIES, "https://www.docker.com/blog/feed/"),
    _blog("Temporal", COMPANIES, "https://temporal.io/blog/feed.xml"),
    _blog("Redis", COMPANIES, "https://redis.io/blog/feed/"),
    _blog("Supabase", COMPANIES, "https://supabase.com/rss.xml"),
    _blog("Neon", COMPANIES, "https://neon.com/blog/rss.xml"),
    _blog("Expedia", COMPANIES, "https://medium.com/feed/expedia-group-tech"),
    _blog("Wise", COMPANIES, "https://medium.com/feed/wise-engineering"),
    _blog("Trail of Bits", COMPANIES, "https://blog.trailofbits.com/feed/"),
    Source("InfoQ", PROGRAMMING, feed("https://feed.infoq.com/"), days=3, readable=True),
    _blog("Simon Willison", PROGRAMMING, "https://simonwillison.net/atom/everything/"),
    _blog("Stack Overflow", PROGRAMMING, "https://stackoverflow.blog/feed/"),
    _blog("Martin Fowler", PROGRAMMING, "https://martinfowler.com/feed.atom"),
    _blog("Pragmatic Engineer", PROGRAMMING, "https://newsletter.pragmaticengineer.com/feed"),
    _blog("ByteByteGo", PROGRAMMING, "https://blog.bytebytego.com/feed"),
    _blog("Marc Brooker", PROGRAMMING, "https://brooker.co.za/blog/rss.xml"),
    _blog("Julia Evans", PROGRAMMING, "https://jvns.ca/atom.xml"),
    _blog("Dan Luu", PROGRAMMING, "https://danluu.com/atom.xml"),
    _blog("Eugene Yan", PROGRAMMING, "https://eugeneyan.com/rss/"),
    _blog("Hamel Husain", PROGRAMMING, "https://hamel.dev/index.xml"),
    _blog("CSS-Tricks", PROGRAMMING, "https://css-tricks.com/feed/"),
    _blog("Planet PostgreSQL", PROGRAMMING, "https://planet.postgresql.org/rss20.xml"),
    _blog("Python", PROGRAMMING, "https://blog.python.org/feeds/posts/default"),
    _blog("TypeScript", PROGRAMMING, "https://devblogs.microsoft.com/typescript/feed/"),
    _blog("Kubernetes", PROGRAMMING, "https://kubernetes.io/feed.xml"),
    _blog("Go", PROGRAMMING, "https://go.dev/blog/feed.atom"),
    _blog("Rust", PROGRAMMING, "https://blog.rust-lang.org/feed.xml"),
)
