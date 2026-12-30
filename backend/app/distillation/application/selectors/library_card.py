"""`document_catalogue`: what the library card is written from."""

from typing import Any

from app.distillation.application import artifacts
from app.distillation.application.selectors.book_inputs import book_synthesis
from app.distillation.application.selectors.context import Context
from app.distillation.domain.bodies import count_words
from app.distillation.domain.selection import Selection
from app.distillation.domain.vocabulary import ArtifactType
from app.library.application.catalogue import shelf_themes
from app.library.domain.tree import Tree
from app.library.domain.vocabulary import Genre

# The library card reads the front matter: title, copyright and preface pages.
_FRONT_PAGES, _FRONT_BLOCKS, _FRONT_CHARS = 12, 40, 600


def _front_matter(tree: Tree) -> list[dict[str, Any]]:
    """The first pages' blocks (the first blocks, for a book without pages): where the
    publisher, edition, ISBN and the book's own pitch are printed."""
    leaves = [n for n in tree.leaves() if n.text]
    paged = [n for n in leaves if n.page_from is not None]
    front = [n for n in paged if (n.page_from or 0) <= _FRONT_PAGES] if paged else leaves
    return [
        {"anchor": n.anchor, "page": n.page_from, "text": (n.text or "")[:_FRONT_CHARS]}
        for n in front[:_FRONT_BLOCKS]
    ]


def document_catalogue(ctx: Context) -> Selection:
    """The library card (`catalogue-document`): the front matter, the contents, what the
    pipeline already knows (its synthesis, a paper's abstract) and the shelf's themes.
    Works right after parse; the synthesis joins once the book is distilled."""
    document = ctx.tree.document
    takeaways = []
    kind = ArtifactType.CHAPTER_DISTILLATION
    found = artifacts.preferred(ctx.session, document.id, [kind])
    for chapter in ctx.tree.chapters():
        distillation = found.get((kind, chapter.anchor))
        if distillation is not None and distillation.body.get("takeaway"):
            takeaways.append({"anchor": chapter.anchor, "takeaway": distillation.body["takeaway"]})
    extra: dict[str, Any] = {}
    if document.genre is Genre.PAPER:
        from app.papers.application.selectors.common import (  # lazy, as in registry()
            abstract,
            paper_meta,
        )

        extra = {
            "abstract": abstract(ctx.session, ctx.tree),
            "paper_meta": paper_meta(ctx.session, ctx.tree),
        }
    front = _front_matter(ctx.tree)
    return ctx.selection(
        {
            "known": {
                "genre": document.genre.value,
                "format": document.kind.value,
                "language": document.language,
                "pages": document.page_count,
                "tags": list(document.tags),
            },
            "front_matter": front,
            "contents": [{"anchor": c.anchor, "heading": c.heading} for c in ctx.tree.chapters()],
            "chapter_takeaways": takeaways,
            **book_synthesis(ctx.session, document),
            **extra,
            "existing_themes": shelf_themes(ctx.session, exclude=document.id),
        },
        source_words=sum(count_words(b["text"]) for b in front),
    )
