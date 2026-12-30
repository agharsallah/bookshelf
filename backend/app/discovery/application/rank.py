"""`discovery_rank`: from the papers collected to the picks of a digest (docs/DISCOVERY.md §5).

    eligible papers per track → compare with your topics and taste → score without grades
      → the best 40 → triage-papers → score again → select → picks

The picks, the counts, the shortlist and the move to the next stage are one commit, made
while holding the run's row, so a repeated job finds the stage already past. A paper another
run delivered in the meantime gives its place to the next best.
"""

import uuid
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, delete, select

from app.db.session import release
from app.discovery.application import pool, runs
from app.discovery.application.activity import Activity
from app.discovery.application.gaps import open_gaps
from app.discovery.application.paper_vectors import embed_missing, vectors_of
from app.discovery.application.triage import triage
from app.discovery.domain import selection
from app.discovery.domain.eligibility import FIRST_RUN_DAYS, NEW_DAYS, Out, Window, why_out
from app.discovery.domain.explain import explain
from app.discovery.domain.interests import Interests
from app.discovery.domain.paper import PaperFacts
from app.discovery.domain.scoring import PoolStats, Scored, score
from app.discovery.domain.vocabulary import DiscoveryStage, DiscoveryTrack
from app.distillation.application.model_runner import ModelRunner
from app.models import DiscoveryPaper, DiscoveryPick, DiscoveryRun
from app.retrieval.infrastructure.embedding import Embedder

WAITING = "waiting"  # in `counts.rejected`: not compared yet, over the limit of one run


@dataclass(frozen=True, slots=True)
class _Track:
    eligible: list[PaperFacts]
    stats: PoolStats


def run_rank(
    session: Session, run: DiscoveryRun, *, embedder: Embedder, runner: ModelRunner
) -> tuple[dict[str, Any], int | None]:
    interests = Interests.model_validate(run.interests)
    quotas = selection.Quotas(
        interests.new_per_run, interests.proven_per_run, wildcard=interests.wildcard
    )
    window = Window(
        today=run.run_date,
        new_days=NEW_DAYS if _has_finished_run(session, run) else FIRST_RUN_DAYS,
        proven_months=interests.proven_months,
    )
    activity = Activity(run, DiscoveryStage.RANK)
    activity.step("filtering", total=run.counts.get("found"))
    tracks, rejected = _eligible(session, interests, quotas, window)
    papers = {p.id: p for track in tracks.values() for p in track.eligible}

    release(session)
    activity.counted({"eligible": len(papers), "rejected": rejected})
    activity.step("comparing", detail="Your topics")
    anchors = pool.load_anchors(session, embedder, interests, open_gaps(session))

    def compared(done: int, total: int) -> None:
        if (step := activity.current) and step["total"] == total:
            activity.advance(done)
        else:
            activity.step("comparing", done=done, total=total)

    waiting = embed_missing(session, embedder, papers.values(), report=compared)
    similar = pool.compare(session, list(papers.values()), anchors, embedder.model_id)
    pool.assign_topics(session, papers.values(), similar, interests)

    def scored(facts: Mapping[uuid.UUID, PaperFacts]) -> list[Scored]:
        return [
            score(
                facts[paper.id],
                name,
                interests,
                track.stats,
                today=window.today,
                similarity=similar[paper.id],
            )
            for name, track in tracks.items()
            for paper in track.eligible
            if paper.id in facts
        ]

    # Grades of an earlier run are left out: having been graded before is not an advantage.
    # A paper that waits for its embedding is out: nobody can tell yet if it is on your topics.
    ungraded = {i: replace(papers[i], grades=None) for i in similar}
    best = selection.worth_grading(scored(ungraded), quotas)
    tokens = _grade(session, best, interests, runner, activity)
    activity.step("choosing", total=len(best))
    graded = _reload(session, best, embedder.model_id)
    counts = {
        "eligible": len(similar),
        "triaged": sum(p.grades is not None for p in graded.values()),
        "rejected": {**rejected, **({WAITING: waiting} if waiting else {})},
    }
    return _save(session, run, scored(graded), quotas, counts), tokens


def _has_finished_run(session: Session, run: DiscoveryRun) -> bool:
    finished = select(DiscoveryRun.id).where(
        DiscoveryRun.stage == DiscoveryStage.DONE, DiscoveryRun.id != run.id
    )
    return session.exec(finished.limit(1)).first() is not None


