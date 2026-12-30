"""The job kinds that need no AI model: they parse, download, look up and index.

A server without a Claude or Cursor sign-in runs exactly these
(`python -m app.jobs.worker --model-free`); the app on a computer that has one can leave
them to it (`BOOKSHELF_API_WORKER_MODELS_ONLY=true`), so that a file one of them makes ends
up in one place (`app.library.infrastructure.shared_files` brings it over when a model job needs
it).

`narrate` is not here: it needs no sign-in, but a speech model and a GPU.
"""

from app.jobs.vocabulary import JobKind

MODEL_FREE_KINDS = (
    JobKind.PARSE,
    JobKind.EMBED,
    JobKind.EXPORT,
    JobKind.PAPER_STRUCTURE,
    JobKind.PAPER_ENRICH,
    JobKind.PAPER_CANDIDATES,
    JobKind.PAPER_WATCH,
    JobKind.PAPER_FETCH,
    JobKind.HARVEST_PILLS,
    JobKind.DISCOVERY_COLLECT,
)
