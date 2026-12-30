"""Propose changes to your interests from your feedback, with `tune-interests`
(docs/DISCOVERY.md §6). The proposal waits in `discovery_profiles.proposal`; only accepting
it changes the interests.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlmodel import Session, col, select

from app.discovery.application.profile import get_interests, get_profile, save_interests
from app.discovery.application.skillrun import Metered, discovery_skill, run_skill
from app.discovery.domain.interests import Interests
from app.discovery.domain.vocabulary import DiscoveryFeedbackKind
from app.distillation.application.model_runner import ModelRunner, OutputError
from app.jobs.registry import PermanentJobError
from app.models import DiscoveryFeedback, DiscoveryPaper

SKILL_NAME = "tune-interests"
TUNABLE = ("topics", "boost_keywords", "block_keywords", "authors")
MIN_FEEDBACK = 3
MAX_PAPERS = 60  # the most recent ones
MAX_EDITS = 10  # items added, removed or reworded; a topic renamed is two
MAX_ABOUT = 400

_SAID = {
    DiscoveryFeedbackKind.SAVE: "saved",
    DiscoveryFeedbackKind.DISMISS: "dismissed",
    DiscoveryFeedbackKind.MORE_LIKE_THIS: "more_like_this",
}


def run_tune(session: Session, *, runner: ModelRunner) -> tuple[dict[str, Any], int | None]:
    """Store a proposal; returns the job's result and the tokens spent."""
    papers = _feedback(session)
    if (count := sum(len(p["feedback"]) for p in papers)) < MIN_FEEDBACK:
        raise PermanentJobError(
            f"Tuning needs at least {MIN_FEEDBACK} reactions to papers and has {count}. "
            "Save, dismiss or ask for more like some papers of a digest first."
        )
    current = get_interests(session)
    before = _tunable(current)

    def valid_step(output: dict[str, Any]) -> list[str]:
        try:
            proposed = _merged(current, output["interests"])
        except ValidationError as exc:
            return [f"interests/{'/'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
        return _step_problems(before, _tunable(proposed), output["changes"])

    meter = Metered(runner)
    inputs = {"interests": before, "papers": papers}
    try:
        output = run_skill(
            session, discovery_skill(SKILL_NAME), inputs, runner=meter, must=valid_step
        )
    except OutputError as exc:
        raise PermanentJobError(f"tune-interests gave no usable proposal: {exc}") from exc

    result = {"feedback": count, "changes": len(output["changes"])}
    latest = get_interests(session)  # you may have edited them while the model worked
    if _tunable(latest) != before:
        return result | {"skipped": "your interests changed meanwhile; tune again"}, meter.tokens
    # No change: keep the stored lists as they are, whatever order the model gave them in.
    proposed = _merged(latest, output["interests"]) if output["changes"] else latest
    profile = get_profile(session) or save_interests(session, latest)
    profile.proposal = {
        "interests": proposed.model_dump(mode="json"),
        "changes": output["changes"],
        "created_at": datetime.now(UTC).isoformat(),
    }
    session.add(profile)
    session.commit()
    return result, meter.tokens


def _tunable(interests: Interests) -> dict[str, Any]:
    return interests.model_dump(mode="json", include=set(TUNABLE))


def _merged(current: Interests, tuned: dict[str, Any]) -> Interests:
    """`current` with only the tunable fields replaced, validated as a whole."""
    fields = {field: tuned[field] for field in TUNABLE}
    return Interests.model_validate(current.model_dump(mode="json") | fields)


def _step_problems(
    before: dict[str, Any], after: dict[str, Any], changes: list[dict[str, Any]]
) -> list[str]:
    """The step is small, it is explained, and no phrase is both boosted and blocked."""
    edits = sum(len(_items(before[f]) ^ _items(after[f])) for f in TUNABLE)
    # A reworded topic counts twice above (old and new text): once is enough.
    old, new = ({t["name"]: t["description"] for t in side["topics"]} for side in (before, after))
    edits -= sum(old[name] != new[name] for name in old.keys() & new.keys())
    problems = []
    if edits and not changes:
        problems.append("the interests differ from the input, but `changes` is empty")
    if changes and not edits:
        problems.append("`changes` is not empty, but the interests are the same as the input")
    if edits > MAX_EDITS:
        problems.append(f"{edits} items changed: keep to small steps, at most {MAX_EDITS}")
    boosted = {word.casefold() for word in after["boost_keywords"]}
    blocked = {word.casefold() for word in after["block_keywords"]}
    already = {w.casefold() for w in before["boost_keywords"]} & {
        w.casefold() for w in before["block_keywords"]
    }
    if both := sorted((boosted & blocked) - already):
        problems.append(f"both boosted and blocked: {', '.join(both)}")
    return problems


def _items(values: list[Any]) -> set[Any]:
    return {(v["name"], v["description"]) if isinstance(v, dict) else v for v in values}


def _feedback(session: Session) -> list[dict[str, Any]]:
    """The papers you reacted to, newest reaction first, each with everything you did."""
    said: dict[uuid.UUID, list[str]] = {}
    papers: dict[uuid.UUID, DiscoveryPaper] = {}
    when: dict[uuid.UUID, datetime] = {}
    for paper, feedback in session.exec(
        select(DiscoveryPaper, DiscoveryFeedback)
        .join(DiscoveryFeedback, col(DiscoveryFeedback.paper_id) == col(DiscoveryPaper.id))
        .order_by(col(DiscoveryFeedback.created_at), col(DiscoveryFeedback.kind))
    ):
        papers[paper.id], when[paper.id] = paper, feedback.created_at
        said.setdefault(paper.id, []).append(_SAID[feedback.kind])
    for paper in session.exec(
        select(DiscoveryPaper).where(col(DiscoveryPaper.candidate_id).is_not(None))
    ):
        papers[paper.id] = paper
        when.setdefault(paper.id, paper.updated_at)
        said.setdefault(paper.id, []).append("on_shelf")
    newest = sorted(papers, key=lambda i: (when[i], str(i)), reverse=True)[:MAX_PAPERS]
    return [_shown(papers[i], said[i]) for i in newest]


def _shown(paper: DiscoveryPaper, feedback: list[str]) -> dict[str, Any]:
    about = (paper.overview or {}).get("idea") or paper.abstract or ""
    return {
        "title": paper.title,
        "about": about[:MAX_ABOUT],
        "topics": paper.topics,
        "categories": paper.categories,
        "authors": paper.authors[:10],
        "feedback": feedback,
    }
