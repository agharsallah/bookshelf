"""Copy every row of one database into another of the same schema (Settings → Database).

Two modes, both in one transaction (all or nothing), reading the source in one
repeatable-read snapshot so a write landing mid-copy cannot tear it:

- append (`append_missing`): rows the destination lacks are added, the ones it has are
  left exactly as they are. Rows are matched by primary key (UUIDs) and unique keys, so
  the same row is never added twice. Discover's tables and the glossary are left out
  (`OWN_COPY_PREFIX`).
- mirror (`copy_all`): the destination's rows are replaced by the source's, ending as an
  exact copy; whatever was only on the destination is gone.

Foreign keys are made deferrable for the length of that transaction (and put back before
it commits), so tables load in any order, cycles included (`notes` ↔ `artifacts`); every
check still runs, all at once at the end. Identity sequences are moved past the copied ids.

The schema itself is never copied: both sides must already have the same tables and
columns (`schema_diff`), which is what the migrations guarantee.
"""

import logging
import os
import shutil
import subprocess
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app.db.migrate import libpq_url

logger = logging.getLogger(__name__)

# Bookkeeping of one cluster (its migration log) and the live workers of one database:
# neither describes the library, and copying them would only confuse the other side.
EXCLUDED = frozenset({"_local_migrations", "workers"})
CONNECT_TIMEOUT = 8
# Discover's tables are collected by each database from the same feeds: the same papers and
# days under different ids. Adding one side's rows to the other cannot match them, so an append
# leaves them alone, and the glossary made from them; a mirror copies them like the rest.
OWN_COPY_PREFIX = ("discovery_", "glossary_")

Columns = tuple[tuple[str, str], ...]  # (name, type) in table order
OnTable = Callable[[str, int, int], None]  # table, its index (0-based), how many


def connect(url: str, **kwargs: object) -> psycopg.Connection:
    return psycopg.connect(libpq_url(url), connect_timeout=CONNECT_TIMEOUT, **kwargs)  # type: ignore[arg-type]


def tables(conn: psycopg.Connection) -> dict[str, Columns]:
    """The library's tables and their stored columns (generated ones are computed again)."""
    rows = conn.execute(
        """
        select c.relname, array_agg(array[a.attname, format_type(a.atttypid, a.atttypmod)]
                                    order by a.attnum)
        from pg_class c
        join pg_attribute a on a.attrelid = c.oid and a.attnum > 0 and not a.attisdropped
        where c.relnamespace = 'public'::regnamespace and c.relkind = 'r'
          and not c.relispartition and a.attgenerated = ''
        group by c.relname
        """
    ).fetchall()
    return {
        name: tuple((col, typ) for col, typ in cols)
        for name, cols in rows
        if name not in EXCLUDED and not name.startswith("_")
    }


def schema_diff(source: Mapping[str, Columns], dest: Mapping[str, Columns]) -> list[str]:
    """What stops a copy from `source` into `dest`, in words; empty when they match."""
    problems: list[str] = []
    for name in sorted(source.keys() - dest.keys()):
        problems.append(f"table {name} is missing on the destination")
    for name in sorted(dest.keys() - source.keys()):
        problems.append(f"table {name} is missing on the source")
    for name in sorted(source.keys() & dest.keys()):
        here, there = dict(source[name]), dict(dest[name])
        for col in sorted(here.keys() - there.keys()):
            problems.append(f"column {name}.{col} is missing on the destination")
        for col in sorted(there.keys() - here.keys()):
            problems.append(f"column {name}.{col} is missing on the source")
        for col in sorted(here.keys() & there.keys()):
            if here[col] != there[col]:
                problems.append(f"column {name}.{col} is {here[col]} here, {there[col]} there")
    return problems


@dataclass(frozen=True)
class Summary:
    """What a database holds, in the few numbers a person compares before a sync."""

    documents: int
    notes: int
    artifacts: int
    collections: int
    running_jobs: int
    last_change: datetime | None


def summary(conn: psycopg.Connection) -> Summary:
    row = conn.execute(
        """
        select (select count(*) from documents),
               (select count(*) from notes),
               (select count(*) from artifacts),
               (select count(*) from collections),
               (select count(*) from jobs where state = 'running'),
               greatest((select max(updated_at) from documents),
                        (select max(created_at) from notes),
                        (select max(updated_at) from reading_positions),
                        (select max(created_at) from artifacts),
                        (select max(updated_at) from collections))
        """
    ).fetchone()
    if row is None:  # pragma: no cover - a select without from always returns its row
        raise RuntimeError("summary query returned nothing")
    return Summary(*row)


def _foreign_keys(conn: psycopg.Connection) -> list[tuple[str, str]]:
    return conn.execute(
        """
        select c.relname, k.conname
        from pg_constraint k join pg_class c on c.oid = k.conrelid
        where k.contype = 'f' and k.connamespace = 'public'::regnamespace
          and not k.condeferrable
        order by 1, 2
        """
    ).fetchall()


