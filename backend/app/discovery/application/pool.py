"""The papers a run or a view looks at: their facts, what already happened to them, and how
close they are to your topics and to papers you liked or dismissed.

A fortnight of arXiv is over ten thousand papers, so everything is read in a few queries per
thousand rows. An abstract is embedded once and compared with a topic once: the vector and
the score are kept on the row. Never all the vectors are in memory.

Nothing filters papers before they are embedded: for a paper nobody has noticed yet, the
embedding is the only evidence there is, and a cheap word filter would lose it unseen. A run
embeds at most `MAX_EMBEDDED` papers, the most noticed and the newest first. The rest are
counted as waiting, stay eligible, and are embedded by the next run.
"""

import hashlib
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, time
from itertools import batched
from typing import Any

from pydantic import ValidationError
from sqlalchemy import ColumnElement, and_, bindparam, or_, update
from sqlmodel import Session, col, select

from app.db.session import release
from app.discovery.application.views import latest_signals
from app.discovery.domain.eligibility import Standing, Window
from app.discovery.domain.focus import Focus, Gap, focuses
from app.discovery.domain.interests import Interests
from app.discovery.domain.paper import Grades, PaperFacts, Signals
from app.discovery.domain.scoring import Similarity, cosine, matching_topics
from app.discovery.domain.vocabulary import DiscoveryFeedbackKind
from app.models import DiscoveryFeedback, DiscoveryPaper, DiscoveryPick, DiscoverySignal
from app.papers.application.shelf import latest_ratings, load_shelf, watched
from app.papers.domain.shelf_index import ShelfIndex, ShelfPaper
from app.papers.domain.works import TITLE_MATCH, title_key
from app.retrieval.infrastructure.embedding import Embedder
from app.schemas.discovery import PaperGrades

MAX_EMBEDDED = 2000  # per run; about ten minutes of bge-small on a laptop CPU
EMBED_BATCH = 32  # also the unit a retry resumes from
MAX_ANCHORS = 50  # liked papers, and dismissed ones, a paper is compared with: the newest
_ROWS = 1000

_FACTS = (
    "id", "title", "published_on", "first_seen_at", "abstract", "authors", "categories",
    "topics", "sources", "venue", "peer_reviewed", "is_survey", "code_url", "triage",
    "arxiv_id",
)  # fmt: skip
_IDENTITY = ("id", "arxiv_id", "doi", "openalex_id", "title", "title_key", "published_on")

Vector = Sequence[float]


@dataclass(frozen=True, slots=True)
class Anchors:
    """What papers are compared with. A paper is never compared with itself."""

    # By the name of a topic, a goal or a gap (`domain.focus`) → its key in `topic_scores`.
    topic_keys: Mapping[str, str] = field(default_factory=dict)
    topics: Mapping[str, Vector] = field(default_factory=dict)  # empty: stored scores only
    liked: Sequence[tuple[uuid.UUID, Vector]] = ()
    dismissed: Sequence[tuple[uuid.UUID, Vector]] = ()


def topic_keys(wanted: Iterable[Focus]) -> dict[str, str]:
    """A focus whose words change gets another key, so its old scores are never used."""
    return {f.name: hashlib.sha256(f.text.encode()).hexdigest()[:16] for f in wanted}


# --- Facts ---------------------------------------------------------------------------


def new_papers(window: Window) -> ColumnElement[bool]:
    """Published or first seen in the window; `why_out` decides which of the latter count."""
    seen_since = datetime.combine(window.new_since, time.min).astimezone()
    return or_(
        col(DiscoveryPaper.published_on) >= window.new_since,
        and_(
            col(DiscoveryPaper.first_seen_at) >= seen_since,
            col(DiscoveryPaper.published_on) >= window.late_since,
        ),
    )


def proven_papers(window: Window) -> ColumnElement[bool]:
    """Papers of the period whose citations are known: a small part of all papers seen."""
    counted = select(DiscoverySignal.paper_id).where(col(DiscoverySignal.citations).is_not(None))
    return and_(
        col(DiscoveryPaper.published_on) >= window.proven_since,
        col(DiscoveryPaper.id).in_(counted),
    )


