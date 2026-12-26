## quota候補の公開無料化からの自動復旧（2026-12-09）

Adapterの既存の肯定的な「対象話が操作前から読める」判定は、共通Batchへ
`refresh_discovery=True` を通知する。通常のunavailable、identity不一致、timeout、
UNKNOWN、残数切れでは通知しない。元Page/borrowed guardが終了してから同じ登録keyを
Full Discoveryし、元の同一Sourceがavailable/freeへ変わった場合だけ、同じWork・key・
requested resourceの別quota候補を再計画する。元のスキップ枠に最大1候補を使い、
元話のentry replay、他resourceへの切替、grant-onlyでの公開無料話captureは行わない。
Policy/cooldown/stock resolver/消費確認は既存の経路で再評価する。

自動Fullは1 site・1 Batch run全体で最大3回、同一Workは最大1回。
全resource passで予算を共有し、失敗・中止でも返却しない。完全な同期でもfree化を
確認できなければ、そのrunでは同じsiteの追加自動Discoveryを止める。
不完全同期、access拒否、所有不一致、消費不明は停止する。CLI flagは追加せず、
ログにFull開始・結果・上限/無変化によるskipを記録する。詳細は [Core note](00_core.md)。
変更は人工Unit/Integrationで確認し、この共通復旧のための新たな実サイト権利消費は行わない。
既存の通常閲覧や既存grantの非消費captureは維持する。

## Purchased episode access (2026-12-04)

In the logged-in listing, one visible `PCM-epList_status_buy` badge with exact
`購入済み` text and no conflicting access marker classifies the episode as
`owned` with no grant expiry. Normal Batch selects it as non-consuming
`direct`. Entry rechecks the fresh target row and opens the canonical viewer
URL. The same-target `/web/viewer/s/{product}/{episode}` redirect is supported
for verified purchases and active manual grants. Catalog and manifest use
the canonical URL. Grant-only skips an episode that is already purchased.
Full or Incremental Discovery refreshes existing `paid` and `unknown` Sources.

Shared-CDP verification on `26530:2920962` (第25話 (3)) observed the purchase
badge, HTTP 200 on the same-target reader redirect, and the adapter's `CONTENT`
state at p1. Scoped Incremental Discovery visited 67 episodes and changed
the target Source from `unknown` to `owned` in the operational Catalog. The
actual Batch plan included that Source as `direct` with no quota resource.
The verification blocked non-read requests and stopped before live capture.
Synthetic Batch coverage exercises purchase entry through END and ZIP packaging.

## Common Batch retry boundary (2026-11-22)

