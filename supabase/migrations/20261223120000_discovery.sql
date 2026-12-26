-- Discover (docs/DISCOVERY.md): a daily digest of new and proven AI papers.
--
--   discovery_profiles  HUMAN: what you want to read (one row today), and a proposed change.
--   discovery_papers    papers seen by the sources, one row per work, with cached skill output.
--   discovery_signals   attention and citations per paper, source and day.
--   discovery_runs      one digest: what was collected, what was considered, what was written.
--   discovery_picks     what a run delivered. `paper_id` is unique: no paper is delivered twice.
--   discovery_feedback  HUMAN: what you did with a paper.
create table discovery_profiles (
  id          uuid primary key default gen_random_uuid(),
  name        text not null unique check (length(name) between 1 and 120),
  interests   jsonb not null,  -- app.discovery.domain.interests.Interests
  proposal    jsonb,           -- tune-interests: {interests, changes, created_at}, until answered
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create trigger discovery_profiles_touch before update on discovery_profiles
  for each row execute function touch_updated_at();

create table discovery_papers (
  id               uuid primary key default gen_random_uuid(),
  arxiv_id         text unique check (length(arxiv_id) <= 40),  -- no version suffix
  doi              text unique check (length(doi) <= 300),
  openalex_id      text unique check (length(openalex_id) <= 40),
  title            text not null check (length(title) between 1 and 1000),
  title_key        text not null check (length(title_key) <= 1000),  -- app.papers.works.title_key
  authors          text[] not null default '{}',
  abstract         text check (length(abstract) <= 20000),
  categories       text[] not null default '{}',  -- arXiv categories, primary first
  topics           text[] not null default '{}',  -- names of the interests topics it matches
  sources          text[] not null default '{}',  -- arxiv | huggingface | openalex
  published_on     date not null,                 -- first arXiv date when there is one
  venue            text check (length(venue) <= 500),
  peer_reviewed    boolean not null default false,
  is_survey        boolean not null default false,
  pdf_url          text check (length(pdf_url) <= 2048),
  code_url         text check (length(code_url) <= 2048),
  project_url      text check (length(project_url) <= 2048),
  embedding        real[],                        -- title + abstract, `embedding_model`
  embedding_model  text,
  triage           jsonb,                         -- triage-papers grades
  triage_version   text,
  overview         jsonb,                         -- overview-paper output
  overview_version text,
  candidate_id     uuid references reading_candidates on delete set null,  -- after Deep read
  first_seen_at    timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);
create index discovery_papers_published_idx on discovery_papers (published_on desc);
create index discovery_papers_title_idx on discovery_papers (title_key);
create index discovery_papers_candidate_idx on discovery_papers (candidate_id);
create trigger discovery_papers_touch before update on discovery_papers
  for each row execute function touch_updated_at();

create table discovery_signals (
  paper_id            uuid not null references discovery_papers on delete cascade,
  source              text not null check (source in ('arxiv', 'huggingface', 'openalex')),
  observed_on         date not null,
  upvotes             int check (upvotes >= 0),
  stars               int check (stars >= 0),
  citations           int check (citations >= 0),
  citation_percentile real check (citation_percentile between 0 and 1),  -- same age and field
  primary key (paper_id, source, observed_on)
);

create table discovery_runs (
  id             uuid primary key default gen_random_uuid(),
  run_date       date not null,
  sequence       int not null default 0 check (sequence >= 0),  -- 0: the day's digest; 1…: "Find more"
  trigger        text not null check (trigger in ('schedule', 'manual')),
  stage          text not null default 'collect' check (stage in ('collect', 'rank', 'write', 'done')),
  job_id         uuid references jobs on delete set null,  -- the stage's job; its failure is the run's
  interests      jsonb not null,               -- as they were when the run started
  counts         jsonb not null default '{}',  -- {found, new, eligible, triaged, picked, rejected: {reason: n}}
  source_errors  jsonb not null default '{}',  -- {source: message}: the run went on without it
  shortlist      jsonb not null default '[]',  -- best papers considered and not picked, with the reason
  digest         jsonb,                        -- write-digest output
  created_at     timestamptz not null default now(),
  finished_at    timestamptz,
  unique (run_date, sequence)
);
create index discovery_runs_job_idx on discovery_runs (job_id);

create table discovery_picks (
  id           uuid primary key default gen_random_uuid(),
  run_id       uuid not null references discovery_runs on delete cascade,
  -- restrict: a delivered paper cannot vanish, and so cannot be delivered again
  paper_id     uuid not null unique references discovery_papers on delete restrict,
  track        text not null check (track in ('new', 'proven')),
  position     int not null check (position >= 0),
  wildcard     boolean not null default false,
  score        real not null,
  score_parts  jsonb not null default '{}',
  why          text[] not null default '{}',
  created_at   timestamptz not null default now(),
  unique (run_id, position)
);

create table discovery_feedback (
  paper_id    uuid not null references discovery_papers on delete cascade,
  kind        text not null check (kind in ('save', 'dismiss', 'more_like_this')),
  created_at  timestamptz not null default now(),
  primary key (paper_id, kind)
);

alter table jobs drop constraint jobs_kind_check;
alter table jobs add constraint jobs_kind_check check (kind in (
  'parse', 'describe_figure', 'explain_code', 'describe_math', 'explain_table',
  'summarize', 'distil_section', 'distil_chapter', 'brief', 'structure_note',
  'embed', 'link_concepts', 'derive', 'export', 'narrate', 'grade_recall',
  'distil_paper_section', 'dissect_paper', 'link_paper_concepts',
  'paper_structure', 'paper_enrich', 'paper_candidates', 'paper_watch', 'paper_fetch',
  'relate_claims', 'recommend_next', 'synthesize_papers',
  'build_plan', 'build_run', 'harvest_pills',
  'discovery_collect', 'discovery_rank', 'discovery_write', 'tune_interests'));

-- Supabase Data API lockdown, as for every other table.
alter table discovery_profiles enable row level security;
alter table discovery_papers enable row level security;
alter table discovery_signals enable row level security;
alter table discovery_runs enable row level security;
alter table discovery_picks enable row level security;
alter table discovery_feedback enable row level security;
