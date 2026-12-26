"""Is a quote really in the paper? Compared after undoing what PDFs and models change:
line breaks, words split at a line end, ligatures, curly quotes, long dashes and case."""

import re
import unicodedata
from typing import Any

MIN_QUOTES, MAX_QUOTES = 2, 4
MIN_CHARS, MAX_CHARS = 20, 300

_SAME = str.maketrans(
    {
        "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
        "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2212": "-",
        "\u00ad": "-",
    }
)  # fmt: skip
# "exam-\nple" is "example" but "state-of-\nthe-art" keeps its hyphen, and nothing tells them
# apart: a hyphen between two letters is left out on both sides.
_LETTER_HYPHEN = re.compile(r"(?<=[^\W\d_])-\s*(?=[^\W\d_])")


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text.translate(_SAME))
    return " ".join(_LETTER_HYPHEN.sub("", text).split()).casefold()


class QuoteChecker:
    """Checks quotes against one text, normalised once."""

    def __init__(self, source: str) -> None:
        self._source = normalise(source)

    def found(self, quote: str) -> bool:
        wanted = normalise(quote)
        return len(quote.strip()) >= MIN_CHARS and wanted in self._source

    def problems(self, output: dict[str, Any]) -> list[str]:
        """What to send back: quotes that are not in the text, or too few or too long ones."""
        quotes = output["quotes"]
        out = []
        for quote in quotes:
            text = quote["text"]
            if not MIN_CHARS <= len(text.strip()) <= MAX_CHARS:
                out.append(f"quote {text[:80]!r}: use {MIN_CHARS} to {MAX_CHARS} characters")
            elif not self.found(text):
                out.append(
                    f"quote {text[:80]!r} is not in the text word for word: "
                    "copy one continuous passage exactly"
                )
        if not MIN_QUOTES <= len(quotes) <= MAX_QUOTES:
            out.append(f"give {MIN_QUOTES} to {MAX_QUOTES} quotes, not {len(quotes)}")
        if not any(quote["supports"] == "key_result" for quote in quotes):
            out.append("at least one quote must support key_result")
        return out

    def keep(self, quotes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Only the quotes that are in the text."""
        return [quote for quote in quotes if self.found(quote["text"])][:MAX_QUOTES]
