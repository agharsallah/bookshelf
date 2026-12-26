"""Two stored rows turned out to be one work: move everything to the row that is kept."""

import uuid

from sqlalchemy import text
from sqlmodel import Session

_LOCK = "select id from discovery_papers where id = any(:ids) order by id for update"
_DELIVERED = "select 1 from discovery_picks where paper_id = :gone"
_MOVES = (
    """
    insert into discovery_signals as kept
      (paper_id, source, observed_on, upvotes, stars, citations, citation_percentile)
    select :kept, source, observed_on, upvotes, stars, citations, citation_percentile
    from discovery_signals where paper_id = :gone
    on conflict (paper_id, source, observed_on) do update set
      upvotes = coalesce(kept.upvotes, excluded.upvotes),
      stars = coalesce(kept.stars, excluded.stars),
      citations = coalesce(kept.citations, excluded.citations),
      citation_percentile = coalesce(kept.citation_percentile, excluded.citation_percentile)
    """,
    """
    insert into discovery_feedback (paper_id, kind, created_at)
    select :kept, kind, created_at from discovery_feedback where paper_id = :gone
    on conflict do nothing
    """,
    """
    update discovery_explanations as moved set paper_id = :kept
    where paper_id = :gone and not exists (
      select 1 from discovery_explanations k
      where k.paper_id = :kept and k.kind = moved.kind and k.question = moved.question)
    """,
    """
    update discovery_cards as moved set paper_id = :kept
    where paper_id = :gone and not exists (
      select 1 from discovery_cards k
      where k.paper_id = :kept and k.source_key = moved.source_key)
    """,
    "update discovery_answers set paper_id = :kept where paper_id = :gone",
    """
    update discovery_reports as moved set paper_id = :kept
    where paper_id = :gone and not exists (
      select 1 from discovery_reports k
      where k.paper_id = :kept and k.source_key = moved.source_key
        and k.resolved_at is null and moved.resolved_at is null)
    """,
    # Past runs list the paper by id among those they considered.
    """
    update discovery_runs
    set shortlist = replace(shortlist::text, cast(:gone as text), cast(:kept as text))::jsonb
    where position(cast(:gone as text) in shortlist::text) > 0
    """,
    # Cached skill output moves with the version (or model) that made it.
    """
    update discovery_papers as kept set
      embedding = coalesce(kept.embedding, gone.embedding),
      embedding_model = case when kept.embedding is null
        then gone.embedding_model else kept.embedding_model end,
      topic_scores = case when kept.embedding is null
        then gone.topic_scores else kept.topic_scores end,
      triage = coalesce(kept.triage, gone.triage),
      triage_version = case when kept.triage is null
        then gone.triage_version else kept.triage_version end,
      overview = coalesce(kept.overview, gone.overview),
      overview_version = case when kept.overview is null
        then gone.overview_version else kept.overview_version end,
      connections = coalesce(kept.connections, gone.connections),
      connections_version = case when kept.connections is null
        then gone.connections_version else kept.connections_version end,
      candidate_id = coalesce(kept.candidate_id, gone.candidate_id),
      first_seen_at = least(kept.first_seen_at, gone.first_seen_at)
    from discovery_papers as gone
    where kept.id = :kept and gone.id = :gone
    """,
    "delete from discovery_papers where id = :gone",
)


def absorb(session: Session, kept: uuid.UUID, gone: uuid.UUID) -> bool:
    """Hand signals, feedback, explanations, cards, answers, reports, shortlist mentions, cached
    output and the reading candidate of `gone` to `kept`, then delete `gone`. Ids and
    descriptions are the caller's to merge.

    False, and nothing moved, when a run delivered `gone` in the meantime: that fact must not be
    lost. The lock makes a run that is picking either row wait."""
    both = {"ids": sorted([kept, gone])}
    session.execute(text(_LOCK), both)
    if session.execute(text(_DELIVERED), {"gone": gone}).first() is not None:
        return False
    for statement in _MOVES:
        session.execute(text(statement), {"kept": kept, "gone": gone})
    return True
