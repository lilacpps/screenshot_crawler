# Championcross Ticket Implementation - Progress

Updated: 2026-12-19 JST
Branch: `feat/championcross-tickets`
Baseline: `main` / `e2562e481f204473d7afc6f4906fbcc5122641d7` (clean worktree)
Status: **P1/P2/P3/P4 passed independent gates. C4 direct recovery passed END/ZIP and artifact audit. P5 E1's Work Ticket receipt was persisted, but its Batch failed before capture and is never replayed. Work2 E4's automatic receipt remains unknown; separate read-only native reconciliation and a later zero-resource direct Run 2 completed Item 72 without retroactively confirming E4. E3C sent one exact Premium checkout POST and received HTTP 200; later read-only reconciliation observed stock 15→14 and a fresh purchased grant, but its automatic receipt and same-run capture remain unconfirmed and it is never replayed. A separate no-resource Run 6 completed Item 200 at END23/ZIP/Catalog; corrected independent artifact audit B0 passes using prior same-episode DOM layout evidence (not Run 6 DOM). E3D completed one exact normal Premium attempt for Source/Item 199 / episode `298f6ae5ce349`: receipt confirmed, stock 14→13, coins unchanged, no Work/gacha use, same-document Runner END25, ZIP and Catalog Run 7/Artifact 3 completed Item 199. Independent audit B0 verified capture slots 1–25, formats/hashes/progress/CRC/member order and hashes, visuals 1/13/25, and the separate site revisit. This completes Premium's same-run consumption-to-END/ZIP/Catalog verification. Two Premium debits are site-observed (E3C and E3D); only E3D has a confirmed automatic receipt. Work3 Source/Item 49 / EP `6cfec75258a9d` / Work `534bba8740256` completed one Work receipt and same-run END15/ZIP/Catalog Run 1/Artifact 1; its independent audit B0 passes. Both requested Work and Premium same-run paths are fully verified. The two successful same-run verifications used Work 1 and Premium 1; total site-observed Premium debits were 2 including E3C, whose automatic receipt remains unknown. Gacha and coin spend were 0; historical Work attempts remain separately ledgered. Premium same-document receipt proof uses one bounded auth/stock/episode/pinned-series read set, retains completed contradictions, waits for all valid pending auth/stock/episode reads, and caps expiry by earlier positive episode timers. The prior affected selections have 307 unique passes and 0 skips (145 unit, 162 browser); the possible-debit Work failure was WinError 206 before checkout and passed on a short basetemp; the unit fake-guard failure passed after fixing the test double. Prior failed attempts are immutable and never replayed.**

## Scope and authorization

The user supplied five URLs as Work entrypoints: episodes `b263c2524ab62` and `26b2bf85bcd8e`, plus Works `17c3325950e64`, `f67370b40ec1a`, and `534bba8740256`, and renewed authorization to verify Work and Premium through actual consumption, END/ZIP, and Catalog. Historical B1/C1 uncertainty is retained and never replayed. C2/C4 and Work2 direct Run 2 were separate no-resource runs. P5 E1 is a confirmed receipt with a failed pre-capture Batch. Work2 E4 is a separate checkout/reload with automatic receipt UNKNOWN; later read-only native proof enabled a separate direct Run 2 that completed Item 72, without changing E4's result. Premium E0 was read-only; P5 E3 opened the target's entry modal but stopped before confirmation and sent no checkout. E3C used one checkout and later read-only reconciliation confirmed one site-observed debit/grant, but no automatic receipt or same-run capture. Its later separate Run 6 direct recovery completed the Item with END/ZIP; the initial independent slot audit was corrected because its count-based range assumption conflicted with the observed physical slot origin at 2. E3D and Work3 subsequently completed the requested Premium and Work same-run consumption-to-END/ZIP/Catalog flows with independent audit B0; see the current outcome summary below. E3C, E1, and E4 remain immutable historical attempts and are not replayed.

P0 allowed bounded read-only probes only. P1, P2, and P3 implementation checks used synthetic local Playwright/Batch tests, with the live resource/action ledger remaining zero through P3. P4 Stage A saved one naturally free episode through production Runner/ZIP. Historical B1 had one unresolved Work request; C1 returned HTTP 200 without same-run native proof; C3 confirmed one Work Ticket use. None of these attempts is replayed. E3C used one Premium Ticket; its debit was later observed in a separate read-only reconciliation, while automatic receipt and same-run capture remain unconfirmed. Gacha remains zero. User settings, normal Catalog/Watchlist, and normal output were not edited.

## P5 E0 - read-only preparation for one Work and one Premium flow (Lead authorization, 2026-12-19 JST)

Purpose: prepare two fresh, exact candidates for the user's renewed request to
verify Work and Premium separately from confirmed consumption through END/ZIP
and Catalog in each normal execution. E0 is read-only: Work Ticket 0, Premium
Ticket 0, gacha 0, capture 0, save 0. Use existing shared CDP and the known
successful elevated transport; no launcher, normal Catalog/output, or user
settings. Work scope is one fresh dedicated Catalog/Watchlist for Work
`1b5a308a46824` (the Work linked by supplied trial episode
`26b2bf85bcd8e`), with one Full Discovery, actual first quota candidate, and
unarmed native/CTA preflight. Premium scope reuses the dedicated C3 catalog for
Work `113178d170944` and derives its first pending Premium candidate from the
actual plan; require fresh stock at least 2, exact native recovery eligibility,
and inspect only the unique `ifRead` confirmation modal. The one allowed modal
open must verify the target, `1枚`, `15日間`, and zero-coin terms; `rentConf` is
never clicked. No sibling Work tour, candidate substitution, or gacha is
allowed. Bound each page to 90 seconds and stop on 403/429/challenge. Close
owned Pages and session. Record sanitized identity, native and CTA/modal facts
only; no account IDs, cookies, raw payloads, signed URLs, images, or body text.
No consuming action is authorized until a separate code/test/Reviewer gate.

## P5 E1 - one Work normal Batch execution (Lead authorization, 2026-12-19 JST)

Lead authorized exactly one normal Batch execution for the actual first quota
candidate from the completed P5 E0 Full/plan: Source/Item 8, Work
`1b5a308a46824`, episode `0703caaf674a7`, in the dedicated P5 work Catalog and
Watchlist. Ceiling: Work Ticket at most 1; Premium and gacha 0. This is a
separate new attempt and does not replay B1, C1, or C3. Use only the
hash-authorized `.tmp/championcross-tickets/p5-work/root_p5_work.py` through the
existing elevated CDP session, with the real adapter/Batch/Runner, normal
pacing and guards, and isolated P5 output/library/metrics/capture snapshot.
No source or test changes during the execution. Require exact one checkout,
confirmed post-checkout grant/state, actual same-Page Runner END/ZIP and
Catalog completion. If dispatch or proof is uncertain or any gate fails, stop
without retry or another candidate; record the resulting Item/Run and grant
state. This was the ceiling for E1; the later user request renews
authorization for further necessary verification under a separate Lead
gate. E1 itself is never replayed.

### P5 E1 result and E2A body-readiness correction (2026-12-19 JST)

E1 sent one exact Work checkout and received HTTP 200. The exact same-target
reload also returned HTTP 200; fresh auth, target episode, and pinned `110..110`
native reads confirmed the positive finite Work grant and the production
callback persisted it. The Runner then failed before capture with
`AccessConsumptionUnconfirmedError`: the immediate readable-body check failed
while the Viewer shell/spinner was present. Item 8 remained pending; no page
capture, END, ZIP, or Artifact was produced. This is a confirmed receipt with
an incomplete Batch, not a successful END and not a debit-unknown result. E1
is preserved and never replayed.

The site-local Viewer readiness check now waits for the existing exact visible
body gate within the original 15-second readiness deadline. The wait bounds
the predicate and its polling awaits, preserves external cancellation, and
rejects a result after the deadline. It does not weaken the visible-body gate
or change capture/END checks. A corrected zero-resource normal Work initializer
using the saved E1 grant reached a readable Viewer; no checkout, capture, or
save occurred in that check.

Premium E0 read-only checks used the actual first planned candidate, Source/Item
200, Work `113178d170944`, episode `51e7a758cbc50`. Fresh account stock was 15;
the target's auth/native reads were positive and identified one eligible
`waitAndFree` target with positive recovery, `hasAccess=false`, and bonus
enabled. One exact `ifRead` opened a unique confirmation modal displaying
`枚` and `日間`; zero-coin terms were observed, and `rentConf` was not
clicked. Stock remained 15, no checkout/gacha was dispatched, and the owned
Page was closed. Report:
`.tmp/championcross-tickets/p5-premium/evidence/premium-e2-modal-readonly.json`.

Work2 read-only preparation completed for Work `f67370b40ec1a`, Source/Item 72,
episode `be2c01c19e134`. Full Discovery observed 75/75 records. The first
quota candidate's target identity matched; native auth, episode, and pinned
`1..5` reads were HTTP 200 with an exact false `waitAndFree` state, missing
timer/recovery, bonus enabled, and a unique visible actionable `wfRead`.
The production target-ready check passed and the route guard remained clean
and unarmed. A blue `チャージ済` marker was visible on the target episode
page; the preflight itself had no checkout, gacha, capture, or save. The later
E4 attempt is recorded separately below. Sanitized evidence is under
`.tmp/championcross-tickets/p5-work2/evidence/`.

The known inert `epBulkRentTrig` sibling is now permitted alongside the exact
unique `ifRead`; unknown siblings and price-bearing controls remain rejected.
The body wait and this narrow predicate have focused synthetic coverage:
three unit deadline/cancellation cases, two delayed-body normal/grant-only cases,
and three Premium sibling-predicate cases passed. The affected Viewer, Premium
Browser/Batch, and resolver Browser selection passed **141 tests, 0 skipped**,
with 13 pytest-asyncio deprecation warnings in 334.31 seconds using
`.tmp/p5-e2-affected`:

```powershell
.venv\Scripts\python.exe -m pytest -q tests/integration/test_championcross_viewer_browser.py tests/integration/test_championcross_premium_browser.py tests/integration/test_championcross_premium_resolver_browser.py --basetemp .tmp/p5-e2-affected --tb=short
```

The separate zero-resource existing-grant initialization and read-only Work2
preflight are live checks recorded above; neither clicked an access control.
No further resource action is authorized by this E2A change.

### P5 E4 - one Work2 normal Batch attempt and read-only reconciliation

Lead separately authorized one normal Batch attempt for the prepared first
candidate: Source/Item 72, Work `f67370b40ec1a`, episode `be2c01c19e134`.
The exact compact Work checkout received HTTP 200 and the exact same-target
reload returned HTTP 200. The attempt ended with
`AccessConsumptionUnconfirmedError` / `UnknownPageStateError` before capture.
The production consumption record was false while the guard/resource fact was
unknown; no Source expiry or `quota_started_at` was persisted. Item 72 remains
pending, with no capture, END, ZIP, or Artifact. There was no retry and this run
is never replayed.

A separate fresh read-only reconciliation returned HTTP 200 for auth, the exact
episode, and the pinned natural Work query `1..5`. The target episode number is
4. Both the episode and pinned-series rows now show `hasAccess=true`,
`waitAndFree`, and a positive bounded timer; episode recovery is valid. The
unique target identity matched and `wfRead`, `ifRead`, and `rentConf` were not
visible. This is current site-observed finite grant evidence, but does not
retroactively establish automatic receipt in the E4 Batch or invoke a Catalog
callback. The Work resource cooldown remains unpersisted. Root is diagnosing the
bounded observer/refresh sequence using only zero-resource checks; no checkout
retry or new candidate is authorized by this result. Sanitized attempt:
`.tmp/championcross-tickets/p5-work2/evidence/batch-outcome.json`; read-only
state: `.tmp/championcross-tickets/p5-work2/evidence/work2-native-reconciliation.json`.

## C0 exact-target read-only reconciliation (Lead authorization)

