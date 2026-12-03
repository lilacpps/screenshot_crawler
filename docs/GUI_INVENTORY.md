# Windows Inventory GUI (P0 / P1 / P2 / P3)

P1 is a local PySide6 application. Selected execution uses a lightweight
configuration-bound request and a separate Catalog-locked worker. P3 persists queue state in a
separate management SQLite database and never auto-resumes unfinished jobs.

## Data contract (P0)

`CatalogInventoryReader` validates v7, then bulk reads one SQLite `mode=ro`,
`query_only=ON`, `BEGIN` transaction. It never constructs a writable Catalog
service. A missing database or Watchlist is an error. Latest CrawlRun per Item
and latest Artifact per Item/kind/format/backend are read in the same snapshot;
older run history is deliberately not loaded. No archive filesystem inspection.

Strict non-mutation includes SQLite sidecars. WAL databases are rejected before
SQLite opens: mode=ro may still update shared-memory read marks (observed hash
change with unchanged mtime). P1 neither checkpoints nor changes journal mode.
Use an operator-created consistent rollback-journal backup. `immutable=1` is
not used because it would ignore committed WAL pages. This is an explicit safe
limitation discovered during P1 review, rather than a falsely read-only promise.

`InventoryService` has no Qt imports. Frozen DTOs and read-only mapping indexes
hold Work, Item, Source, target, scope evidence, resource state and recent history.
One aware JST `now` is used per reload. `KeyInventory` retains Watchlist identity,
scope, enabled-for-discovery and archive_order. Synthetic, unselectable unmanaged
groups retain Catalog-only Sources without inventing Watchlist identities.
Verified Hanayume repair histories have separate unselectable Catalog groups:
`履歴保管（旧話）` for retired Items and `移行済み旧ID（参照用）` for old IDs
pointing to a current managed Item. Recognition requires the repair receipt,
saved history binding, matching Work/site and disabled/unavailable Source state;
a key prefix alone is insufficient. Unknown ownership remains unmanaged.
These groups show `対象外` progress, not acquisition candidates or review
warnings. They are neutral to parent sync/review status and duplicate-Item
diagnostics; assigned-Item totals remain based on current acquisition flags.
Details show actual retained Item statuses and Source counts separately.

Counts use unique Item IDs with at least one assigned Source in that group:

`total_assigned = completed + external + skipped + direct + quota + paid + unavailable + unknown`

Out-of-scope counts count Sources, not Items, and are excluded from this equality.
Completed means Crawler completed only. Cross-site content is never merged.
Multiple assigned Sources with conflicting classifications produce unknown plus
a diagnostic. Repeated membership across keys is diagnosed; parent totals are
recomputed from the union, never summed blindly. Missing/undiscovered keys make
aggregate totals partial (display —); stored observations remain in details.

| Input | Classification |
|---|---|
| Item completed / external / skipped | respective distinct category |
| pending, Policy eligible direct | direct |
| pending, Policy eligible quota with quota_available=None | quota pool |
| Policy paid / expired_rental | paid |
| Policy unavailable / expired_free | unavailable |
| Policy pending_quota=true | quota pool (inventory classification only) |
| unsupported, Policy exception, ambiguous | unknown + reason |

The Policy owns expiry/grant semantics, including cases where a free_until field
is not used by that site's existing policy. The GUI does not invent expiry rules.
An expired paid rental is paid; an active rental is direct only if Policy says so.
Site quota slots use all Sources of that site once and are separate from the
quota pool. Named resources are metadata, never additional Item counts.
`PolicyDecision.pending_quota` defaults to false. A site policy can identify
quota inventory without an active manual grant with this flag; the flag itself
changes no Batch eligibility, strategy or resource support. Separate
site-policy access resources may still make a source executable. Paid/unavailable
decisions retain precedence. Piccoma uses this inventory classification for
available quota sources awaiting manual unlock, including 待てば¥0, ¥0＋ and
爆読み. No site-name or badge rules are embedded in the shared inventory
projection.
Grant retry timestamps use Policy APIs and runtime configuration only; absent
API support or absent consumed-state evidence remains unknown.

