"""Deterministic scoring of papers (docs/DISCOVERY.md §5, X3, X4).

Pure: facts in, a score and its named parts out. Each part is 0-1 times its weight (`affinity` -1
to 1) and the weights of a track add up to 1, so a score reads as a share of the best possible
one. A missing fact adds 0. New and Proven scores have different parts: compare within a track.

    interest   = the best topic cosine (rescaled) + 0.2 per boosted keyword (at most 0.4)
                 + 0.5 for a followed author. Without an embedding, a topic a source or an
                 earlier run gave counts as a just sufficient match
    community  = 0.8 · the better + 0.2 · the other of the upvote and star percentiles, each
                 among papers of the same age that have that number
    citations  = citations per month, on a log scale up to the pool's 90th percentile; averaged
                 with the OpenAlex percentile when that helps
    freshness  = 0.5 ^ (age / 7 days)
    affinity   = nearest paper you liked - nearest you dismissed (both rescaled); below 0
                 for a paper closer to what you dismissed
    triage     = mean of the four grades, 1 → 0 and 5 → 1
    venue, code = 1 when peer reviewed, when a repository is public

More evidence never lowers a score; the one exception is closeness to a dismissed paper.

The cosine bands were measured with bge-small-en-v1.5 on 300 arXiv and Hugging Face papers:
against a topic, unrelated papers score 0.57-0.68 and clear matches 0.74-0.86; two random
papers score 0.70, two on the same subject 0.84-0.90.
"""

import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields
from datetime import date
from uuid import UUID

from app.discovery.domain.eligibility import mentioned
from app.discovery.domain.focus import FocusKind
from app.discovery.domain.interests import Interests
from app.discovery.domain.paper import Grades, PaperFacts
from app.discovery.domain.vocabulary import DiscoveryTrack
from app.papers.domain.works import title_key

TOPIC_BAND = (0.64, 0.82)
LIKED_BAND = (0.74, 0.90)
ON_TOPIC = 0.45  # rescaled: a cosine of about 0.72
KEYWORD_BONUS, KEYWORD_MAX, AUTHOR_BONUS = 0.2, 0.4, 0.5
GOAL_BONUS = 0.3  # helps with a goal or fills a gap: more than merely on a topic
FRESH_HALF_LIFE_DAYS = 7
COHORT_STARTS = (0, 3, 7, 14, 30)  # days since publication
# Every cohort is counted as if it held this many more average papers, so the best of three
# is not a "top" paper: alone → 0.5, best of 5 → 0.72, best of 50 → 0.95.
COHORT_PRIOR = 4
MIN_PACE_REFERENCE = 30.0  # citations per month worth a full part in a weak pool
TOP_TAIL = 3.5  # powers of ten: the top 0.03% earns a full part
DAYS_PER_MONTH = 30.44
_DIGITS = 6


@dataclass(frozen=True, slots=True)
class Weights:
    """One track's weights; a part the track does not use weighs 0."""

    interest: float = 0.0
    community: float = 0.0
    citations: float = 0.0
    venue: float = 0.0
    code: float = 0.0
    freshness: float = 0.0
    affinity: float = 0.0
    triage: float = 0.0

    def __post_init__(self) -> None:
        if any(getattr(self, f.name) < 0 for f in fields(self)):
            raise ValueError("weights must be non-negative (monotonicity depends on it)")


WEIGHTS: Mapping[DiscoveryTrack, Weights] = {
    DiscoveryTrack.NEW: Weights(
        interest=0.30, community=0.20, code=0.05, freshness=0.10, affinity=0.10, triage=0.25
    ),
    DiscoveryTrack.PROVEN: Weights(
        interest=0.25, citations=0.30, venue=0.07, code=0.05, affinity=0.10, triage=0.23
    ),
}


@dataclass(frozen=True, slots=True)
class Similarity:
    """Raw cosines of one paper; empty when it has no embedding."""

    # By the name of a topic, a goal or a gap (`focus`).
    topics: Mapping[str, float] = field(default_factory=dict)
    liked: float | None = None  # nearest paper you rated >= 4, saved or asked for more like
    dismissed: float | None = None


