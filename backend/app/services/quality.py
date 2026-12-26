"""What you marked as wrong per skill version, and the latest runs of the test questions."""

import json
import logging
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import text
from sqlmodel import Session, col, func, select

from app.models import DiscoveryPaper, DiscoveryReport, SavedAnswer
from app.schemas.quality import EvalRun, QualityPublic, ReportedText, WriterQuality

logger = logging.getLogger(__name__)

REPORTS = 20
RUNS = 10
_WRITERS = text("""
    with written as (
      select overview_version as version from discovery_papers where overview is not null
      union all
      select connections_version from discovery_papers where connections is not null
      union all select version from discovery_explanations
    ), counted as (
      select version, count(*) as written, 0 as reported from written
      where version is not null group by version
      union all
      select version, 0, count(*) from discovery_reports group by version
    )
    select version, sum(written)::int, sum(reported)::int from counted
    group by version order by version
""")


def overview(session: Session, runs_dir: Path) -> QualityPublic:
    reports = session.exec(
        select(DiscoveryReport, DiscoveryPaper.title)
        .join(DiscoveryPaper, col(DiscoveryPaper.id) == col(DiscoveryReport.paper_id))
        .order_by(col(DiscoveryReport.created_at).desc(), col(DiscoveryReport.id))
        .limit(REPORTS)
    ).all()
    saved, marked = session.exec(
        select(func.count(), func.count(col(SavedAnswer.problem))).select_from(SavedAnswer)
    ).one()
    return QualityPublic(
        writers=[
            WriterQuality(version=v, written=written, reported=reported)
            for v, written, reported in session.execute(_WRITERS)
        ],
        reports=[
            ReportedText(paper_title=title, **row.model_dump(exclude={"id", "snapshot"}))
            for row, title in reports
        ],
        answers_saved=saved,
        answers_marked=marked,
        runs=_runs(runs_dir),
    )


def _runs(folder: Path) -> list[EvalRun]:
    out = []
    for path in sorted(folder.glob("*.json"), reverse=True)[:RUNS]:
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            failed = [r["id"] for r in stored["results"] if _failed(r)]
            out.append(EvalRun.model_validate({**stored, "failed": failed}))
        except (OSError, ValueError, KeyError, ValidationError) as exc:
            logger.warning("Unreadable eval run", extra={"file": path.name, "error": str(exc)})
    return out


def _failed(result: dict[str, object]) -> bool:
    if result["error"] is not None or result["refused"] is False:
        return True
    searched = result["passage"] is not None or result["cited"] is not None
    return searched and result["rank"] is None
