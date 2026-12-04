"""Choose and start work through the existing single Worker supervisor."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from screenshot_crawler.catalog.job_lock import CatalogJobLock, CatalogJobLockError
from screenshot_crawler.management.execution import JobExecutionRequest
from screenshot_crawler.management.job_controller import JobController
from screenshot_crawler.management.jobs import sanitize_text
from screenshot_crawler.management.schedule_requests import PreparedSchedule, prepare_schedule
from screenshot_crawler.management.schedule_store import ScheduleConfig, ScheduleContext, utc_stamp
from screenshot_crawler.management.scheduler import Scheduler

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DispatchEntry:
    requested_at: datetime
    tie_order: int
    job_id: str | None = None
    run: sqlite3.Row | None = None
    explicit: bool = False


class JobDispatcher:
    def __init__(self, controller: JobController, scheduler: Scheduler) -> None:
        self.controller = controller
        self.scheduler = scheduler
        self.store = scheduler.store
        self.storage_error: str | None = None
        self.wait_reason = ""

    def startup(self, reconciled: tuple[str, ...]) -> None:
        self.store.hold_previous_sessions(self.scheduler.session_id)
        job_id = self.store.settings()["dispatch_job_id"]
        if self.controller.orphaned_live_worker:
            self.pause("previous worker exit is unverified")
        elif reconciled:
            self.pause("previous worker was interrupted — " + reconciled[-1])
        if job_id is not None and not self.controller.orphaned_live_worker:
            state = self.controller.store.get_job(job_id)["state"]
            if state != "queued":
                self.observe(job_id, state)
            else:
                # Previous GUI stopped before releasing the start gate. This
                # queued Job remains available only for explicit selection.
                self.store.set_dispatch_job(None)

    def pause(self, reason: str) -> None:
        try:
            self.store.pause(sanitize_text(reason), self.scheduler.clock())
        except Exception as exc:
            self.storage_error = f"scheduler state could not be saved ({type(exc).__name__})"
            raise

    def fail_closed(self, error: Exception) -> None:
        self.storage_error = sanitize_text(f"{type(error).__name__}: {error}")
        try:
            self.pause(self.storage_error)
        except Exception:
            LOGGER.exception("could not persist scheduler failure")

    def observe(self, job_id: str | None, state: str | None) -> None:
        if self.controller.supervision_error or self.controller.orphaned_live_worker:
            self.pause(self.controller.supervision_error or "previous worker exit is unverified")
        if state is None or job_id is None:
            return
        # Worker results are recorded per job. A normal terminal result does
        # not prevent dispatch of another reservation.
        if state not in {"succeeded", "failed", "partial", "cancelled"}:
            self.pause(f"{state} — {job_id}")
        if not self.controller.orphaned_live_worker:
            self.store.set_dispatch_job(None)

    def resume(self, context: ScheduleContext | None, *, cancel_pending: bool = False) -> None:
        if self.controller.active_job_id:
            raise RuntimeError("a worker is still running")
        # Recheck actual process evidence. Never clear uncertain ownership on
        # the basis of heartbeat age or a clicked confirmation dialog.
        self.controller.reconcile()
        if self.controller.orphaned_live_worker:
            raise RuntimeError("worker exit or supervision remains unverified")
        if self.store.context(self.store.settings()) not in (None, context):
            raise RuntimeError("load the bound execution environment before resuming")
        self.startup(())
        self.controller.acknowledge_supervision_failure()
        self.scheduler.tick(context)
        self.store.clear_pause(self.scheduler.clock(), cancel_pending=cancel_pending)
        self.storage_error = None

    def next_entry(
        self, context: ScheduleContext | None, manual_jobs: Collection[str], *,
        explicit_job: str | None = None, explicit_run: str | None = None,
    ) -> DispatchEntry | None:
        settings = self.store.settings()
        if context is None or self.storage_error or settings["dispatch_job_id"] or self.controller.active_job_id:
            return None
        if self.controller.orphaned_live_worker or self.controller.supervision_error:
            return None
        paused = bool(settings["paused_reason"])
        bound = context is not None and self.store.context(settings) == context
        choices = []
        for run in self.store.pending(self.scheduler.session_id):
            explicit = run["run_id"] == explicit_run or (
                explicit_job is not None and run["job_id"] == explicit_job
            )
            if not bound or (run["trigger_type"] == "scheduled" and not settings["enabled"]):
                continue
            if paused and not explicit:
                continue
            choices.append(DispatchEntry(
                datetime.fromisoformat(run["requested_at"]), run["enqueue_order"], run["job_id"], run, explicit,
            ))
        for job in self.controller.store.queued_jobs() if manual_jobs or explicit_job else ():
            job_id = job["job_id"]
            explicit = job_id == explicit_job
            if not (explicit or (not paused and job_id in manual_jobs)):
                continue
            if not self._matches_context(json.loads(job["request_json"]), context):
                self.wait_reason = "queued job belongs to a different execution environment"
                continue
            run = self.store.run_for_job(job_id) if explicit else None
            if run is not None:
                # Associated jobs must pass the preset context and cancellation
                # checks even when selected directly in history.
                if not bound or (run["trigger_type"] == "scheduled" and not settings["enabled"]):
                    continue
                if run["state"] == "held":
                    choices.append(DispatchEntry(
                        datetime.fromisoformat(run["requested_at"]), run["enqueue_order"],
                        job_id, run, True,
                    ))
                continue
            choices.append(DispatchEntry(datetime.fromisoformat(job["requested_at"]), 0, job_id, explicit=explicit))
        return min(choices, key=lambda entry: (
            entry.explicit and not paused and entry.job_id not in manual_jobs,
            entry.requested_at, entry.tie_order, entry.job_id or "",
        ), default=None)

    def catalog_available(self, catalog_path: str) -> bool:
        try:
            with CatalogJobLock(catalog_path):
                pass
        except CatalogJobLockError as exc:
            self.wait_reason = sanitize_text(str(exc))
            return False
        self.wait_reason = ""
        return True

    @staticmethod
    def _matches_context(payload: dict, context: ScheduleContext) -> bool:
        if not payload.get("catalog_path"):
            return False
        return all(
            not payload.get(name)
            or os.path.normcase(str(Path(payload[name]).resolve())) == getattr(context, name)
            for name in ScheduleContext.__dataclass_fields__
        )

    def launch(
        self, entry: DispatchEntry, context: ScheduleContext,
        prepared: PreparedSchedule | None = None,
    ) -> str | None:
        if self.controller.active_job_id or self.controller.orphaned_live_worker or self.controller.supervision_error:
            return None
        settings = self.store.settings()
        if self.storage_error or settings["dispatch_job_id"] or (settings["paused_reason"] and not entry.explicit):
            return None
        run = entry.run
        if run is not None and self.store.context(settings) != context:
            return None
        if entry.job_id is not None:
            payload = self.controller.store.request_for(entry.job_id)
            if not self._matches_context(payload, context):
                self.wait_reason = "queued job belongs to a different execution environment"
                return None
        if not self.catalog_available(context.catalog_path):
            return None
        job_id = entry.job_id
        if job_id is None:
            if run is None or prepared is None:
                raise ValueError("schedule reservation has not been prepared")
            if prepared.request is None:
                self.store.skip(run["run_id"], prepared.note or "no_candidates")
                return None
            try:
                job_id = self.controller.queue(
                    prepared.request, reservation=(run["run_id"], self.scheduler.session_id),
                    reservation_note=prepared.note,
                )
            except Exception as exc:
                self.fail_closed(exc)
                raise
        self.store.set_dispatch_job(job_id)
        try:
            self.controller.start_job(job_id)
            if self.controller.active_job_id is None:
                row = self.controller.store.get_job(job_id)
                if row["state"] != "queued":
                    self.observe(job_id, row["state"])
        except Exception as exc:
            self.pause(f"worker start failed — {job_id}: {exc}")
            if not self.controller.active_job_id and not self.controller.orphaned_live_worker:
                self.store.set_dispatch_job(None)
            raise
        return job_id

    @staticmethod
    def prepare(entry: DispatchEntry, context: ScheduleContext) -> PreparedSchedule:
        if entry.run is None:
            raise ValueError("schedule reservation is missing")
        return prepare_schedule(ScheduleConfig.from_json(entry.run["config_json"]), context)

    def reserve_manual(self, schedule_id: str, revision: int, context: ScheduleContext) -> str:
        return self.store.reserve_manual(
            schedule_id, revision, self.scheduler.session_id, context, self.scheduler.clock(),
        )

    def queue(self, request: JobExecutionRequest, *, original_job_id: str | None = None) -> str:
        try:
            return self.controller.queue(
                request, original_job_id=original_job_id,
                requested_at=utc_stamp(self.scheduler.clock()),
            )
        except Exception as exc:
            self.fail_closed(exc)
            raise
