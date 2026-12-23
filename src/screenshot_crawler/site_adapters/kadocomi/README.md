# Kadocomi Site Adapter

## Current phase

The December 24 maintenance covers all 17 pre-capture failures on
`KC_006672_S` in Batch `663b60791fe94906974d3264c9d5cf1e`. Saved diagnostics
show four layouts: direct-first or paired-first body followed by one empty PR
pair, paired main END and secondary recommendation; direct-first final body
singleton/PR n=2 followed by a mixed PR n=1/END n=2 bridge, paired main END and
recommendation; and paired-first final singleton with that bridge and no
recommendation. One-page direct-first announcements use the same PR-pair proof.
The existing guarded PR-sequence transitions and explicit main-END completion
apply only after all ordered body slots are captured. Marker roles, ownership,
numbers, contained geometry and empty tail slides remain mandatory. Unknown
layouts fail closed. CLI, native WebP/RGBA proof and access behavior are unchanged.
All 17 failed sources subsequently reached END in a separate normal Batch,
with 241 pages matching the saved body inventories. Read-only output audits
verified ordered WebP members, CRC, decoding and Artifact size/SHA-256. This is
production-proof/output evidence, not a fresh independent source observer or a
claim that the entire concurrent Batch has finished.
See `note/12_kadocomi.md` for evidence, tests and live-verification limits.

The December 20 maintenance also recognizes the observed canvas
`_root_122tk_21` and overlay `_cover_122tk_33`. Run 45255 (Source 66414)
stopped before capture because its canvas class was unknown. Existing reader
layout, native source/pixel, ownership and guarded navigation checks still apply.
Its paired-first PR-pair bridge layout also permits the observed single empty
recommendation slide immediately after the main END. The saved reader contains
22 body canvases, PR pair at index 11, mixed PR/END at 12, main END pair at 13
and secondary recommendation END at 14. Capture stops at 13 after both guarded
PR turns; the recommendation must retain its exact ownership/shape and no body.
Validation evidence and live-verification limits are in `note/12_kadocomi.md`.
The affected episode completed a dedicated live direct run: 22 native WebPs,
explicit END at index 13, and ZIP CRC/decoding/byte checks passed. Reopening
confirmed the first slide. Operational Catalog/Books and failed history remain;
the normal Batch was not rerun.

The December 12 maintenance supports four observed five-PR-marker profiles on
`KC_003002_S`: direct-first final singleton + two empty PR pairs + double main
END; the same tail with recommendation END for direct-first or paired-first;
and direct-first body + two PR pairs + mixed PR/END bridge + main END.
Each has a distinct immutable layout identity. Exact body shape, marker roles,
numbers, ownership, geometry and trailing slide count remain mandatory.
Existing bounded PR navigation checks each empty bridge and advances exactly
one slide, stopping on the first main END pair only after all body slots have
been captured. Source WebP/Blob/RGBA proof and access behavior are unchanged.
Saved diagnostics account for all 60 failures; live evidence covers the four
profiles and three short variants (seven completed direct runs, 68 WebP pages).
Evidence and validation are recorded in
`note/12_kadocomi.md` and `work/kadocomi/dec12-60fail/`.

The direct-first double-END layout also accepts exactly one body canvas under
the first beginning root before two consecutive main END pairs. The verified
turn stops on the first END pair after capture. Live Work `KC_008463_S`, episode
`KC_0084630001300011_E`, reached END and produced a one-page WebP ZIP.

Current capture includes the remaining 40-candidate topology maintenance described below.
The latest maintenance evidence is described below and in `note/12_kadocomi.md`;
earlier phase and maintenance evidence is recorded in the progress ledger.
The independent P4 gates in the following paragraph cover the original scope.
Previous maintenance selection: 269 passed / 0 failed / 0 skipped; Ruff and diff
checks passed. Normal CLI Batch completed all 23 remaining episodes of
`KC_011605_S` (347 pages) in an isolated Catalog. Every ZIP passed
inventory-count, CRC, decoding and Artifact checks; all 15 target pages
also matched fresh source hashes/lengths/dimensions. The earlier all-29
inventory claim was incorrect and is corrected below. See the ledger
for the exact evidence and limits.

P1 Discovery, native P2 capture, P3 direct-only Batch, and P4 Tester/live-evidence Reviewer/Lead gates passed for seven observed reader layouts across six strict profiles (the mixed-final profile supports two reviewed recommendation forms). The final normal CLI Batch/ZIP sweep completed all 15 selected target episodes and the Episode 22.2 control retest. Its earlier pre-capture failure remains recorded with unknown cause; the successful retest did not clear that failed run. Final documentation review PASS (Reviewer BLOCKING=0; Lead accepted bounded scope). Evidence and limits are in `runbooks/kadocomi/PROGRESS.md`; other unobserved layouts fail closed.

## Discovery scope and archive order (2026-10-22)

Full Discovery uses the exact work-bound native `firstEpisodes` and
`latestEpisodes` lists by default. Targets with `discovery_scope` or
`archive_order` also require those lists in Incremental mode. Discovery
requires matching declared counts and unique work-bound IDs/UUIDs, matching
episode types, explicit positive `episodeNo` values, activity flags and exact
reverse order before emitting records. Bounded ranges are selected from those
validated identities and retain whole-list positions. Only normal Full
exhaustion publishes proof for optional `watch scope-sync` maintenance.
Incremental, partial, failed, or early-closed runs do not refresh the proof.
An unconfigured target can
refresh public Sources through a verified expandable list when the page has
no native data. That route leaves positions unchanged and publishes no proof.

The evidence is limited to two observed native response shapes (123 and 33
rows); this is not a claim that every episode ever published is present. Native
episode-number gaps do not identify missing Sources and are not synthesized.
The native parser is capped at 1,000 entries and a 2,000,000-byte response
body.
Unobserved leading/all-inactive placeholder patterns fail closed. If a known
Catalog Source is absent from the native list, its previous position and
history remain intact but scope synchronization blocks with `missing_listing`.

For copy validation, use one isolated Catalog, Watchlist, Books and status root
and follow `runbooks/work-key-archive-order/COPY_VALIDATION.md`; migration and
renumber must never point at operational paths. Example copy-only preview:

    python -m screenshot_crawler.cli watch scope-sync --watchlist <copy/watchlist.yaml> --catalog <copy/catalog.sqlite> --work-key <work-key> --dry-run --json
    python -m screenshot_crawler.cli watch scope-sync --watchlist <copy/watchlist.yaml> --catalog <copy/catalog.sqlite> --work-key <work-key> --apply --json

Two additional paired-first profiles were verified on `KC_011605_S`:

- `paired_first_pr_end`: all content slides are RTL pairs (第12話-2: 16
  pages; 第12話-1: 14). The next empty slide owns exactly one main-wrapper PR
  `n=1` and main END `n=2`; the following final empty slide owns main END
  `n=1,n=2`. No beginning, secondary recommendation or extra slide is accepted.
  After every source slot is captured, the last ordinary overlay turn must
  settle exactly on the empty PR/END slide. Within the same bounded transition,
  its stable inventory/metadata, visible target and focus are checked before
  exactly one ordinary ArrowLeft reaches the next paired END. The intermediate
  empty slide is never captured or treated as completion; no advance, skipped
  slides, missing/changed markers or early END fail closed.
