"""Validated calendar schedules. All comparisons and occurrence IDs use UTC."""

from datetime import datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, model_validator


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["once", "weekly"]
    timezone: str
    at: datetime | None = None
    weekdays: list[int] = Field(default_factory=list, description="Monday=0 through Sunday=6")
    hour: int = Field(default=8, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)

    @model_validator(mode="after")
    def validate_schedule(self):
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Use an IANA timezone such as America/Los_Angeles") from exc
        if self.kind == "once":
            if self.at is None or self.at.tzinfo is None:
                raise ValueError("A one-time schedule requires an absolute timestamp with offset")
            if self.weekdays:
                raise ValueError("One-time schedules do not have weekdays")
        elif self.at is not None or not self.weekdays or any(type(d) is not int or d not in range(7) for d in self.weekdays):
            raise ValueError("Weekly schedules require weekdays 0–6 and no absolute timestamp")
        self.weekdays = sorted(set(self.weekdays))
        return self


class RoutineInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    instruction: str = Field(min_length=1, max_length=8000)
    schedule: Schedule
    sources: list[Literal["gmail", "calendar"]] = Field(description="Sources to refresh before every run; use an empty list for conversation/memory-only work", max_length=2)
    enabled: bool = True


def local_occurrence(day, schedule: Schedule) -> datetime:
    """First fold on repeated hours; first valid minute after a DST gap."""
    zone = ZoneInfo(schedule.timezone)
    naive = datetime(day.year, day.month, day.day, schedule.hour, schedule.minute)
    # Also accommodates zones with whole-day historical jumps.
    for offset in range(24 * 60 + 1):
        candidate = (naive + timedelta(minutes=offset)).replace(tzinfo=zone, fold=0)
        utc = candidate.astimezone(timezone.utc)
        if utc.astimezone(zone).replace(tzinfo=None) == candidate.replace(tzinfo=None):
            return utc
    raise ValueError("Could not resolve local schedule time")


def occurrence(schedule: Schedule, anchor: datetime, *, next_: bool) -> datetime | None:
    if schedule.kind == "once":
        value = schedule.at.astimezone(timezone.utc)
        return value if (value > anchor if next_ else value <= anchor) else None
    day = anchor.astimezone(ZoneInfo(schedule.timezone)).date()
    for offset in range(9):
        date = day + timedelta(days=offset if next_ else -offset)
        if date.weekday() not in schedule.weekdays:
            continue
        value = local_occurrence(date, schedule)
        if value > anchor if next_ else value <= anchor:
            return value
    return None
