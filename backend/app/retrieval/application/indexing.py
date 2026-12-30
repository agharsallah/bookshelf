"""Sync one document's points into Qdrant, incrementally and idempotently.

Per collection: read what Qdrant holds for the document (ids, `content_hash`, `model_id`),
then

* **delete** points whose source vanished (a re-parse dropped a block, an artifact was
  un-approved or superseded),
* **re-embed** only points that are new or whose content hash or `model_id` changed (a
  model swap is detected per point, so a migration is a filtered re-embed, not a wipe),
* **overwrite the payload** of unchanged points whose metadata moved (tags, heading),
* upsert in batches of 64 (the Qdrant guidance: 64-256 points per request, never one).

Docs: https://qdrant.tech/documentation/manage-data/points/ ·
model migration via a per-point model id: https://skills.qdrant.tech (qdrant-model-migration).
"""

from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from sqlmodel import Session

from app.db.session import release
from app.library.application.outline_tree import read_tree
from app.models import Document
from app.papers.application.claim_points import CLAIMS_AVG_LEN, claim_points
from app.retrieval.application.points import all_documents, approved_artifacts
from app.retrieval.domain.points import (
    BLOCKS_AVG_LEN,
    DISTILLATIONS_AVG_LEN,
    block_points,
    distillation_points,
)
from app.retrieval.infrastructure.client import Collection, get_client
from app.retrieval.infrastructure.collections import (
    CollectionMismatchError,
    ensure_collections,
)
from app.retrieval.infrastructure.embedding import Embedder
from app.retrieval.infrastructure.point_store import (
    delete_document,
    indexed_document_ids,
    sync_points,
    upsert_document,
)

if TYPE_CHECKING:
    from qdrant_client import QdrantClient


def index_document(
    session: Session,
    document: Document,
    *,
    embedder: Embedder,
    client: "QdrantClient | None" = None,
    force: bool = False,
) -> dict[str, Any]:
    """Index one document: its blocks, its approved artifacts, its claims (papers), its
    metadata point.

    Assumes the collections exist (`ensure_collections`). Returns per-collection counts.
    """
    client = client or get_client()
    tree = read_tree(session, document)
    blocks = block_points(tree, model_id=embedder.model_id)
    distillations = distillation_points(
        tree, approved_artifacts(session, document.id), model_id=embedder.model_id
    )
    claims = claim_points(session, document.id, model_id=embedder.model_id)  # papers only
    upsert_document(client, document)
    document_id = document.id
    release(session)  # everything is read: no transaction open while embedding
    common: dict[str, Any] = {"embedder": embedder, "force": force}
    block_counts = sync_points(
        client, Collection.BLOCKS, document_id, blocks, avg_len=BLOCKS_AVG_LEN, **common
    )
    distillation_counts = sync_points(
        client,
        Collection.DISTILLATIONS,
        document_id,
        distillations,
        avg_len=DISTILLATIONS_AVG_LEN,
        **common,
    )
    claim_counts = sync_points(
        client, Collection.CLAIMS, document_id, claims, avg_len=CLAIMS_AVG_LEN, **common
    )
    return {
        "document_id": str(document_id),
        "model_id": embedder.model_id,
        "blocks": asdict(block_counts),
        "distillations": asdict(distillation_counts),
        "claims": asdict(claim_counts),
    }


def rebuild_all(
    session: Session,
    *,
    embedder: Embedder,
    client: "QdrantClient | None" = None,
    force: bool = False,
) -> dict[str, Any]:
    """Re-derive the whole index from Postgres (D1). Idempotent; incremental unless `force`.

    `force` also recreates collections whose dense size no longer matches the embedder.
    Documents deleted from Postgres are removed from Qdrant.
    """
    client = client or get_client()
    try:
        report = ensure_collections(dense_dim=embedder.dense_dim, client=client)
    except CollectionMismatchError:
        if not force:
            raise
        report = ensure_collections(dense_dim=embedder.dense_dim, client=client, recreate=True)
    documents = list(all_documents(session))
    results = [
        index_document(session, d, embedder=embedder, client=client, force=force) for d in documents
    ]
    orphans = indexed_document_ids(client) - {str(d.id) for d in documents}
    for orphan in sorted(orphans):
        delete_document(client, orphan)
    return {
        "collections_created": report.created,
        "documents": len(results),
        "orphans_removed": len(orphans),
        "embedded": sum(r["blocks"]["embedded"] + r["distillations"]["embedded"] for r in results),
        "deleted": sum(r["blocks"]["deleted"] + r["distillations"]["deleted"] for r in results),
    }