- `paired_first_final_pr`: pairs from the first slide, a final singleton owning
  only PR `n=2`, an empty main paired END and zero or one recognized secondary
  recommendation (第11話-3: 21 pages with recommendation; Episode 4.2 below: 7 pages without).
  All slots must be captured before one guarded ArrowLeft reaches the paired
  END; an existing recommendation remains inactive.

Both profiles require exact marker classes, numbers, ownership and positive
contained geometry, no content at/after END, complete ordered source inventory,
and PR stability during snapshot settlement and native/Python async capture.
Core, native WebP source proof, access eligibility, pacing, max-pages and
same-content guards remain unchanged. No-deadline access follows the current
Discovery contract below.
Fresh bounded source probes used the production native-capture proof, not an
independent observer. Exact routes, output audits and test results are recorded
in `runbooks/kadocomi/PROGRESS.md`.

A third maintenance variant, `direct_first_final_pr`, was verified on
第3話-3/-2 (26227/26228, 20/16 pages). Their first slide has one directly typed
`canvas._root_bx4cr_1[data-type=contents]` inside the unique known beginning root,
which owns no PR marker. It is a real source page, not an empty beginning slide.
It is followed by pairs, a final singleton owning the only main-wrapper PR n=2,
an empty paired main END and one secondary recommendation. The first captured
source is followed by one guarded ordinary ArrowLeft to exact index 1; final
ArrowLeft reaches the paired END, leaving the recommendation inactive.

The native DOM collector recognizes a directly typed canvas only when it is
the sole contents node on the first slide. Adapter acceptance additionally
requires one of the explicit direct-first profiles and validated beginning ownership/geometry; direct
canvases elsewhere, duplicates or unknown beginning/END topology fail closed.
Native capture still requires the original Blob, full-frame identity draw,
matching source/canvas RGBA, bounded budgets, ordered slots and async stability.
No screenshot/re-encoding fallback or synthetic page is introduced. Native
signature and Python settlement include the direct-first role and owner.

The previous inventory sweep did not establish support for all 29 episodes.
Seven rows failed collection; only two were rechecked before the prior report.
The five unrechecked rows included 26207, which still failed. The new sweep and
full Batch/ZIP scope are recorded below; prior all-supported claims are withdrawn.
Five representative live episodes were captured and compared with ordered ZIP
members; other works and a separate independent source observer were not tested.

## Episode 108 direct-first final-PR without recommendation (2026-11-11)

Item/Source 47778, `KC_002911_S:KC_0029110010900011_E` (Episode 108),
uses `direct_first_final_pr` with no trailing recommendation. A fresh
shared-CDP observation reproduced the failure with 54 native slots:
`[1, 2 x 26, 1, 0]`. The unique known beginning root owns the directly typed
first canvas and zero PR markers. Final singleton index 27 owns exactly one
main-wrapper PR n=2. Empty index 28 owns exactly main END n=1,n=2 and is the
last slide; no secondary END/recommendation is present. The previous profile
required a recommendation after END, so it failed before capture.

The direct-first final-PR profile now accepts the observed zero/one trailing
recommendation forms. Inventory validation still requires exact beginning
ownership and geometry, one first singleton, paired middle, one final singleton,
one final PR and the empty paired END. An existing recommendation must still
pass all prior marker, owner, number, geometry and empty-slide checks. Absence
must be exact: no trailing slide or secondary marker. Other reader profiles
retain their established requirements; the paired-first final-PR zero/one
recommendation forms are documented below.

The final ArrowLeft guard receives a no-recommendation flag only for the
validated direct-first or paired-first final-PR layouts with exactly END+1
total slides. That mode rejects bridge/double-END combinations and requires exactly
two main END markers, correct ownership/geometry, one final content slot,
visible reader/PR and safe focus. All ordered sources must be captured before
the single key attempt reaches the immediately following empty END. Unknown
markers, missing/misowned/duplicate PR, extra slides/content, no advance,
skipped turns or asynchronous mutations remain fail-closed. Native Blob,
full-frame/RGBA proof, Core, access rules, pacing, max-pages and same-content
contracts are unchanged; no `note/00_core.md` update is needed.

A bounded source probe passed the production native proof for all 54 original
WebPs and verified ordinary turns through exact final index 27 -> 28. Proof
metadata and isolated artifacts are under ignored
`work/kadocomi/error-47778-20261111/`. This uses the production native observer,
not a separate independent source observer. Live scope is only the reported
Episode 108; no other episode sweep is authorized by this maintenance.

Normal CLI `batch run --limit 1` then completed only this episode in an
isolated SQLite online-backup Catalog, retaining the Watchlist's real URL scope
and archive settings and enabling only Source 47778 in the copy. Dedicated
output/library paths produced one 54-page ZIP and a succeeded/end CrawlRun
23107. All 54 ordered members passed CRC and WebP decoding and matched fresh
source SHA-256, byte lengths and dimensions; archive hash/size matched the
Artifact. The copied Catalog passed SQLite quick_check. Read-only before/after
audit confirmed the operational target's Source, pending Item, CrawlRuns and
Artifacts were unchanged. Other live candidates were not run. Exact evidence:
`work/kadocomi/error-47778-20261111/live-batch.log`, `source-proof.json` and
`audit.json`.

Validation: 17 focused new-topology browser tests passed (including a final
rerun after making the skip fixture land on a real wrong slide and asserting
exactly one key attempt). The affected browser selection passed 209 tests,
with another 6 existing direct/paired PR-END bridge positives passed separately;
all 7 adapter/native-capture unit tests passed. Total distinct affected tests:
222 passed, 0 failed/0 skipped. The browser selection covers the changed final-PR
ArrowLeft helper's final, double-END and bridge callers, both CSS directions,
exact Runner/Batch ZIP bytes, direct beginning faults, missing/duplicate/misowned
PR, final-slot/END faults, extra content/slides, no advance/skipped turns,
asynchronous PR mutation and the preceding mixed-final recommendation fix.
Global `ruff check src tests` and diff checks for this change passed. Full
repository, unrelated reader-profile integrations, Discovery/Policy selections
and separate Research/Probe pytest suites were not rerun: this is a bounded
site-local topology and key-guard extension; the previous 408-case capture
baseline is recorded below. Other live episodes and an independent source
observer were not run. Logs are under `error-47778-20261111/pytest-affected.log`;
the 209 deselected browser cases are outside that affected selection, not skips.

## Episode 10.1 direct-first mixed-final recommendation (2026-11-11)

Item/Source 47775, `KC_008463_S:KC_0084630001200011_E` (Episode 10.1),
uses `direct_first_mixed_final` with one trailing secondary recommendation.
A fresh shared-CDP observation reproduced the failure with slot counts
`[1,2,2,2,2,2,2,2,1,0,0]`: one directly typed first canvas in the unique
known beginning root, seven RTL pairs, a final singleton at index 8 owning
main END n=2, the empty paired main END n=1,n=2 at index 9, and one empty
recognized secondary recommendation at index 10. No PR marker is present.
The previous profile-selection branch accepted this direct-first mixed-final
only without the recommendation, fell through to the wrapped-first profile,
and failed before capture. This was a missing topology combination.