Normal inventory uses saved acquisition flags and per-key ordering directly.
The old work-wide sync marker is maintenance history, not a GUI/Batch gate.
Existing listing fingerprints and saved bindings can reveal pending range edits;
known deleted keys show explicit scope-sync as the needed action. These warnings
are key-local and do not prevent using saved flags. Invalid ownership remains
blocking. Proof freshness, position changes and archive_order alone never cause
an acquisition warning. No schema, per-key sync record or digest is added.
Optional archive_segments extends existing saved configuration JSON only.

Archive positions use the same provisional pure numbering plan as Batch. Keys are
ordered by archive_order, their enabled Sources by existing display_position;
missing/duplicate positions retain deterministic Batch fallback in legacy mode.
Segment mode uses explicit interval order and requires resolved placement.
Intermediate
numbering need not be final. Operators can renumber once after acquisition, without
first applying scope-sync or obtaining fresh complete listing proof. Actual file
and identity safety checks remain in maintenance. GUI never stats/renames ZIPs.
Read-only/single-snapshot and no-SQLite-sidecar-mutation contracts are unchanged.

Policy evidence reviewed: BookWalker owned/direct and quota/site slot; Manga ONE
free/owned/direct, active quota grant/direct and quota/site slots; Magapoke
quota/work_ticket with premium_ticket metadata; Zeblack, Hanayume, Comic DAYS,
YoungAnimal free/direct and quota/work ticket; YoungAnimal and Jump+ active paid
rental/direct; Piccoma active manual quota grant/direct, pending quota/quota pool;
Kadocomi valid unexpired free/direct, expired free/unavailable; ComicFUZ free/direct
and paid/paid. All eleven reject unavailable; unsupported modes stay unknown.
The existing registry membership is tested against CLI to detect registration drift.

## UI contract

The `新規登録・範囲・置換` toolbar action opens a separate Work-level editor
for unsaved registration, side-by-side oldest-first lists, continuous scopes and
explicit replacements. Its complete-list draft preview/save is separate from
Inventory execution selection and the legacy artifact-bound key editor. Save
writes only Watchlist; fresh Inventory then drives one Full Yes/No confirmation.
Optional archive_segments enables interval interleaving through the shared
numbering plan. See GUI_README.md for the operator flow and note/00_core.md for
proof/CAS/race behavior. No Catalog schema migration or ZIP mutation occurs.

1400×850 main window; path controls and reload above view/search/filter toolbar;
QSplitter holds a QTreeView (about 70%) and detail pane. Site → Work → key and
Work → site → key project the same snapshot. Detail includes full Work/site/key
membership, source rows and recent Item history. Item rows use a Qt table model.

Checked keys are a stable set of actual Watchlist keys, independent of focused
detail. Parents act on all descendant keys, including text/status-hidden ones,
within the current Normal / Archived / All visibility view; partial selection
has Qt's intermediate state. Projection/text/status/sort changes preserve this
set. Archive visibility changes remove out-of-view selection; newly archived
Works lose selection even in All. Matching parents in search cannot reveal
archived descendants in Normal. Work-row context menus save or restore the
whole work_key through the Watchlist-only locked/CAS worker. Inventory keeps
all Catalog data and parent summary counts; archiving does not change domain
counts or numbering. The separate Watchlist maintenance tree uses All.
Reload intersects it with current keys and reports removals. Disabled discovery
keys remain selectable and visibly disabled for Discovery. Unmanaged groups
cannot become execution targets. Search matches title, label, key and site;
matching descendants retain ancestors. Sorting is among siblings, numeric for
counts; unsorted key order uses archive_order or Watchlist file order.

