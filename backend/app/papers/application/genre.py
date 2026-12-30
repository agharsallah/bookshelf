"""Setting a document's genre from what its parse shows; a person's choice always stands."""

from app.library.domain.structure.model import ParsedDocument
from app.library.domain.vocabulary import DocumentKind, Genre
from app.models import Document
from app.papers.domain.detect import GENRE_DETECTED, PaperMode, guess_genre, tree_signals


def paper_mode(document: Document) -> PaperMode:
    """FORCE / NEVER when a person chose the genre, AUTO otherwise."""
    from app.library.domain.genre import GENRE_SOURCE

    if document.meta.get(GENRE_SOURCE) == "human":
        return PaperMode.FORCE if document.genre is Genre.PAPER else PaperMode.NEVER
    return PaperMode.AUTO


def apply_guess(document: Document, parsed: ParsedDocument, *, from_tree: bool) -> None:
    """Set `document.genre` from the parse (AUTO mode only; a person's choice stands).

    `parsed.genre` is the PDF outline strategy's verdict; `from_tree` also lets the tree's
    signals decide when no strategy judged (other formats, an outline override). A document
    that no longer reads as a paper drops a genre that was only ever detected.
    """
    from app.library.domain.genre import GENRE_SOURCE

    if paper_mode(document) is not PaperMode.AUTO:
        return
    paper = parsed.genre == Genre.PAPER or (
        parsed.genre is None and from_tree and guess_genre(tree_signals(parsed)).is_paper
    )
    if paper:
        document.genre = Genre.PAPER
        document.meta = {**document.meta, GENRE_SOURCE: GENRE_DETECTED}
    elif document.meta.get(GENRE_SOURCE) == GENRE_DETECTED:
        document.genre = Genre.ARTICLE if document.kind is DocumentKind.ARTICLE else Genre.BOOK
        document.meta = {k: v for k, v in document.meta.items() if k != GENRE_SOURCE}
