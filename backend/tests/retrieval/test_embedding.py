"""`FastEmbedEmbedder.dense` keeps the model's memory small without changing its answers."""

from collections.abc import Iterator
from itertools import batched
from typing import Any, cast

from app.retrieval.infrastructure.embedding import DENSE_BATCH, FastEmbedEmbedder


class RecordingModel:
    """Stands in for FastEmbed: a text's vector is its length; keeps the batches it was given."""

    def __init__(self) -> None:
        self.batches: list[tuple[str, ...]] = []

    def embed(self, documents: list[str], batch_size: int = 256) -> Iterator[list[float]]:
        for batch in batched(documents, batch_size):
            self.batches.append(batch)
            yield from ([float(len(text))] for text in batch)


def _embedder() -> tuple[FastEmbedEmbedder, RecordingModel]:
    embedder, model = FastEmbedEmbedder(), RecordingModel()
    embedder._dense = cast(Any, model)
    return embedder, model


def test_vectors_come_back_in_the_order_of_the_texts() -> None:
    embedder, _ = _embedder()
    lengths = [900, 3, 50, 3, 4000, 1, *range(20, 0, -1)]
    assert embedder.dense(["x" * n for n in lengths]) == [[float(n)] for n in lengths]


def test_one_long_text_is_not_read_with_many_short_ones() -> None:
    embedder, model = _embedder()
    embedder.dense(["x" * 4000, *["short"] * 63])
    assert max(len(batch) for batch in model.batches) <= DENSE_BATCH
    padded = sum(len(batch) * max(map(len, batch)) for batch in model.batches)
    assert padded <= DENSE_BATCH * 4000 + 64 * len("short")


def test_no_texts_need_no_vectors() -> None:
    assert _embedder()[0].dense([]) == []