The main tree labels the execution checkbox column `実行対象` and visually places
the `Discovery` switch column next to it. Its logical column is appended so
existing numeric-count/sort columns retain their identities. Managed key rows
display ON/OFF, while site/Work parents display read-only enabled/total counts
over all managed descendants, including filtered-out keys. Catalog-only groups
display a dash. A painted delegate supports switch clicks and Space/Select;
switch interaction does not change execution checks or focused details. Editor
Inventory trees retain read-only Discovery values.

Visible child lists and node visibility are cached for each projection/filter
state so Work-view row lookup does not rescan every sibling during scrolling.
Search, status/archive filters and snapshot replacement invalidate visibility;
sorting invalidates child order; changing projection builds fresh nodes. This
does not cache Catalog reads or change execution/Discovery eligibility.

Switching immediately saves only Watchlist enabled through a worker and the
existing path lock, expected revision and atomic replace. Inventory carries a
revision read from the same content as its targets. Pending saves are serialized;
all switches, path changes, editor writes, window close and GUI job starts
(including history Resume/rerun) are blocked until save/refresh finishes. Active
or unverified workers, loading/stale Inventory, missing revision/path mismatches
and dirty/busy editors reject changes at the handler as well as the view.
Success updates the committed value, aggregate counts and details, rebases clean
editors and invalidates old previews; selection, focus, expansion, view, search,
sort and scroll are preserved. Failed saves retain the old display and require
reload without auto-retry. A post-commit read or Inventory refresh failure is
explicitly saved-but-unverified/stale, never a rollback. No Discovery/Full starts
or confirmation occurs. OFF keys remain visible/selectable for Batch. Existing
queued jobs retain their configuration fingerprints; the visible warning explains
that changing Watchlist can stop them, even when another key was edited.

Inventory loading and its Policy/Scope calculations run on a worker. Snapshot replacement
is atomic on the GUI thread. A failed reload keeps an explicitly stale display.
The Jobs page is a separate history view; process launch, network, CDP and
Catalog writes remain in the worker subprocess.

Discover, Batch Run and Grant-only buttons enqueue the selected keys without a
detailed execution-preview dialog. Grant-only's consumption warning remains
visible with its controls. Request creation reads only configuration inputs;
neither the GUI nor the new-request worker rebuilds Inventory, hashes the Catalog
file, or runs a duplicate candidate plan at launch. A versioned input fingerprint
binds the selection, mode, limit, per-site Resource, paths, Watchlist, runtime,
environment file and effective endpoints. The worker validates this fingerprint
and every key/site/Resource mapping under the Catalog job lock before browser
access. Shared CLI planning uses the latest Catalog and retains scope, access,
quota, numbering, cancellation and output-collision guards. Catalog changes by
earlier queued jobs alone do not invalidate new requests. Legacy persisted
plan-bound requests keep their original verification path. Configuration changes
while waiting still stop execution; there is no automatic retry.

The maximum count is per site, with the full requested limit passed independently
to each selected site. Normal Batch uses crawl slots; Grant-only uses attempts,
shared across that site's resource passes. A failure still stops later sites.
Grant-only normally shows one common Resource selector; its options are `all`
plus the intersection of the selected sites' supported grant resources. Expand
the site controls to override individual sites or restore inheritance. Overrides
remain active when collapsed, with their count shown on the toggle. Reloads keep
values, including unsupported values that block their use instead of falling
back. The resolved per-site mapping is signed in the request. Neither Discover
nor normal Batch uses these Resource controls.

Normal Piccoma Batch may use its free waitfree, ¥0+ and binge-free tickets; the
Run button tooltip describes this possibility, and clicking it queues the job
without an execution-confirmation dialog. There is no Piccoma-only checkbox or
extra opt-in prompt. Grant-only uses a separate
resource selector: Piccoma offers `work_ticket` (waitfree / ¥0+) and
`binge_ticket` (binge-free). `all` runs both in order; each pass remains
resource-bound. Items remain pending without Capture or packaging. GUI-created Piccoma normal Batch and grant-only `all` / `binge_ticket`
requests sign an internal exact-boolean consent bit in `inputs-v2`; explicit
`work_ticket` can remain v1/false. Old Piccoma `all` requests without consent
are rejected before execution. Mixed-site consent stays in the Piccoma namespace,
and grant-only child CLI calls set the retained compatibility field
`allow_quota_access=False`; the explicitly selected Work or Binge resource
authorizes that grant pass.

