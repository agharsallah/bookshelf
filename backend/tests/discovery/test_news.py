"""The news page: what the feeds give, which stories hold, and that it never costs a digest."""

import json
import uuid
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from app.discovery.application.news import ask, request_of, run_refresh, write_news
from app.discovery.application.runs import local_today
from app.discovery.domain.interests import DEFAULT_INTERESTS
from app.discovery.domain.news import Likeness, NewsItem, one_a_page, unknown_numbers, url_key
from app.discovery.domain.vocabulary import DiscoveryStage
from app.discovery.infrastructure import newsfeeds, newssearch
from app.distillation.application.model_runner import FakeRunner, UsageLimitError
from app.jobs.handlers import discovery as handlers
from app.jobs.registry import JobContext, PermanentJobError, get_handler
from app.jobs.vocabulary import JobKind
from app.models import Job
from app.schemas.discovery import DigestBody
from app.shared.errors import InvalidInputError
from tests.discovery.factories import make_run
from tests.discovery.test_discovery_api import AUTH
from tests.discovery.test_write import GOOD, add_picks, digest, shown, write

TODAY = date(2026, 12, 29)
NOW = datetime(2026, 12, 29, 8, tzinfo=UTC)
ARTICLE = "https://support.example.com/removing-a-test"


def hit(number, title, url=None, *, points=100, comments=10, hours=20):
    at = int((NOW - timedelta(hours=hours)).timestamp())
    row = {"objectID": str(number), "title": title, "points": points, "num_comments": comments}
    return row | {"created_at_i": at} | ({"url": url} if url else {})


HITS = [
    hit(1, "Editor maker confirms a hidden test", "https://twitter.com/dev/status/1", points=2221),
    hit(2, "Ansible Galaxy down over 24 hours", "https://status.ansible.example", points=206),
    hit(3, "Bees need six nutrients", "https://science.example/bees", points=257),
    hit(4, "What are you building?", comments=541),
    hit(5, "An old link", "https://old.example/a", hours=200),
]
TECHMEME = f"""<rss><channel>
<item><title>An attacker breached Ansible's Galaxy registry through a zero-day (Lava)</title>
<link>https://www.techmeme.com/261228/p17#a</link><pubDate>Mon, 28 Dec 2026 15:35:23 -0500</pubDate>
<description><![CDATA[<A HREF="{ARTICLE}"><IMG SRC="x.jpg"></A>
<A HREF="https://www.techmeme.com/261228/p17#a">link</A> Lava: <B>Galaxy</B> is offline
&mdash; since Dec. 26]]></description></item></channel></rss>"""
ATOM = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Publishing Git repos</title>
<link rel="self" href="https://blog.example/self"/><link href="https://blog.example/git?utm_source=f"/>
<updated>2026-12-28T10:00:00Z</updated><summary type="html">&lt;p&gt;Static &lt;b&gt;sites&lt;/b&gt;
&lt;/p&gt;</summary></entry></feed>"""
LINK = '<a href="https://a.example/x"><span>https://</span><span>a.example/x</span></a>'
EMPTY = "<rss><channel></channel></rss>"


def rss(title, description):
    return f"""<rss><channel><item><title>{title}</title><link>https://a.example/1</link>
