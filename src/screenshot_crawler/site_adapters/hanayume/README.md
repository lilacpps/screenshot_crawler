# Hanayume Site Adapter

## Premium / すぐ無料チケット (2026-11-21)

The observed authenticated `memberOnlyFree/hasAccess=true` episode response can
omit all three ticket fields (`isDisableBonus`, `timeRemainingInSeconds`, and
series `waitAndFreeRecoveryTime`). Exact episode/access/work IDs remain required.
This shape supplies only an already-readable state: stock resolution remains
bounded to the original first target and fresh stock, while both normal Premium
entry and grant-only report `AlreadyAccessible` with the existing Discovery
refresh request. They do not spend a ticket, invent a grant, or capture the free
episode within the Premium attempt. Missing fields in other access states,
explicit null/contradictory fields, and identity drift still fail closed.
Native-state errors identify the failed observation kind without API values.

Implemented through explicit `work_ticket -> premium_ticket` passes. Normal
Batch and `--grant-only all` replan after Work Ticket;
`--grant-only premium_ticket` is also supported. Only Premium uses guarded
per-Work stock selection, with no per-Work limit or durable stock/cooldown.
Work Ticket retains its original local 23-hour skip and 72-hour grant cap.

The site-local `premium_access.py` visits home, closes the unique open campaign
dialog with its scoped `popClose` or legacy `closeCpPop` submit button, including
delayed popups over the home link or gacha spin. The handler stays active through
the optional spin/settle and closes once per home/gacha route (at most two total);
it is always removed on exit.
`Hanayume home popup:` lines in GUI job `stdout.log` record detection/dismissal
and structural evidence on home-navigation failure: bounded dialog/control tags,
classes, `data-e2e`, types, home/gacha phase, link/spin counts, covering elements
and up to five ancestors with controls, plus other visible modal structures.
They exclude text, HTML, URLs, images and account values. Unknown or repeated
dialogs are not clicked and leave diagnostics. Missing/
hidden entry continues to stock selection; no daily ledger, share or uncertain
action replay is used. After a click the page waits five seconds, then requests
fresh stock. Result parsing/verification and the 35-second result wait are removed.
Optional gacha errors log/skip preparation and recover read-only home/auth plus
new stock; unknown stock/auth/access and fatal stops still fail closed. The total
65-second resolver bound remains. Natural account `bonusValue` is ticket stock and `paidCoin` remains
separate. Zero stops the whole pass before another episode/Work. Positive stock
allows one first-target check and selects only the first N existing Catalog
quota candidates; later candidate pages are never explored to find eligibility.
Every selected entry independently checks its exact native episode/work binding.

`ifRead` opens a second confirmation requiring `1枚`, `15日間`, and
`レンタルする`. Each button is used at most once. A checkout route gate allows
only one selected-episode POST with `amount=0,ticketCount=1`. HTTP 200, exactly
one ticket debit, unchanged coins, continuing Work Ticket recovery and a fresh
exact `purchased` grant prove consumption. Native request-start plus remaining
seconds minus one supplies the 15-day expiry through the resource-specific
policy hook; no Work Ticket cooldown is updated. Normal capture continues on
the same Page. Grant-only creates no CONTENT/ZIP and keeps Item pending. Last
ticket completion stops the pass without another Page/sleep. See
[current site note](../../../../note/10_hanayume.md) for proof details and limits.

Bounded live verification used three real Premium tickets total: one probe,
one production grant-only, one production normal Batch on 高嶺と花. Grant-only
saved the native expiry with Item pending; normal Batch reached END and created
a six-page ZIP with Item completed. The daily gacha was spun once (result 1),
with no share/retry. The 2026-11-22/23 popup corrections have synthetic browser
coverage. Read-only shared-CDP home/gacha checks saw no popup; downloaded site code
confirmed the `popClose` submit-button shape, but an actual close was not
re-executed live. No new spin or ticket was used. Existing
Work Ticket verification below is historical and its resource counts are separate.

## Existing Work Ticket checkpoint

