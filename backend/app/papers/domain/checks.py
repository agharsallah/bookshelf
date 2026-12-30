"""Cross-field hard gates of the paper skills: rules a JSON Schema cannot state.

`distillation.application.execution.output_problems` runs `CHECKS[skill.name](output, selection)`
after the
schema and anchor gates pass (so shapes are guaranteed), in batch runs and interactive
imports alike; a problem fails the output and is sent back on the retry, phrased for the
model. Human edits keep D15's bypass (schema only). A new paper skill adds one entry.

    assess-paper       every score and checklist item cited; related shelf slugs exist
    review-paper       the verdict is cited
    make-notation      one entry per symbol; first_anchor is an input block at or before
                       every cited use
    make-journal-club  key_figure is one of the input figures (null only when there is none)
    extract-claims     keys and texts unique, every claim cited, a measured claim cites a
                       measurement (app.papers.domain.claims)
    extract-results    values finite, one row per (method, dataset, metric, setting)
    classify-citations ordinals offered and unique, each cites its own citing passages
                       (both app.papers.domain.extraction_checks)
    explain-math       formulas from the input with their LaTeX, every symbol explained,
                       the worked arithmetic right, diagrams whole (app.papers.domain.math_checks)
    describe-math      the LaTeX typesets: balanced, math mode only, the same in the math
                       block (app.papers.domain.latex_checks; a pipeline skill for every document)
    make-pills         quiz answers index a choice, threads hold 3-6 pills, no pill restates
                       a harvested one or another (app.pills.domain.checks; not a paper skill)
    compose-reading    through-line, then one part per offered chapter, then connections;
                       every see names another part (app.reading.domain.checks)
"""

import re
from collections.abc import Callable, Iterable
from typing import Any

from app.distillation.domain.bodies import cited_anchors
from app.distillation.domain.selection import Selection
from app.papers.domain.claims import check_claims
from app.papers.domain.extraction_checks import check_citations, check_results
from app.papers.domain.latex_checks import check_math_description
from app.papers.domain.math_checks import check_math_explainer
from app.pills.domain.checks import check_pill_set
from app.reading.domain.checks import check_reading_edition

Check = Callable[[dict[str, Any], Selection], list[str]]

_SPACE = re.compile(r"\s+")


def _uncited(spans: Iterable[dict[str, Any]]) -> bool:
    return not any(s.get("cites") for s in spans)


def check_assessment(output: dict[str, Any], selection: Selection) -> list[str]:
    problems = [
        f"scores: {s['criterion']} cites nothing; cite the passages the score rests on"
        for s in output["scores"]
        if _uncited(s["spans"])
    ]
    problems += [
        f"reproducibility: {r['item']} cites nothing; cite the passage that reports it, or "
        "for no/unknown the setup section where it would be stated"
        for r in output["reproducibility"]
        if _uncited(r["spans"])
    ]
    shelf = {p["slug"] for p in selection.inputs.get("shelf", {}).get("papers", [])}
    problems += [
        f"related_shelf: {item['slug']!r} is not a slug in inputs.shelf.papers"
        for item in output["related_shelf"]
        if item["slug"] not in shelf
    ]
    return problems


def check_review(output: dict[str, Any], selection: Selection) -> list[str]:
    if _uncited(output["verdict"]["spans"]):
        return ["verdict: the recommendation cites nothing; cite what it rests on"]
    return []


def symbol_key(latex: str) -> str:
    """Two spellings of one symbol (`d_k`, `d_{k}`, ` d_k `) share a key."""
    return _SPACE.sub("", latex).replace("{", "").replace("}", "")


def check_notation(output: dict[str, Any], selection: Selection) -> list[str]:
    order = {b["anchor"]: i for i, b in enumerate(selection.inputs.get("blocks", []))}
    problems: list[str] = []
    seen: dict[str, str] = {}
    for entry in output["symbols"]:
        symbol, first = entry["symbol_latex"], entry["first_anchor"]
        key = symbol_key(symbol)
        if key in seen:
            problems.append(f"symbols: {symbol!r} repeats {seen[key]!r}; merge them into one entry")
        seen.setdefault(key, symbol)
        if first not in order:
            problems.append(f"symbols: {symbol!r} first_anchor {first} is not in inputs.blocks")
            continue
        outside = sorted(a for a in cited_anchors(entry) if a not in order)
        if outside:
            problems.append(f"symbols: {symbol!r} cites blocks not in inputs.blocks: {outside}")
        earlier = sorted((a for a in entry["cites"] if order.get(a, 1 << 30) < order[first]),
                         key=order.__getitem__)  # fmt: skip
        if earlier:
            problems.append(
                f"symbols: {symbol!r} is cited at {earlier[0]} before its first_anchor {first}; "
                "first_anchor must be the first block that uses it"
            )
    return problems


def check_journal_club(output: dict[str, Any], selection: Selection) -> list[str]:
    offered = [f["anchor"] for f in selection.inputs.get("figures", [])]
    key = output["key_figure"]
    if key is None and offered:
        return ["key_figure: pick one of inputs.figures; it is null only when there are none"]
    if key is not None and key["anchor"] not in offered:
        listed = ", ".join(offered) or "none"
        return [f"key_figure: {key['anchor']} is not a figure; pick one of: {listed}"]
    return []


CHECKS: dict[str, Check] = {
    "assess-paper": check_assessment,
    "review-paper": check_review,
    "make-notation": check_notation,
    "make-journal-club": check_journal_club,
    "extract-claims": check_claims,  # app.papers.domain.claims
    "extract-results": check_results,  # app.papers.domain.extraction_checks
    "classify-citations": check_citations,
    "explain-math": check_math_explainer,  # app.papers.domain.math_checks
    "describe-math": check_math_description,  # app.papers.domain.latex_checks
    "make-pills": check_pill_set,  # app.pills.domain.checks
    "compose-reading": check_reading_edition,  # app.reading.domain.checks
}


def problems(skill: str, output: dict[str, Any], selection: Selection) -> list[str]:
    """The cross-field problems of `skill`'s output (none for a skill without a check)."""
    check = CHECKS.get(skill)
    return check(output, selection) if check is not None else []