The direct-first mixed-final selection now accepts zero or one trailing
recommendation, retaining the existing exact secondary marker class, number,
ownership and positive contained geometry checks. The paired-first mixed-final
profile remains limited to its previously observed no-recommendation form.
The beginning owner, first singleton, paired middle, final singleton and exact
three main END markers remain required. Extra slides, missing/duplicate/misowned
secondary markers, content at/after END, unknown PR, no advance, skipped indices
and asynchronous mutations fail closed. Existing native Blob/full-frame/RGBA
proof, complete ordered capture, first/final ArrowLeft guards, max-pages,
same-content, access rules, shared Core and CLI/settings are unchanged.

A bounded source probe verified all 16 original WebPs and ordinary turns
0 -> 1 through 8 -> 9, leaving recommendation 10 inactive. A normal CLI
`batch run --limit 1` completed only this target in an isolated online-backup
Catalog with dedicated Watchlist/output/library paths: CrawlRun 23103,
16 pages, explicit END, one ZIP Artifact. All ordered ZIP members passed CRC
and WebP decoding and matched the fresh source SHA-256, byte lengths and
dimensions; archive hash/size matched its Artifact. The copied Catalog passed
SQLite quick_check. This comparison uses production native proof, not an
independent source observer. Read-only before/after audit confirmed the
operational target's Source, pending Item, CrawlRuns and Artifacts were
unchanged. No other live candidate was run. Metadata-only source proofs,
copy Catalog, CLI log, ZIP and audit are ignored under
`work/kadocomi/error-47775-20261111/`.

Validation: the focused new topology selection passed 16 tests; after the
negative-fixture image-count adjustment, its final affected subset also passed
16/0 failed/0 skipped. The full affected capture selection passed 408 tests,
0 failed/0 skipped (593.71s, 41 existing pytest-asyncio/Python deprecation
warnings): `tests/unit/test_kadocomi_adapter.py`,
`tests/unit/test_kadocomi_native_capture.py`, and
`tests/integration/test_kadocomi_adapter_browser.py`. Coverage includes both CSS
directions, exact ordered Runner/Batch ZIP, all previous reader profiles,
secondary missing/duplicate/wrong-owner faults, content at END/recommendation,
extra slides, invalid beginning/main markers, no advance/skipped turns and
unexpected/asynchronous PR insertion. Global `ruff check src tests` and diff
checks for this change passed. Full repository, separate Research/Probe test
suites and Discovery/Policy selections were not rerun because this changes only
site-local reader topology selection. Live verification was limited to the
reported target; other episodes and an independent source observer were not
run. Shared Core is unchanged, so `note/00_core.md` needs no synchronization.

## Remaining 40-candidate topology maintenance (2026-10-22)

The Item/Source 36662 failure is a separate unsupported layout from 36661:
`direct_first_mixed_final` has a directly typed first page inside the validated
beginning root, paired middle slides, a final singleton owning main END n=2,
and an empty paired main END. Its failed-run DOM and fresh settled live state
agree on `[1,2,2,2,2,2,2,2,2,1,0]` (18 pages). The previous fix only supported
PR-free direct-first content ending with two main END slides; it did not cover
this final singleton or the other remaining layouts.

A bounded CDP/Playwright inventory sweep inspected all 40 remaining pending,
available/free candidates 36662..36701 across the two batch works. Exact
markers, source-slot order, directly typed beginning ownership and contained
geometry are validated per profile; no unknown reader structure is accepted.
The new observed profiles are:

- `direct_first_mixed_final` (6 candidates) and `paired_first_mixed_final` (6):
  no PR; final singleton owns main n=2, immediately followed by paired main END.
- `direct_first_paired_end` (13): directly typed first page followed by zero or
  more pairs, paired main END, and either no trailing slide or exactly one
  recognized secondary recommendation. Zero middle pairs were observed on
  36668 (one page). `paired_first_paired_end` (1) has pairs from the first slide,
  paired main END and no trailing recommendation.
- `direct_first_secondary_end` (2) and `paired_first_secondary_end` (2): no PR;
  final singleton owns the sole main n=2 marker. The immediately following empty
  slide owns the sole recognized secondary END marker and is the exact terminal.
  Main n=2 on the content slide alone never establishes completion.
- `direct_first_pr_pair_double_end` (1) and
  `direct_first_pr_pair_recommendation` (4): directly typed first page, pairs,
  final singleton owning PR n=2, an empty PR n=1,n=2 slide, then paired main END.
  The former has one further paired main END; the latter one recognized
  secondary recommendation. Neither trailing slide is entered or captured.
- `direct_first_pr_pair_bridge` (4) and `paired_first_pr_pair_bridge` (1): all
  body slides after the optional direct-first singleton are pairs; then an
  empty PR n=1,n=2 slide, an empty PR n=1 / main END n=2 slide, and paired main
  END. The direct-first one-page case was observed on 36693/36696.

Direct beginning role/owner/geometry and the absence or exact ordered PR roles
participate in inventory settlement and native/Python async-change checks.
First direct content uses the existing guarded ArrowLeft. Mixed-final body
singletons use the existing final-END ArrowLeft guard. The new PR sequences
require complete ordered body capture before empty slides are advanced. Each
empty PR slide must settle twice; its exact inventory, metadata, visible
reader target and focus are checked before one ordinary ArrowLeft. The same
12-second bounded change wait must reach the next exact slide and ultimately
END; a failed key is not repeated. Empty PR slides are neither captured nor
terminal. Missing/misowned/duplicate markers, content at END, extra slides,
unknown geometry, no advance, skipped slides and asynchronous mutations fail
closed. Native source Blob/full-frame/RGBA proof, Core, access policy, settings,
CLI, max-pages and same-content contracts remain unchanged. No `00_core.md`
update is needed for this site-local change.

Thirteen bounded representative source probes covered the observed ordinary,
single-page, secondary-END and PR-sequence transitions. Every expected body
source passed the existing production native proof and reached the exact
terminal without entering later slides. These probes share the production
native observer; they are not an independent source observer. Dedicated
Watchlist, online-backup Catalog, source records, snapshots, CLI logs and audits
are ignored under `work/kadocomi/error-36662-20261022/`.

The focused new-profile selections passed 43 and 75 cases. Final local affected
capture regression passed **392 / 0 failed / 0 skipped** (529.53 seconds):
`tests/unit/test_kadocomi_adapter.py`, `tests/unit/test_kadocomi_native_capture.py`
and `tests/integration/test_kadocomi_adapter_browser.py`. The 41 warnings are
existing pytest-asyncio/Python deprecations. This includes the original wrapped
singleton/mixed-final profiles, legacy unrelated PR handling (one/three markers),
all new profiles, both CSS directions, source proof failures, exact ordered
Runner/Batch ZIP, malformed ownership/markers/content, secondary END faults,
no advance, skipped steps and asynchronous PR mutation. PR bridge no-advance
cases verify exactly one key attempt per bridge. Ruff (`ruff check src tests`)
and diff checks passed. No further live verification is running.
At the user's explicit stop request, the isolated normal CLI Batch was stopped:
36662..36668 had completed (7 episodes, 99 pages), and 36669 was interrupted.
The interrupted record remains running in the disposable copied Catalog; it is
not a successful or completed crawl. The normal Catalog's 40 Items and their
existing failure history were unchanged at the read-only audit. All seven
completed ZIPs passed ordered inventory counts, CRC, WebP decoding and Artifact
hash/length checks. Four of these episodes (51 pages), including all 18 pages
of 36662, also matched the fresh source hashes, byte lengths and dimensions.
The other three archives were not compared against separate fresh source records.
The stopped stock CLI run did not reach the PR-sequence candidates: their
ordinary live keyboard/source probes passed, and the new production bridge
orchestration is covered by local synthetic Runner/Batch tests; live stock-CLI
verification of that orchestration remains incomplete.
All-40 Batch/ZIP completion is explicitly unverified and will not be resumed
unless the user asks. The 194 planning skips are not test skips. The user will
report subsequent real-site failures. Per the user's 2026-10-22 instruction,
future maintenance must limit live verification to the reported target and
necessary bounded representative cases. Do not proactively run all-episode
inventory/capture/Batch sweeps; require a new explicit request for that scope. Separate Research/Probe, Discovery/
Policy and full repository suites were not run because only site-local capture
acceptance and transitions changed. Core and other sites are unchanged.