Status at checkpoint `467dc69a1ca093ac07e6024b5bddb6575d6cf24c`: Phases 01-04 are complete; implementation, tests, and live verification passed independent review. The focused Hanayume adapter Unit suite plus explicitly selected adapter-browser cases passed 103 tests, 0 failed, 0 skipped/deselected (266 pytest-asyncio deprecation warnings; 7.36s); the exact observed ungranted `mode-store-item-start` row correction passed independent review with 0 blockers. This is separate from the earlier 342-test snapshot. Full/incremental Discovery and normal direct Batch on the existing 0699 grant preserved its future source expiry, reached END with a 30-page PNG ZIP, and used no new checkout. The final normal consuming Batch on `1d10701c05629` passed the Tester audit: checkout HTTP 200, exact native grant transition, source/work persistence, END, and verified 30-page PNG ZIP. Confirmed live ticket use is four on distinct works; the final independent live Reviewer gate passed with 0 blockers, completing Phase 04. The earlier 1d107 attempt is confirmed pre-click (checkout/read POST 0), not a ticket use. Exact control-label, actionability, ancestry, and one-click gates remain required.

## Discovery

Full, incremental, and bounded Discovery wait a fixed 2,500 ms after reading each numbered range before navigating to the next numbered range. There is no added pacing before the first numbered range. This site-local delay is not controlled by the shared runtime pacing settings.

Watchlist targets use the strict episode URL `https://hanayume.com/episodes/<13-lowercase-hex-id>`. Discovery reads rows only from the unique public `epList` under the route-specific observed ancestry. Episode pages use `div.ep-main.series-safe-filter-target[data-e2e="pageEpisode"] > div.series.mode-ep` (the child has no `data-e2e`) > `.series-eplist-wrap` > `.series-eplist-main`; canonical work pages use `div.series.mode-series-top.series-safe-filter-target[data-e2e="pageSeries"]` directly above the wrapper. The public root is direct under main; `eli` rows are descendants inside `.series-eplist-default.has-store-item.mode-last`. The observed direct `epListUser` history sibling is not enumerated; overlapping copies must agree on exact labels except when the exact episode has a fully proven authenticated active Work Ticket grant or premium-ticket rental. Unknown/nested/duplicate roots and every other conflict fail closed. Full range/count/identity validation, global oldest-first positions, buffering, and latest-first/bounded output remain unchanged.

Access badges are interpreted only within their exact row. One exact `無料` maps to `access_mode=free`. One exact `今なら無料` maps to `free` only when the current Discovery attempt verifies the observed account markers on the canonical `/series/<work-id>` route; otherwise it remains `unknown`. Missing/duplicate/other labels remain `unknown` unless exact natural native evidence establishes a nominal `quota` candidate or the coin-only `paid` state described below. A matching `waitAndFree` native type does not authorize entry. A conflicting public/account badge row requires the exact Work Ticket grant or premium-ticket rental proof described below; other conflicts fail closed. Catalog stores only `access_mode`, not the raw label. Auth is attempt-local and never persisted. On an exact route/listing, a missing positive marker set is polled for at most five seconds at 150 ms intervals; deadline means no proof and keeps `今なら無料` unknown. Discovery follows the seed's observed work link, reads auth on the canonical series route, returns to the exact seed, and revalidates work/title/ranges before enumeration.

An otherwise unknown row becomes coin-only `paid` only with fresh positive series
authentication and an exact same-work/episode natural access row with
`accessType=paidContent`, strict `hasAccess=false`, and no
`timeRemainingInSeconds` field. The parser records omission separately from
null or malformed timers. Any timer field, missing/duplicate/foreign native row,
or unavailable authentication leaves this state unknown and preserves stored
grants. Proven denial clears stale grant metadata. Exact free classifications
retain precedence; existing active premium-ticket rentals keep their own grant
proof. No extra API request or resource use is added. Rediscover the work after
restarting the GUI to refresh its stored classifications.

On 2026-10-25, read-only shared-CDP Full and incremental Discovery of Fruits
Basket another (`efb306158cdd3`) through an isolated Catalog both produced
7 free, 20 quota, 3 paid, and zero unknown. The three previously unknown rows
were the exact coin-only denial above. Incremental cleared seeded stale grants
and Policy excluded the three paid Sources. Evidence and limits are recorded
in `note/10_hanayume.md`; normal Catalog writes and resource use were excluded.

