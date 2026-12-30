"""Found papers into `discovery_papers` and `discovery_signals`, in bulk.

Stored rows take part in the grouping (`domain.identity.group`) like any found paper, so each
group ends as one row, and every id that is written belongs to that group alone: a unique
conflict cannot come up.

A group may hold two stored rows: a preprint and its published version came separately, and a
source now says they are one work. One row is kept: the delivered one (a digest shows it),
else the one with a reading candidate, else the oldest. The others hand over what they have
(`duplicates.absorb`) and go. When two were delivered both stay, because each belongs to a
digest; the kept one is updated and takes no id of the other.

A stored row keeps its title, authors and ids; a source fills blanks, adds list values, and
updates the venue and the links. A known field is never blanked. `is_survey` is left alone
once the paper was triaged.
"""

import dataclasses
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import Text, any_, bindparam, exists, func, or_, update
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlmodel import Session, col, select

from app.discovery.domain.identity import (
    MergedPaper,
    combine,
    group,
    identifying_title,
    preferred_doi,
    publication_date,
)
from app.discovery.domain.paper import FoundPaper, Signals
from app.discovery.infrastructure.duplicates import absorb
from app.discovery.infrastructure.http import web_url
from app.models import DiscoveryPaper, DiscoveryPick, DiscoverySignal
from app.papers.domain.works import MAX_ABSTRACT, MAX_DOI, MAX_TITLE, MAX_VENUE, title_key

MAX_ID = 40
_SIGNAL_FIELDS = ("upvotes", "stars", "citations", "citation_percentile")
_SIGNAL_BATCH = 2000  # rows per statement: Postgres takes 65,535 parameters


@dataclass(frozen=True, slots=True)
class Saved:
    found: int  # works, after merging
    new: int  # never stored before


@dataclass(frozen=True, slots=True)
class _Stored:
    id: uuid.UUID
    arxiv_id: str | None
    doi: str | None
    openalex_id: str | None
    title: str
    authors: list[str]
    abstract: str | None
    categories: list[str]
    topics: list[str]
    sources: list[str]
    published_on: date
    venue: str | None
    peer_reviewed: bool
    is_survey: bool
    pdf_url: str | None
    code_url: str | None
    project_url: str | None
    triage_version: str | None
    candidate_id: uuid.UUID | None
    first_seen_at: datetime
    delivered: bool


_COLUMNS = [f.name for f in dataclasses.fields(_Stored) if f.name != "delivered"]


def has_papers(session: Session) -> bool:
    return session.exec(select(DiscoveryPaper.id).limit(1)).first() is not None


def save(session: Session, found: Iterable[FoundPaper], observed_on: date) -> Saved:
    """Store what the sources found on `observed_on`. Does not commit. Repeatable: the same
    papers and day change nothing the second time."""
    papers = [clean for paper in found if (clean := _storable(paper)) is not None]
    stored = _load(session, papers)
    items: list[_Stored | FoundPaper] = [*stored, *papers]

    inserts: list[dict[str, Any]] = []
    updates: list[dict[str, Any]] = []
    signals: list[tuple[uuid.UUID, Mapping[str, Signals]]] = []
    works = 0
    for members in group(items):
        rows = [items[i] for i in members if i < len(stored)]
        new = [items[i] for i in members if i >= len(stored)]
        if not new:
            continue
        works += 1
        merged = combine([p for p in new if isinstance(p, FoundPaper)])
        known = sorted((r for r in rows if isinstance(r, _Stored)), key=_keep_first)
        if not known:
            values = _columns([], merged, [])
            inserts.append({"id": uuid.uuid4(), **values})
            signals.append((inserts[-1]["id"], merged.signals))
            continue
        kept, *others = known
        leaving = [r for r in others if not r.delivered and absorb(session, kept.id, r.id)]
        staying = [r for r in others if r not in leaving]
        values = _columns([kept, *leaving], merged, staying)
        if any(values[name] != getattr(kept, name) for name in values if name != "title_key"):
            updates.append({"id": kept.id, **values})
        if merged.abstract and not any(r.abstract for r in (kept, *leaving)):
            _forget_reading(session, kept.id)
        signals.append((kept.id, merged.signals))

    created: set[uuid.UUID] = set()
    if inserts:
        statement = (
            insert(DiscoveryPaper).on_conflict_do_nothing().returning(col(DiscoveryPaper.id))
        )
        created = set(session.scalars(statement, inserts))
    if updates:
        session.execute(update(DiscoveryPaper), updates)
    skipped = {row["id"] for row in inserts} - created  # another process stored it meanwhile
    _save_signals(session, [s for s in signals if s[0] not in skipped], observed_on)
    session.flush()
    session.expire_all()  # the statements above went past the identity map
    return Saved(found=works, new=len(created))


def _keep_first(row: _Stored) -> tuple[Any, ...]:
    return (not row.delivered, row.candidate_id is None, row.first_seen_at, row.id)


