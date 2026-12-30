"""A vector for each paper found, kept so that it is worked out once."""

import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from itertools import batched
from typing import Any

from sqlalchemy import bindparam, update
from sqlmodel import Session, col, select

from app.db.session import release
from app.discovery.domain.paper import PaperFacts
from app.models import DiscoveryPaper
from app.retrieval.infrastructure.embedding import Embedder

MAX_EMBEDDED = 2000  # per run; about ten minutes of bge-small on a laptop CPU

EMBED_BATCH = 32  # also the unit a retry resumes from

Vector = Sequence[float]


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
        vectors = embedder.dense([paper_text(p.title, p.abstract) for p in batch])
        save_columns(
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


def save_columns(session: Session, changes: Mapping[uuid.UUID, dict[str, Any]]) -> None:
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


def paper_text(title: str, abstract: str | None) -> str:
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
