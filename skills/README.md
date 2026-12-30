# Skills: the contract

A skill is a versioned prompt package executed as a job (D5). Python owns everything
deterministic (input selection, hashing, validation, storage); the skill owns judgement.
The boundary is JSON in both directions.

```
skills/<name>/
  SKILL.md       prompt: skill frontmatter + method + hard rules + example
  schema.json    JSON Schema (2020-12) the output must satisfy
  meta.yaml      version, tier, selector, artifact type, gate thresholds
```

## meta.yaml

```yaml
name: distil-chapter            # == directory name
version: 1                      # bump on ANY prompt/schema change → new input_hash → re-runs
description: One line for humans and the review queue.
tier: distil                    # explore | distil | reason  (D16; mapped in app/distillation/infrastructure/models.py)
job_kind: distil_chapter        # JobKind that runs this skill
artifact_type: chapter_distillation
scope: chapter                  # document | chapter | section | block | note
selector: chapter_section_notes # named input selector (table below)
document_selector: null         # optional, chapter-scope skills: the selector a run with no
                                # anchor reads, so the same skill also works book-wide
document_tier: null             # optional: the tier for those book-wide runs (else `tier`)
vision: false                   # true: prompt carries image paths the CLI must read
gates:
  grounding_min: 0.9            # share of leaf spans with >=1 valid cite; 0 disables
  compression: [0.10, 0.25]     # output words / source words; omit to disable
  compression_min_source: null  # below this many source words only the lower edge applies
  max_words: null               # hard cap on output words (summaries: 150)
  coverage_min: null            # book-wide runs: share of the input's chapters the output
                                # must cite; below it → needs_review, `gates.uncovered` lists them
  words_per_minute: null        # spoken output: [low, high] words a minute of the run's
                                # `minutes` param; outside → too_short_to_fill / too_long_to_fit
  verbatim: false               # quoting output: each leaf span's text must be found in the
                                # block it cites (whitespace, curly quotes aside) → not_verbatim
  pill_words: null              # composed pills: [low, high] words each pill body reads
                                # (any object with `kind` + `body`) → pill_too_short / _long
params: {}                      # optional run parameters, chosen per job (below)
variant: null                   # with params: the episode key they name, e.g. "{minutes}m-{format}"
narrate: false                  # the artifact is a script to speak: storing one queues `narrate`
genre: null                     # optional: `paper` for a paper skill (docs/PAPERS.md). A type
                                # two skills write (distil-paper-section and distil-chapter both
                                # write chapter_distillation) goes, for a human edit's schema,
                                # to the skill of the document's genre; null = books and the rest
```

### Run parameters

A skill whose output depends on a choice the reader makes (how long, which format)
declares `params`, each a closed set of `choices` with a `default`:

```yaml
params:
  minutes: {choices: [5, 15, 30], default: 15, description: How long the episode lasts.}
variant: "{minutes}m"
```

`POST /jobs {params: {minutes: 5}}` (or `?params=minutes:5` on the inputs endpoint, and
`"params"` in an outbox envelope) picks them; defaults fill the rest, anything undeclared
or outside its choices is a `422`. The resolved params join the inputs as
`inputs.params`, so each combination has its own `input_hash`, and they name the
artifact's `variant`, which joins the version scope: one document keeps one history per
variant. A skill without `params` has no variant. `write-audio-summary` (minutes, format,
language) and `make-pills` (style) use them.

### Utility skills

A package with `job_kind: null` **and** `artifact_type: null` is a *utility skill*: never
queued, never stored as an artifact. Python builds its input (its `selector` names that
input, not a registered selector), runs it inline through the `ModelRunner`, and keeps the
verdict where it belongs. Its interactive section needs no inputs endpoint or import.

