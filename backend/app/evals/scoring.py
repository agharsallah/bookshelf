"""How good one result is, without a model: the same input always scores the same."""

import re
import statistics
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

QUESTIONS = Path(__file__).with_name("questions.yaml")
# How an answer admits that the shelf does not say.
_REFUSALS = re.compile(
    r"\b(does not|do not|don't|doesn't|did not|none of|no evidence|nothing|not (?:say|cover|"
    r"mention|address|contain|discuss)|cannot answer|can't answer|no (?:paper|passage|source))\b"
)


@dataclass(frozen=True, slots=True)
class Question:
    id: str
    question: str
    documents: tuple[str, ...] = ()
    passages: tuple[str, ...] = ()
    facts: tuple[tuple[str, ...], ...] = ()
    refuse: bool = False


@dataclass(slots=True)
class Result:
    id: str
    question: str
    rank: int | None = None  # of the first right document, from 1; None: not found
    passage: bool | None = None  # a right passage was among its hits; None: not asked
    facts: float | None = None  # share found in the answer; None: no answer was asked
    cited: bool | None = None  # the answer cites a right document
    refused: bool | None = None  # for a question the shelf cannot answer
    dropped: int = 0  # cites the model invented
    missing: list[str] = field(default_factory=list)  # facts that were not there
    error: str | None = None

    def as_json(self) -> dict[str, Any]:
        return asdict(self)


def load_questions(path: Path = QUESTIONS) -> list[Question]:
    rows = yaml.safe_load(path.read_text(encoding="utf-8"))
    questions = [
        Question(
            id=row["id"],
            question=row["question"],
            documents=tuple(row.get("documents", ())),
            passages=tuple(row.get("passages", ())),
            facts=tuple(tuple(str(w) for w in fact) for fact in row.get("facts", ())),
            refuse=bool(row.get("refuse", False)),
        )
        for row in rows
    ]
    if len({q.id for q in questions}) != len(questions):
        raise ValueError(f"{path}: two questions share an id")
    if odd := [q.id for q in questions if q.refuse == bool(q.documents)]:
        raise ValueError(f"{path}: give either `documents` or `refuse`: {', '.join(odd)}")
    return questions


def score_search(question: Question, response: dict[str, Any]) -> Result:
    """`response` is what `POST /search` returned."""
    result = Result(question.id, question.question)
    if question.refuse:
        return result
    for rank, group in enumerate(response["groups"], start=1):
        if group["document"]["slug"] in question.documents:
            result.rank = rank
            break
    if question.passages:
        result.passage = any(
            _touches(hit["anchor"], passage)
            for group in response["groups"]
            if group["document"]["slug"] in question.documents
            for hit in group["hits"]
            for passage in question.passages
        )
    return result


def _touches(anchor: str | None, passage: str) -> bool:
    """The same place, or one inside the other. A whole-document hit points nowhere."""
    if anchor is None:
        return False
    return f"{anchor}/".startswith(f"{passage}/") or f"{passage}/".startswith(f"{anchor}/")


def score_answer(question: Question, result: Result, answer: dict[str, Any]) -> None:
    """Add to `result` what the `answer` event is worth."""
    text = plain(_spans(answer["blocks"]))
    result.dropped = len(answer["dropped_cites"])
    if question.refuse:
        result.refused = bool(_REFUSALS.search(text))
        return
    found = [any(plain([word]) in text for word in fact) for fact in question.facts]
    result.missing = [" / ".join(f) for f, ok in zip(question.facts, found, strict=True) if not ok]
    result.facts = sum(found) / len(found) if found else None
    result.cited = any(
        (source.get("document") or {}).get("slug") in question.documents
        for source in answer["sources"].values()
    )


def _spans(value: Any) -> Iterable[str]:
    if isinstance(value, dict):
        if isinstance(value.get("text"), str):
            yield value["text"]
        for child in value.values():
            yield from _spans(child)
    elif isinstance(value, list):
        for child in value:
            yield from _spans(child)


def plain(texts: Iterable[str]) -> str:
    joined = unicodedata.normalize("NFKC", " ".join(texts)).casefold()
    return " ".join(joined.replace("\u2011", "-").replace("\u2019", "'").split())


def summary(results: Sequence[Result], questions: Sequence[Question]) -> dict[str, float | int]:
    """The numbers to watch; those about answers only when answers were asked for."""
    asked = {q.id for q in questions if not q.refuse}
    searched = [r for r in results if r.id in asked]
    numbers: dict[str, float | int] = {"questions": len(results)}
    if searched:
        numbers["first"] = _mean(r.rank == 1 for r in searched)
        numbers["found"] = _mean(r.rank is not None for r in searched)
        numbers["mrr"] = _mean(1 / r.rank if r.rank else 0.0 for r in searched)
    if passages := [r.passage for r in searched if r.passage is not None]:
        numbers["passage"] = _mean(passages)
    if facts := [r.facts for r in results if r.facts is not None]:
        numbers["facts"] = _mean(facts)
    if cited := [r.cited for r in results if r.cited is not None]:
        numbers["cited"] = _mean(cited)
    if refused := [r.refused for r in results if r.refused is not None]:
        numbers["refused"] = _mean(refused)
    numbers["errors"] = sum(r.error is not None for r in results)
    return numbers


def _mean(values: Iterable[float]) -> float:
    return round(statistics.fmean(float(v) for v in values), 3)


def changed(before: Sequence[dict[str, Any]], after: Sequence[Result]) -> dict[str, list[str]]:
    """Questions that got better or worse since an earlier run, by id."""
    old = {row["id"]: row for row in before}
    out: dict[str, list[str]] = {"better": [], "worse": []}
    for result in after:
        if result.id not in old:
            continue
        was, now = _worth(old[result.id]), _worth(result.as_json())
        if None not in (was[1], now[1]) or was[1] == now[1]:
            was_key, now_key = (was[0], was[1] or 0.0), (now[0], now[1] or 0.0)
        else:  # answers in one run only: compare the search
            was_key, now_key = (was[0], 0.0), (now[0], 0.0)
        if now_key != was_key:
            out["better" if now_key > was_key else "worse"].append(result.id)
    return out


def _worth(row: dict[str, Any]) -> tuple[float, float | None]:
    search = (1 / row["rank"] if row["rank"] else 0.0) + 0.5 * bool(row["passage"])
    graded = [float(row[k]) for k in ("facts", "cited", "refused") if row[k] is not None]
    return search, sum(graded) if graded else None