The user renewed the request to inspect the exact Stage B1 target. This C0
probe revisits only Source/Item 58, Work `17c3325950e64`, episode
`09c21ae455176`, using the existing shared CDP BrowserSession, a fresh owned
Page, and the previously successful elevated transport if needed. It must not
replay or infer the outcome of the historical B1 request.

First inspect the exact episode page for canonical/header/Work identity,
positive authentication, native episode and exact pinned Work-series
`10..10` observations, access type, `hasAccess`, timer/recovery state, and the
target-local actionable controls. A blue Work-level `チャージ済` marker, if
observed, describes Work Ticket availability only; it is not proof that this
episode has a rental grant. If the charge-status UI exists only on the Work
root, one read-only navigation to exactly `/series/17c3325950e64` is allowed to
inspect that status. Do not tour list ranges, click controls, or request sibling
episode APIs.

Use a temporary route that aborts every non-GET before dispatch, redirects and
off-target main-frame navigation. Permit only the selected document and the
minimum same-origin auth, target-episode, and exact same-Work native access GETs
needed for each page; no other Work, episode, or range lookup is allowed.
Maximum 90 seconds per page. Retain only response status, positive-auth and
identity booleans, bounded native access type/boolean/timer/recovery state,
visible CTA/charge-status labels, guard counters, and a sanitized timestamped
summary. Never retain account IDs, raw payloads, credentials or signed URLs.
Checkout, gacha, capture, and save budgets are all **0**. Close the owned Page
and disconnect afterward. Stop and report UNKNOWN on any 403/429/challenge,
identity conflict, incomplete native state, or unclear charge-status meaning.
No consuming follow-up is authorized by this C0 contract.

### C0 result (2026-12-18 12:44 UTC)

The fresh exact-episode page completed in 4.03 seconds. It matched the Stage A
Catalog Source/Item 58, canonical episode URL, unique episode header, Work hash,
and Work link. Authentication was positive (HTTP 200). The exact episode
observation and pinned Work query `10..10` were HTTP 200 and uniquely matched
episode `09c21ae455176`: `hasAccess=false`, `accessType=waitAndFree`, timer
missing, episode recovery missing, `isDisableBonus=false`, and episode number
10. Natural same-Work windows `1..5` and `63..67` omitted this target; the
exact `10..10` response contained it. No conflicting or incomplete response
was reported.

The settled page had one visible, enabled, uncovered `wfRead`, no `ifRead`, and
one hidden `rentConf`. The adapter's read-only Work control readiness check
returned true. One visible exact `チャージ済` text marker appeared on this
episode page; its computed text color was white, and its background color was
not recorded. No Work-root navigation was needed. Per the user's clarification,
this marker concerns Work Ticket availability; it does not indicate an episode
grant. The target remains explicitly ungranted in both native observations.
The missing recovery field alone is not proof of readiness; the positive auth,
exact native row, `isDisableBonus=false`, and unique visible actionable control
form the observed ready-to-act conjunction. No click was made.

This matches the pre-B1 target state (false `waitAndFree`, missing timer and
recovery); it does not resolve whether the historical B1 request reached or
changed the server. The route guard had no violation, checkout and gacha
requests were not dispatched, and the 15 observed non-GET requests were
aborted before dispatch. One off-target main-frame navigation was aborted.
No 403, 429, or challenge was observed. Capture/save remained zero. The
sanitized report is
`.tmp/championcross-tickets/p4-c0/evidence/c0-target-readonly.json`.
B1 remains Work confirmed 0 / uncertain 1 and is not replayed; no consuming
follow-up has been performed or authorized by this result.

Synthetic pytest basetemps use short ignored `.tmp/ct-p1-*`, `.tmp/ct-p2-*`, and `.tmp/ct-p3-*` paths for Windows/TEMP constraints. Any later live Catalog, Watchlist, output, library, and metrics destinations must remain under `.tmp/championcross-tickets/`.

## P4 C1 - one normal Work attempt (Lead authorization)

After the fresh C0 read found the exact `チャージ済` marker while the target remained ungranted and Work-ready, Lead authorized one new normal Batch attempt for Source/Item 58, Work `17c3325950e64`, episode `09c21ae455176`. This is not a replay of historical B1. The C1 ceiling was one newly authorized Work Ticket attempt total; Premium and gacha were zero. The reviewed actual-planner/production Runner harness was executed once through the existing shared CDP session using the previously successful elevated transport. Source guards, pacing, max-pages, same-content limits, and the candidate identity were not changed.

The dedicated Stage A Catalog/Watchlist are reused. C1 output, ZIP, metrics, and audit snapshot stay under `.tmp/championcross-tickets/p4-stage-c1/`. Execute the reviewed, authorization-gated harness exactly once. Require target-bound positive native grant and confirmed resource consumption for a completed Batch result; retain actual Runner END/ZIP and the pre-packaging audit copy. On 403/429/challenge, identity conflict, or an unknown post-dispatch result, stop without retry. Any follow-up must be a separately authorized read-only C2 reconciliation; no second click is authorized here.

### C1 outcome, C2 observation, and direct-test authorization (2026-12-18)

C1 emitted one exact target Work checkout request with the compact
`articleIds` payload; the request was fetch, main-frame, non-navigation,
`text/plain;charset=UTF-8`, and received HTTP 200. The guard later stopped at
`unexpected_navigation`; there was no post-dispatch native refresh in that
Batch. The adapter reported consumption false but the resource-consumption fact
was unknown, so no debit, cooldown, or grant was manually committed. Item 58
remained pending with no Artifact. C1 is not retried.

A fresh C2 read-only page then returned HTTP 200 for authentication, exact
episode, and unique pinned Work point query `10..10`. Both exact native rows now
show `hasAccess=true`, `accessType=waitAndFree`, and a valid positive timer;
episode recovery is valid and `isDisableBonus=false`. The prior visible
`wfRead` and `チャージ済` label are absent. This is current native
grant evidence; it does not retroactively change C1's Batch consumption result.

One production Full Discovery on the dedicated Stage A database completed for
only the exact Work: observed 67, new 0, known 67, complete=true,
stopped_reason=exhausted. It persisted Source 58's finite expiry
`2026-12-21T21:46:57.995032+09:00`; `quota_started_at` remained null, Item 58
remained pending, Artifact count remained zero, and Work resource state remained
null. This records the observed grant through production Discovery, not a
manual ticket-consumption commit.

Lead authorized one **direct/no-resource** actual Batch candidate for the same
pending Item 58 using its persisted finite grant and the dedicated Stage A
Catalog/Watchlist. Work, Premium, and gacha budgets were all **0**. The reviewed
harness at `.tmp/championcross-tickets/p4-stage-c2/root_stage_c2.py` was run
once through shared CDP; actual Runner END and normal ZIP/Artifact persistence
passed. Full result and independent audit are recorded in the C2 section below.

## P4 C2 production direct result and Work reload correction

The C2 direct/no-resource Batch used the finite grant persisted by production
Full Discovery; it did not use or confirm a new ticket action. The actual
Runner returned END/end with 16 pages, `entry_confirmed=false`, and one ZIP
Artifact (9,800,488 bytes). The pending Item 58 became completed, Source 58's
expiry remained unchanged, Work Ticket resource state remained null, and no
checkout or gacha request occurred. Independent audit confirmed all 16 WebP
images decoded at 832x1200, manifest/progress covered bodies 1..16, ZIP order,
CRC and hash matched, and Catalog Run 3/Artifact 1 plus first/middle/last
visuals passed. Audit report:
`.tmp/championcross-tickets/tester/p4/c2-independent-artifact-review.md`.

The exact Work-root read-only probe found the canonical Work root and positive
auth but no exact charge-status label or countdown there; target row and user
listing state were unknown on that page. The C0 `チャージ済` availability
marker was observed only on the exact episode page before C1. Do not equate
that Work-availability marker with target rental status.

Static served-client inspection found the Work checkout success callback
reloads the current document (`function F(){window.location.reload()}`). C1's
exact checkout returned HTTP 200, but the guard stopped at
`unexpected_navigation` before same-run native reconciliation; consumption
remains unconfirmed. A narrowly scoped synthetic correction permits one exact
canonical same-episode main-frame GET only after HTTP 200 from the exact
accepted Work checkout Request. The permit is consumed before document
transport, constrained to the existing reconciliation deadline, and revoked on
every entry exit. Work reconciliation requires positive same-account auth plus
exact target episode and pinned-series requests that all start strictly after
the reload; current-grant checks require the same three-request generation.
The positive proof cutoff is the later of checkout start and reload start.
Existing hard-error, denial, contradiction, and 403/429 scans still cover all
post-dispatch observations, including those before reload. Old precheckout auth
and pre-reload native rows cannot prove the new document. Missing or pre-reload
observations wait only within the bounded deadline; wrong, negative, or
malformed fresh evidence stops without confirming consumption. Premium and
same-document/direct flows are unchanged. Synthetic coverage includes normal
and grant-only reload, delayed auth start, missing/wrong-account auth,
pre-reload native rows, wrong URL, and one-shot reuse.
The live C1 navigation itself remains unverified because its guard rejected the
reload; C2 native/Discovery/direct evidence is separate and does not
retroactively confirm C1.

## P4 C3 read-only first-candidate preparation

After the corrected C1/C2 work, the Lead delegated a read-only C3 preparation
for the first actual-planner candidate on Work `113178d170944`; this did not
authorize entry or a ticket action. Full production Discovery completed on
that one Work: 206 observed/new, exhausted, Work page HTTP 200, no 403/429.
The planner selected Source/Item 201, episode `6759fc2ecbd44`, as its first
Work Ticket candidate. The corrected exact-target preflight passed document,
canonical/header/Work-link, auth, episode, and pinned point-query identity
checks for episode number 6. The unique native episode and series rows both
reported `hasAccess=false`, `waitAndFree`, missing timers, missing recovery,
and bonus not disabled. The settled DOM had one visible/enabled/uncovered
`wfRead`, one visible `チャージ済` marker, no `ifRead`, and a hidden
`rentConf`; the production readiness result was ready and the guard was
unarmed/undispatched. Fifteen non-GET requests and one off-target navigation
were blocked; checkout, spin, capture, and save were all zero. A first helper
attempt omitted `resolve_initial_navigation_url`; it is classified as a setup
error and not transport evidence. The successful corrected read-only report is
`.tmp/championcross-tickets/p4-stage-c3/evidence/c3-target-readonly-retry.json`.
No C3 ticket action is authorized by this preparation.

During C3 preparation, a separate zero-resource lifecycle probe reloaded the
already-granted C1/C2 target, Work `17c3325950e64`, episode `09c21ae455176`,
once in place. Both document responses were HTTP 200. After the second
document response, the live client issued fresh auth, exact episode, and
same-Work series reads; each returned HTTP 200. No non-GET request was
dispatched, and Work, Premium, gacha, capture, and save remained zero. This
supports the ordinary client's refresh behavior only; it is not a test of a
checkout-triggered reload. The charge controls were absent because the target
was already granted. Sanitized evidence:
`.tmp/championcross-tickets/p4-stage-c3/evidence/c3-same-page-reload-readonly.json`.

## P4 C3 - one normal Work Ticket candidate (Lead authorization)

After final source review and the C3 read-only preflight, Lead authorized one
actual normal Batch candidate: Source/Item 201, Work `113178d170944`, episode
`6759fc2ecbd44`. The total action ceiling is one Work Ticket attempt, with
Premium and gacha at zero. Operator: ticket implementer through the existing
shared CDP session. Use only the authorization-gated harness
`.tmp/championcross-tickets/p4-stage-c3/root_stage_c3.py`; output, metrics, and
audit snapshots stay under `.tmp/championcross-tickets/p4-stage-c3/`. Success
requires the exact checkout response, one exact same-target reload, fresh
post-reload auth/episode/pinned `6..6` proof, confirmed resource persistence,
and actual same-Page Runner END/ZIP. An uncertain or failed attempt is never
replayed; use only the separately authorized read-only reconciliation after
failure.

