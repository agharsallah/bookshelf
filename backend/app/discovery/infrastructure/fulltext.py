"""The text of a paper, for its overview: PDF in memory → plain text without the references.

    arXiv PDF, else `pdf_url` → size cap → pymupdf, first pages → cut the bibliography
      → beginning + results + conclusion, within `MAX_CHARS`

Nothing is written to disk and nothing is raised: whatever goes wrong, the answer is None
and the overview is written from the abstract. The text is untrusted; the skill's prompt
says so.
"""

import logging
import re
import time
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx
import pymupdf

from app.papers.infrastructure.fetch_pdf import download, pdf_sources

logger = logging.getLogger(__name__)

ARXIV_INTERVAL = 3.0  # seconds between requests, on one connection (arXiv's terms of use)
MAX_BYTES = 30 * 1024 * 1024
MAX_PAGES = 60
MIN_CHARS = 1500  # less is a scan or a cover page: the abstract says more
MAX_CHARS = 60_000  # about 15,000 tokens
GAP = "\n\n[… part of the paper left out …]\n\n"

_NUMBER = r"(?:(?:\d+|[IVX]+|[A-Z])(?:\.\d+)*\.?[ \t]+)?"
# "R EFERENCES": small capitals often come out of a PDF with a space after the first letter.
_REFERENCES = re.compile(
    rf"^[ \t]*{_NUMBER}(?:r ?eferences|b ?ibliography)[ \t]*:?[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)
# The rest of a heading line; ordinary words would let in sentences that start a line.
_REST = (
    r"(?:[ \t]+(?:[A-Z&][\w&,:-]*|and|of|on|for|with|the|in|to|future|work|results|analysis))*"
    r"[ \t]*$"
)
_RESULTS = re.compile(
    rf"^[ \t]*{_NUMBER}(?:Experiment(?:s|al)?|E ?XPERIMENT(?:S|AL)?|(?:Main )?Results?"
    rf"|R ?ESULTS?|Evaluations?|E ?VALUATIONS?|Findings){_REST}",
    re.MULTILINE,
)
_CONCLUSION = re.compile(
    rf"^[ \t]*{_NUMBER}(?:Conclusions?|C ?ONCLUSIONS?|Concluding|Discussion|D ?ISCUSSION"
    rf"|Limitations?|L ?IMITATIONS?){_REST}",
    re.MULTILINE,
)
_YEAR = re.compile(r"\b(?:19|20)\d\d")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\ud800-\udfff]")


class FullTextReader:
    """Reads papers one at a time over one client, spacing the requests to arXiv."""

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
        self._arxiv_free_at: float | None = None

    def read(self, *, arxiv_id: str | None, pdf_url: str | None) -> str | None:
        """The paper's text, or None when no source gives a readable PDF."""
        for url in _urls(arxiv_id, pdf_url):
            try:
                text = pdf_text(self._download(url))
            except Exception as exc:  # any failure means "use the abstract"
                logger.info("No full text", extra={"url": url, "error": str(exc)})
                continue
            if len(text) >= MIN_CHARS:
                return condense(without_references(text))
        return None

    def _download(self, url: str) -> bytes:
        if not _is_arxiv(url):
            return download(self._client, url, max_bytes=MAX_BYTES)
        if self._arxiv_free_at is not None and (wait := self._arxiv_free_at - self._clock()) > 0:
            self._sleep(wait)
        try:
            return download(self._client, url, max_bytes=MAX_BYTES)
        finally:
            self._arxiv_free_at = self._clock() + ARXIV_INTERVAL


def _urls(arxiv_id: str | None, pdf_url: str | None) -> list[str]:
    try:
        return pdf_sources(arxiv_id=arxiv_id, pdf_url=pdf_url)
    except ValueError:  # an arXiv id that is not one
        return pdf_sources(arxiv_id=None, pdf_url=pdf_url)


def _is_arxiv(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host == "arxiv.org" or host.endswith(".arxiv.org")


def pdf_text(content: bytes) -> str:
    """The text of the first `MAX_PAGES` pages, ligatures and line-end hyphens undone."""
    flags = (pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_PRESERVE_LIGATURES) | pymupdf.TEXT_DEHYPHENATE
    with pymupdf.open(stream=content, filetype="pdf") as pdf:  # type: ignore[no-untyped-call]
        pages = [pdf[n].get_text("text", flags=flags) for n in range(min(len(pdf), MAX_PAGES))]
    return _CONTROL.sub(" ", "\n".join(pages)).strip()


def without_references(text: str) -> str:
    """Everything before the bibliography. Its heading has years after it and is not on the
    first pages, where a table of contents may list "References"."""
    for heading in _REFERENCES.finditer(text, len(text) // 10):
        if len(_YEAR.findall(text, heading.end(), heading.end() + 2000)) >= 3:
            return text[: heading.start()].rstrip()
    return text


def condense(text: str, limit: int = MAX_CHARS) -> str:
    """`text`, or its beginning (half), results and conclusion (a quarter each), in order."""
    if len(text) <= limit:
        return text
    quarter = limit // 4
    head = 2 * quarter
    conclusions = [m.start() for m in _CONCLUSION.finditer(text, head)]
    # "Limitations" often stands just before "Conclusion": start at the first of the group.
    end = next((c for c in conclusions if c >= conclusions[-1] - quarter // 2), None)
    if end is None:
        end = len(text) - quarter
    results = _RESULTS.search(text, head)
    middle = results.start() if results and results.start() < end else head
    parts = [(0, head), (middle, min(middle + quarter, end)), (end, end + quarter)]
    out = ""
    last = 0
    for start, stop in parts:
        if start >= stop:
            continue
        out += (GAP if start > last else "") + text[start:stop]
        last = stop
    return out