## Episode 9.2 direct-first double-END maintenance (2026-10-22)

Item/Source 36661, `KC_008463_S:KC_0084630001100021_E`, uses
`direct_first_double_end`: one directly typed first canvas inside the unique
known beginning root (zero owned PR), seven RTL pairs, then two consecutive
empty main END slides, each owning exactly n=1,n=2. Slot counts are
`[1,2,2,2,2,2,2,2,0,0]`; PR and secondary recommendation inventories are empty.
The two failed run DOMs and repeated fresh live snapshots agree. The previous
four-main-END branch assumed paired-first content with a final PR n=2 and
therefore raised `Kadocomi paired-first final PR role or geometry is unknown`
before capture. This was an unsupported topology, not a transient loading error.

The new profile requires validated direct-first beginning ownership and
positive contained geometry, at least one following pair, the exact ordered
four main END markers, no PR/recommendation, no additional slides, and no
content at either END. First-source capture is followed by the existing guarded
ArrowLeft to exact index 1. Subsequent turns, including the final pair, use the
verified ordinary overlay. Completion requires every ordered source slot and
exactly the first END; the second END remains inactive. Beginning/PR data stay
in settlement and native/Python async stability checks, including absence of PR.
Unknown structures, source-proof failures, no advance and skipped END fail closed.
Core, native Blob/full-frame/RGBA proof, access policy, CLI/config and output
contracts are unchanged; `note/00_core.md` needs no update.

A bounded live probe verified all 15 original WebP sources with the existing
production native proof and exact index 7 -> 8 overlay transition. A fresh
normal CLI `batch run --limit 1` completed the exact target in an isolated
SQLite online-backup Catalog (CrawlRun 13764, 15 pages, explicit END, one ZIP).
All ordered ZIP members passed CRC/decoding and matched the fresh source
SHA-256, byte length and dimensions; archive hash/size matched its Artifact.
At that checkpoint the original Item was pending and unchanged, with both
failed runs preserved; the user subsequently completed 36661 in the normal Catalog. Evidence/scripts/logs and the dedicated Catalog/library are ignored
under `work/kadocomi/error-36661-20261022/`. The source probe uses production
native proof, not a separate independent observer. At that checkpoint, other episodes in the
41-candidate batch were not run; unobserved layouts remain unsupported.

Previous checkpoint validation: the focused new-profile selection passed 21 cases; the final
capture selection passed **257 / 0 failed / 0 skipped** (340.76 seconds), covering
`tests/unit/test_kadocomi_adapter.py`, `tests/unit/test_kadocomi_native_capture.py`
and `tests/integration/test_kadocomi_adapter_browser.py`. Its 41 warnings are
existing pytest-asyncio/Python deprecations. Coverage includes all prior reader
profiles, both CSS directions, byte-preserved Runner/Batch ZIP, malformed
beginning roles, missing/wrong END, extra slides/content, unexpected and
asynchronous PR insertion, early/skipped END and no advance. Global
`ruff check src tests` and `git diff --check` passed. Full repository,
separate Research/Probe and Discovery/Policy suites were not run because only
site-local capture profile acceptance changed. Live metrics recorded one
completed target, zero retries and zero relevant HTTP errors. The 233 planning
skips in the dedicated Catalog are not test skips. Live execution of the
remaining 40 batch candidates and an independent source observer were not run.

## 第10話-2 direct-first PR/END maintenance

The `direct_first_pr_end` maintenance profile was observed on Item/Source 26207,
`KC_011605_S:KC_0116050001000021_E` (第10話-2). Its slot counts are
`[1,2,2,2,2,2,2,2,0,0]`: the unique beginning root owns the directly typed
first canvas and zero PR markers, followed by seven RTL pairs. Empty slide 8
owns exactly PR n=1 and main END n=2; empty slide 9 owns main END n=1,n=2.
There is no secondary recommendation or extra slide. The previous direct-first
profile required a final singleton with PR n=2 and therefore rejected this
different ending. Acceptance requires at least one middle pair, exact roles,
contained positive geometry, complete unique ordered slots and stable PR data.
After first-source capture, the existing guarded ArrowLeft must reach index 1.
After all sources, the ordinary overlay must reach the stable empty PR/END
slide; the existing guard, with direct-first ownership validation, allows one
ArrowLeft within the same bounded wait to reach the paired END. The empty
intermediate slide is neither captured nor completion. Missing/changed markers,
unknown roots, duplicate or misplaced canvases, early/skipped END and no advance
fail closed. Native source/RGBA proof, Core, access policy, pacing and guard
budgets are unchanged. Only site-local Python profile handling changed.

A fresh production-native source probe at 1904x985 captured all 15 WebPs and
reached index 9. The probe uses the adapter's Blob/full-frame/RGBA proof, not an
independent observer. The new full inventory sweep covered all 23 remaining
sources 26207..26229: 26207 required this extension; the other 22 matched existing
profiles. Evidence is under ignored `work/kadocomi/direct-first-26207-20261013/`.
CLI/config/output contracts are unchanged; verification uses dedicated Catalog,
Batch output and library paths, with the normal Catalog untouched.


Normal CLI Batch `--limit 23` completed all 23 exact targets (26207..26229),
347 pages, explicit END and one ZIP Artifact each in an isolated online-backup
Catalog (CrawlRuns 9381..9403). Every archive passed CRC and WebP decoding;
page counts matched settled inventories, filenames/order were contiguous, and
archive SHA-256/length matched Catalog Artifacts. All 15 ordered members of
26207 additionally matched the fresh source hashes, lengths and dimensions.
No separate fresh source-byte comparison is claimed for the other 22 episodes.
The normal Catalog's 23 Items remained Pending and existing failures were
preserved; only the isolated Catalog was completed. Packaging removed generated
page directories, so no retained per-run manifest is claimed. Evidence:
`current-inventory.json`, `failed-dom-topology.json`, `source-proof-26207.json`,
`batch.log`, `zip-audit.json` under the ignored directory above.

Final affected Kadocomi selection: **269 passed / 0 failed / 0 skipped**
(387.13s, 9 existing asyncio deprecation warnings), covering
`tests/unit/test_kadocomi_{native_capture,policy,discovery}.py` and
`tests/integration/test_kadocomi_{adapter,discovery}_browser.py`.
The focused new-profile selection passed 23 cases; an initial negative-fixture
failure was corrected to exercise early END through the actual keyboard path.
The final selection includes both CSS directions, byte-exact Runner/Batch ZIP,
missing/duplicate/misowned PR and beginning roles, invalid END/content topology,
no advance with exactly one bridge key, skipped/early END, and async PR mutation.
Global Ruff and diff checks passed. Full repository and separate Research/Probe
suites were not rerun because only the site-local profile and its existing
browser fixture changed. Other works and an independent source observer were
not tested. Shared contracts are unchanged; `note/00_core.md` needs no update.

