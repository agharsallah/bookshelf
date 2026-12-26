-- Discover, learning (docs/DISCOVERY.md §11): explanations made when you ask, cards that bring a
-- paper back on a spaced schedule, and a search over every paper seen.
--
--   discovery_explanations  one per paper and kind, or per paper and question; asking again
--                           for the same thing replaces it.
--   discovery_cards         HUMAN: what you chose to remember. Text is copied onto the card, so it
--                           outlives the explanation it came from.
create table discovery_explanations (
  id          uuid primary key default gen_random_uuid(),
  paper_id    uuid not null references discovery_papers on delete cascade,
  kind        text not null check (kind in ('simple', 'visual', 'question')),
  question    text not null default '' check (length(question) <= 500),
  body        jsonb not null,  -- {title, blocks, check, basis}
  version     text not null,   -- <skill>@<version>
  created_at  timestamptz not null default now(),
  check ((kind = 'question') = (question <> '')),
  unique (paper_id, kind, question)
);

create table discovery_cards (
  id           uuid primary key default gen_random_uuid(),
  paper_id     uuid not null references discovery_papers on delete cascade,
  source_key   text not null check (length(source_key) between 1 and 80),  -- 'overview' or an explanation id
  prompt       text not null check (length(prompt) between 1 and 2000),
  answer       text not null check (length(answer) between 1 and 4000),
  card         jsonb not null,  -- FSRS card state, as in review_items
  due          timestamptz not null,
  last_rating  smallint check (last_rating between 1 and 4),
  created_at   timestamptz not null default now(),
  unique (paper_id, source_key)
);
create index discovery_cards_due_idx on discovery_cards (due);

-- Generated, so a copy of the database computes it again (app.db.sync).
alter table discovery_papers add column words tsvector generated always as (
  setweight(to_tsvector('english', title), 'A')
  || setweight(to_tsvector('english', coalesce(overview, '{}'::jsonb)), 'B')
  || setweight(to_tsvector('english', coalesce(abstract, '')), 'C')
) stored;
create index discovery_papers_words_idx on discovery_papers using gin (words);

alter table jobs drop constraint jobs_kind_check;
alter table jobs add constraint jobs_kind_check check (kind in (
  'parse', 'describe_figure', 'explain_code', 'describe_math', 'explain_table',
  'summarize', 'distil_section', 'distil_chapter', 'brief', 'structure_note',
  'embed', 'link_concepts', 'derive', 'export', 'narrate', 'grade_recall',
  'distil_paper_section', 'dissect_paper', 'link_paper_concepts',
  'paper_structure', 'paper_enrich', 'paper_candidates', 'paper_watch', 'paper_fetch',
  'relate_claims', 'recommend_next', 'synthesize_papers',
  'build_plan', 'build_run', 'harvest_pills',
  'discovery_collect', 'discovery_rank', 'discovery_write', 'tune_interests', 'explain_pick'));

-- Supabase Data API lockdown, as for every other table.
alter table discovery_explanations enable row level security;
alter table discovery_cards enable row level security;