Work Ticket rental history accepts the observed exact `レンタル中 閲覧期限 N日+H時間`,
`レンタル中 閲覧期限 H時間`, and `レンタル中 閲覧期限 M分` formats
(`M` is 1..59), so an active rental below one day or hour does not make
Discovery incomplete. The exact authenticated native work/episode
grant, positive bounded remaining seconds, `mode-read`, and single rental marker
remain required for the Work Ticket public/history badge exception. Work Ticket expiry uses native seconds; premium-ticket expiry uses the conservative
display-derived bound described below. Unsupported units and malformed text still fail closed.

### Premium-ticket rental expiry

The API name `purchased` can represent an already active premium-ticket rental;
it does not establish permanent ownership. Discovery accepts its public/history
badge difference only with fresh series authentication, an exact same-work/episode
native `purchased` row with `hasAccess=true` and no explicit zero timer, and a
unique matching-title account row with one `eliRentStat` marker that is also its
sole access label. The row must have `mode-read` or exactly the live-observed
`series-eplist-item mode-store-item-blank` classes. This second shape permits
an active Premium rental before a read marker appears; unknown unread classes
remain unsupported, and Work Ticket history still requires `mode-read`.
The exact displayed `D日+H時間` or `H時間`
countdown supplies `access_granted_until`: observation start plus the displayed
duration minus one hour, matching the display granularity conservatively.
Days are bounded to 0..14 and hours to 0..23; zero/one-hour lower bounds,
unsupported units and malformed text establish no grant. The native 72-hour
Work Ticket timer limit remains unchanged and is not used to calculate this
premium-ticket expiry. Exact free labels keep precedence; other verified premium
rentals use `access_mode=paid` with the display-derived expiry, never `owned`.

Hanayume SitePolicy selects an available paid source as non-consuming `direct`
only before its stored expiry. A paid source without a future expiry is skipped
and never falls back to a Work Ticket. Discovery records no ticket use or work
cooldown and introduces no premium-ticket consumption operation. Existing
`waitAndFree` grants retain their native-second expiry calculation. No CLI,
shared runtime, Catalog schema or resource-selection change is needed.

On 2026-10-24 isolated shared-CDP full and incremental Discovery for `special-a`
both exhausted 296 records, including 18 premium-ticket rentals with display-derived
expiry and non-consuming direct Policy decisions. Normal Catalog writes and
mutating requests were excluded. Discovery/Policy/browser tests passed 147 cases;
Batch Unit and quota/paid direct-browser tests passed 140 cases, with zero skips.
Actual premium-rental Batch capture and all 26 live works remain unverified.
See `note/10_hanayume.md` for evidence paths and validation scope.

## Viewer capture

Manual Viewer entry validates the exact episode URL and scoped work link, then checks the canonical same-work series listing, auth, and target row. `無料` remains eligible regardless of auth markers; `今なら無料` requires fresh verified series auth. If the target is absent from the episode page, its episode preview must match the nonempty, unselected fresh bare-series preview by complete ordered ID/label signature or exact reverse; target-present entry continues to require the exact matching row. Unknown branches, history-only target copies, conflicts, duplicates, and preview drift fail closed.

Configured Batch uses only its selected Catalog episode URL and configured work/episode identity. Hydrated preview rows require unique canonical episode links and exactly one title; WF/IF icon counts are diagnostic only, not identity or access evidence. Live observations show non-target rows without either icon, a target blank row with both, and a target read row with neither account-row icon while the public copy has both. Target-specific classes/rental state, exact native identity/access, and the scoped central control remain separately checked. Free candidates and unexpired episode grants stay direct; an eligible quota candidate uses the existing same-Page Work Ticket flow. Manual URL entry retains its own fresh preflight. For an identity-bound Batch candidate, `configure_run` installs a page-local route guard before the initial `goto`. It passes the exact canonical selected episode document, the selected episode's observed Next RSC shape, and requests outside the `/episodes/*` and `/series/*` route families (including API, static, and image content). It aborts known nonselected Next route data requests only when the URL is HTTPS on an allowed host with no userinfo/nondefault port, has exactly one nonempty `_rsc` query key, carries `rsc: 1`, has resource type `fetch` or `other`, uses `GET`, and has no `next-router-prefetch` header or value `1`; the off-target path must match the observed 13-lowercase-hex episode/work ID with an observed numbered range or `old` suffix. These are treated as route-data attempts, not proof of framework prefetch. Unknown, malformed, off-target document, non-GET, or other unrecognized first-party route requests are aborted and latch a fatal state before ticket entry or capture. A response to any off-target episode/work route is separately audited as an escaped response. The adapter records only counts and a fixed reason code, never request query values or full URLs. The guard is not installed for manual entry or Discovery. Viewer readiness, sequential body capture, pixel proof, and END remain unchanged; direct Batch also rejects the observed central charge/login gate before capture and at each CONTENT state.

