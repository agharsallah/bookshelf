"""What a selector hands a skill: its exact input, and what an answer to it may cite."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any


class SelectorError(ValueError):
    """The scope cannot produce inputs (unknown anchor, nothing to distil yet, ...)."""


@dataclass(frozen=True, slots=True)
class Selection:
    inputs: dict[str, Any]
    source_words: int  # words of source text under the scope: the compression denominator
    valid_anchors: frozenset[str]
    images: tuple[Path, ...] = ()  # absolute, for the CLI's `--add-dir`; never hashed
    element: dict[str, Any] | None = None
    # What the skill could see: the scope's subtree plus every anchor named anywhere in
    # `inputs` (e.g. the blocks section notes cite). None: every valid anchor.
    visible_anchors: frozenset[str] | None = None
    # Book-wide inputs: the chapters offered, for the `coverage_min` gate. Empty: no check.
    chapters: tuple[str, ...] = ()

    def prompt_inputs(self) -> dict[str, Any]:
        """`inputs` as the batch prompt shows them: the element's media-relative
        `image_path` resolved to the absolute file the CLI must read. `inputs` itself (and
        so `input_hash`, and the interactive inputs endpoint) keeps the relative path."""
        element = self.inputs.get("element")
        if not self.images or not isinstance(element, dict) or "image_path" not in element:
            return self.inputs
        return {**self.inputs, "element": {**element, "image_path": str(self.images[0])}}
