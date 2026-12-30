"""The text of a PDF's first page, where a paper names its title, authors and identifiers."""

from pathlib import Path


def page_text(path: Path) -> str:
    """Plain text of a PDF's first page ('' for anything else or an unreadable file)."""
    if path.suffix.lower() != ".pdf" or not path.is_file():
        return ""
    from app.library.infrastructure.parsing.pdf import mupdf  # lazy: only PDFs need PyMuPDF here

    try:
        with mupdf.open_pdf(path) as doc:
            return mupdf.plain_text(mupdf.pages(doc)[0]) if doc.page_count else ""
    except RuntimeError:
        return ""
