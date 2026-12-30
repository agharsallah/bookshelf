"""`run_collect`: what is asked, what is remembered for the next run, and failing sources."""

import json
from datetime import date, datetime, timedelta
from itertools import pairwise

import httpx
import pytest
from sqlmodel import select

from app.discovery.application import collect, runs
from app.discovery.domain.interests import DEFAULT_INTERESTS, Topic
from app.discovery.domain.vocabulary import DiscoveryStage, DiscoveryTrigger
from app.jobs.vocabulary import JobKind
from app.models import DiscoveryPaper, Job
from app.shared.errors import UpstreamError
from tests.conftest import idle_transactions
from tests.discovery.factories import make_paper, make_run

WEDNESDAY = date(2026, 12, 23)
THURSDAY, FRIDAY = date(2026, 12, 24), date(2026, 12, 25)
TOPICS = len(DEFAULT_INTERESTS.topics)
BANDS = 5


def rss(day: date | None, *ids: str) -> str:
    items = "".join(
        f"<item><title>arXiv paper {i}</title><link>https://arxiv.org/abs/{i}</link>"
        f"<description>arXiv:{i}v1 Announce Type: new \nAbstract: About {i}.</description></item>"
        for i in ids
    )
    stamp = datetime.combine(day or WEDNESDAY, datetime.min.time())
    pub = f"<pubDate>{stamp:%a, %d %b %Y} 00:00:00 -0500</pubDate>"
    return f"<rss><channel><title>updates</title>{pub}{items}</channel></rss>"


def atom(*ids: str) -> str:
    entries = "".join(
        f"<entry><id>http://arxiv.org/abs/{i}v1</id><title>Missed paper {i}</title>"
        "<published>2026-12-21T10:00:00Z</published></entry>"
        for i in ids
    )
    return (
        '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:o="http://a9.com/-/spec/opensearch/1.1/">'
        f"<o:totalResults>{len(ids)}</o:totalResults>{entries}</feed>"
    )


class Web:
    """The four services. An `int` answer is a status; requests are recorded per service."""

    def __init__(self) -> None:
        self.rss: str | int = rss(WEDNESDAY, "2612.00001", "2612.00002")
        self.api: str | int = atom("2612.00003")
        self.hf: list | int = [
            {
                "paper": {
                    "id": "2612.00001",
                    "title": "arXiv paper 2612.00001",
                    "publishedAt": "2026-12-22T00:00:00.000Z",
                    "upvotes": 7,
                }
            }
        ]
        self.hf_statuses: dict[str, int] = {}  # by date
        self.openalex: list | int = [
            {
                "id": "https://openalex.org/W1",
                "display_name": "A proven paper",
                "publication_date": "2026-09-01",
                "cited_by_count": 40,
            }
        ]
        self.asked: dict[str, list[httpx.Request]] = {
            "rss": [], "api": [], "hf": [], "openalex": []
        }  # fmt: skip
        self.idle: set[int] = set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.idle.add(idle_transactions()) if not self.idle else None
        name = {
            "rss.arxiv.org": "rss",
            "export.arxiv.org": "api",
            "huggingface.co": "hf",
            "api.openalex.org": "openalex",
        }[request.url.host]
        self.asked[name].append(request)
        answer = getattr(self, name)
        if name == "hf":
            answer = self.hf_statuses.get(request.url.params.get("date"), answer)
        if isinstance(answer, int):
            return httpx.Response(answer, headers={"Retry-After": "3600"})
        body = {"results": answer} if name == "openalex" else answer
        return httpx.Response(200, text=body if isinstance(body, str) else json.dumps(body))

    def down(self) -> None:
        self.rss = self.api = self.hf = self.openalex = 503

    def forget(self) -> None:
        for requests in self.asked.values():
            requests.clear()

    def dates(self) -> list[str]:
        return [r.url.params["date"] for r in self.asked["hf"] if "date" in r.url.params]


@pytest.fixture
def web() -> Web:
    return Web()


