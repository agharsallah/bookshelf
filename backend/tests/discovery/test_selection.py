"""Quotas, the floor, diversity, surveys and the wildcard, and a reason for every other paper."""

import dataclasses
import math
from datetime import date
from uuid import UUID

import pytest

from app.discovery.domain.paper import PaperFacts
from app.discovery.domain.scoring import Relevance, Scored
from app.discovery.domain.selection import Quotas, select, worth_grading
from app.discovery.domain.vocabulary import DiscoveryTrack

NEW, PROVEN = DiscoveryTrack.NEW, DiscoveryTrack.PROVEN
DAY = date(2026, 12, 20)


def vector(degrees):
    return (math.cos(math.radians(degrees)), math.sin(math.radians(degrees)))


def item(number, score, track=NEW, *, on_topic=True, embedding=None, survey=False) -> Scored:
    facts = PaperFacts(
        id=UUID(int=number),
        title=f"Paper {number}",
        published_on=DAY,
        first_seen_on=DAY,
        embedding=embedding,
        is_survey=survey,
    )
    interest = 0.2 if on_topic else 0.0
    return Scored(
        facts=facts,
        track=track,
        score=score,
        parts={"interest": interest, "affinity": 0.0, "triage": score - interest},
        relevance=Relevance(topic="LLM agents" if on_topic else None),
    )


def picked(selection):
    return [p.scored.id.int for p in selection.picks]


def reasons(selection):
    return {p.scored.id.int: p.reason for p in selection.passed}


def test_each_track_fills_its_quota_best_first():
    items = [item(1, 0.5), item(2, 0.7), item(3, 0.6), item(4, 0.55, PROVEN), item(5, 0.9, PROVEN)]
    result = select(items, Quotas(new=2, proven=1))
    assert picked(result) == [2, 3, 5]
    assert reasons(result) == dict.fromkeys((1, 4), "Other papers scored higher")


def test_nothing_below_the_floor_is_picked_even_with_free_places():
    result = select([item(1, 0.6), item(2, 0.1), item(3, 0.2, PROVEN)], Quotas(new=3, proven=3))
    assert picked(result) == [1]
    assert set(reasons(result).values()) == {"Below the quality bar"}


def test_free_places_go_to_the_other_track_unless_it_is_off():
    items = [item(n, 0.6) for n in range(1, 6)]
    assert len(picked(select(items, Quotas(new=2, proven=2)))) == 4
    assert len(picked(select(items, Quotas(new=2, proven=0)))) == 2
    proven = [item(n, 0.6, PROVEN) for n in range(1, 6)]
    assert len(picked(select(proven, Quotas(new=2, proven=1)))) == 3


def test_a_near_duplicate_gives_way_to_a_different_paper():
    items = [
        item(1, 0.70, embedding=vector(0)),
        item(2, 0.69, embedding=vector(5)),
        item(3, 0.62, embedding=vector(90)),
    ]
    result = select(items, Quotas(new=2, proven=0))
    assert picked(result) == [1, 3]
    assert reasons(result) == {2: "Too close to “Paper 1”"}
    # Much better than the alternative, the duplicate is still worth it.
    items[2] = item(3, 0.40, embedding=vector(90))
    assert picked(select(items, Quotas(new=2, proven=0))) == [1, 2]


def test_one_survey_per_digest_over_both_tracks():
    items = [item(1, 0.9, survey=True), item(2, 0.8, survey=True), item(3, 0.5)]
    items += [item(4, 0.9, PROVEN, survey=True), item(5, 0.5, PROVEN)]
    result = select(items, Quotas(new=2, proven=1))
    assert picked(result) == [1, 3, 5]
    assert reasons(result) == dict.fromkeys((2, 4), "The digest already has a survey")


def test_the_wildcard_is_the_strongest_paper_outside_the_topics():
    items = [item(n, 0.6) for n in (1, 2, 3)]
    items += [item(4, 0.45, on_topic=False), item(5, 0.40, on_topic=False)]
    result = select(items, Quotas(new=3, proven=0, wildcard=True))
    assert picked(result) == [1, 2, 4]
    assert [p.wildcard for p in result.picks] == [False, False, True]
    assert reasons(result) == {3: "Other papers scored higher", 5: "Outside your topics"}


@pytest.mark.parametrize(
    ("quotas", "strength"),
    [
        (Quotas(new=2, proven=0, wildcard=False), 0.5),
        (Quotas(new=2, proven=0, wildcard=True), 0.2),  # not strong
        (Quotas(new=1, proven=0, wildcard=True), 0.5),  # the only place is for your topics
    ],
)
def test_without_a_wildcard_the_places_stay_with_the_topics(quotas, strength):
    items = [item(1, 0.6), item(2, 0.5), item(3, strength, on_topic=False)]
    assert picked(select(items, quotas)) == [1, 2][: quotas.new]


def test_a_paper_on_both_tracks_is_picked_once():
    items = [item(1, 0.6), item(1, 0.9, PROVEN), item(2, 0.5, PROVEN)]
    result = select(items, Quotas(new=1, proven=1))
    assert picked(result) == [1, 2] and not result.passed


def test_the_order_of_the_input_does_not_matter():
    items = [item(n, 0.5, embedding=vector(n * 7)) for n in range(1, 12)]
    expected = select(items, Quotas(new=4, proven=0))
    shuffled = items[1::2] + items[::-2]
    assert select(shuffled, Quotas(new=4, proven=0)) == expected


def test_no_papers_give_no_picks():
    result = select([], Quotas(new=5, proven=3, wildcard=True))
    assert result.picks == () and result.passed == ()


# --- What is worth grading ---


def crowd(new, proven, outside):
    items = [item(n, 0.5 + n / 1000) for n in range(1, new + 1)]
    items += [item(1000 + n, 0.5 + n / 1000, PROVEN) for n in range(1, proven + 1)]
    return items + [item(2000 + n, 0.3, on_topic=False) for n in range(1, outside + 1)]


def lanes(chosen):
    numbers = [i.int // 1000 for i in chosen]
    return [numbers.count(lane) for lane in (0, 1, 2)]


def test_tracks_share_the_grading_in_proportion_with_room_for_wildcards():
    new, proven, outside = lanes(worth_grading(crowd(100, 100, 50), Quotas(5, 3, wildcard=True)))
    assert new + proven + outside == 40
    assert outside >= 3 and new / proven == pytest.approx(5 / 3, abs=0.15)


def test_the_best_of_a_track_are_graded():
    chosen = worth_grading(crowd(100, 0, 0), Quotas(new=5, proven=0))
    assert {i.int for i in chosen} == set(range(61, 101))


def test_a_short_track_leaves_its_room_to_the_other():
    assert lanes(worth_grading(crowd(100, 2, 0), Quotas(5, 3))) == [38, 2, 0]
    assert lanes(worth_grading(crowd(3, 100, 0), Quotas(5, 3))) == [3, 37, 0]


def test_papers_outside_the_topics_are_graded_only_as_wildcards():
    assert lanes(worth_grading(crowd(3, 0, 50), Quotas(5, 3))) == [3, 0, 0]


def test_a_paper_on_both_tracks_takes_one_place():
    items = crowd(40, 0, 0)
    items += [dataclasses.replace(s, track=PROVEN) for s in items]
    assert len(worth_grading(items, Quotas(5, 3))) == 40
