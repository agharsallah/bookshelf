"""A build's references (docs/BUILDS.md B13, §7): what to suggest, how they are written down,
and the snapshots the runner takes so the agent can read a page without the network.

    suggested_references(session, doc)   one-click chips: the paper's code and data links,
                                         its own arXiv / DOI page, up to 10 cited works with
                                         an arXiv id or DOI, and the cited papers on the shelf
    reference_path(n, ref)               docs/references/NN-<slug>.md for a snapshot or a
                                         shelf paper's brief, else None
    render_references_md(refs, ...)      docs/REFERENCES.md: title, link, note, its file
    snapshot(ref, path, fetch=...)       the page's readable text, or the error (never raises)

The fetcher is injected (`Fetch`: url → `FetchedText`); the default goes through
`app.library.infrastructure.fetch` (SSRF guard, limits) and trafilatura. Tests never touch the
network.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlmodel import Session, col, select

from app.builds.domain.reading_list import Suggestion, dedupe, url_title
from app.models import Document, PaperMeta, PaperReference
from app.schemas.build_options import BuildReference

MAX_CITED = 10
MAX_SNAPSHOT_CHARS = 200_000


@dataclass(frozen=True, slots=True)
class FetchedText:
    url: str  # after redirects
    title: str | None
    text: str  # readable Markdown


@dataclass(frozen=True, slots=True)
class SnapshotResult:
    path: str
    content: str | None  # the file to write; None when the fetch failed
    error: str | None = None


Fetch = Callable[[str], FetchedText]


# --- suggestions --------------------------------------------------------------------------


def _paper_links(meta: PaperMeta | None) -> list[tuple[str, str]]:
    if meta is None:
        return []
    out = []
    if meta.arxiv_id:
        out.append(("arXiv", f"https://arxiv.org/abs/{meta.arxiv_id}"))
    if meta.doi:
        out.append(("DOI", f"https://doi.org/{meta.doi}"))
    return out


def _cited_url(ref: PaperReference) -> str | None:
    if ref.arxiv_id:
        return f"https://arxiv.org/abs/{ref.arxiv_id}"
    return f"https://doi.org/{ref.doi}" if ref.doi else None


def suggested_references(session: Session, document: Document) -> list[Suggestion]:
    """The chips a form offers, deduplicated by url and by paper. A cited work that is on
    the shelf is offered as a `shelf` reference (its brief), not as its link."""
    meta = session.get(PaperMeta, document.id)
    out: list[Suggestion] = []
    for url in meta.code_urls if meta else []:
        out.append(Suggestion("url", url, None, url_title(url, "Code"), "code"))
    for url in meta.data_urls if meta else []:
        out.append(Suggestion("url", url, None, url_title(url, "Data"), "data"))
    for label, url in _paper_links(meta):
        out.append(Suggestion("url", url, None, f"{document.title} ({label})"[:200], "paper"))
    refs = session.exec(
        select(PaperReference)
        .where(PaperReference.document_id == document.id)
        .order_by(col(PaperReference.ordinal))
    ).all()
    on_shelf = [r.target_document_id for r in refs if r.target_document_id is not None]
    titles = dict(
        session.exec(
            select(Document.id, Document.title).where(col(Document.id).in_(on_shelf))
        ).all()
    ) if on_shelf else {}  # fmt: skip
    cited = 0
    for ref in refs:
        target = ref.target_document_id
        if target is not None and target != document.id and target in titles:
            out.append(Suggestion("shelf", None, target, titles[target][:200], "shelf"))
        elif cited < MAX_CITED and (link := _cited_url(ref)):
            title = (ref.title or ref.raw or link).strip()[:200]
            out.append(Suggestion("url", link, None, title, "cited"))
            cited += 1
    return dedupe(out)


# --- snapshots ----------------------------------------------------------------------------


def fetch_readable(url: str) -> FetchedText:
    """The default fetcher: `services.fetch` (guarded, bounded), then trafilatura's text."""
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


def snapshot(
    ref: BuildReference, path: str, *, fetch: Fetch = fetch_readable, now: datetime | None = None
) -> SnapshotResult:
    """Fetch `ref.url` into the file at `path`. A failure is returned, never raised: the
    reference then stays a link (B13)."""
    try:
        page = fetch(str(ref.url))
    except Exception as exc:  # any fetch failure leaves a link-only reference
        return SnapshotResult(path=path, content=None, error=str(exc)[:300] or type(exc).__name__)
    when = (now or datetime.now(UTC)).date().isoformat()
    text = page.text.strip()
    if len(text) > MAX_SNAPSHOT_CHARS:
        text = text[:MAX_SNAPSHOT_CHARS].rsplit("\n", 1)[0] + "\n\n[… truncated]"
    lines = [f"# {ref.title}", "", f"Source: <{page.url}> · fetched {when}"]
    if ref.note:
        lines += ["", f"> {ref.note.strip()}"]
    content = "\n".join([*lines, "", "---", "", text]) + "\n"
    return SnapshotResult(path=path, content=content)


def pending_snapshot(ref: BuildReference) -> str:
    """What a preview shows for a snapshot not fetched yet."""
    return (
        f"# {ref.title}\n\nSource: <{ref.url}>\n\n"
        "_Fetched when the build starts; if the fetch fails this reference stays a link._\n"
    )