def _eligible(
    session: Session, interests: Interests, quotas: selection.Quotas, window: Window
) -> tuple[dict[DiscoveryTrack, _Track], dict[str, int]]:
    """The papers each track may pick, and how many are out of every track, by reason.

    Numbers are judged against all papers loaded, delivered ones included, so "Find more"
    judges a paper as the first digest of the day did."""
    tracks: dict[DiscoveryTrack, _Track] = {}
    reasons: dict[uuid.UUID, Out] = {}
    for name, where in (
        (DiscoveryTrack.NEW, pool.new_papers(window)),
        (DiscoveryTrack.PROVEN, pool.proven_papers(window)),
    ):
        if not quotas.of(name):
            continue
        papers = pool.load_facts(session, where)
        standing = pool.standings(session, where)
        eligible = []
        for paper in papers:
            reason = why_out(
                paper, name, standing(paper.id), window, blocked=interests.block_keywords
            )
            if reason is None:
                eligible.append(paper)
            else:
                reasons[paper.id] = reason
        tracks[name] = _Track(eligible, PoolStats.of(papers, window.today))
    kept = {p.id for track in tracks.values() for p in track.eligible}
    counts = Counter(reason.value for i, reason in reasons.items() if i not in kept)
    return tracks, dict(sorted(counts.items()))


def _grade(
    session: Session,
    paper_ids: Collection[uuid.UUID],
    interests: Interests,
    runner: ModelRunner,
    activity: Activity,
) -> int | None:
    if not paper_ids:
        return None
    query = select(DiscoveryPaper).where(col(DiscoveryPaper.id).in_(paper_ids))
    papers = session.exec(query.order_by(col(DiscoveryPaper.id))).all()
    return triage(session, papers, interests, runner=runner, activity=activity)


def _reload(
    session: Session, paper_ids: Collection[uuid.UUID], model: str
) -> dict[uuid.UUID, PaperFacts]:
    """The shortlisted papers with their grades and vectors."""
    vectors = vectors_of(session, paper_ids, model)
    papers = pool.load_facts(session, col(DiscoveryPaper.id).in_(paper_ids))
    return {
        p.id: replace(p, embedding=tuple(vectors[p.id])) if p.id in vectors else p for p in papers
    }


def _save(
    session: Session,
    run: DiscoveryRun,
    scored: Sequence[Scored],
    quotas: selection.Quotas,
    counts: Mapping[str, Any],
) -> dict[str, Any]:
    if not runs.hold(session, run, DiscoveryStage.RANK):
        return dict(runs.PAST)
    delivered, dismissed = pool.settled(session)  # grading took minutes: look again
    gone = delivered | dismissed
    while True:
        chosen = selection.select([s for s in scored if s.id not in gone], quotas)
        lost = _insert(session, run, chosen.picks)
        if not lost:
            break
        session.exec(delete(DiscoveryPick).where(col(DiscoveryPick.run_id) == run.id))
        gone |= lost
    run.counts = {**run.counts, **counts, "picked": len(chosen.picks)}
    run.shortlist = [
        {
            "paper_id": str(p.scored.id),
            "title": p.scored.facts.title,
            "track": p.scored.track.value,
            "score": p.scored.score,
            "reason": p.reason,
        }
        for p in chosen.passed[: selection.SHORTLIST]
    ]
    result = {k: run.counts[k] for k in ("eligible", "triaged", "picked")}
    runs.advance(session, run, DiscoveryStage.WRITE)
    return result


def _insert(session: Session, run: DiscoveryRun, picks: Sequence[selection.Pick]) -> set[uuid.UUID]:
    """Store the picks; returns the papers another run delivered first."""
    if not picks:
        return set()
    rows = [
        {
            "run_id": run.id,
            "paper_id": pick.scored.id,
            "track": pick.scored.track,
            "position": position,
            "wildcard": pick.wildcard,
            "score": pick.scored.score,
            "score_parts": pick.scored.parts,
            "why": explain(pick.scored, today=run.run_date, wildcard=pick.wildcard),
        }
        for position, pick in enumerate(picks)
    ]
    rows.sort(key=lambda row: str(row["paper_id"]))  # one lock order for all runs
    statement = (
        insert(DiscoveryPick)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["paper_id"])
        .returning(col(DiscoveryPick.paper_id))
    )
    stored = set(session.execute(statement).scalars())
    return {pick.scored.id for pick in picks} - stored
