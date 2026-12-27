"""Settings and reservations for the GUI's existing job queue."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from screenshot_crawler.management.jobs import JobStore

SCHEDULE_ACTIONS = ("batch_run", "grant_only", "discover_incremental", "discover_full")
_TIME = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_ID = re.compile(r"[a-z][a-z0-9_-]*")


def utc_stamp(value: datetime) -> str:
    if value.utcoffset() is None:
        raise ValueError("schedule clock must include a timezone")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


@dataclass(frozen=True, slots=True)
class ScheduleContext:
    catalog_path: str
    watchlist_path: str
    runtime_path: str
    env_file: str
    output_root: str
    library_dir: str
    metrics_root: str

    def __post_init__(self) -> None:
        for name in self.__dataclass_fields__:
            path = getattr(self, name)
            if not isinstance(path, str) or not path.strip():
                raise ValueError(f"{name}: a file or directory path is required")
            object.__setattr__(self, name, os.path.normcase(str(Path(path).resolve())))


@dataclass(frozen=True, slots=True)
class ScheduleConfig:
    name: str
    time: str
    weekdays: tuple[int, ...]
    action: str
    enabled: bool = False
    all_sites: bool = False
    sites: tuple[str, ...] = ()
    resources_by_site: tuple[tuple[str, str], ...] = ()
    default_resource: str | None = None
    limit: int | None = None
    allow_resource_consumption: bool = False
    allow_full_discovery: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("schedule name is required")
        if not isinstance(self.time, str) or not _TIME.fullmatch(self.time):
            raise ValueError("time must be HH:mm (JST)")
        if (not isinstance(self.weekdays, (tuple, list)) or not self.weekdays
                or any(type(day) is not int or not 0 <= day <= 6 for day in self.weekdays)
                or len(set(self.weekdays)) != len(self.weekdays)):
            raise ValueError("select at least one valid weekday")
        if self.action not in SCHEDULE_ACTIONS:
            raise ValueError("unsupported schedule action")
        if any(type(flag) is not bool for flag in (
            self.enabled, self.all_sites, self.allow_resource_consumption, self.allow_full_discovery
        )):
            raise ValueError("schedule flags must be boolean")
        if (not isinstance(self.sites, (tuple, list))
                or any(not isinstance(site, str) or not _ID.fullmatch(site) for site in self.sites)
                or len(set(self.sites)) != len(self.sites)
                or self.all_sites == bool(self.sites)):
            raise ValueError("select explicit sites or all sites")
        if self.limit is not None and (
            type(self.limit) is not int or not 1 <= self.limit <= 2_147_483_647
            or self.action.startswith("discover_")
        ):
            raise ValueError("invalid per-site limit")
        resources = self.resources_by_site
        if not isinstance(resources, (tuple, list)) or any(
            not isinstance(pair, (tuple, list)) or len(pair) != 2
            or any(not isinstance(value, str) or not _ID.fullmatch(value) for value in pair)
            for pair in resources
        ):
            raise ValueError("invalid resource selection")
        resource_sites = {site for site, _ in resources}
        if len(resource_sites) != len(resources):
            raise ValueError("duplicate site resource")
        if self.action == "grant_only":
            if self.all_sites:
                if self.default_resource != "all":
                    raise ValueError("all-sites Grant-only requires explicitly selecting all resources")
            elif self.default_resource is not None or resource_sites != set(self.sites):
                raise ValueError("select a Grant-only resource for each site")
        elif resources or self.default_resource is not None:
            raise ValueError("resources are only valid for Grant-only")
        if self.action in ("batch_run", "grant_only") and not self.allow_resource_consumption:
            raise ValueError("explicit approval of possible resource consumption is required")
        object.__setattr__(self, "name", self.name.strip())
        object.__setattr__(self, "weekdays", tuple(sorted(self.weekdays)))
        object.__setattr__(self, "sites", tuple(sorted(self.sites)))
        object.__setattr__(self, "resources_by_site", tuple(sorted(map(tuple, resources))))

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def from_json(cls, value: str) -> ScheduleConfig:
        data = json.loads(value)
        # Old presets remain readable, but Full cannot dispatch until approved.
        if isinstance(data, dict):
            data.setdefault("allow_full_discovery", False)
        if not isinstance(data, dict) or data.keys() != cls.__dataclass_fields__.keys():
            raise ValueError("invalid schedule configuration")
        return cls(**data)


@dataclass(frozen=True, slots=True)
class Schedule:
    schedule_id: str
    config: ScheduleConfig
    sort_order: int
    revision: int
    updated_at: datetime
    deleted_at: str | None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Schedule:
        return cls(
            row["schedule_id"], ScheduleConfig.from_json(row["config_json"]), row["sort_order"],
            row["revision"], datetime.fromisoformat(row["updated_at"]), row["deleted_at"],
        )


class ScheduleStore:
    def __init__(self, jobs: JobStore) -> None:
        self.jobs = jobs

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with closing(self.jobs._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            yield connection

    @staticmethod
    def _settings(connection: sqlite3.Connection) -> sqlite3.Row:
        row = connection.execute("SELECT * FROM scheduler_settings WHERE singleton=1").fetchone()
        if row is None:
            raise RuntimeError("scheduler settings are missing")
        return row

    def settings(self) -> sqlite3.Row:
        with closing(self.jobs._connect()) as connection:
            return self._settings(connection)

    @staticmethod
    def context(settings: sqlite3.Row) -> ScheduleContext | None:
        value = settings["context_json"]
        return ScheduleContext(**json.loads(value)) if value is not None else None

    def bind(self, context: ScheduleContext, now: datetime, *, replace_existing: bool = False) -> None:
        with self.transaction() as connection:
            old = self.context(self._settings(connection))
            if old == context:
                return
            if old is not None and not replace_existing:
                raise ValueError("schedule settings belong to a different execution environment")
            if old is not None:
                self._cancel_pending(connection, reason="execution environment changed", scheduled_only=False)
            connection.execute(
                """UPDATE scheduler_settings SET context_json=?, enabled=0, enabled_at=NULL, updated_at=?
                WHERE singleton=1""", (json.dumps(asdict(context), sort_keys=True), utc_stamp(now)),
            )

    def set_enabled(self, enabled: bool, context: ScheduleContext, now: datetime) -> None:
        with self.transaction() as connection:
            settings = self._settings(connection)
            if self.context(settings) != context:
                raise ValueError("schedule settings do not match the loaded execution environment")
            if bool(settings["enabled"]) == enabled:
                return
            stamp = utc_stamp(now)
            connection.execute(
                "UPDATE scheduler_settings SET enabled=?, enabled_at=?, updated_at=? WHERE singleton=1",
                (int(enabled), stamp if enabled else None, stamp),
            )
            if not enabled:
                self._cancel_pending(connection, reason="scheduler disabled")

    @staticmethod
    def _list(connection: sqlite3.Connection, include_deleted: bool = False) -> tuple[Schedule, ...]:
        where = "" if include_deleted else "WHERE deleted_at IS NULL"
        return tuple(Schedule.from_row(row) for row in connection.execute(
            f"SELECT * FROM schedules {where} ORDER BY sort_order, schedule_id"
        ))

    def schedules(self, *, include_deleted: bool = False) -> tuple[Schedule, ...]:
        with closing(self.jobs._connect()) as connection:
            return self._list(connection, include_deleted)

    @staticmethod
    def _get(connection: sqlite3.Connection, schedule_id: str) -> Schedule:
        row = connection.execute(
            "SELECT * FROM schedules WHERE schedule_id=? AND deleted_at IS NULL", (schedule_id,)
        ).fetchone()
        if row is None:
            raise KeyError(schedule_id)
        return Schedule.from_row(row)

    @staticmethod
    def _insert(connection: sqlite3.Connection, config: ScheduleConfig, now: datetime) -> str:
        schedule_id = str(uuid.uuid4())
        stamp = utc_stamp(now)
        connection.execute(
            """INSERT INTO schedules(schedule_id, config_json, sort_order, revision, created_at, updated_at)
            VALUES (?, ?, (SELECT COALESCE(MAX(sort_order), 0)+1 FROM schedules), 1, ?, ?)""",
            (schedule_id, config.to_json(), stamp, stamp),
        )
        return schedule_id

    def save(
        self, config: ScheduleConfig, now: datetime, *,
        schedule_id: str | None = None, expected_revision: int | None = None,
    ) -> str:
        with self.transaction() as connection:
            if schedule_id is None:
                return self._insert(connection, config, now)
            old = self._get(connection, schedule_id)
            if old.revision != expected_revision:
                raise ValueError("schedule changed since it was opened")
            if old.config == config:
                return schedule_id
            connection.execute(
                "UPDATE schedules SET config_json=?, revision=revision+1, updated_at=? WHERE schedule_id=?",
                (config.to_json(), utc_stamp(now), schedule_id),
            )
            self._cancel_pending(connection, schedule_id=schedule_id, reason="schedule edited")
            return schedule_id

    def duplicate(self, schedule_id: str, name: str, now: datetime) -> str:
        with self.transaction() as connection:
            old = self._get(connection, schedule_id)
            return self._insert(connection, replace(old.config, name=name, enabled=False), now)

    def set_schedule_enabled(
        self, schedule_id: str, enabled: bool, revision: int, now: datetime,
    ) -> None:
        with closing(self.jobs._connect()) as connection:
            current = self._get(connection, schedule_id)
        self.save(replace(current.config, enabled=enabled), now,
                  schedule_id=schedule_id, expected_revision=revision)

    def delete(self, schedule_id: str, now: datetime) -> None:
        with self.transaction() as connection:
            self._get(connection, schedule_id)
            connection.execute(
                "UPDATE schedules SET deleted_at=? WHERE schedule_id=?", (utc_stamp(now), schedule_id),
            )
            self._cancel_pending(connection, schedule_id=schedule_id, reason="schedule deleted")

    def move(self, schedule_id: str, offset: int) -> None:
        if offset not in (-1, 1):
            raise ValueError("move offset must be -1 or 1")
        with self.transaction() as connection:
            schedules = self._list(connection)
            index = next((i for i, item in enumerate(schedules) if item.schedule_id == schedule_id), -1)
            if index == -1:
                raise KeyError(schedule_id)
            neighbor_index = index + offset
            if 0 <= neighbor_index < len(schedules):
                item, neighbor = schedules[index], schedules[neighbor_index]
                connection.executemany("UPDATE schedules SET sort_order=? WHERE schedule_id=?", (
                    (neighbor.sort_order, item.schedule_id), (item.sort_order, neighbor.schedule_id),
                ))

    @staticmethod
    def _cancel_pending(
        connection: sqlite3.Connection, *, reason: str, schedule_id: str | None = None,
        scheduled_only: bool = True, run_id: str | None = None, session_id: str | None = None,
    ) -> int:
        terms = [
            "(state IN ('waiting', 'held', 'admitted'))",
            """(job_id IS NULL OR EXISTS (
                SELECT 1 FROM jobs WHERE jobs.job_id=schedule_runs.job_id AND state='queued'
                AND worker_pid IS NULL AND worker_start_token IS NULL AND started_at IS NULL))""",
        ]
        values = []
        for column, value in (("schedule_id", schedule_id), ("run_id", run_id), ("session_id", session_id)):
            if value is not None:
                terms.append(f"{column}=?")
                values.append(value)
        if scheduled_only:
            terms.append("trigger_type='scheduled'")
        affected = connection.execute(
            f"SELECT run_id, job_id FROM schedule_runs WHERE {' AND '.join(terms)}", values,
        ).fetchall()
        connection.executemany(
            "UPDATE schedule_runs SET state='cancelled', reason=? WHERE run_id=?",
            [(reason, row["run_id"]) for row in affected],
        )
        ended_at = utc_stamp(datetime.now(UTC))
        jobs = [(ended_at, row["job_id"]) for row in affected if row["job_id"] is not None]
        connection.executemany(
            "UPDATE jobs SET state='cancelled', cancel_requested=1, ended_at=? WHERE job_id=?", jobs,
        )
        connection.executemany(
            "UPDATE job_tasks SET state='cancelled', ended_at=? WHERE job_id=? AND state='not_started'", jobs,
        )
        return len(affected)

    def cancel(self, run_id: str, reason: str = "cancelled by operator") -> bool:
        with self.transaction() as connection:
            return bool(self._cancel_pending(connection, reason=reason, run_id=run_id, scheduled_only=False))

    def hold_previous_sessions(self, session_id: str) -> None:
        """Called by the lease owner before dispatching any work."""
        with self.transaction() as connection:
            connection.execute(
                """UPDATE schedule_runs SET state='held', reason='previous session; confirmation required'
                WHERE session_id<>? AND (state='waiting' OR (state='admitted' AND EXISTS (
                    SELECT 1 FROM jobs WHERE jobs.job_id=schedule_runs.job_id AND state='queued'
                    AND worker_pid IS NULL AND worker_start_token IS NULL AND started_at IS NULL
                )))""", (session_id,),
            )

    def cancel_session_scheduled(self, session_id: str) -> None:
        with self.transaction() as connection:
            self._cancel_pending(connection, reason="GUI closed", session_id=session_id)

    def pending(self, session_id: str | None = None) -> tuple[sqlite3.Row, ...]:
        session = "AND r.session_id=? AND r.state<>'held'" if session_id is not None else ""
        values = (session_id,) if session_id is not None else ()
        with closing(self.jobs._connect()) as connection:
            return tuple(connection.execute(
                f"""SELECT r.*, j.state AS job_state FROM schedule_runs AS r LEFT JOIN jobs AS j USING(job_id)
                WHERE (r.state IN ('waiting', 'held') AND r.job_id IS NULL
                    OR r.state IN ('admitted', 'held') AND j.state='queued') {session}
                ORDER BY r.requested_at, r.enqueue_order""", values,
            ))

    def skip(self, run_id: str, reason: str) -> bool:
        with self.transaction() as connection:
            return bool(connection.execute(
                "UPDATE schedule_runs SET state='skipped', reason=? WHERE run_id=? AND state='waiting'",
                (reason, run_id),
            ).rowcount)

    def set_dispatch_job(self, job_id: str | None) -> None:
        with self.transaction() as connection:
            if job_id is not None and self._settings(connection)["dispatch_job_id"] is not None:
                raise RuntimeError("a previously dispatched job is still unresolved")
            connection.execute("UPDATE scheduler_settings SET dispatch_job_id=? WHERE singleton=1", (job_id,))

    def pause(self, reason: str, now: datetime) -> None:
        with self.transaction() as connection:
            connection.execute(
                """UPDATE scheduler_settings SET paused_reason=?, updated_at=?
                WHERE singleton=1 AND paused_reason IS NULL""", (reason, utc_stamp(now)),
            )

    def clear_pause(self, now: datetime, *, cancel_pending: bool = False) -> None:
        stamp = utc_stamp(now)
        with self.transaction() as connection:
            if self._settings(connection)["dispatch_job_id"] is not None:
                raise RuntimeError("a previously dispatched job is still unresolved")
            if cancel_pending:
                self._cancel_pending(connection, reason="cancelled on scheduler resume", scheduled_only=False)
            connection.execute(
                """UPDATE scheduler_settings SET paused_reason=NULL, updated_at=?,
                    enabled_at=CASE WHEN enabled THEN ? ELSE NULL END WHERE singleton=1""", (stamp, stamp),
            )

    @staticmethod
    def _reserve(
        connection: sqlite3.Connection, schedule: Schedule, session_id: str,
        now: datetime, *, due: datetime | None = None, skip: str | None = None,
    ) -> str | None:
        if due is not None and skip is None:
            pending = connection.execute(
                """SELECT 1 FROM schedule_runs AS r LEFT JOIN jobs AS j USING(job_id)
                WHERE r.schedule_id=? AND r.trigger_type='scheduled'
                AND (r.state='waiting' OR (r.state='admitted' AND j.state='queued')) LIMIT 1""",
                (schedule.schedule_id,),
            ).fetchone()
            if pending is not None:
                skip = "previous scheduled reservation is waiting"
        run_id = str(uuid.uuid4())
        inserted = connection.execute(
            """INSERT INTO schedule_runs(run_id, schedule_id, trigger_type, scheduled_at, requested_at,
                session_id, config_json, revision, sort_order, state, reason)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(schedule_id, scheduled_at) WHERE trigger_type='scheduled' DO NOTHING""",
            (run_id, schedule.schedule_id, "scheduled" if due is not None else "manual",
             utc_stamp(due) if due is not None else None, utc_stamp(now), session_id,
             schedule.config.to_json(), schedule.revision, schedule.sort_order,
             "skipped" if skip else "waiting", skip),
        ).rowcount
        return run_id if inserted else None

    def reserve_manual(
        self, schedule_id: str, revision: int, session_id: str, context: ScheduleContext, now: datetime,
    ) -> str:
        with self.transaction() as connection:
            if self.context(self._settings(connection)) != context:
                raise ValueError("schedule settings do not match the loaded execution environment")
            schedule = self._get(connection, schedule_id)
            if schedule.revision != revision:
                raise ValueError("schedule changed since confirmation")
            run_id = self._reserve(connection, schedule, session_id, now)
            assert run_id is not None
            return run_id

    def runs(
        self, *, schedule_id: str | None = None, limit: int = 200, offset: int = 0,
    ) -> tuple[sqlite3.Row, ...]:
        where = "WHERE r.schedule_id=?" if schedule_id is not None else ""
        values = (schedule_id, limit, offset) if schedule_id is not None else (limit, offset)
        with closing(self.jobs._connect()) as connection:
            return tuple(connection.execute(
                f"""SELECT r.*, j.state AS job_state, j.started_at, j.ended_at, j.summary_json
                FROM schedule_runs AS r LEFT JOIN jobs AS j USING(job_id) {where}
                ORDER BY enqueue_order DESC LIMIT ? OFFSET ?""", values,
            ))

    def run_for_job(self, job_id: str) -> sqlite3.Row | None:
        return self.jobs.schedule_origin(job_id)

    def latest_runs(self) -> dict[str, sqlite3.Row]:
        with closing(self.jobs._connect()) as connection:
            return {
                row["schedule_id"]: row for row in connection.execute(
                    """SELECT r.*, j.state AS job_state, j.started_at, j.ended_at
                    FROM schedules AS s JOIN schedule_runs AS r ON r.enqueue_order=(
                        SELECT MAX(h.enqueue_order) FROM schedule_runs AS h
                        LEFT JOIN jobs AS linked USING(job_id) WHERE h.schedule_id=s.schedule_id
                        AND (h.state IN ('skipped','cancelled') OR linked.state<>'queued')
                    ) LEFT JOIN jobs AS j USING(job_id)
                    WHERE s.deleted_at IS NULL"""
                )
            }
