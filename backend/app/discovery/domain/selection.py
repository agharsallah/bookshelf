"""From scored papers to a digest (docs/DISCOVERY.md §5): what is worth grading, then the picks.

Each track fills its own quota, best first, with papers on your topics that clear its floor.
A paper close to one already picked gives way to a different one nearly as good (MMR), and
one survey is enough. When the wildcard is on, one of the New places goes to the strongest
paper outside your topics, if there is a strong one. Places a track cannot fill go to the
other track, unless you turned that one off.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from app.discovery.domain.scoring import Scored, best_first, cosine
from app.discovery.domain.vocabulary import DiscoveryTrack

NEW, PROVEN = DiscoveryTrack.NEW, DiscoveryTrack.PROVEN
SHORTLIST = 40  # papers graded by triage-papers per run
WILDCARD_CANDIDATES = 6  # of those, from outside the topics
# An on-topic paper with average grades (3 of 5) and nothing else scores about 0.38 as New; a
# cited one needs a real citation pace on top to pass as Proven.
FLOORS: Mapping[DiscoveryTrack, float] = {NEW: 0.35, PROVEN: 0.40}
WILDCARD_FLOOR = 0.35  # on `evidence`, of at most 0.60: well graded and noticed
DIVERSITY = 0.15  # the most a score loses for repeating a pick
# Cosine, measured on graded papers: neighbours on one subject reach 0.87, papers that make the
# same point start at 0.90.
DUPLICATE_BAND = (0.87, 0.95)


@dataclass(frozen=True, slots=True)
class Quotas:
    new: int
    proven: int
    wildcard: bool = False

    def of(self, track: DiscoveryTrack) -> int:
        return self.new if track is NEW else self.proven

    @property
    def has_wildcard(self) -> bool:
        """Never the only New place: that one is for your topics."""
        return self.wildcard and self.new >= 2


@dataclass(frozen=True, slots=True)
class Pick:
    scored: Scored
    wildcard: bool = False


@dataclass(frozen=True, slots=True)
class Passed:
    """A paper that was considered and not picked."""

    scored: Scored
    reason: str


@dataclass(frozen=True, slots=True)
class Selection:
    picks: tuple[Pick, ...]
    passed: tuple[Passed, ...]  # best first


def worth_grading(scored: Sequence[Scored], quotas: Quotas, size: int = SHORTLIST) -> set[UUID]:
    """The best papers before grading: the tracks share `size` in proportion to their quotas,
    and a lane with too few papers leaves its room to the others."""
    on_topic = sorted((s for s in scored if s.relevance.on_topic), key=best_first)
    outside = sorted(
        (s for s in scored if s.track is NEW and not s.relevance.on_topic), key=_strongest_first
    )
    wild = min(WILDCARD_CANDIDATES, len(outside), size) if quotas.has_wildcard else 0
    total = quotas.new + quotas.proven
    proven = round((size - wild) * quotas.proven / total) if total else 0
    lanes = [
        ([s.id for s in on_topic if s.track is NEW and quotas.new], size - wild - proven),
        ([s.id for s in on_topic if s.track is PROVEN and quotas.proven], proven),
        ([s.id for s in outside], wild),
    ]
    chosen: set[UUID] = set()
    for ids, room in lanes:
        chosen.update([i for i in ids if i not in chosen][:room])
    for ids, _ in lanes[: 3 if quotas.has_wildcard else 2]:
        chosen.update([i for i in ids if i not in chosen][: size - len(chosen)])
    return chosen


def select(scored: Sequence[Scored], quotas: Quotas) -> Selection:
    digest = _Digest(sorted(scored, key=best_first))
    if quotas.has_wildcard:
        digest.pick_wildcard()
    for track in (NEW, PROVEN):
        digest.fill(track, quotas.of(track) - len(digest.of(track)))
    free = quotas.new + quotas.proven - len(digest.picks)
    for track in (NEW, PROVEN):
        if free > 0 and quotas.of(track) > 0:
            free -= digest.fill(track, free)
    ordered = sorted(digest.picks, key=lambda p: (p.scored.track is PROVEN, p.wildcard))
    return Selection(picks=tuple(ordered), passed=digest.passed())


@dataclass(slots=True)
class _Digest:
    candidates: list[Scored]  # best first
    picks: list[Pick] = field(default_factory=list)

    def of(self, track: DiscoveryTrack) -> list[Pick]:
        return [p for p in self.picks if p.scored.track is track]

    def pick_wildcard(self) -> None:
        outside = [
            s
            for s in self.candidates
            if s.track is NEW
            and not s.relevance.on_topic
            and not s.is_survey
            and s.evidence >= WILDCARD_FLOOR
        ]
        if outside:
            self.picks.append(Pick(min(outside, key=_strongest_first), wildcard=True))

    def fill(self, track: DiscoveryTrack, places: int) -> int:
        """Pick up to `places` papers; returns how many there were."""
        for taken in range(places):
            open_ = [s for s in self.candidates if s.track is track and self._why_not(s) is None]
            if not open_:
                return taken
            # `min` keeps the first of equals, and the candidates are in total order.
            best = min(open_, key=lambda s: DIVERSITY * self._nearest(s)[0] - s.score)
            self.picks.append(Pick(best))
        return max(0, places)

    def passed(self) -> tuple[Passed, ...]:
        seen = {p.scored.id for p in self.picks}
        out: list[Passed] = []
        for scored in self.candidates:
            if scored.id not in seen:
                seen.add(scored.id)
                out.append(Passed(scored, self._why_not(scored) or self._outranked(scored)))
        return tuple(out)

    def _why_not(self, scored: Scored) -> str | None:
        if any(p.scored.id == scored.id for p in self.picks):
            return "Already in this digest"
        if not scored.relevance.on_topic:
            return "Outside your topics"
        if scored.score < FLOORS[scored.track]:
            return "Below the quality bar"
        if scored.is_survey and any(p.scored.is_survey for p in self.picks):
            return "The digest already has a survey"
        return None

    def _outranked(self, scored: Scored) -> str:
        rivals = [p.scored.score for p in self.of(scored.track) if not p.wildcard]
        overlap, nearest = self._nearest(scored)
        if nearest is not None and overlap > 0 and any(s < scored.score for s in rivals):
            return f"Too close to “{nearest.facts.title}”"
        return "Other papers scored higher"

    def _nearest(self, scored: Scored) -> tuple[float, Scored | None]:
        """How much this paper repeats a pick, 0-1, and which one."""
        low, high = DUPLICATE_BAND
        best: tuple[float, Scored | None] = (0.0, None)
        for pick in self.picks:
            a, b = scored.facts.embedding, pick.scored.facts.embedding
            if a is None or b is None:
                continue
            overlap = min(1.0, max(0.0, (cosine(a, b) - low) / (high - low)))
            if overlap > best[0]:
                best = (overlap, pick.scored)
        return best


def _strongest_first(scored: Scored) -> tuple[float, tuple[float, int, int, str]]:
    return (-scored.evidence, best_first(scored))
