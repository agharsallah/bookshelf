-- What lies under an anchor (a chapter's sections, elements and words) is read by every
-- statistics page. With the kind and the words in the index those counts never touch the
-- passages themselves. It serves every anchor-prefix lookup the old index did, at the same
-- size, so it takes its place.
create index nodes_under_anchor_idx
  on nodes (document_id, anchor text_pattern_ops) include (kind, words);
drop index nodes_anchor_prefix_idx;
