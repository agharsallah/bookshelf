"""Hugging Face and OpenAlex answers as `FoundPaper`s, from recorded, shortened answers."""

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from app.discovery.domain.paper import Signals
from app.discovery.infrastructure import huggingface, openalex
from app.discovery.infrastructure.http import SourceError, web_url
from app.papers.infrastructure.openalex import OpenAlex

FIXTURES = Path(__file__).parent / "fixtures"
DAILY = json.loads((FIXTURES / "huggingface_daily.json").read_text())
CITED = json.loads((FIXTURES / "openalex_cited.json").read_text())
DAY = date(2026, 12, 21)


def client(answer, requests: list[httpx.Request] | None = None) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        result = answer(request) if callable(answer) else answer
        return result if isinstance(result, httpx.Response) else httpx.Response(200, json=result)

    return httpx.Client(transport=httpx.MockTransport(handle))


def entry(**paper):
    return {**DAILY[0], "paper": {**DAILY[0]["paper"], **paper}}


# --- Hugging Face -------------------------------------------------------------------


def test_a_day_of_voted_papers():
    requests: list[httpx.Request] = []
    first, _ = huggingface.daily(client(DAILY, requests), DAY)

    assert [r.url.params["date"] for r in requests] == ["2026-12-21"]
    assert (first.arxiv_id, first.published_on) == ("2612.12272", date(2026, 12, 8))
    assert first.authors[0] == "Bingyang Wang"
    assert first.code_url == "https://github.com/Irisicy4/DemystifyingTWI"
    assert first.project_url == "https://irisicy4.github.io/DemystifyingTWI/"
    assert first.signals == Signals(upvotes=154, stars=3)


def test_a_full_page_is_followed_by_the_next():
    def answer(request):
        page = int(request.url.params["p"])
        size = {0: huggingface.PAGE_SIZE, 1: 1}[page]
        return [entry(id=f"2612.{page}{n:04d}") for n in range(size)]

    papers = huggingface.daily(client(answer), DAY)
    assert len({p.arxiv_id for p in papers}) == huggingface.PAGE_SIZE + 1


def test_trending_asks_for_its_sort():
    requests: list[httpx.Request] = []
    assert len(huggingface.trending(client(DAILY, requests))) == 2
    assert requests[0].url.params["sort"] == "trending"


def test_unusable_entries_and_links_are_dropped():
    answer = [
        entry(githubRepo="javascript:alert(1)", projectPage="file:///etc/passwd", upvotes=-1),
        entry(id="not-an-arxiv-id"),
        entry(publishedAt=None),
        entry(title="  "),
        {"paper": None},
        "nonsense",
    ]
    (paper,) = huggingface.daily(client(answer), DAY)
    assert (paper.code_url, paper.project_url) == (None, None)
    assert paper.signals == Signals()


@pytest.mark.parametrize("answer", [{"error": "x"}, httpx.Response(200, text="<html>")])
def test_an_unexpected_answer_is_a_plain_error(answer):
    with pytest.raises(SourceError, match="Hugging Face sent something"):
        huggingface.daily(client(answer), DAY)


def test_network_failures_are_plain_errors():
    def timeout(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(SourceError, match=r"^Hugging Face timed out\.$"):
        huggingface.daily(client(timeout), DAY)


@pytest.mark.parametrize(
    "url",
    ["ftp://x.org/a", "//x.org", "https://", "https://x.org/a b", "http://[bad", 7, None,
     "https://x.org/" + "a" * 2048],
)  # fmt: skip
def test_only_web_urls_pass(url):
    assert web_url(url) is None
    assert web_url("https://x.org/a?b=1") == "https://x.org/a?b=1"


# --- OpenAlex -----------------------------------------------------------------------


def cited(answer=CITED, requests=None, topic="LLM agents"):
    api = OpenAlex(client(answer, requests), sleep=lambda _: None)
    return openalex.search(api, openalex.Search(topic, date(2026, 6, 23), date(2026, 12, 23)))


def test_the_search_is_one_call_for_the_period_most_cited_first():
    requests: list[httpx.Request] = []
    cited(requests=requests)

    (request,) = requests
    params = request.url.params
    clauses = params["filter"].split(",")
    assert "from_publication_date:2026-06-23" in clauses
    assert "to_publication_date:2026-12-23" in clauses
    assert 'title_and_abstract.search:"LLM agents"' in clauses
    assert "primary_topic.field.id:17" in clauses  # computer science only
    assert params["sort"] == "cited_by_count:desc"
    assert "citation_normalized_percentile" in params["select"].split(",")


def test_a_published_preprint_is_peer_reviewed_and_as_old_as_its_arxiv_id():
    paper = cited()[0]
    assert paper.arxiv_id == "2510.00615"
    assert paper.published_on == date(2025, 10, 1)  # the venue says 2026-09-29
    assert (paper.peer_reviewed, paper.venue) == (
        True,
        "International Conference on Machine Learning",
    )
    assert paper.topic == "LLM agents"
    assert paper.signals.citations == 273
    assert paper.signals.citation_percentile == pytest.approx(0.99945592)
    assert paper.pdf_url == "https://arxiv.org/pdf/2510.00615"


def test_a_preprint_has_no_venue_and_may_have_no_percentile():
    paper = cited()[1]
    assert (paper.peer_reviewed, paper.venue) == (False, None)
    assert paper.signals == Signals(citations=30)
    assert paper.published_on == date(2026, 6, 25)


def test_the_review_type_is_a_survey():
    neutral = {**CITED["results"][2], "display_name": "Retrieval in medicine today"}
    (paper,) = cited({"results": [neutral]})
    assert paper.is_survey and paper.peer_reviewed


@pytest.mark.parametrize(
    ("topic", "query"),
    [
        ("LLM agents", '"LLM agents"'),
        ('RAG, "search": a|b', "RAG search a b"),
        ("efficient long context inference", "efficient long context inference"),
    ],
)
def test_topics_become_safe_queries(topic, query):
    assert openalex.search_text(topic) == query
