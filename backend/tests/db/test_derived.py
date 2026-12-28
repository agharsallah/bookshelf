"""Whole-table results are kept until a table they read changes, whoever changed it."""

import threading

import psycopg
import pytest
from sqlalchemy import text
from sqlmodel import Session

from app.db import changes
from app.db.derived import derived
from app.db.migrate import libpq_url
from app.db.session import engine
from app.models import Document
from tests.api.factories import make_document


class Counted:
    """A computation that says how often it ran."""

    def __init__(self) -> None:
        self.runs = 0

    def __call__(self) -> int:
        self.runs += 1
        return self.runs


@pytest.fixture
def book(session: Session) -> Document:
    return make_document(session)


@pytest.fixture
def compute() -> Counted:
    return Counted()


def test_a_result_is_kept_while_its_tables_stand_still(session: Session, compute):
    assert derived(session, "kept", ("documents",), compute) == 1
    assert derived(session, "kept", ("documents",), compute) == 1
    assert compute.runs == 1


def test_a_commit_to_one_of_its_tables_makes_it_compute_again(
    session: Session, compute, book: Document
):
    derived(session, "edited", ("documents",), compute)
    book.title = "Queueing, second edition"
    session.add(book)
    session.commit()
    assert derived(session, "edited", ("documents",), compute) == 2


def test_writes_elsewhere_and_writes_rolled_back_do_not(session: Session, compute, book: Document):
    derived(session, "unrelated", ("concepts",), compute)
    book.title = "Another title"
    session.add(book)
    session.commit()
    session.execute(text("update concepts set canonical = canonical"))
    session.rollback()
    assert derived(session, "unrelated", ("concepts",), compute) == 1


def test_another_processs_write_counts_once_postgres_reports_it(
    session: Session, compute, book: Document
):
    derived(session, "elsewhere", ("documents",), compute)
    session.rollback()  # a transaction keeps the counters it first read
    with psycopg.connect(libpq_url(engine.url.render_as_string(hide_password=False))) as other:
        other.execute("update documents set title = 'Changed by a worker'")
        other.execute("select pg_stat_force_next_flush()")  # reported now, not within seconds
    assert derived(session, "elsewhere", ("documents",), compute) == 2


def test_requests_at_once_share_one_computation(compute):
    started, release = threading.Event(), threading.Event()

    def slow() -> int:
        started.set()
        release.wait(5)
        return compute()

    def ask(out: list[int]) -> None:
        with Session(engine) as own:
            out.append(derived(own, "shared", ("documents",), slow))

    out: list[int] = []
    threads = [threading.Thread(target=ask, args=(out,)) for _ in range(3)]
    for thread in threads:
        thread.start()
    assert started.wait(5)
    release.set()
    for thread in threads:
        thread.join(5)
    assert out == [1, 1, 1]


@pytest.mark.parametrize(
    ("statement", "tables"),
    [
        ("INSERT INTO edges (id) VALUES (1)", {"edges"}),
        ('update only public."nodes" set words = 1', {"nodes"}),
        ("with gone as (delete from claims returning id) select * from gone", {"claims"}),
        ("truncate table concepts", {"concepts"}),
        ("select updated_at from documents", set()),
    ],
)
def test_the_tables_a_statement_writes(statement: str, tables: set[str]):
    assert set(changes._WRITES.findall(statement)) == tables