Normal CLI/GUI Batch can retry an eligible acquisition timeout once on a fresh
Page/Adapter, using the same target and freshly validated non-consuming direct
access. If both attempts end in eligible acquisition timeouts, both Pages close,
and both CrawlRun failures are saved, the Item remains pending and later
candidates can run. AccessGuard rejection, UNKNOWN/proof/guard
errors, cancellation, output/Catalog failures and grant-only never retry. New quota
intent cannot replay; only confirmed observed consumption with a persisted grant
can authorize direct recovery. First-attempt diagnostics/history remain; final
candidate counts and --limit count once. See [shared current behavior](00_core.md#normal-batch-single-retry-2026-11-22).
Adapter navigation/capture proof is unchanged. Local synthetic/browser coverage
is available; no new real-site retry verification was performed.

For a non-consuming direct `UnknownPageStateError`, normal Batch may skip the
episode for the current run after recording the failure and closing the Page.
The source identity and the viewer URL bound during entry must match. The
current loaded page must show a body canvas without a visible access prompt.
This check is covered by a local browser fixture.

## Direct capture timeout (2026-11-26)

Item/Source 41008 (`1902:93229`) exhausted the default 12s capture bound
on p3 and then on p1 during its one Batch retry. The first attempt saved two
native pages. The two interruptions were reported during post-capture or
encoding revalidation, but the per-stage diagnostics show WebP encoding and
pixel verification took 7.181s and 8.608s. Replay took 2.667s and 3.676s.
Two earlier attempts on the same item also exhausted the capture bound.

Piccoma sets the direct `capture_page()` budget to at least 20,000 ms
through `get_capture_timeout_ms()`. Runner adds the existing 2,000 ms
grace by default, giving 22s per capture. The longest recorded failure
was 14.632s. Page-change, source-body and replay budgets retain their
existing bounds. The setting applies automatically to Runner entry
points, including CLI and Batch, and needs no CLI or YAML changes.

Since 2026-11-27, new captures use lossless WebP `method=4`. Native RGBA
keeps `exact=True`. The adapter requires full native source, paint and
live page proof, a single valid VP8L chunk and exact decoded pixels.
Verified native PNG is the fallback for WebP encoding or validation failure.
No CLI or YAML setting is needed. Existing archives are left intact.
The earlier three-image comparison showed a 0.294% increase in total size
with method 4. A local comparison on all 18 pages from the 1884x2819 ZIP
below produced byte-identical WebP output. With the same PNG input and
alternating method order, encoding and verification averaged 3.102s per
page at method 6 and 2.777s at method 4, saving 5.851s over the 18 pages.
The live timing evidence below used method 6. The default 22s capture
bound, timeout classification and one-time Batch retry remain in effect.

An isolated shared-CDP direct run revalidated access to Item/Source 41008
and captured all 18 pages through explicit END in 299.673s. Capture took
11.384–18.935s per page, with p1 at 18.935s and p3 at 13.330s. The ZIP
passed CRC, manifest-order and 1884x2819 VP8L decode checks for all 18
members. The p1 and p2 WebP files were byte-identical to the retained
method-6 pages from the original failure. This run blocked one non-read
Piccoma request, used direct access and wrote no Catalog records.
The report and ZIP are in ignored
`output/piccoma-41008-capture-bound-20261126-9cf46563/`.

Related validation passed 2,117 Unit tests and 58 browser Integration
tests with zero skips. Synthetic coverage checks default and extended
Runner capture budgets, guarded native-only timeout and the existing
one-time Batch retry. Scoped Ruff passed. Repository-wide Ruff reported
two existing ComicFUZ Unit-test DTZ001 findings. The 11,183-test full run
was stopped during browser Integration at 7% because of run time. Its
result is incomplete. No separate Research suite or live automatic Batch
retry was run.

## Native capture timeout and failure-stage diagnostics (2026-11-22)

Piccoma retains a cancelled native-only capture as a timeout when Core asks
for fallback targets. The current reader mode, viewer identity, page ID and
supported canvas geometry must still validate first. It raises an exact
`PageChangeTimeoutError` with page,
stage and elapsed milliseconds, allowing the existing normal Batch single
retry after current non-consuming direct access is revalidated. A confirmed
ticket debit must already have its persisted grant; no new quota intent is
replayed. Missing native proof without a capture interruption remains UNKNOWN.
Invalid geometry/cursor still wins over timeout recovery. Operator cancellation
propagates as cancellation, and no display screenshot is enabled. Interruption
and timing state reset on the next capture or `configure_run`.

Failure diagnostics `metadata.json` include
`adapter_debug.piccoma_capture_timing`: `page_id`, `stage`, `failure_stage`,
`outcome`, validated `native_size` when available, total `elapsed_ms` and
per-stage `stages_ms`. Stages distinguish
reader/trace/paint validation, source lookup/body/JPEG validation, replay,
replay revalidation, pixel decode/compositing, WebP encoding/validation,
encoding revalidation, post-capture/source revalidation, permitted legacy
rendered capture and cleanup.
`failure_stage` retains the interrupted stage even after cleanup. The
`piccoma_capture_interruption` entry and timeout error text also retain page,
stage and elapsed time. The latter reaches existing Batch metrics/error events.
Only fixed stage labels, page IDs and numeric times are recorded; no URLs,
source bytes, credentials or exception payloads are added. Successful pages
do not add timing fields to their manifests. No CLI/config option is needed;
restart the worker and use the usual Batch command.

Evidence: Item/Source 40980 (`1902:93257`) retained seven source-native
1884x2819 WebP pages out of 18 and stopped at p8 with the plain fallback
refusal. Its metrics record retry_count=0 and confirmed resource consumption.
The previous Core path caught an expired capture call (default 10s + 2s grace)
and the Adapter replaced it with UNKNOWN while refusing fallback. The exact
late substage was not retained in that failure, so its cause is unconfirmed.
A bounded shared-CDP direct-grant probe captured the same p8 in 7.193s;
replay took 1.932s and method-6 encoding/validation 3.239s. It dispatched no
Piccoma mutation, ticket or purchase action. This demonstrates current p8
capture, not the cause of the earlier delay. At that checkpoint the method-4
comparison preserved every RGBA byte and production still used method 6.
Isolated probe outputs are under
`output/piccoma-capture-timeout-20261122/`. Normal Catalog/library are untouched.

The isolated direct-grant live run completed all 18 pages through explicit
END in 142.103s using the normal 12s capture bound, method 6 and 200ms pacing.
All 18 source-native lossless WebP files fully decode at 1884x2819, without
fallback; p8 RGBA equals the earlier verified replay. Capture spans ranged
5.036..9.167s; p8 took 6.888s. Read-only protection aborted two attempted
Piccoma background mutations; no ticket/purchase action was sent. This is a
protected direct-grant Runner check, not a live automatic Batch retry or a
normal Catalog/ZIP completion. Its report is `live-final-report.json` in the
isolated directory. The old delay was not reproduced and is not claimed fixed;
the verified fix preserves timeout classification and future failure evidence.

Validation: 1723 native-capture/Policy Unit cases and 43 affected Batch/CLI/
AccessGuard boundary cases passed. Synthetic browser coverage passed 42 cases
for deadline/unavailable distinction, failure timing, guarded no-screenshot
fallback, source/paint changes, native pixels, packaging and same-grant retry
success/final failure. The final identity/mode guard was checked in a further
12-case subset (overlapping the 42), including URL and geometry changes after
interruption. All completed selections had 0 failures/errors/skips. Reports:
`unit-final.xml`, `boundary-final.xml`, `browser-final.xml` and
`browser-guard-final.xml` in the isolated directory. Ruff and scoped diff
checks passed. Full repository and unrelated Research tests were not selected:
production changes are Piccoma-local, with no shared Core/Batch/access-policy
or probe contract change. Live direct capture passed as described above;
automatic fresh-page retry with live entitlements remains synthetic-only.
This diagnostic change preceded the capture-specific Runner budget above.

## Scaled overscan left alignment during page readiness (2026-11-22)

Item/Source 46208 (`281:19031`, STEP47) saved p1 and failed at p2 in both
attempts. Metrics `ddfdadfab61743d1bd739e960dc38d84` confirm one automatic
retry, with two 10-second readiness timeouts. Both diagnostics show p2 loaded
and visible with stable 866x1342 backing, rect
[563.1666870117188, -2.5, 777.5833740234375, 1205] and frame
[563.5, 0, 777, 1200]. The supported near-1 DPR and reader mode are intact.
The measured -1/3px left offset combined with centered vertical/right
overscan was rejected by the overscan helper's former aligned-only rule;
normal scaled geometry already allowed that offset. All retained settled
failure samples (16 total) now pass the geometry check.

General actual-frame scaled overscan now uses the same discrete left offsets
0/-1/3 within 0.01 CSS px as normal scaled pages. Exact profile dimensions,
centered frame/top, inFrame classification and all other geometry checks remain.
The special 763x1200 legacy overscan profile stays aligned-only. Readiness still
requires three stable samples and excludes horizontal slide-in displacement.
Unknown offsets, malformed frames and missing source/paint proof fail closed.
Capture still requires verified native pixels, preserving full source dimensions
and RGBA; no display screenshot, crop or resampling is enabled. Timeout, retry,
access, pacing, Catalog, CLI and configuration contracts are unchanged.

Synthetic regressions reproduce the old p2 readiness timeout and cover delayed
settlement, permanent off-frame refusal, accepted/rejected offsets, unchanged
raw geometry during capture, complete native RGBA equality and missing/extra
source-paint rejection. Restart the worker before the usual Piccoma Batch run.
Evidence and isolated verification outputs are under
`output/piccoma-p2-20261122/`; normal Catalog/library are not modified.
This is site-local geometry maintenance, so `note/00_core.md` needs no update.

Protected shared-CDP direct access completed all 17 STEP47 pages through END
in 44.680s at the normal capture/readiness bounds and 200ms pacing. All files
are source-native lossless WebP at their original 859..872x1342 dimensions;
p2 is 866x1342 and captured in 1.699s. Complete source/paint proof was retained
with no capture fallback. One background mutating request was blocked; no
ticket/purchase action was dispatched. This verifies isolated Runner capture,
not a normal Catalog/ZIP completion or a new resource consumption. The retained
`live-report.json` records the result. It does not claim independent live
pixel equality; the independent full-RGBA comparison is synthetic browser QA.

Validation: the added p2 transition case reproduced the original timeout before
the fix, and the recorded-layout Unit case failed the old geometry gate. Final
native-capture Unit coverage passed 1857 cases; affected synthetic browser
coverage passed 65 cases, including the legacy profile, transition settlement,
unknown offsets, native-only fallback refusal and independent RGBA equality.
All completed final selections had 0 failures/errors/skips. Reports are
`unit.xml` and `browser.xml` in the isolated directory. Ruff and scoped diff
checks passed. Full repository and unrelated Research tests were not selected
for this single Piccoma geometry predicate; no shared Core, policy, packaging
or probe contract changed. A normal Catalog/ZIP Batch rerun was not performed;
live verification used protected direct access and isolated output only.

## Work-first combined grant-only checks (2026-11-21)

`--grant-only all` now processes A(Work-ticket → Binge-ticket), then B, then C.
Both explicit resource pools are checked together from one listing navigation
and one product-home GET per Work. Previously it visited all Works for
`work_ticket`, then revisited them for `binge_ticket`, and each stock resolver
also fetched the listing a second time. Normal Batch and explicit single-kind
grant-only now remove that redundant listing GET as well.

Piccoma opts into the default-false Policy `grant_only_all_per_work()` hook.
Within a Work, `work_ticket` still allows waitfree/¥0+ and `binge_ticket` only
Binge. They never switch implicitly. If both pools are empty, the Work is
checked only once with no eligibility POST, viewer, CrawlRun or ticket use.
After an earlier resource attempts entry, the next resource's old selection is
discarded: replan current Catalog, intersect with the original current-Work
scope, and refresh that pool's listing/home. Previously granted Sources drop
out. No later Work is scanned early, and no stock is persisted. Work order is
the first appearance in policy-ordered preflight pools; account-shared stock
can consequently be allocated differently from the former global resource
priority. Binge account balance still requires native modal evidence.

Each selected entry retains its separate fresh owned Page and Adapter,
pre/post-entry listing/home proof, exact modal, debit and durable grant/attempt
observers. This change does not reuse a reader Page or weaken entry proof.
Expected unavailability ends only the current Work/resource. Explicit resource
exhaustion disables that resource for later Works; UNKNOWN stops the whole run.
The one `--limit` counts attempts across all resources/Works, with snapshots
excluded. Configured pacing and bounded cleanup remain enabled. CLI/GUI options,
output formats, normal Batch candidate order and pending grant-only Item status
are unchanged. Restart the worker/application to load the new behavior.

Final affected verification: 476 related Unit cases passed; 2 distributed-
configuration assertions failed because preexisting local `crawler.yaml` values
are customized (Hanayume discovery delay 10000 vs 5000; Magapoke page delay 1500
vs 1000). This change preserves that configuration. Both assertions passed
against an isolated copy of the tracked HEAD configuration using the current
production code (2 passed). The Piccoma ticket/grant/quota/Batch browser slice
passed 89 cases; 348 unrelated capture/reader cases were deselected, not skipped.
All completed selections had 0 skipped. Initial focused verification (307 Unit,
including 8 combined-resolver boundaries, and 43 browser cases) is included in
these scopes rather than added to the totals. Browser coverage includes exact
single/combined snapshot GET counts and actual Runner entry in normal Batch,
single-resource and `all`. `ruff check src tests` and scoped `git diff --check`
passed. Logs: `output/pwf-affected.log`, `output/pwf-entry.log`,
`output/pwf-defaults.log`; the isolated defaults fixtures are under
`output/pwf-defaults/`. The full suite collected 9911 tests but was interrupted after
an unchanged ComicFuz Runner test failed with `ComicFUZ page turn did not reach
a stable next page or end panel` and progress reporting then remained at 5%.
The failed test passed in one isolated rerun (1 passed, 0 skipped); its cause
is unconfirmed, and the full suite is NOT verified green. Logs are
`output/pwf-full.log`, `output/pwf-collection.log` and
`output/pwf-comicfuz-retry.log`. No live/CDP operation, additional
ticket use, or normal Catalog/library modification was performed for this change.
Live timing and new orchestration with real changing stock remain unverified.
Standalone Research/Probe tests were not selected because no probe contract
changed; the incomplete full attempt is not counted as Research verification.

Changed production files are `cli.py`, `batch/executor.py`,
`site_policies/base.py`, `site_policies/piccoma.py`, and
`site_adapters/piccoma/adapter.py` plus its README. Tests updated:
`tests/unit/test_cli.py`, `tests/unit/test_batch_executor.py`,
`tests/integration/test_piccoma_adapter_browser.py`. Authorities synchronized:
`docs/ARCHITECTURE.md`, `docs/DISCOVERY_AND_BATCH.md`,
`docs/ACCESS_CONTROL_AND_PACING.md`, `docs/ACCESS_CONTROL_AND_PACING_PLAN.md`,
`docs/DECISIONS.md`; current snapshots: this note and `note/00_core.md`.

## Normal Batch work stock selection (2026-11-19)

Normal Batch now uses the existing non-consuming Work listing/home snapshot
before its first `piccoma_ticket_auto` quota candidate. One Work's pool is
bounded by one charged waitfree use plus its observed supported ¥0+ or Binge
stock. Each quota row's live identity/access markers remain validated. A zero
pool skips the Work's remaining quota candidates without opening individual
entries, eligibility POSTs or viewers. The selected IDs are kept only within
the Batch phase. Normal candidate order is preserved, including interleaved
free and already-granted direct rows. Selected entries still perform fresh
eligibility/modal/debit proof. If availability disappears, the remaining quota
pool for that Work is skipped and subsequent direct rows/Works continue.
Unknown outcomes stop the run; the account Binge balance still requires the
native modal and is not inferred from product stock. Mixed-product Catalog
Works remain unsupported by the resolver and fail closed.

CLI/GUI options and output formats are unchanged. Restart the Batch worker
and run the ordinary Piccoma Batch command. Console output reports one
`Batch work=...: quota selected=... skipped=...` summary per Work; metrics and
execution events retain per-Source skips without extra site requests. The
initial summary is `executing: direct + work-stock-selected quota` because the
quota plan is a pool for live selection. Snapshot skips create no CrawlRun,
grant, completed Item or Artifact. Availability is cached only within the
phase: a new run checks fresh stock. Existing
inter-candidate pacing also covers snapshots; the final empty pool has no
trailing delay. This extends the already observed stock/entry contract using
synthetic tests; no real-site/CDP action or new ticket use was performed.

Validation: 387 affected CLI/Policy/live-access/Planner/Executor/deferred-grant
Unit cases passed; 68 ticket/quota/grant/Batch synthetic browser Integration
cases passed (348 unrelated capture/reader cases deselected, zero skipped).
After the startup-summary adjustment, all 129 CLI cases passed again. The
normal browser path exercises stock resolution -> BatchExecutor -> actual
Runner -> ticket entry -> END -> ZIP -> Catalog completion. Zero-stock browser
cases allow only listing/home GETs, with no eligibility POST or viewer request.
CLI regressions cover interleaved Works/direct rows, all-zero pools, later
unavailability, no-action races, unknown/pass stops, skip metrics/events,
pacing and Page cleanup. Three existing Executor cases referenced the removed
`GRANT_ONLY_RESOURCE`; their fixtures now use `WORK_TICKET_RESOURCE`, preserving
their identity/sink/grant-failure assertions, and all pass. Existing
pytest-asyncio deprecation warnings remain. Logs are ignored local
`output/pba2.log`, `output/pbb2.log` and `output/pbc1.log` (short isolated
basetemps of the same stems). `ruff check src tests` and scoped
`git diff --check -- src tests docs note` passed. Repository full suite and
standalone Research were not run: this is a Piccoma opt-in stock-selection
extension with affected shared/deferred flows covered, not a capture/Core
change. Current real-site stock/entry behavior under this orchestration remains
unverified; no new consuming live run or normal Catalog/library write is claimed.

## Grant-only work stock selection (2026-11-19)

Explicit grant-only now checks one Work's availability before opening any
episode entry. The policy opts into `resolve_grant_only_per_work()`; CLI groups
the pending pool by Work in first-appearance order. The Piccoma resolver reads
the full episode listing once and uses the existing bounded read-only
listing/product-home snapshot to obtain fresh charge/stock. All candidate rows
are read together, without eligibility clicks or `/web/user/access` POSTs.
Identity, login, unique row/status and known access evidence remain required.

For `work_ticket`, the selected pool admits at most one charged waitfree use
plus the observed ¥0+ stock on matching rows. For `binge_ticket`, only matching
Binge rows up to the product's displayed stock are selected; a charged daily
resource is not implicitly used in that pass. A zero pool skips directly to
the next Work. Missing/ambiguous charge or a required balance fails closed.
Within a Work the selected rows keep their planned order. Shared ¥0+ stock is
freshly checked at the next Work. `all` now checks both resource pools together
per Work and refreshes the next pool after earlier entry attempts, as described
above. Snapshot counts never become persisted quota capacity.

Each selected entry still performs the existing fresh row/home/eligibility/
native-modal/debit proof. If live availability disappears, remaining selected
episodes in that Work are not probed; execution advances to the next Work.
Unknown consumption stops the run. Fresh free/grant races retain the existing
durable no-action entry path and explicitly leave the remaining Work pool
eligible (`stop_work=False`); they do not imply that its tickets are exhausted.
The native Binge modal remains authority for the
account balance; product-home stock is a Work limit, not account stock proof.
The resolver currently requires one product per Catalog Work and rejects
mixed-product pools. Snapshot and entry use separate guarded owned Pages.
Normal Batch sequence/capture behavior and CLI options are unchanged; its
quota pool now uses the separate lazy Work resolution described above.

Synthetic acceptance covers 0/positive/unknown balances, daily plus auxiliary
stock, resource isolation, one resolution per Work, next-Work advancement,
shared limits, unavailable/unknown/pass-stop behavior and cleanup. A synthetic
browser test also traverses resolver → CLI → BatchExecutor → actual Runner →
Piccoma entry and confirms persisted consumption/grant with a pending Item,
no Capture and no Artifact. No real-site/CDP operation or additional ticket use
was performed for this revision; its counts/selectors reuse the already
observed stock/entry contract.

Final affected validation: 169 CLI/Policy/live-access parser Unit tests and
63 ticket/quota/grant/Batch browser Integration cases passed (232 total,
0 failed, 0 skipped). The browser selection deselected 344 capture/reader
cases outside this entry change. `ruff check src tests` and scoped
`git diff --check` passed. The commands use `python -m pytest -p no:cacheprovider`
with short isolated `output/pgu1` / `output/pgb1` basetemps; logs are
`output/pgu1.log` and `output/pgb1.log`. The preceding long-basetemp run could
not write the optional entry trace; the short-path rerun confirms the existing
trace contract. The old browser test expecting `work_ticket` configuration
to be rejected was updated to the already-implemented explicit-resource
contract: resources require quota strategy, all three known resources are
accepted, and unknown resources fail. An earlier all-adapter browser run was
stopped while traversing unrelated capture cases and is not a full pass.
The repository-wide suite and standalone Research were not run for this
bounded, opt-in entry change; existing synthetic normal-Batch coverage passed.

## Discovery target pacing (2026-11-13)

CLI/GUI Discover uses shared `discovery_inter_target_delay_ms` (3000 ms in
the root YAML) after this target closes, only before another target starts.
The first/single/final target adds no delay; site changes retain the previous
site setting. Existing listing-page waits remain independent. See
[shared runtime details](00_core.md#phase-1-runtime-settings--pacing).
Synthetic CLI/worker ordering is verified; live timing is unverified.

## Bounded scaled capture from the actual episode frame (2026-11-10)

Item/Source46258 (`436:28660`) failed before p1 with native550x834
displayed as791.359375x1200 in a791x1200 frame. Metrics
`f3cf6dc18d3c4cf88610e9c4121e37fb` and retained diagnostics show the
supported1904x1200/DPR1 reader. The previous budget-based fix still assumed
native height>1200 and frame width<native width, so it rejected legitimate
low-resolution originals enlarged by the same viewer renderer. Current
capture supports both enlargement and reduction while saving native pixels.

Earlier Items46192..46194 (`281:19047/19046/19045`) exposed different
per-episode frames, native widths and display heights. Their observed extrema
are not size allowlists. Source dimensions now select bounded candidate grids;
the actual full-height frame and complete capture proof determine eligibility.

The site's actually loaded `pcm_web_viewer_react_v33.0.js?1793950762`
confirms first-image episode frame selection and `setImgHeightV` calculation
`ceil(frame.width() / props.width * props.height)`. Division must precede
multiplication: floating-point ceil can differ by one at a mathematical
integer (synthetic regression 1341x2086, frame774 gives1205, not1204).

Current behavior:
- Existing ordinary 1:1 and matching dedicated/special presentations retain
  their proof, white/RGBA behavior and budgets. A known backing size in a
  different frame uses the derived profile rather than a size-only route.
- Source candidates have positive integer width and height. There is no observed minimum or
  maximum image-size allowlist. Their complete ceil(width/50) by
  ceil(height/50) tile grid plus three setup events must fit the unchanged
  2169-event ceiling. At most2166 50x50 cells bound decoded native pixels
  to 5,415,000. Existing 8MB source, transport, source-read and replay-time
  ceilings remain mandatory. Dimensions select a candidate, never a source.
- The actual frame has a positive integer width fitting the 1904px viewport
  and can be wider or narrower than the native source. The site formula
  determines display height; display width is
  `floor(width * display_height / height * 64) / 64`, with centered top
  `(1200 - display_height) / 2`. There is no observed frame-width or
  display-height envelope. The frame must be centered at y=0, height1200;
  its raw rectangle is bound after a derived-layout p1 and must remain
  identical for subsequent derived layouts in that episode.
  Native-only scaling is selected from this actual full-height layout, not
  source dimensions alone. A small legacy1:1 canvas/frame retains its prior
  geometry and Locator-PNG fallback. The native result is never resized to
  the enlarged/reduced CSS dimensions.
- Scaled canvas width matches within 1/64 CSS px (0.015625); height,
  frame geometry, top and allowed left alignment still match within
  0.01 CSS px. The same width tolerance bounds native paint validation and
  its right-edge overhang allowance, including centered overscan. Raw
  geometry must still remain exactly equal throughout capture.
  Centered vertical/right overscan is admitted only by this
  exact geometry during readiness and capture; horizontal transition
  displacement is excluded. The snapshot's existing 0.5px edge tolerance
  reports centered 1201px displays as in-frame.
- Every page proves complete unique source/destination grids, fractional
  source arguments, exact setup/draw state, one baseline JPEG response bound
  to the selected image/load generation, four-node paint roles/styles,
  stable raw geometry and target/source generation, and exact lossless RGBA
  round-trip. Paint derives the same display from its validated ancestor
  width. Exact-fit members require covering white; fractional overhang
  requires non-covering white. Both retain RGBA.
- Additional candidates require native proof even after Core timeout or
  unavailable-capture fallback. Missing source, paint, geometry or budget
  proof stops without a display screenshot. WebP encoding failure retains
  the same proven native pixels as PNG. No retry/deadline/resource ceiling
  is raised and no access/pacing behavior changes.

Width-rounding maintenance (2026-11-22): Item/Source 46207 (`281:19032`,
STEP48) failed before p1 on a stable 867x1342 native canvas in frame
[564.5, 0, 775, 1200]. Saved diagnostics show displayed width
775.2604370117188 versus derived 775.25, a 0.01043701171875 CSS px
difference just outside the former 0.01 bound. Three samples had identical
geometry at the supported viewport and near-1 DPR. The width-only allowance
now covers one CSS layout subpixel; this also applies to dedicated scaled
profiles. No source-size exception, output resizing, fallback, access or
retry change is introduced. Unit regressions cover the recorded geometry,
both width boundaries and rejection beyond them. Synthetic browser cases
cover native RGBA equality, excessive-width rejection and an asynchronous
within-tolerance width change that must still stop capture. The saved live
failure is evidence of geometry only; a new live capture/Batch rerun has not
been performed. Restart the worker before the usual Piccoma Batch command.

Validation for this maintenance: all 1682 native-capture Unit cases passed.
The affected synthetic browser selection passed 271 cases. A final alignment
of the paint validator's initial width check also covers ordinary-size native
sources in scaled frames; final browser checks passed 8 cases across 867x1342
and 776x1200, with 4 overlapping the broad selection (275 distinct browser
cases total). All completed runs had 0 failures/errors/skips. The original
three retained failure-time geometry samples also pass the current adapter.
Reports are `output/piccoma-width-unit-complete-20261122.xml`,
`output/piccoma-width-browser-affected-20261122.xml` and
`output/piccoma-width-browser-final-20261122.xml`. Ruff and scoped diff checks
passed. Full repository/standalone Research tests were not selected for this
site-local geometry fix; no research contract, shared Core or Batch behavior
changed. New live capture was not performed; verification uses saved geometry
and synthetic viewers without consuming site resources or writing the normal
Catalog/library. `note/00_core.md` requires no update for this site-local fix.

The protocol is supported by observed viewer code plus per-page source proof,
not interpolation of attribution between known image sizes. Nonpositive,
noninteger or over-budget inputs remain rejected, as do unknown
reader/draw/paint paths and unproven transformations. Matching dedicated
presentations keep their strict proof. Ordinary 1:1 mode is recognized by
actual native/frame/paint dimensions and retains white compositing; enlarged
or reduced modes retain native RGBA. Legacy small 1:1 layouts retain Locator
fallback. A candidate never authorizes output without complete capture proof.

There is no new CLI/config, shared Core, Batch, Catalog, access or pacing
behavior. Use the usual Batch command in a newly started batch worker after
updating code; a running batch keeps its already imported adapter modules.
Verification uses isolated outputs under
`work/piccoma/46258-upscaled-20261110/`; no normal Catalog, Watchlist or library
writes are used. `note/00_core.md` needs no update for this site-local change.

Shared-CDP observation verified all35 pages through explicit END. Native
sizes are549/550/551/552 by834, frame[556.5,0,791,1200], display heights
1196..1202. Native grids cross11/12 columns by17 rows (187/204 draws plus
three setup events). Source JPEG bytes total11,840,658. Every recorded
paint/display profile passes the current rules.

The unpatched production CLI completed all35 pages through END and standard
ZIP packaging. The8,027,018-byte ZIP passed CRC, exact member order,
35 unique hashes, single-frame VP8L decoding and every native dimension.
Output remains549..552x834; no enlargement to the CSS791px presentation is
performed. Completion status reports completed/35 and standard source
removal. No normal Catalog Items were marked completed by verification.
Final-code live recheck traversed all35 pages through END and captured the
first occurrence of each native size (p1/p2/p8/p25). All four current native
captures are byte-identical to their standard-CLI ZIP members.

Previous live verification: the three `281` episodes completed54/28/26 pages,
with frames809/807/793 and native heights1342. The last actual-frame run of
the54-page episode produced byte-identical members to its earlier verified
archive. All143 saved paint/display records from the four reported episodes
are compared with the current formulas. Synthetic tiny/wider/taller sources
and resource edges are test evidence, not live coverage of every eligible size.

Validation: Unit1650 passed. Final targeted browser capture37 passed and
affected browser72 passed (109 distinct cases, 0 skipped). This covers all
four live upscaled sizes, tiny artificial upscaled originals, native-size
aliases in different frames, independent RGBA equality, missing/ambiguous
sources, extra paint, encoding/budget failure, transitions, forced Core
fallback refusal, ordinary white/native output, small legacy PNG/guide
behavior and standard Batch-to-ZIP integration. All143 saved paint/display
records match the current formulas. `ruff check src tests` and scoped
`git diff --check` passed. Full repository pytest, the full adapter browser
file, separate Discovery/listing browser files and standalone Research suites
were not rerun; validation targets the changed native-layout selection and
capture contract. Synthetic layouts are not claims of live site coverage.

Item/Source46332 (`80788:2432272`) later reported the viewport error for
native776x1200, display775.34375x1199 and frame775x1200. Replaying the saved
failure geometry against current code succeeds. Its batch started at16:39 JST,
before the relevant source updates at16:44..16:46, and failed at17:13. This is
consistent with an older imported implementation remaining in that process;
the old diagnostics do not independently identify its exact loaded revision.
A fresh production CLI completed all15 pages through END and standard ZIP
packaging with current code; CRC, ordered members and lossless VP8L passed.
The user also confirmed that rerunning resolved the failure. No extra geometry
relaxation was applied for this report. Evidence remains isolated under
`work/piccoma/46332-current-code-20261110/`.

## 1128x1600 scaled canvas support (2026-11-05)

Item/Source 41123 (`3312:158685`, Re:片桐愛梨 (2)) failed before p1 with
zero saved pages. Metrics `c223b05590f841548a55f57979723f5f` and retained
wait-time samples show backing 1128x1600, display 845.2916870117188x1199,
frame [529.5, 0, 845, 1200], top offset +0.5, supported 1904x1200 viewport
and DPR 1.0000000298023224. There were no HTTP 403/429/challenge events.
The existing 1125x1600 profile has a different backing and 843px frame;
the reported error was the missing 1128x1600 profile, not a viewport change.

Current capture enumerates 1128x1600 with exactly 23x32 tiles / 736 draws
plus the existing three setup events (739 total). Its measured display,
845x1200 frame, +0.5 top offset and discrete left offsets 0/-1/3 must match
within 0.01 CSS px, except the scaled canvas width's 1/64 CSS px allowance.
Full fractional source/destination grids, baseline JPEG,
unique response/source/load generation, four-node scaled paint roles/styles,
raw geometry continuity and exact RGBA lossless round-trip remain required.
Other backing sizes can qualify only through the bounded actual-frame protocol above. Native proof is mandatory, including
when Core requests fallback after capture unavailability or timeout. Extra
paint, missing/ambiguous source or exhausted budget fails before a display
screenshot. Native WebP encoding failure keeps the same verified pixels as PNG.
Existing profiles and all event/JSON/source/time/episode budgets are unchanged.

Shared-CDP probing verified all 17 pages' complete tile/source/paint proof,
both measured left offsets and explicit END. Source bytes total 16,647,291.
p1/p9/p17 native captures succeeded. The normal production CLI then saved
all 17 pages through END and standard ZIP packaging in isolated output.
ZIP CRC, exact member order, 17 unique hashes, lossless VP8L and native
1128x1600 dimensions passed; p1/p9/p17 bytes equal the diagnostic outputs.
Scripts/evidence are ignored under `work/piccoma/41123-geometry-20261105/`.
This verification covers the reported episode; other unobserved layouts
still stop. No normal Catalog, Watchlist or library write was performed.

There is no new CLI/config, access, pacing, Core, Batch or schema behavior;
use the usual Piccoma Batch command. This site-local change updates only
native capture, its existing Unit/browser cases, README and this note;
`note/00_core.md` needs no update.

Validation: all 1204 native-capture Unit cases passed. The affected browser
selection covered 95 cases: 78 existing-profile transition/capture/fallback
cases passed, and all 17 new-profile cases passed on targeted rerun after a
fixture correction. Initial new-profile failures were a synthetic CSS layout
artifact: requesting 845.2916870117188px in headless Chromium yields
845.28125px, outside the then-current 0.01px band. The fixture requests the
nearest representable width inside that band (845.296875px). Current width
tolerance is 1/64 CSS px as described above. New cases include independent RGBA equality,
left-offset/paint/generation changes, missing/ambiguous source, extra paint,
budget exhaustion, native PNG encoding fallback, delayed/permanent off-frame
transition, and unavailable/timeout Core fallback refusal. There were 0 skips.
`ruff check src tests` and scoped `git diff --check` passed. Full repository
pytest, unrelated adapter entry/Discovery browser cases and standalone Research
suites were not rerun for this bounded native-profile addition; live probing
and normal production CLI verification are recorded above.

## 1884x2819 scaled canvas / JPEG path support (2026-11-05)

Item/Source 40846 (`1902:93391`, KARTE.277) failed before p1 with zero
saved pages. Metrics `c843b32aa4ba4e4eaeeedc0d8f56fb25` and the retained
wait samples show a stable 1884x2819 backing, display 801.3125x1199,
frame [551.5, 0, 801, 1200], top offset +0.5 and left offset -1/3.
The viewport was the supported 1904x1200 / DPR 1.0000000298023224;
HTTP 403/429/challenge counts were zero. The missing scaled profile caused
the reported viewport error. Live probing also found 2169 trace events,
above the former 1192 limit, and first-party source paths ending in `.jpeg`,
which the former `.jpg`-only path gate rejected.

Current capture explicitly supports this backing with a 38x57 grid
(2166 draws plus context creation and two dimension resets). Display/frame,
top offset and existing discrete left offsets 0/-1/3 must match within
0.01 CSS px, except the scaled canvas width's 1/64 CSS px allowance.
Full source/destination coverage, fractional draw arguments,
source/load/response identity, baseline JPEG validation, four-node scaled
paint roles/styles and raw geometry/generation continuity remain mandatory.
The bounded target-event limit is 2169 in both Python and JavaScript;
32768 total events, 16 retained canvases, JSON/node/source/replay budgets
and the 128 MB scaled-episode byte budget are unchanged. JPEG paths admit
only `.jpg` or `.jpeg` under the existing exact HTTPS host/path contract;
extension alone never proves the source. Other backing sizes require the bounded actual-frame protocol above.

Like 1441x2048, this profile requires verified native capture. Missing proof,
extra paint, budget exhaustion or Core timeout fallback stops before a
display screenshot. Output preserves the full 1884x2819 RGBA pixels in
lossless WebP (verified native PNG on encoder failure). No capture resize,
access, pacing, CLI, config, Core, Batch or schema change is included.
Run the usual Piccoma Batch command; no new CLI option or configuration is needed.
Normal Catalog/Watchlist/library state was not changed during verification.
`note/00_core.md` needs no update because this is entirely site-local.

Shared-CDP live probing verified all 22 pages' trace, source JPEG and paint
proof, both measured left offsets and explicit END. Total source bytes were
67,515,989, within the existing scaled budget. Diagnostic captures of
p1/p11/p22 succeeded. The production CLI without diagnostic patches then saved all 22 pages
through END and normal ZIP packaging in an isolated library. ZIP CRC, exact
member order, 22 unique hashes, lossless VP8L and all dimensions passed;
p1/p11/p22 bytes equal the diagnostic captures. Evidence/scripts are ignored
under `work/piccoma/40846-geometry-20261105/`. This verifies the reported
episode, not every future display variant or neighboring episode.

Validation: 1167 Piccoma native-capture/Discovery/Policy Unit tests and all
204 Piccoma adapter/Discovery/listing-preview browser Integration tests passed,
0 skipped. The new-profile subset also passed 15 cases, including independent
RGBA equality, `.jpeg` source capture, encoder PNG fallback, unknown geometry,
paint/generation changes, missing/ambiguous source, budget exhaustion and Core
timeout fallback refusal. The comparison-only viewport now fits the full
1884px canvas plus its margin so fixed fixture controls cannot overlap it.
The earlier 1441px extra-paint case still fails closed by exact operation count
instead of the former target overflow. Initial default pytest temp-directory
permission errors were resolved using isolated workspace `--basetemp` paths.
`ruff check src tests` and scoped `git diff --check` passed. Full repository
pytest and standalone Research suites were not run for this site-local change;
the bounded live probe and normal production CLI verification are recorded above.

## Watchlist URL registration hook (Stage 06A/B, 2026-11-03)

Viewer-shaped entry; product identity. Registration never navigates the viewer.
Strict new-entry URL validation is supplied by registration/resolver.py and the
site-owned pure hook. Existing Discovery input, capture and access semantics
are unchanged. Title is unknown unless independently observed; no identity is
inferred from a label. Optional title observation derives the same-product
`/web/product/<id>/episodes` document from the viewer-shaped input, requires
matching canonical and product-bound rows with the input episode exactly once,
then reads the unique existing TITLE_SELECTOR. It never opens the viewer.
Redirects/subresources/POSTs are blocked. Shared-CDP live check on product
28600 / episode 1910027 returned
ベルセルク at 2026-11-03 05:54 JST without resource or persisted-data action.
Complete-list preview is now supported (Stage07A). It reads the static product
listing with the registration document guard, requiring exact canonical,
one content/list/title, oldest-first class, declared/exact row count, every
product/episode/status structure and the target episode exactly once. A second
row read must agree. It returns latest-first rows with native IDs and DOM-based
positions N..1 without Catalog, viewer, resource or file operations.
Exclusion Discovery uses this same observation: prepare_exclusion_preview binds
the immutable records to Page, full target and a30-second monotonic TTL. The
one-shot replay rejects missing/expired/mismatched/consumed proof before any
re-read or write, validates boundaries/holes and captures the full inventory
with excluded rows outside selection. Normal non-exclusion Discovery is unchanged.
Live production preview verified product28600/seed1910027:432rows, positions432..1,
digest and a pure one-hole selection accepted. No Full job or save ran.
Tests:128 targeted and109 affected passed/0skip; independent review PASS.
Current Stage07 evidence and remaining sites: registration PROGRESS.md.

`/web/product/<id>/episodes` is an optional observed-conversion input. The
registration hook accepts the exact `?etype=E` suffix on this path and removes it
before the guarded listing GET, retaining the pasted URL in the preview. Other
queries are rejected. Local tests cover the query-free GET and final Watchlist
save. This input variant has no separate live verification. Without the GUI
safe-observation option or with failed proof it remains blocked, with no manual
bypass. A dedicated one-document
observer requires canonical, one list/content container, PCM-list_asc only,
one declared total matching exact rows and every row's same product, unique
episode, nonempty episode title and single status wrapper. It reuses the existing
native row extractor/validator and classify_piccoma_access. The first free row in
DOM order becomes the canonical viewer-shaped seed; numeric IDs/reversed
Discovery output are not used. Quota/personal rental/paid/unknown rows never
qualify. Missing/ambiguous Work title stays unknown and needs a human label.
No reader/resource/capture/Discovery runs. In-memory immutable proof binds original
input, listing, product, seed, DOM position/count, free evidence and timestamp;
generic preview/save revalidation requires a valid aware nonfuture observation
time and site-owned consistency, with no elapsed-time expiry. This confirms the
registration entry only; Discovery and reader preflight check current access.
YAML saves the seed, while preview retains input and saved URL separately. URL
edit/retry clears proof. No new complete-list scope editing is enabled (Stage07).
Production observe_conversion on product28600 at 2026-11-03 06:16 JST returned
432 rows, first DOM free episode1910027, titleベルセルク and accepted pure proof.
One listing GET only; no viewer or persisted data was touched. Artificial browser
tests cover count/order/foreign/duplicate/status/free/error/redirect failures;
existing Discovery keeps latest-first output and existing scopes after sharing
only its row extraction/validation helpers.
The observation restriction remains on its dedicated Page through final close,
including delayed-script/error cleanup; no unroute-to-close request window remains.
Final Page-lifetime guard live recheck on the same product28600 passed at
2026-11-03 07:43 JST: 432 rows, free DOM1 seed1910027, title and pure validation
accepted. One listing GET, dedicated Page closed; seed viewer was never opened.


Registration document observation now replaces response CSP with script-src
'none', object-src 'none', worker-src 'none' and form-action 'none'. This blocks
inline viewer bootstrap as well as external scripts, while inert JSON and static
metadata stay readable. The route guard remains installed until dedicated Page
close; lifecycle tests inject timers via Page.evaluate independently of CSP.
This affects metadata observation only, never ordinary Discovery/capture Pages.
Zeblack's fixed public metadata API does not navigate an HTML Page.


CSP-guard live regression passed on the same previously verified Work at
2026-11-03 08:20 JST: title and pure resolution validation accepted; one
work/listing GET only. Evidence: coverage-followup-other-four-live.json.

# Piccoma current implementation snapshot

## Point-priced campaign episodes are paid (2026-10-25)

Product 11191's complete 411-row list contained 42 point-priced episodes with
the exact current price `.js_point` = 18, an old
`.PCM-prdEp_point_off` = 60 and `PCM-reductionBalloon` campaign copy in the
same status wrapper. The previous whole-label numeric check classified that
multi-line text as unknown. A bounded shared-CDP inspection confirmed the
sole `PCM-epList_status_point` access marker and price structure, with 29
mutating requests blocked and zero clicks.

Discovery and fresh viewer preflight now extract current-price nodes from
inside `PCM-epList_status_point` (including a node that also carries js_point).
Exactly one positive integer current price plus the sole point access marker
maps to paid. Old prices and campaign labels are not price evidence. Multiple,
empty, zero, negative and malformed current prices remain unknown and never
fall back to the wrapper text. If there is no current-price node, the existing
exact positive-integer whole-label form remains supported. Conflicting access
markers still fail closed. No current or old price amount is stored in Catalog.

Piccoma Policy now returns reason `paid` for paid Sources, still ineligible
with no strategy, quota resource or consumption. The existing generic inventory
projection therefore counts pending Items as 有償未取得. Active manual grants
remain quota/direct under their existing proof; point badges create no grants.
Completed/external/skipped status retains precedence. There is no purchase,
point/ticket consumption, schema migration, CLI/config or shared projection
change in this follow-up. Rerun Full or Incremental Discovery and reload the
GUI after restarting it to refresh existing unknown Sources. Normal Catalog,
Watchlist, runtime settings and library are not modified by verification.

Production Full Discovery on an online-backup Catalog and copied matching
Watchlist verified 11191: 411 Sources = 5 free + 364 quota + 42 paid, with no
unknown. Inventory counts are 25 completed, 7 direct, 337 pending quota and
42 有償未取得. Product 28600's 44 campaign-price Sources likewise become paid;
all are already completed, so its pending paid count stays zero. The selected
Planner admits only 11 active manual grants across the two keys, all direct
and non-consuming. There were zero viewer requests/clicks and all 63 mutating
requests were blocked. Selected operational Source/Item state was unchanged
before/after; only the owned Page closed. These are snapshot counts, not rules.
Sanitized evidence and scripts are ignored under `output/piccoma-paid-20261025/`
(`evidence.json` for the initial structure and `verification/evidence.json` for
the production Discovery/GUI/Planner result).

Validation: 144 Discovery/Policy/Inventory Unit cases and 37 selected Discovery/
entry/Batch browser Integration cases passed (181 total, zero skipped), including
Full/Incremental unknown-to-paid refresh, promotional/old-price separation,
duplicate/invalid price rejection, paid inventory counts and no paid viewer
entry. Ruff (`src tests`) and scoped diff checks pass. Full repository and
standalone Research tests were not run for this site-local follow-up; consuming
live entry is outside the implementation. The shared projection already maps
reason `paid`, so no new Core behavior or `note/00_core.md` update is needed
for the point-price follow-up itself.

## 待てば¥0 / ¥0＋ / 爆読み quota inventory (2026-10-25)

Discovery recognizes exactly `{waitfree}`, `{waitfree, zeroPlus}` and
`{waitfree, bingefree}` across the status wrapper and descendants (all marker
names use the `PCM-epList_status_` prefix) as quota, never unconditional free.
The latter two were observed on products 15876 and 28600 respectively. A
campaign annotation such as `エントリーしたら還元!` does not change that marker
classification or prove a grant. Standalone auxiliary badges, unobserved
three-marker combinations and conflicting/unknown markers remain unknown.
The existing manual-unlock badge/countdown is still the only grant evidence.

The inventory `pending_quota` flag is display-only and does not itself
authorize execution. Normal Batch admits otherwise-eligible quota through
`piccoma_ticket_auto` and uses waitfree, ¥0＋ or binge-free after fresh
site-owned checks. There is no Piccoma-only CLI flag or GUI checkbox.
Grant-only uses the separate
`work_ticket` (waitfree / ¥0＋) and `binge_ticket` (binge-free) are distinct
grant-only resources. `all` checks both together per Work and executes them
in that order there, replanning/refreshing after earlier entry attempts; each pass is resource-bound, and multiple episodes are allowed subject
to stock, selection and the normal `--limit`. Grants are confirmed without
Capture, packaging or Item completion. Unknown,
stale or ambiguous state fails closed, and an uncertain affirmative action is
not retried. Completed/external/skipped Items retain precedence; unavailable
and malformed state do not become quota. Rerun ordinary Full or Incremental
Discovery to refresh previously unknown ¥0＋ sources. No manual DB backfill is
needed.

Bounded shared-CDP inspection confirmed complete lists (15876: 168 rows,
28600: 432 rows), blocking every mutating request with zero clicks. Production
Full Discovery then refreshed both keys in an online-backup Catalog and an
explicit copied matching Watchlist. The resulting read-only GUI projection and
selected-key Planner agree: 15876 has 3 free/165 quota Sources and Item counts
141 completed, 18 direct, 9 pending quota, 0 unknown; 28600 has 31 free/357
quota/44 unknown Sources and Item counts 373 completed, 4 direct, 55 pending
quota, 0 unknown. At that quota-only checkpoint the 44 point-priced campaign
badges on 28600 were unknown and already completed. The point-price follow-up
above now recognizes their current-price structure as paid; Item status stays
completed and they do not inflate 有償未取得.

All 22 planned candidates are existing manual grants, non-consuming direct
with no named resource. No viewer request, click, capture, checkout or Batch
execution occurred; 52 mutating requests were blocked. Selected operational
Source/Item rows were checked unchanged before/after. Only owned Pages closed.
Counts are this verification snapshot, not constants. Sanitized scripts/evidence
are ignored under `output/piccoma-diagnose-15876/` and
`output/piccoma-quota-20261025/` (`verification/evidence.json` contains the
production result). Normal Catalog, Watchlist, runtime settings and library
are unchanged. See `note/00_core.md` for the additive inventory flag contract.

Targeted validation: 131 Discovery/Policy/Inventory Unit cases, 18 Discovery
browser Integration cases and 16 entry/Batch browser cases pass with zero
skipped. Coverage includes all three badge sets, ambiguous/conflicting marker
rejection, Full/Incremental refresh and grant clearing, completed-item retention,
GUI quota counts, active-grant direct classification and unavailable/expired
state. The Planner still omits ungranted quota; fresh zeroPlus/bingefree
preflight refuses viewer entry. Global Ruff and scoped diff checks pass.

A full-suite attempt was started for the shared decision-field change, then
stopped during unrelated site browser modules after reassessing the bounded
default-false display extension. It is incomplete and is not reported as a
full-suite pass. The isolated ComicFUZ module passed 69 cases; partial broad
runs observed no failures. Standalone Research and consuming live entry are
not required for this classification/projection change and were not performed.
The completed 165 targeted/affected cases and non-consuming two-product live
copy verification above are the acceptance evidence.

## Shared work-key scope inventory (2026-10-22)

Piccoma Discovery exposes complete product-listing identity/position evidence
after a successful Full traversal. That evidence is distinct from free, paid,
wait-free, or manual grant state. Successful Discovery automatically reflects
its key's classified acquisition flags; Incremental enables observed rows and
failures keep prior flags. `watch scope-sync` is optional strict maintenance.
Batch uses current flags without its marker, permits provisional numbering,
and does not resolve boundaries online. No paid, ticket, quota, or live-site action
was performed for this shared change.

Current shared simplification (2026-10-24): GUI/Batch/audit/renumber use current
acquisition flags and key order directly, with archive_order applied at ZIP naming.
No sync stamp or complete-listing proof gates ordinary operation or final renumber;
intermediate numbers may be provisional. Explicit scope-sync remains for deletions
and repair. DB stays v7 and no JSON fields are added. File/identity safeguards and
site-specific access/capture behavior are retained; no new live claim is made.

Updated: 2026-10-23. Phases 01-05 remain accepted. Phase 06-B's source-derived PNG replay and Phase 06-C's bounded p1-only JPEG coefficient feasibility work are historical accepted checkpoints. For the 1:1 display profiles, Phase 06-D defaults verified replay pixels to lossless WebP, retaining native PNG if encoding/round-trip proof fails and Core PNG if native provenance is unavailable. Phase 06-D code review and independent live Tester both passed with BLOCKING 0. Local Piccoma tests passed 99, packaging tests 26, and Ruff/diff checks passed; the full suite was not rerun after final site-local adjustments. The current two-product live route verified all 39 WebP pages through ZIP and Catalog completion. Phase 07 Stage A/B passed independent review. Stage C's interleaved manual comparison, 24-page Batch END/ZIP/Catalog run, and fresh per-page manifest audit passed; final Stage C Reviewer review passed with BLOCKING 0. Evidence and limits are in the [Phase 07 live profile](../research/piccoma-performance/PHASE07_PROFILE.md) and [Tester report](../research/piccoma-performance/PHASE07_TESTER.md).



## 1441x2048 scaled canvas support (2026-10-23)

Item/Source 37006 (`11191:6182143`, 第97話 転移トラップ (4)) failed
before p1 with `Piccoma canvas does not match the supported viewport`.
Failure metrics `9337330f11ce498c8a6ed25e9aa8e38a` and its wait-time diagnostics
show a stable 1441x2048 backing, display 844.3333740234375x1200, frame
[530, 0, 844, 1200], and canvas left offset -0.33331298828125 at the supported
1904x1200 viewport and near-1 DPR. This backing/display pair was absent from
the two earlier scaled profiles. Its complete 1192-event trace also exceeds
the former 1152-event per-target limit.

Scaled capture includes the exact backing/grid pair:
1441x2048, 29x41 (1189 draws plus context creation and two backing resets).
It requires display 844+1/3 by 1200 (width tolerance 1/64 CSS px, height
0.01 CSS px), frame 844x1200, top
offset 0 and the existing discrete left offsets 0 or -1/3. The 1125x1600 and
1350x1920 profiles retain their previous 843.046875x1199 presentation,
843x1200 frame and +0.5 top offset. Other backing sizes require the bounded actual-frame protocol above;
this dedicated profile's presentation remains strict. This profile introduced a 1192-event
target budget; current capacity is 2169 for the separately verified 1884x2819
profile above. Global/retained/transport/traversal/source and timeout budgets
are unchanged. Overflow still discards heavy proof and fails closed. A single
extra paint operation fails the exact operation-count proof on this profile.

The new profile requires the existing four-node scaled paint roles/styles
with 844px ancestors. Its observed roughly 1/3 CSS-pixel right overhang is
bounded by the exact profile widths plus the 1/64 CSS px width tolerance; this
does not claim covering-white compositing. Complete source/destination grids,
fractional draw arguments, one source/load generation, unique baseline JPEG
response, stable paint/target/raw geometry and exact lossless RGBA round-trip
remain mandatory. Output preserves the full 1441x2048 native RGBA pixels as
lossless WebP, or verified native PNG on encoder failure. Missing or invalid
native proof and Core timeout fallback stop before a display screenshot for
this new profile. Existing ordinary/scaled/overscan contracts are unchanged.
There is no CLI, config, Core, Batch, access, pacing or schema change, so
`note/00_core.md` needs no update. Use the normal `batch run --site piccoma`
command; normal Catalog state was left untouched by verification.

A bounded diagnostic rechecked current direct access (an existing manual
unlock, without an acquisition action), validated all 13 unique complete
graphs and source JPEGs (19,767,041 bytes), and reached explicit END. At DPR 1
all 13 display rects were [530, 0, 844.328125, 1200]. Production Batch in an
online-backup Catalog then completed p1..p13 and END (CrawlRun 14044).
The retained prepackage manifest and 13,300,229-byte ZIP passed full decode,
ordered/unique member hashes, CRC, native-only metadata, Artifact hash/size,
and isolated Catalog completion checks. All members are single-frame
1441x2048 VP8L, with alpha preserved and no native/encoding fallback.
Normal Item/Source/run/artifact records were checked unchanged. Metrics
`daeb50edc3be4f42934d5ac26b7f156b` show one completion and zero failure,
retry, 403/429/5xx, challenge or CAPTCHA. p1/p7/p13 were visually checked for
missing tiles and viewer chrome. This is production replay/packaging evidence,
not independent live raw-canvas pixel equality. Other episodes/layouts remain
unverified. Evidence/scripts stay ignored under
`work/piccoma/37006-1441px-20261023/`; no real-site fixture or secret is committed.

Validation: targeted new-profile tests passed 36 (0 skipped), plus the
1193-event overflow browser case passed separately (1 passed). The affected
native Unit, adapter/browser Integration and packaging suites passed 1081
tests (0 failed, 0 skipped, 340.67s; five existing asyncio deprecation warnings).
Global Ruff and scoped diff checks passed. Synthetic browser QA
compares every RGBA byte against an independent 1:1 rendering of the artificial
fixture, including native PNG encoding fallback. Full repository and separate
Discovery/Policy/Research suites are not required for this site-local capture
change. Initial targeted tests hit four Windows Temp permission setup errors;
the complete targeted rerun passed using workspace-local `--basetemp`.

## Bounded ordinary-width native capture (2026-10-14)

Current ordinary native admission covers integer widths 757..844 at height
1200, within the width envelope measured on live pages. Width selects a
candidate 16x24 or 17x24 grid using 50px cells; it never proves source identity
or authorizes output alone. Every page must still prove the complete unique
source and destination grids, exactly three setup events plus 384/408 draws,
fractional source-height arguments and exact partial-column dimensions, one
source image object/URL/load generation, a unique matching baseline 4:4:4 JPEG
response, covering-white paint, target/source continuity and unchanged raw
geometry. Missing/ambiguous/reset/unobserved state remains rejected. The replay
and lossless RGB WebP/native PNG encoding contracts are unchanged.

This replaces the ordinary fixed-size admission restriction that repeatedly
failed on new widths. The pre-existing discrete profiles retain their
existing tolerances and paint contracts; the existing scaled profiles and
the special 763px overscan/alpha profile have not been generalized. Additional
ordinary widths must prove display dimensions equal backing dimensions within
0.01 CSS px, besides the existing in-frame/viewport/DPR/visibility checks.
Non-finite paint rectangles are rejected. Native admission outside the ordinary
757..844x1200 envelope, bounded actual-frame scaled protocol and dedicated
profiles remains unavailable. This is a bounded protocol proof, not automatic registration
or source attribution by dimensions. No resize/crop/resampling, looser output
dimension check, retry, timeout, access, pacing, schema, CLI or configuration
change was introduced. Source-read and trace/response bounds remain unchanged.
Additional ordinary widths require verified native capture. Unavailable or
late-invalidated source/paint proof stops before screenshot fallback, and the
adapter's `get_capture_targets` refuses Core fallback after unavailability or
timeout as well. Native PNG on WebP encoding failure remains allowed because
those pixels retain complete native proof. Previously registered ordinary
widths retain their guarded Core PNG fallback; the overscan exception remains
native-only. Core is unchanged, so `note/00_core.md` needs no update.

Item/Source 26806 (`13590:670208`, 第23話 (2)) saved no pages before failure.
Metrics `e6411cdaedcd438eb700ac8fe4e05006` show fallback
`target_canvas_identity_or_dimensions`, expected 757x1200, actual Core PNG
758x1200, and zero retries/403/429/5xx/challenge/CAPTCHA. The former size table
rejected 757px before native replay; screenshot bounds rounded fractional
coordinates outward. A bounded live probe validated all 16 pages and END:
each canvas/frame was [573.5, 0, 757, 1200], viewport [1904, 1200, 1],
inFrame=true, with 384 draws plus three setup events, one validated JPEG/load
generation and covering-white paint. The probe temporarily registered only
the candidate 757px grid in its own process, preserving every other production
validator, and changed no site DOM or bitmap. Real evidence establishes this
episode and earlier measured widths, not live coverage of every integer width.
All 88 ordinary integer widths are covered by synthetic complete-grid tests.

The pre-fix Unit/browser cases for 757/775/800/801 all failed (8 failures).
After the change, 342 focused Unit/browser cases passed (0 skipped, 37.71s).
They cover all ordinary widths, both sides of the 800/801 column-count boundary,
strict new-width 1:1 paint versus existing tolerances, non-finite rectangles,
source/grid/generation rejection, native RGB/metadata/six fresh trace snapshots,
and rejection of unproven paint. Before the final native-only fallback guard,
889 affected Unit/browser Integration cases passed (0 skipped, 281.67s).
After that guard, 20 targeted browser cases passed (0 skipped, 61.47s), covering
Core unavailable/timeout rejection, late proof invalidation, native-only source
failure, successful native RGB, and permitted verified native PNG encoding
fallback. The final affected suite passed 893 Unit/browser Integration cases (0 failed,
0 skipped, 290.51s; five existing asyncio deprecation warnings). Packaging
Unit tests passed 26 (0 skipped, 0.51s). Full repository and separate Discovery,
Policy and Research suites were not run because this change is confined to the
site-local native profile, proof and fallback contracts. Global Ruff/scoped
diff checks passed. No external-site CI dependency or real-site fixture was
added. Synthetic coverage establishes the bounded protocol contract; real-site
coverage remains the episodes and reader/account setup explicitly recorded.

Final normal CLI Batch with the native-only guard passed all 16 pages and END
in a fresh online-backup Catalog (CrawlRun 10352, ZIP 7,122,251 bytes). All
members are ordered, unique, single-frame 757x1200 VP8L with verified-white
native capture and zero native/encoding fallback. Full decode, CRC, manifest
fingerprints, Artifact SHA-256/size and completion checks passed. Normal Catalog
Item/Source/runs/artifacts remained unchanged. Metrics
`efe9f8938da74cf682a9631e16fed4f9` record one completion and zero failures,
retries, 403/429/5xx, challenge or CAPTCHA. Every page member is byte-identical
to the successful pre-guard Batch, confirming unchanged successful output.

Independent final p1 capture is byte-identical to ZIP p1. Only after production
capture, the same original tainted canvas was aligned at integer coordinates
against its proven white background on the owned QA Page. Canvas generation
remained unchanged; all RGB pixels match the independent 757x1200 screenshot
(zero different pixels/channel delta). Production does not use this QA DOM
alignment or modify the canvas bitmap. Ignored evidence/scripts:
`work/piccoma/26806-grid-family-20261014/` (final verification under `final/`).

## 773px native grid support (2026-10-14)

Item/Source 26770 (`13590:670280`, 第41話 (2)) failed before saving p1.
Metrics `f079a2ebc32247609e5253f69ca6feec` and diagnostics show native fallback
`target_canvas_identity_or_dimensions`, expected 773x1200, actual Core Locator
PNG 774x1200, and no retries/403/429/5xx/challenge/CAPTCHA. This repeats the
dimension-table coverage problem seen at 777px: 773x1200 was not registered,
so native proof stopped before replay. Subsequent live evidence shows canvas
and frame both [565.5, 0, 773, 1200]. The fallback screenshot rounds fractional
Locator bounds outward, adding one pixel. The pre-fix artificial browser case
reproduced this failure; no saved page or artifact was accepted.

The earlier 773px checkpoint registered 773x1200 -> 16 columns x 24 rows,
384 draws plus three setup events, alongside the existing observed dimensions.
Ordinary 1:1 geometry and covering-white native RGB replay apply: validated
lossless WebP by default and same-pixel native PNG on encoding/round-trip
failure. Complete unique source/destination grids, the final 23px column,
fractional source-height arguments, exact source JPEG/object/load generation,
paint/style/overlap proof, continuity, raw geometry equality and output format
checks remain mandatory. The ordinary 64,000,000-byte source-read budget is
unchanged. The former rejection of neighboring widths 772/774 is superseded
by the bounded ordinary-width proof above; height 1199 remains unsupported. No screenshot crop/resizing, dimension tolerance expansion,
automatic size registration, new configuration, extra retry or timeout change
was introduced. Core/Batch/CLI/access/pacing/max_pages/END and the overscan/scaled
profiles are unchanged; `note/00_core.md` needs no update.

A bounded live probe validated all 16 pages and END. All were ordinary
773x1200 at [565.5, 0, 773, 1200], with matching frame, inFrame=true, viewport
[1904, 1200, 1], complete 16x24 grid, one validated baseline JPEG/load generation,
and covering-white paint. The probe registered only the candidate 773px grid
in its own Python process, retaining all other production validators, and
changed no viewer DOM, bitmap or production files.

Corrected normal CLI Batch in an online-backup Catalog completed all 16 pages,
explicit END and ZIP (CrawlRun 10314, 7,547,795 bytes). All 16 ordered unique
members fully decode as single-frame 773x1200 VP8L, using verified-white native
capture with no native/encoding fallback. CRC, manifest fingerprints, Artifact
hash/size, completed status and normal Catalog Item/Source/runs/artifacts
preservation passed. Metrics `8e9837d8eac44d30ae7c43745510ecc2` record one
completion and zero failures/retries/403/429/5xx/challenge/CAPTCHA. Independent
production p1 capture is byte-identical to ZIP p1. After capture only, the same
original tainted canvas was aligned to integer coordinates against white for
QA: its generation stayed unchanged and every RGB pixel matched the independent
773x1200 screenshot. This alignment changes only the owned QA Page; production
capture does not resize, crop or repaint the viewer. Ignored evidence/scripts:
`work/piccoma/26770-773px-20261014/`.

The two pre-fix Unit/browser regression cases failed. After the fix, 31 focused
cases passed (0 skipped, 4.20s). All 688 affected Piccoma Unit/browser Integration
cases passed (0 failed, 0 skipped, 265.56s; five existing asyncio deprecation
warnings). Global Ruff and scoped diff checks passed. Existing grid/generation
rejection and native
browser RGB/metadata/fractional-coordinate cases were extended, without adding
duplicate test functions. Full repository, separate Discovery/Policy/Research
and packaging Unit suites are not required for this site-local table addition;
their code/contracts are unchanged. Live evidence covers this episode only.
The fixed-size limitation of this checkpoint is superseded by the current
bounded ordinary-width contract above. Missing native proof still uses the
existing guarded PNG fallback, which rejects a rounded dimension mismatch.

## 777px native grid support (2026-10-14)

Item/Source 26758 (`13590:670301`, 第47話 (2)) stopped before saving p1.
Metrics `69cd0ed6234943d6ad9e84a8b96b3d7d` and diagnostics record native fallback
`target_canvas_identity_or_dimensions`, expected 777x1200, actual Core Locator
PNG 778x1200, and no retries/403/429/5xx/challenge/CAPTCHA. The exact 777px
backing size was missing from the explicit observed tile-grid table, so native
validation rejected it and the existing screenshot fallback ran. Subsequent
live evidence shows canvas and frame [563.5, 0, 777, 1200]; fractional Locator
bounds round the screenshot outward by one pixel. The artificial browser case
reproduced both the original fallback failure and this 778px screenshot.

The earlier 777px checkpoint registered 777x1200 -> 16 columns x 24 rows,
384 draws plus three setup events. This is an ordinary 1:1 display using the
existing verified covering-white native RGB replay and validated lossless
WebP, with same-pixel native PNG on encoding/round-trip failure. Complete
unique source/destination grids, partial final-column widths, fractional
source-height arguments, one exact source JPEG/object/load generation,
paint/style/overlap proof, target/source continuity and raw geometry equality
remain mandatory. The ordinary source-read budget remains 64,000,000 bytes.
No screenshot resize/crop, dimension-check relaxation, wider inferred size
range, new setting, extra retry or timeout extension was introduced. If native
proof is unavailable, the existing PNG fallback can still fail closed on
fractional bounds. The former rejection of neighboring widths 776/778 is
superseded by the bounded ordinary-width proof above; height 1199 is rejected. Overscan/scaled profiles,
Core/Batch/CLI/config/schema/access/pacing/max_pages/END are unchanged;
`note/00_core.md` needs no update.

A bounded live probe validated all 16 pages and explicit END. Every page is
777x1200 at [563.5, 0, 777, 1200], frame matches, inFrame=true, viewport
[1904, 1200, 1], complete 16x24 grid, unique validated baseline JPEG, and
covering-white paint path. The probe temporarily registered only the candidate
777px grid in its own Python process and retained all other production proof
checks; it did not change site DOM, rendering or production files.

Corrected normal CLI Batch in an online-backup Catalog completed all 16 pages
through END and ZIP (CrawlRun 10300, 6,490,189 bytes). All ordered unique members
decode as single-frame 777x1200 VP8L, with verified-white native capture and
zero native/encoding fallback. CRC, manifest fingerprints, Artifact hash/size,
completed status and normal Catalog Item/Source/runs/artifacts preservation
passed. Metrics `968e54fb7c5d47e6b284cacaa15c692d` record one completion and zero
failures/retries/403/429/5xx/challenge/CAPTCHA. Production p1 was independently
captured before QA-only alignment of the same original tainted canvas at
integer coordinates against white; its canvas generation stayed unchanged and
every RGB pixel matched the screenshot. Production p1 is byte-identical to
ZIP p1. Evidence/scripts/output are ignored under
`work/piccoma/26758-777px-20261014/` and contain no committed site fixtures.

Validation: the pre-fix 777px Unit/browser cases both failed; after the fix,
28 focused cases passed (0 skipped, 4.65s). All 667 affected Piccoma Unit/browser
Integration cases passed (0 failed, 0 skipped, 271.43s; five existing asyncio
deprecation warnings). Global Ruff and scoped diff checks passed.
The existing grid rejection cases now include 777px, and native browser QA
checks exact output RGB, six fresh trace snapshots, native metadata, fractional
Locator rounding and unchanged guide/forbidden-click behavior. Full repository,
separate Discovery/Policy/Research and packaging Unit suites are not required
by this site-local table addition; their code/contracts are unchanged and the
real standard packager was verified above. Live proof covers this episode;
other backing/display variants outside the bounded actual-frame protocol remain unsupported/unverified.

## 763px ordinary/overscan presentation selection (2026-10-14)

Item/Source 26710 (`13590:670402`) failed before saving p1. Diagnostics for
metrics `98387211023b4ad0ae0ba5c269e0aff6` contain three stable samples in
246.627ms: backing 763x1200, canvas and frame both [570.5, 0, 763, 1200],
loaded=true, inFrame=true, viewport [1904, 1200, 1]. The previous fix incorrectly
classified every 763px backing canvas as the overscan presentation below,
rejecting this ordinary 1:1 display. This is a deterministic classification
bug, rather than evidence of slow loading or a transient off-frame transition.

Current selection uses actual display/frame/paint proof, not backing width
alone. An in-frame 1:1 763x1200 page uses the ordinary geometry contract and
covering-white paint proof, with verified native RGB lossless WebP, same-pixel
PNG on encoding failure, and the existing guarded Core fallback when native
provenance is unavailable. Fractional Locator bounds can still add one pixel;
fallback dimensions are not normalized or cropped. The overscan presentation
still requires its exact geometry and four-node paint proof, retains native
RGBA, and forbids screenshot fallback (including Core's timeout/unavailable
capture route). Unknown overscan geometry and incomplete proof remain rejected.
Source/JPEG/grid/generation/raw geometry/encoding checks, retry bounds, access,
pacing, END and max_pages are unchanged. Core has no changes; `00_core.md` needs
no update. No new setting or CLI option is required.

A bounded diagnostic probe validated all 20 pages and END on this episode:
every page is ordinary 763x1200, has 384 draws plus three setup events, one
verified JPEG/load generation, and a white ancestor covering the canvas.
The probe only substituted Python readiness observations to traverse the old
gate; it did not modify the viewer DOM or bitmap. The corrected production
adapter then passed normal CLI Batch in an online-backup Catalog through all
20 pages, explicit END and ZIP (CrawlRun 10250, 8,027,687 bytes). All 20 ordered,
unique members are fully decoded 763x1200 VP8L with verified white and zero
native/encoding fallback; CRC, manifest fingerprints, Artifact hash/size and
normal Catalog Item/Source/runs/artifacts preservation passed. Metrics
`2a4fcd75d97f4b57ac9f7855dc39cc4c` record one completion, zero failures,
retries, 403/429/5xx, challenge or CAPTCHA.

Independent live p1 QA captured production output first, then placed the same
original tainted canvas at integer coordinates against its verified white
background on the owned probe Page. Canvas generation remained unchanged;
every RGB pixel matches the independent 763x1200 screenshot, and the production
WebP is byte-identical to ZIP p1. It was visually checked without missing
tiles or viewer chrome. DOM alignment was confined to post-capture QA; no
production resize, resampling or screenshot-bound changes were introduced.
Ignored evidence/scripts: `work/piccoma/26710-763px-normal-20261014/`.

Validation: all 646 affected Piccoma Unit/browser Integration cases passed.
The initial combined selection passed 671 and failed one packaging case because
the deeply nested workspace basetemp exceeded Windows path limits (259.90s).
Rerunning all 26 unchanged packaging tests with a short workspace basetemp
passed (0.27s). Thus all 672 distinct affected cases passed, zero skipped.
The focused 9-case selection also passed. Existing cases now cover ordinary
763px native RGB output and accepted fallback targets, exact white proof,
while retaining overscan RGBA/PNG and Core timeout/unavailability rejection.
Initial default temp/cache permission errors were avoided with a writable
workspace basetemp and no pytest cache provider; no production packaging code
was changed. Global Ruff and scoped diff checks passed. Full repository,
separate Discovery/Policy and Research suites were not run because their
contracts are unchanged by this site-local classification fix. Live proof
covers this episode and the separately verified overscan presentation below;
other unobserved display variants/browser/account states remain unverified.

## 763px native-only capture support (2026-10-14)

The Item 26631 failure below is now handled by an explicit native-only profile.
A bounded live probe of `13590:670550` validated all 15 pages and END: p12
alone has backing 763x1200; all other pages are 764x1200. Each page has a
complete 16x24 grid, 384 draws and three setup events. The exact source image
object/load generation, unique JPEG response and baseline JPEG dimensions
passed the unchanged validators. The diagnostic probe changed only its Python
readiness observations to traverse p12; no site DOM or canvas pixels changed.

The overscan presentation accepts 763x1200 at display 764.265625x1202 within
0.01 CSS px, frame 764x1200, aligned left edges and canvas top=frame top-1.
Frame y must be zero within 0.01, its horizontal bounds remain inside the
1904x1200 viewport, and `inFrame=false` must match this measured presentation.
The ordinary finite DPR and all ancestor visibility checks still apply.
During an approved advance, this exact settled geometry may accumulate the
same three stable samples; an out-of-position 763px canvas still waits within
the existing deadline. Other overflow layouts outside the bounded actual-frame protocol remain unsupported.
No viewer resize, scroll, reflow, timeout extension or extra next click is used.

This profile requires a complete native proof to capture the full page rather
than the displayed crop. Its exact four-node paint path is CANVAS,
`PCM-viewer2_canvas_wrap`, `PCM-viewer2_zoomPageContent`,
`PCM-viewer2_zoomPageWrap`. All have matching position/1202px height; the canvas
is 764.265625px wide and the three ancestors are 764px wide. The first opaque
white node is index 3 and does not cover the canvas edge. The original strict
style/pseudo-element/transform/overlap checks are retained, with this measured
right-edge gap admitted only for this profile. The complete source-derived
763x1200 RGBA replay is preserved in lossless WebP, including alpha; no guessed
white matte, screenshot crop or resampling is applied. WebP encoding or RGBA
round-trip failure retains byte-identical native RGBA PNG. Missing/changed
source or paint proof stops before any screenshot fallback, including late
source ambiguity. The adapter's `get_capture_targets` also rejects this profile
if Core requests fallback after an adapter timeout or unavailable capture.
The source-read budget remains the ordinary 64,000,000 bytes; trace/response
bounds, generation continuity and post-capture raw geometry equality remain
mandatory. Core/Batch/CLI/config/schema/access/pacing/max-pages/END are unchanged;
`note/00_core.md` needs no update.

Live production capture of p12 passed the same source/paint/generation checks.
For independent QA after capture only, the same original tainted canvas was
moved into an isolated transparent 1:1 presentation on the owned probe Page.
No bitmap paint or resize occurred, and the native canvas generation stayed
unchanged. Alpha 252..255 and every 8-bit premultiplied RGBA value matched the
independent screenshot using round(channel*alpha/255). The screenshot's
unpremultiplied RGB differs by one in twelve grayscale pixels at alpha 252;
raw RGBA is not byte-identical, and production pixels were not normalized to
fit the comparison. The first QA setup also retained the site's gray body and
layout constraints; it was replaced by this isolated presentation. Synthetic
browser QA, using the separate fixture canvas at 1:1, matches every RGBA byte.
p12 was visually checked without missing tiles or viewer chrome.

Normal CLI Batch in an online-backup Catalog completed all 15 pages and END
(CrawlRun 10101). The 6,833,926-byte ZIP passed ordered unique membership,
full VP8L decode, CRC, manifest fingerprints and Artifact SHA-256/size. p12 is
763x1200 with preserved alpha, all others 764x1200 with verified white; all are
native lossless WebP without fallback. The first eleven members are byte-equal
to the original failed run; p12 equals the independently checked production
probe output. Normal Item/Source, failed runs and artifacts were checked
unchanged. Metrics `7a0ddca2cea04af1b9f5561df41d6ddc` record one completion
and zero failures/retries/403/429/5xx/challenge/CAPTCHA. Evidence/scripts are
ignored under `work/piccoma/26631-763px-20261014/`.

At the 26631 checkpoint, 669 affected Unit/browser Integration/packaging tests passed,
0 failed, 0 skipped (249.52s; five existing asyncio deprecation warnings).
The focused selection passed 455. Extended existing cases cover exact grid
and gap/source/generation rejection, neighboring unsupported sizes, strict
paint paths, DPR/offset geometry, bounded transition settlement, full native
RGBA WebP/PNG, no screenshot on unavailable or late-invalidated native proof,
and unchanged original/high-resolution profiles. Global Ruff and scoped diff
checks passed. Full repository, separate Discovery/Policy and Research suites
were not run because the change is site-local and their contracts did not
change. Live verification covers this episode/presentation only, not other
unobserved 763px display variants or every browser/account/reader state.

After that affected run, the final Core-fallback guard was added and verified
with four targeted browser Integration cases (4 passed, 0 skipped, 21.50s):
Core handling adapter unavailability/timeout saves no screenshot or page, and
both existing free/manual-grant Batch success paths still pass. The 669-case
selection and live success path were not repeated after this fallback-only
guard; successful direct capture does not call `get_capture_targets`. Final
Ruff and scoped diff checks passed.

## 763px page display geometry failure (2026-10-14)

Item/Source 26631 (`13590:670550`, 第109話 (1) of 暁のヨナ) saved
p1..p11 at 764x1200, then failed while waiting for p12. Its retained
`piccoma_body_wait_failure` records 85 observations over 10,016.920 ms,
requested p12, expected cursor p11 and an approved advance from 11.
The first observation at 15.003 ms has loaded/visible p12 with backing
763x1200 and display rect [-204, -1, 764.265625, 1202]. The last eight
observations, 9,080.945..9,916.499 ms, have rect
[570, -1, 764.265625, 1202], frame [570, 0, 764, 1200], viewport
[1904, 1200, 1], loaded=true, inFrame=false and stability count zero.
Horizontal position returned to the frame; the displayed canvas still extended
one CSS pixel above and below it. This violates the current in-frame gate and
ordinary 1:1 backing/display/frame geometry contract. The new bounded wait
therefore correctly exhausted its existing deadline; this is not the former
242ms early rejection. The trace does not show every intermediate observation
or establish what happened after the timeout.

At the failure checkpoint, the 763x1200 backing/grid was absent from the
native whitelist and an existing test explicitly rejected it. Adding a size
entry alone would not address its display/frame mismatch. Subsequent live
validation established the explicit native-only profile described above. The
initial investigation changed documentation only; the current implementation
retains all general geometry gates and makes no renderer/timeout changes.

Metrics `30e0cad691eb471d8d71d7d45608c9ba` show 65 completions before this
candidate failed. Its requests had no 5xx; the batch's single 504 belonged to
Item 26605's `analytics.tiktok.com` ping, not this candidate. No 403/429,
challenge, CAPTCHA or retries were recorded for the batch. Evidence is in
`output/batch/piccoma/item-26631-source-26631-20261014T150909610686+0900-b1ff41ed72d049d893de902dff7d2129/diagnostics/metadata.json`
and its retained manifest. This was recorded-evidence/code inspection only:
README/note updated; no new tests, full suite, Research or live probe run.
Core implementation is unchanged, so `note/00_core.md` needs no update.

## Ordinary-size transition settlement (2026-10-14)

The natural Item 26535 failure below established that an approved p1-to-p2
transition counted a loaded 764x1200 canvas at x=-204 as stable three times
while its frame began at x=570, then rejected it after 242.033 ms.
Current `_wait_for_body_ready` excludes out-of-frame samples during every
already requested sequential body-page advance, except the exact native-only
763px presentation described above.
The former scaled-only size predicate was removed; all other readiness gates
and capture validation remain unchanged. An unsupported off-frame sample resets stability. Capture starts only after
three consecutive unchanged, loaded, visible samples match supported frame
geometry (the native-only 763px exception is defined above). A permanent off-frame
page still stops at the existing 10-second page-change bound with retained
failure diagnostics. No extra next click, reload, Batch retry, new resolution,
timeout extension, tolerance relaxation or pacing change is introduced.
Initial normalization, backward navigation and unrequested cursor guards retain
their existing conditions. Core, source/paint/generation/output proof and
max-pages/same-content/END behavior are unchanged; `note/00_core.md` needs no
update. The failure-time diagnostic remains enabled.

The existing browser transition test now covers 764/842/844x1200 and
1350x1920/1125x1600, with the canvas initially one frame width plus 10px left
of its final position (exactly x=-204 for the 764px fixture). A 700ms pause
must settle successfully; a permanent pause must time out, preserve the
original failure-time diagnostics after later settlement, and recover with
one total next click. Before the production fix, six ordinary-size cases
failed and four scaled cases passed. After the fix, all ten targeted cases
passed (34.79s), preserving three valid stability samples before readiness.

Normal CLI Batch `--limit 1 --max-pages 20` in an online-backup Catalog
completed all 15 pages of `13590:670650` and explicit END (CrawlRun 10033).
Only the isolated copy reset the already Completed Item to Pending; the normal
Item, Source, failed/succeeded runs and artifacts were checked unchanged.
The retained prepackage manifest records native lossless WebP, verified white
backdrop and no fallback on every page. ZIP audit passed ordered membership,
15 unique fingerprints, full 764x1200 single-frame VP8L decode, CRC, and
Artifact SHA-256/size (6,737,679 bytes). All 15 members are byte-identical to
the user's successful retry archive; p1 also matches the original failed run.
This verifies unchanged output against a prior production capture, not an
independent live source-pixel observer or the exact original pause duration.
Metrics `78990a0401ab469ebd4108e0e917e8d9` recorded one completion and zero
failures/retries/403/429/5xx/challenge/CAPTCHA. Evidence/scripts are ignored
under `work/piccoma/26535-readiness-fix-20261014/`.

Final validation: 495 affected native-capture Unit and adapter browser
Integration tests passed, 0 failed, 0 skipped (221.95s; five existing asyncio
deprecation warnings). The focused transition selection passed 10 cases.
Global Ruff and scoped diff checks passed. Packaging, Discovery/Policy,
separate Research and full-repository suites were not rerun because their
contracts did not change; the isolated live Batch exercised normal packaging
and its retained manifest/ZIP/Catalog outputs were audited as described above.
Live verification covers this 15-page episode, not every timing condition or
other work; the recorded off-frame position was reproduced synthetically.

## Body-readiness failure diagnostics (2026-10-14)

Item/Source 26357 (`13590:3873051`, 第244話 (1) of 暁のヨナ) failed
after saving p1 as a 764x1200 native WebP. Metrics
`56b91b55c9fd4308bd21c6e30033f3d4` recorded 46 completed candidates then
this geometry error, without HTTP/challenge/retry failures. The failed run
9819 is preserved; user retry run 9820 completed all 15 pages and END.
The original diagnostics contain `detected_state=content`, which is the last
Runner state passed to diagnostics, not a fresh reading of the failing wait.
They did not retain the failing wait-time geometry, so its exact cause cannot
be proven retrospectively.

Three bounded, unmodified-adapter CDP probes captured p1/p2 and reached p3.
All succeeded, while snapshots observed the 764x1200 canvas temporarily
outside the [570, 0, 764, 1200] frame during p2/p3 transitions before settling.
This supports a transient-position hypothesis, not reproduction of the exact
reported failure. At the diagnostics-only checkpoint, the ordinary-size
readiness path could reject an off-frame canvas after three unchanged samples;
only the two enumerated scaled sizes excluded off-frame samples while waiting.
That checkpoint added diagnostics only; the subsequent readiness repair is
described above. Timeouts, retries, capture/source proof and pacing are unchanged.

The subsequent natural failure on Item/Source 26535 (`13590:670650`,
第156話 (1) of 暁のヨナ) supplied the missing wait-time evidence. Metrics
`e0d1d5f9b15c49099c452c183f35db4c` show 41 completions then this failure,
without 403/429/5xx/challenge/CAPTCHA/retry. After saving p1, the approved
p1-to-p2 wait recorded three samples at 12.434, 132.279 and 241.975 ms.
Each had active p2, loaded/visible 764x1200 canvas at [-204, 0, 764, 1200],
frame [570, 0, 764, 1200], viewport [1904, 1200, 1], and `inFrame=false`.
Stability counts were 1, 2 and 3; the geometry error propagated at 242.033 ms.
The backing size, viewport/DPR and reader mode match supported conditions.
The confirmed stopping mechanism is counting unchanged off-frame geometry as
ready, then rejecting it, before the existing 10-second wait expires. These
records do not prove when or whether this particular p2 later settled, and do
not retrospectively establish the exact cause of Item 26357's older failure.
The failure-time diagnostic is retained in
`output/batch/piccoma/item-26535-source-26535-20261014T133029724521+0900-d58f4e1a070247819ddb64f113f4796b/diagnostics/metadata.json`.
The initial investigation changed documentation only. The subsequent
implementation extends bounded in-frame readiness to ordinary-size pages as
described above; the geometry/capture gates have not been relaxed.

On an exception from body readiness, `collect_debug_metadata()` now exposes
`piccoma_body_wait_failure`, written through the existing Core diagnostics path
to `diagnostics/metadata.json` under
`adapter_debug.piccoma_body_wait_failure`. It records the requested page ID,
expected cursor at wait entry, preceding advance, exception type/message,
elapsed time, total sample count, the first sample and the last eight samples.
Samples reuse the existing reader snapshot: elapsed time, current page IDs,
viewport/DPR, frame rectangle, reader-mode counts and the requested/active
page rows with backing/display dimensions, loaded/in-frame flags, ancestor
visibility and consecutive stability count. No extra browser RPC, screenshot,
source response read, raw JPEG, signed source URL or authentication field is
added. A later settled diagnostics screenshot cannot replace these retained
failure-time values. Successful waits expose no new debug field; a new wait
clears the previous failure record. There is no new configuration or CLI flag.

Current synthetic browser regressions cover bounded ordinary/scaled waits,
settle the page after failure, verify the retained geometry reaches actual
metadata.json unchanged, check bounded sample retention and record clearing,
and verify exactly one next click. The diagnostic implementation captured the
natural Item 26535 failure described above. Core implementation is unchanged,
so `note/00_core.md` does not require synchronization. Local evidence is ignored
under `work/piccoma/26357-readiness-20261014/`.

Validation: the focused diagnostics/readiness selection passed 9 tests; the
final affected native-capture Unit and adapter browser Integration selection
passed 493 tests, 0 failed, 0 skipped (249.24s; five existing asyncio warnings).
Global Ruff and scoped diff checks passed. Packaging, Discovery/Policy,
separate Research and full-repository suites were not rerun because their
contracts did not change. No additional live failure verification was run
after this diagnostics-only change; synthetic tests exercise the retained
failure record through the existing diagnostics writer.
The initial Item 26535 investigation ran no new tests or live probes: it inspected
the recorded failure and unchanged readiness code, and updated documentation.

## 1125x1600 scaled canvas support (2026-10-14)

Item/Source 26144 is `15876:1222987`, 第2話 (1) of がっこうぐらし！.
Normal Batch metrics `591bcab12ed84ea0acb580e26c86a353` show 13 completed
candidates followed by a pre-p1 geometry failure on this candidate, with no
403/429/5xx/challenge/CAPTCHA/retry. Fresh normal CDP entry reproduced the
failure after the existing live access check; the requested canonical viewer
URL remained unchanged. The prior 1350x1920 left-offset fix alone cannot admit
this different backing size.

All 14 pages have 1125x1600 backing, a 23x32 grid (736 draws), and 739 trace
events including context creation and two backing resets. Each complete graph
and unique source JPEG passed the existing source/load-generation/context/grid
and baseline JPEG validators in a bounded diagnostic. Total source bytes were
14,872,508. Display rects are [530.1666870117188 or 530.5, 0.5,
843.0416870117188, 1199] within frame [530.5, 0, 843, 1200], viewport
1904x1200, DPR 1.0000000298023224. The existing strict scaled four-node paint
path validates for every page. The diagnostic reached explicit END.

Dedicated native replay profiles retain 1125x1600 (23x32 grid), 1350x1920
(27x39 grid), 1128x1600 (23x32), 1441x2048 (29x41), and 1884x2819
(38x57), with the additional display profiles described above. The first two
use the same observed
843.046875x1199 display profile (width tolerance 1/64 CSS px, height
0.01 CSS px), left
offsets 0 or -1/3 CSS px, frame 843x1200, and top offset +0.5. Size/grid pairs
remain explicit for these dedicated profiles; additional sizes use the bounded
actual-frame protocol above and never infer source attribution from dimensions.
Both preserve the replay's full RGBA pixels in validated lossless WebP, with
the original PNG encoding fallback and finite 128,000,000-byte scaled budget.
Source binding, exact fractional draws, paint path, generation, full round-trip,
raw geometry continuity, UNKNOWN/max-pages/same-content and END gates remain
required. Transition readiness uses the existing bounded in-frame wait for
both supported scaled sizes. No renderer resize, Core/Batch/CLI/config/schema,
access eligibility or pacing change is needed; `note/00_core.md` is unchanged.

Normal CLI Batch `--limit 1 --max-pages 20` with an online-backup Catalog
completed p1..p14 and explicit END (CrawlRun 9749). A diagnostic wrapper only
copied the manifest immediately before calling the standard packager.
The 9,454,758-byte ZIP contains 14 ordered, unique, single-frame 1125x1600
VP8L WebPs. All retained manifest entries record native replay, preserved
canvas alpha, lossless WebP, and no capture/encoding fallback. Full decode,
CRC, member/manifest fingerprints, Artifact SHA-256/size and isolated Catalog
completion passed. The original Item/Source, failed runs and artifacts were
checked unchanged. Metrics `7a5aa18ab78f41b3a3fabab13cc55fa9` record one
completion and zero failures/retries/403/429/5xx/challenge/CAPTCHA.
This is a production replay audit, not an independent live raw-canvas pixel
comparison. Other products/resolutions/browser layouts remain unverified.
Evidence is ignored under `work/piccoma/26144-geometry-20261014/`.

Validation: 515 passed, 0 failed, 0 skipped (209.36s; five existing asyncio
deprecation warnings), covering `test_piccoma_native_capture.py`,
`test_piccoma_adapter_browser.py` and `test_packaging.py`. Existing parameterized
cases now cover both scaled sizes: exact grid and gap rejection, nearby-size
rejection, paint roles/styles, DPR and left offsets, capture-time mutations,
finite source budgets, native WebP/PNG encoding fallback, bounded transitions,
and exact synthetic RGBA equality against independent browser rendering of the
fixture canvas. The post-capture QA reference is aligned at integer x=200 so
odd native widths do not round up and fixed controls do not overlap it; this
corrects the initial extended QA failures without changing production pixels.
Live p1/p7/p14 were visually checked for missing tiles and viewer chrome.
Global Ruff and scoped diff checks passed. Full repository, separate
Discovery/Policy and Research suites were not run: changes are site-local and
the affected capture/navigation/output contracts are covered above.

## Scaled-page left offset maintenance (2026-10-14)

Item/Source 25718 (`13565:664249`, LEVEL.261 バオウ・ザケルガ) stopped
before p1 with `Piccoma canvas does not match the supported viewport`.
Metrics `20e65b798f99422ba2fd84516c08ae2a` recorded no HTTP/challenge/retry
failure. A fresh CDP entry rechecked the active manual grant and reproduced
the geometry failure on the same `/web/viewer/s/` target.

All 20 pages retain the supported 1350x1920 backing and 1056-event trace.
At viewport 1904x1200, DPR 1.0000000298023224, the frame is
[530.5, 0, 843, 1200] and canvas display size is 843.0416870117188x1199.
Ten pages have x=530.5; ten have x=530.1666870117188. The latter offset
(-0.33331298828125 CSS px) failed the former strict left-edge match.
The existing width tolerance already accepts this measured display width.

For 1125x1600 and 1350x1920, the adapter accepts left offsets 0 and
-1/3 CSS px. Width tolerance is 1/64 CSS px; height and offset tolerances
remain 0.01 CSS px. It does not accept the
intervening range. In-frame/viewport/DPR, dimensions, top offset, paint path,
source binding, complete draw grid, generation, lossless RGBA output and exact
raw geometry equality during capture remain mandatory. No renderer resize,
crop, access acquisition, pacing or shared Core/Batch change is introduced;
`note/00_core.md` needs no update. Existing unknown layouts remain unsupported.

A bounded diagnostic traversed p1..p20 and END, capturing p1/p10/p20 through
the unchanged native replay/paint proof with a diagnostic-only offset gate.
After the production fix, normal CLI Batch `--limit 1 --max-pages 25` in an
online-backup Catalog completed all 20 pages and explicit END (CrawlRun 9735).
The 22,230,635-byte ZIP has 20 ordered, unique, single-frame 1350x1920 VP8L
WebPs; full decode, CRC, Artifact SHA-256/size and isolated completion passed.
p1/p10/p20 are byte-identical to the earlier diagnostic replay outputs.
The original Item/Source, failed runs and artifacts were checked unchanged.
Metrics `9337b9f654c94e4e9f2d110de461fbee` report one completion and zero
failures/retries/403/429/5xx/challenge/CAPTCHA. This is production replay
validation, not an independent live raw-canvas pixel comparison. Other episodes
and browser layouts were not live-tested. No final prepackage manifest was
retained. Evidence/scripts are ignored under `work/piccoma/25718-geometry-20261014/`.

Validation: 365 passed, 0 failed, 0 skipped (176.77s; five existing asyncio
deprecation warnings), covering `test_piccoma_native_capture.py`,
`test_piccoma_adapter_browser.py` and `test_packaging.py`. Regressions cover
both measured offsets, unknown offsets, the existing DPR boundary, and a
capture-time change between supported offsets. Synthetic native RGBA output
matches an independent 1:1 browser screenshot of the fixture canvas; the QA
presentation resets its left position after capture to avoid screenshot
rounding. Live p1/p10/p20 images were visually checked for missing tiles and
viewer chrome. An initial QA fixture failed because its fractional-position
screenshot added a column; that comparison setup was corrected without changing
production pixels. Global Ruff and scoped diff checks passed. Full repository,
separate Discovery/Policy and Research suites were not run because this is a
site-local geometry change with the affected capture/navigation/output tests run.

## Long high-resolution episode budgets (2026-10-13)

Item/Source 25978 is `13565:662546`, LEVEL.1 清麿、正義の味方,
with 42 body pages at the already supported 1350x1920 backing size.
The original normal Batch saved p1–p26 as native lossless WebP. A fresh bounded
probe reproduced p27 with `totalOverflow=true`, a retired empty trace, and
`trace_missing_or_overflow`: the document counter included already retired
pages plus prefetch. Clearing the heavy trace did not release its event budget.
Native capture became unavailable, and the scaled Locator PNG did not match
the backing size, producing the combined format/dimensions error. The existing
strict output-size gate correctly stopped this fallback.

The 32,768-event cap now bounds simultaneously buffered events. Every trace
retirement (completed capture, eviction, target overflow or global overflow)
subtracts that trace's actual event count before clearing it. Repeated retirement
releases zero additional capacity. The separate lifetime sequence and each
canvas's mutation generation remain monotonic. Actual simultaneous overflow
still retires all heavy traces, sets the sticky document overflow flag, and
keeps only lightweight mutation monitoring. No trace is truncated or revived.
The existing 1,152-event target cap, 16 retained canvases, 128 active traces,
8 MiB snapshot transport, traversal and source-attribution gates remain intact.

After that fix, replay saved p1–p30 and then p31 exhausted the ordinary
64,000,000-byte source-read budget: p1–p30 used 62,505,281 bytes and p31's
declared source length was 2,291,582 bytes. The validated 1350x1920 scaled
profile now has a finite 128,000,000-byte per-episode budget. The 1:1 profiles
retain 64,000,000 bytes. Per-source size remains 8,000,000 bytes, with the same
declared/actual-length checks, bounded body/replay timeouts and fail-closed
exhaustion behavior. These budgets cover source reads across the episode;
they do not retain that amount of image data in Python simultaneously.
Format/dimension errors now include the capture method, native-fallback reason,
expected backing size and actual output size/type, without source URLs.

Output remains verified lossless WebP with original native RGBA pixels. Access,
navigation, END, pacing, max-pages, same-content, Core/Batch/Catalog contracts
and CLI/config are unchanged. Existing failed outputs and the normal Catalog
are preserved; validation uses an isolated online-backup Catalog and output.
Evidence is ignored under `work/piccoma/25978-trace-budget-20261013/`.

Final validation: 257 native-capture Unit, browser-backed adapter Integration
and packaging tests passed, with zero skips (160.64s; five existing asyncio
deprecation warnings). Regression cases reuse capacity after more than one
lifetime cap of released events, retire twice, still accept a complete native
trace, and then trigger genuine simultaneous overflow and verify sticky
lightweight monitoring. Scaled cases prove native RGBA output after 64 MB and
fail closed at the 128 MB budget, including the diagnostic reason. Existing
pixel, eviction, generation, original-size, fallback, END and packaging cases
also passed. `ruff check src tests` and scoped `git diff --check` passed.
Full repository, Discovery/Policy and separate Research suites were not run
because those contracts were unchanged; all changed capture/output boundaries
ran. No independent agent or independent live raw-canvas pixel audit is claimed.

Normal CLI Batch in the dedicated Catalog completed all 42 pages and explicit
END, CrawlRun 9580, with a 52,113,477-byte ZIP. The retained prepackage manifest
confirms native RGBA lossless WebP and no fallback on every page. Audit checked
ordered manifest/ZIP membership, single-frame 1350x1920 VP8L decoding, 42 unique
hashes, CRC, Artifact SHA-256/size and isolated Catalog completion. All first 26
members are byte-identical to the original failed Batch's saved WebPs; the first
30 also match the fresh replay probe. Remaining pages have the production
per-capture source/trace/round-trip proof, without a separate pixel reference.
The 42 distinct observed JPEG responses total 87,537,514 bytes, within the new
scaled budget. Normal Item/Source fields and failed outputs remained unchanged.
Metrics `cd8ddd25fc4f46549dfc523a39f46add` and ignored `before.json`,
`capture.json`, `retained-manifest.json`, `audit.json`, `batch.log` and
`final-tests.log` record this bounded result. Episodes exceeding 128 MB or
missing native proof can still stop; scaled screenshot fallback remains subject
to exact backing-size validation.

## RGBA lossless WebP output (2026-10-13)

The 1350x1920 scaled profile now prefers lossless WebP while preserving every
RGBA byte of the verified replay, including alpha and RGB beneath alpha zero.
`encode_lossless_webp` and its PNG-fallback wrapper take site-local
`preserve_alpha=True` for this profile. Pillow encodes RGBA with lossless method 4
and `exact=True`, then the decoder's complete RGBA stream must equal the input.
The container must still be one valid VP8L chunk with the expected dimensions,
version and no additional chunks; alpha is admitted explicitly. The default
RGB path retains its original no-alpha container check and exact RGB proof.
Generic Piccoma result validation accepts both proven RGB and RGBA lossless
VP8L payloads, continuing to reject lossy, animated, malformed or wrong-size data.

Successful scaled output is `native_tile_replay_lossless_webp`, image/webp,
lossless=true, source_native=true, source_mime=image/jpeg, and
source_backdrop=canvas_alpha_preserved. No white matte, resizing or RGB-only
conversion is applied. Codec failure or any RGBA round-trip mismatch retains
the original byte-identical RGBA PNG and records the encoding-fallback reason.
Unknown source/paint/generation states still fail closed under the existing gates.

The first normal Batch attempt captured two WebPs, then stopped during the
third page transition. A bounded follow-up observed active p7's otherwise
correct scaled canvas at x=-322.5, outside the x=530.5 frame, before it settled
to the supported position. A page can be marked current for three unchanged
samples before its movement begins. During any already requested sequential
body-page transition, `_wait_for_body` now excludes out-of-frame canvases
from readiness and waits within its existing deadline. It still requires three
stable, in-frame samples and the full strict geometry proof. No extra clicks,
timeout extension or dimension tolerance was introduced. A permanent off-frame
canvas times out; capture never starts there. This is observed transition
settlement, not an encoder or source mapping failure.

Core, access eligibility, manual-grant semantics, pacing, output schema, CLI,
max-pages and same-content guards remain unchanged. Shared `note/00_core.md`
needs no synchronization. Evidence for this update is ignored under
`work/piccoma/rgba-webp-20261013/`; original saved PNG archives and the user's
normal Catalog remain intact. Existing completed Items are reset only in the
dedicated test Catalog to exercise the exact target again.


Final validation: 255 passed / 0 failed / 0 skipped (160.54s, six existing
asyncio deprecation warnings): `tests/unit/test_piccoma_native_capture.py`,
`tests/integration/test_piccoma_adapter_browser.py`, and
`tests/unit/test_packaging.py`, using the short workspace-local basetemp
`output/p13f`. Focused WebP/scaled cases passed 18. Tests cover partial alpha,
RGB hidden under alpha zero, deliberate corruption of each RGBA channel,
byte-preserved PNG fallback on codec/proof failure, the old RGB/native paths,
exact independent browser RGBA comparison, bounded delayed/permanent off-frame
transitions with exactly one click, and packaging. An initial fixture assumed
WebP always decodes as mode RGBA; it was corrected to compare converted RGBA
pixels, since an entirely opaque lossless WebP may decode as RGB. Full repository,
Discovery/Policy and separate Research suites were not rerun because their
contracts did not change; all capture/format/navigation/output boundaries ran.
Global Ruff and diff checks passed. No tests were skipped.

Normal CLI Batch in the dedicated Catalog completed 13565:664316, all 22 pages,
END, CrawlRun 9465 and one all-WebP ZIP. All 22 decoded 1350x1920 RGBA streams
exactly equal the prior validated PNG archive's RGBA streams, including alpha.
Every member is a simple alpha-bearing VP8L image. CRC, ordered filenames,
decoded dimensions, Artifact SHA-256/size and the original Item's unchanged
Completed state/completion time passed. The ZIP decreased from 54,220,125 to
25,194,328 bytes (53.53%); summed page payloads decreased from 54,385,410 to
25,189,334 bytes. This is a measured comparison for this episode only.
Metrics `068cc88861e349d49e3462e764519bc6` recorded one completion, zero failures,
retry/403/429/5xx/challenge/CAPTCHA. Evidence: `final-affected-tests.log`,
`final-targeted.log`, `capture-probe.json`, `final-batch.log` and `zip-audit.json`
in the ignored directory above. The failed pre-settlement-fix run remains in
the isolated Catalog. No retained final manifest or independent live raw-canvas
RGBA readback is claimed; the reference is the previously validated PNG replay.
Other high-resolution routes and external readers beyond Pillow/browser/ZIP
validation were not tested.

## High-resolution scaled canvas maintenance (2026-10-13)

Item/Source 25656 is `13565:664316`, LEVEL.323 最終話 ガッシュからの手紙.
The normal Batch completed 21 preceding candidates, then three attempts stopped
before p1 capture with `Piccoma canvas does not match the supported viewport`.
The posted Kadocomi log was an older run; local Piccoma metrics and diagnostics
identified this separate failure. Fresh ordinary entry checked an already active
manual grant and the same `/web/viewer/s/13565/664316` route. No access acquisition
or resource consumption was performed; quota remains quota, not free.

All 22 body pages use a 1350x1920 backing canvas displayed at exactly
843.046875x1199, inside an 843x1200 frame at the supported 1904x1200 viewport.
This original observation has aligned canvas/frame left edges; the current
profile also accepts the observed -1/3 CSS-pixel left offset described above.
Canvas top remains frame top + 0.5. The former 1:1 geometry rule rejected
this downscaled presentation. The current strict profile requires these
measured dimensions/offsets, existing in-frame/viewport/DPR and
ancestor visibility proof, and exact raw geometry equality throughout capture.
It returns the backing size for output; no crop, display screenshot, forced
canvas resize, or reflow is used by production capture.

Each page has exactly 1056 trace events: context creation, two backing resets,
and a complete 27x39 grid of 1053 image draws. The final destination row is 20px;
the exact source heights are 50.01 or 20.01. Source object/URL/load-generation,
unique first-party baseline JPEG response, exact context/draw arguments and
complete unique source/destination grids remain mandatory. Dedicated scaled
native profiles retain this 1350x1920 grid and the separately verified
1125x1600, 1128x1600, 1441x2048 and 1884x2819 grids described above. Additional sizes must prove the bounded actual-frame
protocol above; dimensions never establish source attribution.
Per-target trace capacity is 2169 events; the bounded simultaneous event total
is 32768 and retired traces release their capacity. Retained canvases (16), active
traces (128), 8 MiB full-JSON transport, 131072 traversal nodes, 8,000,000-byte
per-source budget and replay-time limits remain unchanged. Current episode
source-read budgets are 128,000,000 bytes for this scaled profile and
64,000,000 bytes for the 1:1 profiles, as described above.
JavaScript limits now derive from the Python constants. Overflow still retires
heavy traces and keeps lightweight generations; it never truncates accepted proof.

The visible canvas is 0.046875 CSS px wider than its white paint ancestors.
Their exact four-node path is CANVAS, `PCM-viewer2_canvas_wrap`,
`PCM-viewer2_zoomPageContent`, and `PCM-viewer2_zoomPageWrap`; the latter is the
first opaque white node. The ordinary covering-white proof correctly fails.
Fresh replay alpha ranged 252..255 on every real page, so dropping transparency
or guessing an edge matte would change pixels. This profile instead preserves
the verified replay's entire native RGBA pixels in lossless WebP. Its paint-path validator
requires the exact roles, measured small width difference, matching offsets and
height, unchanged strict styles/pseudo-elements, and no overlapping descendants.
It explicitly does not claim covering white. Original covering-white gates and
WebP/RGB round-trip behavior on 764/842/844x1200 remain intact.

Output now uses `native_tile_replay_lossless_webp`, `source_native=true`,
`source_mime=image/jpeg`, `source_backdrop=canvas_alpha_preserved`,
`output_format=image/webp`, `output_lossless=true`, and no fallback reason.
The lossless encoder preserves every RGBA byte; PNG is retained only on an
encoding/proof failure, with an explicit reason. A missing source/paint/generation proof still cannot silently
accept a smaller display screenshot: existing output-size and continuity checks
fail closed. Reader ordering, resume cancellation, END, max-pages, same-content,
access eligibility, pacing and shared Core/Batch/Catalog contracts are unchanged.
No CLI/config/schema change or `note/00_core.md` update is needed.

Before the RGBA WebP change, a bounded production-adapter probe captured
p1..p22 as PNG and reached explicit END.
Normal CLI Batch `--limit 1` using an isolated online-backup Catalog then completed
all 22 pages with END, CrawlRun 9446 and one ZIP Artifact. Every ordered member
matched the fresh production source-replay PNG hash/length, decoded as
1350x1920 RGBA with alpha 252..255, and passed CRC. Artifact archive hash/size
matched. The normal Item remained Pending with its failed runs preserved.
This compares the production replay twice, not an independent live source observer.
Metrics `e3e7f13650e1489ba6af4b88253c2224` recorded 1 completion, no failures,
retry, 403/429/5xx, challenge or CAPTCHA. The isolated planning skips are not
test skips. Evidence is ignored under `work/piccoma/25656-geometry-20261013/`:
`all-geometry.json`, `capture-proof.json`, `batch.log`, `zip-audit.json` and test
logs. JPEG bodies/signed URLs are not committed. Other high-resolution works,
different geometry and an independent live RGBA readback remain unverified.


Initial scaled-PNG maintenance validation: the affected selection covered 313 Piccoma Unit/browser
Integration cases and 26 packaging cases, all ultimately passing with zero
skips. The final combined invocation had 338 passed and one Windows long-path
failure in the packaging fixture (152.84s, 11 existing asyncio warnings); all
26 packaging cases then passed with a shorter workspace-local basetemp (0.34s).
An earlier invocation hit 37 setup errors because the sandbox could not write
the default user Temp pytest directory; this was resolved with a workspace
basetemp. Its historical hardcoded global-overflow fixture was also updated to
exercise the actual bounded limit rather than the old 20000-event value.
Focused grid/paint/RGBA cases and 35 geometry/scaled browser cases passed.
Synthetic browser QA compared every RGBA byte against a separate 1:1 screenshot
of the original tainted fixture canvas, after production capture; this changes
QA presentation only, not production viewer rendering. Live p1/p11/p22 PNGs
were visually inspected without missing tiles or viewer chrome. Ruff and diff
checks passed. Full-repository and separate Research/Probe suites were not run:
changes are site-local, and the affected selection covers original native
WebP/PNG fallbacks, source/paint/async guards, trace overflow/eviction, resumed
entry, navigation/END, Batch/Discovery and packaging. There is no separate
independent agent review or independent live source-pixel observer for this fix.

## Piccoma ticket automation (Stage 02 history, 2026-11-18)

The Stage 02 opt-in and GUI-checkbox details below describe the original
implementation and live run. They were superseded by the later default/grant
revision documented in the current Batch policy and adapter registration
sections below. The four recorded Stage 02 ticket uses remain historical live
evidence; the later revision consumed no additional tickets.

Stage 01 established that `/episodes` supplies episode-scoped ticket badges,
while the product home supplies charge/balance state and only five preview
rows. Those read-only observations remain historical: badge presence alone is
not current stock or an acquired grant, and a product's resource fields do not
represent the account-wide balance. Stage 01 itself consumed zero tickets.

Stage 02 initially implemented an explicit default-OFF opt-in for normal
Piccoma Batch. The dedicated [runbook progress](../runbooks/piccoma-ticket-auto/PROGRESS.md)
is the authority for the current consumption ledger, live evidence, review
status, and validation limitations. All three kinds have positive live
post-consumption proof: two waitfree grants with daily-charge changes, one
¥0+ grant with a 6→5 balance change, and one binge-free grant with a 30→29
work-slot change. The four-click budget (waitfree 2, ¥0+ 1, binge-free 1) is
fully used. Paid, gift, ad, time-saving, point, coin and purchase actions remain
excluded.

Independent B3 review passed with **BLOCKING 0** on 61 tests and four
additional in-process probes for JSONL persistence, wrong-identity rejection,
sink failure/missing sink before action, and stale callback rejection after
candidate exit. The follow-up focused CLI/GUI/route-cleanup suite passed 7
tests. The final external-tracking compatibility slice passed independent
review with **BLOCKING 0** and 14 focused tests. Broader affected/full pytest
and direct-recovery E2E are tracked in the runbook progress.

The implementation preserves the planned candidate sequence only when this
Piccoma opt-in is active. A single logical resource, `piccoma_ticket_auto`, is
used for candidate admission and observed consumption; the exact live kind is
recorded per attempt. Prior same-Source running, failed or unrecognized quota
runs conservatively block another consuming attempt until an active fresh
grant permits direct access. No Catalog schema migration was added. CLI,
GUI and worker validate and transport the opt-in; GUI requires explicit
confirmation. All three ticket kinds have positive live proof. The zeroPlus
live capture intentionally stopped at a one-page test bound after grant. An
independent isolated auto-OFF Batch then used that active grant directly, kept
the grant and consumption timestamp unchanged, completed 20 pages to END, and
created a valid ZIP without another ticket attempt. The runbook records the
archive audit and its limitation: normal packaging removed the per-run
manifest, so native-capture metadata was not independently rechecked from it.

## Current adapter and CLI registration

Phase 07 Stage A and Stage B passed independent review. The distributed `crawler.yaml` sets `sites.piccoma.page_turn_delay_ms: 200`, `inter_candidate_delay_ms: 3000`, and the existing fail-stop flags to true. Manual CLI and Batch use the shared runtime-settings loader and pass the resolved page delay into `RunConfig`; the common 1,000ms fallback and other site values are unchanged. Explicit zero remains valid. Stage B transports the same full native trace as JSON at all six existing checkpoints and restores dicts for existing validators/signatures. Intentional nulls are preserved; unsupported values, malformed/ambiguous JSON, negative zero, schema errors, and payloads above 8 MiB fail closed as unknown target continuity. The 8 MiB cap is a new full-trace transport bound derived as 512 events × 16 KiB/event, with an independent 512 × 256-node traversal bound; it never truncates traces. The existing finite DPR tolerance `1e-7` and raw viewport before/after equality are retained. Stage C compared object and JSON at the same YAML 200ms setting in four interleaved 12-page manual runs: all 48 corresponding WebP files were byte-identical, native-only, and fallback-free. Mean normal cycle fell from 3.601s to 2.743s (0.857s, 23.8%); the six trace RPCs fell by 0.864s and JSON decode added 0.034s. A separate 24-page Batch reached explicit END and passed ZIP/Catalog checks; a fresh prepackage audit then independently verified all 24 manifest entries and 144 native evaluations / 144 JSON decodes. The final Stage C Reviewer review passed with BLOCKING 0. Stage C kept its lossless method-6 encoder, PNG processing, trace count, stability checks and threading. The separate [genre correction plan](../research/piccoma-performance/GENRE_FIX_PLAN.md) remains unimplemented and requires verified product-type evidence.

`PiccomaDiscoveryAdapter` is registered with Discovery. `PiccomaAdapter` is registered in the manual crawl and Batch adapter registries, and `PiccomaSitePolicy` is registered with the generic Batch Planner. Manual access remains non-consuming for exact-free and active manual grants. Current normal Batch may select `piccoma_ticket_auto` quota candidates in the preexisting candidate sequence. Grant-only exposes `work_ticket` (waitfree / ¥0＋) and `binge_ticket` (binge-free) as explicit ordered passes within each Work; `all` initially checks both pools together and replans/refreshes the next current-Work pool after earlier entry attempts. Each pass allows only its own concrete kinds, and a Binge pass never falls back to waitfree or ¥0＋. Grant-only initially resolves availability/stock once per Work before entering its bounded selected episode pool; zero stock skips the Work without per-episode eligibility attempts. Grant-only leaves Items pending after target grant confirmation without Capture/END/ZIP. Site-owned checks still bind the fresh listing row, product-home state, login, exact eligibility exchange, one native ticket modal and one matching affirmative control; after a consuming action they require same-target viewer navigation, a fresh grant row and exact balance/charge change. Unknown results stop without retry. The site Adapter and synthetic tests cover all three kinds and fresh free/grant races. Stage 02's four positive ticket uses and zeroPlus direct-recovery E2E remain historical; no additional ticket use occurred during this 2026-11-19 revision. The Stage 02 live limitations remain: normal packaging removed its run manifest, so native-source metadata was not independently rechecked from those archives, and no account-wide binge balance debit is claimed. The earlier 9473 full-suite result is historical and is not the validation total for this revision.

The 2026-11-18 default/grant revision's parameterized synthetic regression exercised daily, shared zero-plus and binge-stock/refill transitions through the actual Planner, CLI candidate loop, BatchExecutor and Piccoma adapter entry, using a synthetic SequenceRunner and stubbed reader setup (not the production CrawlerRunner). The new 2026-11-19 revision adds grant-only Work→Binge pass coverage through the same production Planner/CLI/Executor/Adapter path with that synthetic runner. A separate representative grant-only Work case uses the actual CrawlerRunner. The preceding 2026-11-19 resource-split revision's distinct affected validation was 274 passed (254 affected + 20 Piccoma Discovery browser tests), 0 failed, 0 skipped; `ruff check src tests` and `git diff --check` pass. It did not rerun the full suite; the prior 9473 all-file result belongs to the 2026-11-18 revision. No real-site/CDP or additional ticket action occurred. The first 39P/1F and 117P/2F runs exposed a test Catalog fixture setup issue and stale assertions that expected an access POST after a known preflight no-action; retained logs and their exact superseding focused runs are documented in the ignored validation record. No failures were counted as passing. The preceding resource-split revision recorded provisional independent source/test review PASS / BLOCKING 0; it is not an independent review of the later Work-level stock change.

The adapter uses the existing BrowserSession/CDP lifecycle and receives an owned Playwright Page. It does not launch Chrome, resolve endpoints, connect over CDP, or read/write Catalog directly. The generic Discovery service remains the Catalog writer. The generic Planner/Executor add only optional candidate-sequence and attempt-observer contracts; other policies retain their existing behavior. No Catalog schema change was made, and `CrawlerRunner` remains independent of Catalog.

## Discovery contract

The Watchlist URL must be a canonical HTTPS viewer URL:

```text
https://piccoma.com/web/viewer/{product_id}/{episode_id}
```

Discovery derives the matching product episode listing URL and buffers the complete listing before yielding records. It validates the final HTTPS origin/path, product heading, declared total, exact row count, product and episode IDs, uniqueness, title/status presence, target membership, and supported DOM ordering. An incomplete or contradictory listing fails before the adapter yields any records.

The native listing is oldest-to-newest (`#js_episodeList.PCM-list_asc`); Discovery emits canonical latest-to-oldest order. Global position is `original_dom_index + 1`, assigned before inclusive bounded slicing. Source identity is the safe composite `product_id:episode_id`; URL IDs are authoritative and `work_key` remains opaque caller metadata. Existing Discovery service behavior owns full/incremental refresh, Catalog writes, and completed Item retention.

## Access classification

Status markers are collected from both `.PCM-epList_status` and its descendants. Free requires the exact marker set `PCM-epList_status_free` and exact visible `¥0`. A conflicting wait/point/other prefixed marker produces unknown. The exact observed marker sets `{waitfree}`, `{waitfree, zeroPlus}` and `{waitfree, bingefree}` (all prefixed `PCM-epList_status_`) classify 待てば¥0, ¥0＋ and 爆読み as quota. These badges establish no grant. Standalone zeroPlus/bingefree, the unobserved three-marker combination and free/point/grant/unknown conflicts remain unknown. A positive integer point price is paid; ambiguous or missing evidence is unknown. The generic wrapper label, `data-user_access`, and personal readability do not prove unconditional free access.

The logged-in listing's exact `購入済み` status with one visible `PCM-epList_status_buy` badge and no conflicting marker maps to `owned` with no grant expiry. Manual unlock evidence is the sole prefixed marker `PCM-epList_status_waitfreeRead` with normalized text `閲覧期限 残りN時間`, where N is a positive integer of at most three digits. It maps to quota, never free. Discovery records `access_granted_until = observation_start + (N-1) hours` and `access_checked_at = observation_start`; `free_until` stays null. Display rounding is unverified, so one hour is reserved. This is a conservative eligibility bound, not an exact expiry. One-hour countdowns are not future grants. Zero/minutes/other forms and contradictory markers establish no grant; every validated row explicitly clears previous grants when valid evidence disappears.

Piccoma's incremental stop hook continues through every row in the requested scope because old episodes can be purchased or manually unlocked after discovery. The full DOM listing is already buffered, so no extra listing request is added. Incremental still does not mark unseen rows unavailable. Both modes refresh grants and `access_checked_at`, retaining completed Items and artifacts.

At viewer initialization, the adapter refreshes the product listing and requires a unique composite row. Exact-free, verified purchase, and active manual-grant evidence use the non-consuming direct path. Normal Batch quota candidates use `piccoma_ticket_auto`; grant-only candidates use `work_ticket` or `binge_ticket`, each restricted to its corresponding fresh native kind. `all` checks both resources together per Work and runs two explicit passes there, replanning and refreshing the remaining Work pool after earlier entry attempts; an unsupported kind does not silently switch passes. The adapter arms a Piccoma-local request/navigation guard, observes the matching native `/web/user/access` exchange, and accepts only one visible confirmation with the selected kind's observed class and exact label. Login, source/product identity, resource balance, modal data and exact control are revalidated before the one affirmative click. It blocks other owner-page mutations and unapproved frame/popup/document navigation, while unrelated shared-browser pages fall through. Confirmed same-target grant evidence is saved through the existing grant observer before capture; the logical resource consumption and concrete kind are recorded separately. Missing or inconsistent debit, route, grant or identity proof is unknown and cannot trigger another click. Direct purchase redirects and paid/gift/ad/time-saving controls are never followed or clicked.

On the 2026-10-09 snapshot, product 28600 exposed 432/432 exact-free rows. Product 28606 exposed 12 exact-free rows, 167 wait/binge-free rows, and 39 point-priced rows. These are observations, not constants. Seeds 28600/1910027, 28600/4142286, and 28606/2001009 appeared at native DOM indices 0, 421, and 1 respectively.

## Batch policy

GUI transport uses the same requested limit independently for each selected site;
earlier sites' attempts do not reduce Piccoma's limit. Within Piccoma, existing
crawl-slot/grant-attempt counting and resource-pass sharing remain authoritative.
The common Grant-only Resource defaults to `all`, with expandable site overrides;
its resolved Piccoma value still determines the existing v1/v2 signed consent.
Normal Batch does not use these Resource controls. This transport/UI change is
locally verified without new live-site access or ticket consumption.

Normal Piccoma Batch admits available free and purchased sources, active grants and otherwise-eligible quota sources. A locked quota candidate uses logical resource `piccoma_ticket_auto` with `after_observed_consumption`. Grant-only accepts `work_ticket` (waitfree / ¥0+) and `binge_ticket` (binge-free) as separate ordered resources, with no per-Work episode limit. Paid, unavailable, unknown and unsupported rental states are ineligible. The policy preserves the pre-quota candidate sequence for both flows. Same-Source prior running, failed or unrecognized quota CrawlRuns conservatively hold another consuming attempt; a fresh active grant still permits a non-consuming path. Completed/external/skipped Item status retains precedence.

The standard `BatchExecutor` revalidates Catalog state and uses the same candidate-bound observer for normal and grant-only execution. The executor verifies site/external ID/logical resource and requires a durable sink before any affirmative action. Batch metrics JSONL stores the observed concrete kind and `attempting` / `confirmed` / `unknown` / `not_attempted` status, without request bodies, signed URLs or credentials. A positively observed grant is persisted to the same validated Source immediately, including if later entry or capture fails. Grant-only does not capture or complete Items. GUI-created normal Piccoma requests and grant-only `all`/`binge_ticket` requests sign the exact internal consent bit using `inputs-v2`; explicit grant-only `work_ticket` requests may remain v1/false. Older queued `all` requests without the bit and the obsolete resource alias are rejected rather than silently gaining binge-ticket behavior. Mixed-site consent remains scoped to the Piccoma namespace. Completed/external/skipped Items remain excluded by the generic Planner.

### Manual-unlock live verification (2026-10-10)

The user requested manual ticket unlocks to be discovered and included in
normal Batch. In the shared Chrome profile, product 28600's full episode page
had 432 rows, including 32 with the exact `waitfreeRead` marker and
`閲覧期限 残り71時間`. No exact expiry attribute was exposed. The separate product
page showed only five preview rows, so Discovery continues using `/episodes`.
This snapshot classified 31 free, 357 quota (including the 32 observed grants),
and 44 unknown. Counts are observations, not policy constants.

Using a dedicated ignored Catalog, both full and subsequent incremental
Discovery exhausted all 432 rows. Incremental had 432 known and zero new rows;
all 32 grants were recorded and selected as non-consuming `direct` candidates.
The plan had 63 candidates total: 31 free and 32 manual grants.

The first bounded Batch attempt safely stopped before capture because the
site redirected the unlocked episode to `/web/viewer/s/28600/1910236`. A bounded
probe confirmed that both canonical navigation and clicking only the already
unlocked row reach that same reader, HTTP 200, with one viewer root and no
activation dialog. Production now admits this route only after fresh grant
evidence and binds the exact accepted URL for subsequent operations.

After that correction, the standard Planner/BatchExecutor/Runner/packager path
for 28600:1910236 reached explicit END and completed the dedicated Item.
All 22 ordered `page-0001.webp` through `page-0022.webp` members passed ZIP CRC,
full image decode, unique hashes, single-frame 844x1200 WebP, and VP8L lossless
header checks. Archive size was 13,911,838 bytes. Pages p1/p12/p22 were visually
inspected for intact body content without viewer UI. No AccessGuard events
were observed; `quota_started_at` stayed null, the observed grant stayed
unchanged, and no ticket/point/purchase activation control was clicked. The
normal Catalog, Watchlist, and library were not changed by these probes.

Sanitized evidence is ignored local output under
`output/piccoma_manual_grants/`: `listing_evidence.json`, `entry_evidence.json`,
and `verify-20261010T120947Z-a13cd4/evidence.json`. Full-size image/ZIP artifacts
remain local ignored output. Other countdown units, exact expiry rounding,
other reader layouts, and automatic ticket acquisition remain unverified or
unsupported. A grant near expiry may be excluded earlier than the site;
rediscovering cannot establish a future bound from a one-hour/minute display.

The final targeted/affected run passed 166 tests, 0 skipped: Piccoma Discovery
and Policy Unit files plus both Piccoma browser Integration files. The shared
Discovery/Batch Planner/BatchExecutor boundary run passed another 137 tests,
0 skipped. Ruff (`ruff check src tests`) and `git diff --check` passed. Existing
pytest-asyncio deprecation warnings remain (9 and 874 respectively). Synthetic
redirect fixtures now expose final URLs through same-origin history replacement
instead of fulfilled 302 responses, whose follow-ups escape Playwright routing;
these tests no longer depend on the live sign-in/site response. Real HTTP
redirect behavior is evidenced by the bounded live checks above.

This request changed `site_adapters/piccoma/discovery.py`, `adapter.py`,
`site_policies/piccoma.py`, `tests/unit/test_piccoma_discovery.py`,
`test_piccoma_policy.py`, `tests/integration/test_piccoma_discovery_browser.py`,
`test_piccoma_adapter_browser.py`, `docs/DISCOVERY_AND_BATCH.md`, the Piccoma
README, and this note. Shared production Core/Batch/Catalog code was unchanged,
so `00_core.md` needed no change. The full repository suite and unrelated
Research/Probe tests were not rerun for this site-local extension; relevant
Unit, browser Integration, shared boundary tests, and live verification ran.

## Viewer state and navigation

The live-supported layout has root `#react_ViewerApp`, body classes `PCM-stt_horizontal` and `PCM-prop_scroll_l`. The page list is `#react_PageListApp`; its frame is `#js_frame.PCM-viewer2_frame`. Body wrappers have unique contiguous IDs `p1..pN` followed by one `last` wrapper. The observed page sequence was p1 through pN via the in-episode next control; native DOM wrapper order is reversed. These facts do not infer additional semantics from the `PCM-prop_scroll_l` class. Unknown layouts, missing IDs, duplicates, and non-contiguous page sets fail closed.

A body page is considered loaded only when its expected ID is the sole active page, the page has exactly one canvas and one loaded canvas wrapper, the canvas and every ancestor are displayed and visible with opacity 1 and content-visibility visible, and canvas viewport/backing geometry remains stable over three samples. After p1 normalization, the expected cursor advances only after the adapter uses the in-episode next control and verifies the exact next page ID. Unrequested jumps and rewinds are UNKNOWN. END is valid only after advancing from pN to active `last` with `#js_viewerEnd`; no next-episode control is clicked.

On entry, after a bounded 1.5-second attachment grace, the adapter automatically clicks `キャンセル` on the unique observed resume dialog after validating its exact prompt shape/text, two expected enabled buttons, and lack of links. It waits for the dialog to close, normalizes the reader to p1 if necessary, and verifies a loaded, stable first-page canvas before capture can start. It never selects `移動する` to continue from the persisted reading position. Besides the numeric-page wording, the exact observed last-page wording is `前回最後のページを 読んでいました。 最後のページに移動しますか？`; mixed numeric/last-page wording or extra text is rejected. A different or ambiguous dialog aborts. The unique #js_scrollTypeSing reading-direction guide is hidden during capture only after validating one of the two observed exact root class sets (base class alone, or base plus `_sh` and `_show`), the same two child groups, three expected image labels/classes, lack of meaningful text/interactive nodes, and empty pseudo-element content; its original inline style and visible state are restored. Unknown or duplicate guide markup aborts.

On 2026-10-10 this existing behavior was verified on the user-specified
6913:2770415 viewer with the shared Chrome profile and freshly checked free
entry. The first probe observed and canceled the persisted last-page prompt,
then initialized at p1. After advancing only to p2 and closing the owned Page,
reopening showed `前回2ページを読んでいました。 2ページに移動しますか？`.
The unchanged adapter canceled it, observed zero remaining dialogs, initialized
at p1, and successfully captured p1 as 764x1200 native lossless WebP. This was
rechecked in a second bounded reopen probe. Source image bytes were not saved
by these probes, Catalog was unchanged, and no entitlement action was taken.
Sanitized evidence is local ignored output at
`output/piccoma_resume_investigation/before_fix.json` and `verified.json` (the
first filename labels the initial investigation; no production fix was needed).
The existing resume/first-page/unknown-dialog browser tests passed 8 tests,
0 skipped, 57 deselected, with 5 existing pytest-asyncio deprecation warnings.
No production or test code was changed for this verification; unrelated tests
and the full suite were not repeated.

## Capture path and provenance

Before navigation, the owned Page viewport is set to 1904x1200, the observed supported layout. Before and after each capture the adapter verifies the same viewer identity, expected page cursor, active page ID, loaded canvas, computed display/visibility/opacity/content-visibility on the canvas and every ancestor, frame/canvas geometry, viewport, and output dimensions. A hidden or translucent canvas, cursor change, geometry change, or identity change fails closed without entering an unverified Core fallback.

Phase 07 Stage B serializes the same full trace at all six existing fresh snapshot checkpoints and restores it as a dict for the existing validators/signatures. Browser-side preflight rejects unsupported values before JSON can omit/coerce them; Python rejects malformed JSON, duplicate keys, invalid root schema/types, negative zero, and payloads beyond the fail-closed 8 MiB / 131,072-node budget. Intentional nulls survive. A transport/schema error means target continuity is unknown and becomes `UnknownPageStateError`, including at the internal post-replay/post-encode, Adapter outer, and final-current checkpoints. It cannot trigger a Core fallback without proof. Call timing/count, encode-after freshness, source/provenance gates, output pixels/codec, and DPR checks remain unchanged. Independent Stage B review passed. Stage C's four-run manual comparison, 24-page Batch END/ZIP/Catalog checks, and fresh per-page manifest audit passed; the final Stage C Reviewer review passed with BLOCKING 0. Evidence and exact scope are linked in the Phase 07 research reports.

Live canvas `getImageData` raised `SecurityError`, so direct canvas readback remains unavailable. The 1:1 native horizontal rendering profiles use backing widths 764, 842, or 844 and height 1200 (the bounded actual-frame scaled protocol and separate 1125x1600, 1128x1600, 1350x1920, 1441x2048 and 1884x2819 scaled RGBA profiles are described above), and require one loaded HTML image bound to one unique exact first-party JPEG response and stable load generation. Width 764 uses the observed 16-column / 24-row grid with 384 draws; widths 842/844 retain the 17-column / 24-row grid with 408 draws. Each accepted trace requires exactly three setup events plus that grid's draw count, complete unique source and destination grids, and the unchanged source/context/generation checks. Replay output must report the validated trace's exact draw count. Additional scaled candidates use the bounded actual-frame/grid protocol above and require native proof; other layouts retain the geometry and legacy fallback limits. The adapter records complete draw arguments and supported 2D context state without changing the page renderer. It replays the exact fractional source/destination rectangles and state into a detached canvas using the browser's normal image decoder, then composites the transparent replay over a separately validated solid-white paint ancestor. The 1200px-high profiles encode these verified RGB pixels as lossless WebP; the bounded and dedicated scaled profiles preserve RGBA in lossless WebP without white compositing. Acceptance requires one simple VP8L chunk, the expected decoded dimensions, and exact equality of every RGB byte. It does not save tiled JPEG bytes as a page or change canvas security/backing settings. If WebP encoding or proof fails, the already verified native result remains PNG with a sanitized encoding-fallback reason. If native attribution/replay proof is unavailable before materialization, Core canvas/Locator capture remains PNG and requires an unchanged target generation.

### 764px native support and remaining PNG fallback limit (2026-10-10)

The ordinary Batch for item/source 24649, product/episode 6913:2770415
(FINAL TURN 夢), stopped on p1 with zero saved pages. Its diagnostics record
`core_canvas_or_locator_png` and native fallback reason
`target_canvas_identity_or_dimensions`. A bounded live investigation freshly
verified exact-free entry through the unchanged adapter and reproduced the same
failure on p1 only: backing dimensions were 764x1200, canvas rect was
`[569.6666870117188, 0, 764, 1200]`, and DPR was
`1.0000000298023224`. Canvas `toDataURL('image/png')` raised `SecurityError`;
the existing Locator screenshot path returned a valid, fully decoded PNG at
765x1200. The adapter requires the result to match the 764x1200 backing size
exactly and therefore raises the combined format/dimensions error. This is an
unsupported native size followed by a screenshot clipping/dimension mismatch,
not an observed corrupt PNG or WebP encoder failure.

An isolated synthetic page in the same shared Chrome reproduced the clipping
boundary: a 764x1200 canvas at integer x=570 yielded 764x1200, while x=569.666687
and x=569.5 each yielded 765x1200. A subsequent bounded live trace probe checked
all p1..p20 and explicit END: every page had the same 764x1200 backing size,
387 events including 384 draws, complete source and destination grids, one
source object, and a validated white backdrop. Production therefore adds only
this observed 764px grid to native replay; it does not change Core, widen output
dimension tolerance, resize/crop output, or change screenshot fallback geometry.
Unknown widths remain unsupported. If native proof is unavailable and Locator
rounding changes the fallback dimensions, the strict check still stops safely;
this remaining fallback limitation is not claimed fixed.

The unchanged manual CLI then freshly verified free entry and saved all 20
pages through explicit END and the normal packager, using isolated output and
library directories. ZIP CRC, ordered `page-0001.webp` through `page-0020.webp`,
20 unique hashes, and full decode / single-frame lossless VP8L validation at
764x1200 all passed. All members are native WebP, with no PNG fallback. Pages
p1/p10/p20 were also visually inspected for intact body content and absence of
viewer UI. Packaging removed its generated source directory normally and
recorded a completed crawl-status file; no Catalog completion is claimed.
The original failed Batch and Catalog were not modified, and no paid/quota
resource was used. The original Batch had 18 completed candidates and no
recorded HTTP 403/429/5xx or CAPTCHA/challenge signals.

The affected native-capture Unit and full Piccoma adapter browser Integration
suite passed 163 tests, 0 skipped, with 5 existing pytest-asyncio deprecation
warnings. Regression coverage includes pixel-identical synthetic native output
at all three supported widths, the 764px fractional-position / 765px Locator
case, duplicate source/destination tiles and unsafe traces, and rejection of
unobserved widths. `ruff check src tests` and `git diff --check` passed. The full
repository suite and unrelated Research tests were not run for this site-local
change. Sanitized evidence and bounded probe/audit scripts are ignored local
artifacts under `output/piccoma_investigation_24649/`; the completed ZIP and QA
images remain local ignored output, with no copyrighted payloads or signed URLs
committed.

The Phase 06-C coefficient feasibility probe confirmed that the exact observed JPEG response can be read by `jpeglib.read_dct`, but the unchanged Jump+ `dct_lossless_feasibility` helper rejects the actual Piccoma rectangles as `tile_geometry_not_mcu_aligned`. The 408-draw trace contains 50-pixel destination tiles, 44/42-pixel edge tiles, source-height `50.01`, destination-height `50`, and recorded image smoothing enabled at quality `low`; the fractional geometry was passed through unchanged. The observed source is baseline 8-bit, three-component 4:4:4 with 8x8 MCUs. The existing Jump+/Magapoke coefficient transform requires integer, equal-size, MCU-aligned rectangles, which this mapping does not provide. This rules out applying that existing coefficient-permutation method to the observed path; it does not claim every possible custom JPEG transform is impossible. The equal-50-height seam/phase analysis in the sanitized report is diagnostic only and is never used to round production geometry. Phase 06-D keeps faithful browser replay and emits lossless WebP from its verified RGB pixels.

The trace and response registry are bounded. Per-canvas dimension MutationObservers are attached only to retained source candidates or the current capture target and are disconnected on eviction/capture cleanup; this also detects same-value NamedNodeMap changes while a canvas is detached. Missing/ambiguous responses, source reloads, canvas reset or unsupported paint/clip/state operations, overflow, unproven backdrop, or replay mismatch make the optimization unavailable. White compositing requires computed `background-clip:border-box`, `clip:auto`, no border widths/radius, and the other validated covering-white paint conditions. Core `capture_locator` is then allowed only when the active target canvas generation stayed unchanged for the entire capture; target mutation during any path fails closed. Successful default native output reports `native_tile_replay_lossless_webp`, `source_native=true`, `source_mime=image/jpeg`, `output_format=image/webp`, `output_lossless=true`, and `source_backdrop=verified_solid_white`. Native PNG fallback reports `native_tile_replay_png` plus an encoding-fallback reason. Core screenshot fallback reports `source_native=false`, PNG output, and a sanitized proof-fallback reason; a WebP result cannot be accepted under Core PNG metadata. Output validation fully decodes files, rejects animation/multiple frames, and checks MIME, extension, and bytes. No signed URL, source bytes, or response body enters metadata.

## Live verification and artifacts

The `NamedNodeMap` trace wrappers preserve the browser API contract by forwarding every argument to the native method and returning its native result. A synthetic browser regression confirms two-argument `removeNamedItemNS(namespace, localName)` behavior on a non-canvas `div`; canvas dimension invalidation remains owned by the bounded per-canvas observer.

On 2026-10-09, after the Reviewer fixes, each seed was rechecked as exact-free in its current listing, entered at the requested viewer path, traversed from p1 through every page to explicit active END, and captured at first/middle/last. Product 28600/1910027 had 24 body pages and captures p1/p12/p24 (844x1200). Product 28606/2001009 had 15 body pages and captures p1/p8/p15 (842x1200). Both viewer paths were unchanged at END. The reading guide was visible before and after all six captures. All six latest ignored PNGs were visually inspected; the body filled the frame sharply without reader chrome. The Lead also inspected product 28600 p1.

Phase 01 evidence files are sanitized metadata only and contain no image payloads. The Phase 03 rendered QA PNGs remain local ignored artifacts in `output/piccoma_experiment/`; their summary is `phase03_b_live_capture_evidence.json`. No image payloads, browser state, cookies, or signed URLs are committed.

## Tests and remaining scope

Phase 02 independent review: 60 passed, 0 skipped, BLOCKING 0. Phase 03 independent review: PASS, BLOCKING 0, 174 passed, 0 skipped. The focused implementation run also passed 174 tests with 288 pytest-asyncio event-loop-policy deprecation warnings. `ruff check src tests` passed. Browser-fixture tests cover entry and identity guards, delayed/exact/unknown dialog handling, complete/partial/duplicate readiness, transitions, unapproved jump/rewind rejection, END, guide restoration, canvas/ancestor visibility before and after capture, geometry, and capture format/dimensions/payload; guide checks reject appended text and unknown elements.

A local synthetic-browser Batch integration test exercises Planner -> BatchExecutor -> Runner -> Piccoma adapter -> Manifest -> ZIP -> Catalog completion for a three-page episode. Stale-free listing, wrong composite candidate identity, and redirected viewer failures create no ZIP, completed Item, or Artifact and do not mutate quota/resource state. Phase 04 local policy/CLI tests passed (96 passed, 0 skipped), its browser Batch integration passed (34 passed, 0 skipped), and the combined affected suite passed (310 passed, 743 pytest-asyncio event-loop-policy deprecation warnings, 0 skipped); `ruff check src tests` passed. Independent Phase 04 review passed with BLOCKING 0 (130 passed, 0 skipped).

On the 2026-10-09 Phase 05 run, full Discovery returned 432/432 records for product 28600 and 218/218 for product 28606. Incremental Discovery observed five known records per product, added none, and stopped at the generic `known_streak`. The read-only Batch plan had 444 free/available direct candidates and skipped 206 non-free candidates (`unsupported_access_mode`); there were zero quota-resource rows. These counts are a run snapshot, not constants.

The independent Tester ran the real `BatchExecutor -> CrawlerRunner -> package_crawl_output -> Catalog finalize` path for 28600/1910027 (24 pages, 844x1200 PNG) and 28606/2001009 (15 pages, 842x1200 PNG). Each stayed on the requested viewer path, reached explicit END, and produced contiguous unique IDs, exactly matching ZIP/Manifest members, passing CRC and image-hash checks, a matching Catalog ZIP Artifact, a completed Item and a succeeded Run. First/middle/last images for both were visually checked. There were no ticket or entitlement actions and no quota state rows. Tester evidence is under ignored `output/piccoma_experiment/phase05_tester/evidence/`.

The live listing was freshly checked before viewer entry; both resulting Sources remained `available=true` and `access_mode=free`, with quota/grant timestamps NULL and no quota resource rows. `last_seen_at` was populated, but Catalog `access_checked_at` remained NULL; live free revalidation is therefore evidenced by the run, not represented by that Catalog timestamp. Windows PowerShell redirection/piping of the planner output failed once under cp932 on title code point U+8E20. The command passed with task-local `PYTHONIOENCODING=utf-8` and `PYTHONUTF8=1`; no lossy title conversion or shared CLI change was made.

The accepted viewer layout remains horizontal at 1904x1200. Historical Phase 06-B selected live checks used exact DPR 1 for both products and native replay at p1/middle/last: product 28600 pages p1/p12/p24 were 844x1200; product 28606 p1/p8/p15 were 842x1200. All six reconstructed PNGs were pixel-identical in RGB to the unchanged Locator screenshot path; both episodes reached explicit END on the same viewer URL. A later shared-CDP diagnostic observed `devicePixelRatio=1.0000000298023224` at the same viewport; the former exact comparison rejected that floating-point result before normal capture. The adapter now accepts only finite numeric DPR values with `abs(DPR - 1) <= 1e-7`; booleans, non-finite values, and ordinary scaled modes such as 1.25 or 2 remain unsupported. The raw `[innerWidth, innerHeight, devicePixelRatio]` array must be identical before and after each capture, so a DPR change within the tolerance during materialization still fails closed. The existing canvas dimensions, frame bounds, visibility, backing size, source identity, draw trace, backdrop, target-generation and output checks are unchanged. In a bounded live measurement using the shared Chrome through CDP, two 12-page runs accepted the observed near-1 DPR and each captured p1..p12 with `native_tile_replay_lossless_webp`, 24/24 total and zero fallback. The run stopped at its configured page bound before END, so it does not replace the historical Phase 06-D full-episode END verification. Across 20 completed steady-page cycles (capture start pN to capture start pN+1), wall time was mean 4.538 s, median 4.151 s, p90 5.627 s, maximum 5.772 s; p1 cycles were 5.571 s and 5.398 s. Existing 1,000 ms pacing and method-6 lossless WebP remained enabled. Detailed stage timings, overlap rules and unmeasured limits are in [the performance profile](../research/piccoma-performance/PROFILE.md#full-current-pipeline-live-profile-handoff-two-runs). Both runs used isolated owned contexts and outputs; Catalog and normal outputs were unchanged, with no paid or quota resource. These checks establish the current DPR gate and bounded capture path for this setup, not other layouts, draw graphs, backdrop structures, or resources. Detached-canvas attribute-reset and `background-clip:text` rejection cases remain synthetic browser regressions, not additional observed site variants. The Phase 05 full suite result was 1827 passed, 0 skipped. For Phase 06-B, the focused Piccoma/affected native-capture suite passed 249 tests with 306 existing pytest-asyncio deprecation warnings and 0 skipped; `ruff check src tests` passed. The final full Phase 06-B suite passed on the checkpoint immediately before the last NamedNodeMap compatibility fix: 1881 passed, 3558 warnings, 0 skipped in 353.38 seconds. The final compatibility fix was covered separately by its focused browser test and final Reviewer pass.

The final API compatibility check passed 1 browser test (48 deselected, 0 skipped, five existing pytest-asyncio warnings). It compares the native and hooked `removeNamedItemNS(namespace, localName)` result and confirms the attribute is removed from a non-canvas element. Final independent Reviewer review passed with BLOCKING 0.

Phase 06-B historical PNG verification commands:

```text
.venv/Scripts/pytest.exe -q tests/unit/test_piccoma_native_capture.py tests/integration/test_piccoma_adapter_browser.py -k "detached_named_map or background_clip_text or white_backdrop_gate"
16 passed, 72 deselected, 5 pytest-asyncio warnings

.venv/Scripts/pytest.exe -q tests/unit/test_piccoma_native_capture.py tests/unit/test_piccoma_discovery.py tests/unit/test_piccoma_policy.py tests/integration/test_piccoma_discovery_browser.py tests/integration/test_piccoma_adapter_browser.py tests/unit/test_comicdays_native_capture.py tests/unit/test_bookwalker_native_capture.py
249 passed, 306 pytest-asyncio warnings, 0 skipped
```

`git diff --check` and the explicit new-file EOF/trailing-whitespace check passed. The final independent Reviewer gate is PASS, BLOCKING 0. The full suite result was run on the immediately preceding checkpoint; the final compatibility patch was verified separately rather than included in that full run.

## Phase 06 historical independent live E2E under PNG output contract

The independent Tester report is at ignored `output/piccoma_experiment/phase06_tester/runs/20261009T053043Z-08fcc951/evidence/phase06_tester_report.json`. Full Discovery exhausted 432/432 rows for product 28600 and 218/218 for 28606. Incremental Discovery observed five known rows per product, added none, and stopped at `known_streak`. The read-only plan had 444 eligible/direct candidates, 206 skipped non-free candidates, and zero quota candidates. These counts describe that run, not constants.

| Product/episode | Body pages | Result |
| --- | ---: | --- |
| 28600/1910027 | 24 at 844x1200 PNG | ordered unique pages, all `native_tile_replay_png`, explicit END, succeeded Run, completed Item, ZIP Artifact present |
| 28606/2001009 | 15 at 842x1200 PNG | ordered unique pages, all `native_tile_replay_png`, explicit END, succeeded Run, completed Item, ZIP Artifact present |

All 39 pages used `source_native=true`, JPEG source MIME, verified solid-white backdrop, and no fallback. The exact ZIP members matched the Manifest and passed CRC/member-hash checks; all image hashes were distinct within each episode, and Catalog Artifact checks passed. Six current first/middle/last same-page RGB comparisons and six visual checks passed. Sources remained available/free; quota/grant fields did not change and quota resource rows stayed at zero. Both viewers remained at their requested URLs through END. No paid or entitlement action was used. The Reviewer independently rechecked the actual ZIPs against the Manifest and read-only Catalog data and verified the six current image comparisons: PASS, BLOCKING 0.

## Phase 06-C JPEG coefficient feasibility probe (2026-10-09)

The bounded probe checked only p1 for 28600/1910027 and 28606/2001009, after a fresh exact-free listing check and composite target identity validation. Each production trace was complete with 408 draws and one uniquely matched, observed `image/jpeg` response (1,951,370 bytes and 789,375 bytes respectively). The bytes were read once from the normal observed response; `jpeglib.read_dct` succeeded, and each temporary JPEG file was deleted. No raw source URL, response bytes, or image payload was persisted. The probe made zero forward-page and entitlement actions, then closed its Pages and CDP session. The independent evidence/design review passed with BLOCKING 0. Sanitized evidence is ignored at `output/piccoma_experiment/source_capture_research/phase06c_jpeglib_p1_evidence.json`.

Both sources were baseline 8-bit, three-component 4:4:4 JPEGs with 8x8 MCUs. The observed 408-draw geometry had 50-pixel body tiles plus 44-pixel (28600) or 42-pixel (28606) edge widths; source crop height was exactly `50.01`, destination height `50`, and observed image smoothing was enabled with quality `low`. The unmodified Jump+ `dct_lossless_feasibility` helper received the original fractional rectangles and rejected both as `tile_geometry_not_mcu_aligned`. This is evidence that the existing integer/equal-size/8x8-aligned Jump+/Magapoke coefficient-permutation method does not support this observed path. It is not a claim that every possible custom JPEG transform is impossible.

The report's equal-50-height seam/phase and 4x4 grouping analysis is explicitly diagnostic only. It does not normalize, round, or alter any production rectangle. The observed first destination 8x8 block begins at source phase (6,6) for 28600 and (6,2) for 28606 and touches multiple source DCT blocks; none of 24 central 4x4 groups was a contiguous translated source group in either trace. At the Phase 06-C checkpoint, output was the verified reconstructed/composited PNG; Phase 06-D later adds lossless WebP encoding without changing replay geometry. Probe script `py_compile` and Ruff passed; no tests or full suite were rerun for this research/docs-only update. Independent evidence/design review: PASS, BLOCKING 0.

## Phase 06-D lossless WebP implementation

The native replay contract through exact JPEG response attribution, the 408
fractional canvas draws, and proven-white RGB composition is unchanged. The
default result encodes those RGB pixels as lossless WebP (`lossless=True`,
`method=4`). Validation requires a single `VP8L` chunk with exact RIFF/chunk
lengths and expected encoded dimensions, full file verification/decode, one
frame, MIME/extension agreement, and byte-for-byte equality of every decoded
RGB channel with the verified composited pixels. A pixel-identical 1x1 lossy
WebP still fails because its payload is `VP8 ` rather than `VP8L`. If the
WebP encoder or RGB verification fails, the same verified native pixels remain
PNG with `encoding_fallback_reason`; if source proof is unavailable, the Core
path remains PNG. A Core PNG capture cannot be accepted as WebP under PNG
method metadata. The target generation is checked after encoding, so a reset
during encoding fails closed.

The standard local three-page Batch integration verifies WebP page suffixes,
Manifest MIME/extensions, decoded dimensions, ZIP member names and image
payloads through the normal packager and Catalog completion path. A three-page
regression tests native PNG on p1 after encoder failure, Core PNG on p2 after a
synthetic unsupported canvas operation, native WebP on p3, and metadata clearing
after a failed cursor-state capture. The Phase 06-D code Reviewer and independent
live Tester passed with BLOCKING 0.

The isolated live Tester report is ignored at
`output/piccoma_experiment/phase06d_tester/runs/20261009T073152Z-3e91e9e0/evidence/phase06_tester_report.json`.
Full Discovery exhausted 432 rows for 28600 and 218 for 28606; incremental mode
saw five known rows per product and stopped at `known_streak`. The read-only plan
had 444 direct eligible candidates, 206 skipped non-free candidates, and zero
quota candidates. In the standard Batch-to-ZIP path, 28600/1910027 produced 24
pages at 844x1200 and 28606/2001009 produced 15 at 842x1200. All 39 pages used
the validated lossless-WebP native method without fallback. Ordered IDs, unique
per-episode hashes, exact ZIP/Manifest membership, CRC/member hashes, Artifact
hash/size, completed Items, succeeded END Runs, and present Artifacts passed.
Six current same-page comparisons with unchanged Core capture (p1/p13/p24 and
p1/p8/p15) had zero RGB differences and passed visual inspection. The prior
39-page PNG RGB comparison is secondary historical evidence. No access-right
fields changed, quota resource rows stayed 0 before/after, and no entitlement
action occurred.

For these 39 pages only, observed JPEG response bytes totaled 37,346,355 and
WebP output totaled 25,356,052 (-32.11%). By product, 28600 measured 26,159,334
to 18,055,076 bytes (-30.98%), and 28606 measured 11,187,021 to 7,300,976
(-34.74%). All WebP pages were smaller than their observed source body in this
run; this is not a general size guarantee. Downstream WebP reader compatibility
outside the tested browser/Pillow/ZIP path was not separately verified. No image
bytes, signed URLs, or credentials are recorded in Git.
## 作品終了処理向けの公開話・巻一覧（2026-11-27）

共有Crawler Chromeの専用Pageで同一productの全話一覧と全巻一覧を読む。
公開話行の `PCM-epList_thum_volumeFirst` / `PCM-epList_thum_volumeLast`
で区間を検証し、番号を1から連続確認できる全巻一覧と照合する。
全話一覧の先頭から末尾まで閉じた連続区間がそろい、すべて番号付きの巻である場合は、
区間数が巻数より少なくても1巻から確認済み区間数までを採用する。
残りの巻は `PiccomaReference.unmapped_books` と導出した `notices` で案内し、
`issues` による一括拒否とは分ける。管理JSONの `notices` は表示情報で、保存参照の読込時は
元のepisodes/booksと既存digestから区間・案内を再計算する。古い件数不一致の保存結果も
再検証で部分照合できる。GUIの参照欄を更新する場合は「巻情報を取得」を再実行する。
未閉鎖・重複開始/終了・先頭欠落・途中の空白・未標識末尾・区間超過・表紙矛盾や
番号なし別冊では部分照合しない。巻商品に対応する話区間の未確認を未配信と断定しない。
表紙URLはハッシュ化して欠落・重複・矛盾確認に使う。巻ラベルは正の
ゼロ埋め番号と、対象product・作品名を限定した読み仮名・英題・副題の
表記を読む。版や巻番号の証拠不足、一覧不完全の場合はGUIで手動設定する。

モンキーターン（6913）は全385話・30巻、巻内の `TURN1` 起点の連番、
最終行の `FINAL TURN`、検証済みの境界話と巻カードのメタデータの
ダイジェストをすべて照合する。公開サムネイルの表紙対応は調査時に確認し、
通常操作の照合は公開DOMのメタデータを利用する。
がっこうぐらし！（15876）は本編1〜12巻に続く別冊『おたより』の区間を、
名前付きで表示する。終了処理では同一productの別冊全話IDが一意に対応し、取得済みZIPが
取得順で連続してそろう場合に独立した別冊へ統合する。別サイトの同じ話番号からは推定しない。
欠落・重複・順序不一致・未取得・一部除外は停止する。本編だけの生成では別冊全体を明示除外する。
通常巻数と巻頭補完は本編だけを対象とし、別冊は番号なしの名前付きZIPと生成証拠を持つ。
2026-12-27の保存参照と実ローカル168入力の読み取り検証で、本編12巻と別冊12入力・197ページの
独立した13冊のplan readyを確認した。巻設定保存・実完成品生成・実サイト再取得は行っていない。
新CLI・設定はなく、GUI再起動後の「開始話を照合」→プレビュー確認→巻設定保存で使用する。
対応6作品の結果は[終了処理Runbookの進捗](../runbooks/work-finalization-volume-builder/PROGRESS.md)。

2026-12-15にゴーストフィクサーズ（164523）の公開一覧を再取得し、74話・巻商品8件、
閉じた区間7組を確認した。部分照合は1〜7巻を1〜5 / 6〜16 / 17〜25 / 26〜35 /
36〜45 / 46〜57 / 58〜74の掲載位置で対応付け、8巻を話区間未確認として案内する。
これは公開DOM標識に基づく対応で、各巻本文の収録内容を独立検証したとの主張ではない。
実ローカル入力でも開始話7件と末尾#74を読み取り検証した。後続入力を7巻へ取り込まない。
関連テストと入力保護の詳細は`note/00_core.md`の部分照合検証に記録した。

2026-12-15に「姫様“拷問”の時間です」（37141）の公開282話・19巻と全巻区間を再確認した。
参照著者は「春原ロビンソン ひらけい」、既存Workは「春原ロビンソン/ひらけい」であり、
取得は成功していても旧著者比較が照合を拒否した。さらに両側の「拷問N」を旧話番号parserが
認識できなかった。巻参照の比較時だけslash/空白区切りの差を吸収し、「拷問N」を読む。
保存参照・登録URL・検索経路でも同じ著者比較を使い、実際の著者の差は引き続き拒否する。
実ローカル287入力で19境界、未解決0、生成プランreadyを読み取り確認した。
1巻は拷問1〜14、2巻は15〜28、3巻は29〜43、19巻は268から始まる。
参照の本編末尾は282。全巻参照での既存の別サイト末尾初期選択は維持され、ローカル末尾の
「特別編2」が最終収録話になる。本文収録の独立確認や設定保存・完成品生成は行っていない。
新規CLI/設定はなく、GUI再起動後に保存済み参照で「開始話を照合」を再実行できる。

巻照合の話番号は作品名別の例外ではなく、共通の見出し構文と作品内の書式確認を使う。
「拷問N」も固定語彙の追加からこの確認へ移行し、保存済みの全19巻を引き続き照合できることを
実ローカル入力で確認した。参照の元ラベル、著者、話/巻ID、digestは書き換えない。
PiccomaのDOM読み取り・権利・viewer・captureは変更しない。汎用化の判定と検証範囲は
`note/00_core.md`の巻照合に記録する。

明示的な話/回の漢数字・大字も共通parserで数字へ変換して照合し、分割番号は独立して
保持する。2026-12-21に地獄楽（5079）の保存済み201話一覧行・13巻と実ローカル158入力で、
13境界・未解決0・生成プランreadyを読み取り確認した。「第壱話 (2)」は1話の分割2であり、
2話へ読み替えない。不正・未対応の漢数字を末尾の分割番号で代用せず、既存の分割欠落・
重複・近隣話の検証を維持する。保存参照の再取得は不要で、GUI再起動後に「開始話を照合」を
再実行できる。参照本編末尾は第百二十七話だが、全巻参照での既存の末尾初期選択により、
末尾の読切「勿怪の森」も13巻へ入るため、最終収録話はプレビューで確認する。
設定保存・完成品生成・本文収録の独立検証・公開サイトの再取得は行っていない。

検索は公開トップの通常フォームから実行し、推薦カードを除外する。
同一作品名と確認できた著者一致を自動特定に使い、特装版は別候補として扱う。
暁のヨナの標準シリーズでは番号に付く明示的な「【通常版】」を確認済み。
作品終了処理の管理JSONへ公開メタデータを保存する。
## 終了処理のZIP品質検査（2026-12-25）

取得の優先出力は既存どおりlossless WebP、codec/native proof等の既知代替はPNG。
品質検査側で未登録だった `ArchivePolicy` を追加し、WebPのみのZIPをPREFERRED_ONLY、
PNGを含むZIPをFALLBACK_INCLUDED、JPEG等の未対応形式をUNEXPECTED_FORMATとする。
形式による分類であり、native/renderedの区別や画質を拡張子から推定しない。
共通CLI/終了処理/終了確定が同じpolicyを使い、CRC・所有・成功Runページ数・SHA/サイズの検査を保持する。
「がっこうぐらし！」の現役ZIP168件をread-onlyで確認し、全件PREFERRED_ONLY、UNKNOWN 0件となった。
元ZIP・Catalog・取得方法は変更していない。GUI品質一覧の初期表示はPREFERRED_ONLY以外。
形式・CLI・GUI・再取得準備・終了確定の関連3ファイルは397 passed、skip 0、最終GUI6件もPASS
（一部重複）。変更PythonのRuffはPASS。未実行範囲と全体Ruffの既存2件は `00_core.md` に記載する。

## 作品の終了処理での探索順

作品の終了処理GUIでは、有効な話ZIPの取得元で巻区間を確認した後、該当する参照が未確定ならピッコマ、ゼブラックの順で作品名を検索する。ピッコマ取得元の登録作品は取得元として先に確認する。別サイトの候補とはURLとサイト名で区別する。従来のピッコマ参照JSONも使用できる。

作品名の比較と検索語の再試行はNFKC・空白に加えて `〖〗` / `【】` の差を許容する。
登録名で一意な候補がなければ、この正規化した作品名で最大1回再検索する。保存済み参照・
取得元・検索候補・開始話照合で同じ規則を使い、著者・版・重複候補の確認を維持する。
作品名・括弧・版の注記を削除せず、Catalog/Watchlistを書き換えない。ピッコマの検索が
完了しても適切な参照がなければゼブラックへ進み、未完了や通信・アクセス失敗は従来どおり停止する。
2026-12-25、取得元URLなしの `〖推しの子〗` の実検索で、表記補正後の公開作品37428を
作品名・著者の一致により自動選択できた。これは公開巻情報の読取であり、本文・購入・権利操作は行っていない。
公開参照・終了処理のUnit/Qt/Chromium 7ファイルは386 passed、skip 0。括弧の差を補正しても
同名別productの重複や版の注記を無視しないこと、検索未完了時は自動採用しないことを検証した。
変更PythonのRuffはPASS。全体Ruffの既存2件と未実行カテゴリは `00_core.md` に記載する。
