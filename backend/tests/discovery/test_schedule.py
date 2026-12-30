"""The daily run: once a day, late rather than never, and quiet when it cannot run."""

import logging
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy.exc import OperationalError

from app.discovery.application.profile import save_interests, update_interests
from app.discovery.application.runs import latest_run
from app.discovery.domain.interests import DEFAULT_INTERESTS
from app.discovery.domain.schedule import is_due, next_run_at
from app.discovery.domain.vocabulary import DiscoveryTrigger
from app.jobs import discovery_schedule

TODAY = date(2026, 12, 23)
AT_SEVEN = DEFAULT_INTERESTS.model_copy(update={"run_at": "07:00"})
OFF = AT_SEVEN.model_copy(update={"enabled": False})


def at(hour: int, minute: int = 0, day: date = TODAY) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute).astimezone()


@pytest.mark.parametrize(
    ("interests", "last_run", "now", "due"),
    [
        (AT_SEVEN, None, at(6, 59), False),
        (AT_SEVEN, None, at(7), True),
        (AT_SEVEN, TODAY - timedelta(days=3), at(22), True),  # asleep at 07:00
        (AT_SEVEN, TODAY, at(22), False),
        (OFF, None, at(22), False),
    ],
)
def test_due_once_a_day_from_the_run_time(interests, last_run, now, due):
    assert is_due(interests, last_run, now) is due


def test_the_next_run_is_today_until_it_ran_then_tomorrow():
    assert next_run_at(AT_SEVEN, None, at(5)) == at(7)
    assert next_run_at(AT_SEVEN, None, at(9)) == at(9)
    assert next_run_at(AT_SEVEN, TODAY, at(9)) == at(7, day=TODAY + timedelta(days=1))
    assert next_run_at(AT_SEVEN, TODAY, at(5)) == at(7, day=TODAY + timedelta(days=1))
    assert next_run_at(OFF, None, at(5)) is None


def test_a_tick_starts_one_scheduled_run(session):
    save_interests(session, AT_SEVEN)
    assert not discovery_schedule.tick(session, at(6))
    assert discovery_schedule.tick(session, at(8))
    assert not discovery_schedule.tick(session, at(8, 1))
    run = latest_run(session)
    assert (run.run_date, run.sequence, run.trigger) == (TODAY, 0, DiscoveryTrigger.SCHEDULE)


def test_switching_the_daily_run_off_stops_it(session):
    update_interests(session, {"enabled": False})
    assert not discovery_schedule.tick(session, at(8))


def test_a_database_without_the_tables_is_logged_once_and_never_raised(monkeypatch, caplog):
    def missing(*_):
        raise OperationalError("select", {}, Exception("relation does not exist"))

    monkeypatch.setattr(discovery_schedule, "tick", missing)
    schedule = discovery_schedule.DiscoverySchedule()
    with caplog.at_level(logging.WARNING):
        schedule.check()
        schedule.check()
    assert len(caplog.records) == 1
