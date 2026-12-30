"""The job that explains hard words: what it reads, what it reuses, and that no word is listed
twice."""

import json
from datetime import date
from hashlib import sha256

import pytest
from sqlmodel import select

from app.discovery.application.skillrun import discovery_skill
from app.discovery.domain.vocabulary import DiscoveryFeedbackKind
from app.distillation.application.model_runner import FakeRunner, OutputError, UsageLimitError
from app.glossary.application.explain import BATCH, run_explain_words
from app.glossary.domain.checks import EasyCheck, names_of, usable
from app.graph.domain.vocabulary import ConceptKind
from app.jobs.registry import get_handler
from app.jobs.vocabulary import JobKind
from app.library.domain.vocabulary import DocumentKind, Genre
from app.models import Concept, DiscoveryFeedback, Document, GlossaryTerm, Job, PaperMeta
from tests.conftest import AUTH
from tests.discovery.factories import OVERVIEW, make_paper, make_pick, make_run, save

HARD = "Conditioning a generator on retrieved passages."


def reply(*words):
    keys = ("term", "also", "meaning", "example")
    return json.dumps({"words": [dict(zip(keys, w, strict=True)) for w in words]})


RAG = ("Retrieval-augmented generation", ["RAG"], "Looking things up first.", "An open-book exam.")
AGENT = ("Agent", [], "A program that acts by itself.", "It books a table for you.")


def shown(call):
    return json.JSONDecoder().raw_decode(call["prompt"].split("## Input\n\n", 1)[1])[0]


@pytest.fixture
def deliver(session):
    run = make_run(session, date(2026, 12, 23))
    position = iter(range(100))

    def one(title="Paper", abstract="RAG helps an agent.", **fields):
        paper = make_paper(session, title, abstract=abstract, **fields)
        make_pick(session, run, paper, position=next(position))
        return paper

    return one


def shelve(session, title, abstract, genre=Genre.PAPER):
    slug = title.lower().replace(" ", "-")
    document = save(
        session,
        Document(
            slug=slug,
            title=title,
            kind=DocumentKind.PDF,
            genre=genre,
            source_path=slug,
            sha256=sha256(slug.encode()).hexdigest(),
        ),
    )
    save(session, PaperMeta(document_id=document.id, abstract=abstract))
    return document


def words(session):
    session.expire_all()
    return {t.term: t for t in session.exec(select(GlossaryTerm)).all()}


def test_words_of_discover_and_the_library_are_explained_once_each(session, client, deliver):
    delivered = deliver("Digest paper")
    document = shelve(session, "Shelf paper", "Agents use RAG too.")
    shelve(session, "A book", "Agents in a book.", genre=Genre.BOOK)
    make_paper(session, "Never shown", abstract="An agent nobody met.")

    result, tokens = run_explain_words(session, runner=FakeRunner(reply(RAG, AGENT)))

    assert (result["papers"], result["words"], tokens) == (2, 2, 10)
    body = client.get("/api/v1/glossary").json()
    assert body["unread"] == 0
    assert [e["term"] for e in body["entries"]] == ["Agent", "Retrieval-augmented generation"]
    for entry in body["entries"]:
        assert entry["paper_count"] == 2
        assert {(p["paper_id"], p["slug"]) for p in entry["papers"]} == {
            (str(delivered.id), None),
            (None, document.slug),
        }


def test_another_name_for_a_known_word_joins_it_and_keeps_its_explanation(session, deliver):
    deliver(abstract="RAG helps.")
    run_explain_words(session, runner=FakeRunner(reply(RAG)))
    deliver(abstract="Retrieval augmented generation and retrieval-first writing.")
    again = ("RAG", ["retrieval-first writing"], "Other words.", "Another example.")

    result, _ = run_explain_words(session, runner=FakeRunner(reply(again)))

    (stored,) = words(session).values()
    assert result["words"] == 0 and stored.meaning == "Looking things up first."
    assert stored.names == [RAG[0], "RAG", "retrieval-first writing"]


def test_two_words_with_one_abbreviation_stay_two(session, deliver):
    deliver(abstract="Average precision (AP) of an access point (AP).")
    precision = ("Average precision", ["AP"], "How often it is right.", "Darts.")
    point = ("Access point", ["AP"], "The box that gives you wifi.", "The one at home.")
    run_explain_words(session, runner=FakeRunner(reply(precision, point)))
    assert {t: w.names for t, w in words(session).items()} == {
        "Average precision": ["Average precision", "AP"],
        "Access point": ["Access point"],
    }


def test_the_model_sees_the_explanations_there_are_and_can_keep_an_easy_one(session, deliver):
    terms = [{"term": "Agent", "meaning": AGENT[2]}, {"term": "RAG", "meaning": HARD}]
    deliver(overview=OVERVIEW | {"terms": terms})
    runner = FakeRunner(reply(RAG, AGENT))

    run_explain_words(session, runner=runner)

    given = shown(runner.calls[0])
    assert given["known"] == terms and "Give them memory." in given["papers"][0]["texts"]
    assert words(session)["Agent"].meaning == AGENT[2]


