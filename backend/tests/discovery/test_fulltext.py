"""A paper's text for its overview: download, references cut, long papers condensed, and
None for whatever goes wrong."""

import httpx
import pymupdf
import pytest

from app.discovery.domain.full_text import GAP, condense, without_references
from app.discovery.domain.quotes import QuoteChecker
from app.discovery.infrastructure import fulltext
from app.discovery.infrastructure.fulltext import FullTextReader

BODY = "Agents forget what they read. " * 60
REFERENCES = "\n".join(f"[{n}] A. Author. A title. 20{n}." for n in range(10, 20))


def pdf(*pages: str) -> bytes:
    with pymupdf.open() as doc:
        for text in pages:
            doc.new_page().insert_textbox(pymupdf.Rect(40, 40, 560, 800), text, fontsize=8)
        return doc.tobytes()


def reader(respond, **kwargs) -> tuple[FullTextReader, list[str]]:
    asked: list[str] = []

    def handle(request):
        asked.append(str(request.url))
        return respond(request)

    client = httpx.Client(transport=httpx.MockTransport(handle))
    return FullTextReader(client, **({"sleep": lambda _: None} | kwargs)), asked


def test_the_text_comes_from_arxiv_without_the_references():
    content = pdf(BODY, f"5 Conclusion\nMemory helps.\nReferences\n{REFERENCES}")
    read, asked = reader(lambda _: httpx.Response(200, content=content))

    text = read.read(arxiv_id="2612.00001", pdf_url="https://example.org/a.pdf")

    assert asked == ["https://arxiv.org/pdf/2612.00001"]
    assert text.startswith("Agents forget") and text.endswith("Memory helps.")


def test_another_source_is_tried_when_arxiv_fails():
    def respond(request):
        if request.url.host == "arxiv.org":
            return httpx.Response(503)
        return httpx.Response(200, content=pdf(BODY))

    read, asked = reader(respond)
    assert read.read(arxiv_id="2612.00001", pdf_url="https://example.org/a.pdf")
    assert asked[-1] == "https://example.org/a.pdf"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404),
        httpx.Response(200, html="<p>Sign in</p>"),
        httpx.Response(200, content=b"%PDF-1.7 broken"),
        httpx.Response(200, content=pdf("Only a cover page.")),
        httpx.Response(200, content=b"%PDF-", headers={"content-length": str(10**9)}),
    ],
    ids=["missing", "html", "broken", "no text", "too large"],
)
def test_no_readable_pdf_gives_none(response):
    read, _ = reader(lambda _: response)
    assert read.read(arxiv_id=None, pdf_url="https://example.org/a.pdf") is None


def test_a_network_error_or_a_bad_id_gives_none():
    def broken(request):
        raise httpx.ConnectError("no route", request=request)

    assert reader(broken)[0].read(arxiv_id="2612.00001", pdf_url=None) is None
    assert reader(broken)[0].read(arxiv_id="not an id", pdf_url=None) is None


def test_requests_to_arxiv_are_three_seconds_apart_and_others_do_not_wait():
    now = [100.0]
    slept: list[float] = []

    def sleep(seconds):
        slept.append(seconds)
        now[0] += seconds

    read, _ = reader(lambda _: httpx.Response(404), sleep=sleep, clock=lambda: now[0])
    read.read(arxiv_id="2612.00001", pdf_url="https://example.org/a.pdf")
    now[0] += 1
    read.read(arxiv_id="2612.00002", pdf_url=None)
    now[0] += 60
    read.read(arxiv_id="2612.00003", pdf_url=None)

    assert slept == [2.0]


def test_only_the_first_pages_are_read(monkeypatch):
    monkeypatch.setattr(fulltext, "MAX_PAGES", 1)
    assert "Second" not in fulltext.pdf_text(pdf("First", "Second"))


def test_a_table_of_contents_does_not_cut_the_paper():
    text = f"Contents\nReferences\nSince 2019, 2020 and 2021\n{BODY}\n7 R EFERENCES\n{REFERENCES}"
    cut = without_references(text)
    assert cut.endswith(BODY.rstrip()) and "[10]" not in cut


def test_a_long_paper_keeps_its_beginning_results_and_conclusion():
    filler = "word " * 400
    text = (
        f"START {filler}{filler}\nMIDDLE\n{filler}\n4 Results\nRESULT 42 {filler}{filler}\n"
        f"6 Limitations\nLIMIT one\n7 Conclusion\nEND"
    )
    short = condense(text, limit=3000)

    assert len(short) <= 3000 + 2 * len(GAP)
    positions = [short.find(word) for word in ("START", "RESULT 42", "LIMIT one", "END")]
    assert -1 not in positions and positions == sorted(positions)
    assert short.count(GAP) == 2 and "MIDDLE" not in short
    assert condense("short", limit=3000) == "short"


def test_a_long_paper_without_headings_keeps_both_ends():
    short = condense("START " + "word " * 2000 + "END", limit=1000)
    assert short.startswith("START") and short.endswith("END") and GAP in short


@pytest.mark.parametrize(
    "quote",
    [
        "the model's efficient state-of-the-art training",
        "The model\u2019s \ufb01rst result improves on the baseline",
        "a gain of 3 - 5 points",
    ],
)
def test_a_quote_is_found_despite_what_a_pdf_does_to_text(quote):
    source = (
        "We show the model\u2019s e\ufb03cient state-of-\nthe-art train-\ning. "
        "The model's first  result\nim\u00adproves on the baseline by a gain of 3 \u2013 5 points."
    )
    assert QuoteChecker(source).found(quote)


@pytest.mark.parametrize(
    "quote",
    ["a gain of 35 points on the task", "a gain of 5 points on this task", "a gain"],
    ids=["number changed", "word changed", "too short"],
)
def test_a_changed_quote_is_not_found(quote):
    assert not QuoteChecker("We see a gain of 5 points on the task.").found(quote)