After preserving the fixture's existing two-page paired-first minimum, final
focused direct/paired PR/END regressions passed 40 / 0 failed / 0 skipped
(47.91s). Live metrics `de66a848e24747c3a511236f8a28f3c1` recorded 23 completed,
0 failed/retry/403/429/5xx/challenge/CAPTCHA. The 118 skipped planning rows include
the deliberately excluded Items in the dedicated Catalog; they are not test skips.

## Legacy public-list Discovery contract (unconfigured target)

The adapter accepts HTTPS work-detail routes on `comic-walker.com` matching the strict `KC_<six digits>_S` work-ID shape and observed query forms. No-deadline free classification is work-independent for validated public rows without access gates. Default Full Discovery and scoped or archive-ordered runs use the native-history validation described above. Unconfigured Incremental and the default Full fallback for an expandable page without native data use the public-list path.

When a visible expansion button matching `\u5168{N}\u8a71\u3092\u8868\u793a` is present, the legacy path requires exactly one such control and validates the expanded row count against its declared total. When absent, it requires the strict complete native first/latest inventory and matches every active native ID, label and order to the public DOM. It uses the native marker validator, including proven trailing inactive runs. Two identical scoped snapshots 500 ms apart must settle within 12 seconds; native data and DOM are rechecked before emission. Missing native evidence, incomplete/mismatched public rows, ambiguous controls, changed identity and access-guard stops remain incomplete. Neither the current DOM count nor button absence alone proves exhaustion. Both forms buffer all rows and emit only currently public Sources newest-first, without native positions or inactive Sources.

The native parser recognizes observed WEB `normal`, `extra`, and `pr` episode types, requiring matching `internal.episodetype`; unknown types still fail closed. PR entries here are actual episode-list identities (for example a holiday illustration or comics announcement), not viewer advertisements. No capture profile or access rule is added by this listing support.

Live 2026-11-11 normal CLI Full Discovery using a dedicated Watchlist and online-backup Catalog passed all four enabled targets: KC_004915_S 7/0 new, KC_008463_S 7/0 new, KC_008719_S 3/1 new, KC_007220_S 5/0 new. The latter two had no expansion button. The first work's active native set and expanded DOM agree, including chapters 78/79; the operational Catalog already has both completed and the chapter-79 ZIP exists. No newer episode was present in the observed WEB inventory. The operational Catalog and Watchlist were read only. No reader/Batch execution occurred; evidence is under ignored `work/kadocomi/discovery-20261111/`.

Each episode row must be a direct `LI` with one episode anchor. Its unique `EpisodeThumbnail_title__*` title node must be inside that anchor. Work and episode IDs must match the supported URL shape; saved URLs omit query parameters. Source IDs are work-scoped as `work_id:episode_id`.

For expanded legacy lists, the only accepted non-episode list child is the observed ended-publication marker `\u305d\u306e\u4ed6\u306e\u8a71\u306f\u516c\u958b\u7d42\u4e86\u3057\u307e\u3057\u305f`. Each marker must be one attribute-free `LI` containing exactly one direct paragraph, no links, no episode title, and no other text. Multiple markers are allowed in distinct internal gaps, each directly between two episode rows with matching previous/next snapshot labels. For N declared episode rows, the count must be an integer in 0..N-1 (bool rejected). Every marker's direct-child index, text, and previous/next episode labels are part of the stable snapshot. Adjacent, leading/trailing or malformed markers, any other non-episode child, unstable snapshots, duplicate episode IDs, malformed rows, wrong-work URLs, ambiguous deadlines, gate-like text, and incomplete lists fail closed in this path. Markers do not count as episodes or create Sources; they do not identify missing episode IDs or lifetime order. The opt-in native-history path has its own observed internal/trailing marker validation; unobserved leading/all-inactive patterns remain fail-closed.

On 2026-10-15, live CLI full Discovery for `KC_004915_S` passed with two ended-publication gaps and 42 observed episodes (35 new / 7 known) in an isolated online-backup Catalog. All 53 existing Source identities/Item links/display positions, existing Item states/completion times/notes, CrawlRuns and Artifacts were preserved; 46 missing Sources became unavailable only in the isolated copy. The normal Catalog was unchanged. The affected unit selection passed 95 tests and browser-backed Discovery integration passed 11, with zero skips; Ruff and diff checks passed. Full suite, separate Research tests, reader capture and Batch execution were not rerun for this site-local listing fix. Evidence and current behavior are recorded in `note/12_kadocomi.md`; metadata-only live evidence is ignored under `work/kadocomi/discovery-diagnosis-20261015/`.

## Access and Catalog safety

The row deadline is read only from the observed `\u914d\u4fe1\u671f\u9650\uff1aYYYY/MM/DD HH:MM` label, separate from publication date and title. A future explicit deadline is classified free and saved as `free_until`; a later observed missing deadline clears stale expiry. Following Kadocomi's unflagged-public-row convention, validated rows without access restrictions or deadlines are `free` with NULL expiry for every work. Expired/equal deadlines remain unknown; purchase, paid (including bare `有料`), login, ticket, coin, point, rental and app gates, malformed deadlines, and unsupported list shapes fail closed. Current validated public rows are `available=true`.

The 2026-10-13 live full Discovery for `KC_011605_S` observed all 33 rows. In an isolated Catalog copy, Items/Sources 26230–26232 (第2話-2, 第2話-1, 第1話) changed from unknown to free with NULL expiry and became direct Batch candidates. All identities, display positions, 30 completed statuses, CrawlRuns and Artifacts were preserved. The normal Catalog was not changed. Refresh existing old rows with `discover --key midori-no-uta-shuushuu-gunfuu --mode full --catalog catalog.sqlite`; incremental mode can stop before reaching them. This verified listing classification and planning, not a new reader capture.

On the public-list path the adapter sets `allow_inferred_display_positions=False` and emits no global position hints. Existing positions stay unchanged and new positions remain NULL. A complete full Discovery can mark absent Sources unavailable; an incomplete full run cannot reconcile missing Sources. Incremental Discovery leaves unseen Sources unchanged. Reusing an external ID preserves Source, Item, Completed, CrawlRun, and Artifact history through disappearance and republication.

The shared Discovery service initializes `Work.title` from the dedicated Watchlist label and does not apply the adapter's `canonical_title`. Set that label to the actual work title.

## P3 Batch eligibility and CLI

`KadocomiSitePolicy` selects only `site=kadocomi`, `available=true`, `access_mode=free` Sources with a strict work-scoped `work_id:episode_id`. `free_until` may be NULL (no deadline was displayed at the last Discovery) or an aware future datetime. Expired/equal, malformed, or timezone-naive values fail closed. Quota, paid, unknown, owned, grant, rental, quota-resource, and grant-only paths are unsupported. Discovery classifies validated, unflagged no-deadline public rows as free for every work; the policy trusts Catalog's current `access_mode` classification and never infers free from NULL expiry alone.

