"""Find a paper again (docs/DISCOVERY.md §11): by its words, and by what it is about.

Words are looked up in every paper seen. Meaning is compared only for the papers those words
found and for the ones you met (delivered, saved, explained): few enough to compare in a request,
and the ones you are likely to look for in other words than theirs. The two rankings are merged by
rank, so their scores never have to be on one scale.
"""

import logging
import uuid
from collections.abc import Sequence

from sqlalchemy import text
from sqlmodel import Session, col, select

from app.discovery.application.paper_vectors import vectors_of
from app.discovery.application.views import papers_public
from app.discovery.domain.scoring import cosine
from app.models import DiscoveryPaper
from app.retrieval.infrastructure.embedding import Embedder
from app.schemas.discovery_learning import FoundPaper, Match, Within

logger = logging.getLogger(__name__)

BY_WORDS = 200  # papers the words may bring in
MAX_MET = 2000  # papers you met whose meaning is compared: the newest
# A paper none of whose words match must be at least this close: about what puts one on a topic.
CLOSE = 0.65
RRF = 60  # the usual constant of reciprocal rank fusion

_MET = {
    "digests": "select paper_id, created_at as at from discovery_picks",
    "saved": "select paper_id, created_at as at from discovery_feedback where kind = 'save'",
    "all": """
        select paper_id, created_at as at from discovery_picks
        union all select paper_id, created_at from discovery_feedback where kind = 'save'
        union all select paper_id, created_at from discovery_explanations
    """,
}
# Any of the words, not all: the ranking puts papers with more of them, and rarer places, first.
_WORDS = """
    with asked as (
      select replace(plainto_tsquery('english', :q)::text, '&', '|')::tsquery as q
    )
    select p.id from discovery_papers p, asked
    where p.words @@ asked.q and (:everything or p.id = any(:met))
    order by ts_rank(p.words, asked.q, 1) desc, p.published_on desc, p.id
    limit :cap
"""


def find(
    session: Session,
    q: str,
    within: Within,
    *,
    embedder: Embedder,
    limit: int,
    offset: int,
) -> tuple[list[FoundPaper], int]:
    """Papers for `q`, best first; without words, the ones you met, newest first."""
    met = met_papers(session, "digests" if not q and within == "all" else within)
    if not q:
        return _shown(session, met[offset : offset + limit], {}), len(met)
    words = _by_words(session, q, None if within == "all" else met)
    meaning = by_meaning(session, q, words, met[:MAX_MET], embedder)
    score: dict[uuid.UUID, float] = {}
    for ranking in (words, meaning):
        for rank, paper_id in enumerate(ranking):
            score[paper_id] = score.get(paper_id, 0.0) + 1 / (RRF + rank)
    ordered = sorted(score, key=lambda i: (-score[i], str(i)))
    in_words, in_meaning = set(words), set(meaning)
    matches = {i: (i in in_words, i in in_meaning) for i in ordered}
    return _shown(session, ordered[offset : offset + limit], matches), len(ordered)


def met_papers(session: Session, within: Within) -> list[uuid.UUID]:
    query = (
        f"select paper_id from ({_MET[within]}) m group by paper_id order by max(at) desc, paper_id"  # noqa: S608  (constant fragments)
    )
    return [row[0] for row in session.execute(text(query))]


def _by_words(session: Session, q: str, only: Sequence[uuid.UUID] | None) -> list[uuid.UUID]:
    params = {"q": q, "everything": only is None, "met": list(only or []), "cap": BY_WORDS}
    return [row[0] for row in session.execute(text(_WORDS), params)]


def by_meaning(
    session: Session,
    q: str,
    words: Sequence[uuid.UUID],
    met: Sequence[uuid.UUID],
    embedder: Embedder,
) -> list[uuid.UUID]:
    """Closest first. Without a model that loads, the words have to do."""
    try:
        wanted = embedder.dense_query(q)
    except Exception:
        logger.warning("Papers are searched by words only: the model is away", exc_info=True)
        return []
    vectors = vectors_of(session, {*words, *met}, embedder.model_id)
    close = {i: cosine(wanted, vector) for i, vector in vectors.items()}
    return sorted((i for i, c in close.items() if c >= CLOSE), key=lambda i: (-close[i], str(i)))


def _shown(
    session: Session,
    ids: Sequence[uuid.UUID],
    matches: dict[uuid.UUID, tuple[bool, bool]],
) -> list[FoundPaper]:
    rows = session.exec(select(DiscoveryPaper).where(col(DiscoveryPaper.id).in_(ids))).all()
    public = papers_public(session, rows)
    out = []
    for i in ids:
        by_words, by_meaning = matches.get(i, (False, False))
        match: Match | None = None
        if by_words or by_meaning:
            match = "both" if by_words and by_meaning else "words" if by_words else "meaning"
        out.append(FoundPaper(paper=public[i], match=match))
    return out
