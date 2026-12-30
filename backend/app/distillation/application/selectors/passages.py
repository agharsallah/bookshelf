"""Selectors over the source text: pages, one element and its neighbours, a scope, a note."""

from pathlib import Path
from typing import Any

from app.distillation.application import artifacts
from app.distillation.application.selectors.context import Context, concepts, element_explanations
from app.distillation.domain.bodies import count_words
from app.distillation.domain.selection import Selection, SelectorError
from app.distillation.domain.vocabulary import ArtifactType
from app.library.domain.tree import block
from app.library.domain.vocabulary import NodeKind
from app.library.infrastructure.shared_files import fetch_missing
from app.models import Node

_OUTLINE_PAGES, _OUTLINE_LINES = 30, 25

# An element's context: on each side, the nearest blocks up to `_CONTEXT_BLOCKS` that say
# something (≥ `_SUBSTANTIVE_WORDS` words), looking no further than `_CONTEXT_REACH` blocks.
# A formula MuPDF shattered, or a figure among its stray labels, still reaches the prose
# that introduces it and the "where …" paragraph that defines its symbols.
_CONTEXT_BLOCKS, _CONTEXT_REACH, _SUBSTANTIVE_WORDS = 2, 8, 8

_SECTION_KINDS = frozenset({NodeKind.SECTION, NodeKind.CHAPTER})


def outline_pages(ctx: Context) -> Selection:
    pages: dict[int, list[str]] = {}
    for leaf in ctx.tree.leaves():
        page = leaf.page_from
        if page is None or page > _OUTLINE_PAGES or not leaf.text:
            continue
        pages.setdefault(page, []).extend(line for line in leaf.text.splitlines() if line.strip())
    listed = [{"page": p, "lines": lines[:_OUTLINE_LINES]} for p, lines in sorted(pages.items())]
    toc = ctx.tree.document.meta.get("toc_text", "")
    return ctx.selection({"pages": listed, "toc_text": toc if isinstance(toc, str) else ""})


def element_context(ctx: Context) -> Selection:
    node = ctx.require_node()
    if node.kind.is_container:
        raise SelectorError(f"{node.anchor} is a {node.kind.value}, not an element")
    leaves = ctx.tree.leaves()
    at = next(i for i, n in enumerate(leaves) if n.id == node.id)
    around = _neighbours(leaves[:at][::-1])[::-1] + _neighbours(leaves[at + 1 :])
    element: dict[str, Any] = {
        "anchor": node.anchor,
        "kind": node.kind.value,
        "text": node.text,
        "meta": node.meta,
    }
    images: tuple[Path, ...] = ()
    raw_path = node.meta.get("image_path")
    if isinstance(raw_path, str) and raw_path:
        path = Path(raw_path) if Path(raw_path).is_absolute() else ctx.media_dir / raw_path
        # Hashed inputs carry the path relative to the media dir (as the parser stores it),
        # so `input_hash` does not depend on where the checkout lives.
        element["image_path"] = _media_relative(path, ctx.media_dir)
        fetch_missing(path)
        images = (path,)
    words = count_words(node.text or "") or count_words(str(node.meta.get("caption", "")))
    return ctx.selection(
        {"element": element, "context": [block(n) for n in around]},
        source_words=words,
        images=images,
        element=element,
    )


def _neighbours(leaves: list[Node]) -> list[Node]:
    """The first leaves of `leaves` (nearest first) up to the context budget."""
    taken: list[Node] = []
    substantive = 0
    for leaf in leaves[:_CONTEXT_REACH]:
        if substantive == _CONTEXT_BLOCKS:
            break
        taken.append(leaf)
        substantive += count_words(leaf.text or "") >= _SUBSTANTIVE_WORDS
    return taken


def _media_relative(path: Path, media_dir: Path) -> str:
    try:
        return path.relative_to(media_dir).as_posix()
    except ValueError:  # an absolute path outside the media dir (legacy rows): keep it
        return path.as_posix()


def scope_blocks(ctx: Context) -> Selection:
    """All leaves under the scope; for a section-scope skill on a chapter that has
    sections, only the chapter's intro leaves (the sections have notes of their own)."""
    leaves = ctx.leaves()
    if not leaves:
        raise SelectorError("no blocks under this scope")
    only = {n.anchor for n in leaves} if ctx.section_scope else None
    figures = element_explanations(ctx, ctx.node, only)
    return ctx.selection({"blocks": [block(n) for n in leaves], "figures": figures})


def note_context(ctx: Context) -> Selection:
    note, node = ctx.note, ctx.node
    if note is None:
        raise SelectorError("note_context needs a note_id")
    if note.raw is None:
        raise SelectorError(f"note {note.id} is a plain highlight: no words to structure")
    if node is None:
        raise SelectorError(f"note {note.id} is detached: anchor {note.anchor} no longer exists")
    span = note.range or {}
    start, end = span.get("start"), span.get("end")
    if note.quote is not None:  # a passage of the distillation/summary, not the source
        highlighted: str | None = note.quote
    else:
        highlighted = (
            node.text[start:end]
            if node.text and isinstance(start, int) and isinstance(end, int)
            else None
        )
    section = ctx.tree.enclosing(node, _SECTION_KINDS) or node
    chapter = ctx.tree.chapter_of(node)
    kind = ArtifactType.CHAPTER_DISTILLATION
    found = artifacts.preferred(ctx.session, ctx.tree.document.id, [kind])
    distillation = found.get((kind, chapter.anchor)) if chapter is not None else None
    return ctx.selection(
        {
            "note": {
                "id": str(note.id),
                "raw": note.raw,
                "anchor": note.anchor,
                "highlighted_text": highlighted,
                "marks": note.target.value,
            },
            "blocks": [block(n) for n in ctx.tree.leaves(section)],
            "distillation": distillation.body if distillation is not None else None,
            "existing_concepts": concepts(ctx.session),
        },
        source_words=count_words(note.raw),
    )
