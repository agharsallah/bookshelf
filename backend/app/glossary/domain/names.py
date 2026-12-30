"""When two names are the same word, and where a word stands in a text. No I/O.

The frontend finds words the same way (`frontend/src/lib/glossary/match.ts`);
`contracts/glossary-names.cases.json` keeps the two in step.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping

MIN_NAME = 2
_WORD = re.compile(r"[^\W_]+[+#]*")
# What may stand between two words of one name: spaces and hyphens, or the dot of `tf.idf`.
_GAP = re.compile(r"[\s\u2010-\u2013-]*|[.&/'\u2019]")
_ACRONYM = re.compile(r"^(?P<name>.+?)\s*\((?P<short>[^()]+)\)$")


def key(name: str) -> str:
    """What a name is filed under: `Fine-tuning`, `fine tuning` and `finetuning` are one word,
    and so are `LLM` and `LLMs`."""
    plain = unicodedata.normalize("NFKC", name).casefold()
    plain = re.sub(r"[^\w+#]|_", "", plain)
    return plain[:-1] if len(plain) > 3 and re.search(r"[^s]s$", plain) else plain


def spellings(names: Iterable[str]) -> list[str]:
    """The names without repeats; `Large language model (LLM)` is two of them."""
    out: dict[str, str] = {}
    for given in names:
        name = " ".join(given.split())
        both = _ACRONYM.match(name)
        for part in (both["name"], both["short"]) if both else (name,):
            if len(part) >= MIN_NAME and key(part):
                out.setdefault(key(part), part)
    return list(out.values())


def as_written(name: str) -> bool:
    """`RAG`, `LoRA` and `GPT-4` count only in their own capitals: `rag` is another word."""
    return " " not in name and any(c.isupper() for c in name[1:])


class Finder[T]:
    """Finds words in texts by any of their names. The longest name wins where two overlap.

    It looks up each run of words in a table instead of trying every name, so thousands of
    names cost no more than a few."""

    def __init__(self, names: Mapping[str, T]) -> None:
        self._names = {key(name): (name, word) for name, word in names.items()}
        # One more than the longest name has: `fine tuning` is `finetuning` in two words.
        self._longest = 1 + max((len(_WORD.findall(name)) for name in names), default=0)

    def find(self, text: str) -> list[T]:
        """Each word of the text once, in the order they appear."""
        words, found, at = list(_WORD.finditer(text)), {}, 0
        while at < len(words):
            run = 1
            while (
                run < self._longest
                and at + run < len(words)
                and _GAP.fullmatch(text, words[at + run - 1].end(), words[at + run].start())
            ):
                run += 1
            while (
                run
                and (hit := self._named(text[words[at].start() : words[at + run - 1].end()]))
                is None
            ):
                run -= 1
            if run and hit is not None:
                found[id(hit)] = hit
            at += max(run, 1)
        return list(found.values())

    def _named(self, run: str) -> T | None:
        """The word this run of the text is; `losses` is filed under `loss`."""
        for text in (run, re.sub("(?i:es)$", "", run)):
            name, word = self._names.get(key(text), (None, None))
            if name is not None and (
                not as_written(name) or _letters(run).startswith(_letters(name))
            ):
                return word
        return None


def _letters(name: str) -> str:
    return re.sub(r"[^\w+#]|_", "", name)
