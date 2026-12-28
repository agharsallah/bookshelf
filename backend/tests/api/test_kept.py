"""Routes whose answer is kept until a table it reads changes (`app.api.encoded.kept`)."""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from tests.api.factories import make_document
from tests.conftest import AUTH

API = "/api/v1"


def test_an_unchanged_shelf_is_not_sent_again(client: TestClient, session: Session):
    make_document(session)
    first = client.get(f"{API}/documents")
    again = client.get(f"{API}/documents", headers={"If-None-Match": first.headers["etag"]})
    assert (again.status_code, again.content) == (304, b"")


@pytest.mark.parametrize("path", ["", "/{slug}"])
def test_an_edit_shows_at_once(client: TestClient, session: Session, path: str):
    url = f"{API}/documents{path.format(slug=make_document(session, slug='shelved').slug)}"
    client.get(url)
    client.patch(f"{API}/documents/shelved", json={"title": "Renamed"}, headers=AUTH)
    assert "Renamed" in client.get(url).text


def test_each_question_has_its_own_answer(client: TestClient, session: Session):
    make_document(session, title="Queues")
    make_document(session, title="Systems")
    titles = [
        [d["title"] for d in client.get(f"{API}/documents", params=p).json()["items"]]
        for p in ({"q": "queues"}, {"q": "systems"}, {"q": "queues"})
    ]
    assert titles == [["Queues"], ["Systems"], ["Queues"]]


def test_a_missing_document_is_404_until_it_is_there(client: TestClient, session: Session):
    assert client.get(f"{API}/documents/late").status_code == 404
    make_document(session, slug="late")
    assert client.get(f"{API}/documents/late").status_code == 200


def test_parameters_are_still_checked_and_documented(client: TestClient):
    assert client.get(f"{API}/documents", params={"limit": 0}).status_code == 422
    operation = client.get("/openapi.json").json()["paths"][f"{API}/documents"]["get"]
    assert {"limit", "q", "genre"} <= {p["name"] for p in operation["parameters"]}
