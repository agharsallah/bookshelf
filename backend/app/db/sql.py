"""Small SQL helpers shared by the query services."""

import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import ColumnElement, Text, Uuid, cast, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import ARRAY

# Share (0 to 1) of the lexemes of `:q` that the tsvector `{words}` holds; null when `:q` has
# none. Ranking by it puts a text with more of the question's words first, however short it is.
WORD_SHARE = (
    "(select avg((({words}) @@ quote_literal(l)::tsquery)::int) "
    "from unnest(tsvector_to_array(to_tsvector('english', :q))) l)"
)


def escape_like(value: str) -> str:
    """Escape `%`, `_` and `\\` so user input matches literally inside a LIKE pattern."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def contains_pattern(value: str) -> str:
    return f"%{escape_like(value)}%"


# Anchors below `c.anchor`, as the range `nodes_under_anchor_idx` can walk: "0" is the character
# after "/". In a lateral subquery it is one short index scan for each `c`.
NODES_BELOW = (
    "n.document_id = c.document_id "
    "and n.anchor ~>=~ (c.anchor || '/') and n.anchor ~<~ (c.anchor || '0')"
)


def anchor_under(column: Any, prefix: str) -> ColumnElement[bool]:
    """`column` is `prefix` or a descendant of it, respecting segment boundaries.

    `ch03` matches `ch03` and `ch03/s01/p002`, never `ch030`. Served by the
    `nodes_under_anchor_idx` (text_pattern_ops) index.
    """
    prefix = prefix.rstrip("/")
    return or_(column == prefix, column.like(f"{escape_like(prefix)}/%", escape="\\"))


def one_of(column: Any, ids: Iterable[uuid.UUID]) -> ColumnElement[bool]:
    """`column` is one of `ids`, sent as one array: `in_()` binds a parameter for each, and
    writing thousands of them out takes longer than the query."""
    found: ColumnElement[bool] = column == func.any(cast(list(ids), ARRAY(Uuid)))
    return found


def pair_in(
    document_id: Any, anchor: Any, pairs: Iterable[tuple[uuid.UUID, str]]
) -> ColumnElement[bool]:
    """`(document_id, anchor)` is one of `pairs`, sent as two arrays.

    `tuple_(...).in_(pairs)` binds two parameters per pair, and building and parsing that
    statement outweighs running it once there are hundreds. This one has two, always.
    """
    wanted = list(pairs)
    documents = cast([d for d, _ in wanted], ARRAY(Uuid))
    anchors = cast([a for _, a in wanted], ARRAY(Text))
    return tuple_(document_id, anchor).in_(select(func.unnest(documents), func.unnest(anchors)))
