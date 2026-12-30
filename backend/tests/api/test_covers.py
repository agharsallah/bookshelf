"""Book covers: the EPUB's cover image or the PDF's first page, cached in the media folder."""

import os
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.library.domain.vocabulary import DocumentKind, Genre
from app.library.infrastructure.covers import COVER_STEM, COVER_WIDTH
from app.library.infrastructure.library_folder import display_path
from tests.api.factories import make_document
from tests.pipeline.parse.builders import book_pdf
from tests.pipeline.parse.epub_builders import book_epub, opf, page, png, untitled_book, write_epub

URL = "/api/v1/documents"


def cover_sized(data: bytes) -> bool:
    """A JPEG about COVER_WIDTH pixels wide (a page's dpi is a whole number)."""
    assert data[:2] == b"\xff\xd8"
    return abs(pymupdf.Pixmap(data).width - COVER_WIDTH) <= COVER_WIDTH * 0.02


def print_sized(*, alpha: bool) -> bytes:
    """A publisher's cover: far wider than any screen shows it."""
    image = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 1800, 2400), alpha)
    image.clear_with(120)
    return bytes(image.tobytes("png"))


def shelve(session: Session, library_dir: Path, file: Path, kind: DocumentKind, **overrides):
    return make_document(
        session, kind=kind, source_path=display_path(library_dir, file), **overrides
    )


def test_an_epub_book_shows_its_own_cover_image(
    client: TestClient, session: Session, library_dir: Path, media_dir: Path
):
    book = shelve(session, library_dir, book_epub(library_dir / "book.epub"), DocumentKind.EPUB)

    response = client.get(f"{URL}/{book.slug}/cover")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == png()
    assert "max-age=86400" in response.headers["cache-control"]
    assert response.headers["cross-origin-resource-policy"] == "cross-origin"
    assert (media_dir / book.slug / f"{COVER_STEM}.png").read_bytes() == png()


@pytest.mark.parametrize("alpha", [False, True])
def test_a_print_sized_cover_is_served_at_screen_size(
    client: TestClient, session: Session, library_dir: Path, media_dir: Path, alpha: bool
):
    metadata = '<dc:title>Tools</dc:title><meta name="cover" content="cover.png"/>'
    manifest = '<item id="one" href="one.xhtml" media-type="application/xhtml+xml"/>'
    file = write_epub(
        library_dir / "print.epub",
        {
            "OEBPS/content.opf": opf(metadata, manifest, '<itemref idref="one"/>'),
            "OEBPS/one.xhtml": page("<h1>One</h1><p>Words.</p>"),
            "OEBPS/cover.png": print_sized(alpha=alpha),
        },
    )
    book = shelve(session, library_dir, file, DocumentKind.EPUB)
    folder = media_dir / book.slug
    folder.mkdir(parents=True)
    (folder / "cover.png").write_bytes(b"the full-size copy an older version kept")

    response = client.get(f"{URL}/{book.slug}/cover")

    assert response.headers["content-type"] == "image/jpeg"
    assert cover_sized(response.content)
    assert [f.name for f in folder.iterdir()] == [f"{COVER_STEM}.jpg"]


def test_an_epub_2_cover_named_by_its_path_is_found_too(
    client: TestClient, session: Session, library_dir: Path
):
    """Some tools write `<meta name="cover" content="Images/cover.png"/>`, unlisted."""
    manifest = '<item id="one" href="one.xhtml" media-type="application/xhtml+xml"/>'
    metadata = '<dc:title>Tools</dc:title><meta name="cover" content="Images/cover.png"/>'
    file = write_epub(
        library_dir / "tools.epub",
        {
            "OEBPS/content.opf": opf(metadata, manifest, '<itemref idref="one"/>'),
            "OEBPS/one.xhtml": page("<h1>One</h1><p>Words.</p>"),
            "OEBPS/Images/cover.png": png(),
        },
    )
    book = shelve(session, library_dir, file, DocumentKind.EPUB)

    assert client.get(f"{URL}/{book.slug}/cover").content == png()


def test_a_pdf_book_shows_its_first_page_rendered(
    client: TestClient, session: Session, library_dir: Path
):
    book = shelve(session, library_dir, book_pdf(library_dir / "book.pdf"), DocumentKind.PDF)

    response = client.get(f"{URL}/{book.id}/cover")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert cover_sized(response.content)


def test_the_cover_is_made_once_and_remade_when_the_book_changes(
    client: TestClient, session: Session, library_dir: Path, media_dir: Path
):
    source = book_pdf(library_dir / "book.pdf")
    book = shelve(session, library_dir, source, DocumentKind.PDF)
    client.get(f"{URL}/{book.slug}/cover")
    cached = media_dir / book.slug / f"{COVER_STEM}.jpg"
    cached.write_bytes(b"\xff\xd8 kept")  # marks the cached copy

    assert client.get(f"{URL}/{book.slug}/cover").content == cached.read_bytes()

    later = cached.stat().st_mtime + 10
    os.utime(source, (later, later))
    assert cover_sized(client.get(f"{URL}/{book.slug}/cover").content)


@pytest.mark.parametrize("genre", [Genre.PAPER, Genre.ARTICLE])
def test_papers_and_articles_have_no_cover(
    client: TestClient, session: Session, library_dir: Path, genre: Genre
):
    doc = shelve(
        session, library_dir, book_pdf(library_dir / "p.pdf"), DocumentKind.PDF, genre=genre
    )

    assert client.get(f"{URL}/{doc.slug}/cover").status_code == 404


def test_a_book_without_a_cover_or_its_file_is_404(
    client: TestClient, session: Session, library_dir: Path, media_dir: Path
):
    bare = shelve(session, library_dir, untitled_book(library_dir / "bare.epub"), DocumentKind.EPUB)
    gone = make_document(session, kind=DocumentKind.PDF, source_path="library/missing.pdf")
    outside = make_document(session, kind=DocumentKind.PDF, source_path="../../etc/passwd")

    for doc in (bare, gone, outside):
        assert client.get(f"{URL}/{doc.slug}/cover").status_code == 404
    assert not list((media_dir / bare.slug).glob("cover*"))
