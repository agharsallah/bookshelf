"""Finding a paper again, and the cards that bring one back."""

from datetime import date, timedelta

import pytest
from sqlmodel import select

from app.api.routes.search import get_search_embedder
from app.discovery.application import cards, feedback
from app.discovery.domain.vocabulary import DiscoveryFeedbackKind, ExplanationKind
from app.models import DiscoveryCard, DiscoveryExplanation
from app.models._columns import utcnow
from app.retrieval.infrastructure.embedding import FakeEmbedder
from tests.api.factories import make_book
from tests.api.test_reviews import queue
from tests.conftest import AUTH
from tests.discovery.factories import OVERVIEW, make_paper, make_pick, make_run, save

URL = "/api/v1/discovery"
REVIEWS = "/api/v1/reviews"
CHECK = {"question": "Why does memory help?", "answer": "Agents lose what they read."}


class Meaning(FakeEmbedder):
    """`forgetting` means what `memory` means; everything else is its words."""

    def dense_query(self, text):
        return self._vector(text.replace("forgetting", "memory"))


@pytest.fixture
def embedder(client):
    fake = Meaning()
    client.app.dependency_overrides[get_search_embedder] = lambda: fake
    return fake


def embedded(session, embedder, title, about, **fields):
    return make_paper(
        session, title, abstract="We study it.", embedding=embedder.dense([about])[0],
        embedding_model=embedder.model_id, **fields,
    )  # fmt: skip


def find(client, **params):
    body = client.get(f"{URL}/papers", params=params).json()
    return [(i["paper"]["title"], i["match"]) for i in body["items"]], body["total"]


def test_a_paper_you_met_is_found_by_meaning_and_others_by_words(client, session, embedder):
    met = embedded(session, embedder, "Agents that recall", "memory")
    embedded(session, embedder, "Unseen on memory stores", "memory")
    embedded(session, embedder, "Unseen elsewhere", "memory")
    make_pick(session, make_run(session, date(2026, 12, 22)), met)

    assert find(client, q="forgetting") == ([("Agents that recall", "meaning")], 1)
    found, total = find(client, q="memory stores")
    assert total == 2 and dict(found)["Unseen on memory stores"] in ("both", "words")
    assert "Unseen elsewhere" not in dict(found)


def test_words_of_the_overview_count_and_more_words_rank_first(client, session, embedder):
    make_paper(session, "One", overview=OVERVIEW | {"idea": "A zebra crossing."})
    make_paper(session, "Two", abstract="Zebra and giraffe.")
    found, _ = find(client, q="zebra giraffe")
    assert [title for title, _ in found] == ["Two", "One"]
    assert find(client, q="the of") == ([], 0)


def test_without_a_model_words_still_find(client, session):
    class Away(FakeEmbedder):
        def dense_query(self, text):
            raise RuntimeError("no model")

    client.app.dependency_overrides[get_search_embedder] = Away
    make_paper(session, "Zebra")
    assert find(client, q="zebra") == ([("Zebra", "words")], 1)


def test_the_empty_search_is_a_notebook_of_what_you_met(client, session, embedder):
    old, new, _ = (make_paper(session, t) for t in ("Old", "New", "Never shown"))
    run = make_run(session, date(2026, 12, 22))
    make_pick(session, run, old, 0)
    make_pick(session, run, new, 1)
    feedback.give(session, old, DiscoveryFeedbackKind.SAVE)
    assert find(client) == ([("New", None), ("Old", None)], 2)
    assert find(client, limit=1, offset=1) == ([("Old", None)], 2)
    assert find(client, within="saved") == ([("Old", None)], 1)
    assert find(client, q="study", within="saved")[0] == [("Old", "words")]


# --- Cards -------------------------------------------------------------------------------


def post(client, path, **body):
    return client.post(f"{URL}{path}", json=body, headers=AUTH)


def make_due(session):
    for row in session.exec(select(DiscoveryCard)):
        row.due = utcnow() - timedelta(hours=1)
        session.add(row)
    session.commit()


def test_a_card_comes_back_asks_first_and_moves_on(client, session):
    paper = make_paper(session, overview=OVERVIEW | {"check": CHECK})
    assert post(client, f"/papers/{paper.id}/cards").json()["remembered"] == ["overview"]
    post(client, f"/papers/{paper.id}/cards")
    assert client.get(f"{REVIEWS}/due").json()["total"] == 0

    make_due(session)
    (card,) = client.get(f"{REVIEWS}/due").json()["items"]
    assert (card["prompt"], card["source"], card["document"]) == (CHECK["question"], "paper", None)
    assert card["paper"]["title"] == paper.title and "answer" not in card
    assert client.get(f"{URL}/today").json()["cards_due"] == 1
    url = f"{REVIEWS}/{card['id']}"
    assert client.post(f"{url}/reveal", json={"answer": "  "}, headers=AUTH).status_code == 422
    shown = client.post(f"{url}/reveal", json={"answer": "They forget"}, headers=AUTH).json()
    assert shown["answer"] == [{"text": CHECK["answer"], "cites": []}]
    rated = client.post(f"{url}/rating", json={"rating": 3, "answer": "They forget"}, headers=AUTH)
    assert rated.json()["last_rating"] == 3
    assert client.get(f"{REVIEWS}/due").json()["total"] == 0


def test_books_and_papers_wait_in_one_queue_the_most_overdue_first(client, session):
    book = make_book(session)
    queue(session, book, "early", due=utcnow() - timedelta(days=3))
    queue(session, book, "late", due=utcnow() - timedelta(minutes=5))
    cards.remember(session, make_paper(session, overview=OVERVIEW), None)
    make_due(session)

    due = client.get(f"{REVIEWS}/due").json()
    assert [c["source"] for c in due["items"]] == ["recall", "paper", "recall"]
    assert (due["total"], len(client.get(f"{REVIEWS}/due?limit=2").json()["items"])) == (3, 2)


def test_a_good_answer_waits_longer_than_a_missed_one(session):
    due = {}
    for rating in (1, 3):
        paper = make_paper(session, f"Paper {rating}", overview=OVERVIEW)
        cards.remember(session, paper, None)
        row = session.exec(select(DiscoveryCard).where(DiscoveryCard.paper_id == paper.id)).one()
        due[rating] = cards.rate(session, row.id, rating).due
    assert due[3] > due[1]


def test_an_old_overview_and_an_explanation_can_be_kept_and_forgotten(client, session):
    paper = make_paper(session, overview=OVERVIEW)  # written before it had a check
    made = save(
        session,
        DiscoveryExplanation(
            paper_id=paper.id, kind=ExplanationKind.SIMPLE, version="x@1",
            body={"title": "t", "blocks": [], "check": CHECK, "basis": "abstract"},
        ),
    )  # fmt: skip
    post(client, f"/papers/{paper.id}/cards")
    kept = post(client, f"/papers/{paper.id}/cards", explanation_id=str(made.id)).json()
    assert kept["remembered"] == ["overview", str(made.id)]
    session.expire_all()
    prompts = {c.source_key: (c.prompt, c.answer) for c in session.exec(select(DiscoveryCard))}
    assert prompts["overview"] == ("What did “Memory for agents” find?", "They forget less.")
    left = client.delete(
        f"{URL}/papers/{paper.id}/cards", params={"explanation_id": str(made.id)}, headers=AUTH
    )
    assert left.json()["remembered"] == ["overview"]


def test_a_paper_without_an_overview_has_nothing_to_ask(client, session):
    paper = make_paper(session)
    assert post(client, f"/papers/{paper.id}/cards").status_code == 422