def load_facts(session: Session, where: ColumnElement[bool]) -> list[PaperFacts]:
    """The matching papers with the newest number known for each signal; no embeddings."""
    columns = [getattr(DiscoveryPaper, name) for name in _FACTS]
    query = select(*columns).where(where).order_by(col(DiscoveryPaper.id))
    out: list[PaperFacts] = []
    for rows in batched(session.exec(query).all(), _ROWS):
        signals = latest_signals(session, [row.id for row in rows])
        out += [_facts(row, signals.get(row.id, {})) for row in rows]
    return out


def _facts(row: Any, signals: Mapping[str, Any]) -> PaperFacts:
    return PaperFacts(
        id=row.id,
        title=row.title,
        published_on=row.published_on,
        first_seen_on=row.first_seen_at.astimezone().date(),
        abstract=row.abstract,
        authors=tuple(row.authors),
        categories=tuple(row.categories),
        topics=tuple(row.topics),
        sources=tuple(row.sources),
        venue=row.venue,
        peer_reviewed=row.peer_reviewed,
        on_arxiv=row.arxiv_id is not None,
        is_survey=row.is_survey,
        has_code=bool(row.code_url),
        signals=Signals(**signals),
        grades=_grades(row.triage),
    )


def _grades(triage: dict[str, Any] | None) -> Grades | None:
    if not triage:
        return None
    try:
        grades = PaperGrades.model_validate(triage)
    except ValidationError:  # an old shape: as if not graded
        return None
    return Grades(**grades.model_dump(), is_survey=bool(triage.get("is_survey")))


# --- What already happened -----------------------------------------------------------


def standings(session: Session, where: ColumnElement[bool]) -> Callable[[uuid.UUID], Standing]:
    """Delivered, dismissed or on the shelf, for the papers that match."""
    delivered, dismissed = settled(session)
    shelved = _on_shelf(session, where)
    return lambda i: Standing(
        delivered=i in delivered, on_shelf=i in shelved, dismissed=i in dismissed
    )


def settled(session: Session) -> tuple[set[uuid.UUID], set[uuid.UUID]]:
    """Every delivered and every dismissed paper."""
    dismissed = select(DiscoveryFeedback.paper_id).where(
        DiscoveryFeedback.kind == DiscoveryFeedbackKind.DISMISS
    )
    return set(session.exec(select(DiscoveryPick.paper_id))), set(session.exec(dismissed))


def _on_shelf(session: Session, where: ColumnElement[bool]) -> set[uuid.UUID]:
    """Papers on the shelf, or on their way there (Deep read made them a candidate)."""
    sent = select(DiscoveryPaper.id).where(where, col(DiscoveryPaper.candidate_id).is_not(None))
    found = set(session.exec(sent))
    shelf = load_shelf(session)
    if not shelf.papers:
        return found
    titles = [(p, key, Counter(key)) for p in shelf.papers if (key := title_key(p.title))]
    columns = [getattr(DiscoveryPaper, name) for name in _IDENTITY]
    for row in session.exec(select(*columns).where(where)):
        ids = {"openalex_id": row.openalex_id, "doi": row.doi, "arxiv_id": row.arxiv_id}
        near = ShelfIndex(papers=_similar_titles(row.title_key, titles))
        if shelf.match(**ids) or near.match(title=row.title, year=row.published_on.year):
            found.add(row.id)
    return found


def _similar_titles(
    key: str, titles: Sequence[tuple[ShelfPaper, str, Counter[str]]]
) -> tuple[ShelfPaper, ...]:
    """Shelf papers whose title may match. Comparing every title with every paper would take
    minutes; two titles cannot be more alike than the letters they share allow."""
    out, letters = [], None
    for paper, other, counted in titles:
        needed = TITLE_MATCH * (len(key) + len(other)) / 2
        if min(len(key), len(other)) < needed:
            continue
        letters = letters or Counter(key)
        if (letters & counted).total() >= needed:
            out.append(paper)
    return tuple(out)


# --- Embeddings ----------------------------------------------------------------------