The observed desktop spread layout uses explicit counter, wrapper, readiness, visibility, and terminal checks. The adapter captures every body slot in order and cannot reach generic locator/UI screenshot fallback. END is accepted only after full body coverage and the observed terminal UI.

The physical tail is validated as exactly `mode-ci`, two or three exact
`mode-empty mode-pr` wrappers, `mode-good`, and `mode-last`. The exact CI
position bounds the body in both Python and native capture; unknown classes or
tail drift still stop capture. Episode `3a165f3a11574` (Source 36494) exposed
the three-PR variant: 11 counter positions/11 wrappers, an empty lead-in at
slot 1, body slots 2–4, CI at 5, PR at 6–8, good at 9, last at 10. On
2026-10-21 it reached END with three 960x1508 lossless WebP pages through
Runner and isolated packaging. The ordinary two-PR control Source 25326
reached END with twelve 960x1540 WebP pages. Both ZIPs passed CRC, manifest
ordering, and decoding checks; mutations were blocked, no checkout was
attempted, and the normal Catalog was read only. This verifies Runner and
packaging, not normal Batch completion or independent source-pixel equality.
Evidence: `output/hanayume-tail-live-20261021/report.json`.

### R8 leading-empty layout

For the observed layout only, the viewer's `mode-has-top-emptypage` flag together with physical slot 1 having exactly `-cv-page mode-empty` and no canvas identifies a non-body lead-in. The adapter freezes physical body slots from 2 up to the exact validated CI slot (exclusive), waits for the initial `mode-first-page` state, and performs one observed public seek step from counter 1 to counter 3 before capture. In the original R8 two-PR layout the last body slot remains `total-5` (11 body pages in the probed 17-page episode). It preserves physical slot IDs for identity and native proof, while capture/archive order stays sequential. An unflagged blank slot, any other empty body slot, flag drift, missing spread side, or incomplete END fails closed. This passed synthetic browser tests and a standard CLI Batch run for the observed 11-body-page target; an ordinary-layout 12-page control also passed. That run verified artifact format/dimensions and packaging, but did not independently compare the 23 output pages against source-canvas RGBA. See the runbook and site note for exact evidence and limits.

### Counter and physical-wrapper variant

The adapter also supports the observed unflagged episode `e2a7ca7bd6dd7`, whose counter is 17 but whose physical wrapper count is 17. The existing `total + 1` wrapper contract remains supported; `total` wrappers are accepted only for odd totals and with the complete exact top PR and validated CI/two-or-three-PR/good/last tail structure. This includes the live-confirmed top-empty variant on episode `7c893d766d5ac`: 17 counters/17 wrappers, an exact empty slot 1, and body slots 2–11. Body bounds use the last physical wrapper; the unflagged episode captures slots 1–11 and excludes `mode-ci` at 12. Counter/seek validation is unchanged. Native collection and post-encode proof use the same physical bounds and reject tail/count/flag drift. Unknown layouts, missing spread halves, and END without full body coverage still fail closed.

Post-fix standard CLI Batch verification passed for this target (11 pages), an ordinary control (12), and a leading-empty control (11), all at END with verified ZIPs and completed isolated Catalog Items. All 34 members decoded as 960x1540 VP8L WebP; CRC, ordering, archive hashes/sizes, and Catalog/crawl-status checks passed. Independent source-canvas RGBA equality was not measured for these runs. Evidence: `output/hanayume-wrapper-live-20261011-bc7bbdb0/verification.json`; details and test scope are in the site note. No normal Catalog was changed by verification.

