# Discover — Design

**Status**: building · **Date**: 2026-12-23 · **Extends**: [PAPERS.md](PAPERS.md)

A daily digest of AI papers in two tracks: **New** (just published) and **Proven** (well cited
over the last months). Each paper is summarised, explains why it was picked, and is delivered
once. One click explains it, draws it or answers your question (§11); another puts it on the shelf,
where the paper pipeline does the deep read. The day's industry news is a part of its own (§14).

## 1. Decisions

| # | Decision | Rationale |
|---|---|---|
| X1 | **Feeds suggest, you decide** | A paper enters the shelf only by your click. Discovery rows are not documents |
| X2 | **A paper is delivered once** | `discovery_picks.paper_id` is unique, so a retry or a second track cannot repeat it |
| X3 | **Python ranks; the model grades** | `triage-papers` gives four 1–5 grades from the abstract. They are one named part of a deterministic score (extends P6) |
| X4 | **Attention and citations are judged by age** | Raw counts favour old papers: upvotes and stars are ranked among papers of the same age, citations count per month |
| X5 | **A source may fail** | The run goes on with the others and says which one was missing |
| X6 | **DDD layers** | `domain` has no I/O and is tested without a database; `infrastructure` holds every adapter |

## 2. A run

One `discovery_runs` row, three jobs. Each stage reads `run.stage`, does its work, sets the next
stage and queues its job. A retried or repeated job whose stage is already past is a no-op.
A paper or batch the model refuses is left without its text or grades and the run goes on; a
usage limit, or a model that answers for nothing, fails the job. A run that failed before it was
written gives its picks back when the next day starts: nobody saw them.

    discovery_collect  sources → merge by identity → discovery_papers, discovery_signals
    discovery_rank     eligible → prescore → triage-papers (top 40) → score → select → picks
    discovery_write    overview-paper per pick (full text) → write-digest → write-news (§14) → done

`payload = {"run_id": …}`, `input_hash = run id`. `sequence` 0 is the day's digest; "Find more"
adds 1, 2, … with the next best papers. Dates are the server's local date.

**What it is doing** (`application/activity.py`): each stage reports its step, how far it is, every
search with what it gave, the latest grades and the picks being read. Reports are written on a
connection of their own, at most once a second, and one that cannot be written never fails the run.
The page asks `…/progress` every two seconds while it is visible, works out the time left from the
pace so far, and says so when nothing has been heard for 90 seconds.

## 3. Data

`supabase/migrations/*_discovery.sql`, `backend/app/models/discovery.py`. Skill output is cached
on the paper (`triage`, `overview`) with `<skill>@<version>` in the `_version` column.

- `runs.shortlist`: `[{paper_id, title, track, score, reason}]`, best first, at most 40.
- `runs.counts`: `{found, new, eligible, triaged, picked, rejected: {reason: n}}`, and
  `collected: {arxiv_through, huggingface_on, searches}`: what collect last read, so the next run
  knows what is missing. `activity: {step, searches, graded, reading, updated_at}`: §2; it stays
  after the run as the record of what was searched. Later stages merge into `counts`, never replace it.
- `papers.topic_scores`: `{<hash of the topic's text>: cosine}`, from `embedding`. A paper is compared
  with a topic once; a topic whose words change gets a new hash. The Best of view ranks by them.
- `papers.triage`: `{novelty, evidence, usefulness, clarity, note, is_survey}`.
- `papers.overview`: `{problem, idea, key_result, limits, for_whom, quotes: [{text, supports}], basis,
  takeaway, terms: [{term, meaning}], check: {question, answer}}`. The last three may be missing:
  overviews written before they existed stay as they are.
- `papers.words`: a generated `tsvector` of title, abstract and overview, for "Find a paper".
- `runs.digest`: `{headline, intro, themes: [{title, text, paper_ids}], primer: {concept, text}, news}`; `news`: §14.
- `papers.connections`: `{relations: [{relation, text, known}], try_this: {goal, text}}`; null until looked for.
- `discovery_explanations`, `discovery_cards` (`*_discovery_learning.sql`): §11.
- `discovery_answers`, `discovery_reports` (`*_learning_loop.sql`): §12.

