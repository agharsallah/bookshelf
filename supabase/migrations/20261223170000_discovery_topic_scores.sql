-- Discover (docs/DISCOVERY.md §3): how close each paper is to each of your topics, kept with the
-- embedding it came from. A run compares only what is new, and the Best of view ranks by it.
--   {<hash of the topic's text>: cosine}, valid for `embedding_model`
alter table discovery_papers add column topic_scores jsonb not null default '{}';