### C3 outcome and read-only reconciliation

C3 dispatched one exact Work checkout request and received HTTP 200, followed
by one exact same-target reload with HTTP 200. Fresh auth, target episode, and
pinned `6..6` series reads returned HTTP 200; the target-bound Work grant was
confirmed and persisted. Source 201 now has a positive finite grant through
`2026-12-21 22:50:56 +09:00`; its Work Ticket state records the use. No other
resource was used. The Runner then stopped with
`AccessConsumptionUnconfirmedError` caused by `UnknownPageStateError`, with
guard reason `off_target_episode_api`. Item 201 remains pending; no Runner END,
capture ZIP, or Artifact was produced. The confirmed debit is preserved and
will not be replayed.

The separate exact-target read-only reconciliation returned HTTP 200 for the
document, auth, episode, and pinned `6..6` response. Both native rows matched
the target and Work and reported `hasAccess=true`, `accessType=waitAndFree`,
and positive timers; episode recovery was valid and bonus was not disabled.
The observer derived a finite current native expiry through
`2026-12-21 13:50:57 UTC`. The page had no `wfRead`, `ifRead`, `rentConf`, or
`チャージ済` marker. Fourteen non-GET requests were blocked before dispatch,
one extra document navigation and one same-target auxiliary episode API GET
were also blocked, and no 403/429 occurred. Work, Premium, gacha, capture, and
save budgets for reconciliation were zero.

The blocked API request observed during this separate read-only page was
`GET /api/episodes/6759fc2ecbd44/like` with a query, `fetch`, main-frame,
non-navigation, and no `purpose`/`sec-purpose` prefetch flag. It was aborted
before dispatch. It was a same-current-episode suffix, not a sibling episode,
and no matching same-document episode anchor or next/previous control existed.
The C3 Batch retained only the broader `off_target_episode_api` guard reason,
not that request's path; the read-only shape is consistent with the failure but
does not prove it was the exact triggering request. Sanitized reconciliation:
`.tmp/championcross-tickets/p4-stage-c3/evidence/c3-post-checkout-readonly.json`.

The production guard now has a narrow Work-only exception for this exact
same-target `/like` GET shape: it aborts before dispatch without setting a
violation or treating the response as proof. Wrong-target, other suffix/query,
non-GET, iframe, and navigation requests remain fatal; Premium behavior is
unchanged. Synthetic regression tests and independent review are required
before using the saved grant for a direct Batch retry. No further ticket
action is authorized or needed for C3.

## P4 C4 - zero-resource existing-grant Work entry check (Lead authorization)

Lead authorized one bounded exact-target probe using Source/Item 201,
Work `113178d170944`, episode `6759fc2ecbd44`, and only the finite grant
already persisted by C3. Operator: ticket implementer through existing shared
CDP. The isolated helper
`.tmp/championcross-tickets/p4-stage-c4/evidence/root_existing_work_entry.py`
requires fresh positive native proof, initializes the normal existing-grant
Work path, blocks all non-GETs, and has a checkout-arm tripwire. The exact
current-episode `/like` GET is delegated to the production guard. Work Ticket,
Premium, gacha, capture, and save budgets are all zero. Required result is a
clean Viewer initializer with the auxiliary request aborted by the production
guard and no resource action; this does not authorize the C4 direct Batch run.

The first probe proved fresh native access and production guard handling of the
same-target `/like` GET, but its outer route also blocked ordinary GET APIs.
The initializer stopped with `UnknownPageStateError`; this was a probe-harness
limitation and not evidence of a production Viewer failure.

The first probe was limited by its outer route blocking ordinary GET APIs. A
corrected zero-resource probe allowed normal GETs through production routing
while still denying every non-GET and delegating the exact `/like` request to
the production guard. It reached the existing-grant Viewer with no charge or
entry controls, confirmed fresh positive native access, and observed the
same-target `/like` GET aborted before dispatch with no guard violation. No
checkout, capture, or save occurred. Lead then authorized one direct,
no-resource Batch recovery for this same saved Source/Item 201 grant. Operator:
ticket implementer through existing CDP. Harness:
`.tmp/championcross-tickets/p4-stage-c4/root_stage_c4.py`; authorization and
isolated Catalog/output/metrics/capture snapshot paths are under
`.tmp/championcross-tickets/p4-stage-c4/`. Work Ticket, Premium, and gacha
budgets are all zero. Acceptance is actual Runner END, ZIP, Catalog completion,
and artifact audit using the saved C3 grant; no checkout or retry.

The corrected production-GET probe passed: document, auth, exact episode and
pinned `6..6` series were HTTP 200; both native rows showed matching positive
finite `waitAndFree` access. The actual existing-grant Work initializer reached
Viewer readiness. It observed the same-current `/api/episodes/6759fc2ecbd44/like`
GET with a query, `fetch`, main-frame, non-navigation, and no prefetch flag;
the production guard aborted it before dispatch without violation. The page
had no `wfRead`, `ifRead`, `rentConf`, or visible `チャージ済` marker. No arm,
checkout, capture, save, or resource use occurred. Sanitized report:
`.tmp/championcross-tickets/p4-stage-c4/evidence/c4-existing-work-entry-production-get.json`.

C4 direct recovery passed. The actual Runner recorded `stop_state=end`,
`stop_reason=end`, and 23 pages; Batch completed Item 201 with Run 2 and one
ZIP Artifact (10,264,444 bytes, SHA-256
`dc110e39923f3765c47db9a0aba4c0446fb6d7f69add21179c3648b26910e109`). The
Source retained its finite grant; its expiry advanced by the native callback's
0.186209-second delta. `work_ticket` state and cooldown were unchanged. No
checkout request, ticket consumption, gacha POST, or Premium action occurred.
Independent audit verified all 23 WebP/VP8L members decode and match manifest
slots 1–23, progress and actual END; ZIP CRC/order/member hashes and Catalog
Artifact/Run/Item state matched. First/middle/last pages were visually coherent.
Audit report: `.tmp/championcross-tickets/tester/p4/c4-independent-artifact-audit.md`.
All non-GETs were blocked before dispatch; Work, Premium, gacha, capture, and
save remained zero. This is not an entry-ready result and does not affect the
separate C3 debit or grant. Sanitized output:
`.tmp/championcross-tickets/p4-stage-c4/evidence/c4-existing-work-entry.json`.

## P0 evidence and limits

- The supplied episode pages, their canonical Work roots, and the three supplied series roots were inspected through the already-running shared CDP browser. Probes aborted mutating requests before dispatch. No complete Work listing was traversed.
- Episode `b263c2524ab62` resolved to Work `113178d170944`. Its natural current-episode response matched the episode and Work identities and reported `hasAccess=false`, `accessType=waitAndFree`, and `isDisableBonus=false`. The episode timer and `series.waitAndFreeRecoveryTime` fields were omitted. After a bounded settle, one visible, enabled, uncovered `wfRead` was present; `ifRead` was absent and `rentConf` was only inside a hidden closed dialog.
- Episode `26b2bf85bcd8e` resolved to Work `1b5a308a46824` and showed a direct trial Viewer with a matching `hasAccess=true`, `accessType=trial` series row.
- Each supplied series root returned its exact canonical URL and ten unique rows in the initial range. The first visible ranges showed paired Work/Premium ticket markers on some rows. The other episode-linked Work's first range contained free/paid entries and no quota row. These were bounded initial-range observations only.
- Natural `/api/userPoint` supplied integer `bonusValue` and `paidCoin` fields; account values were not retained. Supplemental read-only home/gacha checks supplied `canRollGacha` and `gachaTimes` schema. No popup was visible.
- Served Work client code confirms the current `wfRead` action is authenticated and target-bound, requires falsey recovery state, and posts exactly `{"articleIds":[<current episode id>]}` before refreshing that episode/Work identity. This is client evidence, not a live consumption result.
- Supplemental static JS inspection confirms the Premium predicate `!isDisableBonus && userBonusTicket > 0`, exact one-ticket rental payload `{"articleIds":[episodeId],"amount":0,"ticketCount":1}`, a one-ticket / 15-day modal, and a bodyless `/api/gacha` POST whose client retries after 429. The gacha UI anchor is `a[data-e2e="gachaExecBtn"].gacha-btn.mode-user`. The modal was not opened. The actual checkout result, post-debit grant/timer, spin result, and popup behavior remain unknown.

## Implemented P1/P2 behavior

- Resource passes are Work then Premium for normal Batch and grant-only `all`. Work remains an exact Catalog episode path with its 23-hour local cooldown and one-candidate-per-Work limit. Only Premium opts into live per-Work stock resolution; its planner pool has no per-Work quota limit.
- Premium resolver reads fresh account stock, clips Catalog-ordered candidates to the first N, preflights only the first candidate, and stops before entry navigation when stock is zero. Work-ready state skips Premium for that Work. Authentication contradictions on gacha or the target episode are fatal; the target account and stock are rechecked against the resolver proof before a selection is returned.
- Eligible optional gacha requires authenticated `canRollGacha=true` and `gachaTimes=0`. One possible bodyless dispatch is latched across resolver pages in the BrowserContext; late dispatch and a client retry after 429 are denied. After the five-second settle, stock is freshly read. Optional UI failure recovers only through read-only checks; authentication contradictions stop. Unknown popups are not dismissed.
- Premium entry revalidates target identity, authentication, stock, coins and native access. It opens one exact `ifRead`, accepts only a unique confirmation dialog showing `1枚` and `15日間`, and allows one exact zero-coin, one-ticket checkout. Cost and term are checked again after native refresh and at the confirmation boundary.
- Consumption requires HTTP 200, same account, stock reduced by one, unchanged paid coins, and fresh same-target native `purchased/hasAccess=true` access with a positive expiry no longer than 15 days. A newer shorter native timer constrains expiry. Premium does not update Work state or use the Work timer cap. Confirmed consumption persists before Viewer readiness; unknown post-dispatch outcomes stop without replay.
- Normal Batch uses the same Page through END and ZIP. Grant-only ends at END with zero pages/Artifacts and a pending Item. A later Viewer failure keeps the confirmed Premium grant while leaving the Item pending.

## P3 approved contract and bounded probe

Purpose: preserve and reconcile finite Work/Premium grants across Full and
Incremental Discovery, permit already-active eligible grants on the direct path
without new ticket use, and connect exact same-document public-free proof to
the existing quota refresh/replan path.

Bounded read-only observation: one shared-CDP Page opened the supplied Work
`17c3325950e64` at its canonical root. The canonical link was exact, there was
one Work heading, the initial public listing structure was unique, one
`/api/auth/session` response was positive and consistent in that Page, and no
403/429/challenge was observed. Natural `/api/series/access` requests used exact
query windows `seriesHash=17c3325950e64, episodeFrom=1, episodeTo=5` and
`seriesHash=17c3325950e64, episodeFrom=63, episodeTo=67`. The latter window had
five unique episode IDs, each matching one canonical public row link in the
initial page; its optional body Work ID was absent. The evidence supports
binding those rows through the exact query hash and same-page canonical links.
No raw account ID or response body was retained.

Observed matching state combinations on the initial page (all had
`mode-read=false` and no rental marker): three public quota-icon rows had
`hasAccess=false`, `accessType=waitAndFree`, and a missing timer; one public paid
row had `hasAccess=false`, `accessType=paidContent`, and a missing timer; one
ordinary public-free row had `hasAccess=true`, `accessType=trial`, and a missing
timer. The `trial` combination confirms public free only; it is neither a grant
nor an explicit grant denial. No positive rental was observed. Served client
source independently shows that read-history `mode-read` is not required for
the exact rental marker.

