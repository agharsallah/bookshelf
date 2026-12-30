"""A document's points in Qdrant: read, compared, embedded where they changed, and deleted."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from qdrant_client import QdrantClient, models

from app.models import Document
from app.retrieval.domain.points import PointSpec, document_payload
from app.retrieval.infrastructure.client import Collection, collection_name
from app.retrieval.infrastructure.collections import DENSE, SPARSE
from app.retrieval.infrastructure.embedding import Embedder

BATCH = 64

_SCROLL_PAGE = 256


@dataclass(slots=True)
class SyncCounts:
    embedded: int = 0
    unchanged: int = 0
    payload_updated: int = 0
    deleted: int = 0


def _by_document(document_id: uuid.UUID | str) -> models.Filter:
    return models.Filter(
        must=[
            models.FieldCondition(
                key="document_id", match=models.MatchValue(value=str(document_id))
            )
        ]
    )


def existing_points(
    client: QdrantClient, name: str, document_id: uuid.UUID
) -> dict[str, dict[str, Any]]:
    """Every point of the document in `name`: id → payload."""
    found: dict[str, dict[str, Any]] = {}
    offset: models.ExtendedPointId | None = None
    while True:
        records, offset = client.scroll(
            name,
            scroll_filter=_by_document(document_id),
            limit=_SCROLL_PAGE,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        found.update({str(r.id): dict(r.payload or {}) for r in records})
        if offset is None:
            return found


def _upsert(
    client: QdrantClient,
    name: str,
    specs: Sequence[PointSpec],
    embedder: Embedder,
    avg_len: float,
) -> None:
    for start in range(0, len(specs), BATCH):
        batch = specs[start : start + BATCH]
        texts = [s.text for s in batch]
        dense = embedder.dense(texts)
        sparse = embedder.sparse(texts, avg_len=avg_len)
        client.upsert(
            name,
            points=[
                models.PointStruct(id=s.id, vector={DENSE: d, SPARSE: v}, payload=s.payload)
                for s, d, v in zip(batch, dense, sparse, strict=True)
            ],
            wait=True,
        )


def sync_points(
    client: QdrantClient,
    collection: Collection,
    document_id: uuid.UUID,
    specs: Sequence[PointSpec],
    *,
    embedder: Embedder,
    avg_len: float,
    force: bool = False,
) -> SyncCounts:
    """Make `collection` hold exactly `specs` for the document."""
    name = collection_name(collection)
    current = existing_points(client, name, document_id)
    counts = SyncCounts()
    wanted = {s.id for s in specs}
    stale: list[models.ExtendedPointId] = [pid for pid in current if pid not in wanted]
    if stale:
        client.delete(name, points_selector=models.PointIdsList(points=stale), wait=True)
        counts.deleted = len(stale)
    to_embed: list[PointSpec] = []
    for spec in specs:
        stored = current.get(spec.id)
        if (
            force
            or stored is None
            or stored.get("content_hash") != spec.content_hash
            or stored.get("model_id") != embedder.model_id
        ):
            to_embed.append(spec)
        elif stored != spec.payload:
            client.overwrite_payload(name, payload=spec.payload, points=[spec.id], wait=True)
            counts.payload_updated += 1
        else:
            counts.unchanged += 1
    _upsert(client, name, to_embed, embedder, avg_len)
    counts.embedded = len(to_embed)
    return counts


def upsert_document(client: QdrantClient, document: Document) -> None:
    client.upsert(
        collection_name(Collection.DOCUMENTS),
        points=[
            models.PointStruct(id=str(document.id), vector={}, payload=document_payload(document))
        ],
        wait=True,
    )


def delete_document(client: QdrantClient, document_id: uuid.UUID | str) -> None:
    """Drop every point of a document from every collection. A collection that does not
    exist yet (nothing was ever embedded into this store) holds nothing to drop."""
    for collection in (Collection.BLOCKS, Collection.DISTILLATIONS, Collection.CLAIMS):
        if client.collection_exists(collection_name(collection)):
            client.delete(
                collection_name(collection),
                points_selector=models.FilterSelector(filter=_by_document(document_id)),
                wait=True,
            )
    if client.collection_exists(collection_name(Collection.DOCUMENTS)):
        client.delete(
            collection_name(Collection.DOCUMENTS),
            points_selector=models.PointIdsList(points=[str(document_id)]),
            wait=True,
        )


def indexed_document_ids(client: QdrantClient) -> set[str]:
    ids: set[str] = set()
    offset: models.ExtendedPointId | None = None
    while True:
        records, offset = client.scroll(
            collection_name(Collection.DOCUMENTS),
            limit=_SCROLL_PAGE,
            offset=offset,
            with_payload=False,
            with_vectors=False,
        )
        ids.update(str(r.id) for r in records)
        if offset is None:
            return ids
