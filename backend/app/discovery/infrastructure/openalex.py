"""Proven papers: the most cited works on a topic, one publication period at a time.

One search is one billed call ($0.001; $0.10 a day without a key), so a `Search` is a value
that `application.collect` can compare with what was searched before. OpenAlex dates a work by
its venue, so a two-year-old preprint can appear in this month's proceedings: `published_on`
is the arXiv id's month when that is earlier, and ranking applies the period to it.
"""

import re
from dataclasses import dataclass
from datetime import date

from app.discovery.domain.identity import first_published, looks_like_survey
from app.discovery.domain.paper import FoundPaper, Signals
from app.discovery.domain.vocabulary import DiscoverySource
from app.papers.domain.works import arxiv_pdf_url
from app.papers.infrastructure.openalex import CitedWork, OpenAlex

RESULTS = 50
MAX_PHRASE_WORDS = 3  # a longer topic name is rarely found word for word
_VENUES = {"journal", "conference", "book series"}


@dataclass(frozen=True, slots=True)
class Search:
    topic: str
    start: date
    end: date


def search(api: OpenAlex, wanted: Search) -> list[FoundPaper]:
    works = api.most_cited(
        search_text(wanted.topic), start=wanted.start, end=wanted.end, limit=RESULTS
    )
    return [p for w in works if (p := _paper(w, wanted.topic)) is not None]


def search_text(topic: str) -> str:
    """A topic as an OpenAlex query: a phrase when short, else all its words. Punctuation goes:
    commas, colons, bars and quotes are filter syntax."""
    words = re.sub(r"[^\w\-+]+", " ", topic).split()
    text = " ".join(words)
    return f'"{text}"' if len(words) <= MAX_PHRASE_WORDS else text


def _paper(cited: CitedWork, topic: str) -> FoundPaper | None:
    work = cited.work
    if work.publication_date is None or work.title == "(untitled)":
        return None
    reviewed = cited.source_type in _VENUES and cited.type != "preprint"
    percentile = cited.percentile
    return FoundPaper(
        source=DiscoverySource.OPENALEX.value,
        title=work.title,
        published_on=first_published(work.publication_date, work.arxiv_id),
        arxiv_id=work.arxiv_id,
        doi=work.doi,
        openalex_id=work.openalex_id,
        authors=work.authors,
        abstract=work.abstract,
        topic=topic,
        venue=work.venue if reviewed else None,  # a repository is not a venue
        peer_reviewed=reviewed,
        is_survey=cited.type == "review" or looks_like_survey(work.title),
        pdf_url=arxiv_pdf_url(work.arxiv_id) if work.arxiv_id else work.pdf_url,
        signals=Signals(
            citations=work.cited_by_count,
            citation_percentile=min(1.0, max(0.0, percentile)) if percentile is not None else None,
        ),
    )