Probe limitations: the first run's page load generated same-origin Next
prefetch GETs for episode paths outside the intended scope. No non-GET was sent;
mutating requests were aborted before dispatch. The one approved rerun blocked
all episode and other-range prefetches, unrelated APIs, images, off-host GETs,
redirects, and extra main-frame navigation; it allowed only the initial Work
page, static scripts/styles, authentication, and bounded same-Work native
windows. That run's `probe_valid` summary flag remained false because a range
link validator compared the final path segment with the Work ID and therefore
misclassified valid `/new`/numeric controls. Do not use that flag as evidence or
claim a complete Work traversal. Retain only the individually validated facts
above. Both Pages were closed and CDP sessions disconnected. No resource action,
image/body capture, or save occurred. Sanitized summaries are under
`.tmp/championcross-tickets/p3/`.

Expiry reconciliation (approved):

| Observation | Persisted finite expiry | Access mode |
| --- | --- | --- |
| Fresh positive native row, authenticated same Page/account, exact Work query and unique exact episode row, recognized type, bounded positive integer timer | Set from that request's start time plus remaining seconds minus one second. `waitAndFree` is capped at 72 hours; `purchased` at 15 days. A new fresh positive native timer may replace an earlier deadline, including a future deadline, to represent a verified renewal. | Keep the independently classified public mode. Never map `purchased` to `owned`. |
| Same-run display countdown for an exact identity-matched active rental, with more than the existing one-hour safety buffer | Set a conservative deadline only when no fresh positive native timer is available and no future stored deadline exists. Preserve a future stored deadline; display evidence never extends or shortens it. Near-expiry display is no update. | Keep the independently classified public mode. |
| Explicit negative: exact fresh authenticated same-Page query/row identity, unique row, `hasAccess=false`, recognized `waitAndFree` or `paidContent`, and missing timer; or a matching exact zero expiry with `hasAccess=false` and a recognized type | Clear only the matching grant. | Keep the independently classified public mode. |
| Missing row/type, null/invalid timer, `hasAccess=true` with zero, false with positive/null/invalid timer, duplicate/conflicting rows, stale or inconsistent auth/query, or any unrecognized tuple | Preserve existing expiry as data, without extending it. | Persist raw `unknown` as unknown and keep it policy-ineligible even when its stored expiry is future. |

Fresh native positive proof is the current-grant authority. Do not combine a
fresh native timer with a less precise one-hour display deduction. A display
countdown cannot extend a stored future deadline. Manual grant observations do
not infer or update Work cooldown.

Public modes are independent of rental overlays. A verified public `quota` or
`paid` base stays that mode even when a Premium rental marker is present. Only a
known `paid` source with an active finite grant is direct; ungranted `paid` and
all raw `unknown` sources remain ineligible. Exact free/campaign proof remains
public-free authority; native `hasAccess=true` alone is never public-free proof.

For entry, recognize the exact same-document authenticated rental for both
quota and the already-supported paid row wrapper/price shape, then require
positive same-account native finite grant and an ungated target Viewer. Keep
free/campaign proof, exact identity, and capture/END rechecks. Existing active
Premium grant follows the direct same-Page path with zero checkout; grant-only
does not create a new consumption. Stale Catalog quota that now has exact
ordinary/campaign/member public-free proof raises the existing
`refresh_discovery=True` before any ticket action. A type string alone is not
that proof and must not add a full access wait on every charge page.

Allowed P3 paths: Championcross Discovery/rental/access/adapter/policy and
focused tests; Championcross D&B paragraph, site README, note17, and this
runbook. No Core/generic CLI/Catalog schema/other-site/registration/
preview-position/scope/Watchlist/capture-layout/provenance change. Acceptance
covers Full and Incremental grant update/preservation/explicit-clear, direct
and grant-only zero consumption, active finite paid direct versus ungranted
paid/unknown blocked, unread quota and Premium recognition, exact free refresh
and same-resource replan, access drift, END, resource ordering/skip/pass state,
and Batch persistence. Targeted then affected tests, scoped Ruff/diff, note/docs
sync, and independent Reviewer BLOCKING 0 are required before P4. P3 performs
no ticket, gacha, capture, or save action.

## P4 Stage A authorization (Lead 2026-12-18 JST)

Exclusive live operator: Implementer, using the already-running shared Crawler
Chrome through the existing CDP/Playwright integration. Stage A is limited to:

1. Supplied episode `26b2bf85bcd8e` on Work `1b5a308a46824`, which P0 observed
   with a public `trial` state, through the real production Runner, observed
   END and ZIP. The live attempt must still prove same-document public-free
   access before capture; otherwise stop without access actions.
2. Full Discovery and a read-only Batch plan for Work `17c3325950e64` using an
   isolated Catalog/Watchlist, followed by read-only preflight of its actual
   first Catalog quota candidate.
3. On that first quota target, record only current target-specific episode and
   Work-series native query/identity/row coverage. Reject all consuming actions
   before dispatch using existing production guards. No broad episode scan.

All databases, Watchlist, capture output, ZIP, logs, metrics, and evidence go
under `.tmp/championcross-tickets/p4-stage-a/` (Catalog `catalog/catalog.sqlite`,
Watchlist `watchlist/watchlist.yaml`, and separate `capture/`, `zip/`, `metrics/`,
and `evidence/` subdirectories). Never use default Catalog, Watchlist, output,
library, or metrics paths. Stage A budgets are Work Ticket **0**, Premium
Ticket **0**, and gacha spin **0**. No Stage B ticket target or nonzero budget
has been approved.

Baseline result: episode `26b2bf85bcd8e`, Work `1b5a308a46824`, passed the
production direct-access path with `stop_state=end`, `stop_reason=end`,
`page_count=56`, and `entry_confirmed=false`. The isolated ZIP contains 56
ordered WebP pages; independent audit confirmed ZIP CRC/member order, all pages
decode to 844x1200, and first/middle/last visual coherence. The first sandbox
attempt stopped at navigation with `net::ERR_FAILED` and no HTTP status. One
same-path elevated transport rerun succeeded; this is not evidence that the
first failure came from the site. The CLI packager recorded `source_removed=true`
and removed the temporary capture directory, so the standalone baseline has no
retained manifest/progress for slot/hash correlation; those checks are
**NOT VERIFIED**. The independent audit summary is in
`.tmp/championcross-tickets/tester/p4/stage-a-independent-review.md`. No repeat
baseline is planned.

Isolated Work `17c3325950e64` Full Discovery completed **67 observed, 67 new,
0 known, complete=true**, exhausted. The read-only plan had 10 free/direct
candidates, 1 Work Ticket quota candidate, 56 Premium pass candidates, and 55
Work-limit skips. The actual first Work Ticket Catalog target was item/source 58,
episode `09c21ae455176`, public `quota`, with no saved grant.

The target-specific preflight loaded the exact episode document with HTTP 200;
canonical URL, single episode header, Work hash, and target all matched. Fresh
auth was positive (HTTP 200). The exact episode response was HTTP 200 with
`hasAccess=false`, `accessType=waitAndFree`, `isDisableBonus=false`, and missing
timer/recovery fields. The two natural series-access GETs were exact-key queries
for Work `17c3325950e64`, ranges **1-5** and **63-67**, both HTTP 200. Neither
contained target episode `09c21ae455176` (Catalog position 58); the parsed
series result had no exact target row. The guard saw no violation; checkout POST
0, gacha POST 0, other episode API GET 0, capture/save 0. Sanitized preflight
summary: `.tmp/championcross-tickets/p4-stage-a/evidence/first-quota-native-preflight.json`.

This is a live target-coverage gap, not a grant denial. The direct rental gate
continues to require exact episode and Work-series rows. Stage B checkout is
blocked until a bounded evidence-backed update is reviewed; do not broaden
series queries, probe sibling episodes, or weaken the row gate from this
partial response.

### R1 same-target native schema probe (Lead 2026-12-18 JST)

Lead authorized exactly one additional navigation to the same actual first
Catalog target `09c21ae455176`, for no more than 45 seconds. Use a new Page on
the shared CDP session, the production Championcross route guard, and an
isolated strict temporary GET scope. Allow only the exact target document, its
auth/session and exact episode APIs, the already observed Work-series access
windows 1-5 and 63-67, and naturally loaded same-origin `/_next/static/*.js`.
Abort all non-GETs before dispatch, plus other episode/document/RSC prefetch,
other Works, off-host and any unapproved request. Do not capture pixels, call
Runner capture, save, checkout, or spin.

The probe may parse the exact target episode response in memory and retain only
field names/types at root, `episode`, and `episode.series`, target identity
match booleans, positive-auth boolean, response statuses, natural static JS
paths, and safe public integer index/position/order/sequence/number/count
metadata in `0..1,000,000`. Never persist raw payload, account ID, pricing,
stock, credentials, or unrelated episode data. Save the sanitized report to
`.tmp/championcross-tickets/p4-stage-a/evidence/first-quota-schema-r1.json`.
No second R1 page or query-window expansion is authorized.

R1 result: the initial sandbox transport attempt ended at `Page.goto` with
`ERR_FAILED`, no HTTP status, and production guard reason `main_document_fetch`;
that sanitized result was preserved separately. Lead authorized one comparison
retry of the same target, with the same production guard, strict request scope,
and 45-second bound, using the previously successful elevated transport. The
retry completed with document, authentication, exact episode, and both natural
series responses at HTTP 200. Authentication was positive; the episode and Work
identity booleans matched. The episode exposed integer fields `indexId`,
`episode.series.indexId`, and `seriesEpisodeNumber`; the sanitized report retains
only `seriesEpisodeNumber=10` as safe public index metadata. The natural Work
series queries remained exactly 1-5 and 63-67; neither contained the target.
No client JS was fetched and no episode-index-to-query formula was established.
The production guard reported no violation. The temporary strict gate blocked
29 off-host requests, 36 other GETs, and one non-GET (a POST); no request body
was retained. Checkout, gacha, capture, and save counts remained zero. The
sanitized retry report and preserved first-attempt report are respectively
`first-quota-schema-r1.json` and `first-quota-schema-r1-attempt1.json` in the
Stage A evidence directory. R1 itself closed with no client formula established.

### R2 / R2b client-source checks and R3 point-response validation

The later bounded R2/R2b static checks inspected only the naturally loaded
same-origin JavaScript paths allowed by Lead. They confirmed the range endpoint
and relevant episode-number field, but did not prove that the client's UI
automatically derives query bounds from `seriesEpisodeNumber`. No full source
bundle was saved.

Lead then authorized one exact point GET for the same first Catalog target,
`09c21ae455176` in Work `17c3325950e64`, after confirming fresh positive auth,
same target identity, and `seriesEpisodeNumber=10`. The response was HTTP 200
and contained exactly one row: the exact target episode, zero off-target rows,
and zero malformed rows. This is empirical point-response mapping for this
target, not proof of an automatic client formula or a general rule for other
Works. The strict probe could not read a header identity; production DOM
identity and existing actionable UI gates remain required.

The reviewed site-local correction may construct only the bounded exact
`10..10` lookup from a fresh exact target's native episode number when natural
queries omit it. A validated exact target row can bind same-Work native
observations when the episode number is absent; a missing row without a known
non-covering range remains UNKNOWN, and a known number paired with a row from a
non-covering range is a contradiction. Checkout, gacha, capture, and save were
not used for the corrective work. Synthetic corrected-query tests and the
source Reviewer gate passed; no production live retest has yet been performed.

The corrective consumer contract also applies to every prestate, grant,
confirmation, and current-access reader: post-dispatch proof must match the
pinned query; unresolved response bodies block cached proof; fresh hard errors,
identity/access/type conflicts, and invalid timers stop access. A newer same-type
shorter timer caps the current Page and any grant callback before capture or
END. The shared callback remains initial/extension-only; Full or Incremental
Discovery persists shortening and explicit clears. These corrections passed
independent source review. Since the source correction, live checkout, gacha,
capture, and save remain at zero; the corrected read-only target preflight below
is complete. Stage B still requires a separate target and budget authorization.

### Current changed-file inventory

