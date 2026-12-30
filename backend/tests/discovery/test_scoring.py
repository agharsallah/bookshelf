"""Scores are explainable, monotone in every input, and fair to young and little-known papers."""

import dataclasses
from datetime import date, timedelta
from uuid import UUID

import pytest

from app.discovery.domain.interests import DEFAULT_INTERESTS
from app.discovery.domain.paper import Grades, PaperFacts, Signals
from app.discovery.domain.scoring import (
    WEIGHTS,
    PoolStats,
    Similarity,
    Weights,
    citations_per_month,
    matching_topics,
    score,
)
from app.discovery.domain.vocabulary import DiscoveryTrack

NEW, PROVEN = DiscoveryTrack.NEW, DiscoveryTrack.PROVEN
TODAY = date(2026, 12, 23)
INTERESTS = DEFAULT_INTERESTS.model_copy(
    update={"boost_keywords": ("memory", "planning"), "authors": ("Ana Sílva",)}
)


def paper(number=1, days=2, **fields) -> PaperFacts:
    published = TODAY - timedelta(days=days)
    base = PaperFacts(
        id=UUID(int=number), title="A paper", published_on=published, first_seen_on=published
    )
    return dataclasses.replace(base, **fields)


def voted(*upvotes, days=2):
    return [paper(100 + i, days, signals=Signals(upvotes=u)) for i, u in enumerate(upvotes)]


def cited(citations, days=90, percentile=None, **fields):
    signals = Signals(citations=citations, citation_percentile=percentile)
    return paper(days=days, signals=signals, **fields)


def scored(facts, track=NEW, pool=(), **kwargs):
    stats = PoolStats.of([facts, *pool], TODAY)
    return score(facts, track, INTERESTS, stats, today=TODAY, **kwargs)


def near(topic=None, liked=None, dismissed=None):
    topics = {"LLM agents": topic, "LLM reasoning": 0.5} if topic is not None else {}
    return Similarity(topics=topics, liked=liked, dismissed=dismissed)


def test_the_parts_sum_to_the_score_and_a_perfect_paper_scores_one():
    best = Grades(5, 5, 5, 5)
    facts = cited(9000, percentile=1.0, peer_reviewed=True, has_code=True, grades=best)
    result = scored(facts, PROVEN, similarity=near(topic=0.95, liked=0.95))
    assert result.score == pytest.approx(sum(result.parts.values()))
    assert result.score == pytest.approx(1.0)
    assert result.parts == pytest.approx(
        {f.name: w for f in dataclasses.fields(Weights) if (w := getattr(WEIGHTS[PROVEN], f.name))}
    )


def test_missing_facts_add_nothing():
    parts = scored(paper()).parts
    assert parts.pop("freshness") > 0
    assert set(parts.values()) == {0.0}
    assert "citations" not in parts  # not a New part


@pytest.mark.parametrize("track", [NEW, PROVEN])
def test_weights_of_a_track_add_up_to_one(track):
    assert sum(dataclasses.astuple(WEIGHTS[track])) == pytest.approx(1.0)


def test_negative_weights_are_refused():
    with pytest.raises(ValueError, match="non-negative"):
        Weights(interest=-1)


@pytest.mark.parametrize(
    ("track", "worse", "better"),
    [
        (NEW, {"signals": Signals(upvotes=5)}, {"signals": Signals(upvotes=80)}),
        (NEW, {"signals": Signals(upvotes=5)}, {"signals": Signals(upvotes=5, stars=9)}),
        (NEW, {}, {"signals": Signals(upvotes=1)}),
        (NEW, {}, {"has_code": True}),
        (NEW, {"grades": Grades(2, 2, 2, 2)}, {"grades": Grades(2, 2, 2, 3)}),
        (NEW, {}, {"abstract": "On memory."}),
        (NEW, {"abstract": "On memory."}, {"abstract": "On memory and planning."}),
        (NEW, {}, {"authors": ("Ana Silva",)}),
        (PROVEN, {"signals": Signals(citations=2)}, {"signals": Signals(citations=9)}),
        (
            PROVEN,
            {"signals": Signals(citations=20)},
            {"signals": Signals(citations=20, citation_percentile=0.9995)},
        ),
        (PROVEN, {}, {"peer_reviewed": True}),
    ],
)
def test_more_evidence_scores_higher(track, worse, better):
    pool = voted(3, 10, 50)
    low, high = (scored(paper(**f), track, pool).score for f in (worse, better))
    assert high > low


