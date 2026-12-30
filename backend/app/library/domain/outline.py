"""A document as nested items: every node with its children, in sibling order."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models import Node


@dataclass(slots=True)
class TreeItem:
    """A node and its children, in sibling order."""

    node: Node
    children: list[TreeItem] = field(default_factory=list)

    def walk(self) -> Iterable[TreeItem]:
        """This item, then its descendants, in reading (pre-)order."""
        yield self
        for child in self.children:
            yield from child.walk()


def build_tree(nodes: Sequence[Node]) -> list[TreeItem]:
    """Assemble nodes into trees. Roots are nodes whose parent is absent from `nodes`.

    Children keep the order they appear in `nodes`, so pass them sorted by ordinal (or in
    reading order). Linear time; no per-node queries.
    """
    items = {node.id: TreeItem(node) for node in nodes}
    roots: list[TreeItem] = []
    for node in nodes:
        parent = items.get(node.parent_id) if node.parent_id is not None else None
        (parent.children if parent is not None else roots).append(items[node.id])
    for item in items.values():
        item.children.sort(key=lambda child: child.node.ordinal)
    roots.sort(key=lambda root: root.node.ordinal)
    return roots


def walk(roots: Iterable[TreeItem]) -> Iterable[TreeItem]:
    for root in roots:
        yield from root.walk()