Production: `src/screenshot_crawler/site_adapters/championcross/{access,adapter,discovery,rental,premium_access}.py` and `src/screenshot_crawler/site_policies/championcross.py`.

Tests: `tests/unit/{test_championcross_discovery,test_championcross_policy,test_championcross_premium_access,test_cli}.py` and `tests/integration/{test_championcross_discovery_browser,test_championcross_viewer_browser,test_championcross_premium_browser,test_championcross_premium_resolver_browser,test_championcross_premium_batch_browser}.py`.

Documentation: `docs/DISCOVERY_AND_BATCH.md`, `src/screenshot_crawler/site_adapters/championcross/README.md`, `note/17_championcross.md`, and `runbooks/championcross-tickets/{README,PHASES,PROGRESS}.md`.

## Checkpoints

| Phase | Status | Evidence |
| --- | --- | --- |
| P0 | PASS - read-only; zero resource actions | Shared CDP observations above; natural mutation requests aborted before dispatch |
| P1 Work Ticket | PASS - independent Reviewer BLOCKING 0 | Affected Championcross/CLI selection 139 passed, 0 skipped; independent Reviewer delta 15 passed, 0 skipped |
| P2 Premium/gacha | PASS - offline; independent Reviewer BLOCKING 0 | Final affected selection 193 passed, 0 skipped; independent Reviewer delta 8 passed, 0 skipped |
| P3 Discovery / Batch | PASS - offline; independent Reviewer BLOCKING 0 | P3 affected selection 137 passed, 0 skipped; Discovery/replay and Reader/policy slices independently passed; no resource actions |
| P4 Stage A | Free baseline, corrected target preflight, and bounded read-only mapping complete; corrective source review PASS | Free baseline END/ZIP and independent ZIP/image audit passed with manifest correlation unverified; Work `17c3325950e64` Full=67/67. R3 verified one exact point response for episode `09c21ae455176` at `10..10`; this is target-specific empirical mapping, not UI formula proof. The corrected production preflight matched Catalog Source 58, auth, episode, Work/header/link/canonical identity, the pinned `10..10` target row, and one actionable `wfRead`; no action or capture was attempted. After the MIME compatibility correction, final affected selection passed 295 tests with 0 skips. Stage B1 remains unresolved. |
| P4 Stage B1 | STOPPED - unresolved possible checkout; no replay | One actual-planner normal Batch call for Source/Item 58 / episode `09c21ae455176`; one exact-payload checkout request event, no response status, guard dispatch flag false. The event does not establish server dispatch; consumption is unknown. Never replayed; Premium/gacha 0. |
| P4 C3 | Confirmed Work use; Runner stopped before END | Source/Item 201, Work `113178d170944`, EP `6759fc2ecbd44`; one checkout 200, exact reload 200, fresh native proof and grant persistence. No END/ZIP; never replayed. |
| P4 C4 | PASS - direct/no-resource recovery | Existing-grant entry blocked `/like` cleanly; actual Batch reached END 23, Item completed, one audited ZIP Artifact. Work Ticket/Premium/gacha 0 for C4. |

### P4 Stage B1 exact authorization (Lead 2026-12-18 JST)

Exclusive operator: Implementer using the existing shared Crawler Chrome through
Core `BrowserSession`/CDP and the previously successful elevated transport.
Exactly one normal Batch candidate is authorized: the actual first Work Ticket
quota candidate from the isolated Stage A Catalog, Source/Item 58 / episode
`09c21ae455176` / Work `17c3325950e64`. The total Work Ticket checkout ceiling
for this phase is **1**; Premium and gacha ceilings are **0**. No retry, second
candidate, alternate resource, or replay is authorized after any possible
dispatch. An unknown post-dispatch result is a stop; preserve any proven
consumption and do not dispatch again.

The existing harness was invoked once. Its outcome is recorded below; the
attempt is stopped and cannot be replayed. The existing harness is
`.tmp/championcross-tickets/p4-stage-b1/root_stage_b1.py`. Its only permitted
input Catalog and Watchlist are the isolated Stage A files
`.tmp/championcross-tickets/p4-stage-a/catalog/catalog.sqlite` and
`.tmp/championcross-tickets/p4-stage-a/watchlist/watchlist.yaml`. All Stage B1
output, library, metrics, audit snapshots, and evidence must remain under
`.tmp/championcross-tickets/p4-stage-b1/` (`output/`, `library/`, `metrics/`,
`audit/`, `evidence/`). The fresh exact-source/harness authorization was checked
by the script. The one `--execute` invocation ended unresolved; wait for the
independent artifact/evidence audit and Lead adjudication. This gate does not
authorize another Work Ticket, a Premium Ticket, or a gacha action.

### P4 Stage B1 attempt result

The harness returned `batch_exception` caused by
`AccessConsumptionUnconfirmedError`. Its sanitized network evidence contains
one checkout request event with the exact authorized Work Ticket body and no
checkout response status. The production guard reports
`work_ticket_dispatched=false`; the request event does not establish server
dispatch, and no response or post-checkout native state was observed. The
harness correctly classified consumption as UNKNOWN. Do not infer either a
confirmed debit or a confirmed non-dispatch, and do not retry.

The isolated Catalog after-state has Source 58 pending with no saved grant,
quota watermark, or Artifact; the Runner did not record END or ZIP. Sanitized
diagnostics report `detected_state=unknown`, `saved_pages=0`, no captured body
slots, and `end_verified=false`. The pre-package audit snapshot was independently
reviewed and is diagnostics-only data copied on the exception path; it does not
establish capture, END, ZIP, or Artifact output.
Work Ticket confirmed use remains 0 and uncertain possible use is 1. Premium
and gacha remain 0. No later candidate or live access action is authorized
while this request remains unresolved. The sanitized outcome, Runner result,
snapshot record, and metrics are under
`.tmp/championcross-tickets/p4-stage-b1/evidence/` and the isolated Stage B1
output/metrics directories.

The separately authorized static-client diagnostic then issued exactly three
GETs to the listed previously observed JavaScript paths, all HTTP 200, in 1.03
seconds (216,838 response bytes total). It created no Page, performed no
navigation or POST, and did not capture or save. The inspected snippets did not
contain `wfRead`, `articleIds`, or `/api/checkout/rental`; one bundle contained
`waitAndFree` UI logic and another generic JSON API header code, but neither
establishes the selected Work action's request resource, headers, or body
serialization. No additional chunk or endpoint was fetched, and no production
source correction is supported by this evidence. Sanitized report:
`.tmp/championcross-tickets/p4-stage-b1/evidence/wfRead-static-source-probe.json`.

### Non-consuming static-client diagnostic authorization (Lead 2026-12-18 JST)

To compare the official Work action request with the guard after the unresolved
attempt, one bounded static-only source probe is authorized. Connect to the
existing shared CDP session and use its BrowserContext request client; do not
create a Page or navigate. GET only these exact already observed same-origin
paths: `/_next/static/chunks/20q67hnz-w68r.js`,
`/_next/static/chunks/1em6f838ksnmo.js`, and
`/_next/static/chunks/1_ic8jca6a_82.js`. Disable redirects; stop on any non-200,
403/429, challenge, transport error, oversized body, or timeout. Maximum 60
seconds total, 4 MiB per response, and 8 MiB total. No episode/home navigation,
other API, other JavaScript path, UI action, POST, capture, or save is allowed.

Inspect each response in memory for the `wfRead` callback-to-checkout call,
request method, resource/headers, and JSON/body serialization. Record only
status, exact path, SHA-256, byte count, and the smallest relevant code snippets
or concise field-flow summary. Never save full JavaScript, authenticated
payloads, account IDs, or cookies. Store the sanitized report at
`.tmp/championcross-tickets/p4-stage-b1/evidence/wfRead-static-source-probe.json`.
This probe does not change the unresolved Work Ticket ledger (one possible
dispatch, no retry) or grant any further checkout/resource/capture action.

### Corrective read-only target preflight authorization (Lead 2026-12-18 JST)

One own Page may recheck the actual first Work Ticket Catalog target only:
Source 58 / episode `09c21ae455176` in Work `17c3325950e64`, using the existing
Core CDP BrowserSession and the successful elevated transport, with a 45-second
maximum. Configure the production Adapter from the actual Catalog Work key,
prepare the Page for `quota` / `work_ticket` with the guard unarmed, then use
only the bounded native observer and its exact target-series coverage helper.
All non-GET requests are aborted before dispatch. Only the target main document,
same-target episode API, same-Work series queries, and ordinary same-origin
assets flow through the existing production guard. Do not initialize ticket
entry, prepare an action, click, run capture, or save. Work Ticket, Premium
Ticket, gacha, capture, and save budgets for this preflight are all **0**.

Check fresh authentication and target episode identity/number, the pinned exact
series query and unique target row, target Work/canonical/header/link identity,
and the unique visible enabled uncovered `wfRead` state. Record only sanitized
statuses, identity booleans, query bounds/row state, CTA counts/visibility, guard
status, and action counters. Do not retain raw response bodies, account IDs, or
signed URLs. Store the report under
`.tmp/championcross-tickets/p4-stage-a/evidence/`; close the Page and disconnect
the Playwright session after the probe. If any identity, row, or UI proof is
unknown, stop and report unknown. Even a positive read-only result does not
authorize ticket entry; Stage B requires a separate exact-target and budget
gate from Lead.

## Test and quality record

Final P2 affected command:

```powershell
.venv\Scripts\python.exe -m pytest tests/unit/test_championcross_policy.py tests/unit/test_championcross_adapter.py tests/unit/test_championcross_discovery.py tests/unit/test_championcross_premium_access.py tests/unit/test_cli.py::test_batch_policy_registry_contains_supported_sites tests/unit/test_cli.py::test_unconfirmed_quota_failure_stops_before_later_candidate tests/integration/test_championcross_viewer_browser.py tests/integration/test_championcross_discovery_browser.py tests/integration/test_championcross_registration_browser.py tests/integration/test_championcross_premium_browser.py tests/integration/test_championcross_premium_resolver_browser.py tests/integration/test_championcross_premium_batch_browser.py -q --basetemp .tmp/ct-p2-affected-final2
```

Result: **193 passed, 0 skipped**, 34 pytest-asyncio deprecation warnings, 259.03 seconds. This selection includes the existing P1 regressions plus P2 modal price/term drift, auth and stock contradictions, gacha 429 retry/late dispatch, candidate clipping, and normal/grant-only/Batch persistence.

Final P3 affected command:

```powershell
.venv\Scripts\python.exe -m pytest -q tests/integration/test_championcross_discovery_browser.py tests/integration/test_championcross_premium_browser.py tests/integration/test_championcross_premium_resolver_browser.py tests/integration/test_championcross_premium_batch_browser.py tests/integration/test_championcross_viewer_browser.py --basetemp .tmp/ct-p3-final-reviewed
```

Result: **137 passed, 0 skipped**, 21 pytest-asyncio deprecation warnings, 259.96 seconds. This includes native expiry refresh/preservation/clear through Full and Incremental Discovery, exact public-free refresh, paid and quota direct rental, existing-grant normal and grant-only boundaries, Work/Premium priority and skip behavior, and the P1/P2 entry and capture regressions.

P3 focused unit command:

```powershell
.venv\Scripts\python.exe -m pytest -q tests/unit/test_championcross_discovery.py tests/unit/test_championcross_policy.py tests/unit/test_championcross_premium_access.py --basetemp .tmp/ct-p3-unit-final
```

Result: **67 passed, 0 skipped**. The focused post-fix Work existing-grant entry-only test also passed **1 test, 0 skipped** and asserted a Source callback, an expected already-granted skip with `refresh_discovery=False`, zero POST/consumption, and unchanged Work state.

Additional bounded checkpoints: Premium Runner matrix **22 passed**; target/gacha auth and target stock contradiction selection **8 passed**; Premium Batch persistence modes **3 passed**. The auth/stock count includes the targeted follow-up tests; those cases are also included in the final 193-case selection.

