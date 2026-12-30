"""`/discovery`: digests, saved papers, feedback, deep read and interests over HTTP."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.discovery.application.profile import get_profile, save_interests
from app.discovery.application.runs import local_today
from app.discovery.domain.interests import DEFAULT_INTERESTS
from app.jobs.vocabulary import JobKind, JobState
from app.library.domain.vocabulary import Genre
from app.models import Job, ReadingCandidate
from app.papers.domain.vocabulary import CandidateStatus
from tests.api.factories import make_document
from tests.conftest import AUTH
from tests.discovery.factories import (
    OVERVIEW,
    make_paper,
    make_pick,
    make_run,
    make_signal,
    save,
)

URL = "/api/v1/discovery"
DAY = date(2026, 12, 22)


def post(client: TestClient, path: str, **body):
    return client.post(f"{URL}{path}", json=body or None, headers=AUTH)


def digest(headline: str) -> dict:
    return {"headline": headline, "intro": "Today.", "themes": []}


def test_today_is_empty_before_the_first_run(client):
    body = client.get(f"{URL}/today").json()
    assert body["run"] is None and body["live"] is None and body["next_run_at"] is None


def test_today_keeps_the_last_digest_while_a_newer_run_has_nothing_to_show(client, session):
    run = make_run(session, DAY, digest=digest("Memory week"))
    paper = make_paper(session, overview=OVERVIEW, topics=["LLM agents"])
    make_signal(session, paper, citations=30, citation_percentile=0.99)
    make_pick(session, run, paper)
    empty = make_run(session, DAY, 1, counts={"found": 9, "picked": 0})

    body = client.get(f"{URL}/today").json()

    assert body["run"]["id"] == str(run.id) and body["run"]["headline"] == "Memory week"
    shown = body["run"]["picks"][0]
    assert shown["why"] == ["Matches your topic LLM agents"]
    assert shown["paper"]["overview"]["key_result"] == "They forget less."
    assert shown["paper"]["signals"]["citations"] == 30
    assert shown["paper"]["delivered_on"] == DAY.isoformat()
    assert shown["paper"]["url"] == f"https://arxiv.org/abs/{paper.arxiv_id}"
    assert body["live"]["id"] == str(empty.id) and body["live"]["state"] == "done"


def test_starting_a_run_needs_the_key_and_returns_the_live_one_when_repeated(client, session):
    assert client.post(f"{URL}/runs").status_code == 401
    first, second = post(client, "/runs"), post(client, "/runs")
    assert first.status_code == 202 and first.json()["state"] == "queued"
    assert second.json()["id"] == first.json()["id"]

    job = session.get(Job, first.json()["job_id"])
    job.state, job.error = JobState.FAILED, "arXiv is down"
    save(session, job)
    live = client.get(f"{URL}/today").json()["live"]
    assert (live["state"], live["error"]) == ("failed", "arXiv is down")


@pytest.mark.parametrize(
    ("q", "found"),
    [("memory", ["Memory week"]), ("FORGET builders", ["Memory week"]), ("100%", []), ("", None)],
)
def test_past_runs_are_searched_by_digest_title_and_overview(client, session, q, found):
    older = make_run(session, DAY - timedelta(days=1), digest=digest("Vision week"))
    newer = make_run(session, DAY, digest=digest("Memory week"))
    make_pick(session, older, make_paper(session, "Seeing 100 things"))
    make_pick(session, newer, make_paper(session, "Agents", overview=OVERVIEW))

    page = client.get(f"{URL}/runs", params={"q": q}).json()

    expected = ["Memory week", "Vision week"] if found is None else found
    assert [r["headline"] for r in page["items"]] == expected and page["total"] == len(expected)


def test_a_run_shows_its_shortlist_with_reasons(client, session):
    paper = make_paper(session, "Almost")
    item = {"paper_id": str(paper.id), "title": "Almost", "track": "new", "score": 1.0}
    run = make_run(session, DAY, shortlist=[item | {"reason": "Below the quality floor"}])
    body = client.get(f"{URL}/runs/{run.id}").json()
    assert body["shortlist"][0]["reason"] == "Below the quality floor"
    assert body["shortlist"][0]["url"].endswith(paper.arxiv_id)
    assert client.get(f"{URL}/runs/{paper.id}").status_code == 404


def test_save_and_dismiss_exclude_each_other(client, session):
    paper = make_paper(session)
    path = f"/papers/{paper.id}/feedback"
    assert client.post(f"{URL}{path}", json={"kind": "save"}).status_code == 401
    assert post(client, path, kind="save").json()["feedback"] == ["save"]
    assert post(client, path, kind="save").json()["feedback"] == ["save"]
    assert client.get(f"{URL}/saved").json()["total"] == 1
    assert post(client, path, kind="dismiss").json()["feedback"] == ["dismiss"]
    assert client.get(f"{URL}/saved").json()["items"] == []
    gone = client.delete(f"{URL}{path}/dismiss", headers=AUTH)
    assert gone.json()["feedback"] == []


def test_deep_read_queues_the_download_once_and_follows_it(client, session: Session):
    paper = make_paper(session)
    first = post(client, f"/papers/{paper.id}/shelf")
    again = post(client, f"/papers/{paper.id}/shelf")

    assert first.status_code == 202 and first.json()["kind"] == JobKind.PAPER_FETCH
    assert again.json()["id"] == first.json()["id"]
    candidate = session.exec(select(ReadingCandidate)).one()
    assert candidate.status == CandidateStatus.QUEUED and candidate.arxiv_id == paper.arxiv_id
    assert candidate.sources == [{"kind": "discovery", "document_id": None}]

    def state():
        post(client, f"/papers/{paper.id}/feedback", kind="save")
        return client.get(f"{URL}/saved").json()["items"][0]["shelf"]

    assert state()["state"] == "adding"
    job = session.get(Job, first.json()["id"])
    job.state = JobState.FAILED
    save(session, job)
    assert state()["state"] == "failed"
    assert post(client, f"/papers/{paper.id}/shelf").json()["id"] != first.json()["id"]

    document = make_document(session, title="Memory for agents", genre=Genre.PAPER)
    candidate.status, candidate.document_id = CandidateStatus.INGESTED, document.id
    save(session, candidate)
    assert state() == {"state": "on_shelf", "document_slug": document.slug, "job_id": None}
    assert post(client, f"/papers/{paper.id}/shelf").status_code == 409


def test_deep_read_brings_back_a_dismissed_candidate_instead_of_adding_a_second(client, session):
    paper = make_paper(session)
    save(
        session,
        ReadingCandidate(
            title="Other title", arxiv_id=paper.arxiv_id, status=CandidateStatus.DISMISSED
        ),
    )
    assert post(client, f"/papers/{paper.id}/shelf").status_code == 202
    assert session.exec(select(ReadingCandidate)).one().status == CandidateStatus.QUEUED


def test_deep_read_without_an_open_pdf_is_refused_and_leaves_nothing(client, session):
    paper = make_paper(session, arxiv_id=None, doi="10.1/closed")
    assert post(client, f"/papers/{paper.id}/shelf").status_code == 422
    assert session.exec(select(ReadingCandidate)).all() == []


def test_interests_change_field_by_field_and_say_what_is_wrong(client):
    assert client.get(f"{URL}/interests").json()["interests"]["new_per_run"] == 5
    ok = client.patch(f"{URL}/interests", json={"interests": {"new_per_run": 7}}, headers=AUTH)
    assert ok.json()["interests"]["new_per_run"] == 7 and ok.json()["interests"]["topics"]
    bad = client.patch(f"{URL}/interests", json={"interests": {"run_at": "25:00"}}, headers=AUTH)
    assert bad.status_code == 422
    assert bad.json()["error"]["details"][0]["field"] == "interests.run_at"
    assert client.get(f"{URL}/interests").json()["interests"]["new_per_run"] == 7


def test_a_proposal_applies_only_when_accepted(client, session):
    assert post(client, "/interests/proposal/accept").status_code == 404
    assert post(client, "/interests/tune").json()["kind"] == JobKind.TUNE_INTERESTS
    profile = save_interests(session, DEFAULT_INTERESTS)
    wanted = DEFAULT_INTERESTS.model_copy(update={"boost_keywords": ("memory",)})
    profile.proposal = {
        "interests": wanted.model_dump(mode="json"),
        "changes": [{"change": "Boost memory", "because": "You saved 3 papers on it"}],
        "created_at": "2026-12-23T08:00:00Z",
    }
    save(session, profile)
    shown = client.get(f"{URL}/interests").json()
    assert shown["interests"]["boost_keywords"] == []
    assert shown["proposal"]["changes"][0]["change"] == "Boost memory"

    accepted = post(client, "/interests/proposal/accept").json()
    assert accepted["interests"]["boost_keywords"] == ["memory"] and accepted["proposal"] is None

    profile = get_profile(session)
    session.refresh(profile)
    profile.proposal = {"interests": {}, "changes": [], "created_at": "2026-12-23T08:00:00Z"}
    save(session, profile)
    assert client.delete(f"{URL}/interests/proposal", headers=AUTH).status_code == 204
    assert client.get(f"{URL}/interests").json()["proposal"] is None


def test_the_best_of_a_period_keeps_delivered_papers_marked_and_filters_by_topic(client, session):
    recent = local_today() - timedelta(days=40)
    older = local_today() - timedelta(days=300)
    shown = make_paper(session, "Shown", published_on=recent, topics=["LLM agents"])
    other = make_paper(session, "Other", published_on=recent)
    old = make_paper(session, "Old", published_on=older)
    for paper, citations in ((shown, 90), (other, 20), (old, 500)):
        make_signal(session, paper, citations=citations)
    make_pick(session, make_run(session, DAY), shown)

    def titles(**params):
        page = client.get(f"{URL}/proven", params=params).json()
        return [(i["rank"], i["paper"]["title"]) for i in page["items"]]

    assert titles(months=6) == [(1, "Shown"), (2, "Other")]
    assert {title for _, title in titles(months=12)} == {"Shown", "Other", "Old"}
    assert titles(months=6, topic="LLM agents") == [(1, "Shown")]
    first = client.get(f"{URL}/proven", params={"months": 6}).json()["items"][0]["paper"]
    assert first["delivered_on"] == DAY.isoformat() and first["signals"]["citations"] == 90
    assert client.get(f"{URL}/proven", params={"months": 7}).status_code == 422