The manual `crawl` CLI registry and Batch adapter/Policy registries include Kadocomi. Manual Crawl must use `--access-strategy direct`; the default `auto` is rejected. Batch keeps the generic pending-only Planner and Executor. The Batch adapter requires a canonical query-free exact episode Catalog target matching its configured external identity. Catalog eligibility remains governed by the current Source and `KadocomiSitePolicy`; capture opens that exact episode as its only main-document navigation. Candidate URLs and display positions are not renumbered or rewritten.

## P2 direct capture behavior

`KadocomiAdapter` accepts only `access_strategy="direct"`, rejects quota resources and entry-only runs, and requires an exact episode URL. Before Runner's single initial episode navigation, it installs an observer for the main-frame document response. It requires a successful final HTTP 200 response, preserves the configured work/episode identity through redirects, and verifies on that same page that exactly one visible H1 (`【order】work`), `og:title`, and `document.title` agree, with no visible dialog. Metadata hydration and the recognized native reader must settle within bounded waits. It performs no work-list navigation, reload, or second document navigation. P1 Discovery and P3 Policy remain the Catalog free/availability authority; source URL and manifest authority are retained.

The adapter installs a non-interfering observer before navigation. It preserves the original `URL.createObjectURL` and `drawImage` calls, retaining only bounded Blob references and immutable draw-time metadata. A capture succeeds only when the active unique Kadocomi reader slide has the next expected content slot or right-to-left spread; each canvas must map through its last full-frame identity `HTMLImageElement` draw to the retained Blob, and decoded Blob RGBA pixels must equal the finished canvas both before and after asynchronous byte reads. The original Blob bytes are returned unchanged as `.webp` / `image/webp`. Missing, changed, composed, transformed, oversized, or non-WebP proof fails hard. Locator and screenshot fallback are disabled.

The content slot inventory is derived from the live reader DOM. The explicitly observed reader profiles described above are accepted; the mixed-final profile supports two reviewed recommendation forms. Episode 4.1 starts with one canvas, continues with two canvases per content slide in physical right-to-left order, and stops at the paired `n=1`,`n=2` END slide; its observed trailing recommendation slide is excluded. The first-episode variant starts with one slot plus a PR item, has paired spreads, ends content with a single slot owning main END `n=2`, then requires the immediately following empty slide with main END `n=1`,`n=2`. Episode 79 starts with one content slot, has nine paired spreads, and ends content with a single slot owning `n=2`; its empty paired END is followed by one recognized recommendation slide. Episode 22.2 starts on an empty slide containing one visible beginning root and its owned PR marker, advances once with the observed ordinary `ArrowLeft` action, then has nine paired content spreads and a paired main END slide at index 10. Its recommendation at index 11 is excluded. The observed Episode 20.2 uses the same strict owned beginning-PR entry, five paired content slides, one final singleton owning main END n=2, and the immediately following empty paired END (n=1,n=2); there is no trailing recommendation. Episode 8.2 adds an empty beginning-PR slide with paired content, a final singleton with main-wrapper PR n=2, and an empty paired END. Episode 7.2 is content-first with at least one pair, a final singleton with main-wrapper PR n=2, an empty paired END, and one recognized trailing recommendation. These PR markers are not END markers. The accepted profile requires at least one paired content slide (end index >=3), not a fixed five-slide count. The beginning-slide rule applies only to this observed empty-first topology; PR metadata on existing content-first layouts remains outside their prior acceptance rule. For the mixed-final layouts, ordinary overlay turns are used through the final content slide; only after its unique slot is captured does a safe `ArrowLeft` action request the next slide, which must settle exactly one index later as the explicit empty END. The recommendation slide is never entered or captured. Marker class, number, slide ownership, positive geometry, and the entire slot inventory are revalidated. Any unrecognized marker, extra slide, content at/after END, missing transition, skipped index, or changed inventory fails closed. Evidence for these original seven layouts is limited to the observed routes on `KC_004915_S`; the additional `KC_011605_S` route is described below. The Episode 79 normal CLI run and independent all-20 source/RGBA-to-ZIP audit passed; final post-Discovery audit passed; live-evidence Reviewer and Lead gates passed; the prior Episode 79 milestone documentation review passed (Reviewer BLOCKING=0, NONBLOCKING=0). The bounded native capture currently covers at most 8,000,000 total decoded pixels per capture and 4 MiB per source Blob.

Local synthetic browser tests exercise the observed layouts through Runner and Batch-to-ZIP, keep source WebP bytes in order, and cover wrong Blob attribution, asynchronous canvas mutation, transformed draws, 404/500 responses, non-render, delayed or inconsistent metadata, visible dialogs, foreign-episode redirects, main and recommendation marker omissions/ownership/duplicates/wrong numbers, content at END or recommendation, extra slides, missing terminal pairs, reversed spreads, skipped turns, and final ArrowLeft transitions that do not advance. The original 21-slot layouts and their independent P2 source audits remain unchanged. The 38-slot implementation passed independent review, normal live CLI Batch/ZIP, and an all-38 independent source-byte/full-RGBA audit. Episode 79 passed live source proof for all 20 slots, reached the empty END without entering its recommendation, passed local tests and independent review (45 targeted tests, BLOCKING=0), and completed a normal CLI ZIP run. The separate all-20 independent source/RGBA-to-ZIP audit also passed. Those CLI runs predate direct entry; the post-change isolated Runner probe is recorded in `runbooks/kadocomi/PROGRESS.md`.

The local Kadocomi Batch integration test uses real Discovery, Catalog, Planner, Executor, Runner, and packager code with browser fixtures. It verifies byte-preserved WebP ZIP members for the observed reader layouts, exactly one canonical episode navigation, source identity, Watchlist/Catalog title and episode-label naming, Artifact registration, and Completed only after END. HTTP failure, non-render, foreign-episode redirect, missing END, main/recommendation marker faults, extra slides/content, and final no-advance leave the Item pending without ZIP/Artifact or without completion. Eligibility expiry remains covered by Site Policy tests; capture no longer repeats the work-list query. Previous P3 review results and current follow-up test results are recorded in `runbooks/kadocomi/PROGRESS.md`.

Earlier P4 checkpoint ZIPs and audits are historical. The final normal CLI sweep completed 15 selected target episodes across the initial and resumed runs, plus an Episode 22.2 control retest. Episode 8.2 and 7.2 ZIPs matched saved P0 source records; the 22.2 retest matched its P0 files. The first Episode 7.2 and 22.2 failures remain in run history; the control failure cause is unknown. The P4 ZIP audit did not use a fresh independent Blob/RGBA observer. Final post-Discovery/backup, Reviewer, and Lead gates passed; Final documentation review PASS (Reviewer BLOCKING=0; Lead accepted bounded scope). See `runbooks/kadocomi/PROGRESS.md` for evidence and limits.

