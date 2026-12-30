"""What a paper changes for you (docs/DISCOVERY.md §12): how it bears on what you know, and one
thing to try for a goal.

    paper with an overview → `knowledge.nearest` → relate-paper → ids and goal checked
      → discovery_papers.connections

Each relation keeps a copy of what it relates to and the way there, so it still reads well when
the shelf changes.
"""

import logging
import uuid
from typing import Any

from sqlmodel import Session

from app.db.session import release
from app.discovery.application import knowledge, reports
from app.discovery.application.skillrun import discovery_skill, run_skill, version_tag
from app.discovery.domain.interests import Interests
from app.distillation.application.model_runner import ModelRunner
from app.models import DiscoveryPaper
from app.retrieval.infrastructure.embedding import Embedder

logger = logging.getLogger(__name__)

SKILL_NAME = "relate-paper"
_SHOWN = ("problem", "idea", "key_result", "limits")


def connect(
    session: Session,
    paper: DiscoveryPaper,
    interests: Interests,
    *,
    embedder: Embedder,
    runner: ModelRunner,
    run_id: uuid.UUID | None = None,
) -> None:
    """Store the paper's connections and commit. Raises `OutputError` / `RunnerError`; a paper
    without an overview, or a reader without knowledge or goals, costs no model run."""
    if not paper.overview:
        return
    skill = discovery_skill(SKILL_NAME)
    found = knowledge.nearest(session, paper, embedder=embedder, run_id=run_id)
    goals = [g.model_dump() for g in interests.goals]
    output: dict[str, Any] = {"relations": [], "try_this": None}
    by_id = {f"K{n}": item for n, item in enumerate(found, start=1)}
    if by_id or goals:
        inputs = {
            "paper": {
                "title": paper.title,
                "overview": {part: paper.overview.get(part) for part in _SHOWN},
            },
            "known": [
                {"id": i, "kind": k.kind, "from": k.title, "text": k.text} for i, k in by_id.items()
            ],
            "goals": goals,
            **reports.correction(session, paper.id, reports.CONNECTIONS),
        }
        titles = {g.title for g in interests.goals}
        output = run_skill(
            session,
            skill,
            inputs,
            runner=runner,
            must=lambda out: _problems(out, set(by_id), titles),
        )
    paper.connections = {
        "relations": [
            {
                "relation": r["relation"],
                "text": r["text"],
                "known": by_id[r["id"]].as_json(),
            }
            for r in output["relations"]
        ],
        "try_this": output["try_this"],
    }
    paper.connections_version = version_tag(skill)
    session.add(paper)
    reports.resolve(session, paper.id, reports.CONNECTIONS)
    release(session)  # commits


def _problems(output: dict[str, Any], ids: set[str], goals: set[str]) -> list[str]:
    given = [r["id"] for r in output["relations"]]
    problems = []
    if unknown := sorted(set(given) - ids):
        problems.append(f"relations: not in `known`: {', '.join(unknown)}")
    if len(given) != len(set(given)):
        problems.append("relations: an id is given more than once")
    if any(i in r["text"].split() for r in output["relations"] for i in ids):
        problems.append("relations: an id is in the text: name the source instead")
    tried = output["try_this"]
    if tried and tried["goal"] not in goals:
        problems.append("try_this: `goal` is not the title of a goal")
    return problems


def shown(paper: DiscoveryPaper) -> dict[str, Any] | None:
    """What write-digest is told of them."""
    made = paper.connections
    if not made or not (made["relations"] or made["try_this"]):
        return None
    return {
        "relations": [{"relation": r["relation"], "text": r["text"]} for r in made["relations"]],
        "try_this": made["try_this"],
    }
