"""The write stage: an overview per pick from its text, then the digest, and what is left
when a reply or the CLI fails."""

import json
from datetime import date

import httpx
import pytest

from app.discovery.application.write import run_write
from app.discovery.domain.vocabulary import DiscoveryStage
from app.discovery.infrastructure.newsfeeds import SOURCES
from app.distillation.application.model_runner import FakeRunner, UsageLimitError
from app.retrieval.infrastructure.embedding import FakeEmbedder
from app.schemas.discovery import DigestBody, PaperOverview
from tests.conftest import idle_transactions
from tests.discovery.factories import make_paper, make_pick, make_run
from tests.discovery.test_fulltext import pdf

ABSTRACT = "Agents lose what they read. Our memory raises recall from 40% to 55% on LoCoMo."
TRUE = {"text": "raises recall from 40% to 55% on LoCoMo", "supports": "key_result"}
ALSO_TRUE = {"text": "Agents lose what they read.", "supports": "problem"}
FALSE = {"text": "our memory is the best ever built", "supports": "idea"}


def overview(*quotes):
    parts = ("problem", "idea", "key_result", "limits", "for_whom")
    learning = {
        "takeaway": "Memory helps.",
        "terms": [{"term": "LoCoMo", "meaning": "A test of long talks."}],
        "check": {"question": "Why does memory help?", "answer": "Agents lose what they read."},
    }
    return json.dumps({p: f"The {p}." for p in parts} | {"quotes": list(quotes)} | learning)


GOOD = overview(TRUE, ALSO_TRUE)
NOTHING = json.dumps({"relations": [], "try_this": None})


def digest(*groups, headline="Memory helps agents"):
    themes = [{"title": "Memory", "text": "They agree.", "paper_ids": list(g)} for g in groups]
    primer = {"concept": "Memory", "text": "Agents need it."}
    body = {"headline": headline, "intro": "Read the first.", "primer": primer, "themes": themes}
    return json.dumps(body)


def fail(_prompt):
    raise UsageLimitError("usage limit reached")


def shown(call):
    return json.JSONDecoder().raw_decode(call["prompt"].split("## Input\n\n", 1)[1])[0]


@pytest.fixture
def run(session):
    return make_run(session, date(2026, 12, 23), stage=DiscoveryStage.WRITE)


def add_picks(session, run, count=1, **fields):
    papers = []
    for n in range(count):
        paper = make_paper(session, f"Paper {n}", **({"abstract": ABSTRACT} | fields))
        make_pick(session, run, paper, position=n)
        papers.append(paper)
    return papers


def write(
    session,
    run,
    overviews,
    digests,
    respond=lambda _: httpx.Response(404),
    relating=None,
    news=None,
):
    client = httpx.Client(transport=httpx.MockTransport(respond))
    return run_write(
        session, run, client=client, embedder=FakeEmbedder(), overview_runner=overviews,
        connect_runner=relating or FakeRunner(NOTHING), digest_runner=digests,
        news_runner=news or FakeRunner("{}"),
        sleep=lambda _: None,
    )  # fmt: skip


def test_each_pick_gets_an_overview_and_the_run_a_digest(session, run):
    first, second = add_picks(session, run, 2)

    result, tokens = write(session, run, FakeRunner(GOOD), FakeRunner(digest(["P2"], ["P1"])))

    for row in (run, first, second):
        session.refresh(row)
    assert result == {"picks": 2, "overviews": 2, "without_overview": 0} and tokens == 30
    assert run.stage is DiscoveryStage.DONE and run.finished_at is not None
    body = DigestBody.model_validate(run.digest)
    assert [t.paper_ids for t in body.themes] == [[second.id], [first.id]]
    stored = PaperOverview.model_validate(first.overview)
    assert stored.basis == "abstract" and [q.text for q in stored.quotes] == [
        TRUE["text"],
        ALSO_TRUE["text"],
    ]
    assert first.overview_version.startswith("overview-paper@")


