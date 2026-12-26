"""When the daily run is due. Pure: the clock and the last run's date are given."""

from datetime import date, datetime, time, timedelta

from app.discovery.domain.interests import Interests


def is_due(interests: Interests, last_run: date | None, now: datetime) -> bool:
    """Once a day, at `run_at` or as soon after it as the app is up. Any run of the day
    counts, a run by hand and a failed one too: a failure waits for you, not for a loop."""
    if not interests.enabled or (last_run is not None and last_run >= now.date()):
        return False
    return now.time() >= time.fromisoformat(interests.run_at)


def next_run_at(interests: Interests, last_run: date | None, now: datetime) -> datetime | None:
    """The next daily run, `now` when it is due, None when the daily run is off.
    `now` is local and aware."""
    if not interests.enabled:
        return None
    if is_due(interests, last_run, now):
        return now
    at = time.fromisoformat(interests.run_at)
    ran_today = last_run is not None and last_run >= now.date()
    day = (last_run if last_run is not None and ran_today else now.date()) + timedelta(
        days=1 if ran_today else 0
    )
    return datetime.combine(day, at).astimezone()
