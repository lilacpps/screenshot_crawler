# GUI Scheduler Progress

## Status (2026-12-03)
- Stage 01 in progress on `feat/gui-scheduler`.
- Planning baseline: `d1e239b8cda47e54b3d7f3b2bff43420c0280ceb` (main).
- Stage 01: COMPLETE. Start/end base HEAD `f82d403dfffd21c0c94f1a3597cd245eaba33288`.
- Stage 02: COMPLETE. Same base HEAD.
- Stage 03: COMPLETE. Same base HEAD.
- Stage 04: COMPLETE. Working tree on `feat/gui-scheduler`, base HEAD `f82d403dfffd21c0c94f1a3597cd245eaba33288`.
- The local checkout was at the planning baseline. Fetched and fast-forwarded the feature branch to the Runbook commit, which changes documentation only.
- Reviewed the repository authority order, GUI execution/monitor contracts, and management DB readers. The deletion gate inspects unchanged job columns, which remain readable across v1 and v2.
- No real site/CDP access, ticket consumption, or operational DB modification.

## Stage 01 decisions

- Use the existing controller lease for v1 migration, SQLite backup API for the pre-migration copy, and a transaction for the additive schema.
- Use fixed JST scheduling with UTC identities and an injected clock. The schedule editor will share validation with persisted settings.
- A new process starts counting from its own start time. Persisted slot identities and held reservations cover crash/restart without retroactive work.
- Changes: `jobs.py`, `job_controller.py`, `schedule_schema.py`, `schedule_store.py`, `scheduler.py`, `test_scheduler.py`, GUI README and core note.
- Affected tests: `pytest -q -p no:cacheprovider --basetemp .tmp/gui-scheduler-stage01 tests/unit/test_scheduler.py tests/unit/test_management_jobs.py tests/unit/test_work_deletion.py` — 187 passed before final review adjustments. Targeted rerun with a new basetemp — 19 passed after adjustments, no skips. Deprecation warning from pytest-asyncio on Python 3.14.
- Independent review identified missing worker-exit proof and missing durable state for orphaned reservations. Added token-matched child identity checks and explicit previous-session hold transition, plus revision-checked individual toggle. Independent re-review found zero blockers. Ruff on changed Python files and `git diff --check` passed.
- Existing v1 tools that only call `JobStore.initialize()` require the controller to migrate first. Upgrading an unidentified possibly live worker requires operator resolution.

## Stage 02 decisions

- Prefer a single dispatcher for ordering and start admission, with the existing controller still supervising the worker.
- Retain explicit normal-job start and reuse the signed input request contract. Resolve preset selection only from the latest bound Watchlist.
- Admission links the Job, site tasks and reservation in one SQLite transaction. The existing worker start gate opens only after its durable start evidence. An admitted dispatch pointer lets restart detect a failure between terminal observation and latch persistence.
- `test_job_dispatch.py` + `test_scheduler.py`: 28 passed, no skips. Affected Command: `pytest -q -p no:cacheprovider --basetemp .tmp/gui-scheduler-stage02-affected tests/unit/test_management_jobs.py tests/unit/test_execution_inputs.py tests/unit/test_execution_worker.py tests/unit/test_cli_job_events.py tests/unit/test_catalog_job_lock.py tests/integration/test_gui_execution_inputs.py tests/integration/test_gui_smoke.py tests/integration/test_gui_discovery_toggle.py` (Qt offscreen): 180 passed, no skips. Rerun after final safety adjustments pending.
- Full-tree Ruff currently reports two pre-existing DTZ001 findings in `test_comicfuz_policy.py`. Scheduler-related Python lint is checked independently.
- Independent Stage 02 review found a manual submission path which displayed an admission error without latching automatic dispatch. The shared GUI dispatch boundary now latches before propagating an exception. The Qt regression injects both queue-read and spawn errors and verifies a later poll leaves the Job queued (four focused tests passed).
- Final targeted management/scheduling rerun: 55 passed, no skips. Includes external Catalog lock contention and recovery from a recorded worker with missing identity.
- Independent Stage 02 re-review confirmed the manual submission fail-stop path and found zero blockers.

## Stage 03 decisions

- A nonmodal schedule window uses the same bound management store and remains separate from the existing job monitor.
- The application timer drives occurrence detection while the schedule window is hidden. Start checks precede background preparation and run again before admitting a prepared request.
- Qt offscreen regression with injected clock and synthetic Worker, plus targeted unit tests: 36 passed, no skips. Covers toolbar/editor, accepted/failed switches, duplicates, run-now while OFF, maintenance modal, waiting cancellation, history, restart, and cancellation of GUI close.
- Independent review found that a due slot was dropped when inventory was temporarily stale. Fixed cursor advancement to require the bound execution context, added a same-day GUI regression, and obtained a zero-blocker re-review.
- Five screenshots rendered by Qt on Windows. Registered a local Japanese font explicitly in the screenshot tool because the offscreen platform otherwise rendered missing glyphs. Synthetic data only.

## Stage 04 decisions

- Run the full test suite in a separate source copy with its own working directory, input files and pytest storage so default paths are isolated from operational data.
- The history uses observed `job_started` event timestamps for actual start and delay. Synthetic screenshots carry consistent acceptance, start and completion times.

