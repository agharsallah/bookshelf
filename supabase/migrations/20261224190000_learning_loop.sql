-- Digests that know your goals and your shelf, one memory, and a check on what the model writes
-- (docs/DISCOVERY.md §12, docs/QUALITY.md).
--
--   discovery_papers.connections  what a paper changes about what you know and work on.
--   discovery_answers             HUMAN: your answer to a digest's question, how it was graded, and
--                                 the gap it showed. Open gaps steer the next digests.
--   discovery_reports             HUMAN: something the model wrote that you marked as wrong. It is
--                                 closed when that text is written again.
--   saved_answers                 HUMAN: a cited search answer you kept.
alter table discovery_papers add column connections jsonb;  -- {relations, try_this}
alter table discovery_papers add column connections_version text;  -- <skill>@<version>

-- Generated, so a copy of the database computes it again (app.db.sync).
alter table discovery_explanations add column words tsvector generated always as (
  setweight(to_tsvector('english', question), 'A')
  || setweight(jsonb_to_tsvector('english', body, '["string"]'), 'B')
) stored;
create index discovery_explanations_words_idx on discovery_explanations using gin (words);

create table discovery_answers (
  id           uuid primary key default gen_random_uuid(),
  paper_id     uuid not null references discovery_papers on delete cascade,
  kind         text not null check (kind in ('recall', 'guess')),
  source_key   text not null check (length(source_key) between 1 and 80),  -- as in discovery_cards
  question     text not null check (length(question) between 1 and 2000),
  expected     text not null check (length(expected) between 1 and 4000),
  answer       text check (length(answer) between 1 and 4000),  -- null: skipped
  verdict      text check (verdict in ('knew', 'partly', 'missed')),  -- null until graded
  feedback     text,
  gap          jsonb,  -- {concept, text}: what to learn next
  version      text,   -- <skill>@<version>
  created_at   timestamptz not null default now(),
  check (answer is not null or verdict is null)
);
create index discovery_answers_created_idx on discovery_answers (created_at desc);
create index discovery_answers_paper_idx on discovery_answers (paper_id);

create table discovery_reports (
  id           uuid primary key default gen_random_uuid(),
  paper_id     uuid not null references discovery_papers on delete cascade,
  source_key   text not null check (length(source_key) between 1 and 80),  -- 'overview', 'connections' or an explanation id
  problem      text not null check (problem in ('wrong', 'unclear', 'missing')),
  note         text not null default '' check (length(note) <= 1000),
  version      text not null,   -- the skill version that wrote it
  snapshot     jsonb not null,  -- the text as it was
  created_at   timestamptz not null default now(),
  resolved_at  timestamptz      -- when it was written again
);
create unique index discovery_reports_open_idx on discovery_reports (paper_id, source_key)
  where resolved_at is null;

create table saved_answers (
  id           uuid primary key default gen_random_uuid(),
  question     text not null check (length(question) between 1 and 500),
  blocks       jsonb not null,  -- contracts/render-blocks.schema.json, cites are keys of `sources`
  sources      jsonb not null,  -- {cite: {document, paper, anchor}}
  model        text,
  problem      text check (problem in ('wrong', 'unclear', 'missing')),  -- you marked it
  note         text not null default '' check (length(note) <= 1000),
  words        tsvector generated always as (
    setweight(to_tsvector('english', question), 'A')
    || setweight(jsonb_to_tsvector('english', blocks, '["string"]'), 'B')
  ) stored,
  created_at   timestamptz not null default now()
);
create index saved_answers_words_idx on saved_answers using gin (words);
create index saved_answers_created_idx on saved_answers (created_at desc);

alter table jobs drop constraint jobs_kind_check;
alter table jobs add constraint jobs_kind_check check (kind in (
  'parse', 'describe_figure', 'explain_code', 'describe_math', 'explain_table',
  'summarize', 'distil_section', 'distil_chapter', 'brief', 'structure_note',
  'embed', 'link_concepts', 'derive', 'export', 'narrate', 'grade_recall',
  'distil_paper_section', 'dissect_paper', 'link_paper_concepts',
  'paper_structure', 'paper_enrich', 'paper_candidates', 'paper_watch', 'paper_fetch',
  'relate_claims', 'recommend_next', 'synthesize_papers',
  'build_plan', 'build_run', 'harvest_pills',
  'discovery_collect', 'discovery_rank', 'discovery_write', 'tune_interests', 'explain_pick',
  'refresh_pick', 'grade_answer'));

-- Supabase Data API lockdown, as for every other table.
alter table discovery_answers enable row level security;
alter table discovery_reports enable row level security;
alter table saved_answers enable row level security;