Watchlist-save Full Discovery retains one compact Yes/No confirmation with target
keys and warnings. It does not compute or display candidate counts or a plan hash.

The fixed main-window header exposes a red `緊急停止` button, enabled only for an
active job. It calls the existing identity-checked `JobController.force_stop()`
without confirmation. Before termination the GUI persists the automatic
dispatch pause and clears deferred editor/rerun intents. Persisted queued jobs
stay available for explicit start or reviewed resumption. Forced results remain interrupted/consumption-unknown;
shared Chrome and existing output files are not closed or cleaned up. Stop failures
remain visible and retryable while a job is active. An unverified surviving child
continues to block new execution. Monitor/editor controls refresh after the call;
passive-view failures cannot prevent termination. Jobs history retains its existing
confirmation-based force-stop operation.

The `スケジュール` toolbar opens a nonmodal manager for site presets. It
shows fixed JST next slots, pending reservations, recent outcomes and
automatic dispatch health. Schedule ordering uses the up/down buttons, and
the history tab retains cancelled, skipped and deleted-preset snapshots.
Related Jobs open in the existing history monitor. The running application
owns scheduling and supervision even while the manager is hidden.
The editor gets supported sites and Resource choices from the production
registries. The global enable flag, safety pause and individual enable flags
are persisted independently.

## Verification contract

Inventory classification matrix across existing policies; duplicate Sources and
membership; stale/missing/mismatched scope and evidence; undiscovered/unmanaged;
missing/old/corrupt DB and invalid Watchlist; immutable snapshot and read-only
hash/mtime proof. Qt offscreen tests cover projections, tri-state, hidden keys,
focus, numeric sort, reload/error and disabled actions. Windows sample screenshots
cover site/work/Work detail/Item detail. A 1,000-key/100,000-Source fixture measures
load, model projection and search. CLI must work when Qt imports are blocked.

Affected Catalog/Watchlist/Scope/Policy/CLI tests run; browser, live and Research
are unnecessary because P1 never opens a browser or external site.

## Execution history monitor integration

The Jobs history view is an observer of the same management store and
controller used by the main window. Its embedded monitor reuses the bounded
log tail and immutable result Presenter. The list retains the selected
`job_id` and viewport across unchanged refreshes; details retain a manual
scroll position when content changes. Latest events are read with a descending
bounded SQL query and displayed chronologically, avoiding the old first-500
window.

The queue supervisor owns all execution and safety decisions. Monitor or
history initialization and refresh errors are isolated from queue advancement,
while controller/database failures remain fail-closed. This GUI behavior is
validated with synthetic jobs and offscreen/native Windows captures only.
Controller ownership, queue submission and worker-start exceptions are shown
in the main window and status bar, not only on stderr. A second GUI must close
the existing supervisor window after its jobs finish; the OS lease is never
removed or bypassed. A request already queued before startup failure is shown
with its job ID for inspection rather than being reported as successful or
automatically retried. Failed reconciliation releases the newly acquired lease
before retrying initialization. Passive Jobs opening reports the same ownership
failure without creating a job.


Phase 04 live-monitor evidence uses only synthetic management jobs. The lower
monitor and Jobs history share the existing controller/store, preserve their
independent selections and scroll positions, and expose bounded raw logs plus
structured summaries/problems for all three actions. Native screenshots and
`gui-screenshots/phase4-live-monitor.actual.json` are the current visual
record; empty-monitor captures from earlier phases are historical diagnostics.
