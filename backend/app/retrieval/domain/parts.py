"""A long artifact in parts, so that all of it can be found by meaning.

The embedding model and the reranker read about 512 tokens; what comes after is not seen.
An artifact body is therefore cut along its render blocks into parts that fit, and each part
becomes one point. A part that starts mid-section repeats the section's heading, and each
part knows which blocks it covers, so an answer can be built around the part that matched.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from app.distillation.domain.bodies import iter_objects
from app.distillation.domain.render_markdown import body_blocks

PART_WORDS = 260  # about 350-400 tokens of English prose, under the 512 the model reads
_TEXT_KEYS = ("title", "term", "question", "caption", "text")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True, slots=True)
class Part:
    text: str
    first: int  # index into `body_blocks(body)` of the first block covered
    last: int


def block_text(block: Any) -> str:
    """Every text-bearing field of a render block (headings, spans, terms, captions), one
    per line, in reading order."""
    return "\n".join(
        obj[k]
        for obj in iter_objects(block)
        for k in _TEXT_KEYS
        if isinstance(obj.get(k), str) and obj[k]
    )


def _words(text: str) -> int:
    return len(text.split())


def _cut(text: str) -> Iterator[str]:
    """`text` whole when it fits; else its lines, then sentences, then runs of words."""
    if _words(text) <= PART_WORDS:
        yield text
        return
    pieces = [p for p in text.split("\n") if p.strip()]
    if len(pieces) == 1:
        pieces = _SENTENCE_END.split(text)
    if len(pieces) == 1:
        words = text.split()
        pieces = [" ".join(words[i : i + PART_WORDS]) for i in range(0, len(words), PART_WORDS)]
    for piece in pieces:
        yield from _cut(piece)


def parts_of(body: dict[str, Any]) -> list[Part]:
    """The parts of an artifact body in reading order; none for a body without text."""
    parts: list[Part] = []
    lines: list[str] = []
    first = last = 0
    heading: str | None = None

    def close() -> None:
        if lines and lines != [heading]:
            parts.append(Part("\n".join(lines), first, last))
        lines.clear()

    for index, block in enumerate(body_blocks(body)):
        text = block_text(block)
        if not text:
            continue
        is_heading = block.get("type") == "heading"
        if is_heading:
            if _words("\n".join(lines)) >= PART_WORDS // 2:
                close()  # a new section starts a new part once this one is worth keeping
            heading = text
        for piece in _cut(text):
            if lines and _words("\n".join(lines)) + _words(piece) > PART_WORDS:
                close()
            if not lines:
                first = index
                if heading is not None and not is_heading:
                    lines.append(heading)
            lines.append(piece)
            last = index
    if lines == [heading] and not parts:  # nothing but a heading: still worth finding
        parts.append(Part(lines[0], first, last))
    else:
        close()
    return parts
