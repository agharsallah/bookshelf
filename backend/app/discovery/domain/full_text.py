"""The part of a paper's text worth a prompt: no bibliography, and cut to a budget."""

import re

MAX_CHARS = 60_000  # about 15,000 tokens

GAP = "\n\n[… part of the paper left out …]\n\n"

_NUMBER = r"(?:(?:\d+|[IVX]+|[A-Z])(?:\.\d+)*\.?[ \t]+)?"

# "R EFERENCES": small capitals often come out of a PDF with a space after the first letter.
_REFERENCES = re.compile(
    rf"^[ \t]*{_NUMBER}(?:r ?eferences|b ?ibliography)[ \t]*:?[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)

# The rest of a heading line; ordinary words would let in sentences that start a line.
_REST = (
    r"(?:[ \t]+(?:[A-Z&][\w&,:-]*|and|of|on|for|with|the|in|to|future|work|results|analysis))*"
    r"[ \t]*$"
)

_RESULTS = re.compile(
    rf"^[ \t]*{_NUMBER}(?:Experiment(?:s|al)?|E ?XPERIMENT(?:S|AL)?|(?:Main )?Results?"
    rf"|R ?ESULTS?|Evaluations?|E ?VALUATIONS?|Findings){_REST}",
    re.MULTILINE,
)

_CONCLUSION = re.compile(
    rf"^[ \t]*{_NUMBER}(?:Conclusions?|C ?ONCLUSIONS?|Concluding|Discussion|D ?ISCUSSION"
    rf"|Limitations?|L ?IMITATIONS?){_REST}",
    re.MULTILINE,
)

_YEAR = re.compile(r"\b(?:19|20)\d\d")


def without_references(text: str) -> str:
    """Everything before the bibliography. Its heading has years after it and is not on the
    first pages, where a table of contents may list "References"."""
    for heading in _REFERENCES.finditer(text, len(text) // 10):
        if len(_YEAR.findall(text, heading.end(), heading.end() + 2000)) >= 3:
            return text[: heading.start()].rstrip()
    return text


def condense(text: str, limit: int = MAX_CHARS) -> str:
    """`text`, or its beginning (half), results and conclusion (a quarter each), in order."""
    if len(text) <= limit:
        return text
    quarter = limit // 4
    head = 2 * quarter
    conclusions = [m.start() for m in _CONCLUSION.finditer(text, head)]
    # "Limitations" often stands just before "Conclusion": start at the first of the group.
    end = next((c for c in conclusions if c >= conclusions[-1] - quarter // 2), None)
    if end is None:
        end = len(text) - quarter
    results = _RESULTS.search(text, head)
    middle = results.start() if results and results.start() < end else head
    parts = [(0, head), (middle, min(middle + quarter, end)), (end, end + quarter)]
    out = ""
    last = 0
    for start, stop in parts:
        if start >= stop:
            continue
        out += (GAP if start > last else "") + text[start:stop]
        last = stop
    return out
