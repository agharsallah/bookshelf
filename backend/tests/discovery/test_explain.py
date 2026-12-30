"""Reasons state facts that are present, in plain words, strongest first."""

import dataclasses
from datetime import date, timedelta
from uuid import UUID

import pytest

from app.discovery.domain.explain import explain
from app.discovery.domain.interests import DEFAULT_INTERESTS
from app.discovery.domain.paper import Grades, PaperFacts, Signals
from app.discovery.domain.scoring import PoolStats, Similarity, score
from app.discovery.domain.vocabulary import DiscoveryTrack

NEW, PROVEN = DiscoveryTrack.NEW, DiscoveryTrack.PROVEN
TODAY = date(2026, 12, 23)
INTERESTS = DEFAULT_INTERESTS.model_copy(
    update={"boost_keywords": ("memory",), "authors": ("Ana Silva",)}
)


def why(track=NEW, *, days=5, similarity=None, wildcard=False, **fields):
    published = TODAY - timedelta(days=days)
    facts = dataclasses.replace(
        PaperFacts(id=UUID(int=1), title="T", published_on=published, first_seen_on=published),
        **fields,
    )
    stats = PoolStats.of([facts], TODAY)
    result = score(facts, track, INTERESTS, stats, today=TODAY, similarity=similarity)
    return explain(result, today=TODAY, wildcard=wildcard)


def test_a_proven_paper_with_many_facts_gives_the_strongest_three():
    assert why(
        PROVEN,
        days=91,
        similarity=Similarity(topics={"LLM agents": 0.8}),
        signals=Signals(citations=231, citation_percentile=0.995, stars=1272),
        has_code=True,
        venue="ACL",
        peer_reviewed=False,
    ) == [
        "Matches your topic LLM agents",
        "231 citations in 3 months, top 1% for its age",
        "Code is public (1,272 stars)",
    ]


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"signals": Signals(citations=1), "days": 20}, "1 citation in 1 month"),
        (
            {"signals": Signals(citations=40, citation_percentile=0.5), "days": 180},
            "40 citations in 6 months",
        ),
        (
            {"signals": Signals(citations=40, citation_percentile=0.953), "days": 180},
            "40 citations in 6 months, top 5% for its age",
        ),
        ({"peer_reviewed": True, "venue": "ACL"}, "Peer reviewed (ACL)"),
        ({"peer_reviewed": True}, "Peer reviewed"),
        ({"has_code": True, "signals": Signals(stars=1)}, "Code is public (1 star)"),
        ({"has_code": True}, "Code is public"),
        ({"similarity": Similarity(liked=0.88)}, "Close to papers you liked"),
        ({"grades": Grades(5, 3, 5, 4)}, "Graded 5 of 5 for novelty and usefulness"),
    ],
)
def test_one_fact_one_sentence(fields, expected):
    assert why(PROVEN, **fields)[0] == expected


def test_upvotes_are_named_with_their_source():
    voted = {"signals": Signals(upvotes=1), "sources": ("huggingface",)}
    assert why(**voted)[0] == "1 upvote on Hugging Face"


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"authors": ("Ana Silva",)}, "By Ana Silva, whom you follow"),
        ({"abstract": "On memory."}, "Mentions memory"),
        ({"topics": ("LLM agents",)}, "Matches your topic LLM agents"),
    ],
)
def test_what_links_the_paper_to_you_comes_first(fields, expected):
    assert why(has_code=True, **fields)[0] == expected


def test_the_wildcard_says_so():
    reasons = why(wildcard=True, grades=Grades(5, 5, 5, 5))
    assert reasons[0] == "Outside your topics, picked for its strong evidence"
    assert len(reasons) > 1


@pytest.mark.parametrize(
    ("days", "expected"),
    [(0, "Published today"), (1, "Published yesterday"), (9, "Published 9 days ago")],
)
def test_a_paper_without_facts_claims_nothing_but_its_date(days, expected):
    weak = Grades(3, 2, 3, 1)
    assert why(days=days, grades=weak, signals=Signals(upvotes=0)) == [expected]
