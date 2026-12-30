"""The evidence set behind an answer, and the cite scheme that points into it.

Answers span documents, but a render-contract anchor (`ch03/s02/p014`) is only unique
inside one document. Answer cites are therefore **qualified**: `<slug>:<anchor>`, e.g.
`meadows-systems:ch03/s02/p014`. `:` never occurs in a slug or an anchor, so the split is
unambiguous, and the frontend resolves a cite through the `sources` map it is sent with.

Valid cites are exactly the evidence the model was shown: the passages themselves, the
scope anchors of the distillations, and the anchors those distillations already cite
(which passed the anchor gate when the artifact was stored).
"""

import uuid
from collections.abc import Iterable, Sequence

from sqlmodel import Session, col, select

from app.db.sql import anchor_under
from app.distillation.domain.bodies import leaf_spans
from app.distillation.domain.render_markdown import body_blocks
from app.library.domain.vocabulary import NodeKind
from app.models import Artifact, Node
from app.retrieval.application.digests import PaperEvidence, slug_of
from app.retrieval.application.points import node_text
from app.retrieval.domain.evidence import Evidence, EvidenceItem, matched_text, qualify
from app.schemas.search import CiteSource, DocumentRef, SearchResponse

MAX_DISTILLATIONS = 6
MAX_PASSAGES = 16
PASSAGE_CHARS = 1200


def _passages(session: Session, document_id: uuid.UUID, anchors: Iterable[str]) -> dict[str, Node]:
    wanted = list(dict.fromkeys(anchors))
    if not wanted:
        return {}
    rows = session.exec(
        select(Node).where(Node.document_id == document_id, col(Node.anchor).in_(wanted))
    ).all()
    return {n.anchor: n for n in rows}


def _leaves_under(session: Session, document_id: uuid.UUID, anchor: str) -> list[Node]:
    containers = [k for k in NodeKind if k.is_container]
    rows = session.exec(
        select(Node)
        .where(
            Node.document_id == document_id,
            anchor_under(col(Node.anchor), anchor),
            col(Node.kind).not_in(containers),
        )
        .order_by(col(Node.anchor))
        .limit(MAX_PASSAGES)
    ).all()
    return list(rows)


def _add_passage(evidence: Evidence, document: DocumentRef, node: Node) -> None:
    text = node_text(node)
    if not text:
        return
    evidence.items.append(
        EvidenceItem(
            "passage",
            document,
            node.anchor,
            qualify(document.slug, node.anchor),
            "passage",
            text[:PASSAGE_CHARS],
        )
    )
    evidence.allow(document, node.anchor)


def _add_papers(evidence: Evidence, papers: Sequence[PaperEvidence]) -> None:
    for found in papers:
        ref = found.ref
        slug = slug_of(ref)
        document = DocumentRef(id=ref.id, slug=slug, title=ref.title, authors=ref.authors)
        key = qualify(slug, found.anchor)
        evidence.items.append(
            EvidenceItem("paper", document, found.anchor, key, found.detail, found.text)
        )
        evidence.valid[key] = CiteSource(document=None, anchor=None, paper=ref)


def gather(
    session: Session, response: SearchResponse, papers: Sequence[PaperEvidence] = ()
) -> Evidence:
    """Load the text behind the hits: artifact bodies for distillations, node text for
    blocks (a container hit, as in an addressed query, contributes its leaves), and what digests
    said about `papers`."""
    evidence = Evidence()
    distillations = passages = 0
    for group in response.groups:
        doc = group.document
        artifact_ids = [h.artifact_id for h in group.hits if h.artifact_id is not None]
        artifacts = {
            a.id: a
            for a in session.exec(select(Artifact).where(col(Artifact.id).in_(artifact_ids)))
        }
        block_anchors = [h.anchor for h in group.hits if h.kind == "block" and h.anchor]
        nodes = _passages(session, doc.id, block_anchors)
        for hit in group.hits:
            artifact = artifacts.get(hit.artifact_id) if hit.artifact_id else None
            if artifact is not None and distillations < MAX_DISTILLATIONS:
                distillations += 1
                label = qualify(doc.slug, artifact.anchor) if artifact.anchor else doc.slug
                text = matched_text(artifact.body, doc.slug, hit.part)
                evidence.items.append(
                    EvidenceItem(
                        "distillation", doc, artifact.anchor, label, artifact.type.value, text
                    )
                )
                if artifact.anchor:
                    evidence.allow(doc, artifact.anchor)
                for anchor in artifact.citations or []:
                    evidence.allow(doc, anchor)
                for span in leaf_spans(body_blocks(artifact.body)):
                    for cite in span["cites"]:
                        evidence.allow(doc, cite)
                continue
            node = nodes.get(hit.anchor or "")
            if node is None or passages >= MAX_PASSAGES:
                continue
            leaves = (
                _leaves_under(session, doc.id, node.anchor) if node.kind.is_container else [node]
            )
            for leaf in leaves[: MAX_PASSAGES - passages]:
                _add_passage(evidence, doc, leaf)
                passages += 1
    _add_papers(evidence, papers)
    return evidence