## 4. Sources

| Source | Track | Reads | Limits |
|---|---|---|---|
| arXiv RSS `rss.arxiv.org/rss/<cat+cat>` | New | today's announcements (`new` and `cross`, never `replace*`); empty at weekends | one request every 3 s, one connection |
| arXiv API `export.arxiv.org/api/query` | New | days missed since the last collect, `submittedDate:[… TO …]` | the same 3 s |
| Hugging Face `/api/daily_papers` | New | `date=`, `week=`, `sort=trending`: upvotes, `githubRepo`, `githubStars` | no key |
| OpenAlex `/works` | Proven | computer science works per topic and period, `sort=cited_by_count:desc` | keyless budget $0.10 a day, $0.001 a search |

An empty pool backfills New from Hugging Face's last 30 days. The Proven pool is searched once
per topic and age band (0–1, 1–3, 3–6, 6–12, 12–24 months), which together make every period of
the Best of view: 25 searches ($0.025) for five topics, repeated when they are 7 days old.
OpenAlex dates a work by its venue; `published_on` is the arXiv id's month when that is earlier.

Two papers are one when their arXiv id or DOI match, or when a distinctive title and an author do.
When two stored rows prove to be one work, the delivered row stays, else the one with a
candidate, else the oldest; signals, feedback and skill output move to it.

arXiv rebuilds its feed in the early morning US time (06:16 UTC when measured), so a run before
that reads the previous day's announcements. The next run reads the rest: nothing is lost.

## 5. Scoring

Every part is 0–1 times its weight (`affinity` goes down to −1); the score is their sum, and a missing fact adds 0.

| Part | New | Proven | Fact |
|---|---|---|---|
| `interest` | ✓ | ✓ | best cosine to a topic, a goal (+0.3) or a recent gap (§12), boosted keywords, followed authors |
| `community` | ✓ | | percentile of upvotes and stars among papers of the same age |
| `citations` | | ✓ | OpenAlex percentile and citations per month |
| `venue` | | ✓ | peer reviewed |
| `code` | ✓ | ✓ | a public repository |
| `freshness` | ✓ | | days since publication |
| `affinity` | ✓ | ✓ | cosine to papers you rated ≥ 4, saved, or asked for more like; dismissals subtract |
| `triage` | ✓ | ✓ | mean of the four grades |

**Eligible**: never delivered, not on the shelf, not dismissed, no blocked keyword, has an
abstract; New: published or first seen in the last 14 days (30 on the first run); Proven:
published within `proven_months`, cited at least 10 times, and peer reviewed or on
arXiv (self-published documents carry inflated counts). **Select**: per-track quota, a quality floor,
near-duplicates spread out (MMR), at most one survey, one wildcard outside the topics.

Each track's weights add up to 1 (`domain/scoring.py`). The Best of view leaves `triage` out:
only papers a run considered have grades. A run embeds at most 2,000 papers; the rest wait
(`rejected.waiting`) and stay eligible.

## 6. Skills

| Skill | Tier | Input → output |
|---|---|---|
| `triage-papers` | explore | batches of abstracts, your topics and goals → grades and a one-sentence note each |
| `overview-paper` | distil | one pick's full text → overview, takeaway, terms, a self-check; every quote is checked verbatim |
| `relate-paper` | distil | an overview, what you already know, your goals → what agrees, contradicts or repeats, one thing to try (§12) |
| `grade-answer` | distil | today's question and your answer → verdict, feedback, what was missing (§12) |
| `write-digest` | distil | the picks' overviews and connections, goals, gaps → headline, intro, themes, the one idea to know first |
| `write-news` | distil | the day's headlines, topics, goals, headlines already told → repeated stories, what is talked about, one article, the headlines to list (§14) |
| `explain-paper` · `draw-paper` · `ask-paper` | distil | one paper, when you ask → an explanation from zero, a drawing, an answer (§11) |
| `tune-interests` | distil | interests and feedback → proposed interests, applied only when you accept |

All are utility skills on the CLI runner (D18).

## 7. API

