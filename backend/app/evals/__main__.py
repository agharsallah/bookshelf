"""`uv run python -m app.evals`: see `app.evals`."""

import argparse
import sys
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.evals.run import answerable, evaluate, shelf_slugs
from app.evals.scoring import QUESTIONS, load_questions


def main() -> int:
    parser = argparse.ArgumentParser(prog="app.evals", description="Test search and answers.")
    parser.add_argument("--answers", action="store_true", help="also write and check answers")
    parser.add_argument("--only", nargs="+", metavar="ID", help="only these questions")
    parser.add_argument("--api", default="http://127.0.0.1:8000/api/v1", help="the running API")
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    parser.add_argument("--note", default="", help="what you changed, kept with the result")
    args = parser.parse_args()

    settings = get_settings()
    questions = load_questions(args.questions)
    if args.only:
        questions = [q for q in questions if q.id in set(args.only)]
    key = settings.api_key
    with httpx.Client(base_url=args.api) as client:
        try:
            kept = answerable(questions, shelf_slugs(client))
        except httpx.HTTPError as exc:
            print(f"The API at {args.api} does not answer ({exc}). Start it: scripts/dev.sh")
            return 1
        if not kept:
            print("None of these questions is about a document on this shelf.")
            return 1
        if len(kept) < len(questions):
            print(f"{len(questions) - len(kept)} questions are about documents you do not have.")
        folder = settings.run_logs_dir / "evals"
        report = evaluate(
            client, kept, answers=args.answers, api_key=key, folder=folder, note=args.note
        )
    return 1 if report["summary"]["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
