-- The glossary (docs/GLOSSARY.md): the hard words in what the app says about your papers, each
-- explained once for someone with no background.
--
--   glossary_terms     one word or name. `names` holds every spelling it is recognised by; `key` is
--                      its own name without case, spaces, hyphens or plural, so it is listed once.
--   glossary_readings  which paper's texts were read for hard words, and as they were when read.
--   glossary_uses      DERIVED: which read papers use which words. Rebuilt after every job.
create table glossary_terms (
  id          uuid primary key default gen_random_uuid(),
  key         text not null unique check (length(key) between 1 and 120),
  term        text not null check (length(term) between 1 and 120),
  names       text[] not null check (cardinality(names) >= 1),
  meaning     text not null check (length(meaning) between 1 and 600),
  example     text not null check (length(example) between 1 and 600),
  version     text not null,   -- <skill>@<version>
  created_at  timestamptz not null default now()
);

create table glossary_readings (
  id           uuid primary key default gen_random_uuid(),
  paper_id     uuid unique references discovery_papers on delete cascade,
  document_id  uuid unique references documents on delete cascade,
  text_hash    text not null,
  version      text not null,   -- <skill>@<version>
  read_at      timestamptz not null default now(),
  check (num_nonnulls(paper_id, document_id) = 1)
);

create table glossary_uses (
  term_id     uuid not null references glossary_terms on delete cascade,
  reading_id  uuid not null references glossary_readings on delete cascade,
  primary key (term_id, reading_id)
);
create index glossary_uses_reading_idx on glossary_uses (reading_id);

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
  'refresh_pick', 'grade_answer', 'explain_words'));

-- Supabase Data API lockdown, as for every other table.
alter table glossary_terms enable row level security;
alter table glossary_readings enable row level security;
alter table glossary_uses enable row level security;
