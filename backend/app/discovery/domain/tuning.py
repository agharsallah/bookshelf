"""What a proposed change of interests may touch."""

from typing import Any

from app.discovery.domain.interests import Interests

TUNABLE = ("topics", "boost_keywords", "block_keywords", "authors")

MAX_EDITS = 10  # items added, removed or reworded; a topic renamed is two


def merged(current: Interests, tuned: dict[str, Any]) -> Interests:
    """`current` with only the tunable fields replaced, validated as a whole."""
    fields = {field: tuned[field] for field in TUNABLE}
    return Interests.model_validate(current.model_dump(mode="json") | fields)


def step_problems(
    before: dict[str, Any], after: dict[str, Any], changes: list[dict[str, Any]]
) -> list[str]:
    """The step is small, it is explained, and no phrase is both boosted and blocked."""
    edits = sum(len(_items(before[f]) ^ _items(after[f])) for f in TUNABLE)
    # A reworded topic counts twice above (old and new text): once is enough.
    old, new = ({t["name"]: t["description"] for t in side["topics"]} for side in (before, after))
    edits -= sum(old[name] != new[name] for name in old.keys() & new.keys())
    problems = []
    if edits and not changes:
        problems.append("the interests differ from the input, but `changes` is empty")
    if changes and not edits:
        problems.append("`changes` is not empty, but the interests are the same as the input")
    if edits > MAX_EDITS:
        problems.append(f"{edits} items changed: keep to small steps, at most {MAX_EDITS}")
    boosted = {word.casefold() for word in after["boost_keywords"]}
    blocked = {word.casefold() for word in after["block_keywords"]}
    already = {w.casefold() for w in before["boost_keywords"]} & {
        w.casefold() for w in before["block_keywords"]
    }
    if both := sorted((boosted & blocked) - already):
        problems.append(f"both boosted and blocked: {', '.join(both)}")
    return problems


def _items(values: list[Any]) -> set[Any]:
    return {(v["name"], v["description"]) if isinstance(v, dict) else v for v in values}
