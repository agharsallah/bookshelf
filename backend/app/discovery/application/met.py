"""What you met on Discover, for the library's search (docs/DISCOVERY.md §12): papers delivered,
saved or explained, by their words, by the words of their explanations, and by meaning.

`find` searches every paper ever seen; this one only what you may remember, and it wants a good
match: its hits stand next to those of your books, and answers are written from them.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import text
from sqlmodel import Session, col, select

from app.db.sql import WORD_SHARE
from app.discovery.application.find import MAX_MET, RRF, by_meaning, met_papers
from app.discovery.application.reports import OVERVIEW, open_reports
from app.models import DiscoveryExplanation, DiscoveryPaper
from app.retrieval.infrastructure.embedding import Embedder

ENOUGH_WORDS = 0.6  # of the question's words must be there; meaning finds the rest

_PAPERS = f"""
    select p.id from discovery_papers p
    where p.id = any(:met) and {WORD_SHARE.format(words="p.words")} >= :enough
    order by {WORD_SHARE.format(words="p.words")} desc,
      ts_rank(p.words, plainto_tsquery('english', :q), 1) desc, p.id
    limit :cap
"""  # noqa: S608  (constant fragments)
_EXPLANATIONS = f"""
    select e.id, e.paper_id from discovery_explanations e
    where {WORD_SHARE.format(words="e.words")} >= :enough
    order by {WORD_SHARE.format(words="e.words")} desc, e.created_at desc, e.id
    limit :cap
"""  # noqa: S608


@dataclass(frozen=True, slots=True)
class MetPaper:
    paper: DiscoveryPaper
    explanations: Sequence[DiscoveryExplanation]  # the matching ones, without reported ones
    overview_ok: bool  # there is one, and you did not mark it as wrong


def search_met(
    session: Session, q: str, *, embedder: Embedder, limit: int, every_word: bool = False
) -> list[MetPaper]:
    """The best `limit` papers for `q`. `every_word`: only by words, and all of them."""
    met = met_papers(session, "all")[:MAX_MET]
    if not met:
        return []
    params = {"q": q, "met": met, "enough": 1.0 if every_word else ENOUGH_WORDS, "cap": 4 * limit}
    words = [row[0] for row in session.execute(text(_PAPERS), params)]
    explained: dict[uuid.UUID, list[uuid.UUID]] = {}
    for made_id, paper_id in session.execute(text(_EXPLANATIONS), params):
        explained.setdefault(paper_id, []).append(made_id)
    meaning = [] if every_word else by_meaning(session, q, (), met, embedder)[: 4 * limit]
    score: dict[uuid.UUID, float] = {}
    for ranking in (words, list(explained), meaning):
        for rank, paper_id in enumerate(ranking):
            score[paper_id] = score.get(paper_id, 0.0) + 1 / (RRF + rank)
    best = sorted(score, key=lambda i: (-score[i], str(i)))[:limit]
    return _load(session, best, explained)


def _load(
    session: Session, ids: Sequence[uuid.UUID], explained: dict[uuid.UUID, list[uuid.UUID]]
) -> list[MetPaper]:
    papers = {
        p.id: p for p in session.exec(select(DiscoveryPaper).where(col(DiscoveryPaper.id).in_(ids)))
    }
    wanted = [made for i in ids for made in explained.get(i, [])]
    made = {
        e.id: e
        for e in session.exec(
            select(DiscoveryExplanation).where(col(DiscoveryExplanation.id).in_(wanted))
        )
    }
    wrong = {
        (paper_id, row.source_key)
        for paper_id, rows in open_reports(session, ids).items()
        for row in rows
    }
    return [
        MetPaper(
            paper=papers[i],
            explanations=[
                made[e] for e in explained.get(i, []) if e in made and (i, str(e)) not in wrong
            ],
            overview_ok=papers[i].overview is not None and (i, OVERVIEW) not in wrong,
        )
        for i in ids
        if i in papers
    ]
