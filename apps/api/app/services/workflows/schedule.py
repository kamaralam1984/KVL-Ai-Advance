"""Schedules (spec §5.2): stored as a definition + IANA time zone; run times are
computed in that zone (DST-aware) and persisted in UTC. No timezone-free timestamps."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def validate(s: dict[str, Any]) -> list[str]:
    errs = []
    try:
        ZoneInfo(str(s.get("timezone") or ""))
    except (ZoneInfoNotFoundError, ValueError):
        errs.append("Choose a valid time zone.")
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(s.get("time") or "")):
        errs.append("Time must be HH:MM.")
    kind = s.get("kind")
    if kind not in ("once", "daily", "weekly", "monthly"):
        errs.append("Choose once, daily, weekly or monthly.")
    if kind == "once":
        try:
            date.fromisoformat(str(s.get("date")))
        except ValueError:
            errs.append("Choose a date.")
    if kind == "weekly" and not [d for d in s.get("weekdays") or [] if d in DAYS]:
        errs.append("Choose at least one weekday.")
    if kind == "monthly" and not (isinstance(s.get("day"), int) and 1 <= s["day"] <= 28):
        errs.append("Day of month must be 1-28.")
    return errs


def _local(d: date, t: time, tz: ZoneInfo) -> datetime:
    # fold=0: in a DST "fall back" hour the first occurrence is used; a skipped "spring
    # forward" time is normalised forward by the round-trip through UTC.
    return datetime.combine(d, t, tzinfo=tz).astimezone(UTC).astimezone(tz)


def next_run(s: dict[str, Any], after: datetime) -> datetime | None:
    if validate(s):
        return None
    tz = ZoneInfo(s["timezone"])
    hh, mm = (int(x) for x in s["time"].split(":"))
    t = time(hh, mm)
    start = after.astimezone(tz).date()
    if s["kind"] == "once":
        at = _local(date.fromisoformat(s["date"]), t, tz)
        return at.astimezone(UTC) if at > after else None
    for i in range(0, 400):
        d = start + timedelta(days=i)
        if s["kind"] == "weekly" and DAYS[d.weekday()] not in s["weekdays"]:
            continue
        if s["kind"] == "monthly" and d.day != s["day"]:
            continue
        at = _local(d, t, tz)
        if at > after:
            return at.astimezone(UTC)
    return None


def preview(s: dict[str, Any], after: datetime, n: int = 5) -> list[datetime]:
    out: list[datetime] = []
    cur = after
    while len(out) < n:
        nxt = next_run(s, cur)
        if nxt is None:
            break
        out.append(nxt)
        cur = nxt
    return out