## Bounded readiness

On a structurally valid canonical series listing, authentication proof is polled for up to five seconds at 150 ms intervals until the complete positive marker set appears. The route and listing must remain exact throughout; timeout leaves `今なら無料` unknown. Viewer initialization waits up to five seconds for the existing unique current/total counter nodes to contain text. Duplicate nodes fail immediately and malformed values still fail in the strict parser. Synthetic browser tests cover delayed and missing counter/auth states. The auth probe observed markers arriving at 150 ms; the counter-missing probe did not directly measure a delayed transition. The final E2E passed after these bounded readiness checks.

### Viewer layout failure diagnostics

Failed Viewer observations retain the exact rejected metadata under
`adapter_debug.viewer.failure.observation` in the existing
`output/batch/hanayume/<run>/diagnostics/metadata.json`. It includes the current/total
counter, seek values, Viewer classes, wrapper count, and per-slot class/canvas readiness
metadata. `viewer.at_diagnostics` is one later read-only observation, bounded to one second;
it does not replace the failed sample. At most 128 slots (first/last 64 on larger episodes)
are retained, with an omitted count and monotonic timestamps. No URLs, canvas pixels,
API payloads, or browser storage are added to these fields. `adapter_debug.ticket` records
entry-only mode, whether the click was attempted, confirmed consumption, and fallback-read count.
No new CLI option is needed. These diagnostics do not change ticket actions, waits, or retries.

When exact native ticket access never arrives before the existing deadline, the
error now advises: `Catalogの話IDが古い可能性があります。対象作品 (work_key='…')のFull Discovery
(discover --mode full) を再実行してください。` Missing access alone does not prove
an ID replacement; the wording is a recovery hint. Batch keeps its exact ID
checks and never substitutes another episode or clicks on this timeout.
The 2026-11-05 Item/Source 29601 failure stopped before the ticket click: the
old episode URL stayed reachable, while the natural API used a different ID and
the series-access rows omitted the selected old ID. Read-only verification also
found the old exact API returning that different ID. Full Discovery remains the
place for strict identity reconciliation; this message adds no request or Catalog write.
The configured work key is included in the original timeout so metrics can
identify the Work. The outer normal/grant-only Batch failure also includes the
Source's Discovery `key`, `work_key`, and current matching Watchlist `label`;
missing/mismatched Watchlist entries use the Work title marked `[Catalog名]`.
For the reported case these fields identify `fruits-basket` / `フルーツバスケット`.

The 2026-10-18 user grant-only failure for Item/Source 28587 saved a later HTML state
with counter 1/21, 21 wrappers, and the top-empty flag. A subsequent failure on Item/Source
28987 preserved the exact rejected 1/17 counter, 17 wrappers, and top-empty flag. A bounded
read-only live probe confirmed the complete 17-wrapper layout persisted through six seconds.
The parser and native proof now accept the observed odd-counter shorter layout with an exact
empty slot 1 and complete physical tail. Missing wrappers, incorrect blank/tail classes, layout
drift, and incomplete capture remain errors. Direct live initialization on the existing grant
passed, recognizing body slots 2–11; metadata-only seek reached 17/17 and rewound to 1/17.
No further checkout, ticket use, or body capture was performed in that live check. Actual
consuming grant-only was not rerun; synthetic Runner/Executor tests cover that path.

## Capture fidelity

Before its first body capture, initialization now requires one second of unchanged canvas
generation/write counts, wrapper/canvas identities, bitmap dimensions, geometry, viewport and
existing strict readiness metadata, sampled every 100 ms. Changes restart this quiet interval;
failure to settle within five seconds stops initialization. This applies to slot 1 in ordinary
layouts and slots 2/3 after the existing leading-empty intro seek. Later page turns and strict
post-encoding proof are unchanged; a later reset still stops without a capture retry.
Sampling adds no image/pixel readback. If the native observer is unavailable, initialization can
finish its metadata-only quiet wait, but capture stops without a rendered-PNG fallback. The tracking mode and timing
are recorded at `adapter_debug.initial_canvas_settle` in failure diagnostics. No new option is
required. Synthetic browser tests pass late same-pixel reset cases and reject continuous resets;
live reduction in failures has not yet been verified.