### Stage 04 evidence

- `QT_QPA_PLATFORM=offscreen python -m pytest -q -p no:cacheprovider --basetemp .tmp/gs-stage04-targeted tests/integration/test_gui_scheduler.py tests/unit/test_job_dispatch.py tests/unit/test_scheduler.py tests/unit/test_management_jobs.py` — 61 passed, no skips.
- Windows native Qt platform (`QT_QPA_PLATFORM=windows`, hidden widgets): the actual 5,000-ms timer ran after closing the manager, admitted exactly one synthetic Job and stopped when the main window closed. No desktop interaction or actual Worker site execution.
- Screenshots use `python tools/gui_scheduler_screenshots.py --sample-output .tmp/gs-screens-final` with synthetic data. [List](../../docs/gui-screenshots/gui-scheduler-list.png), [editor](../../docs/gui-screenshots/gui-scheduler-editor.png), [waiting](../../docs/gui-screenshots/gui-scheduler-waiting.png), [safe stop](../../docs/gui-screenshots/gui-scheduler-paused.png), [history](../../docs/gui-screenshots/gui-scheduler-history.png).
- Independent Stage 04 review checked persisted migration and cancellation, shared dispatch, history evidence, binding, timer lifecycle and screenshot artifacts. No blockers reported.
- Updated `docs/SPEC.md`, `docs/ARCHITECTURE.md`, `docs/DISCOVERY_AND_BATCH.md`, `docs/GUI_INVENTORY.md`, `docs/GUI_README.md` and `note/00_core.md`. No site-specific runtime changes.
- Changed-file Ruff and `git diff --check` pass. Full-tree Ruff still reports the two baseline DTZ001 checks for intentional naive timestamp test cases.
- The suite collected and executed all 11,855 cases (4,684 integration, 7,000 unit, 171 research). After measuring the serial run, split the complete collected set across six isolated repository copies. Each shard used `pytest -q -ra --tb=short -p no:cacheprovider --basetemp .test-data`. Initial aggregate: **11,849 passed, 6 failed, 0 skipped**. Each of the six failures subsequently passed on isolated rerun. Shard logs are under `.tmp/gs-shards/`.
- One existing Comic DAYS browser case passed on isolated retry. Four Hanayume integration failures in the deep isolated path (including Windows error 206) all passed using a short dedicated `--basetemp` under the system temp directory. No application code was changed for either retry.
- The Young Animal rendered-prefetch case failed in the full run and reproduced in the original test copy. It passed in a fresh copy with the scheduler changes and a short system temp path. The adapter, runner and fixture source are unchanged. The corresponding case also passed on the baseline in the paired check. The cause of its intermittent failure was not established.
- Exit decision: all scheduler acceptance tests and native timer verification passed. Review blockers were resolved at each gate. All six full-run failures were recovered by isolated rerun. Repository-wide Ruff retains the two baseline findings above. Live site, actual ticket, purchase and operational data verification are outside this isolated run.

### Change inventory

- Management: `execution.py`, `jobs.py`, `job_controller.py`, `job_dispatch.py`, `schedule_requests.py`, `schedule_schema.py`, `schedule_store.py`, `scheduler.py`.
- GUI: `main_window.py`, `schedule_dialog.py`, `schedules_page.py`, `jobs_page.py`, `execution_monitor.py`.
- Tests: `test_scheduler.py`, `test_job_dispatch.py`, `test_management_jobs.py`, `test_gui_scheduler.py`, `test_gui_execution_inputs.py`, `test_gui_smoke.py`.
- Screenshots: `tools/gui_scheduler_screenshots.py` and the five linked PNGs above.
- Operation and architecture: five documents under `docs/`, `note/00_core.md`, this register and the scheduler Runbook README.

## Startup migration follow-up (2026-12-04 JST)

- Read-only inspection of the operational v1 database confirmed that old interrupted jobs had recorded launcher PIDs reused by different Windows processes. The migration blocked on liveness before comparing OS creation identities.
- Migration and startup reconciliation now share the worker-exit check. It uses matching token/PID evidence and process creation identity. Where old records lack `launcher.identity`, a live process at the launcher PID must be demonstrably newer than the recorded child before treating the PID as reused.
- Added synthetic migration regressions for reused, live, and unverified PIDs, with and without persisted launcher identity. Rechecked the corrected guard on the operational v1 database in read-only mode. No operational migration or Worker launch took place.
- Verification: scheduler, dispatcher and management Job unit tests **61 passed**. Affected Qt offscreen startup, emergency stop and dispatch tests **18 passed**, with 42 cases deselected and 0 skipped. Changed-file Ruff and `git diff --check` passed. Full suite was not repeated for the narrow controller change. No live or research run was required.
- Independent follow-up review found no blockers. Updated `docs/GUI_README.md` and `note/00_core.md` for the startup diagnosis and worker identity contract.

## Checkpoint format
For each Stage record start/end HEAD, authority review, decisions/deviations, changed files, test commands/results,
independent review findings and disposition (or unavailable reason), remaining limitations, and exit decision.
Do not mark implemented or verified without evidence.