| Skill | Run by | Input | Output |
|---|---|---|---|
| confirm-merge | `app/graph/application/dedup.py` (dedup job) | `pair: {similarity, a, b}`, each side `{canonical, aliases, kind, blurb, documents}` | `{same, confidence, rationale, survivor: a\|b}` → a `same_as` edge, proposed (same) or rejected |
| relate-concepts | `app/graph/application/bridges.py` (bridge job) | `pair: {similarity, a, b}`, each side `{canonical, kind, blurb, book, passages: [{id, heading, text}]}` | `{relation, direction, confidence, rationale, evidence: [A1, B2…]}` → a proposed edge citing both books, or a rejected one for `none` |
| relate-claims | `app/papers/application/claim_pairs.py` (`relate_claims` job, queued when claims are materialized or by `POST /papers/claims/relate`) | `pair: {similarity, a, b}`, each side `{paper, year, claim, kind, strength, passages: [{id, heading, text}]}` | `{relation: supports\|contradicts\|extends\|none, direction, confidence, rationale, evidence: [A1, B2…]}` → a proposed claim ↔ claim edge citing both papers, or a rejected one for `none` |
| grade-recall | `app/study/application/recall_grading.py` (`grade_recall` job, queued when a recall is saved) | `ideas: [{id, tier, text, why}]` (the chapter's salience marks, core and key, else its distillation's spans; I1, I2…), `recall`, `prediction` (or null) | `{ideas: [{id, status, feedback, cue?}], question: {idea, text} \| null, comparison: {predicted, argues, ideas} \| null}` → a `recall_grades` row citing each idea's anchors, and review items for the gaps and the question |
| recommend-next | `app/papers/application/recommend.py` (`recommend_next` job, queued by every candidate rebuild) | `candidates` (top N, best first): `[{id, title, authors, year, venue, abstract, cited_by_count, via, score_parts, leads: [{document: {id, title}, via, intents, rating: {stars, verdict} \| null, passages: [{cite: "<document_id>#<anchor>", kind: citing_sentence \| tldr, text}]}]}]` (`app/papers/application/selectors/shelf.py`) | `{reasons: [{candidate_id, reason, cites}]}` → `reading_candidates.reason` / `reason_cites`; one per candidate, cites only that candidate's passages; scores untouched (P6) |
| synthesize-papers | `app/papers/application/synthesis.py` (`synthesize_papers` job, `POST /paper-sets/{id}/synthesis`) | `set: {name}`, `papers: [{slug, title, authors, year, venue, abstract, card, claims, results}]` with every cite `<slug>:<anchor>`, `comparison: {columns: [{dataset, metric, higher_is_better}], rows: [{method, paper, is_proposed, cells: [{value, unit, cite} \| null]}]}` (`app/papers/application/selectors/sets.py`) | `{blocks, table}`: render blocks (heading, paragraph, bullets, callout, quote) + one `table` block, cites `<slug>:<anchor>` of set members only (render contract checked with qualifiers stripped), every citable member cited → a versioned `paper_syntheses` row (`draft`) |
| plan-build | `app/builds/application/planning.py` (`build_plan` job, queued by `POST /papers/{ref}/builds` and `POST /builds/{id}/replan`) | `paper` (a markdown brief of the paper's core ideas, citations stripped: TL;DR, question, contributions, method, equations, setup, key numbers, claims, limitations), `goal`, `preset: {key, label, stack} \| null`, `stack: str \| null`, `stops: {max_minutes, max_commits, max_budget_usd, done_when}`, `feedback: str \| null`, `previous_plan: BuildPlan \| null` (a replan) | `BuildPlan {summary, stack, repo_name, milestones: [{title, commit, deliverable, done_when}] (3–12, each `commit` a Conventional Commit), layout: [{path, purpose}], out_of_scope, risks, questions}` (docs/BUILDS.md §3) → `builds.plan` (`plan_origin = skill`), state `planned`; no cites. The build itself is an agent package, not a skill: `agents/README.md` |
| triage-papers | `app/discovery/application/triage.py` (`discovery_rank` job) | `topics: [{name, description}]`, `goals: [{title, detail}]`, `papers: [{id, title, abstract, categories, venue}]` (batches of ≤ 10, ids `P1`…; never upvotes, stars or citations) | `{papers: [{id, novelty, evidence, usefulness, clarity (1–5), note, is_survey}]}`, every id once → `discovery_papers.triage`, one part of a score Python computes (docs/DISCOVERY.md X3) |
| overview-paper | `app/discovery/application/write.py` (`discovery_write` job, per pick) | `title`, `authors`, `abstract`, `full_text: str \| null` (PDF text without the references, ≤ 60,000 chars; `app/discovery/infrastructure/fulltext.py`) | `{problem, idea, key_result, limits, for_whom, quotes: [{text, supports: problem\|idea\|key_result\|limits}], takeaway, terms: [{term, meaning}] (≤ 4), check: {question, answer}}` → `discovery_papers.overview`; quotes are looked up in the text, sent back once, then dropped when not found; Python adds `basis: full_text\|abstract` |
| write-digest | `app/discovery/application/write.py` (end of `discovery_write`) | `picks: [{id, title, track: new\|proven, wildcard, why, overview \| null, abstract (only without an overview)}]`, ids `P1`… | `{headline, intro, primer: {concept, text} \| null, themes: [{title, text, paper_ids}]}`, every pick in one theme → `discovery_runs.digest` with stored paper ids; null when unusable twice |
| write-news | `app/discovery/application/news.py` (end of `discovery_write`, after write-digest) | `items: [{id, source, section, site, title, summary, points, comments, uses: [news\|headline\|talked_about\|worth_reading]}]` (ids `N1`…), `topics`, `goals`, `told: [headline]` | `{stories: [{headline, text, item_ids}] (≤ 5), talked_about: [{id, text}] (≤ 2), worth_reading: {id, text} \| null, headlines: [id]}` → `discovery_runs.digest.news`; a story needs two sources whose headlines have words in common, and numbers its items give; what fails is sent back once, then left out |
| explain-paper | `app/discovery/application/explanations.py` (`explain_pick` job, `POST /discovery/papers/{id}/explanations`, kind `simple`) | as overview-paper | `{title, blocks, check: {question, answer}}`: from zero, in steps → `discovery_explanations.body`; drawings must be drawable, and quotes, charts and tables whose content is not in the text are sent back once, then left out; `cites` are emptied |
| draw-paper | `app/discovery/application/explanations.py` (`explain_pick` job, `POST /discovery/papers/{id}/explanations`, kind `visual`) | as overview-paper | the same shape, with at least one `diagram` or `chart` → `discovery_explanations.body`; drawings must be drawable, and quotes, charts and tables whose content is not in the text are sent back once, then left out; `cites` are emptied |
| ask-paper | `app/discovery/application/explanations.py` (`explain_pick` job, `POST /discovery/papers/{id}/explanations`, kind `question`) | as overview-paper, plus `question` | the same shape; `check` null when the paper does not answer → `discovery_explanations.body`; drawings must be drawable, and quotes, charts and tables whose content is not in the text are sent back once, then left out; `cites` are emptied |
| relate-paper | `app/discovery/application/connections.py` (`discovery_write` job per pick, `refresh_pick` job) | `paper: {title, overview fields}`, `known: [{id, kind: claim\|chapter\|digest\|note, from, text}]` (≤ 12, ids `K1`…), `goals: [{title, detail}]`; `correction` + `previous` after a report | `{relations: [{id, relation: contradicts\|supports\|extends\|repeats, text}] (≤ 4), try_this: {goal, text} \| null}` → `discovery_papers.connections` with what `id` names |
| grade-answer | `app/discovery/application/quiz.py` (`grade_answer` job, `POST /discovery/answers`) | `kind: recall\|guess`, `question`, `expected`, `answer`, `paper` | `{verdict: knew\|partly\|missed, feedback, gap: {concept, text} \| null}` → `discovery_answers`; the verdict schedules the card, the gap steers the next digests |
| explain-words | `app/glossary/application/explain.py` (`explain_words` job, queued by a written digest or `POST /glossary/words`) | `papers: [{title, texts}]` (≤ 4), `known: [{term, meaning}]`, `explained: [term]`; or only `again: [{term, also, meaning, example, problem}]` | `{words: [{term, also, meaning, example}]}` → `glossary_terms`, merged by name; explanations that are not easy go back, twice at most (docs/GLOSSARY.md) |
| tune-interests | `app/discovery/application/tune.py` (`tune_interests` job, `POST /discovery/interests/tune`) | `interests: {topics, boost_keywords, block_keywords, authors}`, `papers: [{title, about, topics, categories, authors, feedback: [saved\|more_like_this\|on_shelf\|dismissed]}]` | `{interests, changes: [{change, because}] (≤ 5)}`, the same four lists, validated with `Interests`; `[]` = nothing to change → `discovery_profiles.proposal`, applied only when accepted |

## SKILL.md

One file, two entry points (§7 "No API key"):

```markdown
---
name: distil-chapter
description: …
argument-hint: <document-slug> <anchor>
---

<!-- interactive:start -->
## Interactive use
Run with `$ARGUMENTS` = `<slug> <anchor>`.
1. `curl -s "$BOOKSHELF_API/skills/distil-chapter/inputs?document=<slug>&anchor=<anchor>"`
   returns the exact input JSON the batch runner would send (same input_hash).
2. Do the work below, talking it through with the user.
3. Write `{"skill": "distil-chapter", "document": "<slug>", "anchor": "<anchor>",
   "input_hash": "<from inputs>", "output": {…}}` to `skills/.outbox/<name>-<slug>-<anchor>.json`
4. `curl -s -X POST "$BOOKSHELF_API/artifacts/import" -H "X-API-Key: $BOOKSHELF_API_KEY"
   -H 'content-type: application/json' --data @skills/.outbox/<file>.json`
<!-- interactive:end -->

## Role / Method / Hard rules / Output
…
Output only the JSON object. No prose, no code fences.
```

The inputs response is `{skill, skill_version, document_id, anchor, input_hash, inputs}`; the
skill works on `inputs`. Document-scope skills omit `anchor` (the envelope's `anchor` is then
`null`, as in `inputs.scope.anchor`), and so do chapter-scope skills with a
`document_selector` run on the whole book: the artifact is stored with a null anchor, next to
the per-chapter ones. The note-scope skill (`structure-note`) passes
`note_id=<uuid>` instead of an anchor, and its outbox envelope adds `"note_id": "<uuid>"`.

The batch runner strips the frontmatter and the `interactive` section, then appends:

```
## Input
<the selector's JSON>
```

and pipes the result to the model runtime: `claude -p`, or `agent -p` when
`BOOKSHELF_MODEL_RUNTIME=cursor` (sign in with `agent login`; see the root
[README](../README.md#cursor-instead-of-claude)). `$BOOKSHELF_API`
defaults to `http://127.0.0.1:8000/api/v1`.

## Input envelope (what selectors produce)

Every input is one JSON object with these common keys:

```jsonc
{
  "document": {"slug": "meadows-systems", "title": "…", "authors": ["…"], "year": 2008},
  "scope":    {"anchor": "ch03", "kind": "chapter", "heading": "…", "page_from": 41, "page_to": 66}
}
```

plus the selector-specific keys:

| Selector | Adds | Used by |
|---|---|---|
| `outline_pages` | `pages: [{page, lines: [str]}]` (first ~25 lines of each of the first 30 pages), `toc_text` | parse-outline |
| `element_context` | `element: {anchor, kind, text, meta, image_path?}`, `context: [block]` (on each side the nearest blocks up to 2 of ≥ 8 words, at most 8: a shattered formula's glyph pieces never crowd out the prose that defines it). `image_path` is relative to `.media/` in the inputs (so `input_hash` is location-independent); the batch prompt shows it resolved to the absolute file | describe-figure, explain-code, describe-math, explain-table |
| `scope_blocks` | `blocks: [block]` (all leaves under scope, reading order), `figures: [{anchor, takeaway, blocks}]` (non-low-confidence element explanations inside scope). For a section-scope skill on a chapter that has sections, only the chapter's intro leaves (those no section holds): the intro's `section_note` lives on the chapter anchor and is the first item of `chapter_section_notes` | summarize, distil-section, extract-quotes (chapter) |
| `chapter_section_notes` | `section_notes: [{anchor, heading, body}]`, `figures` as above | distil-chapter |
| `document_chapters` | `chapter_distillations: [{anchor, heading, body}]`, `shelf: [{slug, title, authors, thesis}]` (other documents' brief theses), `existing_concepts: [{canonical, aliases, kind}]` | write-brief, write-guide, link-concepts, make-glossary |
| `chapter_distillation` | `chapter_distillations: [one item]` | make-quiz, make-faq, make-flashcards (chapter) |
| `chapter_salience` | `blocks: [block]` (all leaves of the chapter, reading order), `distillation` (the preferred chapter distillation's body, or `null` before there is one) | mark-salience |
| `document_distillations` | `chapter_distillations` as in `document_chapters`, `book_brief: [section]` (the preferred brief's `thesis` and `ideas` sections, or `[]`), `book_themes: [{name, spans}]` (the preferred book guide's themes, or `[]`). No `shelf` or concepts, so the hash only moves when this book's distillations, brief or guide do | make-quiz, make-faq, make-flashcards (book-wide), write-audio-summary |
| `document_catalogue` | `known: {genre, format, language, pages, tags}`, `front_matter: [{anchor, page, text}]` (the leaves of the first 12 pages, else the first leaves; ≤ 40, ≤ 600 chars each), `contents: [{anchor, heading}]`, `chapter_takeaways: [{anchor, takeaway}]`, `book_brief` and `book_themes` as in `document_distillations`, a paper's `abstract` and `paper_meta`, `existing_themes: [{name, documents}]` (the other cards' themes, most used first). Works right after parse | catalogue-document |
| `document_reading` | `genre`, `chapters: [{anchor, heading, summary, distillation, notes: [{anchor, heading, body}]}]` (every chapter with a preferred distillation; `summary` and a missing note are null / omitted from `notes`), `brief`, `guide`, `glossary`, `quotes`, `paper_card` (each the preferred document-scope body, or null). The chapters offered feed `coverage_min` | compose-reading |
| `document_quotes` | `chapters: [{anchor, heading, quotes, passages}]` — per chapter, its preferred quote set's quote blocks and up to 12 quotable source `block`s (paragraph, quote, aside) that its distillation's callouts and quote blocks cite, most cited first, minus those already quoted; chapters with neither are left out. Plus `book_brief`, `book_themes` as above | extract-quotes (book-wide) |
| `paper_unit_blocks` | One paper unit (a top-level section): `role` (`meta.role`, or null), `paper: {outline: [{heading, role}], abstract: str \| null}` (orientation only: no anchors), `subsections: [{anchor, heading}]`, `blocks: [block]` (every leaf of the unit), `figures` as in `scope_blocks`, `references: [{ordinal, raw}]` (bibliography entries cited inside the unit). Only units: not the abstract, the references or a subsection | distil-paper-section |
| `paper_distillations` | `unit_distillations: [{anchor, heading, role, body}]` (each unit's preferred chapter distillation), `abstract` (`{anchor, blocks}` from the abstract section, else `{anchor: null, text}` from `paper_meta`, else null), `paper_meta: {doi, arxiv_id, venue, year, code_urls, data_urls}` (no counts or topics, so enrichment does not change the hash). The units offered feed `coverage_min` | dissect-paper |
| `paper_claims` | `paper_distillations` plus `paper_card` (the preferred card body, or null). The units' `role` feeds the measured-claim gate (`app.papers.domain.claims`) | extract-claims |
| `paper_explainer` | `paper_distillations` plus `paper_card` (the preferred card body, or null) and `existing_concepts` | simplify-paper |
| `paper_assessment` | `paper_distillations` plus `paper_card` (or null) and `shelf: {papers: [{slug, title, authors, year, tldr}], concepts: existing_concepts}` (other papers with a non-rejected card, their preferred card's TL;DR as text) | assess-paper |
| `paper_review` | `paper_distillations` plus `paper_card` (or null) | review-paper |
| `paper_notation` | `blocks: [block]` (every formula, up to 150, with one prose leaf before and two leaves after it in the same chapter, prose only; once each, in reading order: `first_anchor` is checked against this order), `math_descriptions: [{anchor, takeaway, blocks}]` (describe-math of those formulas), `distilled_formulas: [{latex, meaning, cites}]` (the unit distillations' `math` blocks: inline formulas the parser saw as prose; their cited prose joins `blocks`). Neither → `SelectorError` | make-notation |
| `paper_math` | `paper_notation` (formulas with their prose, `math_descriptions`, `distilled_formulas`) plus `notation_table: [{symbol_latex, meaning, first_anchor, cites}] \| null` and `paper_card` (preferred bodies) and `existing_concepts`. No formulas → `SelectorError` | explain-math |
| `paper_journal_club` | `paper_distillations` plus `paper_card` (or null) and `figures: [{anchor, caption, explanation: {takeaway, blocks} \| null}]` (every figure node) | make-journal-club |
| `paper_results` | `units: [{anchor, heading, role, blocks}]` (the results and experiments units, every block; all units when none is tagged so), `tables: [block]` (table and figure blocks outside them), `explanations: [{anchor, takeaway, blocks}]` (table explanations and figure descriptions, chart data included), `setup: {datasets, baselines, metrics: [name]} \| null` (the preferred card's names), `paper_meta`. Only anchors of those units and of table/figure blocks are valid | extract-results |
| `paper_citations` | `references: [{ordinal, raw, contexts: [{anchor, role, text}]}]` — each in-text-cited bibliography entry (≤ 240 chars of `raw`) with ≤ 3 citing passages: `text` the sentence(s) holding its marker (`app.papers.domain.citation_context`, ≤ 400 chars), `role` the unit's role. Only those passages are valid anchors | classify-citations |
| `paper_concepts` | `unit_distillations` as in `paper_distillations`, `paper_card` and `results_table` (preferred bodies, or null), `existing_concepts` | link-paper-concepts |
| `chapter_pills` | `distillation` (the chapter's preferred distillation body; none → `SelectorError`), `salience: [{tier: core\|key, text, cites}] \| null` (its preferred salience marks), `harvested: [{kind, text, key}]` (the chapter's live pills not made by make-pills: headline or first 12 words, a 12-char `source_key` prefix; ≤ 60). Book and chapter titles are `document.title` and `scope.heading` (`app/pills/application/skill_inputs.py`) | make-pills |
| `note_context` | `note: {id, raw, anchor, highlighted_text}`, `blocks` (anchor's section), `distillation` (nearest chapter distillation body or null), `existing_concepts` | structure-note |

A `block` is `{anchor, kind, text, page, meta}`; `meta` carries `table`, `caption`, `language`,
`latex` when present. `body` is a prior artifact's JSON body.

## Output

Every output is a JSON object. Render content uses the closed block set in
`contracts/render-blocks.schema.json`; reference it from `schema.json` with
`{"$ref": "https://bookshelf.local/contracts/render-blocks.schema.json#/$defs/blocks"}`
(also `#/$defs/spans`, `#/$defs/span`, `#/$defs/block`, `#/$defs/anchor`, `#/$defs/confidence`).

Gates walk the whole output: any object with `text` + `cites` is a leaf span, and any
`cites` / `evidence` array is checked for anchor validity against the document.
A skill may add cross-field hard gates a JSON Schema cannot state (unique symbols, a
figure anchor that must be a figure, slugs from the input): `backend/app/papers/domain/checks.py`
`CHECKS[<skill>]`, run after the schema and anchor gates in batch and interactive imports
(make-pills' live in `backend/app/pills/domain/checks.py`).

| Skill | Output shape |
|---|---|
| parse-outline | `{chapters: [{title, page_from, page_to, sections: [{title, page_from}]}]}` |
| describe-figure | `{kind: chart\|diagram\|table\|photo, caption, alt, blocks, takeaway: span, confidence}` |
| explain-code | `{blocks, concepts: [str], confidence}` |
| describe-math | `{latex, blocks, confidence}` |
| explain-table | `{blocks, takeaway: span, confidence}` |
| summarize | `{blocks}` (3–5 paragraphs, ≤150 words) |
| distil-section, distil-chapter | `{blocks}` |
| write-brief | `{sections: [{key, title, blocks}], read_next: [{slug, anchor?, reason: spans}]}` with keys in order `thesis, ideas, structure, changes, weaknesses, read_next` |
| write-guide | `{sections: [{key, title, blocks}], journey: [{anchor, role, takeaway: spans}], themes: [{name, spans}], numbers: [{value, label: spans}]}` with section keys in order `overview, map, deep_dive, practice`; `map` opens with a `diagram`; `role` is one of `setup, concept, method, evidence, application, synthesis` |
| compose-reading | `{title, preface: [paragraph\|callout], parts: [{id, title, see: [id], blocks}]}`. Part ids are `through-line`, then one per input chapter in order (the chapter anchor), then `connections`. `see` names other part ids (the through-line at least one chapter, `connections` at least two when there are); cites stay source anchors (`app.reading.domain.checks`). The composed PDF prints each chapter part as a bridge above that chapter's approved notes (`app.reading.application.edition`) |
| structure-note | `{blocks, tags: [str], concepts: [str]}` |
| link-concepts | `{concepts: [{canonical, aliases, kind, blurb: spans}], edges: [{src, dst, relation, weight, evidence: [anchor]}]}` where an endpoint is `{kind: concept, ref: <canonical>}` or `{kind: node, ref: <anchor>}` |
| extract-quotes | `{blocks}` (quote blocks only) |
| make-faq | `{items: [{question, answer: spans, group?, detail?: [bullets\|steps\|table\|callout]}]}` — `group` (a topic) and `detail` book-wide only |
| make-quiz | `{items: [{question, choices: [str], answer: int, explanation: spans}]}` |
| make-flashcards | `{items: [{front, back: spans, group?}]}` — `group` book-wide only |
| make-glossary | `{blocks}` (definition blocks only) |
| distil-paper-section | `{blocks}` (stored as the unit's `chapter_distillation`) |
| dissect-paper | `{tldr: spans, question: spans, contributions: [{kind, spans}], method: [block], setup: {datasets, baselines, metrics: [{name, spans}]}, results: [table\|chart\|paragraph\|bullets\|callout\|heading], limitations: {stated, unstated: [spans]}, assumptions: [spans], future_work: [spans], numbers: [{value, label: spans}]}`; `kind` is a claim kind (method, result, theory, dataset, benchmark, position) |
| extract-claims | `{claims: [{key: C1…, text, kind: method\|result\|theory\|dataset\|benchmark\|position, strength: measured\|argued\|speculated, cites: [anchor]}]}`; keys and texts unique, a measured claim cites a results/experiments passage, a table or a figure (`app.papers.domain.checks`). Approved → `claims` rows (`app.papers.application.materialize`) |
| simplify-paper | `{prerequisites: [{concept, shelf_concept: canonical \| null, why: spans}], intuition: [paragraph\|callout\|bullets\|diagram], walkthrough: [block], analogy: spans \| null, equations: [{latex, plain: spans, cites}]}`; `params.level` newcomer \| practitioner \| expert is the variant |
| assess-paper | `{overall: spans, scores: [{criterion, score: 1-5, spans}], reproducibility: [{item, status, spans}], related_shelf: [{slug, why: spans}]}`; each criterion (novelty, rigour, evidence, clarity, reproducibility, relevance) and each checklist item (code, data, hyperparameters, seeds, compute, baselines, ablations, statistical_significance, data_splits, evaluation_protocol) exactly once; status yes \| partial \| no \| unknown |
| review-paper | `{summary: spans, strengths: [spans], weaknesses: [{severity: major\|minor, spans}], questions: [spans], missing_experiments: [spans], verdict: {recommendation: accept\|weak_accept\|borderline\|weak_reject\|reject, confidence: 1-5, spans}}` |
| make-notation | `{symbols: [{symbol_latex, meaning, first_anchor, cites}]}` |
| explain-math | `{big_picture: {problem: spans, map: diagram}, formulas: [{anchor, latex, name, in_plain_words, symbols: [{symbol, everyday}], intuition, diagram, worked_example: {setup, steps, result, extra: table \| chart \| null}, why_here, added_value, common_confusion: callout (caution), try_it: {question, answer}, explore_further: {prerequisites: [{concept, shelf_concept}], search_terms, next_question}}] (1–8, learning order), glossary: [definition], love_note: callout (insight), path: [{title, formula: anchor \| null, minutes, goal}]}`; anchors are input formulas with matching `latex`, every symbol explained, worked arithmetic recomputed, diagrams whole (`app.papers.domain.math_checks`) |
| make-journal-club | `{pitch: spans, key_figure: {anchor, why: spans} \| null, weakest_assumption: {spans}, questions: [spans] (exactly 5), debate: {for: [spans], against: [spans]}}` |
| extract-results | `{rows: [{method, dataset, metric, value: number, unit: str \| null, higher_is_better, is_proposed, setting?: str \| null, cites: [anchor] (1–3)}]}`; values finite, one row per (method, dataset, metric, setting) (`app.papers.domain.checks`) |
| classify-citations | `{citations: [{ordinal, intent: background\|uses\|extends\|compares\|contradicts, cites: [anchor] (1–3)}]}`; ordinals offered and unique, each cites its own contexts. Approved → `paper_references.intent` / `intent_cites` (`app.papers.application.intents`) |
| catalogue-document | `{theme: {name, new}, subjects: [str] (1–6), form, audience, level: introductory\|intermediate\|advanced, description, facts: {publisher, published, edition, isbn, language, series} (null when not printed), cites: [anchor] (1–8)}`. Read where shown (`app.library.application.catalogue`): the library's theme dimension and the lectern's card |
| link-paper-concepts | as link-concepts, stored as `concept_links`; `kind` also method \| dataset \| metric \| task |
| write-audio-summary | `{title, speakers: [{role, persona}] (1–4), sections: [{title, turns: [{speaker: 1–4, text, cites}]}]}`; each turn is a leaf span |
| make-pills | `{threads: [{title, pills (3–6)}] (≤ 3), pills (≤ 10)}`, each pill `{kind: hook\|insight\|remember\|antipattern\|definition\|quiz\|flip, headline (≤ 80 chars), body (that kind's pill body, docs/PILLS.md §2, every span cited), cites (1–8)}`; quiz answers index a choice, no pill restates a `harvested` one or another (`app.pills.domain.checks`); `params.style` plain \| story \| socratic is the variant. Stored as `pill_set`, harvested into `pills` (`skill:make-pills@<version>`) |
