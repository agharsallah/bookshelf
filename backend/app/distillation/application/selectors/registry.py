"""Named input selectors (skills/README.md): the exact JSON a skill receives.

A selector is deterministic: the same database state yields the same inputs and so the
same `input_hash`. Prior artifacts are read with the §7 draft-vs-approved rule (latest
approved, else latest non-rejected) via `artifacts.preferred`, and low-confidence element
explanations stay out of `figures` until a human approves them.
"""

import uuid
from collections.abc import Callable
from pathlib import Path

from sqlmodel import Session

from app.core.config import get_settings
from app.distillation.application.selectors.chapters import (
    chapter_distillation,
    chapter_salience,
    chapter_section_notes,
    document_chapters,
    document_distillations,
    document_quotes,
    document_reading,
)
from app.distillation.application.selectors.context import (
    Context,
)
from app.distillation.application.selectors.library_card import document_catalogue
from app.distillation.application.selectors.passages import (
    element_context,
    note_context,
    outline_pages,
    scope_blocks,
)
from app.distillation.domain.selection import Selection, SelectorError
from app.library.application.outline_tree import read_tree
from app.models import Document, Note

# --- The selectors -------------------------------------------------------------------


SELECTORS: dict[str, Callable[[Context], Selection]] = {
    "outline_pages": outline_pages,
    "element_context": element_context,
    "scope_blocks": scope_blocks,
    "chapter_section_notes": chapter_section_notes,
    "document_chapters": document_chapters,
    "document_distillations": document_distillations,
    "document_quotes": document_quotes,
    "chapter_distillation": chapter_distillation,
    "chapter_salience": chapter_salience,
    "note_context": note_context,
    "document_catalogue": document_catalogue,
    "document_reading": document_reading,
}


def registry() -> dict[str, Callable[[Context], Selection]]:
    """`SELECTORS` plus the paper skills' (`app.papers.application.selectors`) and make-pills'
    (`app.pills.application.skill_inputs`), imported on first use because they build on this
    module's
    `Context` and `Selection`."""
    from app.papers.application.selectors import SELECTORS as PAPER_SELECTORS
    from app.pills.application.skill_inputs import SELECTORS as PILL_SELECTORS

    return {**SELECTORS, **PAPER_SELECTORS, **PILL_SELECTORS}


def select_inputs(
    session: Session,
    selector: str,
    document: Document,
    anchor: str | None,
    *,
    note_id: uuid.UUID | None = None,
    media_dir: Path | None = None,
    section_scope: bool = False,
) -> Selection:
    """Build a skill's inputs. Raises `SelectorError` when the scope cannot supply them.

    `section_scope`: the skill distils one section scope (`meta.scope: section`), so a
    chapter anchor with sections means the chapter's intro leaves only.
    """
    fn = registry().get(selector)
    if fn is None:
        raise SelectorError(f"unknown selector {selector!r}")
    tree = read_tree(session, document)
    note = session.get(Note, note_id) if note_id is not None else None
    if note_id is not None and (note is None or note.document_id != document.id):
        raise SelectorError(f"note {note_id} does not belong to {document.slug}")
    scope_anchor = note.anchor if note is not None and anchor is None else anchor
    node = tree.by_anchor.get(scope_anchor) if scope_anchor is not None else None
    if scope_anchor is not None and node is None and note is None:
        raise SelectorError(f"{document.slug} has no anchor {scope_anchor!r}")
    if node is not None and not tree.is_visible(node):
        raise SelectorError(f"{scope_anchor} is inside a skipped container")
    ctx = Context(
        session=session,
        tree=tree,
        node=node,
        note=note,
        media_dir=media_dir or get_settings().media_dir,
        section_scope=section_scope,
    )
    return fn(ctx)