| Endpoint | |
|---|---|
| `GET /discovery/today` | the newest digest, a live run, the next run's time |
| `GET /discovery/runs?q=&limit=&offset=` | past runs, newest first; `q` searches headline, overview and paper titles |
| `POST /discovery/runs` | start the day's run, or "Find more"; returns the live run when there is one (`202`) |
| `GET /discovery/runs/{id}` | picks, shortlist, counts, source errors |
| `POST /discovery/runs/{id}/news` | write only the news of today's digest (`202`, `refresh_news`) |
| `GET /discovery/runs/{id}/progress` | state and activity only: what the page asks while a run is live |
| `GET /discovery/proven?months=&topic=&limit=&offset=` | best of the last months, delivered ones marked |
| `GET /discovery/saved?limit=&offset=` | papers you saved |
| `POST /discovery/papers/{id}/feedback` `{kind}` · `DELETE …/feedback/{kind}` | returns the paper |
| `POST /discovery/papers/{id}/shelf` | Deep read: a queued candidate and its `paper_fetch` job (`202`) |
| `GET /discovery/papers?q=&within=&limit=&offset=` | find a paper again; `within` is `all`, `digests` or `saved` |
| `GET /discovery/papers/{id}/explanations` · `POST` `{kind, question?}` | what was made; make one (`202`, `explain_pick`) |
| `POST /discovery/papers/{id}/cards` `{explanation_id?}` · `DELETE …?explanation_id=` | remember, stop; returns the paper |
| `GET /discovery/papers/{id}` | one paper |
| `POST /discovery/papers/{id}/refresh` `{part}` | write its `overview` or `connections` again (`202`, `refresh_pick`) |
| `PUT /discovery/papers/{id}/reports` `{source_key, problem, note}` · `DELETE …/reports/{source_key}` | mark a text as wrong, take it back |
| `POST /discovery/answers` `{paper_id, kind, source_key, answer?}` · `GET …/{id}` · `POST …/{id}/grade` | answer today's question (skip it without `answer`), follow its grade, try the grade again |
| `GET /discovery/interests` · `PATCH` `{interests: {…}}` | read, change |
| `POST /discovery/interests/tune` · `POST …/proposal/accept` · `DELETE …/proposal` | propose (`202`), accept, drop |

Shapes: `backend/app/schemas/discovery.py`, `discovery_learning.py`. Writes need the API key.

`run` in `/today` is the newest finished run that has picks; `live` is a newer run that is in
progress, failed, or finished with nothing good enough. Save and dismiss exclude each other.

## 8. The daily run

`app/jobs/discovery_schedule.py` is a thread beside the API's worker. Every minute it asks
whether today's run is due: the daily run is on, the local time is past `run_at`, and no run has
today's date. A machine asleep at that time catches up on its next tick; a day's failed run
waits for you. It starts only once you have saved your interests or run Discover by hand, so a
database you just opened spends nothing. It needs `BOOKSHELF_API_WORKER`; `BOOKSHELF_API_DISCOVERY_SCHEDULE=false` turns it
off for a process, the Interests page turns it off for good.

## 9. Module layout

```
backend/app/discovery/
  domain/          interests · paper · identity · eligibility · scoring · selection · explain · schedule
                   explanation (what a made explanation must respect) · news · newspage (§14)
  application/     runs (lifecycle) · activity (progress) · profile · collect · pool · rank · triage · write · tune
                   views · library · proven · feedback · shelf (what the API calls)
                   explanations · cards · find (§11)
                   knowledge · connections · gaps · quiz · reports · refresh · met (§12) · news (§14)
  infrastructure/  arxiv · huggingface · openalex · repository · fulltext · newsfeeds · newssearch
backend/app/pipeline/handlers/discovery.py · app/jobs/discovery_schedule.py
backend/app/api/routes/discovery.py · app/schemas/discovery.py · app/models/discovery.py
skills/triage-papers · overview-paper · write-digest · tune-interests
       explain-paper · draw-paper · ask-paper
frontend/src/pages/discover/ · src/components/discover/ · src/lib/discover/
```

## 10. Two databases