Capture snapshots an opaque sRGB/unorm8 full-frame source canvas at its actual dimensions,
including the observed 960x1540 and Yona 960x1508 sources. Width and height must each be positive
integers at most 4096, with at most 4,000,000 pixels per source and target canvas. The draw-time
cache holds at most eight candidates and 12,000,000 source pixels (about 48 MB of RGBA storage).
Over-limit or unproven sources stop capture; no rendered-canvas or screenshot fallback is allowed.
Source dimensions are not inferred from the display size or another page, and may differ between
pages in a spread. Each source must pass the existing full-frame/context/provenance/opaque checks
and exact replay against its selected display canvas. Encoding and native proof both retain the
actual source dimensions. Lossless VP8L WebP method 4 is verified by full RGBA round-trip; a codec
failure may retain only the same verified source PNG at the same dimensions. No new CLI option
is needed. Older output ZIPs are not rewritten by this change. Historical 134-page E2E evidence
below remains specific to 960x1540; current variable-size live verification is in the site note.

Destination draw width/height may retain a fractional part that the Viewer canvas bitmap size
truncates (observed: 934.5x1329 draw into a 934x1329 bitmap). The source rectangle must still be
the complete native canvas and both origins must be exactly zero. Only finite destination sizes
whose floors equal the target bitmap dimensions are accepted: underfill or an overhang of one
whole pixel remains unsupported. Capture retains all eight original draw arguments and replays
that exact rectangle with the observed paint/smoothing state; every display pixel must match.
It never rounds the replay rectangle or resizes the native output. The affected episode
`a087973196a9d` reached END with nine 960x1364 WebP pages, each independently equal to its
draw-time source RGBA; a normal control passed 12 pages. See the site note for evidence.

### Post-encoding verification diagnostics

Native proof rejection still stops capture without retries or a weaker fallback. The error now
includes `verification=<reason>` for console/metrics correlation. Failure details are written to
`diagnostics/metadata.json` under `adapter_debug.capture.verification`: the first failed gate,
before/after selected-slot canvas dimensions, wrapper/canvas geometry, readiness/visibility,
viewport/seek/counters, wrapper/canvas identity equality, and bitmap generation/write counts.
`encode_elapsed_ms` measures the Python encoding stage; verification `elapsed_ms` measures the
browser interval since proof collection, including transport/decode/encoding time.

A failure-only pixel comparison reports `equal`, `different`, `unreadable`, or `not_compared`.
It compares only the same selected canvas at unchanged bitmap dimensions and stores no pixels.
Generation/write changes remain failures even when pixels are equal. Verification timeouts,
evaluation failures, missing observer/proof, and malformed results have distinct reasons.
No new CLI switch is needed. These diagnostics do not establish the cause of historical failures;
the next live failure is needed to identify the actual gate. Synthetic browser coverage includes
same-pixel redraw, pixel change, bitmap reset, replacement, visibility/position/counter/layout drift,
and persistence through the existing failure diagnostics writer.

## Batch policy and execution

Discovery observes the natural same-Page `GET /api/series/access` response and joins `seriesId` plus `episodeId` exactly. A matching `accessType=waitAndFree` promotes an otherwise unknown row to nominal `quota`; exact free labels remain free, and the native access type never authorizes an entry click. Full and incremental Discovery refresh all rows in the already-buffered validated range set, without additional range requests. Before snapshotting each authenticated range, Discovery waits up to five seconds for the episode-local account root to reach the observed ready state. A manual grant requires fresh authenticated series markers and an exact native `waitAndFree` row with `hasAccess=true` and strict `timeRemainingInSeconds` from 1 to 259200. If that episode appears in the account preview, its row must also show `mode-read` and one `eliRentStat` rental marker; a present row without those markers does not grant access. If the exact episode is absent from the preview, that absence is not negative evidence and the exact native row may establish the grant. Unknown/loading/no-user roots fail Discovery closed. No extra range or API request is made. `access_granted_until` uses request-start plus `remainingSeconds - 1`; matching zero remaining explicitly clears it. Missing or malformed evidence preserves the prior grant. Public/history badge disagreement requires that exact active Work Ticket grant or the premium-ticket rental proof above; every other mismatch fails closed.

