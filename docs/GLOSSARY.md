# Glossary — Design

**Status**: built · **Date**: 2026-12-28 · **Extends**: [DISCOVERY.md](DISCOVERY.md), [PAPERS.md](PAPERS.md)

The hard words in what the app says about your papers, each explained once, for someone with no
background. Point at a word in a text to read its explanation; `/glossary` lists them all.

## 1. Decisions

| # | Decision | Rationale |
|---|---|---|
| G1 | **One entry per word** | `Fine-tuning`, `fine tuning` and `finetuning` share a key, and `LLM` is a name of "Large language model". A second paper adds spellings, never a second entry |
| G2 | **Easy is checked, not only asked for** | Python sends an explanation back when it has a long sentence, an unexplained abbreviation or another hard word (`checks.py`), twice at most |
| G3 | **What exists is reused** | The skill sees the explanations the app has (overview terms, concepts, a paper's glossary and maths words). It copies one that is easy and says a hard one in easier words |
| G4 | **Words are found by their spelling** | A word explained for one paper is explained in every other paper too, without a model call. So the skill lists a word only if papers nearly always mean the special sense |
| G5 | **Pages carry names, not explanations** | A page marks its words as links; the explanation is fetched when you point at one |

## 2. Reading a paper

    explain_words   papers not read yet, or whose texts changed (`texts.py`)
                      → four at a time → explain-words → checks → glossary_terms
                      → which paper uses which word (glossary_uses)

The job is queued when a digest is written, and by "Explain their words" on the page. It reads
papers a digest delivered or you saved (abstract, overview) and papers on the shelf (abstract,
library card, blurb, the paper card's summary and question). Other Discover papers still show the
words the glossary has. A batch is committed as it is done; one without a usable reply waits for
the next job. The job's result says how many explanations stayed hard after the second try.

## 3. Data

`supabase/migrations/*_glossary.sql`, `backend/app/models/glossary.py`.

- `glossary_terms`: `key`, `term`, `names` (every spelling, no two words share one), `meaning`, `example`.
- `glossary_readings`: a paper (Discover's or the shelf's) and the hash of its texts when read.
- `glossary_uses`: derived, rebuilt after every job.

Adding one database's rows to another leaves these out, like Discover's tables.

## 4. API

| Endpoint | |
|---|---|
| `GET /glossary` | every word with papers that use it, and how many papers wait |
| `GET /glossary/words` · `GET …/{key}` | every word, one word |
| `POST /glossary/words` | explain the words of the papers that wait (`202`, `explain_words`) |

## 5. On the page

`Explained` (`frontend/src/components/glossary/`) sets a text with its hard words marked, once per
text. `WordTips.astro` belongs on any page that uses it: it opens the card on hover and keyboard
focus, closes it on Escape, and on a touch screen opens it on the first tap (the second follows the
link). Without JavaScript a word is a link to its entry.

Backend and frontend each find words (`names.py`, `match.ts`); `contracts/glossary-names.cases.json`
tests both with the same cases.
