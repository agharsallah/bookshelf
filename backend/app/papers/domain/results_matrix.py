"""The results of a set of papers as one matrix."""

import uuid
from typing import Any

from app.papers.domain.compare import Canon, PaperResults, compare


def results_matrix(
    results: list[tuple[str, list[dict[str, Any]]]], canon: Canon | None = None
) -> dict[str, Any]:
    """Pivot `(slug, results_table rows)` pairs into method by (dataset, metric), through
    `papers.compare` (names joined by concept `canon`, else case- and space-insensitively).

    Columns sort by name; rows are (method, paper, setting), by method then paper order. A
    cell is `{value, unit, cite}` (its first cite, as given) or None; a cell reported twice
    keeps the first.
    """
    ids = {slug: uuid.uuid5(uuid.NAMESPACE_URL, slug) for slug, _ in results}
    slugs = {v: k for k, v in ids.items()}
    matrix = compare([PaperResults(ids[slug], table) for slug, table in results], canon)
    order = {c.key: i for i, c in enumerate(matrix.columns)}
    rows: list[dict[str, Any]] = []
    for row in matrix.rows:
        grouped: dict[tuple[uuid.UUID, str | None], dict[str, Any]] = {}
        for cell in row.cells:
            meta = grouped.setdefault(
                (cell.document_id, cell.setting),
                {"method": row.method, "setting": cell.setting,
                 "paper": slugs[cell.document_id], "is_proposed": False,
                 "cells": [None] * len(order)},
            )  # fmt: skip
            meta["is_proposed"] |= cell.is_proposed
            slot = order[cell.column]
            if meta["cells"][slot] is None:
                meta["cells"][slot] = {"value": cell.value, "unit": cell.unit,
                                       "cite": cell.cites[0] if cell.cites else None}  # fmt: skip
        rows.extend(sorted(grouped.values(), key=lambda m: list(ids).index(m["paper"])))
    return {
        "columns": [
            {"dataset": c.dataset, "metric": c.metric, "higher_is_better": c.higher_is_better}
            for c in matrix.columns
        ],
        "rows": rows,
    }