def embed_missing(
    session: Session,
    embedder: Embedder,
    papers: Iterable[PaperFacts],
    *,
    report: Callable[[int, int], None] | None = None,
) -> int:
    """Embed and store the papers that have no vector of this model yet; returns how many are
    left for the next run. Commits per batch, and holds no transaction while embedding.
    `report(done, total)` is called before the first batch and after each."""
    model = embedder.model_id
    wanted = {p.id: p for p in papers}
    known = select(DiscoveryPaper.id).where(
        DiscoveryPaper.embedding_model == model, col(DiscoveryPaper.embedding).is_not(None)
    )
    before = len(wanted)
    for paper_id in session.exec(known):
        wanted.pop(paper_id, None)
    done = before - len(wanted)  # embedded by an earlier run, or before a restart
    ordered = sorted(
        wanted.values(),
        key=lambda p: (-_noticed(p), -p.published_on.toordinal(), str(p.id)),
    )
    # Texts of one length together: a batch is padded to its longest.
    queue = sorted(ordered[:MAX_EMBEDDED], key=lambda p: (len(p.abstract or ""), str(p.id)))
    total = done + len(queue)
    release(session)
    if report:
        report(done, total)
    for batch in batched(queue, EMBED_BATCH):
        release(session)
        vectors = embedder.dense([_text(p.title, p.abstract) for p in batch])
        _store(
            session,
            {
                p.id: {"embedding": v, "embedding_model": model, "topic_scores": {}}
                for p, v in zip(batch, vectors, strict=True)
            },
        )
        release(session)
        done += len(batch)
        if report:
            report(done, total)
    release(session)
    return len(ordered) - len(queue)


def _store(session: Session, changes: Mapping[uuid.UUID, dict[str, Any]]) -> None:
    """Set these columns per paper. A row that is gone, merged into its duplicate, is skipped:
    the ORM's own bulk update would fail the whole run for it."""
    if not changes:
        return
    names = next(iter(changes.values()))
    table = DiscoveryPaper.__table__  # type: ignore[attr-defined]
    statement = (
        update(table)
        .where(table.c.id == bindparam("paper"))
        .values({name: bindparam(f"new_{name}", type_=table.c[name].type) for name in names})
    )
    rows = [
        {"paper": paper_id, **{f"new_{name}": value for name, value in values.items()}}
        for paper_id, values in changes.items()
    ]
    session.connection().execute(statement, rows)


def _noticed(paper: PaperFacts) -> int:
    signals = paper.signals
    return max(signals.citations or 0, signals.upvotes or 0, signals.stars or 0)


def _text(title: str, abstract: str | None) -> str:
    return f"{title}. {abstract or ''}".strip()


def vectors_of(
    session: Session, paper_ids: Iterable[uuid.UUID], model: str
) -> dict[uuid.UUID, Vector]:
    """The stored vectors of this model; papers without one are left out."""
    query = select(DiscoveryPaper.id, DiscoveryPaper.embedding).where(
        col(DiscoveryPaper.id).in_(list(paper_ids)),
        DiscoveryPaper.embedding_model == model,
        col(DiscoveryPaper.embedding).is_not(None),
    )
    return {paper_id: vector for paper_id, vector in session.exec(query) if vector}


def compare(
    session: Session, papers: Sequence[PaperFacts], anchors: Anchors, model: str
) -> dict[uuid.UUID, Similarity]:
    """Similarities of every paper that has a vector. Topic scores are read from the row and
    only the missing ones are computed, and stored for next time; the caller commits."""

    def nearest(paper_id: uuid.UUID, vector: Vector | None, to: Sequence[Any]) -> float | None:
        if vector is None:
            return None
        return max((cosine(vector, v) for i, v in to if i != paper_id), default=None)

    taste = bool(anchors.liked or anchors.dismissed)
    out: dict[uuid.UUID, Similarity] = {}
    for batch in batched(papers, _ROWS):
        stored = _topic_scores(session, [p.id for p in batch], anchors.topic_keys, model)
        missing = {i for i, known in stored.items() if anchors.topics.keys() - known.keys()}
        vectors = vectors_of(session, stored if taste else missing, model)
        changes = {}
        for paper_id, known in stored.items():
            vector = vectors.get(paper_id)
            if paper_id in missing and vector is not None:
                known |= {t: cosine(vector, v) for t, v in anchors.topics.items() if t not in known}
                scores = {anchors.topic_keys[t]: round(score, 5) for t, score in known.items()}
                changes[paper_id] = {"topic_scores": scores}
            out[paper_id] = Similarity(
                topics=known,
                liked=nearest(paper_id, vector, anchors.liked),
                dismissed=nearest(paper_id, vector, anchors.dismissed),
            )
        _store(session, changes)
    return out


