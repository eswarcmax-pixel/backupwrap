"""Reporting periods and schedule times in a person's own time zone."""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


def zone(name):
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        raise ValueError(f"Unknown time zone: {name}") from None


def midnight(day, tz):
    return datetime.combine(day, time(), tz).astimezone(timezone.utc)


def bounds(first, last, tz_name):
    """UTC start (inclusive) and end (exclusive) of the local days first..last."""
    tz = zone(tz_name)
    return midnight(first, tz), midnight(last + timedelta(days=1), tz)


def previous(frequency, today):
    """The last complete day, week (Monday to Sunday) or month before `today`. A number means that many days."""
    if isinstance(frequency, int):
        return today - timedelta(days=frequency), today - timedelta(days=1)
    if frequency == "daily":
        return today - timedelta(days=1), today - timedelta(days=1)
    if frequency == "weekly":
        end = today - timedelta(days=today.weekday() + 1)
        return end - timedelta(days=6), end
    end = today.replace(day=1) - timedelta(days=1)
    return end.replace(day=1), end


def next_run(after, frequency, hour, day, tz_name):
    """The first scheduled moment after `after`. day: weekday 0-6 (weekly) or day of month 1-28 (monthly).

    custom: every `day` days, counted from `after`."""
    tz = zone(tz_name)
    current = after.astimezone(tz).date()
    if frequency == "custom":
        return datetime.combine(current + timedelta(days=max(1, day)), time(hour), tz).astimezone(timezone.utc)
    for offset in range(0, 63):
        candidate = current + timedelta(days=offset)
        if frequency == "weekly" and candidate.weekday() != day:
            continue
        if frequency == "monthly" and candidate.day != max(1, min(day, 28)):
            continue
        moment = datetime.combine(candidate, time(hour), tz).astimezone(timezone.utc)
        if moment > after:
            return moment
    raise ValueError("No next run for that schedule.")


def today_in(tz_name, now) -> date:
    return now.astimezone(zone(tz_name)).date()
