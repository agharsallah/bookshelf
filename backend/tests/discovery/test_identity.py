"""Which descriptions are one work, and which source wins per field."""

from datetime import date

import pytest

from app.discovery.domain.identity import (
    first_published,
    group,
    looks_like_survey,
    merge,
    publication_date,
)
from app.discovery.domain.paper import FoundPaper, Signals

TITLE = "Memory Consolidation for Long-Horizon Agents"
DAY = date(2026, 12, 10)


def found(source="arxiv", title=TITLE, *, authors=("Ada Lovelace",), published_on=DAY, **fields):
    return FoundPaper(
        source=source, title=title, published_on=published_on, authors=authors, **fields
    )


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ({"arxiv_id": "2612.00001"}, {"arxiv_id": "2612.00001"}),
        ({"doi": "10.1/x"}, {"doi": "10.1/x"}),
        ({"openalex_id": "W1"}, {"openalex_id": "W1"}),
    ],
)
def test_a_shared_id_is_enough(a, b):
    assert len(group([found(title="One title", **a), found(title="Another", **b)])) == 1


def test_one_description_can_join_two_others():
    papers = [
        found(title="A", arxiv_id="2612.00001"),
        found(title="B", doi="10.1/x"),
        found(title="Unrelated"),
        found(title="C", arxiv_id="2612.00001", doi="10.1/x"),
    ]
    assert group(papers) == [[0, 1, 3], [2]]


def test_the_same_title_and_a_common_author_is_one_work():
    preprint = found(arxiv_id="2612.00001", doi="10.48550/arxiv.2612.00001")
    published = found("openalex", TITLE.upper() + ".", doi="10.1/x", authors=("A. Lovelace",))
    assert len(group([preprint, published])) == 1


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ({"authors": ("Ada Lovelace",)}, {"authors": ("Alan Turing",)}),
        ({"authors": ("Ada Lovelace",)}, {"authors": ()}),
        ({"arxiv_id": "2612.00001"}, {"arxiv_id": "2612.00002"}),
        ({"doi": "10.1/x"}, {"doi": "10.1/y"}),
        ({"title": "Agents"}, {"title": "Agents"}),
        ({"title": "Technical Report"}, {"title": "Technical Report"}),
    ],
    ids=["other authors", "no authors", "other arXiv id", "other DOI", "one word", "generic"],
)
def test_a_title_alone_is_not_enough(a, b):
    assert len(group([found(**a), found(**b)])) == 2


def test_who_wins_per_field():
    papers = [
        found(
            "openalex",
            "Memory consolidation (published)",
            arxiv_id="2612.00001",
            doi="10.1/venue",
            openalex_id="W1",
            abstract="rebuilt",
            published_on=date(2026, 12, 1),
            topic="LLM agents",
            venue="ICML",
            peer_reviewed=True,
            pdf_url="https://venue.org/x.pdf",
            signals=Signals(citations=9, citation_percentile=0.9),
        ),
        found(
            "huggingface",
            arxiv_id="2612.00001",
            abstract="from readers",
            published_on=date(2026, 12, 8),
            code_url="https://github.com/a/b",
            signals=Signals(upvotes=5),
        ),
        found(
            "arxiv",
            arxiv_id="2612.00001",
            doi="10.48550/arxiv.2612.00001",
            abstract="original",
            categories=("cs.AI",),
            pdf_url="https://arxiv.org/pdf/2612.00001",
        ),
    ]

    (merged,) = merge(papers)

    assert (merged.title, merged.abstract, merged.pdf_url) == (
        TITLE,
        "original",
        "https://arxiv.org/pdf/2612.00001",
    )
    assert merged.sources == ("arxiv", "huggingface", "openalex")
    assert (merged.doi, merged.venue, merged.peer_reviewed) == ("10.1/venue", "ICML", True)
    assert merged.published_on == date(2026, 12, 8)
    assert (merged.code_url, merged.topics) == ("https://github.com/a/b", ("LLM agents",))
    assert merged.signals["openalex"].citations == 9


def test_signals_of_one_source_merge_field_by_field():
    (merged,) = merge(
        [
            found("huggingface", arxiv_id="2612.00001", signals=Signals(upvotes=5, stars=70)),
            found("huggingface", arxiv_id="2612.00001", signals=Signals(upvotes=8)),
        ]
    )
    assert merged.signals == {"huggingface": Signals(upvotes=8, stars=70)}


def test_a_venue_date_gives_way_to_an_earlier_arxiv_month():
    venue = date(2026, 9, 29)
    assert first_published(venue, "2510.00615") == date(2025, 10, 1)
    assert first_published(venue, "2609.00615") == venue  # the same month: the day is better
    assert first_published(venue, None) == venue
    assert first_published(venue, "hep-th/9901001") == date(1999, 1, 1)


def test_a_first_hand_date_beats_openalex():
    assert publication_date(
        [(["openalex"], date(2026, 12, 1)), (["arxiv"], date(2026, 12, 9))]
    ) == date(2026, 12, 9)
    assert publication_date(
        [(["openalex"], date(2026, 12, 4)), (["openalex"], date(2026, 12, 1))]
    ) == date(2026, 12, 1)


@pytest.mark.parametrize(
    ("title", "survey"),
    [
        ("A Survey of Large Language Models", True),
        ("RAG in medicine: A scoping review of implementations", True),
        ("Agents: A Comprehensive Review", True),
        ("Automating Peer Review with Language Models", False),
        ("Code Review of Generated Patches", False),
        ("Simulating Survey Responses with LLMs", False),
    ],
)
def test_survey_titles(title, survey):
    assert looks_like_survey(title) is survey