@dataclass(frozen=True, slots=True)
class Relevance:
    """How a paper meets your interests."""

    topic: str | None = None  # the best one, when it matches; a goal or a gap comes first
    kind: FocusKind = FocusKind.TOPIC
    strength: float = 0.0
    keywords: tuple[str, ...] = ()
    authors: tuple[str, ...] = ()

    @property
    def on_topic(self) -> bool:
        return bool(self.topic or self.keywords or self.authors)


@dataclass(frozen=True, slots=True)
class PoolStats:
    """What a number is judged against: the other papers of the pool."""

    upvotes: Mapping[int, Sequence[int]]  # cohort → sorted values
    stars: Mapping[int, Sequence[int]]
    pace_reference: float  # citations per month

    @classmethod
    def of(cls, papers: Iterable[PaperFacts], today: date) -> "PoolStats":
        upvotes: dict[int, list[int]] = {}
        stars: dict[int, list[int]] = {}
        paces: list[float] = []
        for paper in papers:
            age, signals = cohort(paper.published_on, today), paper.signals
            if signals.upvotes is not None:
                upvotes.setdefault(age, []).append(signals.upvotes)
            if signals.stars is not None:
                stars.setdefault(age, []).append(signals.stars)
            if pace := citations_per_month(signals.citations, paper.published_on, today):
                paces.append(pace)
        for values in (*upvotes.values(), *stars.values()):
            values.sort()
        paces.sort()
        high = paces[int(0.9 * (len(paces) - 1))] if paces else 0.0
        return cls(upvotes, stars, max(MIN_PACE_REFERENCE, high))


@dataclass(frozen=True, slots=True)
class Scored:
    facts: PaperFacts
    track: DiscoveryTrack
    score: float
    parts: dict[str, float]  # `score_parts`: the track's parts, even when 0
    relevance: Relevance

    @property
    def id(self) -> UUID:
        return self.facts.id

    @property
    def evidence(self) -> float:
        """The score without what is personal: how strong the paper is for anyone."""
        return round(self.score - self.parts["interest"] - self.parts["affinity"], _DIGITS)

    @property
    def is_survey(self) -> bool:
        return self.facts.is_survey or bool(self.facts.grades and self.facts.grades.is_survey)


def score(
    paper: PaperFacts,
    track: DiscoveryTrack,
    interests: Interests,
    pool: PoolStats,
    *,
    today: date,
    similarity: Similarity | None = None,
    weights: Weights | None = None,
) -> Scored:
    similarity = similarity or Similarity()
    weights = weights or WEIGHTS[track]
    relevance = relevance_of(paper, interests, similarity)
    bonus = min(KEYWORD_MAX, KEYWORD_BONUS * len(relevance.keywords))
    bonus += AUTHOR_BONUS if relevance.authors else 0.0
    bonus += GOAL_BONUS if relevance.kind is not FocusKind.TOPIC else 0.0
    raw = {
        "interest": relevance.strength + bonus,
        "community": _community(paper, pool, today),
        "citations": _citations(paper, pool, today),
        "venue": float(paper.peer_reviewed),
        "code": float(paper.has_code),
        "freshness": 0.5 ** (max(0, (today - paper.published_on).days) / FRESH_HALF_LIFE_DAYS),
        "affinity": _rescale(similarity.liked, LIKED_BAND)
        - _rescale(similarity.dismissed, LIKED_BAND),
        "triage": _triage(paper.grades),
    }
    parts = {
        name: round(
            getattr(weights, name) * _clamp(value, -1.0 if name == "affinity" else 0.0), _DIGITS
        )
        for name, value in raw.items()
        if getattr(weights, name) > 0
    }
    total = round(sum(parts.values()), _DIGITS)
    parts = {"interest": 0.0, "affinity": 0.0} | parts
    return Scored(paper, track, total, parts, relevance)


def best_first(scored: Scored) -> tuple[float, int, int, str]:
    """Sort key: a total order, so equal facts give the same digest every time."""
    signals = scored.facts.signals
    return (-scored.score, -(signals.citations or 0), -(signals.upvotes or 0), str(scored.id))


