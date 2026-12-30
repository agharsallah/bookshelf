"""Best of the last months (docs/DISCOVERY.md §7): cited papers ranked with the Proven parts.

A view, not a digest: papers already delivered or on the shelf are included, those you dismissed
are not. Triage grades are left out: only papers a run considered have them, and that is no reason
to rank higher here. It runs in a request, so it uses stored data only: no model is loaded, topics
are the ones collect and rank stored, and your taste counts where a paper is embedded.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date

from sqlmodel import Session

from app.discovery.application import pool
from app.discovery.application.profile import get_interests
from app.discovery.domain.eligibility import NEW_DAYS, Out, Standing, Window, why_out
from app.discovery.domain.paper import PaperFacts
from app.discovery.domain.scoring import WEIGHTS, PoolStats, best_first, score
from app.discovery.domain.vocabulary import DiscoveryTrack

# An abstract is needed to grade and summarise a paper, not to list it.
_LISTED = (None, Out.NO_ABSTRACT)
_WEIGHTS = replace(WEIGHTS[DiscoveryTrack.PROVEN], triage=0.0)


@dataclass(frozen=True, slots=True)
class RankedPaper:
    paper_id: uuid.UUID
    rank: int  # from 1, over all pages
    score: float
    parts: Mapping[str, float]


def best_of(
    session: Session, *, months: int, topic: str | None, limit: int, offset: int, today: date
) -> tuple[list[RankedPaper], int]:
    """One page of the ranking, and how many papers it has. `topic` is a topic's name."""
    interests = get_interests(session)
    window = Window(today, new_days=NEW_DAYS, proven_months=months)
    papers = pool.load_facts(session, pool.proven_papers(window))
    stats = PoolStats.of(papers, today)  # before the topic filter: the same score in every list
    _, dismissed = pool.settled(session)

    def listed(paper: PaperFacts) -> bool:
        if topic and topic.casefold() not in (t.casefold() for t in paper.topics):
            return False
        standing = Standing(dismissed=paper.id in dismissed)
        blocked = interests.block_keywords
        return why_out(paper, DiscoveryTrack.PROVEN, standing, window, blocked=blocked) in _LISTED

    shown = [p for p in papers if listed(p)]
    anchors, model = pool.stored_anchors(session, interests)
    similar = pool.compare(session, shown, anchors, model) if model else {}
    ranked = sorted(
        (
            score(p, DiscoveryTrack.PROVEN, interests, stats, today=today,
                  similarity=similar.get(p.id), weights=_WEIGHTS)
            for p in shown
        ),
        key=best_first,
    )  # fmt: skip
    page = [
        RankedPaper(paper_id=s.id, rank=rank, score=s.score, parts=s.parts)
        for rank, s in enumerate(ranked[offset : offset + limit], start=offset + 1)
    ]
    return page, len(ranked)