<pubDate>Mon, 28 Dec 2026 15:35:23 -0500</pubDate>
<description><![CDATA[{description}]]></description></item></channel></rss>"""


def feeds(**answers):
    """Answers by a part of the host; `None` is a server error."""
    known = {
        "algolia": {"hits": HITS},
        "techmeme": TECHMEME,
        "simonwillison": ATOM,
        "fosstodon": [],
    } | answers

    def handle(request: httpx.Request) -> httpx.Response:
        body = next((v for k, v in known.items() if k in request.url.host), EMPTY)
        if body is None:
            return httpx.Response(500)
        if isinstance(body, str):
            return httpx.Response(200, text=body)
        return httpx.Response(200, json=body)

    return handle


def client(**answers):
    return httpx.Client(transport=httpx.MockTransport(feeds(**answers)))


# N1 the post, N2 Galaxy on HN, N3 bees, N4 the question, N5 Techmeme, N6 the blog
GALAXY = {"headline": "Galaxy is offline", "text": "It was breached.", "item_ids": ["N2", "N5"]}
TOPIC = DEFAULT_INTERESTS.topics[0].name


def reply(stories=(GALAXY,), talked=(), read=None, headlines=()):
    stories = [{"why": None} | s for s in stories]
    body = {"stories": stories, "talked_about": list(talked), "worth_reading": read}
    return json.dumps(body | {"headlines": list(headlines), "searches": ["agent memory"]})


def news(session, *replies, **answers):
    runner = FakeRunner(*replies)
    run = make_run(session, TODAY, stage=DiscoveryStage.WRITE)
    body = write_news(
        session, run.id, TODAY, DEFAULT_INTERESTS, client=client(**answers), runner=runner, now=NOW
    )
    return body, runner


# --- The feeds ----------------------------------------------------------------------


def test_the_feeds_give_headlines_with_the_article_they_lead_to():
    items, missing = newsfeeds.collect(client(), NOW)
    by_title = {i.title: i for i in items}

    assert missing == [] and "An old link" not in by_title
    galaxy = by_title["An attacker breached Ansible's Galaxy registry through a zero-day"]
    assert (galaxy.source, galaxy.url) == ("Techmeme", ARTICLE)
    assert "Galaxy is offline — since Dec. 26" in galaxy.summary
    blog = by_title["Publishing Git repos"]
    assert blog.url.startswith("https://blog.example/git") and blog.summary == "Static sites"
    question = by_title["What are you building?"]
    assert question.url == question.discussion_url == "https://news.ycombinator.com/item?id=4"


def test_the_posts_people_pass_on_are_read_but_not_hidden_or_foreign_ones():
    post = {"url": "https://m.example/@a/1", "content": f"<p>Man pages<br><b>st</b>op {LINK}</p>"}
    post |= {"language": "en", "created_at": "2026-12-28T10:00:00Z", "reblogs_count": 99}
    others = [post | {"sensitive": True}, post | {"language": "de"}, post | {"content": ""}, 3]
    items, _ = newsfeeds.collect(client(fosstodon=[post, *others]), NOW)
    (found,) = [i for i in items if i.source == "Mastodon"]
    assert (found.title, found.points, found.section) == ("Man pages stop", 99, "Discussions")
    assert "talked_about" not in found.uses
    assert "talked_about" in replace(found, points=100).uses


def test_a_summary_ends_at_a_word_and_leaves_out_what_the_site_adds():
    link = '<a href="https://lobste.rs/s/abc/merkle">Comments</a>'
    items, _ = newsfeeds.collect(
        client(
            lobste=rss("Merkle trees", link),
            thenewstack=rss("Code review", "It may end. The post Code review appeared first on X."),
            lwn=rss("Long", "word " * 60),
        ),
        NOW,
    )
    by = {i.source: i for i in items}
    assert by["Lobsters"].summary == ""
    assert by["Lobsters"].discussion_url == "https://lobste.rs/s/abc/merkle"
    assert by["The New Stack"].summary == "It may end."
    assert by["LWN"].summary.endswith("word…") and len(by["LWN"].summary) <= 200


def test_a_feed_with_only_the_whole_post_gives_its_start():
    whole = rss("How we cache", "").replace(
        "<description><![CDATA[]]></description>",
        '<e:encoded xmlns:e="http://purl.org/rss/1.0/modules/content/">'
        "<![CDATA[<h3>Caching</h3><p>We keep it close.</p>]]></e:encoded>",
    )
    items, _ = newsfeeds.collect(client(netflixtechblog=whole), NOW)
    (found,) = [i for i in items if i.source == "Netflix"]
    assert found.summary == "Caching We keep it close." and "worth_reading" in found.uses


def test_a_source_that_fails_is_named_and_the_others_are_read():
    items, missing = newsfeeds.collect(
        client(
            techmeme=None,
            algolia=["?"],
            openai="oops",
            fosstodon={},
            slack="<html><p>Moved</p></html>",
        ),
        NOW,
    )
    assert missing == ["Hacker News", "Mastodon", "Techmeme", "OpenAI", "Slack"]
    assert [i.source for i in items] == ["Simon Willison"]


GOOGLE = f"""<rss><channel>
<item><title>Agents get a memory - Example Daily</title><link>https://news.google.com/rss/a/1</link>
<pubDate>{(NOW - timedelta(hours=3)).strftime("%a, %d %b %Y %H:%M:%S GMT")}</pubDate>
<description>Agents get a memory Example Daily</description>
<source url="https://www.daily.example">Example Daily</source></item>
<item><title>We are the leader - Wire</title><link>https://news.google.com/rss/a/2</link>
<pubDate>Mon, 28 Dec 2026 15:35:23 GMT</pubDate>
<source url="https://www.prnewswire.com">Wire</source></item>
<item><title>Ansible Galaxy down over 24 hours - Paper</title><link>https://news.google.com/3</link>
<pubDate>Mon, 28 Dec 2026 15:35:23 GMT</pubDate>
<source url="https://paper.example">Paper</source></item></channel></rss>"""


def test_a_search_on_your_topics_adds_what_no_feed_had(session):
    asked = []

    def handle(request):
        asked.append(request.url)
        return feeds(**{"news.google": GOOGLE})(request)

    runner = FakeRunner(reply([], headlines=["N1"]))
    run = make_run(session, TODAY, digest=PAPERS)
    http = httpx.Client(transport=httpx.MockTransport(handle))
    run_refresh(session, run, client=http, runner=runner, now=NOW)

    (found,) = [i for i in shown(runner.calls[0])["items"] if i["section"] == "Your topics"]
    assert (found["title"], found["source"]) == ("Agents get a memory", "Example Daily")
    (link,) = run.digest["news"]["sections"][0]["links"]
    assert link["site"] == "daily.example" and link["url"].startswith("https://news.google.com/")
    queries = [u.params["q"] for u in asked if u.host == "news.google.com"]
    assert f'"{TOPIC}" when:2d' in queries and len(queries) == len(DEFAULT_INTERESTS.topics)

    asked.clear()  # the next day looks for what this page asked for
    tomorrow = make_run(session, TODAY + timedelta(days=1), digest=PAPERS)
    run_refresh(session, tomorrow, client=http, runner=runner, now=NOW)
    queries = [u.params["q"] for u in asked if u.host == "news.google.com"]
    assert queries == ["agent memory when:2d"]


def test_a_search_that_fails_is_named_once():
    found, missing = newssearch.search(client(**{"news.google": None}), ["a", "b"], NOW)
    assert found == [] and missing == ["Google News"]


def test_what_an_item_may_be_used_for():
    items, _ = newsfeeds.collect(client(), NOW)
    uses = {i.title.split()[0]: i.uses[1:] for i in items}
    assert uses["Editor"] == ["talked_about"]  # a post, with 10 comments
    assert uses["What"] == ["talked_about"]  # not a post, with 541
    assert uses["Ansible"] == [] and uses["Publishing"] == ["worth_reading"]


# --- What holds ---------------------------------------------------------------------


def item(title, source="A", url=None, summary=""):
    return NewsItem(source, title, url or f"https://{source}.example/{len(title)}", NOW, summary)


def test_headlines_are_alike_by_their_page_or_by_words_that_say_something():
    down, breach = item("Ansible Galaxy is down"), item("Attacker breached Galaxy registry", "B")
    same = item("Something else entirely", "C", url=f"{down.url}/?utm_source=x")
    fillers = [item(f"OpenAI thing{n}", "D", url=f"https://d.example/{n}") for n in range(6)]
    likeness = Likeness([down, breach, same, *fillers])

    assert likeness.alike(down, breach) and likeness.alike(down, same)
    assert not likeness.alike(fillers[0], fillers[1])  # only a word half the day has
    assert likeness.together([fillers[0], down, breach]) == [down, breach]


def test_addresses_and_numbers():
    assert url_key("https://twitter.com/a/1/") == url_key("http://www.x.com/a/1?utm_medium=b")
    assert url_key("https://a.example/ml/x%40y/") == url_key("https://a.example/ml/x@y/")
    assert url_key("https://a.example/p?id=1") != url_key("https://a.example/p?id=2")
    assert unknown_numbers("Down 24 hours, 3 breaches", [item("Down over 24 hours")]) == ["3"]
    assert unknown_numbers("A 3D library of 5GB", []) == ["5"]


def test_a_page_two_sources_lead_to_is_listed_once_with_its_discussion():
    told = item("Galaxy breached", "Techmeme", url="https://lava.example/galaxy")
    discussed = replace(told, source="Hacker News", url=f"{told.url}/", discussion_url="https://hn")
    other = item("Galaxy is down", "InfoQ")
    assert one_a_page([told, discussed, other]) == [discussed, other]


# --- The page -----------------------------------------------------------------------


def test_a_page_of_news(session):
    talked = {"id": "N1", "text": "A post says there was a hidden test."}
    read = {"id": "N6", "text": "How to publish repositories as a site."}
    listed = ["N1", "N2", "N3"]  # the first two are already among the highlights
    body, runner = news(session, reply(talked=[talked], read=read, headlines=listed))

    page = DigestBody.model_validate(
        {"headline": "h", "intro": "i", "themes": [], "news": body}
    ).news
    assert page.stories[0].sources == ["Hacker News", "Techmeme"]
    assert [k.url for k in page.stories[0].links] == ["https://status.ansible.example", ARTICLE]
    assert page.talked_about[0].link.points == 2221 and page.worth_reading.link.title
    assert [k.title for s in page.sections for k in s.links] == [HITS[2]["title"]]
    assert len(runner.calls) == 1


def test_what_repeats_comes_first_and_then_the_best_of_the_rest(session):
    alone = {"headline": "A test was hidden", "text": "A maker says so.", "item_ids": ["N1"]}
    strangers = {"headline": "Bees and Galaxy", "text": "Both.", "item_ids": ["N2", "N3"]}
    body, _ = news(session, reply([alone | {"why": "It touches agents."}, strangers, GALAXY]))
    assert [s["headline"] for s in body["stories"]] == ["Galaxy is offline", "A test was hidden"]
    assert [s["why"] for s in body["stories"]] == [None, "It touches agents."]


def test_an_old_post_is_no_story_and_two_links_to_one_page_are_one_report(session):
    page = "https://kafka.example/a"
    linked = rss("Kafka is down", "").replace("https://a.example/1", page)
    stories = [
        {"headline": "Kafka is down", "text": "All of it.", "item_ids": ["N1", "N3"]},
        {"headline": "Git repos", "text": "They are static.", "item_ids": ["N5"]},
        {"headline": "Galaxy is offline", "text": "It was breached.", "item_ids": ["N2", "N4"]},
    ]
    body, runner = news(
        session,
        reply(stories),
        algolia={"hits": [hit(1, "Kafka is down", page), HITS[1]]},
        lobste=linked,
        simonwillison=ATOM.replace("2026-12-28", "2026-12-10"),
    )
    ages = {i["id"]: i["days_old"] for i in shown(runner.calls[0])["items"]}
    assert ages["N1"] == 0 and ages["N5"] == 18
    assert "older than 3 days" in runner.calls[1]["prompt"]
    assert [s["headline"] for s in body["stories"]] == ["Galaxy is offline", "Kafka is down"]


BAD = [
    {**GALAXY, "item_ids": ["N2", "N3"]},  # nothing in common
    {**GALAXY, "item_ids": ["N2", "N99"]},  # not an item
    {**GALAXY, "text": "It hit 9000 teams."},  # a number nobody gave
]


@pytest.mark.parametrize("bad", BAD)
def test_a_story_that_does_not_hold_is_sent_back_once_then_left_out(session, bad):
    read = {"id": "N6", "text": "How to publish."}
    body, runner = news(session, reply([bad], read=read))
    assert len(runner.calls) == 2 and "Galaxy is offline" in runner.calls[1]["prompt"]
    assert body["stories"] == [] and body["worth_reading"] is not None


def test_the_first_five_stories_that_hold_are_shown_in_the_order_given(session):
    names = ["Kafka", "Redis", "Postgres", "Docker", "Consul", "Vault"]
    hits = [hit(n, f"{name} outage", points=n) for n, name in enumerate(names)]
    ids = {n: [f"N{i}", f"N{i + 11}"] for i, n in enumerate(names, 1)}
    told = [{"headline": n, "text": "It is down.", "item_ids": ids[n]} for n in names]
    posts = [
        {"url": f"https://m.example/{n}", "content": f"{n} is down", "created_at": NOW.isoformat()}
        for n in names
    ]
    hits += [hit(n, f"Other {n}", f"https://a.example/{n}") for n in range(10, 15)]
    listed = [f"N{n}" for n in range(1, 12)]  # more than one source may have
    body, _ = news(
        session,
        reply(told, headlines=listed),
        algolia={"hits": hits},
        fosstodon=posts,
        techmeme=EMPTY,
    )
    assert [s["headline"] for s in body["stories"]] == names[:5]
    (rest,) = body["sections"]  # the sixth leads the headlines
    assert [k["title"] for k in rest["links"]] == [
        "Vault outage",
        "Other 10",
        "Other 11",
        "Other 12",
    ]


def test_an_item_is_shown_once_and_only_where_it_may_go(session):
    post = {"id": "N1", "text": "A post."}
    bees = {"id": "N3", "text": "Bees."}
    body, _ = news(session, reply(talked=[post, post], read=bees))
    assert len(body["talked_about"]) == 1 and body["worth_reading"] is None


def on_the_day(session, body, days=1):
    digest = {"headline": "h", "intro": "i", "themes": [], "news": body}
    return make_run(session, TODAY - timedelta(days=days), digest=digest)


@pytest.mark.parametrize("days", [1, 20])
def test_what_an_earlier_day_showed_never_comes_back(session, days):
    talked, read = {"id": "N1", "text": "A post."}, {"id": "N6", "text": "How to publish."}
    body, _ = news(session, reply(talked=[talked], read=read, headlines=["N3"]))
    on_the_day(session, body, days)
    moved = hit(9, "Bees need six (6) nutrients", "https://mirror.example/bees")  # the same article
    runner = FakeRunner(reply([]))
    run = make_run(session, TODAY, sequence=1)
    find = client(algolia={"hits": [*HITS, moved]})
    write_news(session, run.id, TODAY, DEFAULT_INTERESTS, client=find, runner=runner, now=NOW)

    given = shown(runner.calls[0])
    assert [i["title"] for i in given["items"]] == ["What are you building?"]
    if days == 1:
        assert (
            given["told"][0] == "Galaxy is offline" and "Bees need six nutrients" in given["told"]
        )
    else:
        assert given["told"] == []


def test_headlines_are_listed_by_section(session):
    body, _ = news(session, reply([], headlines=["N6", "N2", "N1", "N5"]))
    names = {s["name"]: [k["source"] for k in s["links"]] for s in body["sections"]}
    assert names == {
        "Discussions": ["Hacker News", "Hacker News"],
        "Tech news": ["Techmeme"],
        "Programming": ["Simon Willison"],
    }


def test_every_source_gets_its_best_headline_before_any_gets_a_second(session):
    posts = [{"url": "https://m.example/1", "content": "A post", "created_at": NOW.isoformat()}]
    body, _ = news(session, reply([], headlines=["N1", "N2", "N5"]), fosstodon=posts)
    assert [k["source"] for k in body["sections"][0]["links"]] == [
        "Hacker News",
        "Mastodon",
        "Hacker News",
    ]


def test_no_section_or_source_takes_more_than_its_share(session):
    hits = [hit(n, f"Headline {n}", f"https://a.example/{n}") for n in range(8)]
    ids = [f"N{n}" for n in range(1, 9)]
    body, _ = news(session, reply([], headlines=ids), algolia={"hits": hits})
    assert [len(s["links"]) for s in body["sections"]] == [4]


def test_a_day_with_nothing_has_no_page_and_asks_no_model(session):
    body, runner = news(session, reply(), algolia=None, techmeme=None, simonwillison=None)
    assert body is None and runner.calls == []


def limit(_prompt):
    raise UsageLimitError("usage limit reached")


@pytest.mark.parametrize("answer", [limit, "sorry"])
def test_news_never_costs_the_papers_their_digest(session, answer):
    run = make_run(session, TODAY, stage=DiscoveryStage.WRITE)
    add_picks(session, run)
    write(
        session, run, FakeRunner(GOOD), FakeRunner(digest(["P1"])), relay(), news=FakeRunner(answer)
    )
    session.refresh(run)
    assert run.stage is DiscoveryStage.DONE
    assert run.digest["headline"] and run.digest["news"] is None


# --- The news alone -----------------------------------------------------------------

PAPERS = {"headline": "h", "intro": "i", "themes": [], "news": None}


def test_the_news_alone_leaves_the_papers_as_they_are(session):
    run = make_run(session, TODAY, digest=PAPERS)
    result, _ = run_refresh(session, run, client=client(), runner=FakeRunner(reply()), now=NOW)
    session.refresh(run)
    assert result["stories"] == 1 and run.stage is DiscoveryStage.DONE
    assert run.digest["news"]["stories"][0]["headline"] == "Galaxy is offline"
    assert {**run.digest, "news": None} == PAPERS


def test_what_a_later_page_of_the_day_replaced_does_not_come_back_tomorrow(session):
    run = make_run(session, TODAY, digest=PAPERS)
    for answer in (reply(), reply([], headlines=["N3"]), reply([], headlines=["N4"])):
        run_refresh(session, run, client=client(), runner=FakeRunner(answer), now=NOW)
    tomorrow = make_run(session, TODAY + timedelta(days=1), digest=PAPERS)
    runner = FakeRunner(reply([], headlines=["N1"]))
    run_refresh(session, tomorrow, client=client(), runner=runner, now=NOW)
    titles = [i["title"] for i in shown(runner.calls[0])["items"]]
    assert titles == ["Editor maker confirms a hidden test", "Publishing Git repos"]


@pytest.mark.parametrize(
    "nothing", [{"algolia": None, "techmeme": None, "simonwillison": None}, {}]
)
def test_news_that_cannot_be_written_keeps_the_old(session, nothing):
    old = PAPERS | {"news": {"stories": []}}
    run = make_run(session, TODAY, digest=old)
    with pytest.raises(PermanentJobError):
        run_refresh(session, run, client=client(**nothing), runner=FakeRunner("no", "no"), now=NOW)
    session.refresh(run)
    assert run.digest == old


def test_only_todays_written_digest_can_ask_for_news(session):
    run = make_run(session, local_today(), digest=PAPERS)
    job = ask(session, run)
    assert job.kind == JobKind.REFRESH_NEWS and ask(session, run).id == job.id
    assert request_of(session, job).id == run.id
    old = make_run(session, local_today() - timedelta(days=1), digest=PAPERS)
    unwritten = make_run(session, local_today(), sequence=1, stage=DiscoveryStage.WRITE)
    for other in (old, unwritten):
        with pytest.raises(InvalidInputError):
            ask(session, other)


def test_the_button_queues_a_job_that_writes_the_news(session, request, monkeypatch):
    run = make_run(session, local_today(), digest=PAPERS)
    api = request.getfixturevalue("client")
    response = api.post(f"/api/v1/discovery/runs/{run.id}/news", headers=AUTH)
    assert response.status_code == 202 and response.json()["kind"] == "refresh_news"

    fresh = httpx.Client(transport=httpx.MockTransport(relay()))
    monkeypatch.setattr(handlers, "http_client", lambda: fresh)
    written = reply([], headlines=["N1"])
    monkeypatch.setattr(handlers, "default_runner", lambda: FakeRunner(written))
    job = session.get(Job, uuid.UUID(response.json()["id"]))
    get_handler(JobKind.REFRESH_NEWS)(JobContext(session=session, job=job))
    session.refresh(run)
    assert run.digest["news"]["sections"][0]["links"][0]["title"] == "A headline of today"


def relay():
    """The feeds as they are at this moment, since the write stage reads the clock itself."""
    fresh = hit(9, "A headline of today", "https://a.example/today")
    fresh["created_at_i"] = int(datetime.now(UTC).timestamp())
    return feeds(algolia={"hits": [fresh]})
