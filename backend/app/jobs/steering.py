"""How the queue picks the next job beyond plain priority: a job a person sent to run now,
kinds that go first, wait or are skipped, books that go first, books that wait (held, or
outside a focus), and kinds that run on a slot of their own outside the running cap.
`app.jobs.queue` builds `claim()` and `positions()` from the SQL fragments here, so the two
always agree on the order.

The settings live in `app_settings.data["queue"]` (`app.settings.application.app_settings`) and are
read in SQL on every claim, so every worker obeys a change at once, with no restart.
"""

from app.core.config import Settings
from app.jobs.vocabulary import JobKind

# A job a person said to run now: below every pipeline priority (the lowest is 0), so it
# goes first, and the only kind of job a paused queue still starts.
RUN_NOW_PRIORITY = -1
# A queued job of a kind on `skip` is dropped without running, with this error; like a
# cancel it only releases the barriers it held (`app.distillation.application.orchestrator`).
TURNED_OFF = "skipped: its kind is turned off in the queue"

# The kind's mode (`first`, `hold`, `skip`, or '' for none) and whether the job's book goes
# first, read from `app_settings.data["queue"]` for a job aliased `j`.
KIND_MODE = (
    "coalesce((select data -> 'queue' -> 'kinds' ->> j.kind::text "
    "from app_settings where id = 1), '')"
)
_FIRST_BOOK = (
    "coalesce(j.document_id::text in (select jsonb_array_elements_text(coalesce("
    "data -> 'queue' -> 'first_documents', '[]'::jsonb)) from app_settings where id = 1), false)"
)
# Whether the job's book waits: it is in `held_documents`, or `focus_documents` is set and
# the book is not in it (a job of no book waits under a focus too). `:book_exempt` lists the
# kinds neither applies to (`book_exempt_kinds`). For a job aliased `j`.
BOOK_WAITS = (
    "(not j.kind::text = any(:book_exempt) and coalesce((select "
    "coalesce(j.document_id::text, '') in (select jsonb_array_elements_text("
    "coalesce(s.data -> 'queue' -> 'held_documents', '[]'::jsonb))) "
    "or (jsonb_array_length(coalesce(s.data -> 'queue' -> 'focus_documents', '[]'::jsonb)) > 0 "
    "and coalesce(j.document_id::text, '') not in (select jsonb_array_elements_text("
    "s.data -> 'queue' -> 'focus_documents'))) "
    "from app_settings s where s.id = 1), false))"
)
# Work a person starts and waits on (grading a recall, an export, a build's plan), not the
# reading pipeline: a held book or a focus elsewhere never keeps it waiting.
PERSON_KINDS = (
    JobKind.GRADE_RECALL,
    JobKind.EXPORT,
    JobKind.BUILD_PLAN,
    JobKind.EXPLAIN_PICK,
    JobKind.REFRESH_PICK,
    JobKind.GRADE_ANSWER,
    JobKind.REFRESH_NEWS,
    JobKind.EXPLAIN_WORDS,
)
# `claim()`'s order: run-now first, then skips (they cost nothing and release barriers),
# then boosted work (a first kind and a first book add up), then the pipeline's priority.
FIRST_ORDER = (
    f"j.priority <= :run_now desc, ({KIND_MODE} = 'skip') desc, "
    f"(({KIND_MODE} = 'first')::int + ({_FIRST_BOOK})::int) desc, j.priority, j.run_after"
)


def own_slot_kinds(settings: Settings) -> tuple[JobKind, ...]:
    """Kinds the API runs on a single slot of its own (`app.jobs.narration`, the build
    runner, and `app.jobs.embedded` for embedded Qdrant), never in a pipeline worker's
    slots. `max_running` neither counts nor holds them back. With a Qdrant URL the pipeline
    worker embeds, so `embed` takes a capped slot like any other job."""
    embed = (JobKind.EMBED,) if settings.qdrant_url is None else ()
    return (JobKind.NARRATE, JobKind.BUILD_RUN, *embed)


def book_exempt_kinds(settings: Settings) -> list[str]:
    """`BOOK_WAITS`'s `:book_exempt`: work a person started, and the own-slot kinds
    (narration, builds, embedded embedding), which take no capped slot from the focus."""
    return sorted({k.value for k in (*PERSON_KINDS, *own_slot_kinds(settings))})