def _topic_scores(
    session: Session, paper_ids: Sequence[uuid.UUID], keys: Mapping[str, str], model: str
) -> dict[uuid.UUID, dict[str, float]]:
    """Per paper with a vector of this model, its known scores by topic name."""
    query = select(DiscoveryPaper.id, DiscoveryPaper.topic_scores).where(
        col(DiscoveryPaper.id).in_(paper_ids),
        DiscoveryPaper.embedding_model == model,
        col(DiscoveryPaper.embedding).is_not(None),
    )
    return {
        paper_id: {name: scores[key] for name, key in keys.items() if key in scores}
        for paper_id, scores in session.exec(query)
    }


def assign_topics(
    session: Session,
    papers: Iterable[PaperFacts],
    similar: Mapping[uuid.UUID, Similarity],
    interests: Interests,
) -> None:
    """Add the topics each paper matches to those a source gave it. Goals and gaps come and go,
    so they do not label a paper. Commits."""
    topics = {t.name for t in interests.topics}
    changes = {}
    for paper in papers:
        matches = matching_topics(similar[paper.id]) if paper.id in similar else []
        if added := [t for t in matches if t in topics and t not in paper.topics]:
            changes[paper.id] = {"topics": [*paper.topics, *added]}
    _store(session, changes)
    release(session)


# --- Your taste ----------------------------------------------------------------------


def feedback_ids(session: Session) -> tuple[list[uuid.UUID], list[uuid.UUID]]:
    """Papers you saved or asked for more like, and papers you dismissed, newest first."""
    liked: dict[uuid.UUID, None] = {}
    dismissed: dict[uuid.UUID, None] = {}
    newest = (col(DiscoveryFeedback.created_at).desc(), col(DiscoveryFeedback.paper_id))
    for row in session.exec(select(DiscoveryFeedback).order_by(*newest)):
        (dismissed if row.kind is DiscoveryFeedbackKind.DISMISS else liked)[row.paper_id] = None
    return list(liked)[:MAX_ANCHORS], list(dismissed)[:MAX_ANCHORS]


def load_anchors(
    session: Session, embedder: Embedder, interests: Interests, gaps: Sequence[Gap] = ()
) -> Anchors:
    """Embed your topics, goals and gaps, and the shelf papers you rated 4 or more; read the
    rest."""
    liked, dismissed = feedback_ids(session)
    rated = load_facts(session, col(DiscoveryPaper.id).in_([*liked, *dismissed]))
    shelf = load_shelf(session)
    loved = [p for d in watched(latest_ratings(session)) if (p := shelf.by_id(d)) is not None]
    loved = loved[:MAX_ANCHORS]
    embed_missing(session, embedder, rated)  # ends with the session released

    wanted = focuses(interests, gaps)
    texts = [f.text for f in wanted] + [_text(p.title, p.abstract) for p in loved]
    embedded = embedder.dense(texts)
    count = len(wanted)
    vectors = vectors_of(session, [*liked, *dismissed], embedder.model_id)
    return Anchors(
        topic_keys=topic_keys(wanted),
        topics={f.name: v for f, v in zip(wanted, embedded[:count], strict=True)},
        liked=[
            *((i, vectors[i]) for i in liked if i in vectors),
            *((p.document_id, v) for p, v in zip(loved, embedded[count:], strict=True)),
        ],
        dismissed=[(i, vectors[i]) for i in dismissed if i in vectors],
    )


def stored_anchors(session: Session, interests: Interests) -> tuple[Anchors, str | None]:
    """Your topics, goals and taste as far as papers were already compared with them, and by which
    model: for a request, which must not load one."""
    model = session.exec(
        select(DiscoveryPaper.embedding_model)
        .where(col(DiscoveryPaper.embedding).is_not(None))
        .order_by(col(DiscoveryPaper.updated_at).desc())
        .limit(1)
    ).first()
    if model is None:
        return Anchors(), None
    liked, dismissed = feedback_ids(session)
    vectors = vectors_of(session, [*liked, *dismissed], model)
    return Anchors(
        topic_keys=topic_keys(focuses(interests)),
        liked=[(i, vectors[i]) for i in liked if i in vectors],
        dismissed=[(i, vectors[i]) for i in dismissed if i in vectors],
    ), model