@pytest.mark.parametrize("percentile", [0.0, 0.3, 0.99])
def test_a_citation_percentile_never_costs_a_paper_anything(percentile):
    known, unknown = (scored(cited(200, percentile=p), PROVEN).score for p in (percentile, None))
    assert known >= unknown


def test_newer_is_better():
    ages = [scored(paper(days=d)).score for d in (0, 1, 7, 14, 30)]
    assert ages == sorted(ages, reverse=True) and len(set(ages)) == len(ages)


def test_real_cosines_spread_over_the_whole_part():
    """bge-small gives 0.6 to unrelated papers: that must be worth nothing."""
    unrelated, fair, clear = (
        scored(paper(), similarity=near(topic=c)).parts["interest"] for c in (0.62, 0.74, 0.84)
    )
    assert unrelated == 0
    assert clear > 1.5 * fair > 0


def test_a_topic_matches_from_a_clear_cosine_on():
    assert scored(paper(), similarity=near(topic=0.78)).relevance.topic == "LLM agents"
    assert not scored(paper(), similarity=near(topic=0.66)).relevance.on_topic
    assert matching_topics(near(topic=0.78)) == ["LLM agents"]


def test_a_stored_topic_stands_in_only_while_there_is_no_embedding():
    facts = paper(topics=("Old topic", "LLM agents"))
    assert scored(facts).relevance.topic == "LLM agents"
    assert not scored(facts, similarity=near(topic=0.6)).relevance.on_topic
    assert not scored(paper(topics=("Old topic",))).relevance.on_topic


def test_dismissals_take_from_affinity_even_when_nothing_was_liked():
    liked = scored(paper(), similarity=near(liked=0.88))
    mixed = scored(paper(), similarity=near(liked=0.88, dismissed=0.80))
    disliked = scored(paper(), similarity=near(liked=0.80, dismissed=0.88))
    assert liked.parts["affinity"] > mixed.parts["affinity"] > disliked.parts["affinity"]
    assert disliked.parts["affinity"] < 0


# --- Community: among papers of the same age ---


def community(facts, pool):
    return scored(facts, pool=pool).parts["community"]


def test_attention_is_compared_among_papers_of_the_same_age():
    old = voted(*range(200, 240), days=10)
    young = voted(*range(1, 40), days=1)
    today = community(paper(days=1, signals=Signals(upvotes=45)), old + young)
    last_week = community(paper(days=10, signals=Signals(upvotes=45)), old + young)
    assert today > 3 * last_week


def test_a_small_cohort_gives_no_extreme_rank():
    top = Signals(upvotes=50)
    alone = community(paper(signals=top), [])
    among_many = community(paper(signals=top), voted(*range(1, 50)))
    best_of_three = community(paper(signals=top), voted(1, 2))
    assert alone < best_of_three < among_many
    assert best_of_three < 0.75 * among_many


# --- Citations: by age and against the pool ---


def test_a_young_paper_beats_an_older_one_with_the_same_citations():
    young, old = (scored(cited(120, days=d), PROVEN).parts["citations"] for d in (90, 180))
    assert young > old


def test_strong_papers_are_told_apart_and_weak_pools_have_no_star():
    pool = [cited(c, days=d) for c, d in ((100, 180), (150, 150), (270, 180), (231, 90))]
    parts = [scored(p, PROVEN, pool).parts["citations"] for p in (cited(5, 180), *pool)]
    full = WEIGHTS[PROVEN].citations
    assert parts[0] < 0.4 * full < 0.6 * full < parts[1] < parts[2] < parts[3] <= full
    assert scored(cited(3), PROVEN, [cited(1), cited(2)]).parts["citations"] < 0.3 * full


def test_citations_per_month_counts_a_young_paper_as_a_month_old():
    assert citations_per_month(30, TODAY - timedelta(days=3), TODAY) == 30
    assert citations_per_month(30, TODAY - timedelta(days=91), TODAY) == pytest.approx(10, abs=0.1)
    assert citations_per_month(None, TODAY, TODAY) is None


def test_a_few_citations_in_the_top_two_percent_do_not_rival_a_hundred():
    few, many = cited(9, days=45, percentile=0.981), cited(99, days=45)
    parts = [scored(p, PROVEN, pool=(few, many)).parts["citations"] for p in (few, many)]
    assert parts[0] < 0.75 * parts[1]