def relevance_of(paper: PaperFacts, interests: Interests, similarity: Similarity) -> Relevance:
    strength, topic, kind = 0.0, None, FocusKind.TOPIC
    if similarity.topics:
        strength = _rescale(max(similarity.topics.values()), TOPIC_BAND)
        by_kind: dict[FocusKind, list[str]] = {}
        for name in sorted(matching_topics(similarity)):
            by_kind.setdefault(_kind_of(name, interests), []).append(name)
        # A paper on a topic and a goal is told by the goal: that is why you would read it.
        for wanted in (FocusKind.GOAL, FocusKind.GAP, FocusKind.TOPIC):
            if names := by_kind.get(wanted):
                topic, kind = max(names, key=lambda t: similarity.topics[t]), wanted
                break
    else:
        topic = next((t.name for t in interests.topics if t.name in paper.topics), None)
        strength = ON_TOPIC if topic else 0.0
    followed = {title_key(name): name for name in interests.authors}
    authors = [followed[k] for a in paper.authors if (k := title_key(a)) in followed]
    return Relevance(
        topic=topic,
        kind=kind,
        strength=strength,
        keywords=mentioned(interests.boost_keywords, paper),
        authors=tuple(dict.fromkeys(authors)),
    )


def _kind_of(name: str, interests: Interests) -> FocusKind:
    if any(name == t.name for t in interests.topics):
        return FocusKind.TOPIC
    return FocusKind.GOAL if any(name == g.title for g in interests.goals) else FocusKind.GAP


def matching_topics(similarity: Similarity) -> list[str]:
    return [t for t, cos in similarity.topics.items() if _rescale(cos, TOPIC_BAND) >= ON_TOPIC]


def citations_per_month(citations: int | None, published_on: date, today: date) -> float | None:
    """A paper younger than a month counts as one month old."""
    if citations is None:
        return None
    months = max(1.0, (today - published_on).days / DAYS_PER_MONTH)
    return round(citations / months, 1)


def cohort(published_on: date, today: date) -> int:
    """The age group a paper's attention is compared in."""
    return bisect_right(COHORT_STARTS, max(0, (today - published_on).days)) - 1


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    norm = math.sqrt(math.sumprod(a, a) * math.sumprod(b, b))
    return math.sumprod(a, b) / norm if norm else 0.0


def _community(paper: PaperFacts, pool: PoolStats, today: date) -> float:
    age = cohort(paper.published_on, today)
    ranks = (
        _percentile(paper.signals.upvotes, pool.upvotes.get(age, ())),
        _percentile(paper.signals.stars, pool.stars.get(age, ())),
    )
    return 0.8 * max(ranks) + 0.2 * min(ranks)


def _percentile(value: int | None, values: Sequence[int]) -> float:
    if not value:
        return 0.0
    below = (bisect_left(values, value) + bisect_right(values, value)) / 2  # ties share a rank
    return (below + COHORT_PRIOR / 2) / (len(values) + COHORT_PRIOR)


def _citations(paper: PaperFacts, pool: PoolStats, today: date) -> float:
    pace = citations_per_month(paper.signals.citations, paper.published_on, today) or 0.0
    speed = _clamp(math.log1p(pace) / math.log1p(pool.pace_reference))
    percentile = paper.signals.citation_percentile
    return speed if percentile is None else max(speed, (speed + _tail(percentile)) / 2)


def _tail(percentile: float) -> float:
    """How deep in the top a percentile is: 90% → 0.29, 99% → 0.57, 99.9% → 0.86. Most works
    have no citation, so a handful already gives 98%: taken as it is, it says nothing."""
    return _clamp(-math.log10(max(1 - percentile, 1e-9)) / TOP_TAIL)


def _triage(grades: Grades | None) -> float:
    if grades is None:
        return 0.0
    mean = (grades.novelty + grades.evidence + grades.usefulness + grades.clarity) / 4
    return (mean - 1) / 4


def _rescale(value: float | None, band: tuple[float, float]) -> float:
    low, high = band
    return 0.0 if value is None else _clamp((value - low) / (high - low))


def _clamp(value: float, low: float = 0.0) -> float:
    return min(1.0, max(low, value))
