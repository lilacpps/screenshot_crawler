"""Additive v2 management schema. Existing job tables keep their layout."""

SCHEDULE_SCHEMA = """
CREATE TABLE scheduler_settings(
    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
    context_json TEXT,
    enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0, 1)),
    enabled_at TEXT,
    paused_reason TEXT,
    dispatch_job_id TEXT REFERENCES jobs(job_id),
    updated_at TEXT
);
INSERT INTO scheduler_settings(singleton) VALUES (1);
CREATE TABLE schedules(
    schedule_id TEXT PRIMARY KEY,
    config_json TEXT NOT NULL,
    sort_order INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE schedule_runs(
    enqueue_order INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL UNIQUE,
    schedule_id TEXT NOT NULL REFERENCES schedules(schedule_id),
    trigger_type TEXT NOT NULL CHECK(trigger_type IN ('scheduled', 'manual')),
    scheduled_at TEXT,
    requested_at TEXT NOT NULL,
    session_id TEXT NOT NULL,
    config_json TEXT NOT NULL,
    revision INTEGER NOT NULL,
    sort_order INTEGER NOT NULL,
    job_id TEXT UNIQUE REFERENCES jobs(job_id),
    state TEXT NOT NULL CHECK(state IN ('waiting', 'admitted', 'cancelled', 'skipped', 'held')),
    reason TEXT,
    CHECK((trigger_type = 'scheduled') = (scheduled_at IS NOT NULL))
);
CREATE UNIQUE INDEX schedule_occurrence ON schedule_runs(schedule_id, scheduled_at)
    WHERE trigger_type = 'scheduled';
CREATE INDEX schedule_runs_pending ON schedule_runs(session_id, state, enqueue_order);
CREATE INDEX schedule_runs_history ON schedule_runs(schedule_id, enqueue_order DESC);
"""
