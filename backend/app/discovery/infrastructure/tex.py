r"""Author names of the arXiv feed: `Tom\'a\v{s} Pevn\'y (CTU)` → `Tomáš Pevný`."""

import re
import unicodedata

_ACCENTS = {
    "'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303", "=": "\u0304",
    ".": "\u0307", "u": "\u0306", "v": "\u030c", "H": "\u030b", "c": "\u0327", "k": "\u0328",
    "r": "\u030a", "d": "\u0323", "b": "\u0331",
}  # fmt: skip
_LETTERS = {
    "ss": "ß", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ", "aa": "å", "AA": "Å", "o": "ø",
    "O": "Ø", "l": "ł", "L": "Ł", "i": "i", "j": "j", "dh": "ð", "DH": "Ð", "th": "þ", "TH": "Þ",
}  # fmt: skip
_LETTER = re.compile(r"\\(" + "|".join(sorted(_LETTERS, key=len, reverse=True)) + r")(?![A-Za-z])")
# A symbol accent takes the next letter; a letter accent (\v, \c…) needs a brace or a space.
_SYMBOL_ACCENT = re.compile(r"""\\(['`^"~=.])\s*(?:\{([^\W\d_])\}|([^\W\d_]))""")
_LETTER_ACCENT = re.compile(r"\\([uvHckrdb])(?:\s*\{([^\W\d_])\}|\s+([^\W\d_]))")
_COMMAND = re.compile(r"\\[A-Za-z]+")
_PARENTHESES = re.compile(r"\([^()]*\)")


def plain(text: str) -> str:
    """TeX accents and letters as Unicode; other commands and braces are dropped."""
    if "\\" in text or "{" in text:
        text = _LETTER.sub(lambda m: _LETTERS[m.group(1)], text)
        text = re.sub(r"\{([ij])\}", r"\1", text)
        for pattern in (_SYMBOL_ACCENT, _LETTER_ACCENT):
            text = pattern.sub(lambda m: (m[2] or m[3]) + _ACCENTS[m[1]], text)
        text = re.sub(r"[{}\\]", "", _COMMAND.sub("", text))
    return unicodedata.normalize("NFC", re.sub(r"\s+", " ", text)).strip()


def author_names(creators: str) -> tuple[str, ...]:
    """The names of a comma-separated `dc:creator`, without affiliations in parentheses."""
    while (shorter := _PARENTHESES.sub("", creators)) != creators:
        creators = shorter
    return tuple(name for part in creators.split(",") if (name := plain(part)))
