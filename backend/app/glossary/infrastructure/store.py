"""The stored glossary: one row per word, whatever it is called, and who uses it."""

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, delete, select

from app.glossary.domain.checks import names_of
from app.glossary.domain.names import Finder, key, spellings
from app.glossary.domain.paper_texts import PaperTexts
from app.models import GlossaryReading, GlossaryTerm, GlossaryUse
from app.models._columns import utcnow
from app.shared.errors import NotFoundError

# Two jobs must not add the same word at once under two of its names.
_LOCK = 0x676C6F73  # "glos"


def terms(session: Session) -> Sequence[GlossaryTerm]:
    return session.exec(select(GlossaryTerm).order_by(col(GlossaryTerm.key))).all()


def get_term(session: Session, term_key: str) -> GlossaryTerm:
    row = session.exec(select(GlossaryTerm).where(GlossaryTerm.key == term_key)).first()
    if row is None:
        raise NotFoundError(f"The glossary has no word {term_key!r}.")
    return row


def finder(rows: Iterable[GlossaryTerm]) -> Finder[GlossaryTerm]:
    return Finder({name: row for row in rows for name in row.names})


def _same_word(rows: Iterable[GlossaryTerm], names: Collection[str]) -> GlossaryTerm | None:
    """The row that is this word: its own name is among `names`, or the word's own name (the
    first) is among the row's. A shared abbreviation alone is not enough: AP is both "average
    precision" and "access point"."""
    keys = [key(n) for n in names]
    return next(
        (r for r in rows if r.key in keys or keys[0] in {key(n) for n in r.names}),
        None,
    )


def add(session: Session, words: Iterable[Mapping[str, Any]], *, version: str) -> int:
    """Store the words the glossary lacks; a word it has only gains its new spellings.
    Returns how many are new. The caller commits."""
    session.execute(text("select pg_advisory_xact_lock(:key)"), {"key": _LOCK})
    rows = list(terms(session))
    taken = {key(name) for row in rows for name in row.names}
    added = 0
    for word in words:
        names = names_of(word)
        if not names:
            continue
        free = [n for n in names if key(n) not in taken]
        row = _same_word(rows, names)
        if row is not None:
            row.names = spellings([*row.names, *free])
        else:
            row = GlossaryTerm(
                key=key(names[0]),
                term=names[0],
                names=free,
                meaning=word["meaning"].strip(),
                example=word["example"].strip(),
                version=version,
            )
            rows.append(row)
            added += 1
        taken |= {key(n) for n in free}
        session.add(row)
    session.flush()
    return added


def unread(session: Session, papers: Iterable[PaperTexts]) -> list[PaperTexts]:
    """The papers never read for hard words, or whose texts changed since."""
    rows = session.exec(select(GlossaryReading)).all()
    read = {row.paper_id or row.document_id: row.text_hash for row in rows}
    return [p for p in papers if read.get(p.id) != p.hash]


def mark_read(session: Session, papers: Iterable[PaperTexts], *, version: str) -> None:
    table = GlossaryReading.__table__  # type: ignore[attr-defined]
    for paper in papers:
        fresh = {"text_hash": paper.hash, "version": version, "read_at": utcnow()}
        session.execute(
            insert(table)
            .values(
                id=uuid.uuid4(), paper_id=paper.paper_id, document_id=paper.document_id, **fresh
            )
            .on_conflict_do_update(
                index_elements=["paper_id" if paper.paper_id else "document_id"], set_=fresh
            )
        )


def link_uses(session: Session, papers: Iterable[PaperTexts]) -> None:
    """Work out again which read papers use which words: a word found in one paper is often in
    others read before it."""
    readings = {
        row.paper_id or row.document_id: row.id
        for row in session.exec(select(GlossaryReading)).all()
    }
    find = finder(terms(session)).find
    session.exec(delete(GlossaryUse))
    session.add_all(
        GlossaryUse(term_id=term_id, reading_id=readings[paper.id])
        for paper in papers
        if paper.id in readings
        for term_id in {row.id for row in find(paper.body)}
    )
