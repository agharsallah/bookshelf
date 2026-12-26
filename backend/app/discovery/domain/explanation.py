"""Can an explanation be trusted and drawn? Checks on the render blocks a skill returns.

A diagram that names a missing node, or a chart whose series do not fit its axis, cannot be
drawn: the reply is refused. A quote that is not in the paper, or a chart or table with a number
the paper does not have, is sent back once and then left out.
"""

import re
from collections.abc import Iterable
from typing import Any

from app.discovery.domain.quotes import QuoteChecker

Block = dict[str, Any]
PICTURES = frozenset({"diagram", "chart"})

_NUMBER = re.compile(r"\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|(?<!\d)\.\d+")


def numbers(text: str) -> set[float]:
    """Every number written in `text`, without its sign: "1,200" and "1200" are one."""
    return {float(found.replace(",", "")) for found in _NUMBER.findall(text)}


def has_picture(blocks: Iterable[Block]) -> bool:
    return any(block["type"] in PICTURES for block in blocks)


def drawing_problems(blocks: Iterable[Block]) -> list[str]:
    """Diagrams and charts that could not be drawn, phrased for the model's retry."""
    out = []
    for block in blocks:
        if block["type"] == "diagram":
            ids = [node["id"] for node in block["nodes"]]
            if len(ids) != len(set(ids)):
                out.append("diagram: two nodes share an id")
            ends = {end for edge in block["edges"] for end in (edge["from"], edge["to"])}
            if lost := sorted(ends - set(ids)):
                out.append(f"diagram: edges name nodes that do not exist: {', '.join(lost)}")
        elif block["type"] == "chart":
            wanted = len(block["x"]["values"])
            for series in block["series"]:
                if len(series["values"]) != wanted:
                    out.append(
                        f"chart: series {series['name']!r} has {len(series['values'])} values "
                        f"for {wanted} on the x axis"
                    )
    return out


class SourceCheck:
    """Compares blocks with the text they were written from."""

    def __init__(self, source: str) -> None:
        self._quotes = QuoteChecker(source)
        self._numbers = numbers(source)

    def problem(self, block: Block) -> str | None:
        if block["type"] == "quote" and not self._quotes.found(block["text"]):
            return f"quote {block['text'][:80]!r} is not in the text word for word"
        if block["type"] in ("chart", "table"):
            unknown = sorted(_shown(block) - self._numbers)
            if unknown:
                listed = ", ".join(f"{n:g}" for n in unknown[:8])
                return f"{block['type']}: these numbers are not in the text: {listed}"
        return None

    def problems(self, blocks: Iterable[Block]) -> list[str]:
        return [found for block in blocks if (found := self.problem(block))]

    def keep(self, blocks: Iterable[Block]) -> list[Block]:
        return [block for block in blocks if self.problem(block) is None]


def _shown(block: Block) -> set[float]:
    """The numbers a chart plots, or a table's cells hold."""
    if block["type"] == "chart":
        return {abs(float(v)) for s in block["series"] for v in s["values"] if v is not None}
    return {n for row in block["rows"] for cell in row for n in numbers(cell["text"])}


def without_cites(value: Any) -> Any:
    """The paper is not on the shelf, so an anchor in a reply points nowhere."""
    if isinstance(value, dict):
        return {k: [] if k == "cites" else without_cites(v) for k, v in value.items()}
    return [without_cites(v) for v in value] if isinstance(value, list) else value
