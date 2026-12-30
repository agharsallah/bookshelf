"""Why a paper is out of a track, and that the reasons keep good papers in."""

import dataclasses
from datetime import date
from uuid import UUID

import pytest

from app.discovery.domain.eligibility import (
    Out,
    Standing,
    Window,
    mentioned,
    months_before,
    why_out,
)
from app.discovery.domain.paper import PaperFacts, Signals
from app.discovery.domain.vocabulary import DiscoveryTrack

NEW, PROVEN = DiscoveryTrack.NEW, DiscoveryTrack.PROVEN
WINDOW = Window(today=date(2026, 12, 23), new_days=14, proven_months=6)
FRESH = PaperFacts(
    id=UUID(int=1),
    title="Memory for agents",
    abstract="We study memory.",
    published_on=date(2026, 12, 20),
    first_seen_on=date(2026, 12, 21),
    sources=("arxiv",),
    on_arxiv=True,
)
CITED = dataclasses.replace(
    FRESH,
    published_on=date(2026, 9, 1),
    sources=("openalex",),
    signals=Signals(citations=120),
)


def reason(paper, track, standing=None, blocked=(), **changes):
    paper = dataclasses.replace(paper, **changes)
    return why_out(paper, track, standing or Standing(), WINDOW, blocked=blocked)


def test_a_fresh_paper_is_new_and_a_cited_one_is_proven():
    assert reason(FRESH, NEW) is None
    assert reason(CITED, PROVEN) is None
    assert reason(FRESH, PROVEN) is Out.NOT_CITED
    assert reason(CITED, NEW) is Out.TOO_OLD  # first seen this week, but not new


@pytest.mark.parametrize(("paper", "track"), [(FRESH, NEW), (CITED, PROVEN)])
@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"standing": Standing(delivered=True)}, Out.DELIVERED),
        ({"standing": Standing(on_shelf=True)}, Out.ON_SHELF),
        ({"standing": Standing(dismissed=True)}, Out.DISMISSED),
        ({"blocked": ("MEMORY",)}, Out.BLOCKED_KEYWORD),
        ({"abstract": " "}, Out.NO_ABSTRACT),
        ({"abstract": None}, Out.NO_ABSTRACT),
        ({"published_on": date(2027, 2, 1)}, Out.NOT_PUBLISHED),
    ],
)
def test_reasons_that_hold_on_both_tracks(paper, track, changes, expected):
    assert reason(paper, track, **changes) is expected


@pytest.mark.parametrize(
    ("track", "published", "expected"),
    [
        (NEW, date(2026, 12, 9), None),
        (NEW, date(2026, 12, 8), Out.TOO_OLD),
        (PROVEN, date(2026, 6, 23), None),
        (PROVEN, date(2026, 6, 22), Out.TOO_OLD),
    ],
)
def test_the_first_day_of_each_window_counts(track, published, expected):
    old = date(2026, 1, 1)
    paper = dataclasses.replace(CITED, first_seen_on=old)
    assert reason(paper, track, published_on=published) is expected


def test_a_paper_a_daily_source_shows_late_is_new_unless_it_is_from_long_ago():
    late = {"sources": ("huggingface",), "first_seen_on": date(2026, 12, 22)}
    assert reason(FRESH, NEW, published_on=date(2026, 11, 20), **late) is None
    assert reason(FRESH, NEW, published_on=date(2026, 9, 1), **late) is Out.TOO_OLD


@pytest.mark.parametrize("citations", [None, 0])
def test_proven_needs_a_citation(citations):
    assert reason(CITED, PROVEN, signals=Signals(citations=citations)) is Out.NOT_CITED


def test_keywords_match_whole_words_in_any_case_across_line_breaks():
    paper = dataclasses.replace(
        FRESH, title="Diffusion in C++", abstract="Large Language\nModels, not storage."
    )
    keywords = ("diffusion", "c++", "language models", "rag", "language model")
    assert mentioned(keywords, paper) == ("diffusion", "c++", "language models")


def test_months_before_ends_on_the_last_day_of_a_short_month():
    assert months_before(date(2026, 8, 31), 6) == date(2026, 2, 28)
    assert months_before(date(2026, 3, 5), 3) == date(2025, 12, 5)


@pytest.mark.parametrize(
    ("citations", "out"), [(None, Out.NOT_CITED), (9, Out.NOT_CITED), (10, None)]
)
def test_proven_needs_ten_citations(citations, out):
    facts = dataclasses.replace(CITED, signals=Signals(citations=citations))
    assert why_out(facts, PROVEN, Standing(), WINDOW) is out