def _load(session: Session, papers: Sequence[FoundPaper]) -> list[_Stored]:
    """Stored rows that share an id or an identifying title with a found paper."""
    row = DiscoveryPaper
    wanted: list[tuple[Any, set[str | None]]] = [
        (row.arxiv_id, {p.arxiv_id for p in papers}),
        (row.doi, {p.doi for p in papers}),
        (row.openalex_id, {p.openalex_id for p in papers}),
        (row.title_key, {identifying_title(p.title) for p in papers}),
    ]
    matches = [
        col(column) == any_(bindparam(None, sorted(v for v in values if v), type_=ARRAY(Text)))
        for column, values in wanted
    ]
    delivered = exists().where(col(DiscoveryPick.paper_id) == col(row.id))
    statement = (
        select(*(getattr(row, name) for name in _COLUMNS), delivered)  # type: ignore[call-overload]
        .where(or_(*matches))
        .order_by(col(row.first_seen_at), col(row.id))
    )
    return [_Stored(*values) for values in session.exec(statement)]


def _columns(
    rows: Sequence[_Stored], found: MergedPaper, staying: Sequence[_Stored]
) -> dict[str, Any]:
    """The values of the kept row: `rows` is it and the ones leaving, best first."""
    title = rows[0].title if rows else found.title
    taken = {value for r in staying for value in (r.arxiv_id, r.doi, r.openalex_id) if value}
    triaged = next((r for r in rows if r.triage_version), None)
    described: list[_Stored | MergedPaper] = [*rows, found]

    def first(name: str, *, newest: bool = False) -> Any:
        order = [found, *rows] if newest else described
        return next((v for d in order if (v := getattr(d, name)) and v not in taken), None)

    def union(name: str) -> list[str]:
        return list(dict.fromkeys(v for d in described for v in getattr(d, name)))

    return {
        "arxiv_id": first("arxiv_id"),
        "doi": preferred_doi(d.doi for d in described if d.doi not in taken),
        "openalex_id": first("openalex_id"),
        "title": title,
        "title_key": title_key(title)[:MAX_TITLE],
        "authors": next((list(d.authors) for d in described if d.authors), []),
        "abstract": first("abstract"),
        "categories": union("categories"),
        "topics": union("topics"),
        "sources": union("sources"),
        "published_on": publication_date((d.sources, d.published_on) for d in described),
        "venue": first("venue", newest=True),
        "peer_reviewed": any(d.peer_reviewed for d in described),
        "is_survey": triaged.is_survey if triaged else any(d.is_survey for d in described),
        "pdf_url": first("pdf_url", newest=found.arxiv_id is not None),
        "code_url": first("code_url", newest=True),
        "project_url": first("project_url", newest=True),
    }


def _forget_reading(session: Session, paper_id: uuid.UUID) -> None:
    """The abstract has only now arrived: what was computed from the title alone is stale."""
    session.execute(
        update(DiscoveryPaper)
        .where(col(DiscoveryPaper.id) == paper_id)
        .values(
            embedding=None,
            embedding_model=None,
            topic_scores={},
            triage=None,
            triage_version=None,
        )
        .execution_options(synchronize_session=False)
    )


def _save_signals(
    session: Session,
    signals: Sequence[tuple[uuid.UUID, Mapping[str, Signals]]],
    observed_on: date,
) -> None:
    """The day's numbers; a second read of the day keeps what it does not give itself."""
    rows = [
        {"paper_id": paper_id, "source": source, "observed_on": observed_on}
        | {name: getattr(numbers, name) for name in _SIGNAL_FIELDS}
        for paper_id, by_source in signals
        for source, numbers in by_source.items()
        if numbers != Signals()
    ]
    for start in range(0, len(rows), _SIGNAL_BATCH):
        statement = insert(DiscoverySignal).values(rows[start : start + _SIGNAL_BATCH])
        session.execute(
            statement.on_conflict_do_update(
                index_elements=["paper_id", "source", "observed_on"],
                set_={
                    name: func.coalesce(statement.excluded[name], getattr(DiscoverySignal, name))
                    for name in _SIGNAL_FIELDS
                },
            )
        )


# --- what fits the columns ----------------------------------------------------------


def _storable(paper: FoundPaper) -> FoundPaper | None:
    """The paper as the columns can hold it; None when nothing is left of its title."""
    title = _prose(paper.title, MAX_TITLE)
    if not title:
        return None
    return dataclasses.replace(
        paper,
        title=title,
        arxiv_id=_whole(paper.arxiv_id, MAX_ID),
        doi=_whole(paper.doi, MAX_DOI),
        openalex_id=_whole(paper.openalex_id, MAX_ID),
        authors=tuple(name for a in paper.authors if (name := _prose(a, MAX_TITLE))),
        abstract=_prose(paper.abstract, MAX_ABSTRACT),
        venue=_prose(paper.venue, MAX_VENUE),
        pdf_url=web_url(paper.pdf_url),
        code_url=web_url(paper.code_url),
        project_url=web_url(paper.project_url),
    )


def _prose(text: str | None, limit: int) -> str | None:
    """Text cut to its column. Postgres takes no NUL, and UTF-8 no lone surrogate."""
    if not text:
        return None
    valid = text.replace("\x00", "").encode("utf-8", "ignore").decode()
    return valid.strip()[:limit].rstrip() or None


def _whole(value: str | None, limit: int) -> str | None:
    """An id kept whole or not at all: a cut one would name another work."""
    return value if value and len(value) <= limit and value.isprintable() else None