`HanayumeSitePolicy` admits available free sources as direct, future-granted quota sources as non-consuming direct, paid sources with a future display-derived rental expiry as non-consuming direct, and other available quota sources as one `work_ticket` candidate per work (`quota_limit=1`, commit after observed consumption). `work_ticket` is available to normal and grant-only passes. The local recovery guard is at least 23 hours; longer caller cooldowns are honored. Batch ordinarily uses the unique target row in the hydrated target-local `epListUser` preview. The exact account row classes `mode-current mode-store-item-blank` and `mode-current mode-store-item-start` are both recognized as ungranted only when no rental marker exists; the observed `mode-current mode-read mode-store-item-blank` row without a rental marker is also ungranted because its read flag may represent history while exact native access is false; this is a target-row state distinction, not grant evidence. Active grants retain their stricter read/rental/native requirements. If both unique, nonempty public and account previews are structurally valid but omit the selected episode, an exact same-page `/api/episodes/<episode-id>` response is required for the ungranted prestate in both the initial and final pre-click snapshots; a series-level false row alone is insufficient. It must match all three observed identity fields (`episode.id`, `episode.series.id`, `episode.access.episodeId`) to the selected Catalog episode and work and provide strictly typed `hasAccess`, `accessType`, and bounded `timeRemainingInSeconds`. Duplicate/malformed rows, another current row, or any present contradiction still fail closed. This API evidence never authorizes the click by itself: the exact unique enabled `待つと無料で読む` control must remain under the observed central charge ancestry, with the same-element/actionability check repeated after Playwright's trial click. A ticket attempt is made at most once. Confirmation requires the exact same-page checkout `POST /api/checkout/rental` to return HTTP 200 plus fresh grant evidence. With both previews absent, confirmation requires a current-episode API transition from `hasAccess=false` to `true`, `accessType=waitAndFree`, and positive bounded remaining time, with all three endpoint IDs matching the selected Catalog episode/work. When the target account-preview row is present, the existing stricter positive series-access response plus exact read/rental-history proof remains supported. A present blank target row contradicts either path. Current and series responses are ordered by request-start and equal-time conflicts fail closed. For absent-preview confirmation, a fresh current-episode 3-ID positive proof remains valid when a later-started series response also confirms active `waitAndFree`; both must report `hasAccess=true` and strictly positive bounded remaining time. The countdown values may differ as time passes, so the grant expiry is the earlier of the two request-start plus `remainingSeconds - 1` expiries. A newer denial, paid/unknown state, invalid remaining value, or differing entitlement state fails closed; a fallback read cannot override that contradiction. If the natural current response is missing or the newest native state still explicitly reports `hasAccess=false`, the same Page may issue at most two exact read-only GETs within one attempt-scoped five-second recovery deadline; the limit and deadline do not reset on exception-path reentry. The adapter records confirmation time for the 23-hour work cooldown and the conservative native grant expiry, capped by the policy's 72-hour fallback. Confirmed consumption is preserved through later Viewer, capture, packaging, or interruption failures. Normal Batch stays on the same episode Page for Viewer capture through END and ZIP. `--grant-only work_ticket` confirms entry and updates state with zero CONTENT page captures, zero ZIP, and the Item pending. Generic UI screenshot diagnostics may still be emitted when a candidate fails. Configured direct Batch rejects the specifically observed central Work Ticket/login action both during initialization and again at each Viewer CONTENT state, before capture; ordinary free direct/anonymous entry remains unchanged. Batch does not navigate to `/series/` or enumerate the work before attempting the selected Catalog episode. The current-API transport and exact three-ID response were verified read-only on an already-granted `49b` episode; the preview-absent post-click path is synthetic-only so far, and no further ticket has been used.

