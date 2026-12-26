"""Does search find the right passage, and are the answers right? (docs/QUALITY.md)

`questions.yaml` holds real questions about the shelf with what a good result contains; `scoring`
compares, without a model; `run` asks a running API and compares with the run before.

    uv run python -m app.evals              # search only: free, seconds
    uv run python -m app.evals --answers    # also written answers: one model run per question
"""
