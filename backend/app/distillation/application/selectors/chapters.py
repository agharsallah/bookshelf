"""Selectors over what is already distilled: a chapter from its notes, a book from its chapters."""

from typing import Any

from app.distillation.application import artifacts
from app.distillation.application.selectors.book_inputs import (
    book_synthesis,
    key_passages,
    quote_blocks,
)
from app.distillation.application.selectors.context import (
    Context,
    concepts,
    distillation_item,
    element_explanations,
    shelf,
)
from app.distillation.domain.selection import Selection, SelectorError
from app.distillation.domain.vocabulary import ArtifactType
from app.library.domain.tree import block
from app.library.domain.vocabulary import NodeKind


def chapter_section_notes(ctx: Context) -> Selection:
    chapter = ctx.require_node()
    notes = artifacts.preferred(ctx.session, ctx.tree.document.id, [ArtifactType.SECTION_NOTE])
    items = [
        distillation_item(scope, notes[(ArtifactType.SECTION_NOTE, scope.anchor)])
        for scope in ctx.tree.section_scopes(chapter)
        if (ArtifactType.SECTION_NOTE, scope.anchor) in notes
    ]
    if not items:
        raise SelectorError(f"{chapter.anchor} has no section notes yet")
    return ctx.selection({"section_notes": items, "figures": element_explanations(ctx, chapter)})


def _distilled_chapters(ctx: Context) -> list[dict[str, Any]]:
    kind = ArtifactType.CHAPTER_DISTILLATION
    found = artifacts.preferred(ctx.session, ctx.tree.document.id, [kind])
    items = [
        distillation_item(ch, found[(kind, ch.anchor)])
        for ch in ctx.tree.chapters()
        if (kind, ch.anchor) in found
    ]
    if not items:
        raise SelectorError("no chapter distillations yet")
    return items


def document_chapters(ctx: Context) -> Selection:
    return ctx.selection(
        {
            "chapter_distillations": _distilled_chapters(ctx),
            "shelf": shelf(ctx.session, ctx.tree.document.id),
            "existing_concepts": concepts(ctx.session),
        }
    )


def document_distillations(ctx: Context) -> Selection:
    """Book-wide quiz, FAQ and flashcards: every chapter distillation plus the book's own
    synthesis (`book_inputs.book_synthesis`). No shelf or concepts: they would not change
    the output, but would change its hash whenever the shelf grows."""
    items = _distilled_chapters(ctx)
    return ctx.selection(
        {"chapter_distillations": items, **book_synthesis(ctx.session, ctx.tree.document)},
        chapters=tuple(item["anchor"] for item in items),
    )


def document_quotes(ctx: Context) -> Selection:
    """Book-wide quotes. The whole source is too long for one prompt, so each chapter offers
    verbatim candidates: its quote set, and the source passages its distillation singles out
    (`book_inputs.key_passages`) that the quote set does not already cover."""
    quotes_kind, distil_kind = ArtifactType.QUOTE_SET, ArtifactType.CHAPTER_DISTILLATION
    found = artifacts.preferred(ctx.session, ctx.tree.document.id, [quotes_kind, distil_kind])
    chapters = []
    for chapter in ctx.tree.chapters():
        quotes = quote_blocks(found.get((quotes_kind, chapter.anchor)))
        quoted = {anchor for q in quotes for anchor in q.get("cites", [])}
        distillation = found.get((distil_kind, chapter.anchor))
        passages = (
            [block(n) for n in key_passages(ctx.tree, chapter, distillation.body)]
            if distillation is not None
            else []
        )
        passages = [p for p in passages if p["anchor"] not in quoted]
        if quotes or passages:
            chapters.append(
                {
                    "anchor": chapter.anchor,
                    "heading": chapter.heading,
                    "quotes": quotes,
                    "passages": passages,
                }
            )
    if not chapters:
        raise SelectorError("no chapter quotes or distillations yet")
    return ctx.selection(
        {"chapters": chapters, **book_synthesis(ctx.session, ctx.tree.document)},
        chapters=tuple(c["anchor"] for c in chapters),
    )


def chapter_distillation(ctx: Context) -> Selection:
    chapter = ctx.require_node()
    kind = ArtifactType.CHAPTER_DISTILLATION
    chosen = artifacts.preferred(ctx.session, ctx.tree.document.id, [kind])
    found = chosen.get((kind, chapter.anchor))
    if found is None:
        raise SelectorError(f"{chapter.anchor} has no chapter distillation yet")
    return ctx.selection({"chapter_distillations": [distillation_item(chapter, found)]})


def chapter_salience(ctx: Context) -> Selection:
    """The chapter's leaves to mark, with its preferred distillation when there is one: the
    claims the study note makes, and the blocks it cites, hint at what the chapter rests on."""
    chapter = ctx.require_node()
    leaves = ctx.leaves()
    if not leaves:
        raise SelectorError("no blocks under this scope")
    kind = ArtifactType.CHAPTER_DISTILLATION
    found = artifacts.preferred(ctx.session, ctx.tree.document.id, [kind]).get(
        (kind, chapter.anchor)
    )
    return ctx.selection(
        {"blocks": [block(n) for n in leaves], "distillation": found.body if found else None}
    )


def document_reading(ctx: Context) -> Selection:
    """compose-reading: each distilled chapter, with its summary and section notes, plus the
    book-level brief, guide, glossary and quotes (a paper's card, when it has one)."""
    document = ctx.tree.document
    kinds = [
        ArtifactType.CHAPTER_DISTILLATION,
        ArtifactType.CHAPTER_SUMMARY,
        ArtifactType.SECTION_NOTE,
        ArtifactType.BOOK_BRIEF,
        ArtifactType.BOOK_GUIDE,
        ArtifactType.GLOSSARY,
        ArtifactType.QUOTE_SET,
        ArtifactType.PAPER_CARD,
    ]
    found = artifacts.preferred(ctx.session, document.id, kinds)
    chapters = []
    for chapter in ctx.tree.chapters():
        distillation = found.get((ArtifactType.CHAPTER_DISTILLATION, chapter.anchor))
        if distillation is None:
            continue
        summary = found.get((ArtifactType.CHAPTER_SUMMARY, chapter.anchor))
        notes = []
        scopes = [chapter, *(n for n in ctx.tree.walk(chapter) if n.kind is NodeKind.SECTION)]
        for node in scopes:
            note = found.get((ArtifactType.SECTION_NOTE, node.anchor))
            if note is not None:
                notes.append(distillation_item(node, note))
        chapters.append(
            {
                "anchor": chapter.anchor,
                "heading": chapter.heading,
                "summary": summary.body if summary is not None else None,
                "distillation": distillation.body,
                "notes": notes,
            }
        )
    if not chapters:
        raise SelectorError("no chapter distillations yet")

    def body_of(kind: ArtifactType) -> dict[str, Any] | None:
        chosen = found.get((kind, None))
        return chosen.body if chosen is not None else None

    return ctx.selection(
        {
            "genre": document.genre.value,
            "chapters": chapters,
            "brief": body_of(ArtifactType.BOOK_BRIEF),
            "guide": body_of(ArtifactType.BOOK_GUIDE),
            "glossary": body_of(ArtifactType.GLOSSARY),
            "quotes": body_of(ArtifactType.QUOTE_SET),
            "paper_card": body_of(ArtifactType.PAPER_CARD),
        },
        chapters=tuple(item["anchor"] for item in chapters),
    )
