"""JST occurrence calculation and reservation polling for the GUI."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta, timezone

from screenshot_crawler.management.schedule_store import (
    Schedule,
    ScheduleConfig,
    ScheduleContext,
    ScheduleStore,
    utc_stamp,
)

JST = timezone(timedelta(hours=9), "JST")


def display_jst(value: datetime | str | None) -> str:
    if value is None:
        return "—"
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return value.astimezone(JST).strftime("%Y-%m-%d %H:%M JST")


def _slot(config: ScheduleConfig, day: date) -> datetime:
    return datetime.combine(day, time.fromisoformat(config.time), JST).astimezone(UTC)


def next_due(config: ScheduleConfig, after: datetime) -> datetime | None:
    if not config.enabled:
        return None
    utc_stamp(after)
    day = after.astimezone(JST).date()
    for offset in range(8):
        candidate_day = day + timedelta(days=offset)
        if candidate_day.weekday() in config.weekdays:
            candidate = _slot(config, candidate_day)
            if candidate > after:
                return candidate
    return None


def due_between(config: ScheduleConfig, previous: datetime, now: datetime) -> datetime | None:
    """Return the occurrence in (previous, now], on today's JST date only."""
    utc_stamp(previous)
    utc_stamp(now)
    day = now.astimezone(JST).date()
    if not config.enabled or day.weekday() not in config.weekdays:
        return None
    due = _slot(config, day)
    return due if previous < due <= now else None


class Scheduler:
    def __init__(
        self, store: ScheduleStore, *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        session_id: str | None = None,
    ) -> None:
        self.store = store
        self.clock = clock
        self.session_id = session_id or str(uuid.uuid4())
        self._previous = self.clock()

    def reset_cursor(self) -> None:
        self._previous = self.clock()

    def tick(self, context: ScheduleContext | None) -> tuple[str, ...]:
        if context is None:
            return ()
        now = self.clock()
        previous = self._previous
        if now <= previous:
            # Revisit the interval after a backward clock jump. Durable slot
            # identity suppresses repeats but allows newly configured slots.
            self._previous = now
            return ()
        reservations = []
        with self.store.transaction() as connection:
            settings = self.store._settings(connection)
            if self.store.context(settings) != context:
                return ()
            if settings["enabled"]:
                activated = datetime.fromisoformat(settings["enabled_at"])
                due: list[tuple[datetime, int, Schedule]] = []
                for schedule in self.store._list(connection):
                    slot = due_between(schedule.config, max(previous, activated, schedule.updated_at), now)
                    if slot is not None:
                        due.append((slot, schedule.sort_order, schedule))
                for slot, _, schedule in sorted(due, key=lambda item: item[:2]):
                    run_id = self.store._reserve(
                        connection, schedule, self.session_id, now,
                        due=slot, skip=settings["paused_reason"],
                    )
                    if run_id is not None:
                        reservations.append(run_id)
        self._previous = now
        return tuple(reservations)
