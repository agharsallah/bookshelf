# Is it right?

Two signals say whether search, answers and the model's texts are good. Both are on
**Pipeline → Stats → Is it right?** (`GET /quality`).

## Test questions

`backend/app/evals/questions.yaml` holds real questions about the papers on the shelf, with the
documents and passages that answer them and the facts a right answer states. Two cannot be answered from
the shelf: there, admitting it is right. Questions about documents you do not have are left out.

With the app running:

```bash
cd backend
uv run python -m app.evals --note "before"      # search only: no model runs
uv run python -m app.evals --answers            # also writes answers: one model run per question
uv run python -m app.evals --only ppo-clip bert-squad
```

| Number | Meaning |
|---|---|
| right document first, in the top 5 | search finds it |
| right passage | a hit is at, inside or around an expected anchor |
| expected facts | share of the facts the answer states, by wording: no model judges |
| cites the right document | the answer rests on it |
| admits what the shelf does not say | for the unanswerable ones |

Each run is kept in `.run-logs/evals/` (the last 50) and compared with the one before, question by
question. Run it before and after changing search, the embedding model or the answer prompt.
**Add the questions your own search got wrong**; they are worth more than any other.

## What you mark as wrong

"Something wrong?" sits under a paper's overview, connections and explanations, and under saved
answers. A report keeps the text as it was and the version of the skill that wrote it, so a skill
that got worse shows. Saved answers are never evidence for other answers, marked or not.
