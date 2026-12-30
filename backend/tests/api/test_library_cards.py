"""Library cards on `GET /documents`: each document's preferred catalogue_entry, if any."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.distillation.domain.vocabulary import ArtifactType, Review
from tests.api.factories import make_artifact, make_document, write_file
from tests.conftest import AUTH

URL = "/api/v1/documents"


def entry(theme: str, **facts: object) -> dict:
    return {
        "theme": {"name": theme, "new": False},
        "subjects": ["Interviews", "Storytelling"],
        "form": "practical guide",
        "audience": "Engineers preparing for interviews",
        "level": "introductory",
        "description": "How to tell your work as stories that interviewers can score.",
        "facts": {
            "publisher": None,
            "published": 2025,
            "edition": None,
            "isbn": None,
            "language": "en",
            "series": None,
            **facts,
        },
        "cites": ["ch00/p001"],
    }


def test_the_list_carries_each_documents_card_and_none_without_one(
    client: TestClient, session: Session
):
    carded, bare = make_document(session), make_document(session)
    kind = ArtifactType.CATALOGUE_ENTRY
    make_artifact(session, carded, type=kind, body=entry("Career", isbn="9781234567897"),
                  skill="catalogue-document")  # fmt: skip
    make_artifact(session, carded, type=kind, body=entry("Careers"), version=2,
                  review=Review.DRAFT, skill="catalogue-document")  # fmt: skip

    cards = {d["slug"]: d["catalogue"] for d in client.get(URL).json()["items"]}

    assert cards[bare.slug] is None
    assert cards[carded.slug] == {
        "theme": "Career",  # the approved version, over the newer draft
        "subjects": ["Interviews", "Storytelling"],
        "form": "practical guide",
        "audience": "Engineers preparing for interviews",
        "level": "introductory",
        "description": "How to tell your work as stories that interviewers can score.",
        "publisher": None,
        "published": 2025,
        "edition": None,
        "isbn": "9781234567897",
        "language": "en",
        "series": None,
        "draft": False,
    }
    assert client.get(f"{URL}/{carded.slug}").json()["catalogue"]["theme"] == "Career"


def test_a_chosen_category_wins_over_the_cards_theme_until_it_is_cleared(
    client: TestClient, session: Session
):
    carded = make_document(session)
    make_artifact(session, carded, type=ArtifactType.CATALOGUE_ENTRY, body=entry("Career"),
                  skill="catalogue-document")  # fmt: skip
    url = f"{URL}/{carded.slug}"

    changed = client.patch(url, json={"category": "Leadership"}, headers=AUTH)

    assert changed.json()["category"] == "Leadership"
    assert client.get(url).json()["catalogue"]["theme"] == "Leadership"
    client.patch(url, json={"category": None}, headers=AUTH)
    assert client.get(url).json()["catalogue"]["theme"] == "Career"


def test_a_book_added_as_it_is_takes_the_shelfs_spelling_of_its_category(
    client: TestClient, session: Session, library_dir: Path
):
    shelved = make_document(session)
    make_artifact(session, shelved, type=ArtifactType.CATALOGUE_ENTRY,
                  body=entry("Software architecture"), skill="catalogue-document")  # fmt: skip
    write_file(library_dir, "c4.epub", b"PK fake")
    body = {"path": "c4.epub", "category": "software  Architecture", "as_is": True}

    added = client.post(URL, json=body, headers=AUTH).json()["document"]

    assert (added["category"], added["as_is"]) == ("Software architecture", True)
