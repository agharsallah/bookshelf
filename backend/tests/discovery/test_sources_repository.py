"""Found papers in the database: matching, filling blanks, and rows that become one."""

from datetime import UTC, date, datetime

from sqlmodel import select

from app.discovery.domain.paper import FoundPaper, Signals
from app.discovery.domain.vocabulary import DiscoveryFeedbackKind, DiscoverySource
from app.discovery.infrastructure import repository
from app.models import DiscoveryFeedback, DiscoveryPaper, DiscoveryPick, DiscoverySignal
from tests.discovery.factories import make_paper, make_pick, make_run, make_signal

TODAY = date(2026, 12, 23)
TITLE = "Memory Consolidation for Long-Horizon Agents"


def found(source="arxiv", title=TITLE, **fields):
    defaults = {"published_on": date(2026, 12, 20), "authors": ("Ada Lovelace",)}
    return FoundPaper(source=source, title=title, **(defaults | fields))


def store(session, *papers, day=TODAY):
    saved = repository.save(session, papers, day)
    session.commit()
    return saved


def rows(session):
    return session.exec(select(DiscoveryPaper).order_by(DiscoveryPaper.first_seen_at)).all()


def signals(session):
    return session.exec(select(DiscoverySignal).order_by(DiscoverySignal.observed_on)).all()


def test_two_sources_make_one_row_and_a_repeat_changes_nothing(session):
    papers = [
        found(arxiv_id="2612.00001", abstract="Text.", categories=("cs.AI",)),
        found("huggingface", arxiv_id="2612.00001", signals=Signals(upvotes=4)),
    ]
    first = store(session, *papers)
    (row,) = rows(session)
    updated_at = row.updated_at
    again = store(session, *papers)

    assert (first.found, first.new) == (1, 1)
    assert (again.found, again.new) == (1, 0)
    (row,) = rows(session)
    assert row.updated_at == updated_at
    assert row.title_key == "memory consolidation for long horizon agents"
    assert row.sources == ["arxiv", "huggingface"]
    assert [(s.source, s.upvotes) for s in signals(session)] == [("huggingface", 4)]


def test_a_later_source_fills_blanks_and_never_blanks_a_known_field(session):
    store(session, found(arxiv_id="2612.00001", abstract="Original.", categories=("cs.AI",)))
    store(
        session,
        found(
            "openalex",
            "Memory consolidation, as printed",
            arxiv_id="2612.00001",
            doi="10.1/x",
            openalex_id="W1",
            authors=(),
            published_on=date(2026, 12, 1),
            venue="ICML",
            peer_reviewed=True,
            topic="LLM agents",
        ),
    )
    store(session, found("huggingface", arxiv_id="2612.00001"))

    (row,) = rows(session)
    assert (row.title, row.abstract, row.authors) == (TITLE, "Original.", ["Ada Lovelace"])
    assert (row.doi, row.openalex_id, row.venue) == ("10.1/x", "W1", "ICML")
    assert row.peer_reviewed and row.topics == ["LLM agents"] and row.categories == ["cs.AI"]
    assert row.published_on == date(2026, 12, 20)  # arXiv's day, not OpenAlex's month


def test_the_first_arxiv_date_replaces_one_only_openalex_gave(session):
    store(session, found("openalex", openalex_id="W1", published_on=date(2026, 12, 1)))
    store(session, found(arxiv_id="2612.00001", published_on=date(2026, 12, 9)))
    (row,) = rows(session)
    assert row.published_on == date(2026, 12, 9)


def test_signals_are_kept_per_day_and_a_second_read_keeps_what_it_lacks(session):
    paper = {"source": "huggingface", "arxiv_id": "2612.00001"}
    store(session, found(**paper, signals=Signals(upvotes=4, stars=9)))
    store(session, found(**paper, signals=Signals(upvotes=6)))
    store(session, found(**paper, signals=Signals(upvotes=7)), day=date(2026, 12, 24))

    numbers = [(s.observed_on, s.upvotes, s.stars) for s in signals(session)]
    assert numbers == [(TODAY, 6, 9), (date(2026, 12, 24), 7, None)]


def two_rows(session, **published):
    """A preprint and its published version, stored before anything linked them."""
    preprint = make_paper(
        session, "Consolidating memory", arxiv_id="2601.00001", sources=["arxiv"],
        first_seen_at=datetime(2026, 1, 5, tzinfo=UTC),
    )  # fmt: skip
    venue = make_paper(
        session, "Memory, consolidated", arxiv_id=None, doi="10.1/x", sources=["openalex"],
        **published,
    )  # fmt: skip
    return preprint, venue


