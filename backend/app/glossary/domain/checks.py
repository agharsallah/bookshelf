"""Is an explanation easy enough? What a program can tell: long sentences, unexplained
abbreviations, and hard words explained with other hard words. No I/O."""

import re
from collections.abc import Iterable, Mapping
from typing import Any

from app.glossary.domain.names import Finder, key, spellings

MAX_SENTENCE = 24  # words
# Abbreviations everybody reads without help.
EVERYDAY = frozenset(
    {"AI", "AIs", "ChatGPT", "TV", "PC", "OK", "US", "UK", "EU", "ID", "PDF", "GPS", "DNA", "FAQ"}
)
# Words of the field that sound ordinary to the people in it, and to nobody else.
JARGON = (
    "agent", "algorithm", "architecture", "baseline", "benchmark", "classifier", "dataset",
    "embedding", "fine-tuning", "framework", "gradient", "inference", "latency", "metric",
    "model", "neural network", "optimize", "parameter", "prompt", "token", "vector",
)  # fmt: skip
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_SHORT = re.compile(r"\b(?=\w*[A-Z]\w*[A-Z])\w{2,}\b")


def names_of(word: Mapping[str, Any]) -> list[str]:
    return spellings([word["term"], *word["also"]])


def usable(word: Mapping[str, Any], texts: str) -> bool:
    """A word no text writes would never be seen."""
    return bool(Finder(dict.fromkeys(names_of(word), True)).find(texts))


class EasyCheck:
    """What makes an explanation too hard for someone with no background. `hard`: names that
    need an explanation themselves, so they cannot be part of one."""

    def __init__(self, hard: Iterable[str]) -> None:
        self._hard = Finder({name: name for name in (*JARGON, *hard)})

    def problem(self, word: Mapping[str, Any]) -> str | None:
        """What to send back, or None when it is easy."""
        own = names_of(word)
        own_keys = {key(n) for n in own}
        text = f"{word['meaning']} {word['example']}"
        found = []
        if any(len(s.split()) > MAX_SENTENCE for s in _SENTENCE.split(text)):
            found.append(f"a sentence has more than {MAX_SENTENCE} words")
        if short := set(_SHORT.findall(text)) - set(_SHORT.findall(" ".join(own))) - EVERYDAY:
            found.append(f"{', '.join(sorted(short))} is not explained")
        if others := [h for h in self._hard.find(word["meaning"]) if key(h) not in own_keys]:
            found.append(f"the meaning needs a hard word: {', '.join(others)}")
        return "; ".join(found) or None