def _sequences(conn: psycopg.Connection) -> list[tuple[str, str, str]]:
    """(sequence, table, column) for every identity or serial column of the library."""
    return conn.execute(
        """
        select s.relname, t.relname, a.attname
        from pg_depend d
        join pg_class s on s.oid = d.objid and s.relkind = 'S'
        join pg_class t on t.oid = d.refobjid
        join pg_attribute a on a.attrelid = t.oid and a.attnum = d.refobjsubid
        where s.relnamespace = 'public'::regnamespace and d.deptype in ('a', 'i')
        """
    ).fetchall()


def _alter_keys(conn: psycopg.Connection, keys: list[tuple[str, str]], mode: str) -> None:
    for table, name in keys:
        conn.execute(
            sql.SQL("alter table {} alter constraint {} " + mode).format(
                sql.Identifier(table), sql.Identifier(name)
            )
        )


Fill = Callable[[str, Columns, psycopg.Copy], None]  # writes one table's rows into a COPY


@contextmanager
def _deferred_keys(dest: psycopg.Connection) -> Iterator[None]:
    """One write transaction on `dest` with every foreign key checked at its end, so tables
    load in any order (cycles included). The keys are put back before it commits."""
    with dest.transaction():
        dest.execute("set local statement_timeout = 0")  # a big table may outlast it
        dest.execute("set local idle_in_transaction_session_timeout = 0")
        keys = _foreign_keys(dest)
        _alter_keys(dest, keys, "deferrable initially deferred")
        dest.execute("set constraints all deferred")
        yield
        dest.execute("set constraints all immediate")  # every foreign key checked, here
        _alter_keys(dest, keys, "not deferrable")


def _move_sequences(dest: psycopg.Connection) -> None:
    """Move every identity sequence past the largest id now in its table."""
    for seq, table_name, col in _sequences(dest):
        setval = sql.SQL("select setval({}, coalesce((select max({}) from {}), 0) + 1, false)")
        dest.execute(
            setval.format(sql.Literal(seq), sql.Identifier(col), sql.Identifier(table_name))
        )


def replace_rows(
    dest: psycopg.Connection,
    names: Mapping[str, Columns],
    fill: Fill,
    on_table: OnTable | None = None,
    *,
    copy_format: str = "binary",
) -> dict[str, int]:
    """Truncate every table of `names` in `dest` and load each again through `fill`, in one
    transaction (all or nothing). Returns the rows loaded per table.

    `dest` must be in autocommit mode; `names` must match its schema (`schema_diff`).
    """
    copied: dict[str, int] = {}
    with _deferred_keys(dest):
        dest.execute(
            sql.SQL("truncate {}").format(sql.SQL(", ").join(map(sql.Identifier, sorted(names))))
        )
        in_sql = sql.SQL("copy {} ({}) from stdin (format {})")
        for index, name in enumerate(sorted(names)):
            if on_table is not None:
                on_table(name, index, len(names))
            cols = sql.SQL(", ").join(sql.Identifier(col) for col, _ in names[name])
            with dest.cursor() as write:
                with write.copy(
                    in_sql.format(sql.Identifier(name), cols, sql.SQL(copy_format))
                ) as into:
                    fill(name, names[name], into)
                copied[name] = write.rowcount  # set once the copy is finished, until close
        _move_sequences(dest)
    return copied


def _identity_columns(conn: psycopg.Connection) -> set[tuple[str, str]]:
    """(table, column) of every identity column: the destination numbers its own."""
    rows = conn.execute(
        """
        select c.relname, a.attname
        from pg_attribute a join pg_class c on c.oid = a.attrelid
        where c.relnamespace = 'public'::regnamespace and a.attidentity <> ''
        """
    ).fetchall()
    return {(table, col) for table, col in rows}