The earlier logged-out Phase 05 E2E completed 122 rendered-canvas PNG pages and remains historical baseline evidence only. The final run `output/hanayume_experiment/tester/runs/20261010T231618Z-a02345e9/` completed four candidates (12+50+40+32 pages), all at END, with four ZIPs and four completed Catalog items. All 134 original 960x1540 canvas outputs were lossless WebP and independently RGBA-equal; rendered fallback was zero. The Tester visually reviewed 12 first/middle/final samples. `login-nowfree-metadata-20261010T210447Z-86b4f281.json` contains the one-entry ready Viewer pilot; `r3-auth-marker-20261010T214015Z-6fc6ccb8.json` contains series auth/listing only, not Viewer entry. Final full-run evidence is in `final_report.json` and independent audit files in the run directory.

An earlier changed-source Hanayume suite passed 281 tests with zero skips/deselections. The affected run at base HEAD `e1dac090ba0940faa8c452b758b047eda08caf47` reported 332 passed, 1 failed, 0 skipped/deselected (306 warnings; 465.55s). The failure was in `test_hanayume_delayed_native_grant_body_survives_multiple_reconciliation_polls`: the synthetic checkout modeled the series grant but left the fallback current-episode endpoint false. After the fixture was corrected to report the successful checkout grant, a focused 7-node family passed 12 cases (0 skipped; 5 warnings; 71.02s). The delayed-body case now keeps the truthful current endpoint response pending for 400 ms, allowing the test's 350 ms series-body capture to finish through multiple nondestructive polls; no production timeout or proof was changed. After fixture-only review, the final five-file affected suite passed 333 tests with zero failures, skips, or deselections (306 pytest-asyncio warnings; 459.91s). Four focused auth-deadline unit contracts and the auth/Discovery browser family also passed. The pre-guard full-repository snapshot recorded 3718 passed and two failures outside Hanayume: a Kadocomi fixture failure and a Younganimal failure whose cause remains unknown. The original two failures in an earlier Hanayume run were not reproduced and their cause remains unconfirmed. Stage 5ca6372 live serial Batch validation used the already-granted `49b7e11049871` (30 PNG pages, 925x1329) and free `8c6` work (VP8L); both reached END and passed ZIP audit, checkout count was zero, and Page A closed before Page B opened. Two off-target RSC attempts were blocked with Chromium's default `ERR_FAILED`; a later focused browser test with explicit `blockedbyclient` observed `net::ERR_BLOCKED_BY_CLIENT.Inspector` and zero off-target responses. The bounded post-commit live error-code re-audit passed with zero off-target responses. Consuming normal-Batch and grant-only Work Ticket live audits remain pending. Exact commands, warning/deselection accounting, and remaining review gates are in the [Work Ticket progress log](../../../../runbooks/hanayume-work-ticket/PROGRESS.md). The only ticket remains the single Phase 01 approved grant.

## R9 configured Batch live verification

The target case `aca2240729bd0` completed 10 pages at END; its isolated ZIP audit passed for 10 960x1540 single-chunk VP8L WebP members (7,161,994 bytes; SHA-256 `69e1ff1fcd1bc460e3ab76d28289454cd2432e74c9b23d25f74b35baa37232c9`). Its metrics record one canonical episode document request and zero series/range document requests. The normal control case in `output/hanayume_experiment/tester/runs/r9-control-diagnostic-20261011T015208Z/` performed fresh standard Discovery from one isolated Watchlist target and then Batch; one source was added, and its 12-page run reached END with a CRC-passing ZIP containing 960x1540 VP8L WebP. Its Batch metrics also show one canonical episode document request and zero series document requests. Independent ZIP/Catalog audit and first/middle/last visual review passed for the control. One non-document HTTP 502 was recorded; the run completed with zero retries. Neither case independently compared source-canvas RGBA. Full reports and the metrics-output side effect are recorded in the [progress log](../../../../runbooks/hanayume-free/PROGRESS.md).

## Runtime and verification

The adapter uses the shared Crawler Chrome through the existing CDP `BrowserSession` and Playwright `Page`; it does not launch Chrome or select a profile. The AccessGuard relevant-host profile includes `hanayume.com`, `www.hanayume.com`, and the observed image host `viewer.hanayume.com`.

Implementation details, live evidence, test results, deferred authentication, and the next phase gate are recorded in the [Hanayume site note](../../../../note/10_hanayume.md) and [free-only runbook](../../../../runbooks/hanayume-free/README.md).
