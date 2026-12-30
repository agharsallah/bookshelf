"""The document tree: outline, leaves in reading order, and one node's subtree.

Every read is a single query. Structure is rebuilt in memory from `parent_id` links
(`build_tree`), and reading order comes from a recursive CTE that carries each node's
path of sibling ordinals, so ordering never depends on how anchors happen to sort.
"""

import uuid

from sqlalchemy import CTE, ColumnElement, func
from sqlalchemy.dialects.postgresql import array
from sqlmodel import Session, col, select

from app.db.sql import anchor_under
from app.library.domain.outline import TreeItem, build_tree
from app.library.domain.tree import Tree
from app.library.domain.vocabulary import CONTAINER_KINDS, LEAF_KINDS
from app.models import Document, Node
from app.shared.errors import NotFoundError

# Upper bound on the nodes one `GET /nodes/...` subtree returns.
SUBTREE_CAP = 2000


def load_tree(
    session: Session, document_id: uuid.UUID, *, depth: int | None, include_blocks: bool
) -> list[TreeItem]:
    """The outline: containers only, or every node with `include_blocks`.

    `depth` counts levels from the shallowest node (1 = top level only); `None` = all.
    """
    query = select(Node).where(Node.document_id == document_id)
    if not include_blocks:
        query = query.where(col(Node.kind).in_(CONTAINER_KINDS))
    if depth is not None:
        top = select(func.min(Node.depth)).where(Node.document_id == document_id).scalar_subquery()
        query = query.where(Node.depth < top + depth)
    nodes = session.exec(query.order_by(col(Node.depth), col(Node.ordinal))).all()
    return build_tree(nodes)


def _reading_order(document_id: uuid.UUID, root_id: uuid.UUID | None = None) -> CTE:
    """Recursive CTE of `(id, path)`: path = sibling ordinals from the root down.

    Ordering by `path` is a pre-order walk, i.e. reading order. From the document's roots,
    or from `root_id` for a subtree.
    """
    start = select(col(Node.id), array([col(Node.ordinal)]).label("path")).where(
        Node.document_id == document_id
    )
    if root_id is None:
        start = start.where(col(Node.parent_id).is_(None))
    else:
        start = start.where(Node.id == root_id)
    tree = start.cte("reading_order", recursive=True)
    child = select(col(Node.id), func.array_append(tree.c.path, Node.ordinal)).join(
        tree, col(Node.parent_id) == tree.c.id
    )
    return tree.union_all(child)


def list_blocks(
    session: Session,
    document_id: uuid.UUID,
    *,
    anchor_prefix: str | None,
    limit: int,
    offset: int,
) -> tuple[list[Node], int]:
    """Leaves in reading order, optionally under `anchor_prefix` (segment-aware)."""
    wanted: list[ColumnElement[bool]] = [
        col(Node.document_id) == document_id,
        col(Node.kind).in_(LEAF_KINDS),
    ]
    if anchor_prefix:
        wanted.append(anchor_under(col(Node.anchor), anchor_prefix))
    total = session.exec(select(func.count()).select_from(Node).where(*wanted)).one()
    # The page is chosen by id: sorting whole rows would carry every text of the book along.
    order = _reading_order(document_id)
    page = (
        select(col(Node.id), order.c.path)
        .join(order, order.c.id == Node.id)
        .where(*wanted)
        .order_by(order.c.path)
        .offset(offset)
        .limit(limit)
        .subquery()
    )
    rows = session.exec(select(Node).join(page, page.c.id == Node.id).order_by(page.c.path)).all()
    return list(rows), int(total)


def get_node(session: Session, document_id: uuid.UUID, anchor: str) -> Node:
    node = session.exec(
        select(Node).where(Node.document_id == document_id, Node.anchor == anchor)
    ).first()
    if node is None:
        raise NotFoundError(f"No node '{anchor}' in document {document_id}.")
    return node


def load_subtree(session: Session, node: Node, *, cap: int = SUBTREE_CAP) -> tuple[TreeItem, bool]:
    """`node` with its descendants (leaves included), capped at `cap` nodes.

    Truncation keeps a reading-order prefix, so the returned tree is always connected.
    Returns `(tree, truncated)`.
    """
    if not node.kind.is_container:
        return TreeItem(node), False
    order = _reading_order(node.document_id, node.id)
    rows = session.exec(
        select(Node).join(order, order.c.id == Node.id).order_by(order.c.path).limit(cap + 1)
    ).all()
    truncated = len(rows) > cap
    roots = build_tree(rows[:cap])
    return roots[0], truncated


def read_tree(session: Session, document: Document) -> Tree:
    """The whole document in memory, for whoever asks about scopes and leaves (one query)."""
    nodes = session.exec(
        select(Node).where(Node.document_id == document.id).order_by(col(Node.ordinal))
    ).all()
    return Tree.of(document, nodes)