The unchanged reference regression selection reported by Lead passed **346 tests**, 0 skipped. The generic quota discovery-refresh baseline reported by Lead passed 36 tests, 0 skipped. Neither reference selection was modified.

Final P4 corrective affected command:

```powershell
.venv\Scripts\python.exe -m pytest tests/unit/test_championcross_policy.py tests/unit/test_championcross_adapter.py tests/unit/test_championcross_discovery.py tests/unit/test_championcross_premium_access.py tests/unit/test_cli.py::test_batch_policy_registry_contains_supported_sites tests/unit/test_cli.py::test_unconfirmed_quota_failure_stops_before_later_candidate tests/integration/test_championcross_viewer_browser.py tests/integration/test_championcross_discovery_browser.py tests/integration/test_championcross_registration_browser.py tests/integration/test_championcross_premium_browser.py tests/integration/test_championcross_premium_resolver_browser.py tests/integration/test_championcross_premium_batch_browser.py -q --basetemp .tmp\b1f
```

The final MIME-focused selection was:

```powershell
.venv\Scripts\python.exe -m pytest -q tests/unit/test_championcross_premium_access.py::test_ticket_checkout_content_type_is_narrowly_compatible tests/integration/test_championcross_viewer_browser.py::test_work_ticket_exact_checkout_persists_and_reaches_bound_target tests/integration/test_championcross_viewer_browser.py::test_work_ticket_rejects_unsupported_checkout_mime_without_dispatch tests/integration/test_championcross_premium_browser.py::test_premium_ticket_runner_entry_persists_and_finishes tests/integration/test_championcross_premium_browser.py::test_premium_checkout_rejects_unsupported_mime_without_dispatch tests/integration/test_championcross_premium_batch_browser.py --basetemp .tmp/ct-b1-mime-targeted
```

Result: **31 passed, 0 skipped**, 13 pytest-asyncio deprecation warnings, 108.40 seconds. This includes official no-header fetches for Work and Premium normal/grant-only entry, explicit JSON-header compatibility, unsupported MIME rejection, typed Premium payload validation, and Batch persistence paths.

The final affected selection above then passed **295 tests, 0 skipped**, 79 pytest-asyncio deprecation warnings, 408.88 seconds with short Windows basetemp `.tmp/b1f`. It is the prior 274-case P4 selection plus the MIME cases and fixture updates. A first run with the longer `.tmp/ct-p4-corrective-affected-final` basetemp had 262 passed and 12 Windows `FileNotFoundError` failures while writing deeply nested temporary Batch manifests. All 12 were path-depth failures rather than assertion failures; the same prior selection passed with `.tmp/p4f`. The prior P3 affected run passed 137 tests with 0 skips. The unchanged reference regression selection reported by Lead passed 346 tests with 0 skips, and the generic quota discovery-refresh baseline passed 36 tests with 0 skips; neither reference selection was modified.

Independent final Reviewer gate approved the MIME/source/test/doc delta with
**BLOCKING 0**. Independent checks also passed the content-type pure matrix
(11 cases) and guard/observer request matrix (34 cases). At that checkpoint the
Work-ticket live ledger was confirmed 0 / uncertain 1; later C3/C4 live results
are recorded below and must not be folded into that historical count. Premium
and gacha remain 0.

### P4 Work reload correction - synthetic verification

The Work-only exact reload and post-reload freshness correction passed the
focused actual-route selection: **14 passed, 0 skipped**, 5 pytest-asyncio
deprecation warnings. Two pure generation-watermark regressions also passed:
**2 passed, 0 skipped**, 10 pytest-asyncio deprecation warnings. The six-file
affected selection then passed **206 passed, 0 skipped**, 71 pytest-asyncio
deprecation warnings, in 325.83 seconds using short basetemp `.tmp/cf2`:

```powershell
.venv\Scripts\python.exe -m pytest -q tests/integration/test_championcross_viewer_browser.py tests/integration/test_championcross_premium_browser.py tests/integration/test_championcross_premium_batch_browser.py tests/integration/test_championcross_premium_resolver_browser.py tests/unit/test_championcross_adapter.py tests/unit/test_championcross_premium_access.py --basetemp .tmp/cf2 --tb=short
```

This includes exact HTTP-200-triggered reload, fresh same-account auth and
fresh target episode/pinned-series requests after reload, missing/delayed/wrong
auth, pre-reload native rows, cancellation, no replay, and existing Work and
Premium boundaries. The independent source review passed. The C3 ordinary
reload observation documents the site's natural refresh reads; it does not
replace synthetic validation of the guarded checkout-triggered path. This
206-case selection is the pre-auxiliary-like synthetic snapshot; the later
118-case affected rerun below validates the final guard delta.
Source and test files remained unchanged during `.tmp/cf2`. Current SHA-256:
`access.py` `FE3EB52127E753E286FD416F9CED18CA44E7A90469C7D75AAF438A96DA82C79D`,
`adapter.py` `5052613E882BEA7D82A0C5D2AED8C58A7D23E971C575928EC72570C375DF8FEC`,
viewer test `19C646C9DDA4A1E5D21CEBC7F1D74A9DF5791F920415FEC18941007E07C399F6`,
and Premium access test `4ED09BAB30647CA75F251F9CB46C39464A632C67F065F9A1E5402D8A9B99922D`.
Independent Reviewer verification also passed 44 focused cases. Final review
approved the reload generation and C3 current-grant safety corrections.

### Work same-target auxiliary GET correction

The Work guard now aborts only the observed exact same-current-episode
`/api/episodes/<target>/like` GET shape (query permitted, fetch, main-frame,
non-navigation) without a guard violation or use as grant proof. Wrong-target
`/like`, other suffix/query, non-GET, iframe, and navigation remain denied.
Focused actual-route tests passed **4 passed, 0 skipped**, 5 warnings, 5.18
seconds using `.tmp/like-post`. The affected Viewer/Premium/adapter selection
then passed **118 passed, 0 skipped**, 9 pytest-asyncio deprecation warnings,
276.95 seconds using `.tmp/like-aff`:

```powershell
.venv\Scripts\python.exe -m pytest -q tests/integration/test_championcross_viewer_browser.py tests/integration/test_championcross_premium_browser.py tests/unit/test_championcross_adapter.py --basetemp .tmp/like-aff --tb=short
```

The two positive cases exercise normal and grant-only capture through END while
aborting the auxiliary GET before dispatch; wrong-target and non-GET cases
remain fatal. The corrected live existing-grant check also reached Viewer
readiness and observed the production guard abort the exact GET without a
violation. The direct C4 Batch subsequently reused the saved grant without a
checkout; it reached actual END/ZIP and its 23-page artifact/state audit passed.
This was the C4 checkpoint; later P5 authorization is recorded above.

Global Ruff still reports the same 13 unrelated baseline errors (2 SIM102 and 11 RUF100); there are no new Championcross lint errors. Scoped Ruff passes. `git diff --check` passes with two existing LF-to-CRLF warnings. A trailing-whitespace check passes for the six changed Markdown files. The free baseline ZIP/image audit passed, but manifest/progress/slot/hash correlation remains unverified because the CLI packager removed the capture directory. The first quota target preflight did not find the target in its natural series windows; R3 then verified only that target's exact point response. The UI range formula and strict-probe header identity remain unknown. The pytest-asyncio deprecation warnings come from its installed event-loop policy API.

### Changed files inventory

Implementation and site README:

- `src/screenshot_crawler/site_adapters/championcross/README.md`
- `src/screenshot_crawler/site_adapters/championcross/access.py`
- `src/screenshot_crawler/site_adapters/championcross/adapter.py`
- `src/screenshot_crawler/site_adapters/championcross/discovery.py`
- `src/screenshot_crawler/site_adapters/championcross/premium_access.py`
- `src/screenshot_crawler/site_adapters/championcross/rental.py`
- `src/screenshot_crawler/site_policies/championcross.py`

Tests:

- `tests/integration/test_championcross_discovery_browser.py`
- `tests/integration/test_championcross_premium_batch_browser.py`
- `tests/integration/test_championcross_premium_browser.py`
- `tests/integration/test_championcross_premium_resolver_browser.py`
- `tests/integration/test_championcross_viewer_browser.py`
- `tests/unit/test_championcross_discovery.py`
- `tests/unit/test_championcross_policy.py`
- `tests/unit/test_championcross_premium_access.py`
- `tests/unit/test_cli.py`

Authority/note/runbook:

- `docs/DISCOVERY_AND_BATCH.md`
- `note/17_championcross.md`
- `runbooks/championcross-tickets/PHASES.md`
- `runbooks/championcross-tickets/PROGRESS.md`
- `runbooks/championcross-tickets/README.md`

## Live operation ledger

| Operation | Authorized scope / ceiling | Confirmed use | Uncertain operation |
| --- | --- | ---: | ---: |
| Work Ticket | Historical B1 possible request; C1/C3; P5 E1 and E4 each one exact attempt; C2/C4 and Work2 direct Run 2 used no resource; Work3 one exact attempt | Site-observed finite grants on `17c3325950e64`, `113178d170944`, `1b5a308a46824`, `f67370b40ec1a`, and `534bba8740256`; automatic receipts confirmed for C3, E1, and Work3 | B1 has no response; C1/E4 automatic receipt unknown; E1/E4 consuming runs failed before END and are never replayed; Work3 artifact audit B0 |
| Current Work grant | C0/C1/C2 on Source 58; C3/C4 on Source 201; P5 E1 Source 8; P5 E4 Source 72 | Positive finite grants were observed; persisted receipts for C3 and E1; E4 native grant confirmed by separate read-only reconciliation and later used in direct Run 2 | C1/E4 automatic receipt and E4 Source persistence remain unknown; B1 is not attributed to any grant |
| Premium Ticket | E3/E3B stopped before confirmation; E3C and E3D each used one exact Premium attempt | E3C: site-observed stock 15→14/grant, automatic receipt unknown. E3D: automatic receipt, stock 14→13, same-run END25/ZIP/Catalog and artifact audit B0 | Premium same-run goal verified by E3D; E3C is never replayed |
| Gacha spin | 0 for all recorded live phases | 0 | 0 |
| Capture / save | Stage A free baseline and C2/C4/Work2/P5 runs, isolated paths only | Stage A: 56 page outputs/ZIP (manifest correlation unverified); C2: END, 16 audited WebPs; C4: END, 23 audited WebPs; Work2 direct Run 2: END20 audited; Run 6: END23 and corrected audit B0; E3D: END25/ZIP/Artifact 3/audit B0; Work3: END15/ZIP/Artifact 1/Item49/audit B0 | B1/C1 produced no END/ZIP/Artifact; C3 Run 1, P5 E1/E4, and E3C stopped before END and remain immutable |
| C3 Work run | One Work113 Full Discovery, exact first-candidate preflight, one normal attempt | One Work Ticket confirmed; finite grant persisted; no Premium/gacha | Original Run 1 remains failed/pending and is not replayed |
| C4 direct recovery | One direct Batch using saved C3 grant, resource budgets zero | Item 201 completed; Run 2 END/ZIP, 23 pages, Artifact audit PASS; no new debit | None within C4; P5 authorization was renewed later |
| P5 Work2 direct Run 2 | One direct/no-resource Batch using the separately confirmed finite grant; no checkout | Item 72 completed; actual END20 and independently audited ZIP/Catalog; no new resource use | Does not confirm E4 automatic receipt or consumption-to-END in the E4 run |

No account IDs, credentials, raw authenticated payloads, or signed URLs were retained. The E3 comparison observed a valid recovery countdown decrease from `50,253` to `50,250`; other checked episode fields, account, stock, coins, and the pinned series remained equal and valid. Root retains exclusive CDP operator control. E3C remains preserved and is never replayed.

### Bounded static source follow-up authorization

