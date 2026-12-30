"""Explanations on demand: what is asked, what is checked against the paper, what is stored."""

import json
import uuid

import httpx
import pytest
from sqlmodel import Session, select

from app.discovery.application import explanations
from app.discovery.domain.explanation import SourceCheck, drawing_problems, numbers
from app.discovery.domain.vocabulary import ExplanationKind as Kind
from app.discovery.infrastructure.duplicates import absorb
from app.discovery.infrastructure.fulltext import FullTextReader
from app.distillation.application.model_runner import FakeRunner
from app.jobs.registry import PermanentJobError
from app.jobs.vocabulary import JobKind
from app.models import DiscoveryExplanation, Job
from tests.conftest import AUTH, idle_transactions
from tests.discovery.factories import make_paper, save

URL = "/api/v1/discovery"
ABSTRACT = "Our memory raises recall from 40% to 55% on 1,200 long conversations."
CHECK = {"question": "Why does memory help?", "answer": "Agents lose what they read."}
DIAGRAM = {
    "type": "diagram",
    "nodes": [{"id": "a", "label": "Read"}, {"id": "b", "label": "Store"}],
    "edges": [{"from": "a", "to": "b"}],
    "cites": [],
}


def text(words, cites=()):
    return {"type": "paragraph", "spans": [{"text": words, "cites": list(cites)}]}


def chart(*values):
    return {
        "type": "chart", "kind": "bar", "x": {"label": "System", "values": ["Before", "After"]},
        "series": [{"name": "Recall", "values": list(values)}], "cites": [],
    }  # fmt: skip


def reply(*blocks, check=CHECK):
    return json.dumps({"title": "Memory, drawn", "blocks": list(blocks), "check": check})


def explain(session, paper, kind, runner, question=""):
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(404)))
    reader = FullTextReader(client, sleep=lambda _: None)
    return explanations.run_explain(session, paper, kind, question, reader=reader, runner=runner)


def stored(session: Session) -> list[DiscoveryExplanation]:
    return list(session.exec(select(DiscoveryExplanation)))


@pytest.fixture
def paper(session):
    return make_paper(session, abstract=ABSTRACT)


def test_a_drawing_is_stored_and_replaced_when_asked_again(session, paper):
    first, tokens = explain(session, paper, Kind.VISUAL, FakeRunner(reply(DIAGRAM, chart(40, 55))))
    again, _ = explain(session, paper, Kind.VISUAL, FakeRunner(reply(DIAGRAM)))

    session.expire_all()
    (row,) = stored(session)
    assert tokens and first["left_out"] == 0
    assert first["explanation_id"] == again["explanation_id"] == str(row.id)
    assert [b["type"] for b in row.body["blocks"]] == ["diagram"]
    assert row.body["basis"] == "abstract" and row.version.startswith("draw-paper@")


def test_no_transaction_is_open_while_the_model_writes(session, paper):
    seen = []

    def write(_prompt):
        seen.append(idle_transactions())
        return reply(text("It stores what it reads."))

    explain(session, paper, Kind.SIMPLE, FakeRunner(write))
    assert seen == [0]


def test_an_invented_number_is_sent_back_once_then_left_out(session, paper):
    runner = FakeRunner(reply(DIAGRAM, chart(40, 91)))
    result, _ = explain(session, paper, Kind.VISUAL, runner)
    assert len(runner.calls) == 2 and "91" in runner.calls[1]["prompt"]
    assert result["left_out"] == 1
    assert [b["type"] for b in stored(session)[0].body["blocks"]] == ["diagram"]


def test_a_drawing_left_without_a_true_picture_fails_and_stores_nothing(session, paper):
    with pytest.raises(PermanentJobError, match="not in the paper"):
        explain(session, paper, Kind.VISUAL, FakeRunner(reply(text("Look."), chart(12, 91))))
    with pytest.raises(PermanentJobError, match="no diagram and no chart"):
        explain(session, paper, Kind.VISUAL, FakeRunner(reply(text("Only words."))))
    assert stored(session) == []


