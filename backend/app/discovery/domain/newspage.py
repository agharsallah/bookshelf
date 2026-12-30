"""One day's news page (docs/DISCOVERY.md §14): which of the model's choices hold, and where each
headline goes. No database, feed or model here."""

from collections import Counter
from collections.abc import Sequence, Set
from typing import Any

from app.discovery.domain.news import (
    MAX_FROM_SOURCE,
    MAX_HEADLINES,
    MAX_STORIES,
    MAX_TALKED,
    REPEATED,
    STORY_DAYS,
    Likeness,
    NewsItem,
    Use,
    one_a_page,
    sources_of,
    unknown_numbers,
    url_key,
)


class NewsPage:
    """The items under the short ids the prompt uses, and what may be done with them."""

    def __init__(self, items: Sequence[NewsItem]) -> None:
        self._items = {f"N{n}": item for n, item in enumerate(items, 1)}
        self._likeness = Likeness(items)
        self._newest = max(i.published_at for i in items)

    def _age(self, item: NewsItem) -> int:
        """In days, from the newest item."""
        return (self._newest - item.published_at).days

    def shown(self) -> list[dict[str, Any]]:
        return [
            {
                "id": key,
                "source": i.source,
                "section": i.section,
                "site": i.site,
                "title": i.title,
                "summary": i.summary,
                "days_old": self._age(i),
                "points": i.points,
                "comments": i.comments,
                "uses": i.uses,
            }
            for key, i in self._items.items()
        ]

    def problems(self, output: dict[str, Any]) -> list[str]:
        """What the model is asked to mend, once."""
        found: list[str] = []
        for story in output["stories"]:
            name = story["headline"]
            if unknown := [k for k in story["item_ids"] if k not in self._items]:
                found.append(f"story '{name}': not in the input: {', '.join(unknown)}")
            elif not self._told_by(story):
                found.append(
                    f"story '{name}': its items have nothing in common; keep those of one event"
                )
            elif self._is_old(story):
                found.append(
                    f"story '{name}': all its items are older than {STORY_DAYS} days; leave it out"
                )
            text = _words_of(story)
            found += self._numbers(name, text, self._told_by(story))
        singles: list[tuple[Use, dict[str, Any]]] = [
            *(("talked_about", entry) for entry in output["talked_about"]),
            *((("worth_reading", output["worth_reading"]),) if output["worth_reading"] else ()),
        ]
        for use, entry in singles:
            item = self._items.get(entry["id"])
            if item is None or use not in item.uses:
                found.append(f"{use}: {entry['id']} does not have this use")
            else:
                found += self._numbers(use, entry["text"], [item])
        if unknown := [k for k in output["headlines"] if k not in self._items]:
            found.append(f"headlines: not in the input: {', '.join(unknown)}")
        if found:
            found.append("keep the rest of the answer as it was, all `headlines` included")
        return found

    @staticmethod
    def _numbers(where: str, text: str, items: Sequence[NewsItem]) -> list[str]:
        unknown = unknown_numbers(text, items)
        return [f"{where}: {', '.join(unknown)} is not in its items"] if unknown else []

    def _told_by(self, story: dict[str, Any]) -> list[NewsItem]:
        """The items of a story that tell one event; none when the model grouped strangers."""
        ids = dict.fromkeys(story["item_ids"])
        given = [self._items[k] for k in ids if k in self._items]
        group = self._likeness.together(given)
        return group if len(group) > 1 or len(ids) == 1 else []

    def _is_old(self, story: dict[str, Any]) -> bool:
        return all(self._age(i) > STORY_DAYS for i in self._told_by(story))

    def _repeats(self, story: dict[str, Any]) -> bool:
        """Several sources that link to one page pass on one report."""
        items = self._told_by(story)
        return min(len(sources_of(items)), len(one_a_page(items))) >= REPEATED

    def build(self, output: dict[str, Any]) -> dict[str, Any]:
        """What holds, in the order the model gave it; an item is shown in one place only."""
        used: set[str] = set()

        def fresh(items: Sequence[NewsItem]) -> list[NewsItem]:
            return [i for i in items if url_key(i.url) not in used]

        def take(items: Sequence[NewsItem]) -> None:
            used.update(url_key(i.url) for i in items)

        stories: list[dict[str, Any]] = []
        first: list[NewsItem] = []  # headlines of the stories there was no room for
        # What repeats, then the best of the rest, each in the model's order.
        ranked = sorted(output["stories"], key=lambda s: not self._repeats(s))
        for story in ranked:
            items = fresh(self._told_by(story))
            if not items or self._is_old(story) or unknown_numbers(_words_of(story), items):
                continue
            if len(stories) == MAX_STORIES:
                listed = [self._items.get(k) for k in output["headlines"]]
                first += sorted(items, key=lambda i: i not in listed)[:1]
                continue
            take(items)
            stories.append(
                {
                    "headline": story["headline"],
                    "text": story["text"],
                    "why": story["why"],
                    "sources": sources_of(items),
                    "links": [_link(i) for i in one_a_page(items)],
                }
            )

        def single(use: Use, entry: dict[str, Any]) -> dict[str, Any] | None:
            item = self._items.get(entry["id"])
            if item is None or use not in item.uses or not fresh([item]):
                return None
            if unknown_numbers(entry["text"], [item]):
                return None
            take([item])
            return {"text": entry["text"], "link": _link(item)}

        talked = [t for e in output["talked_about"] if (t := single("talked_about", e))]
        read = output["worth_reading"]
        return {
            "stories": stories,
            "talked_about": talked[:MAX_TALKED],
            "worth_reading": single("worth_reading", read) if read else None,
            "sections": self._sections(output["headlines"], first, used),
        }

    def _sections(
        self, ids: Sequence[str], first: Sequence[NewsItem], used: Set[str]
    ) -> list[dict[str, Any]]:
        """The chosen headlines under their sections: `first`, so that no limit drops them, then
        the best of every source before the second of any."""
        chosen = [self._items[k] for k in dict.fromkeys(ids) if k in self._items]
        rank: Counter[str] = Counter()
        turns: list[tuple[int, NewsItem]] = []
        for item in one_a_page(i for i in chosen if url_key(i.url) not in used):
            rank[item.source] += 1
            turns.append((rank[item.source], item))
        turns.sort(key=lambda turn: turn[0])
        free = [*first, *(item for _, item in turns)]
        taken: Counter[str] = Counter()
        sections: dict[str, list[dict[str, Any]]] = {}
        for item in one_a_page(free):
            links = sections.setdefault(item.section, [])
            if taken[item.source] < MAX_FROM_SOURCE and len(links) < MAX_HEADLINES:
                taken[item.source] += 1
                links.append(_link(item))
        order = list(dict.fromkeys(i.section for i in self._items.values()))
        return [{"name": name, "links": sections[name]} for name in order if name in sections]


def _words_of(story: dict[str, Any]) -> str:
    return f"{story['headline']} {story['text']} {story['why'] or ''}"


def _link(item: NewsItem) -> dict[str, Any]:
    return {
        "source": item.source,
        "site": item.site,
        "title": item.title,
        "url": item.url,
        "summary": item.summary,
        "discussion_url": item.discussion_url,
        "points": item.points,
        "comments": item.comments,
    }
