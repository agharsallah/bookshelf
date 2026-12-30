"""What a page is made of before it has structure: lines and blocks, with their place and type."""

from dataclasses import dataclass, field
from functools import cached_property

from app.library.domain.structure.model import Bbox
from app.library.domain.structure.text import join_lines


@dataclass(slots=True)
class Line:
    page: int  # 1-based
    bbox: Bbox
    text: str
    size: float
    bold: bool = False
    italic: bool = False
    mono: bool = False
    math_chars: int = 0
    sup_markers: list[str] = field(default_factory=list)


@dataclass
class Block:
    """Consecutive lines that read as one unit. `column` is set by `reading_order()`;
    `pieces` > 1 marks a display formula glued from several MuPDF blocks (`equations`)."""

    page: int
    lines: list[Line]
    column: tuple[float, float] = (0.0, 0.0)
    pieces: int = 1

    @cached_property
    def bbox(self) -> Bbox:
        return (
            min(line.bbox[0] for line in self.lines),
            min(line.bbox[1] for line in self.lines),
            max(line.bbox[2] for line in self.lines),
            max(line.bbox[3] for line in self.lines),
        )

    @cached_property
    def text(self) -> str:
        return join_lines([line.text for line in self.lines])

    @cached_property
    def size(self) -> float:
        """Character-weighted font size."""
        total = sum(len(line.text) for line in self.lines) or 1
        return sum(line.size * len(line.text) for line in self.lines) / total

    @property
    def bold(self) -> bool:
        return all(line.bold for line in self.lines)

    @property
    def italic(self) -> bool:
        return sum(line.italic for line in self.lines) * 2 > len(self.lines)

    @property
    def mono(self) -> bool:
        return all(line.mono for line in self.lines)

    @property
    def math_fraction(self) -> float:
        chars = sum(len(line.text.strip()) for line in self.lines) or 1
        return sum(line.math_chars for line in self.lines) / chars

    @property
    def sup_markers(self) -> list[str]:
        return [m for line in self.lines for m in line.sup_markers]