def go(session, web, day=WEDNESDAY, interests=DEFAULT_INTERESTS):
    """One collect for a new run of `day`; the run ends at once, so the next can start."""
    run, _ = runs.start_run(session, DiscoveryTrigger.MANUAL, today=day)
    run.interests = interests.model_dump(mode="json")
    session.add(run)
    session.commit()
    with httpx.Client(transport=httpx.MockTransport(web)) as client:
        result = collect.run_collect(session, run, client, sleep=lambda _: None)
    stage = run.stage
    runs.advance(session, run, DiscoveryStage.DONE)
    assert stage is DiscoveryStage.RANK
    return run, result


def test_the_first_run_fills_the_pool_and_queues_the_ranking(session, web):
    run, result = go(session, web)

    assert (result["found"], result["new"]) == (3, 3)
    assert (run.counts["found"], run.counts["new"]) == (3, 3)
    assert run.source_errors == {}
    assert session.exec(select(Job).where(Job.kind == JobKind.DISCOVERY_RANK)).one()
    assert len(web.dates()) == 30 and min(web.dates()) == "2026-11-24"
    assert [r.url.params["sort"] for r in web.asked["hf"] if "sort" in r.url.params] == ["trending"]
    assert web.asked["api"] == []  # Hugging Face fills the past
    assert len(web.asked["openalex"]) == TOPICS * BANDS
    merged = session.exec(
        select(DiscoveryPaper).where(DiscoveryPaper.arxiv_id == "2612.00001")
    ).one()
    assert merged.sources == ["arxiv", "huggingface"]


def test_no_transaction_is_open_during_the_requests(session, web):
    go(session, web)
    assert web.idle == {0}


def test_the_next_day_asks_only_for_what_is_new(session, web):
    go(session, web)
    web.forget()
    web.rss = rss(THURSDAY, "2612.00009")

    _, result = go(session, web, THURSDAY)

    assert result["new"] == 1
    assert len(web.asked["rss"]) == 1 and web.asked["api"] == []
    assert web.dates() == ["2026-12-24", "2026-12-23", "2026-12-22"]
    assert web.asked["openalex"] == []


def test_missed_days_come_from_the_api(session, web):
    go(session, web)
    web.forget()
    monday = date(2026, 12, 28)
    web.rss = rss(monday, "2612.00009")

    run, _ = go(session, web, monday)

    (request,) = web.asked["api"]  # Thursday's and Friday's announcements
    assert "[202612220000 TO 202612242359]" in request.url.params["search_query"]
    assert run.counts["collected"]["arxiv_through"] == "2026-12-28"
    assert web.dates()[-1] == "2026-12-23"
    assert session.exec(select(DiscoveryPaper).where(DiscoveryPaper.arxiv_id == "2612.00003")).one()


def test_an_empty_weekend_feed_leaves_only_fridays_papers_to_catch_up(session, web):
    web.rss = rss(THURSDAY, "2612.00001")
    go(session, web, FRIDAY)  # the feed was still Thursday's
    web.rss = rss(None)
    web.forget()

    go(session, web, date(2026, 12, 26))
    assert len(web.asked["api"]) == 1
    go(session, web, date(2026, 12, 27))
    assert len(web.asked["api"]) == 1  # Friday is read; Saturday announces nothing


def test_a_failed_catch_up_is_tried_again_by_the_next_run(session, web):
    go(session, web)
    web.rss, web.api = rss(FRIDAY, "2612.00009"), 503
    run, _ = go(session, web, FRIDAY)
    assert run.source_errors == {"arxiv": "arXiv answered 503."}
    assert session.exec(select(DiscoveryPaper).where(DiscoveryPaper.arxiv_id == "2612.00009")).one()
    web.forget()
    web.api = atom("2612.00003")

    run, _ = go(session, web, FRIDAY)

    assert len(web.asked["api"]) == 1
    assert run.counts["collected"]["arxiv_through"] == "2026-12-25"


def test_the_catch_up_looks_back_two_weeks_at_most():
    missed = collect.missed_days(date(2026, 10, 1), WEDNESDAY)
    assert missed[0] == WEDNESDAY - timedelta(days=14) and missed[-1] == date(2026, 12, 22)
    assert all(day.weekday() < 5 for day in missed)


def test_one_failing_source_is_noted_and_the_run_goes_on(session, web):
    web.hf = 500
    run, result = go(session, web)
    assert run.source_errors == {"huggingface": "Hugging Face answered 500."}
    assert result["new"] == 3
    web.forget()
    web.hf = []

    run, _ = go(session, web, THURSDAY)
    assert run.source_errors == {}
    assert len(web.dates()) == 30  # the backfill is still owed