Settings → Database can add what is missing from one database to the other. Discover's tables are
left out of that: both sides read the same feeds and store the same papers under different ids. A
mirror and a snapshot copy them like every other table.

## 11. Learning

A digest you only skim is forgotten in a week. Each paper therefore opens with the sentence to keep,
and offers three things: understand it, find it again, remember it.

**Explanations** are made when you ask, never in advance, and stay with the paper. `simple` and
`visual` exist once per paper; a question is one per wording. Each is an `explain_pick` job that
writes `render-blocks`, so diagrams, charts and tables look as they do in the reader. The full text is
read, or the abstract when there is none, and the page says which. Before saving
(`domain/explanation.py`): quotes must be in the source verbatim, numbers in charts and tables must
appear in it, a drawing must contain a picture, and citations are removed because these papers have no
anchors to cite. What fails is retried, then left out (`left_out` in the job's result).

**Find a paper** looks for words in every stored paper, and compares meaning for the papers those
words found and the ones you met (delivered, saved, explained); both lists are merged by rank. When the embedding model is away, words alone
answer. An empty search lists the papers of your digests, newest first: a notebook of takeaways.

**Remember** keeps one question per paper or explanation, copied from its self-check, so a later
rewrite does not change what you are learning. It comes back the next day, then when FSRS says, as in
the reader's own reviews, and in the same queue: `GET /reviews/due` serves both, under "Due today".

## 12. The loop

A digest that knows what you work on, what you already read and what you got wrong.

```
goals, shelf, notes, earlier digests ─→ rank ─→ overview ─→ connections ─→ digest
                 ▲                                                            │
                 └── gap ←─ verdict ←─ your answer ←─ one question a day ←────┘
```

**Goals** (Interests, at most 5) are things you are working on, not subjects. They weigh more than a
topic, and the card says which one a paper may help with.

**Connections.** For each pick, `knowledge.py` finds the nearest things you know by meaning: approved
claims and chapter notes, your own notes, papers of earlier digests. `relate-paper` keeps those the
paper contradicts, supports, extends or repeats, and proposes one thing to try on a goal. Each links
to where you read it. An older paper is compared when you ask. Without vectors, a paper has none.

**One question a day.** First a card that is due, else an earlier digest's paper you were never
asked about, else a guess about today's first paper. `grade-answer` compares your words with the
answer kept beside the question. The verdict schedules the card, as a rating would. What was missing
becomes a **gap**: for 21 days (three at most), papers that explain it rank higher. "Not today" skips.

**Reports.** "Something wrong?" marks an overview, connections or an explanation. Until it is
written again, it is no evidence for answers; then the skill is given your note and the old text.
See [QUALITY.md](QUALITY.md).

**Search.** The library's search also returns digest papers you met (`papers`), and answers may cite
them (`digest-<id>:p1` overview, `:a1` abstract, `:x1` explanation).

## 13. Reading a digest

A digest is leafed through, not scrolled: a front page (headline, the day's question, themes), then
one paper at a time, beside an index in which every paper has a tab (`DigestReader`, used by today's
digest and by past ones). On a phone the index is a strip of numbers along the top.

- Papers are numbered as they are read, theme by theme. One that two themes name is listed under the first.
- `#paper-<id>` opens a paper; ← and → turn the page, except while you type or are on a paper's tabs.
- A sheet (`PaperSheet`, also the page of one paper) sets the takeaway largest, then has four tabs:
  **The point** (overview), **For you** (why it was picked, connections), **Understand it** (self-check,
  explanations, your question, terms) and **Evidence** (quotes, numbers, score, abstract).
- Every sheet and tab stays mounted, so an explanation goes on being made while you read another paper.
- Which papers you opened is kept in the browser, for the digest read last (`lib/discover/reading.ts`).

The lists (best, find, saved) keep the card (`PaperCard`).

## 14. The news

A digest has two parts, chosen at its top: **Papers** and **News**. The news holds its highlights (up to
five top stories, up to two things people are talking about, one article to
read), then a page of headlines per section. It is written at the end of `discovery_write` and kept in
`digest.news`: `{stories, talked_about, worth_reading, sections: [{name, links}], missing, read_at}`.
Older digests have none, and then show no parts.

| Section | Sources (`SOURCES` in `infrastructure/newsfeeds.py`) |
|---|---|
| Your topics | Google News, searched for your topics (`infrastructure/newssearch.py`) |
| Discussions | Hacker News' front page, Lobsters, the posts passed on most at fosstodon.org (Mastodon) |
| Tech news | Techmeme, TechCrunch, Ars Technica, The Verge, The Register, The New Stack, LWN, Phoronix, SD Times; for security BleepingComputer, The Hacker News, Dark Reading, Krebs, Schneier |
| AI | The Decoder, Wired, MIT Technology Review, OpenAI, Google DeepMind, Google AI, Google Research, Microsoft Research, Apple, Amazon Science, Berkeley, Mistral, Together AI, PyTorch, NVIDIA, Hugging Face, Latent Space, Interconnects, Ahead of AI, Import AI |
| Engineering blogs | Netflix, Meta, Stripe, GitHub, Cloudflare, AWS (news and architecture), Microsoft, Shopify, Airbnb, Pinterest, Spotify, Slack, Discord, Dropbox, DoorDash, Grab, Zalando, Canva, Figma, Jane Street, Fly.io, Tailscale, PlanetScale, Honeycomb, Grafana, Sentry, Docker, Temporal, Redis, Supabase, Neon, Expedia, Wise, Trail of Bits |
| Programming | InfoQ, Simon Willison, Stack Overflow, Martin Fowler, Pragmatic Engineer, ByteByteGo, Marc Brooker, Julia Evans, Dan Luu, Eugene Yan, Hamel Husain, CSS-Tricks, Planet PostgreSQL, Python, TypeScript, Kubernetes, Go, Rust |

All are free and need no key. News is read 2 to 7 days back, blogs 21, because they post less often. The
article to read comes from the last two sections. To follow another feed, add a line. Uber refuses the
request; LinkedIn, Anthropic and Google Developers have no working feed (checked 29 December 2026). X costs
money for each post read, LinkedIn has no search of public posts and Reddit closed its feeds in November
2026, so their posts come in only when another source links to them.

- **The search** takes at most 10 results a phrase, of the last 2 days. The phrases come from the page of the
  day before (`digest.news.searches`), where the skill puts each topic in the words of a headline; the first
  time, they are the topics' names. Goals are never sent. Google names the publisher, who then is the source,
  but gives a redirect for the address; what a feed already gave is found by its title and left out. Paid
  press releases are dropped.
- **The model groups and chooses, Python checks.** `write-news` says which headlines tell one event, judging by
  titles and summaries. The items of a story must share a page or words that say something
  (`domain/news.py`), and its numbers must be in them. What fails is sent back once, then left out.
- **What repeats comes first** (two sources that link to different pages), then the best stories that one
  source tells, each in the model's order. Five are shown, and a further one becomes a headline. An event whose items are all
  over 3 days old (`STORY_DAYS`) is no story. `why` ties a story to a topic or goal.
- A post is "talked about" from 100 points, any other link from 100 comments.
- A section shows at most 10 headlines, 4 of one source, as their sources wrote them. Each source's best
  comes before the second of any.
- **Nothing twice.** Python leaves out every article of the last 30 days' pages, found by its address or a
  title with nearly the same words, those of a page replaced the same day included. The skill gets the
  titles of the last 7 days and leaves out other articles on the same event; only a story may bring one
  back, when something happened since.
- Only headlines and the feeds' summaries are read, never the articles; the page says so.
- **The news alone**: "Get today's news" on today's digest queues `refresh_news`, which writes `digest.news`
  and nothing else. When it fails, the news that was there stays.
- **Layers**: `domain/news.py` (a headline, what makes two alike) and `domain/newspage.py` (what holds, and
  where it goes) know no database, feed or model; `infrastructure/newsfeeds.py` reads the sources;
  `application/news.py` ties them together.
- **It never costs the papers their digest**: when the feeds, the model or a usage limit fail, the
  digest has no news. A source that did not answer is named under the highlights.
