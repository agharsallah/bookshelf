"""Whole-table results are kept until a table they read changes, whoever changed it."""

import subprocess
import sys
import threading

import pytest
from sqlalchemy import text
from sqlmodel import Session

from app.db import changes
from app.db.derived import derived
from app.db.session import engine
from app.models import Document
from tests.api.factories import make_document


class Counted:
    """Reads one table, and says how often it did."""

    def __init__(self, session: Session, table: str = "documents") -> None:
        self.session, self.table, self.runs = session, table, 0

    def __call__(self) -> int:
        self.runs += 1
        self.session.execute(text(f"select count(*) from {self.table}"))  # noqa: S608
        return self.runs


@pytest.fixture
def book(session: Session) -> Document:
    return make_document(session)


@pytest.fixture
def compute(session: Session) -> Counted:
    return Counted(session)


def rename(session: Session, book: Document) -> None:
    book.title += ", second edition"
    session.add(book)
    session.commit()


def test_a_result_is_kept_while_its_tables_stand_still(session: Session, compute):
    assert [derived(session, "kept", compute) for _ in range(3)] == [1, 1, 1]


def test_a_commit_to_a_table_it_read_makes_it_compute_again(session: Session, compute, book):
    derived(session, "edited", compute)
    rename(session, book)
    assert derived(session, "edited", compute) == 2


def test_writes_elsewhere_and_writes_rolled_back_do_not(session: Session, book):
    concepts = Counted(session, "concepts")
    derived(session, "unrelated", concepts)
    rename(session, book)
    session.execute(text("update concepts set canonical = canonical"))
    session.rollback()
    assert derived(session, "unrelated", concepts) == 1


def test_a_worker_elsewhere_shows_on_the_next_read(session: Session, compute, book):
    """Another process has its own counters: only what its commit has Postgres report counts."""
    derived(session, "elsewhere", compute)
    session.rollback()  # a transaction keeps the counters it first read
    code = (
        "from sqlalchemy import text; from app.db.session import engine\n"
        "with engine.begin() as c: c.execute(text(\"update documents set title = 'By a worker'\"))"
    )
    subprocess.run([sys.executable, "-c", code], check=True, timeout=30)  # noqa: S603
    assert derived(session, "elsewhere", compute) == 2


def test_a_result_made_of_kept_ones_depends_on_their_tables(session: Session, compute, book):
    derived(session, "inner", compute)
    outer = Counted(session, "concepts")

    def both() -> int:
        derived(session, "inner", compute)  # kept already: its query does not run
        return outer()

    derived(session, "outer", both)
    rename(session, book)
    assert derived(session, "outer", both) == 2


def test_a_failure_is_not_kept(session: Session, compute):
    def fail() -> int:
        raise RuntimeError

    with pytest.raises(RuntimeError):
        derived(session, "failing", fail)
    assert derived(session, "failing", compute) == 1


def test_requests_at_once_share_one_computation():
    started, release, runs = threading.Event(), threading.Event(), []

    def slow() -> int:
        started.set()
        release.wait(5)
        runs.append(1)
        return len(runs)

    def ask(out: list[int]) -> None:
        with Session(engine) as own:
            out.append(derived(own, "shared", slow))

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
