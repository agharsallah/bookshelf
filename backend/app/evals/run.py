"""Ask a running API the questions, score what comes back, keep it, and say what changed."""

import json
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.core.security import API_KEY_HEADER
from app.evals.scoring import Question, Result, changed, score_answer, score_search, summary

LIMIT = 5  # documents, as on the search page
SEARCH_TIMEOUT = 60.0  # the first search loads the models
ANSWER_TIMEOUT = 240.0
KEEP = 50  # runs kept
_LABELS = {
    "first": "right document first",
    "found": f"right document in the top {LIMIT}",
    "mrr": "mean reciprocal rank",
    "passage": "right passage among the hits",
    "facts": "expected facts in the answer",
    "cited": "answer cites the right document",
    "refused": "admits what the shelf does not say",
}


def shelf_slugs(client: httpx.Client) -> set[str]:
    slugs: set[str] = set()
    while True:
        page = client.get("/documents", params={"limit": 100, "offset": len(slugs)})
        page.raise_for_status()
        body = page.json()
        new = {row["slug"] for row in body["items"]}
        slugs |= new
        if not new or len(slugs) >= body["total"]:
            return slugs


def answerable(questions: Sequence[Question], slugs: set[str]) -> list[Question]:
    """Without the questions about documents this shelf does not hold."""
    return [q for q in questions if q.refuse or slugs.intersection(q.documents)]


def ask(client: httpx.Client, question: Question, *, answers: bool, api_key: str | None) -> Result:
    body = {"query": question.question, "limit": LIMIT}
    result = Result(question.id, question.question)
    try:
        response = client.post("/search", json=body, timeout=SEARCH_TIMEOUT)
        response.raise_for_status()
        found = response.json()
        if found["index_state"] in ("empty", "unavailable"):
            result.error = f"the search index is {found['index_state']}"
            return result
        result = score_search(question, found)
        if answers:
            _answer(client, question, result, body, api_key)
    except httpx.HTTPError as exc:
        result.error = f"{type(exc).__name__}: {exc}"[:200]
    return result


def _answer(
    client: httpx.Client,
    question: Question,
    result: Result,
    body: dict[str, Any],
    api_key: str | None,
) -> None:
    headers = {API_KEY_HEADER: api_key} if api_key else {}
    with client.stream(
        "POST", "/search/answer", json=body, headers=headers, timeout=ANSWER_TIMEOUT
    ) as stream:
        stream.raise_for_status()
        for event, data in events(stream.iter_lines()):
            if event == "answer":
                score_answer(question, result, data)
                return
            if event == "error":
                if data["code"] == "no_evidence" and question.refuse:
                    result.refused = True
                else:
                    result.error = f"{data['code']}: {data['message']}"[:200]
                return
    result.error = "the answer stream ended without an answer"


def events(lines: Iterator[str]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Server-sent events as (name, payload)."""
    name, data = "message", ""
    for line in lines:
        if line.startswith("event:"):
            name = line[6:].strip()
        elif line.startswith("data:"):
            data += line[5:].strip()
        elif not line and data:
            yield name, json.loads(data)
            name, data = "message", ""


def previous(folder: Path) -> dict[str, Any] | None:
    files = sorted(folder.glob("*.json"))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def evaluate(
    client: httpx.Client,
    questions: Sequence[Question],
    *,
    answers: bool,
    api_key: str | None,
    folder: Path,
    note: str = "",
    say: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Run, store and print. Returns the stored report."""
    before = previous(folder)
    results = []
    for number, question in enumerate(questions, start=1):
        result = ask(client, question, answers=answers, api_key=api_key)
        results.append(result)
        say(f"{number:>3}/{len(questions)}  {verdict(question, result):<32} {question.question}")
    report = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "answers": answers,
        "note": note,
        "summary": summary(results, questions),
        "results": [r.as_json() for r in results],
    }
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now(UTC):%Y%m%dT%H%M%S%f}.json"
    path.write_text(json.dumps(report, indent=1), encoding="utf-8")
    for old in sorted(folder.glob("*.json"))[:-KEEP]:
        old.unlink()
    _tell(report, before, results, say)
    say(f"\nKept in {path}")
    return report


def verdict(question: Question, result: Result) -> str:
    if result.error:
        return f"error: {result.error}"[:32]
    if question.refuse:
        said = {None: "not asked", True: "admits it", False: "makes one up"}
        return said[result.refused]
    parts = [f"rank {result.rank}" if result.rank else "NOT FOUND"]
    if result.rank and result.passage is not None:
        parts.append("passage" if result.passage else "other passage")
    if result.facts is not None:
        parts.append(f"facts {result.facts:.0%}")
    return ", ".join(parts)


def _tell(
    report: dict[str, Any],
    before: dict[str, Any] | None,
    results: Sequence[Result],
    say: Callable[[str], None],
) -> None:
    say("")
    old = before["summary"] if before else {}
    for key, label in _LABELS.items():
        if key not in report["summary"]:
            continue
        now = report["summary"][key]
        moved = f"   was {old[key]:.0%}" if key in old and old[key] != now else ""
        say(f"{label:<38} {now:>4.0%}{moved}")
    if report["summary"]["errors"]:
        say(f"{'questions that failed':<38} {report['summary']['errors']:>4}")
    if before:
        for direction, ids in changed(before["results"], results).items():
            if ids:
                say(f"{direction} than the run before: {', '.join(ids)}")
