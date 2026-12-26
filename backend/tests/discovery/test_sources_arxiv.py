"""arXiv: the announcement feed, the API for missed days, and its 3-second rule.

`arxiv_rss.xml` and `arxiv_api.xml` are recorded answers with shortened abstracts."""

from datetime import date
from pathlib import Path

import httpx
import pytest

from app.discovery.infrastructure.arxiv import Arxiv
from app.discovery.infrastructure.http import SourceError
from app.discovery.infrastructure.tex import author_names

FIXTURES = Path(__file__).parent / "fixtures"
RSS = (FIXTURES / "arxiv_rss.xml").read_bytes()
API = (FIXTURES / "arxiv_api.xml").read_bytes()


class FakeArxiv:
    """Answers in turn (the last one repeats); time moves only when someone sleeps."""

    def __init__(self, *answers: bytes | int) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []
        self.sent_at: list[float] = []
        self.now = 100.0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        self.sent_at.append(self.now)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, int):
            return httpx.Response(answer)
        return httpx.Response(200, content=answer)

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def api(self) -> Arxiv:
        client = httpx.Client(transport=httpx.MockTransport(self))
        return Arxiv(client, sleep=self.sleep, clock=lambda: self.now)


def atom(ids: list[str], total: int) -> bytes:
    entries = "".join(
        f"<entry><id>http://arxiv.org/abs/{i}v1</id><title>Paper {i}</title>"
        "<published>2026-12-21T10:00:00Z</published></entry>"
        for i in ids
    )
    return (
        '<feed xmlns="http://www.w3.org/2005/Atom" '
        'xmlns:o="http://a9.com/-/spec/opensearch/1.1/">'
        f"<o:totalResults>{total}</o:totalResults>{entries}</feed>"
    ).encode()


def test_the_feed_keeps_new_papers_and_cross_lists_only():
    fake = FakeArxiv(RSS)
    feed = fake.api().announced(["cs.AI", "cs.CL"])

    assert fake.requests[0].url == "https://rss.arxiv.org/rss/cs.AI+cs.CL"
    assert feed.day == date(2026, 12, 23)
    assert [p.arxiv_id for p in feed.papers] == [
        "2612.35591",
        "2612.35855",
        "2606.14315",
        "2612.35721",
        "2612.37618",
    ]
    first = feed.papers[0]
    assert first.abstract.startswith("The automation of course of action development")
    assert first.published_on == date(2026, 12, 23)
    assert first.pdf_url == "https://arxiv.org/pdf/2612.35591"
    assert feed.papers[1].categories == ("cs.AI", "cs.LG")
    assert feed.papers[4].doi == "10.18653/2026.findings-emnlp.554"


def test_a_cross_listed_old_paper_is_dated_by_its_id():
    old = FakeArxiv(RSS).api().announced(["cs.AI"]).papers[2]
    assert (old.arxiv_id, old.published_on) == ("2606.14315", date(2026, 6, 30))


@pytest.mark.parametrize(
    ("creators", "names"),
    [
        (r"Milan Pape\v{z}, V\'it\v{e}zslav \v{S}imek", ("Milan Papež", "Vítězslav Šimek")),
        (r"Stanis{\l}aw Szufa, J\"urgen B{\"o}hm", ("Stanisław Szufa", "Jürgen Böhm")),
        (r"\c{C}a\u{g}r{\i} Ye\c{s}il, Hongxia Yang{\dag}", ("Çağri Yeşil", "Hongxia Yang")),
        ("Mayank Saxena (Lab (A), City), Yan Wang", ("Mayank Saxena", "Yan Wang")),
    ],
)
def test_author_names_are_plain(creators, names):
    assert author_names(creators) == names


def test_a_weekend_feed_is_empty():
    empty = RSS[: RSS.index(b"<item>")] + b"</channel></rss>"
    feed = FakeArxiv(empty).api().announced(["cs.AI"])
    assert (feed.day, feed.papers) == (None, [])


