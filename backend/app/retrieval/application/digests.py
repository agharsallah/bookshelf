"""Papers of your Discover digests as search hits and as evidence (docs/DISCOVERY.md §12).

They are not documents, so a cite to one is `<paper slug>:p1` for its overview and `:x1`, `:x2`…
for the explanations you had made: keys of the same form as the others, that open the paper.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlmodel import Session

from app.discovery.application.met import MetPaper, search_met
from app.discovery.application.views import page_url
from app.models import DiscoveryPaper
from app.retrieval.application.refs import snippet
from app.retrieval.domain.parts import block_text
from app.retrieval.infrastructure.embedding import Embedder
from app.schemas.search import ExplanationHit, PaperHit, PaperRef

PAPERS = 4  # beside the documents
MAX_AUTHORS = 6
EXPLANATION_CHARS = 1500
_PARTS = ("takeaway", "problem", "idea", "key_result", "limits")


@dataclass(frozen=True, slots=True)
class PaperEvidence:
    ref: PaperRef
    anchor: str
    detail: str
    text: str


def slug_of(paper: PaperRef) -> str:
    return f"digest-{paper.id.hex[:8]}"


def search(
    session: Session, q: str, *, embedder: Embedder, exact: bool
) -> tuple[list[PaperHit], list[PaperEvidence]]:
    """The hits, and the texts an answer may rest on."""
    found = search_met(session, q, embedder=embedder, limit=PAPERS, every_word=exact)
    return [_hit(m) for m in found], [e for m in found for e in _evidence(m)]


def _ref(paper: DiscoveryPaper) -> PaperRef:
    return PaperRef(
        id=paper.id,
        title=paper.title,
        authors=paper.authors[:MAX_AUTHORS],
        url=page_url(paper),
    )


def _hit(met: MetPaper) -> PaperHit:
    overview = (met.paper.overview or {}) if met.overview_ok else {}
    about = overview.get("takeaway") or overview.get("key_result") or met.paper.abstract or ""
    return PaperHit(
        paper=_ref(met.paper),
        published_on=met.paper.published_on,
        snippet=snippet(about),
        explanations=[
            ExplanationHit(id=e.id, title=str(e.body.get("title", ""))) for e in met.explanations
        ],
    )


def _evidence(met: MetPaper) -> Sequence[PaperEvidence]:
    ref = _ref(met.paper)
    overview = (met.paper.overview or {}) if met.overview_ok else {}
    said = "\n".join(f"{part}: {overview[part]}" for part in _PARTS if overview.get(part))
    texts = [("p1", "overview of a digest paper", said)] if said else []
    if not said and met.paper.abstract:
        texts = [("a1", "abstract of a digest paper", met.paper.abstract)]
    for number, made in enumerate(met.explanations, start=1):
        body = f"{made.body.get('title', '')}\n{block_text(made.body.get('blocks', []))}"
        texts.append((f"x{number}", "explanation of a digest paper", body))
    return [
        PaperEvidence(ref, anchor, detail, text.strip()[:EXPLANATION_CHARS])
        for anchor, detail, text in texts
    ]