def add_missing_rows(
    dest: psycopg.Connection,
    names: Mapping[str, Columns],
    fill: Fill,
    on_table: OnTable | None = None,
) -> dict[str, int]:
    """Add the rows of each table of `names` that `dest` does not have yet, in one
    transaction (all or nothing); rows already there are left untouched. Returns the rows
    added per table.

    Each table's rows land in a temporary table first and are inserted from there with
    `on conflict do nothing`, so a row matching an existing primary or unique key is
    skipped. Identity columns (numbered per database) are left to `dest` to number, the
    table's unique key then telling whether the row is already there.

    Raises `ValueError` when a skipped row is still referenced by an added one: the same
    thing (say, a document) was created separately on both sides under different ids.
    """
    names = {n: columns for n, columns in names.items() if not n.startswith(OWN_COPY_PREFIX)}
    added: dict[str, int] = {}
    identity = _identity_columns(dest)
    try:
        with _deferred_keys(dest):
            for index, name in enumerate(sorted(names)):
                if on_table is not None:
                    on_table(name, index, len(names))
                staged = sql.Identifier(f"_incoming_{name}")
                table = sql.Identifier(name)
                dest.execute(
                    sql.SQL("create temp table {} (like {}) on commit drop").format(staged, table)
                )
                every = sql.SQL(", ").join(sql.Identifier(col) for col, _ in names[name])
                with (
                    dest.cursor() as write,
                    write.copy(
                        sql.SQL("copy {} ({}) from stdin (format binary)").format(staged, every)
                    ) as into,
                ):
                    fill(name, names[name], into)
                kept = sql.SQL(", ").join(
                    sql.Identifier(col) for col, _ in names[name] if (name, col) not in identity
                )
                inserted = dest.execute(
                    sql.SQL("insert into {} ({}) select {} from {} on conflict do nothing").format(
                        table, kept, kept, staged
                    )
                )
                added[name] = inserted.rowcount
            _move_sequences(dest)
    except psycopg.errors.ForeignKeyViolation as exc:
        raise ValueError(
            "Some rows could not be added: they point at a row that exists on both sides "
            f"under different ids, so nothing was written ({exc.diag.message_primary})."
        ) from exc
    return added


def copy_out(conn: psycopg.Connection, name: str, columns: Columns, copy_format: str) -> str:
    """`COPY ... TO STDOUT` for one table's stored columns (run it in a transaction)."""
    cols = sql.SQL(", ").join(sql.Identifier(col) for col, _ in columns)
    query = sql.SQL("copy (select {} from {}) to stdout (format {})").format(
        cols, sql.Identifier(name), sql.SQL(copy_format)
    )
    return query.as_string(conn)


@contextmanager
def _snapshot(source: psycopg.Connection) -> Iterator[None]:
    """One read-only repeatable-read transaction on `source`. It ends after the destination
    commits, and a read-only commit has nothing left to fail on."""
    with source.transaction():
        source.execute("set transaction isolation level repeatable read, read only")
        source.execute("set local statement_timeout = 0")
        source.execute("set local idle_in_transaction_session_timeout = 0")
        yield


def _same_schema(source: psycopg.Connection, dest: psycopg.Connection) -> dict[str, Columns]:
    names = tables(source)
    problems = schema_diff(names, tables(dest))
    if problems:
        raise ValueError("The two databases have different schemas: " + "; ".join(problems))
    return names


def _reader(source: psycopg.Connection) -> Fill:
    def fill(name: str, columns: Columns, into: psycopg.Copy) -> None:
        with source.cursor() as read, read.copy(copy_out(source, name, columns, "binary")) as out:
            for chunk in out:
                into.write(chunk)

    return fill


def copy_all(
    source: psycopg.Connection,
    dest: psycopg.Connection,
    on_table: OnTable | None = None,
) -> dict[str, int]:
    """Replace every row of `dest` with `source`'s. Returns the rows copied per table.

    Both connections must be in autocommit mode (each runs its own transaction here).
    Raises `ValueError` when the schemas differ, before anything is written.
    """
    names = _same_schema(source, dest)
    with _snapshot(source):
        return replace_rows(dest, names, _reader(source), on_table)


def append_missing(
    source: psycopg.Connection,
    dest: psycopg.Connection,
    on_table: OnTable | None = None,
) -> dict[str, int]:
    """Add `source`'s rows that `dest` lacks, leaving `dest`'s own rows as they are.
    Returns the rows added per table (see `add_missing_rows`).

    Both connections must be in autocommit mode. Raises `ValueError` when the schemas
    differ, before anything is written.
    """
    names = _same_schema(source, dest)
    with _snapshot(source):
        return add_missing_rows(dest, names, _reader(source), on_table)


# -- backups ------------------------------------------------------------------------------


def can_back_up() -> bool:
    return shutil.which("pg_dump") is not None


def back_up(url: str, path: Path, *, timeout: float = 1800) -> Path:
    """Dump `url`'s library data to `path` (`pg_restore --data-only` reads it back).

    The password goes through the environment, not the command line, so it never shows in
    a process list. Raises `RuntimeError` with pg_dump's own words when it fails.
    """
    params = conninfo_to_dict(libpq_url(url))
    password = params.pop("password", None)
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "pg_dump", "--data-only", "--schema=public", "--format=custom",
        *(f"--exclude-table=public.{name}" for name in sorted(EXCLUDED)),
        f"--file={path}", f"--dbname={make_conninfo('', **params)}",
    ]  # fmt: skip
    env = {**os.environ, **({"PGPASSWORD": str(password)} if password else {})}
    done = subprocess.run(  # noqa: S603  (argv is built here; the URL comes from settings)
        command, env=env, capture_output=True, text=True, timeout=timeout
    )
    if done.returncode != 0:
        path.unlink(missing_ok=True)
        raise RuntimeError((done.stderr or "pg_dump failed").strip().splitlines()[-1])
    return path