def test_the_overview_reads_the_full_text_when_there_is_one(session, run):
    (paper,) = add_picks(session, run)
    body = "The authors only study short dialogues. " * 50
    quote = {"text": "The authors only study short dialogues.", "supports": "limits"}
    runner = FakeRunner(overview(TRUE, quote))

    write(
        session, run, runner, FakeRunner(digest(["P1"])),
        lambda _: httpx.Response(200, content=pdf(body)),
    )  # fmt: skip

    assert "only study short dialogues" in shown(runner.calls[0])["full_text"]
    assert paper.overview["basis"] == "full_text" and quote in paper.overview["quotes"]


def test_an_invented_quote_is_sent_back_once_then_dropped(session, run):
    (paper,) = add_picks(session, run)
    runner = FakeRunner(overview(TRUE, FALSE))

    write(session, run, runner, FakeRunner(digest(["P1"])))

    assert len(runner.calls) == 2
    assert "best ever built' is not in the text" in runner.calls[1]["prompt"]
    assert paper.overview["quotes"] == [TRUE]


def test_a_usable_first_reply_survives_a_broken_retry(session, run):
    (paper,) = add_picks(session, run)
    write(session, run, FakeRunner(overview(TRUE, FALSE), "sorry"), FakeRunner(digest(["P1"])))
    assert paper.overview["quotes"] == [TRUE]


def test_one_paper_without_a_usable_reply_does_not_fail_the_run(session, run):
    broken, fine = add_picks(session, run, 2)
    digests = FakeRunner(digest(["P1", "P2"]))

    result, _ = write(session, run, FakeRunner("no", "no", GOOD), digests)

    assert (result["overviews"], result["without_overview"]) == (1, 1)
    assert broken.overview is None and fine.overview is not None
    given = shown(digests.calls[0])["picks"]
    assert (given[0]["overview"], given[0]["abstract"]) == (None, ABSTRACT)
    assert given[1]["overview"]["idea"] == "The idea." and given[1]["abstract"] is None
    assert run.digest is not None


def test_a_usage_limit_fails_the_job_and_a_retry_resumes(session, run):
    add_picks(session, run, 2)
    with pytest.raises(UsageLimitError):
        write(session, run, FakeRunner(GOOD, fail), FakeRunner(digest(["P1", "P2"])))
    session.rollback()
    session.refresh(run)
    assert run.stage is DiscoveryStage.WRITE and run.digest is None

    retry = FakeRunner(GOOD)
    write(session, run, retry, FakeRunner(digest(["P1", "P2"])))

    assert [shown(c)["title"] for c in retry.calls] == ["Paper 1"]
    assert run.stage is DiscoveryStage.DONE and run.digest is not None


def test_a_run_without_picks_is_done_without_a_model_call(session, run):
    overviews, digests = FakeRunner(GOOD), FakeRunner(digest(["P1"]))
    result, tokens = write(session, run, overviews, digests)
    assert overviews.calls == digests.calls == []
    assert (result["picks"], tokens, run.digest, run.stage) == (0, None, None, DiscoveryStage.DONE)


@pytest.mark.parametrize("themes", [(["P1"],), (["P1", "P2"], ["P2"]), (["P1", "P2", "P3"],)])
def test_a_digest_that_misplaces_a_paper_is_refused_and_the_run_still_ends(session, run, themes):
    add_picks(session, run, 2)
    digests = FakeRunner(digest(*themes))

    result, tokens = write(session, run, FakeRunner(GOOD), digests)

    assert len(digests.calls) == 2 and tokens == 40
    assert run.digest is None and "note" in result and run.stage is DiscoveryStage.DONE


def test_a_short_id_never_reaches_the_reader(session, run):
    add_picks(session, run)
    digests = FakeRunner(digest(["P1"], headline="Start with P1, not P7"))

    write(session, run, FakeRunner(GOOD), digests)

    assert "P1 is in the text" in digests.calls[1]["prompt"]
    assert run.digest["headline"] == "Start with Paper 0, not P7"


def test_no_transaction_is_open_during_downloads_and_model_calls(session, run):
    add_picks(session, run, 2)
    seen = []

    def watch(reply):
        def answer(_):
            seen.append(idle_transactions())
            return reply

        return answer

    write(
        session, run, FakeRunner(watch(GOOD)), FakeRunner(watch(digest(["P1", "P2"]))),
        watch(httpx.Response(404)),
    )  # fmt: skip
    assert seen == [0] * (5 + len(SOURCES) + len(run.interests["topics"]))
