"""The paper's ideas for a build (docs/BUILDS.md B8, B12): `docs/PAPER.md` and the planner's
input.

    paper_brief(session, document)      the data: `selectors.sets._paper` (card, claims,
                                        results) + the preferred explainer + paper_meta links
    paper_sections(brief)               pure: the nine sections (`SECTIONS`), each with its
                                        Markdown and word count ("" when the shelf lacks it)
    render_paper_md(brief, link_paper,  pure: the header and the kept, non-empty sections,
                    sections)           every cite, anchor and `[n]` marker stripped
    missing_context(brief)              what the shelf does not know yet (preflight warnings)

The repo carries the paper's ideas, not its apparatus: no citations, no anchors.
"""

from sqlmodel import Session, col, select

from app.builds.domain.paper_brief import PaperBrief
from app.distillation.application import artifacts
from app.distillation.domain.vocabulary import ArtifactType, Review
from app.models import Artifact, Document, PaperMeta
from app.papers.application.selectors.sets import _paper
from app.papers.domain.vocabulary import ExplainerLevel

PREFERRED_LEVEL = ExplainerLevel.PRACTITIONER.value


# --- gathering ----------------------------------------------------------------------------


def _links(meta: PaperMeta | None) -> tuple[tuple[str, str], ...]:
    if meta is None:
        return ()
    out = []
    if meta.arxiv_id:
        out.append(("arXiv", f"https://arxiv.org/abs/{meta.arxiv_id}"))
    if meta.doi:
        out.append(("DOI", f"https://doi.org/{meta.doi}"))
    return tuple(out)


def preferred_explainer(session: Session, document_id: object) -> Artifact | None:
    """Per level the latest approved explainer, else the latest one; the practitioner level
    first, else an approved one, else the newest."""
    rows = session.exec(
        select(Artifact)
        .where(
            Artifact.document_id == document_id,
            Artifact.type == ArtifactType.PAPER_EXPLAINER,
            col(Artifact.anchor).is_(None),
            Artifact.review != Review.REJECTED,
        )
        .order_by(col(Artifact.version))
    ).all()
    by_level = artifacts.pick_preferred(rows, lambda a: a.variant)
    if not by_level:
        return None
    if PREFERRED_LEVEL in by_level:
        return by_level[PREFERRED_LEVEL]
    return max(by_level.values(), key=lambda a: (a.review is Review.APPROVED, a.created_at))


def paper_brief(session: Session, document: Document) -> PaperBrief:
    paper, _ = _paper(session, document)
    card_row = artifacts.preferred(session, document.id, [ArtifactType.PAPER_CARD]).get(
        (ArtifactType.PAPER_CARD, None)
    )
    explainer = preferred_explainer(session, document.id)
    return PaperBrief(
        slug=document.slug,
        title=document.title,
        authors=tuple(paper["authors"]),
        year=paper["year"],
        venue=paper["venue"],
        abstract=paper["abstract"],
        links=_links(session.get(PaperMeta, document.id)),
        card=paper["card"],
        card_review=card_row.review if card_row else None,
        claims=paper["claims"],
        results=paper["results"],
        explainer=explainer.body if explainer else None,
        explainer_level=explainer.variant if explainer else None,
    )


def missing_context(brief: PaperBrief) -> list[str]:
    """What is absent, as preflight check keys: `paper_card` (no approved card: none, or a
    draft only), `claims`, `results`, `explainer`."""
    missing = [] if brief.card_approved else ["paper_card"]
    missing += [] if brief.claims else ["claims"]
    missing += [] if any(r.get("is_proposed") for r in brief.results) else ["results"]
    missing += [] if brief.explainer else ["explainer"]
    return missing
