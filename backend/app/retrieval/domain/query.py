"""Reading a query: numbers in any spelling, and words in quotes."""

import re

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20,
}  # fmt: skip

_ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}

_QUOTED = re.compile(r"[\"“”]([^\"“”]{2,})[\"“”]")

_LEXICAL = re.compile(
    r"\b(?:exact(?:ly)?\s+(?:phrase|wording|words|quote)|verbatim|word\s+for\s+word)\b",
    re.IGNORECASE,
)

_LEXICAL_LEAD = re.compile(
    r"^\s*(?:find|search|where|show)?\s*(?:me\s+)?(?:the\s+)?(?:exact(?:ly)?\s+"
    r"(?:phrase|wording|words|quote)|verbatim|word\s+for\s+word)\s*[:,]?\s*",
    re.IGNORECASE,
)


def parse_number(token: str) -> int | None:
    token = token.lower()
    if token.isdigit():
        return int(token)
    if token in NUMBER_WORDS:
        return NUMBER_WORDS[token]
    if token and all(ch in _ROMAN for ch in token):
        values = [_ROMAN[ch] for ch in token]
        return sum(
            -v if i + 1 < len(values) and v < values[i + 1] else v for i, v in enumerate(values)
        )
    return None


def normalise(query: str) -> str:
    return " ".join(query.lower().split())


def lexical_phrase(query: str) -> str:
    quoted = _QUOTED.search(query)
    if quoted:
        return quoted.group(1).strip()
    return _LEXICAL_LEAD.sub("", query).strip(" \t'\"?.!") or query.strip()


def is_lexical(query: str) -> bool:
    return bool(_QUOTED.search(query) or _LEXICAL.search(query))