def test_each_question_keeps_its_own_answer_and_invented_quotes_go(session, paper):
    true = {"type": "quote", "text": "raises recall from 40% to 55%", "cites": [], "page": None}
    false = true | {"text": "memory solves every problem there is"}
    runner = FakeRunner(reply(text("Yes.", ["ch01/p001"]), true, false, check=None))
    explain(session, paper, Kind.QUESTION, runner, "Does it help?")
    explain(session, paper, Kind.QUESTION, FakeRunner(reply(text("No."))), "Is it free?")

    assert "Does it help?" in runner.calls[0]["prompt"]
    answers = {row.question: row.body for row in stored(session)}
    assert set(answers) == {"Does it help?", "Is it free?"}
    blocks = answers["Does it help?"]["blocks"]
    assert [b["type"] for b in blocks] == ["paragraph", "quote"]
    assert blocks[0]["spans"][0]["cites"] == []  # the paper is not on the shelf


@pytest.mark.parametrize(
    ("block", "problem"),
    [
        (DIAGRAM | {"edges": [{"from": "a", "to": "z"}]}, "do not exist: z"),
        (
            DIAGRAM | {"nodes": [{"id": "a", "label": "x"}, {"id": "a", "label": "y"}]},
            "share an id",
        ),
        (chart(40, 55, 60), "3 values for 2"),
    ],
)
def test_what_cannot_be_drawn_is_refused(block, problem):
    assert problem in " ".join(drawing_problems([block]))


def test_numbers_are_compared_by_value():
    assert numbers("1,200 runs, 0.50 and 3") == {1200.0, 0.5, 3.0}
    table = {"type": "table", "header": ["n"], "rows": [[{"text": "1200 (55%)", "cites": []}]]}
    assert SourceCheck(ABSTRACT).problem(table) is None
    table["rows"][0][0]["text"] = "56%"
    assert "56" in SourceCheck(ABSTRACT).problem(table)
    assert SourceCheck("It fell by 4.5 points.").problem(chart(-4.5, None)) is None


def test_asking_queues_one_job_per_request(client, session, paper):
    path = f"{URL}/papers/{paper.id}/explanations"

    def ask(**body):
        return client.post(path, json=body, headers=AUTH)

    first = ask(kind="question", question="  Why?? ")
    assert first.status_code == 202 and first.json()["kind"] == JobKind.EXPLAIN_PICK
    assert first.json()["payload"]["question"] == "Why??"
    assert ask(kind="question", question="Why??").json()["id"] == first.json()["id"]
    assert ask(kind="visual").json()["id"] != first.json()["id"]
    assert (
        ask(kind="question").status_code == ask(kind="simple", question="Why?").status_code == 422
    )
    assert client.post(path, json={"kind": "simple"}).status_code == 401
    job = session.get(Job, uuid.UUID(first.json()["id"]))
    asked, kind, question = explanations.request_of(session, job)
    assert (asked.id, kind, question) == (paper.id, Kind.QUESTION, "Why??")


def test_the_page_names_explanations_and_opens_them(client, session, paper):
    explain(session, paper, Kind.QUESTION, FakeRunner(reply(text("Yes."))), "Does it help?")
    item = client.get(f"{URL}/papers", params={"q": "recall"}).json()["items"][0]["paper"]
    assert [(e["kind"], e["question"]) for e in item["explanations"]] == [
        ("question", "Does it help?")
    ]
    (full,) = client.get(f"{URL}/papers/{paper.id}/explanations").json()
    assert full["title"] == "Memory, drawn" and full["check"] == CHECK


def test_a_merged_duplicate_hands_over_what_you_asked(session, paper):
    gone = make_paper(session, "The same work")
    explain(session, paper, Kind.SIMPLE, FakeRunner(reply(text("Kept."))))
    explain(session, gone, Kind.SIMPLE, FakeRunner(reply(text("Dropped."))))
    explain(session, gone, Kind.VISUAL, FakeRunner(reply(DIAGRAM)))
    save(session, gone)
    assert absorb(session, paper.id, gone.id)
    session.commit()
    session.expire_all()
    rows = {r.kind: r for r in stored(session)}
    assert set(rows) == {Kind.SIMPLE, Kind.VISUAL}
    assert {r.paper_id for r in rows.values()} == {paper.id}
    assert rows[Kind.SIMPLE].body["blocks"][0]["spans"][0]["text"] == "Kept."