The current adapter additionally supports `paired_first_double_end`, verified
on `KC_011605_S:KC_0116050001200031_E` (第12話-3): eight RTL pairs, a final
singleton owning the only main-wrapper PR `n=2`, then two consecutive empty
main END slides, each owning `n=1,n=2`. Together with the maintenance profiles described above, current support includes the strict profiles described above. It requires at least one pair,
the final singleton, no beginning/initial PR/secondary recommendation, exactly
four correctly owned END markers with valid geometry, and no additional slides
or content. All source slots must be captured before one guarded ArrowLeft
advances exactly to the first END; the second END stays inactive. Snapshot and
async capture checks track the final PR. Malformed topology, no advance or a
skipped END leaves Batch pending without ZIP/Artifact. The earlier independent
P4 gates cover the original seven layouts; this maintenance extension has local
browser tests and a fresh bounded live source/CLI/ZIP verification, recorded in
`runbooks/kadocomi/PROGRESS.md`. Access eligibility and native WebP proof are
unchanged by this capture extension. Current no-deadline access classification
is described in the Discovery contract above.

## Reader class compatibility (2026-11-18)

The original reader classes and the observed 2026-11-18 and 2026-12-20 builds
are supported.
The latter uses `_mainScreen_1omf6_1`, `.splide._root_uhrbw_1`,
canvas `_root_1ncjq_21`, overlay `_cover_1ncjq_33`, beginning root
`_root_1iarr_1`, and secondary END `_endOfBook_1iarr_51`. Observer, native
capture and every guarded page-turn path recognize these alternatives while
retaining unique screen/root, exact topology, source/pixel and navigation proof.
Unknown builds remain unsupported; there is no generic carousel fallback.

The December 20 saved diagnostic for
`KC_007220_S:KC_0072200001300021_E` retains the November screen/root and
beginning/secondary END classes, with canvas `_root_122tk_21` and overlay
`_cover_122tk_33`. These explicit alternatives are recognized by the observer,
native capture, overlay selection and guarded first/final-page turns. Other
canvas/overlay classes do not become supported by this change.

The old observer returned `root/screenCount=0` on the rendered reader and timed
out before capture. The reported `KC_019661_S:KC_0196610000600021_E` target
uses the existing `direct_first_final_pr` layout. A normal CLI crawl after this
fix saved all 12 native WebP pages, reached explicit END and created a ZIP;
all members passed CRC and decoded as 768x1092 WebP. Validation used dedicated
outputs, without writing the operational Catalog or rerunning the 12-item Batch.
Current evidence and limits are in `note/12_kadocomi.md`.

## Empty PR bridge to secondary END (2026-11-18)

The paired-first variant `paired_first_pr_secondary_end` is observed on
`KC_019661_S:KC_0196610000300021_E` (第2話-2), with counts `[2,2,2,2,0,0]`:
wrapped body pairs, an empty PR n=1 / main END n=2 bridge, then one empty
secondary END with null data-n. It requires at least one pair, no beginning
role, exact marker ownership/geometry and no extra content/slides. Normal
live CLI captured all 8 original WebPs and reached END; its ZIP passed CRC
and image decoding. Neither empty slide is captured. Source proof, PR async
tracking, complete ordered capture, two stable bridge snapshots and exactly
one guarded ArrowLeft are mandatory for both variants. Other candidates
were not run; exact results and limits are in `note/12_kadocomi.md`.

`direct_first_pr_secondary_end` supports the observed 第4話-3 target
`KC_019661_S:KC_0196610000500031_E`: first direct canvas, paired body,
an empty main-wrapper PR n=1 / main END n=2 bridge, then one empty secondary
END with null data-n. The observed counts are `[1,2,2,2,2,2,0,0]` (11 pages).
At least one body pair is required; extra slides, content at either empty
slide, unknown/duplicate/misowned markers and changed geometry fail closed.

After all body slots are captured, the bridge must settle twice before one
guarded ordinary ArrowLeft. Only exact advancement to the next secondary END
completes the run. No-PR profiles keep their previous rules. Native Blob/pixel
proof and PR async stability checks remain mandatory; empty slides are never
captured. Normal live CLI completed the target and its 11-member ZIP passed
CRC and WebP decoding. Other candidates were not run. Evidence, regression
results and limitations are in `note/12_kadocomi.md`.

## Paired-first final PR without recommendation (2026-11-18)

`paired_first_final_pr` now supports zero or one recognized recommendation
after the empty paired main END. The observed no-recommendation route is
`KC_019661_S:KC_0196610000500021_E` (第4話-2): `[2,2,2,1,0]`, final singleton
owning the sole main-wrapper PR n=2, then paired main END n=1,n=2. There is no
beginning root or directly typed canvas. At least one body pair remains
required, with exact marker ownership/geometry and no extra content/slides.

After all ordered body slots are captured, one guarded ArrowLeft must reach
exactly the next empty END. The recommendation form retains its strict
secondary marker checks. Native source/pixel proof, PR stability and all
failure guards remain mandatory. Normal live CLI captured the target's
7 original WebPs and reached END; its ZIP passed CRC and image decoding.
Other candidates were not run. Detailed evidence and tests are in
`note/12_kadocomi.md`.

## Final body PR and empty PR bridge to secondary END (2026-11-18)

`direct_first_final_pr_bridge_secondary_end` supports the observed 第1話
route `KC_019661_S:KC_0196610000200011_E`. Its counts are
`[1, 2 x 19, 1, 0, 0]` (40 pages): final body PR n=2, then an empty
PR n=1 / main END n=2 bridge, then the sole empty secondary END. The profile
requires exact marker roles/ownership/geometry, the validated direct beginning,
paired middle and final singleton, and no extra slides/content. All sources
must be captured before the final-body ArrowLeft; a second guarded key is
allowed only after two stable bridge snapshots and reaches exactly the next
secondary END. Empty slides are never captured or treated as early completion.
Source/pixel proof, PR async tracking and all failure guards remain mandatory.

Normal live CLI captured all 40 original WebPs and reached END; all ZIP members
passed CRC and decoding. Other candidates were not run. Initial unsupported
inventory errors now include bounded content-count and marker-position summaries
in the exception and adapter diagnostics, without source/Blob URLs or image data.
Detailed evidence, test results and limitations are in `note/12_kadocomi.md`.

## First body slide with a main END marker and a final PR bridge (2026-11-26)

`content_first_final_pr_bridge` supports the layout observed on 第9話②
(`KC_007947_S:KC_0079470001000011_E`) and 第9話①
(`KC_007947_S:KC_0079470001000051_E`). The first wrapped body canvas
shares slide 0 with main END n=1. Body pairs follow, then a final singleton
with PR n=2, an empty slide with PR n=1 and main END n=2, and an empty paired
main END. An optional recommendation follows as one empty secondary END slide.
After saving every body slot, the adapter makes one guarded ArrowLeft from
the final singleton and one from the stable PR bridge. It requires the exact
next slide on each turn and completes on the paired END. Live direct crawls
reached END with eight native WebP pages per episode. See `note/12_kadocomi.md`
for the validated marker layout and verification scope.

## Beginning slide with a secondary END and a final PR bridge (2026-11-26)

`beginning_end_final_pr_bridge` supports 第8話④
(`KC_007947_S:KC_0079470000900041_E`). Its empty beginning slide contains an
unnumbered secondary END inside the beginning root. One guarded ArrowLeft
opens the first body spread. Paired body slides lead to a final singleton
with PR n=2, then an empty PR n=1/main END n=2 bridge and the empty paired
main END. The adapter saves every body slot, advances once from the final
singleton and once from the settled bridge, and completes on the paired
main END. See `note/12_kadocomi.md` for the observed sequence and validation.

## First body slide with a main END and a single PR-pair bridge (2026-11-26)

