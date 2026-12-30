"""Stored discovery rows for tests."""

from datetime import date
from itertools import count

from sqlmodel import Session

from app.discovery.domain.interests import DEFAULT_INTERESTS
from app.discovery.domain.vocabulary import (
    DiscoverySource,
    DiscoveryStage,
    DiscoveryTrack,
    DiscoveryTrigger,
)
from app.models import DiscoveryPaper, DiscoveryPick, DiscoveryRun, DiscoverySignal
from app.papers.domain.works import title_key

_numbers = count(10_000)
OVERVIEW = {
    "problem": "Agents forget.",
    "idea": "Give them memory.",
    "key_result": "They forget less.",
    "limits": "One benchmark.",
    "for_whom": "Agent builders.",
    "quotes": [{"text": "forget less", "supports": "key_result"}],
    "basis": "full_text",
}


def save(session: Session, row):
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def make_paper(session: Session, title: str = "Memory for agents", **fields) -> DiscoveryPaper:
    defaults = {
        "title": title,
        "title_key": title_key(title),
        "arxiv_id": f"2612.{next(_numbers)}",
        "abstract": "We study memory.",
        "published_on": date(2026, 12, 20),
    }
    return save(session, DiscoveryPaper(**(defaults | fields)))


def make_signal(session: Session, paper: DiscoveryPaper, **fields) -> DiscoverySignal:
    defaults = {"source": DiscoverySource.OPENALEX, "observed_on": date(2026, 12, 22)}
    return save(session, DiscoverySignal(paper_id=paper.id, **(defaults | fields)))


def make_run(session: Session, run_date: date, sequence: int = 0, **fields) -> DiscoveryRun:
    defaults = {
        "trigger": DiscoveryTrigger.MANUAL,
        "stage": DiscoveryStage.DONE,
        "interests": DEFAULT_INTERESTS.model_dump(mode="json"),
    }
    row = DiscoveryRun(run_date=run_date, sequence=sequence, **(defaults | fields))
    return save(session, row)


def make_pick(session: Session, run: DiscoveryRun, paper: DiscoveryPaper, position: int = 0):
    return save(
        session,
        DiscoveryPick(
            run_id=run.id,
            paper_id=paper.id,
            track=DiscoveryTrack.NEW,
            position=position,
            score=1.5,
            score_parts={"interest": 1.0, "triage": 0.5},
            why=["Matches your topic LLM agents"],
        ),
    )