After the unresolved Stage B1 request, Lead authorized one same-origin static
GET for the already-observed `/_next/static/chunks/1bdc2zui3p3ad.js` only
(45 seconds total, 4 MiB maximum), using the existing CDP BrowserSession and
the previously successful transport. No Page navigation, API request, POST,
checkout, gacha, capture, or save is authorized. The purpose is to compare the
already-known Work Ticket component request flow with the adapter's exact
checkout guard; the unresolved Stage B1 operation remains UNKNOWN and is not
replayed. The source is inspected in memory and only bounded sanitized excerpts,
status, size, and digest may be retained under the Stage B1 evidence directory.

Result: exactly one static GET returned HTTP 200 (`application/javascript`,
75,151 bytes) in 0.88 seconds. No Page was created; no API request, checkout,
gacha, capture, or save occurred. The already-known no-recovery Work branch
uses `fetch('/api/checkout/rental', {method:'POST', body:JSON.stringify({articleIds:[episodeId]})})`. Its body serialization is consistent with the adapter's exact body predicate, but the fetch options do
not set a `Content-Type` header. The effective browser header, request resource
type, adapter armed state, and exact rejection predicate from Stage B1 were not
recorded, so the static source observation alone does not establish why the
historical guard did not accept the request. A subsequent local synthetic-browser
reproduction and Lead approval support only the narrow MIME compatibility
update described below; Stage B1 remains UNKNOWN and is not replayed. Sanitized report:
`.tmp/championcross-tickets/p4-stage-b1/evidence/work-checkout-static-probe.json`.

The separate local synthetic-browser probe issued two fully intercepted fetches
to `synthetic.invalid` using the Work component's no-header body form. The
browser emitted `Content-Type: text/plain;charset=UTF-8`, `resource_type=fetch`,
main-frame true, and navigation false; the raw compact body matched exactly.
The pre-correction Work guard rejected that request. An otherwise identical
request with explicit `application/json` was accepted. After this local
reproduction, Lead approved the site-local helper to accept this exact default
in addition to existing JSON behavior; all other Work/Premium gates remain.
The probe does not establish the effective headers or rejection cause of the
historical live request. The focused report
is `.tmp/championcross-tickets/p4-stage-b1/evidence/synthetic-fetch-header-probe.json`.

### Corrected read-only target preflight result

This was the pre-B1 Stage A probe, not a later live operation. The authorized
probe completed in **3.69 seconds** on one Page for the actual
first Catalog quota target: Source/Item 58, episode `09c21ae455176`, Work
`17c3325950e64`. The main document, authentication, episode API, natural series
windows, and generated target-series query returned HTTP 200. Exact Catalog,
canonical, header, Work-link, episode, and Work identities matched. The native
episode row reported `hasAccess=false`, `waitAndFree`, bonus not disabled,
missing recovery/timer fields, and `seriesEpisodeNumber=10`. Natural windows
`1..5` and `63..67` had no target row; the bounded point query `10..10` returned
one unique matching target row. Authentication was positive and the observer
did not overflow.

The production Work control check and independent DOM summary found one visible,
enabled, uncovered `wfRead`; `ifRead` was absent and the one `rentConf` control
was hidden. The production guard had no violation, initial navigation was seen,
and its ticket guard remained unarmed and undispatched. The supplemental route
aborted all 19 non-GET requests before dispatch; no off-target episode API GET
or other-Work series query occurred. One other document navigation was aborted.
Work Ticket, Premium Ticket, gacha, capture, and save all remained **0**. This
confirms read-only target coverage and current CTA state for this one exact
target; it does not authorize checkout. Sanitized evidence is
`.tmp/championcross-tickets/p4-stage-a/evidence/corrected-first-quota-read-only-preflight.json`.

## E2B offline verification and current unknowns

Historical Stage B1 remains a request without a recorded response and is never replayed. C1's same-run receipt remains unconfirmed; C2 later observed/persisted a finite Work grant, while C4 reused the saved C3 grant in its separate audited direct run. C3 confirmed one automatic Work receipt, but its Batch failed before END.

P5 E1 used one Work Ticket on Work `1b5a308a46824`; checkout/reload HTTP 200 and fresh native proof confirmed and persisted the finite grant, but the Batch stopped before capture while the Viewer shell/spinner was present. Item 8 remains pending, with no END/ZIP/Artifact; E1 is not replayed. E2A bounded the visible-body wait within the original deadline; a saved-grant zero-resource initializer reached a readable Viewer, without capture or save.

P5 Work2 E4 was a separately authorized exact candidate attempt on Work `f67370b40ec1a`, Source/Item 72, episode `be2c01c19e134`. Checkout/reload returned HTTP 200, but automatic receipt remains UNKNOWN and no E4 Source expiry/cooldown callback was persisted. E4 is not replayed. A separate read-only check confirmed fresh positive finite `waitAndFree` state on the exact episode and pinned `1..5` row. A later separate zero-resource direct Run 2 reused that saved grant and completed Item 72 with actual END20, ZIP, and independent artifact audit; it does not prove the E4 automatic receipt or same-run consumption-to-END.

At the E0 checkpoint, stock was 15 and one exact `ifRead` modal opened for Source/Item 200 / episode `51e7a758cbc50`. It showed `1枚` and `15日間`; `rentConf` was not clicked and stock remained 15 at that time. E3C later used one Premium Ticket as recorded below. Work-root status remains unverified; the blue `チャージ済` marker was observed on the target episode page and indicates ticket availability, not episode access. Stage A's 56-page free ZIP audit still lacks manifest/progress slot/hash correlation. R3 remains an empirical exact point-response mapping for one target, not proof of the UI range formula.

E2B source and synthetic fixtures passed **258 tests, 0 skipped** on the prior E2B snapshot across three disjoint results:

```text
.venv\Scripts\python.exe -m pytest -q tests/unit/test_championcross_adapter.py tests/unit/test_championcross_premium_access.py tests/integration/test_championcross_viewer_browser.py --basetemp .tmp/e2b-root-final-viewer --tb=short
199 passed, 0 skipped; 257 existing pytest-asyncio warnings; 202.60s

.venv\Scripts\python.exe -m pytest -q tests/integration/test_championcross_premium_browser.py tests/integration/test_championcross_premium_resolver_browser.py tests/integration/test_championcross_premium_batch_browser.py --basetemp .tmp/e2b-root-final-premium --tb=short
Earlier mixed result: 57 passed, 2 fixture failures, 0 skipped. Only the unchanged 32 Premium Browser + 22 resolver passes are included in the final aggregate; the failed Batch fixture cases were rerun below.

.venv\Scripts\python.exe -m pytest -q tests/integration/test_championcross_premium_batch_browser.py --basetemp .tmp/e2b-root-final-batch --tb=short
5 passed, 0 skipped; 5 warnings; 23.45s
```

The E2B baseline aggregate is `199 + 54 + 5 = 258`, with no skipped tests. The earlier two Premium Batch fixture failures are retained as historical results and were superseded only by the final 5-case rerun. Evidence summary: `.tmp/championcross-tickets/e2b-final-test-evidence.json`. These results predate the recovery-countdown and dialog-selector corrections below and do not verify the current source/test snapshot. The E2B independent review found no blocker. No new live action occurred during that E2B test pass.

For the current recovery-countdown and exact Premium control-chain delta,
scoped Ruff and Python compilation passed. The recovery focused selection
passed 20 tests with 0 skips (5 existing warnings; 123 deselected). The
subsequent exact-selector focused selection passed 9 tests with 0 skips (9
existing warnings; 38 deselected). The final affected Premium unit/Browser/Batch
selection passed 151 tests with 0 skips (144 existing warnings). Evidence is
`.tmp/championcross-tickets/e2d-final-test-evidence.json`; its hashes match the
tested source and fixture files. Focused selections overlap the affected files
and are not added to the total. Independent material review approved the
exact-chain correction.

## P5 E3 - Premium normal Batch attempt (Lead authorization, 2026-12-19 JST)

Purpose: verify the actual planned Premium candidate in one normal Batch
execution after E2B review, then audit receipt, same-target reload, fresh proof,
Runner END, ZIP, and isolated Catalog state. Target: Source/Item 200, episode
`51e7a758cbc50`, Work `113178d170944`, using the dedicated C3 Catalog and
Watchlist. Root is the exclusive shared-CDP operator. Pre-execution use is 0;
hard ceiling is Work Ticket 0, Premium Ticket 1, gacha 0, and coin spend 0.
Require fresh stock at least 2 before entry and immediately before confirmation.
Use only the exact selected `ifRead`/modal/`rentConf` path and real Batch/Runner;
keep output, capture snapshot, library, metrics, and evidence under the isolated
`.tmp/championcross-tickets/p5-premium/` tree. Acceptance requires one exact
checkout, one exact HTTP 200 same-target reload, complete post-reload proof,
one confirmed receipt, same-Page END/ZIP, and audited Catalog completion. A
missing or contradictory proof stops without retry or resource substitution.
The prepared harness was `.tmp/championcross-tickets/p5-premium/root_p5_premium.py`
(SHA256 `e1e24ff41e08b18ad0266bd3f8b010b29313700cf50d6120f5efe65b046bb17c`).
Root executed the exact authorized attempt once. It stopped before
`rentConf`/checkout: native/auth/stock/identity observations were valid, stock
remained 15, `guard.dispatch=false`, checkout request/response count was 0,
coins and Catalog state were unchanged, and no receipt, capture, END, ZIP, or
Artifact was produced. The exact changed episode field was later isolated by a
bounded read-only comparison: recovery countdown decreased from `50,253` to
`50,250`, with valid states before and after; account, stock, coins,
access/type, identity, and pinned series did not change. A site-local helper
now accepts only equal or decreasing positive integer recovery values within
the established maximum, while requiring every other episode field to match
exactly. Unit and Premium Browser/Batch regression fixtures cover equal and
decreasing countdowns plus invalid, missing, malformed, boolean, increasing,
and unrelated-field changes. Scoped Ruff and compilation passed; the 20-test
focused selection and 148-case affected selection passed with 0 skips.
Evidence is `.tmp/championcross-tickets/e2c-final-test-evidence.json`.
Independent review approved the delta. E3 is immutable and is never replayed.
Premium use and gacha remain 0.