`content_first_pr_pair_bridge` supports 第8話③
(`KC_007947_S:KC_0079470000900031_E`). A first wrapped body singleton
shares the slide with main END n=1 and is followed by body pairs.
The last pair advances by the regular hit-tested overlay to an empty
slide with PR n=1/n=2. With all body slots captured, the adapter makes
one guarded ArrowLeft from the stable PR slide to the paired main END.
The following empty secondary END is the recommendation. See
`note/12_kadocomi.md` for the live and regression evidence.

## Beginning and recommendation secondary ENDs with a PR-pair bridge (2026-11-26)

`beginning_end_pr_pair_bridge` supports 第6話②
(`KC_007947_S:KC_0079470000700021_E`). The secondary END inside the empty
beginning root identifies entry. One guarded ArrowLeft opens the first
body spread, and normal overlay turns advance through the body pairs.
After capturing every body slot, the adapter advances once from the stable
empty PR n=1/n=2 slide into the immediately following paired main END.
The second secondary END owns the subsequent recommendation slide.
See `note/12_kadocomi.md` for the observed marker roles and verification.

## Beginning secondary END layout settlement (2026-11-26)

The initial reader check allows up to four extra 150 ms polls when an
otherwise validated beginning secondary END has zero height on the active
first slide. The marker must gain positive, contained geometry and the full
reader inventory must settle before the entry key is sent. Persistent zero
height, invalid marker roles or geometry elsewhere still fail closed.
第5話⑤ was observed with a transient zero-height marker before it settled.

## First body slide with a main END and two PR bridges (2026-11-26)

`content_first_pr_pair_end_bridge` supports 第1話
(`KC_007947_S:KC_0079470000200011_E`). The first wrapped body singleton
shares main END n=1. Body pairs then lead to an empty PR n=1/n=2 slide,
an empty PR n=1/main END n=2 slide and the paired main END. The body
uses normal hit-tested overlay turns. After all body slots are captured,
each empty PR slide must settle and advance once by guarded ArrowLeft
to the exact next slide. Completion is on the paired main END. See
`note/12_kadocomi.md` for the observed marker roles and verification.

## Direct first slot, two PR bridges, and a trailing recommendation (2026-11-28)

`direct_first_pr_pair_bridge` also accepts the observed 第7話 shape
(`KC_007220_S:KC_0072200001300011_E`). The first singleton and nine body pairs
lead to two empty PR bridges and the paired main END. The adjacent empty
recommendation must carry the exact secondary END marker. The adapter stops
at the paired main END. Isolated live Batch verified 19 native WebPs in the ZIP.

After `UnknownPageStateError`, normal Batch can verify the exact episode URL,
visible body canvas, and absence of dialogs through a read-only check. It closes
the Page, records the failed Item, and advances to the next candidate.

## 第59話（後編）と2ページ告知の終了判定（2026-12-06）

第59話（後編）は、空の開始スライド内に番号なしの secondary END があり、
本文の見開きに続いて、空の PR n=1/n=2、空の PR n=1・main END n=2、
main END n=1/n=2 の順に並ぶ。開始から最初の見開きへ1回進み、
全本文を保存してから2枚のPRスライドを順番に通過する。

2ページの告知は、main END n=1 と同居する冒頭の本文1ページ、
PR n=2 と同居する末尾の本文1ページ、空の PR n=1/n=2、
連続する2枚の main END n=1/n=2 で構成される。本文2ページを保存し、
最初の空の main END ペアで完了する。両構成でマーカーの位置と所有関係、
スライド上の本文数、ページ送り先を検証する。WebPの全RGBA画素の照合には表示canvasと同じ
2Dコンテキスト属性を使う。対象と検証結果は `note/12_kadocomi.md` に記録する。

## 末尾の本文とPRが同居し、終了後に推薦が続く構成（2026-12-06）

冒頭は、main END n=1 を伴う本文1ページ、または番号なしの secondary END を
内包する空の開始スライド。本文の見開きに続き、最後の本文1ページと PR n=2 が
同居する。その後に空の PR n=1/n=2、空の main END n=1/n=2、推薦スライドが続く。
開始スライドがある場合は、マーカーを検証して最初の見開きに進む。最後の本文を
保存してからPR専用スライドを通過し、正規の main END で終了する。推薦の secondary END は
所在と形状を照合する。確認した対象は `note/12_kadocomi.md` を参照。

## 1・2ページの告知と第2話（後編）の終了判定（2026-12-06）

先頭の本文1ページが main END n=1 と同居する構成に、次の並びを追加した。

- 次の本文1ページが PR n=2 と同居し、空の main END ペアと推薦が続く。
- 本文1ページの後に空の PR ペアが1枚続く。
- 本文1ページと見開きの後に空の PR ペアが2枚続く。

後者2つでは最後の PR ペアの後に、空の PR n=1 と main END n=2 が同居するスライド、
空の main END ペアが続く。全本文を保存後、各PR専用スライドの安定を確認して1回ずつ進み、
空の main END ペアで終了する。5件の実サイト検証結果は [カドコミの実装ノート](../../../../note/12_kadocomi.md) に記録した。

## Paired body followed by two empty PR pairs (2026-12-08)

`paired_first_two_pr_pairs` recognizes the saved diagnostic layout of
`KC_002676_S:KC_0026760012000011_E`: two wrapped body pairs, two empty PR
n=1/n=2 slides, an empty paired main END and one secondary-END recommendation
(`[2,2,0,0,0,0]`). It uses the existing two-bridge sequence: capture all four
ordered native body WebPs, settle each PR slide and send one guarded ArrowLeft
to the exact next slide. Completion is at the main END; the recommendation is
not captured. Marker number, owner, geometry, source/pixel and async-change
checks remain required. No beginning role or extra content is accepted.
The CLI/access/output contracts are unchanged. Saved real-site diagnostics
and synthetic Chromium tests provide evidence; a new live crawl is pending
while another Batch owns the shared browser. See `note/12_kadocomi.md`.

## Operational validation

Use only a dedicated Watchlist and Catalog beneath ignored `work/kadocomi/`; never point at the normal user Catalog/output. Real-site browser access uses the existing shared Crawler Chrome through CDP and Playwright. The adapter does not launch Chrome or select a profile. Do not log in, buy, consume tickets/coins/points, access rental/purchased content, or bypass gates.

For phase status, exact observed counts, test commands, live results, uncertainties, and P2 source evidence, see `runbooks/kadocomi/PROGRESS.md`. Detailed phase contracts are in `runbooks/kadocomi/`.

Example isolated direct-only commands (using the already-populated dedicated Watchlist/Catalog):

```powershell
python -m screenshot_crawler.cli crawl --site kadocomi `
  --url https://comic-walker.com/detail/KC_004915_S/episodes/KC_0049150000400011_E `
  --access-strategy direct --output-dir work/kadocomi/manual-output `
  --library-dir work/kadocomi/manual-library
python -m screenshot_crawler.cli batch plan --site kadocomi `
  --catalog work/kadocomi/catalog.sqlite
python -m screenshot_crawler.cli batch run --site kadocomi `
  --catalog work/kadocomi/catalog.sqlite --output-root work/kadocomi/batch-output `
  --library-dir work/kadocomi/batch-library --limit 1
```

Always use a dedicated test Catalog, Watchlist and output root. P4 live validation uses separate fresh paths and must not reuse an already-completed item.