def test_a_refused_category_is_an_error_not_an_empty_day():
    body = (
        b"<rss><channel><title>Feed error for query: x</title>"
        b"<description>Bad subject class 'ZZ'. Valid subject classes are: cs.AI.</description>"
        b"</channel></rss>"
    )
    with pytest.raises(SourceError, match=r"Bad subject class 'ZZ'\.$"):
        FakeArxiv(body).api().announced(["cs.ZZ"])


def test_the_api_asks_for_a_window_of_submission_days():
    fake = FakeArxiv(API)
    window = fake.api().submitted(["cs.AI", "cs.CL"], date(2026, 12, 21), date(2026, 12, 22))

    assert fake.requests[0].url.params["search_query"] == (
        "(cat:cs.AI OR cat:cs.CL) AND submittedDate:[202612210000 TO 202612222359]"
    )
    assert len(window.papers) == 3 and not window.truncated
    first = window.papers[0]
    assert (first.arxiv_id, first.published_on) == ("2612.37735", date(2026, 12, 22))
    assert first.authors == ("Adnan Faisal", "Shiti Chowdhury", "Ajwad Abrar")
    assert first.categories == ("cs.CV", "cs.AI", "cs.CY")
    assert first.abstract.startswith("Text-to-image (T2I)")


def test_pages_are_read_to_the_end_three_seconds_apart():
    fake = FakeArxiv(
        atom(["2612.00001", "2612.00002"], 3),
        atom(["2612.00003"], 3),
    )
    window = fake.api().submitted(["cs.AI"], date(2026, 12, 21), date(2026, 12, 21))

    assert [p.arxiv_id for p in window.papers] == ["2612.00001", "2612.00002", "2612.00003"]
    assert [r.url.params["start"] for r in fake.requests] == ["0", "2"]
    assert fake.sent_at == [100.0, 103.0]


def test_a_window_over_the_limit_says_it_was_cut():
    fake = FakeArxiv(atom(["2612.00001", "2612.00002"], 9))
    window = fake.api().submitted(["cs.AI"], date(2026, 12, 21), date(2026, 12, 21), limit=2)
    assert len(window.papers) == 2 and window.truncated and len(fake.requests) == 1


def test_an_empty_page_before_the_end_is_an_error():
    fake = FakeArxiv(atom(["2612.00001"], 3), atom([], 3))
    with pytest.raises(SourceError, match="incomplete"):
        fake.api().submitted(["cs.AI"], date(2026, 12, 21), date(2026, 12, 21))


def test_a_passing_failure_is_tried_once_more_after_the_pause():
    fake = FakeArxiv(503, RSS)
    assert fake.api().announced(["cs.AI"]).papers
    assert fake.sent_at == [100.0, 103.0]

    down = FakeArxiv(503)
    with pytest.raises(SourceError, match="arXiv answered 503"):
        down.api().announced(["cs.AI"])
    assert len(down.requests) == 2


def test_a_refused_request_is_not_repeated():
    fake = FakeArxiv(400)
    with pytest.raises(SourceError):
        fake.api().announced(["cs.AI"])
    assert len(fake.requests) == 1


def test_xml_entities_are_not_resolved(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("top secret")
    body = RSS.replace(
        b"<rss ", f'<!DOCTYPE rss [<!ENTITY x SYSTEM "{secret.as_uri()}">]><rss '.encode(), 1
    ).replace(b"Artificial Intelligence in Wargaming", b"Leak &x; here", 1)
    assert b"&x;" in body
    papers = FakeArxiv(body).api().announced(["cs.AI"]).papers
    assert papers and not any("top secret" in p.title for p in papers)


def test_something_that_is_not_xml_is_a_plain_error():
    with pytest.raises(SourceError, match="not XML"):
        FakeArxiv(b"<html><p>Down for maintenance").api().announced(["cs.AI"])
