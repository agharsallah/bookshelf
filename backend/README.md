# Bookshelf API

FastAPI backend for Bookshelf: ingest books and articles, parse them into an anchored
tree, distil them through Claude Code skills, review the results, search them, and walk
the idea graph. Design: [`../docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md) (§18 lists
where the build deviates from it).

## Quick start

```bash
../scripts/pg-local.sh start        # Postgres on 127.0.0.1:54329 (.pgdata/, trust auth)
uv sync                             # create .venv and install deps
cp .env.example .env                # adjust as needed
uv run python -m app.db.migrate     # apply ../supabase/migrations/*.sql locally
uv run fastapi dev app/main.py      # API on http://127.0.0.1:8000, with its own job worker
```

The API runs a pipeline worker on a background thread (`app/jobs/background.py`), so
starting it is enough for queued jobs to run. On shutdown or a `fastapi dev` reload it
hands unfinished jobs back to the queue and kills their `claude` runs, so the next
process restarts them at once. Set `BOOKSHELF_API_WORKER=false` to run workers only as
separate processes (`python -m app.jobs.worker`); any number can share the queue. Every
worker keeps a row in `workers` fresh, and `GET /jobs/queue` (and the `queue` event of
`/jobs/stream`) reports the live ones and any job kind with queued work that no worker
runs — the UI shows that as "no worker is running" instead of an endless "queued".

Audio summaries are recorded by `narrate` jobs, which the API runs one at a time on a slot
of their own (VibeVoice through `uv run --script scripts/narrate/vibevoice.py`; the first
run downloads about 5.4 GB of model). A recording keeps each finished section, so a reload
only costs the section in progress, but under `fastapi dev` every save still restarts it.
While you edit the backend, record from a worker that does not reload:

```bash
BOOKSHELF_API_NARRATE_RUNNER=false uv run fastapi dev app/main.py
uv run python -m app.jobs.worker --kinds narrate --concurrency 1   # in a second terminal
```

- Swagger UI: http://127.0.0.1:8000/docs · ReDoc: `/redoc` · schema: `/openapi.json`
- Liveness `GET /health` · readiness `GET /health/ready` (database; Qdrant reported
  separately — `degraded` without it, never down)

## Commands

```bash
uv run pytest                        # whole suite (~15 s, needs pg-local running)
uv run pytest --cov                  # with coverage
uv run ruff check . --fix            # lint
uv run ruff format .                 # format
uv run mypy app                      # strict type check
uv run python -m app.db.migrate      # apply pending migrations to BOOKSHELF_DATABASE_URL

uv run python -m app.jobs.worker                  # poll forever (Ctrl-C stops after running jobs)
uv run python -m app.jobs.worker --once           # drain what is runnable now, then exit
uv run python -m app.jobs.worker --kinds parse,summarize --exclude-kinds brief
uv run python -m app.distillation.application.interactive import ../skills/.outbox/*.json   # import interactive results

uv run fastapi run app/main.py --port 8000        # production server
```

## Pipeline in one screen

One state machine per document (§7). Each step is a row in the `jobs` table — the queue
itself (`FOR UPDATE SKIP LOCKED`, no Redis) — keyed so re-running unchanged work is free:

```
POST /documents {path|url} → parse ─┬─ describe_figure · explain_code · describe_math · explain_table
                                    └─ summarize (per chapter)
   (element jobs done) → distil_section per section (+ chapter intro) → distil_chapter
   (every chapter distilled) → brief → human approves the brief → embed → link_concepts
   (concepts created) → dedup (link_concepts, mode=dedup) → proposed same_as merges
```

- **Parse** (Python): PDF tier ladder (outline → font headings → OCR), EPUB from its
  spine and table of contents (lxml), HTML via trafilatura, Markdown. A guessed outline lands in `needs_review`: fix it with
  `PATCH /documents/{ref}/outline` or accept it with `POST /documents/{ref}/outline/confirm`.
- **Skills** (model): every skill-backed job selects its inputs, hashes them, skips if a
  live artifact covers the hash, else renders `skills/<name>/SKILL.md` and runs
  `claude -p` (tier → `haiku`/`sonnet`/`opus`, `app/distillation/infrastructure/models.py`; override per
  tier with `BOOKSHELF_MODEL_<TIER>`, and set its thinking effort with
  `BOOKSHELF_EFFORT_<TIER>` = `low`…`max`, default `medium`). Outputs pass
  hard gates (schema, anchors; one retry) and soft gates (grounding, compression, …) and
  land as `draft` or `needs_review` artifacts for the review queue.
- **Run ceiling**: after `max_runs_per_document` CLI runs a document is `paused`
  (`documents.meta.paused`); `POST /documents/{ref}/resume` lifts it.
- **Orchestrator** (`app/distillation/application/orchestrator.py`): three lookup tables decide what
  follows a finished job or a review; status only moves forward.

## Model runtime: the Claude Code CLI

There is no Anthropic API key in the backend. Model calls go through `ModelRunner`, whose
implementation shells out to `claude -p` (`BOOKSHELF_CLAUDE_BIN`, default `claude`) with
no tools, no session persistence and no project settings. Install Claude Code and log in
once (`claude` → `/login`); the worker then uses your subscription. Each worker runs up to
`BOOKSHELF_WORKER_CONCURRENCY` (2) jobs at once: its slots, fixed at start.

Two controls, set at runtime from the pipeline page (`PATCH /jobs/queue`) and obeyed by
every worker on its next claim, no restart: **pause** starts nothing (running jobs finish,
queued ones wait, new ones still queue) until **resume**, e.g. to save the subscription's
tokens; **`max_running`** caps the jobs running at once across all workers, below their
slots. Both live in `app_settings.data["queue"]` and gate `claim()` in SQL. Pausing holds
every kind; the cap leaves out embedding and narration, which spend no tokens and have a
slot of their own. To run *more* than the slots allow, raise `BOOKSHELF_WORKER_CONCURRENCY`
(up to 8) or start another worker.

Interactive mode: open Claude Code in the repo and run a skill by name
(`/distil-chapter <slug> ch03`). The skill fetches `GET /skills/{name}/inputs` (the exact
batch inputs and `input_hash`), works with you, writes `skills/.outbox/*.json` and imports
it via `POST /artifacts/import` — same gates, `run_mode = interactive`. See
[`../skills/README.md`](../skills/README.md).

## Postgres

Postgres only (JSONB, arrays, FTS, `SKIP LOCKED`). The schema lives in
`../supabase/migrations/` as plain SQL, applied:

- locally (and per test run, into a throwaway database) by `uv run python -m app.db.migrate`;
- on a self-hosted Postgres (a VM, say) by the same command with `PGHOST`, `PGPORT`,
  `PGDATABASE`, `PGUSER`, `PGPASSWORD` (optionally `PGSSLMODE`) in `.env`; with `PGHOST` set
  they replace `BOOKSHELF_DATABASE_URL` (never under tests). Settings → Database also applies
  pending migrations before a switch, sync or snapshot;
- on Supabase through the Supabase MCP `apply_migration` or `supabase db push`. Point the
  backend at it with the **session pooler** URL:
  `BOOKSHELF_DATABASE_URL=postgresql+psycopg://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`.

## Qdrant

- `BOOKSHELF_QDRANT_URL` unset → embedded on-disk store in `../.qdrant/`. It locks its
  directory to one process, so **the API owns it**: the API lifespan runs `embed` jobs on
  one background thread and the worker skips them (it logs why; `--kinds embed` forces).
- `BOOKSHELF_QDRANT_URL=https://<cluster>:6333` (+ `BOOKSHELF_QDRANT_API_KEY`) → a server
  or Qdrant Cloud; the worker embeds and the in-API runner stays off.
- Collections are created on first use. Search before anything is indexed returns no
  groups with `index_state: "empty"`, and with Qdrant unreachable `"unavailable"`;
  addressed and lexical searches never need Qdrant. The first real embed downloads the
  FastEmbed models (~160 MB).

## Layout

The code is organised by the business, not by technical kind. Each context below has up to three
layers, and dependencies point inward: `infrastructure` and `application` know the `domain`; the
`domain` knows neither, nor any database, web framework or network
(`tests/test_architecture.py` fails when that changes).

| Layer | Holds | May use |
|---|---|---|
| `domain/` | the rules and the words of the business (`vocabulary.py`), as plain functions and values | the domain of other contexts, `shared`, the wire shapes in `schemas` |
| `application/` | the use cases: load, decide through the domain, store | the domain, SQL sessions, ports |
| `infrastructure/` | parsers, git, model CLIs, Qdrant, HTTP | the domain, and the port it implements |

A context has only the layers it needs. SQLModel tables are shared in `models/` and used directly
by the use cases: a repository class around each would only repeat the query.

```
app/
├── library/             documents: ingest, parsing, outline, collections, covers, archive
├── distillation/        skills, gates, the pipeline's stages, model runs, artifacts and review
├── retrieval/           search, cited answers, indexing
├── graph/               concepts, edges, echoes, neighbourhoods, the atlas
├── study/               notes, recall, reviews, attention
├── reading/             the reading edition and where you are in it
├── papers/              paper profile, claims, sets, syntheses, candidates to read
├── discovery/           the daily digest: sources, scoring, news, quizzes
├── builds/              an agent builds a repository from a paper
├── pills/               feeds of small cards
├── audio/               scripts, voices, narration
├── glossary/            words explained where you meet them
├── stats/ reader_stats/ statistics of the pipeline, and of your reading
├── settings/            what you can change in the app
├── administration/      two databases, sync, snapshots
│
├── api/                 the web: routes per resource, dependencies, encoding. Nothing imports it
├── jobs/                the queue, its workers, and one handler per kind of job
├── models/ schemas/     tables, and what goes over the wire
├── db/ core/ shared/ telemetry/   engine and migrations, settings and middleware, errors, run logs
└── main.py              the app factory
tests/                   pytest; real Postgres, in-memory Qdrant, fake embedder and runner
```

To add a feature, start in the context whose words it uses: the rule in `domain/` with a test that
needs no database, the use case in `application/`, then a route or a job handler that calls it.

## Configuration

Every setting is an environment variable prefixed `BOOKSHELF_`, read from `.env` (and
`../frontend/.env`). See `.env.example`. The ones that matter most:

| Variable | Default | |
|---|---|---|
| `BOOKSHELF_DATABASE_URL` | `postgresql+psycopg://bookshelf@127.0.0.1:54329/bookshelf` | pg-local; Supabase session pooler or a self-hosted Postgres in production |
| `BOOKSHELF_API_KEY` | unset | required for writes when set; mandatory in production |
| `BOOKSHELF_QDRANT_URL` / `_API_KEY` | unset | unset = embedded store in `.qdrant/` |
| `BOOKSHELF_API_EMBED_RUNNER` | `true` | API runs embed jobs when Qdrant is embedded |
| `BOOKSHELF_MODEL_RUNTIME` | `claude` | `claude` (`claude -p`) or `cursor` (`agent -p`, Composer unless overridden) |
| `BOOKSHELF_CLAUDE_BIN` | `claude` | the Claude CLI |
| `BOOKSHELF_CURSOR_BIN` | `agent` | the Cursor CLI, signed in with `agent login` |
| `BOOKSHELF_CURSOR_MODEL_EXPLORE` / `_DISTIL` / `_REASON` | `composer-2.5` | `agent --model` id per tier |
| `BOOKSHELF_CLAUDE_TIMEOUT_SECONDS` | `900` | per model run, either runtime |
| `BOOKSHELF_WORKER_CONCURRENCY` | `2` | parallel jobs / CLI processes |
| `BOOKSHELF_MAX_RUNS_PER_DOCUMENT` | `400` | run ceiling |
| `BOOKSHELF_LIBRARY_DIR` / `_MEDIA_DIR` / `_EXPORTS_DIR` / `_SKILLS_DIR` | repo folders | originals, crops, exports, skills |
| `BOOKSHELF_CORS_ORIGINS` / `_ALLOWED_HOSTS` | `http://localhost:4321` / `*` | explicit in production |
| `BOOKSHELF_OPENALEX_URL` / `_MAILTO` / `_API_KEY` | `https://api.openalex.org` / unset / unset | paper metadata; mailto = polite pool |
| `BOOKSHELF_CLAIM_RELATE_THRESHOLD` / `_MAX_PAIRS` | `0.6` / `12` | claim tracker: cosine that nominates a cross-paper claim pair for `relate-claims`, pairs per job |
| `BOOKSHELF_GROBID_URL` | unset | optional GROBID for paper header + references (P9) |

Generate an API key: `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

## Guardrails

| Guardrail | Where | Behaviour |
|---|---|---|
| API-key auth on writes | `core/security.py` | `X-API-Key` for POST/PATCH/DELETE; constant-time compare |
| Fail-fast config | `core/config.py` | production refuses to boot without a key or with wildcard hosts/origins |
| Rate limiting | `core/ratelimit.py` | fixed window per key or IP; `429` + `Retry-After` (in-process) |
| Body size cap | `core/middleware.py` | `413` above `MAX_REQUEST_BYTES` |
| SSRF guard | `library/infrastructure/fetch.py` | URL ingest refuses hosts resolving to internal addresses, on every redirect hop |
| Uniform errors | `core/errors.py` | one envelope with `request_id` (also on unhandled 500s); no tracebacks on the wire |
| Request correlation | `core/middleware.py` | `X-Request-ID` generated or validated, echoed, on every log line |
| Idempotency | `artifacts_idempotency_idx` | one live artifact per `(type, input_hash, skill_version)` |
| D11 | trigger on `notes` | your words (`raw`) are never rewritten; a highlight may gain them once |

## Error format

```json
{"error": {"code": "not_found", "message": "Document 42 does not exist.", "details": [],
           "request_id": "8f14e45fceea167a5a36dedd4bea2543"}}
```

Codes: `bad_request`, `unauthorized`, `forbidden`, `not_found`, `conflict`,
`payload_too_large`, `validation_error`, `gate_rejected`, `upstream_error`,
`rate_limited`, `internal_error`.

## Docker

```bash
docker build -t bookshelf-api .
docker run --rm -p 8000:8000 --env-file .env bookshelf-api
```

## Reference

FastAPI documentation used here: `../llm-docs/fastapi/llm.txt`, `../llm-docs/fastapi/DOCS_MAP.md`.