def test_a_concept_of_the_shelf_is_an_explanation_too(session):
    shelve(session, "Shelf paper", "Agents use RAG.")
    concept = Concept(canonical="Retrieval", aliases=["RAG"], kind=ConceptKind.METHOD, blurb=HARD)
    save(session, concept)
    save(session, Concept(canonical="Diffusion", kind=ConceptKind.METHOD, blurb="Not in it."))
    runner = FakeRunner(reply(RAG))
    run_explain_words(session, runner=runner)
    assert shown(runner.calls[0])["known"] == [{"term": "RAG", "meaning": HARD}]


def test_only_the_hard_explanations_are_said_again(session, deliver):
    deliver()
    hard = (RAG[0], ["RAG"], "An LLM with a retriever.", "A library.")
    runner = FakeRunner(reply(hard, AGENT), reply(RAG))

    result, _ = run_explain_words(session, runner=runner)

    (again,) = shown(runner.calls[1])["again"]
    assert (again["term"], again["problem"]) == (RAG[0], "LLM is not explained")
    assert len(runner.calls) == 2 and result["hard"] == 0
    assert {t: w.meaning for t, w in words(session).items()} == {RAG[0]: RAG[2], "Agent": AGENT[2]}


def test_a_word_that_stays_hard_is_kept_and_counted(session, deliver):
    deliver()
    runner = FakeRunner(reply((RAG[0], ["RAG"], "An LLM with a retriever.", "A library.")))
    result, _ = run_explain_words(session, runner=runner)
    assert len(runner.calls) == 3 and (result["words"], result["hard"]) == (1, 1)


def test_only_new_or_changed_papers_are_read_again(session, deliver):
    paper = deliver()
    runner = FakeRunner(reply(RAG), reply())
    run_explain_words(session, runner=runner)
    run_explain_words(session, runner=runner)
    assert len(runner.calls) == 1

    paper.abstract = "RAG, now with a planner."
    save(session, paper)
    run_explain_words(session, runner=runner)
    assert len(runner.calls) == 2 and shown(runner.calls[1])["explained"] == [RAG[0]]


def test_a_saved_paper_is_read_too(session):
    paper = make_paper(session, abstract="RAG helps.")
    save(session, DiscoveryFeedback(paper_id=paper.id, kind=DiscoveryFeedbackKind.SAVE))
    assert run_explain_words(session, runner=FakeRunner(reply(RAG)))[0]["papers"] == 1


def test_a_word_no_text_uses_is_not_kept(session, deliver):
    deliver(abstract="RAG helps.")
    run_explain_words(session, runner=FakeRunner(reply(RAG, AGENT)))
    assert list(words(session)) == [RAG[0]]


def test_a_batch_without_a_usable_reply_waits_and_the_others_are_kept(session, client, deliver):
    for n in range(BATCH + 1):
        deliver(f"Paper {n}")
    result, _ = run_explain_words(session, runner=FakeRunner("sorry", "sorry", reply(RAG)))
    assert (result["papers"], result["unread"]) == (1, BATCH)
    assert client.get("/api/v1/glossary").json()["unread"] == BATCH


def test_nothing_usable_at_all_fails_the_job(session, deliver):
    deliver()
    with pytest.raises(OutputError):
        run_explain_words(session, runner=FakeRunner("sorry"))


def test_a_usage_limit_keeps_what_was_done(session, deliver):
    def limit(_prompt):
        raise UsageLimitError("usage limit reached")

    for n in range(BATCH + 1):
        deliver(f"Paper {n}")
    with pytest.raises(UsageLimitError):
        run_explain_words(session, runner=FakeRunner(reply(RAG), limit))
    assert list(words(session)) == [RAG[0]]


def test_asking_queues_one_job(session, client):
    assert client.post("/api/v1/glossary/words").status_code == 401
    first = client.post("/api/v1/glossary/words", headers=AUTH)
    again = client.post("/api/v1/glossary/words", headers=AUTH)
    assert first.status_code == 202 and first.json()["id"] == again.json()["id"]
    assert session.exec(select(Job.kind)).all() == [JobKind.EXPLAIN_WORDS]
    import app.jobs.handlers.glossary  # noqa: F401  (registers itself)

    assert get_handler(JobKind.EXPLAIN_WORDS) is not None


def test_the_pages_get_every_word_without_its_papers(session, client, deliver):
    deliver()
    run_explain_words(session, runner=FakeRunner(reply(RAG)))
    word = {
        "key": "retrievalaugmentedgeneration",
        "term": RAG[0],
        "names": [RAG[0], "RAG"],
        "meaning": RAG[2],
        "example": RAG[3],
    }
    assert client.get("/api/v1/glossary/words").json() == [word]
    assert client.get(f"/api/v1/glossary/words/{word['key']}").json() == word
    assert client.get("/api/v1/glossary/words/diffusion").status_code == 404


def test_the_skill_example_is_as_easy_as_its_prompt_asks():
    output = json.loads((discovery_skill("explain-words").directory / "example.json").read_text())
    text = "Large language models (LLMs) hallucinate. We compare RAG with longer prompts."
    check = EasyCheck(name for w in output["words"] for name in names_of(w))
    assert [check.problem(w) for w in output["words"]] == [None] * 3
    assert all(usable(w, text) for w in output["words"])