def test_an_unforeseen_answer_does_not_stop_the_other_sources(session, web):
    web.openalex = [{"id": "nonsense", "display_name": "x"}]
    run, result = go(session, web)
    assert run.source_errors == {"openalex": "OpenAlex sent something unexpected."}
    assert result["found"] == 2


def test_today_may_not_have_begun_for_hugging_face(session, web):
    web.hf_statuses = {"2026-12-23": 400}
    run, _ = go(session, web)
    assert run.source_errors == {} and len(web.dates()) == 30


def test_nothing_at_all_fails_the_job_and_a_retry_completes_it(session, web):
    web.down()
    run, _ = runs.start_run(session, DiscoveryTrigger.MANUAL, today=WEDNESDAY)
    client = httpx.Client(transport=httpx.MockTransport(web))
    with pytest.raises(UpstreamError, match="No paper source answered"):
        collect.run_collect(session, run, client, sleep=lambda _: None)
    session.rollback()
    session.refresh(run)
    assert run.stage is DiscoveryStage.COLLECT
    assert set(run.source_errors) == {"arxiv", "huggingface", "openalex"}

    healthy = httpx.Client(transport=httpx.MockTransport(Web()))
    collect.run_collect(session, run, healthy, sleep=lambda _: None)
    session.refresh(run)
    assert run.stage is DiscoveryStage.RANK and run.source_errors == {}


def test_with_papers_stored_a_day_without_sources_still_ranks(session, web):
    make_paper(session)
    web.down()
    run, result = go(session, web)
    assert (result["found"], result["new"]) == (0, 0)
    assert set(run.source_errors) == {"arxiv", "huggingface", "openalex"}


# --- OpenAlex searches --------------------------------------------------------------


def test_the_periods_are_bands_that_cover_two_years_without_overlap():
    interests = DEFAULT_INTERESTS.model_copy(update={"topics": (Topic(name="LLM agents"),)})
    due = [d.search for d in collect.due_searches(interests, {}, WEDNESDAY)]
    assert (due[0].end, due[-1].start) == (WEDNESDAY, date(2024, 12, 23))
    for nearer, farther in pairwise(due):
        assert farther.end == nearer.start - timedelta(days=1)


def test_a_search_is_repeated_after_a_week_and_a_new_topic_at_once(session, web):
    go(session, web)
    web.forget()
    more = DEFAULT_INTERESTS.model_copy(
        update={"topics": (*DEFAULT_INTERESTS.topics, Topic(name="AI safety"))}
    )
    go(session, web, WEDNESDAY + timedelta(days=6), more)
    assert len(web.asked["openalex"]) == BANDS
    assert all('"AI safety"' in r.url.params["filter"] for r in web.asked["openalex"])
    web.forget()

    go(session, web, WEDNESDAY + timedelta(days=7), more)
    assert len(web.asked["openalex"]) == TOPICS * BANDS


def test_a_spent_budget_stops_the_searches_and_keeps_those_made(session, web):
    make_run(session, WEDNESDAY - timedelta(days=1), counts={"collected": {"searches": {}}})
    limited = Web()

    def answer(request):
        if len(limited.asked["openalex"]) >= 3:
            limited.openalex = 429
        return limited(request)

    run, _ = go(session, answer)

    assert len(limited.asked["openalex"]) == 4
    assert run.source_errors["openalex"].startswith("OpenAlex is rate limiting")
    assert len(run.counts["collected"]["searches"]) == 3
    go(session, web, THURSDAY)
    assert len(web.asked["openalex"]) == TOPICS * BANDS - 3


def test_a_run_makes_a_limited_number_of_searches():
    topics = tuple(Topic(name=f"topic {n}") for n in range(12))
    interests = DEFAULT_INTERESTS.model_copy(update={"topics": topics})
    first = collect.due_searches(interests, {}, WEDNESDAY)
    rest = collect.due_searches(interests, {d.key: WEDNESDAY for d in first}, THURSDAY)
    assert len(first) == collect.MAX_SEARCHES
    assert len(rest) == 12 * BANDS - collect.MAX_SEARCHES