A distinct E3B harness was prepared at
`.tmp/championcross-tickets/p5-premium2/root_p5_premium2.py` (SHA256
`610c804f7165d763f4e7592bb8295b61df0a0bf7913f0a93284a09ff6be48bd1`). It
targets the same Source/Item 200, Work `113178d170944`, and episode
`51e7a758cbc50` using the dedicated C3 Catalog/Watchlist, with isolated output,
capture snapshot, library, metrics, and evidence under
`.tmp/championcross-tickets/p5-premium2/`. Hard ceiling: Work Ticket 0,
Premium Ticket 1, gacha 0, coins 0; fresh stock must be at least 2 before entry
and confirmation. The new pre-execution plan matched all eight source hashes;
fresh exact preflight observed stock 15, an ungranted target, positive auth,
target episode and pinned-series HTTP 200 observations, and a clean unarmed
guard. After the affected selection passed and independent review approved the
delta, Root created the fresh E3B authorization and ran the harness once. It
stopped before confirmation with `AccessResourceUnavailableError` and
`premium_ticket_unavailable`; the native recheck had passed. Saved DOM evidence
showed the actual `rentConf` button at
`.ep-main-content.mode-charge > .ep-charge > dialog.dialog[open] >
div.dialog-content-wrap > div.dialog-content > div.dialog-btns >
button[data-e2e="rentConf"]`, while the prior selector required a direct dialog
child. Checkout request/response count remained 0, stock remained 15, and no
receipt, capture, END, ZIP, Artifact, or Catalog change occurred. The exact
observed chain and exactly-one owned-dialog control guard are now reflected in
production code and synthetic Browser/Batch fixtures; scoped Ruff and
compilation passed. The 9-case focused selector selection and the 151-case
affected Premium selection passed with 0 skips. Independent material review
approved the exact-chain correction. E3B is immutable and never replayed. A
distinct E3C harness is prepared at
`.tmp/championcross-tickets/p5-premium3/root_p5_premium3.py` (SHA256
`721f30848b8177fb493a936fdc641471ac63082458d47e9494526b0f9162b3ae`). It
uses the same Source/Item 200, Work `113178d170944`, episode
`51e7a758cbc50`, and dedicated C3 Catalog/Watchlist, with isolated outputs
under `.tmp/championcross-tickets/p5-premium3/`. The new plan-only check passed
with all eight production source hashes matched. Root's unpaid production
preflight then reached the exact identity, initial proof, `ifRead`, modal,
native/account/stock recheck, and `rentConf` trial. Stock stayed 15; auth,
account, coins, and identity remained stable; the valid recovery timer moved
from `48,523` to `48,522`; all required observations returned HTTP 200. The
actual rent click and attempt report were false, all non-GETs remained blocked,
and resource use was 0. Evidence:
`.tmp/championcross-tickets/p5-premium3/evidence/full-preconfirmation-readonly.json`.
The fresh E3C authorization was recorded for one attempt with Work 0, Premium
1, gacha 0, and coins 0; fresh preflight stock was 15. Root executed it once.
The exact checkout POST returned HTTP 200 and the guard remained clean. No
document reload was requested or consumed; this Premium UI completes in the
same document. The initial Batch observer did not complete its automatic
receipt proof, so no Source grant/cooldown callback was written and the Item
stayed pending. A separate read-only reconciliation later observed stock
15→14, unchanged coins, and fresh exact same-account `purchased` access with a
positive finite timer on the target episode and pinned series row. This is one
site-observed Premium debit/grant, but it does not retroactively create E3C's
automatic receipt or Catalog state. E3C produced no Runner END, capture, ZIP,
Artifact, or Catalog completion and is never replayed. The current code now
uses one same-document read set for auth, stock, target episode, and the exact
pinned series query after checkout HTTP 200. Completed contradictions remain
terminal; valid pending auth/stock/episode reads block receipt even when older
than a newer good row, and earlier shorter positive episode timers cap expiry.
The final same-document selection has 307 unique passes and 0 skips: 145 unit
tests and 162 browser tests. Unit command:

```text
.venv\Scripts\python.exe -m pytest -q tests/unit/test_championcross_adapter.py tests/unit/test_championcross_premium_access.py --basetemp .tmp/prem-samedoc-root-unit4 --tb=short
144 passed, 1 failed test-double setup, 0 skipped; the failed deadline-test fixture was repaired and passed in the rerun below.
```

Browser command:

```text
.venv\Scripts\python.exe -m pytest -q tests/integration/test_championcross_premium_browser.py tests/integration/test_championcross_premium_batch_browser.py tests/integration/test_championcross_premium_resolver_browser.py tests/integration/test_championcross_viewer_browser.py --basetemp .tmp/prem-samedoc-root-affected4 --tb=short
161 passed, 1 failed from Windows path-length error (WinError 206) before checkout, 0 skipped.
```

The isolated rerun used a short basetemp and passed both affected nodes:

```text
.venv\Scripts\python.exe -m pytest -q tests/unit/test_championcross_premium_access.py::test_premium_postcheckout_expired_deadline_does_not_commit_receipt tests/integration/test_championcross_viewer_browser.py::test_work_ticket_batch_keeps_possible_debit_unconfirmed --basetemp .tmp/prem-samedoc-root-failed4 --tb=short
2 passed, 0 skipped.
```

The deduplicated counts above retain the original failures and their classified
causes rather than counting retries twice. The current source, unit, and
browser snapshot is under independent final review; no new resource action is
authorized by this implementation checkpoint.

Only after a distinct future Premium consuming execution reaches same-run END/ZIP
and passes independent artifact audit may P5 E5 Work verification be considered
for Source 49, Work `534bba8740256`, episode `6cfec75258a9d`, with its own
Catalog/Watchlist and Root as operator.
Its separate ceiling is Work Ticket 1, Premium 0, gacha 0, with no action in
preparation. E3C is immutable and cannot satisfy this gate; E5 needs a fresh
exact authorization.

## P5 post-E3C native synchronization and direct validation (Lead authorization)

Purpose: synchronize the site-observed E3C finite Premium grant through normal
Discovery and verify the existing grant's production direct path, without
another resource action. Root is the exclusive CDP operator. Reuse the
dedicated C3 Catalog/Watchlist at
`.tmp/championcross-tickets/p4-stage-c3/catalog/catalog.sqlite` and
`.tmp/championcross-tickets/p4-stage-c3/watchlist/watchlist.yaml`, key
`championcross-p4-stage-c3-113178d170944`. Target: Work `113178d170944`,
Source 200, episode `51e7a758cbc50`; preserve historical E3C unchanged.

First run GET-only production Full Discovery using
`.tmp/championcross-tickets/p5-premium3/evidence/root_sync_observed_grant.py`
(SHA256 `a0f577420cfca7d4581ca91176a979ced9927d76d6fc165386bcd8ae37a668af`).
Record the fresh finite native expiry and verify `quota_started_at` remains
NULL and Work resource state is unchanged. Do not backfill E3C's unknown
receipt or create a manual callback. Reports: `post-grant-full-discovery.json`,
`post-grant-discovery-sync.json`, and `next-actual-premium-plan.json` in the
p5-premium3 evidence directory.

The Full Discovery sync completed: Source 200 now has a fresh finite native
expiry through `2027-01-03T08:24:24+09:00`; `quota_started_at` remains NULL,
Work resource state is unchanged, and no E3C receipt was backfilled. The actual
next Premium plan candidate is Source/Item 199, episode `298f6ae5ce349`, in the
same Work; Catalog display position and observed native index are both 8.
`next-actual-premium-plan.json` records the plan; current target native proof
must still be refreshed before any future Premium action. The owned direct-only
plan passed its fresh hash-bound gate and Root executed it once with no resource
action. The direct Run reached actual Runner END 23 and produced a 10,549,016-
byte ZIP (SHA256 `7f29284a372dcbc8b8cdeef875cf7f81d8dd89cc370b9e14ab33fb9acc7e1fba`).
Catalog now records Run 6, Artifact 2, and Item 200 completed. `quota_started_at`
remains NULL and Work state is unchanged. The first independent artifact report
marked body-slot coverage FAIL because its oracle assumed physical slots must
be `1..body_slot_count`; the corrected report retracts that false failure. The
capture has 23 body slots at physical indices `2..24`. A role map parsed from
prior saved DOM for this canonical episode and Work identifies 31 wrappers: 0
top PR, 1 blank, 2–24 body, followed by non-body tail wrappers. This is prior-
DOM layout evidence, not Run 6 DOM provenance. The corrected audit passes exact
2–24 coverage without holes/duplicates, image signatures/decode/dimensions/
hashes, progress/manifest, Runner END23, ZIP CRC/order/member hashes, Catalog
Run/Artifact/Item linkage, and first/middle/last visual checks. Original and
corrected reports plus mapping are under `.tmp/championcross-tickets/tester/p4/`.
This separate direct run does not confirm E3C's automatic receipt or Premium
consumption-to-END.

The separate hash-bound direct-only Batch used
`.tmp/championcross-tickets/p5-premium-owned/root_zero_resource_owned.py`
(SHA256 `153a0e9a1df66ea558f579887b80ab7109b72a6fd334166630dacec26177195a`).
Outputs, audit, library, capture, and metrics were isolated under
`.tmp/championcross-tickets/p5-premium-owned/`. Checkout, Work Ticket, Premium
Ticket, gacha, and coin budgets were all **0**; non-GETs were denied before
dispatch and both entry tripwires remained active. This direct run cannot count
as Premium consumption-to-END or revise E3C's automatic receipt.

## P5 E3D Premium same-run result

Read-only preconfirmation passed for Source/Item 199, episode
`298f6ae5ce349`, Work `113178d170944`, using the C3 Catalog/Watchlist. Identity,
auth, stock, episode and pinned series returned HTTP 200; stock was 14, coins
were unchanged, recovery decreased 43,283→43,282, and the exact `1枚`/`15日間`
modal and rent-control readiness were verified without clicking. Evidence:
`.tmp/championcross-tickets/p5-premium4/evidence/full-preconfirmation-readonly.json`.

E3D used one exact Premium checkout; the automatic receipt was confirmed,
stock decreased 14→13, coins were unchanged, and Work state/gacha remained
unchanged/zero. The client stayed in the same document. That same execution
reached Runner END25, created a ZIP (11,493,245 bytes; SHA256
`45a95627202a61a7f9ceab4aefb32f52782cddda6afeaeab39da815e8cf18473`), and
completed C3 Catalog Run 7 / Artifact 3 / Item 199. Same-run layout metadata
records body/captured slots 1–25. A separate zero-resource revisit confirmed
stock 13, finite purchased access, absent charged marker, no action CTAs,
exact canonical/header identity, and unchanged Catalog. Independent audit B0
verified receipt→END/ZIP/Catalog, same-run body slots 1–25, page
formats/hashes/progress, ZIP CRC/order/member hashes, and visual samples 1/13/25.
Report: `.tmp/championcross-tickets/tester/p4/p5-premium4-consuming-run-audit.md`.
This completes Premium's same-run consumption-to-END/ZIP/Catalog goal. E3C's
automatic receipt remains unknown and its run is never replayed; E3C and E3D
account for two site-observed Premium debits.

The 99addd harness hash was superseded by the current layout-instrumented
`.tmp/championcross-tickets/p5-premium4/root_p5_premium4.py` hash
`b4996fe1823cde095814dc5e4c119a009653043ed9caeea20ebebb05766283e9`.
Run 6's initial body-slot FAIL was retracted as an oracle range error; its
corrected independent audit B0 confirms physical wrappers 0=PR, 1=blank, and
body slots 2–24 from prior same-episode DOM evidence, not Run 6 DOM provenance.

## P5 Work3 same-run result

Work3 used the default-plan first quota candidate Source/Item 49, episode
`6cfec75258a9d`, Work `534bba8740256`, with the dedicated
`.tmp/championcross-tickets/p5-work3/` Catalog, Watchlist, key, output, audit,
library, and metrics. Root ran the reviewed harness
`681d6274aac20498ff9932195f9c53bec22bf074997965c4907316cddb82c766` once under
the Work Ticket 1 / Premium 0 / gacha 0 / coins 0 cap. One exact Work checkout
returned HTTP 200, a same-target reload returned HTTP 200, the automatic Work
receipt was confirmed, and the same execution reached END15 and produced a ZIP
(6,774,820 bytes; SHA256
`cc171aabbe08eccfab372dfd76442d58ef08555cf78f9c159b9f2d9d2cafe315`). Catalog
records CrawlRun 1 / Artifact 1 and completed Item 49. The finite Work grant
expiry is `2026-12-22T10:01:58.776237+09:00`; `quota_started_at` and
`last_consumed_at` are `2026-12-19T10:02:41.374373+09:00`. Same-run layout
metadata records body/captured slots 1–15. Premium dispatch and gacha
were false/zero; guard was clean. A separate zero-resource revisit confirmed
finite `waitAndFree`, positive Work recovery, no charged marker/actions, Premium
stock 13 unchanged, exact identity, and unchanged Catalog. Independent audit
B0 verifies checkout→receipt→END/ZIP/Catalog, all 15 images/layout/progress,
CRC/order/hashes, and visual samples 1/8/15. Report:
`.tmp/championcross-tickets/tester/p4/p5-work3-consuming-run-audit.md`.
Both requested Work and Premium consuming-to-END/ZIP/Catalog flows are now
verified in separate same-run executions. Those two successful verifications
used one Work Ticket and one Premium Ticket; total site-observed Premium debits
were two including E3C, whose automatic receipt remains unknown. Gacha and coin
spend were zero; historical Work attempts remain separately ledgered.