def link():
    return found("openalex", arxiv_id="2601.00001", doi="10.1/x", openalex_id="W1")


def test_two_rows_of_one_work_become_the_older_one_and_lose_nothing(session):
    preprint, venue = two_rows(session, embedding=[0.5, 1.0], embedding_model="m")
    kept, gone = preprint.id, venue.id
    make_signal(session, venue, citations=12)
    session.add(DiscoveryFeedback(paper_id=gone, kind=DiscoveryFeedbackKind.SAVE))
    run = make_run(session, TODAY, shortlist=[{"paper_id": str(gone), "title": "x"}])

    saved = store(session, link())

    assert (saved.found, saved.new) == (1, 0)
    (row,) = rows(session)
    assert row.id == kept
    assert (row.arxiv_id, row.doi, row.openalex_id) == ("2601.00001", "10.1/x", "W1")
    assert (row.embedding, row.embedding_model) == ([0.5, 1.0], "m")
    assert [(s.paper_id, s.citations) for s in signals(session)] == [(kept, 12)]
    assert session.get(DiscoveryFeedback, (kept, DiscoveryFeedbackKind.SAVE))
    session.refresh(run)
    assert run.shortlist[0]["paper_id"] == str(kept)


def test_the_delivered_row_is_kept_even_when_it_is_newer(session):
    _, venue = two_rows(session)
    make_pick(session, make_run(session, TODAY), venue)
    kept = venue.id

    store(session, link())

    (row,) = rows(session)
    assert row.id == kept and row.arxiv_id == "2601.00001"
    assert session.exec(select(DiscoveryPick.paper_id)).all() == [kept]


def test_two_delivered_rows_both_stay_and_keep_their_ids(session):
    preprint, venue = two_rows(session)
    run = make_run(session, TODAY)
    make_pick(session, run, preprint, 0)
    make_pick(session, run, venue, 1)

    store(session, link())
    store(session, link())

    ids = [(r.arxiv_id, r.doi, r.openalex_id) for r in rows(session)]
    assert ids == [("2601.00001", None, "W1"), (None, "10.1/x", None)]


def test_the_updated_row_takes_no_id_of_the_other_delivered_one(session):
    """As above, with the published version stored first: it is the one updated."""
    preprint, venue = two_rows(session, first_seen_at=datetime(2025, 12, 1, tzinfo=UTC))
    run = make_run(session, TODAY)
    make_pick(session, run, preprint, 0)
    make_pick(session, run, venue, 1)

    store(session, link())

    ids = [(r.arxiv_id, r.doi, r.openalex_id) for r in rows(session)]
    assert ids == [(None, "10.1/x", "W1"), ("2601.00001", None, None)]


def test_a_late_abstract_drops_what_was_read_without_it(session):
    make_paper(
        session, arxiv_id="2612.00001", abstract=None, embedding=[1.0], embedding_model="m",
        triage={"novelty": 1}, triage_version="triage-papers@1",
    )  # fmt: skip
    store(session, found(arxiv_id="2612.00001", abstract="Now there is one."))
    (row,) = rows(session)
    assert row.abstract == "Now there is one."
    assert (row.embedding, row.triage, row.triage_version) == (None, None, None)


def test_the_triaged_survey_answer_stands(session):
    make_paper(
        session, arxiv_id="2612.00001", is_survey=False, triage={}, triage_version="triage-papers@1"
    )
    store(session, found(arxiv_id="2612.00001", is_survey=True))
    assert rows(session)[0].is_survey is False


def test_values_are_made_to_fit_the_columns(session):
    saved = store(
        session,
        found(
            title="T\x00 long " + "x" * 1200,
            arxiv_id="2612.00001",
            doi="10.1/" + "y" * 400,
            abstract="a\ud800b" + "z" * 21_000,
            venue="v" * 600,
            code_url="javascript:alert(1)",
        ),
        found(title="\x00 "),
    )
    assert (saved.found, saved.new) == (1, 1)
    (row,) = rows(session)
    assert len(row.title) == 1000 and row.title.startswith("T long")
    assert row.doi is None and row.code_url is None
    assert row.abstract.startswith("abz") and len(row.abstract) == 20_000
    assert len(row.venue) == 500


def test_more_papers_than_one_statement_can_take(session):
    """Postgres allows 65,535 parameters a statement: 3,900 rows of 17 columns are more."""
    papers = [
        found("huggingface", f"P{n}", arxiv_id=f"2612.{n:05d}", signals=Signals(upvotes=n))
        for n in range(3900)
    ]
    assert store(session, *papers).new == 3900
    kinds = {s.source for s in signals(session)}
    assert kinds == {DiscoverySource.HUGGINGFACE}
