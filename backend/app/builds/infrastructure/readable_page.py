"""A web page as readable Markdown, through the guarded fetcher."""

from app.builds.domain.reading_list import FetchedText


def fetch_readable(url: str) -> FetchedText:
    """The default fetcher: `library.infrastructure.fetch` (guarded, bounded), then trafilatura's
    text."""
    # Imported lazily: trafilatura costs ~1 s at import time, paid only when a build seeds.
    import trafilatura

    from app.library.infrastructure.fetch import fetch_html, make_client, page_metadata

    with make_client() as client:
        page = fetch_html(client, url)
    html = page.content.decode("utf-8", errors="replace")
    text = trafilatura.extract(html, url=page.url, output_format="markdown",
                               include_links=True, include_tables=True)  # fmt: skip
    if not text:
        raise ValueError("no readable text on the page")
    return FetchedText(url=page.url, title=page_metadata(page.content, page.url).title, text=text)
