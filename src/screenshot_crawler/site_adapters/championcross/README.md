# Championcross Discovery and Viewer

Full Discovery reads and verifies all public episode ranges before yielding
records. The Viewer requires fresh proof of free access, an existing rental, or a confirmed Work Ticket grant. It prefers verified source Canvas pixels and uses rendered Canvas PNG when source evidence is unavailable. Batch supports free/direct captures and the evidence-bound Work Ticket path through the existing runner, packager, and Catalog completion flow.
CLI registries, runtime
defaults, URL registration, and complete-list preview are connected through the
existing GUI registration flow.

Unscoped Incremental reads numeric ranges newest-first and stops after five
consecutive run-start known sources, retaining every new source before that
boundary. Older episode access/grant refreshes require Full Discovery.

## URL and listing contract

- Accepted Discovery target: `https://championcross.jp/series/<13 lowercase hex>`.
- Episode identity is Work-scoped as `<work-id>:<episode-id>`; episode URLs are
  canonical `https://championcross.jp/episodes/<13 lowercase hex>`.
- The adapter reads the numeric `1-30`, `31-60`, … controls, one no-href
  `...` overflow marker when present, and the exact `最新話から` `/new` control.
  It derives the total and number of ranges from
  those controls; each nonfinal range must contain 30 positions and the final
  range may be shorter.
- Every range is opened as its own exact canonical main-document GET. The
  adapter blocks redirects, unplanned main-frame navigation, and non-GET
  requests to Championcross, except it recognizes the exact observed
  `POST https://championcross.jp/api/missions` as write-shaped telemetry and
  aborts it without stopping the listing. It stops on 403, 429, other
  first-party non-GETs, explicit Cloudflare challenge markers, or visible
  CAPTCHA UI.
- A range must retain the Work title and same full range map. Its public owner
  must be unique and contain one direct `.series-eplist-default.mode-last`
  listing. Anonymous mode requires the public owner to be visible and
  positive-size. In the observed authenticated mode, the public owner is
  hidden; its ordered canonical links and titles must match the visible
  `.mode-user.mode-has-eps` listing. Member-only campaign rows also require
  the exact matching access marker there. An empty `.mode-no-user` mirror is accepted
  only at zero height. Transient `mode-loading` waits for a settled state;
  populated loading mirrors fail closed. All public row
  siblings must use the observed exact row, link, and title markers.
- Each episode row has its direct episode link alone, or one exact
  `DIV.series-eplist-store-item` followed by that link. The store cell may be
  populated or empty and supplies no episode identity or access permission.
  Other siblings and competing episode links remain incomplete; out-of-wrapper
  access signals remain unknown. Rental countdowns use the same row structure.
- The canonical URL, Work title, range map, and public row data are sampled
  twice and must match. All visited ranges, row counts, IDs, positions, and guard
  state are validated before the adapter yields any record. Full, complete-list
  preview, and explicit scope/exclusion validation read every range. Unscoped
  Incremental reads only the newest ranges needed to reach five consecutive
  known sources. New sources reset that streak; an initial run without a known
  boundary still reads the complete listing. Each visited page validates all
  of its up-to-30 rows, while only the newest prefix through the known boundary
  is emitted with its original global display positions.
- Access classification reads only the unique row access wrapper and its
  observed direct child tree. Free requires the whole wrapper text to equal
  the exact badge label. Quota requires it empty. Paid requires it to equal the
  positive numeric `eliPrice`. Extra text, markers, children, or out-of-wrapper
  access signals remain `unknown`.
- Full-list preview and same-Page exclusion replay use the existing Discovery
  interfaces. Global display positions remain 1-based in oldest-first listing
  order; records are yielded newest-first. The adapter does not write Catalog.

## Access classification

| Catalog access mode | Exact public row evidence |
| --- | --- |
| `free` | One `SPAN[data-e2e="eliFreeBadge"].mode-free` with exact text `無料` or `今なら無料`, or the exact `eliMemFreeBadge` / `今なら無料` pair confirmed by the matching authenticated row |
| `quota` | Exactly one each of the SVG markers `eliWfIcon` and `eliIfIcon`, both with the observed access-icon class; no free or paid marker |
| `paid` | One observed paid wrapper and one `SPAN[data-e2e="eliPrice"]` with a positive numeric amount and one nested `IMG[data-e2e="eliCoinIcon"][alt="コイン"]` |
| `unknown` | Any missing, conflicting, duplicated, unfamiliar, or unproven access structure |

A single quota icon is unknown. Campaign expiry is unset. Rows are `available=True`
when they appear in the public Work listing. A matching authenticated quota
row with one exact `eliRentStat` badge and a positive countdown supplies
display evidence for an existing rental. The public access mode remains
independently classified, and `mode-read` is not required. A display countdown
is used only when native timer evidence and a future saved grant are both
absent; durations of one hour or less supply no direct grant. Public free,
quota, or paid labels alone do not clear a saved grant. See Native access
refresh below for exact native update and clear rules.

## Viewer and capture contract

- `ChampioncrossAdapter` accepts one canonical `/episodes/<id>` URL. Before
  initialization it requires the exact same-document episode canonical URL,
  unique `header#xHeader` work link with its header `data-series-hash`, the
  Viewer `data-series-id`, and the settled current public episode row to agree.
  The exact badge pairs above apply to either observed preview branch.
  Member-only campaign access requires the matching authenticated current row.
  Current-row rental proof requires the public quota icons and the matching
  authenticated `eliRentStat` countdown.
- Current public/authenticated rows accept a direct episode link, optionally
  preceded by exactly one `DIV.series-eplist-store-item` with no other classes.
  This cell may be empty or contain volume metadata and supplies no episode
  identity or access proof. Competing episode links, unknown/duplicate siblings
  and access markers outside the unique access wrapper remain unproven.
- Batch opens the exact Catalog episode URL once per attempt. If both
  branches of the observed preview omit that episode, the adapter checks the
  unique episode header, canonical URL and Work identity, and the live Viewer
  mode on the same document. For an omitted rental it also checks the settled
  authenticated listing and a future Catalog grant. It performs no Work
  listing navigation. A route,
  canonical URL, Work, or current-row mismatch stops the acquisition. A known
  charge gate on the exact target leaves the candidate pending and eligible
  for a later run after access changes.
- Manual crawl uses a separate tab for an omitted-preview campaign or rental lookup.
  It stops at the first validated Work range containing the exact episode,
  with the existing 3-second range pacing, 100-range bound, and a 6-minute
  lookup deadline. The episode row and header episode title must agree.
  The tab closes before capture. Member-only campaign and rental access
  require a settled authenticated Viewer listing.
- The current document must also have one `.ep-main-content.mode-viewer`, no
  visible `.ep-charge-act-btn`, and no visible sign-in/register control inside
  an access dialog. The adapter rechecks the bound episode and those gates
  immediately before each capture and before accepting END.
- Batch's read-only check after an unknown state requires the bound episode,
  no access gate, and visible body canvas.
- Only the observed horizontal RTL desktop spread (`mode-spread.mode-pc`) and
  narrow single-page (`mode-single.mode-sp`) layouts are accepted. Known
  observed root UI flags such as `mode-has-pr`, `mode-ci-page`,
  `mode-pr-page`, and `mode-lastad-page` are allowed but do not affect the
  layout proof;
  unknown flags or opposite-direction markers fail closed. The adapter derives
  the number of page wrappers, seek `max`, and active physical indices
  from the current document. Spread step is 2, single-page step is 1; the page
  counter and visible wrapper group must agree with the seek position. A spread
  is ordered from its right wrapper to its left wrapper. The top `mode-top-pr`
  slot, comic-info, PR, prelast-ad, and tail markers are structural non-body
  slots and never become captures.
- A desktop spread with `mode-has-top-emptypage` must start with the top PR
  slot and one canvas-free `mode-empty` slot. The adapter advances past this
  non-body spread by one normal seek step. Body slots then start at physical
  index 2. A missing flag or blank, a blank elsewhere, or a canvas in the
  lead-in fails closed.
- After Work/Premium Ticket entry, normal capture and grant-only also advance
  this exact stable PR/blank lead-in once before requiring visible body. The
  current native grant and unchanged target/layout are checked before seeking;
  the first body spread and visible Canvas must be observed afterward. This
  preparation shares the original 15-second Viewer deadline, performs no
  capture, and does not dismiss unknown dialogs or retry a seek. Normal capture
  then follows its existing rewind and full-body coverage path.
- Inactive future body wrappers may have no canvas yet. A current body wrapper
  is capturable only after it has `mode-loaded mode-rendered` and exactly one
  positive-size canvas. The adapter rewinds through the public range control,
  captures only the next contiguous body slot or spread, and advances by the
  observed seek step. After all body slots are captured, it seeks to the
  observed minimum and accepts END only when `mode-last-page`, the exact active
  terminal wrapper group, and complete body coverage agree.
- For the first or next expected body group, a bounded observer snapshots a
  matching Canvas source at draw time after fresh direct access proof. Source
  evidence requires a full-source origin-clean sRGB draw and exact pixel
  equality when the snapshot is replayed onto a Canvas with the display
  dimensions and draw settings. The entire group must pass. Source pixels
  are encoded at the source dimensions as lossless VP8L with a decoded RGBA
  round-trip check. Manifest provenance is `source_canvas_lossless_vp8l`.
  Verified source PNGs use `source_canvas_png` if WebP encoding fails.
- In the observed episode `9be2fa7797f29`, the 844×1200 source Canvas is
  composed from repositioned 211×300 rectangles cut from JPEG inputs.
  This geometry does not qualify for whole-MCU lossless JPEG permutation.
- Unavailable or ambiguous source evidence uses the independently verified
  origin-clean rendered group with `rendered_canvas_png` provenance. A
  tainted, unreadable, duplicate, or changed rendered Canvas stops capture.
  The observer uses ordinary Canvas readback and the Viewer guards keep the
  Work, episode and page bound to the captured group.
- The observed non-navigation `POST /api/missions` and current episode's
  same-origin main-frame fetch `POST /api/episodes/<id>/read` and
  `/api/episodes/<id>/readCompleted` are aborted before dispatch. Unexpected
  writes, redirects and top-level navigations stop the Viewer.

## Direct Batch policy

`ChampioncrossSitePolicy` uses Catalog ordering. An available `free` source
or an available `quota` source with an aware future `access_granted_until`
uses `direct` without recording new consumption. Quota without such a grant
stays pending unless one of the explicit Work or Premium Ticket passes is
selected. Automatic paid/coin rental or purchase remains unsupported; the
ticket paths are described below. Run
Discovery in the signed-in Crawler profile after renting by other means to
refresh the Catalog before Batch.

## Work Ticket Batch access

`ChampioncrossSitePolicy` exposes ordered `work_ticket` and `premium_ticket`
passes. Available quota rows remain normal Batch candidates in Catalog order.
The Work pass selects at most one candidate per Work. Work Ticket resolution does not open a Work listing or
probe sibling episodes. A locally recorded Work cooldown is a 23-hour minimum;
the cooldown is checked before Page creation. A source with a future bound
grant remains a direct candidate.

For the selected Catalog episode, the adapter binds the Catalog identity, URL,
current native episode, Work header, and `seriesHash`-scoped series-access row.
It requires a positive authenticated account, `waitAndFree` with no existing
access, `isDisableBonus=false`, and one unique visible, enabled, uncovered
`button[data-e2e="wfRead"]` with the exact observed class, parent scope and
text. A visible `ifRead` sibling is allowed; a rental confirmation or other
unknown control blocks the action. Missing recovery time is accepted only
because the observed site client checks a falsey recovery field together with
this exact actionable control. Explicit null, malformed, positive recovery,
stale state, or identity conflict fails closed.

The adapter permits one POST `/api/checkout/rental` with exactly
`{"articleIds":[<target episode id>]}` after that selected UI action. It does
not retry, change resources, or navigate away after dispatch. The served Work
component does not set a Content-Type header for its JSON string body; a local
synthetic Chromium request emitted `text/plain;charset=UTF-8`. The site-local
checkout predicates accept that exact normalized browser default and retain
their prior `application/json` behavior. Bare plain, other charsets, extra
plain parameters, and other media types remain blocked. A confirmed use
requires checkout HTTP 200 and fresh same-account native episode and
`seriesHash`-bound series access for the same target, both showing the grant;
the episode countdown must be positive and bounded. The stored expiry is
derived from the native countdown and request start with a one-second safety
bound. Confirmed consumption and the source grant are persisted before Viewer
readiness or capture checks, so a later failure retains the grant and leaves
the Item pending. Any post-dispatch missing/contradictory proof, observer
overflow, account change, or non-200 other than 403/429 becomes an unconfirmed
fatal outcome, never an expected resource-unavailable skip. HTTP 403/429 are
fatal access stops; no possible debit is recorded without complete grant proof.

The served Work success callback reloads the current episode document. The
guard permits one exact canonical same-episode main-frame GET only after the
exact checkout Request receives HTTP 200. It consumes that permit before
transport, rejects query/fragment/off-target/repeated navigation and redirects,
clamps it to the existing reconciliation deadline, and revokes it on every
entry exit. For this reload only, native confirmation requires positive
same-account auth plus exact target episode and pinned-series requests that all
started after reload. Current-grant checks apply the same three-request
generation boundary. Old auth or native rows cannot prove the refreshed
document. Missing or pre-reload observations wait only within the bounded
reconciliation, while wrong, negative or malformed fresh evidence leaves the
attempt unconfirmed. Synthetic Browser tests cover the checkout-triggered
reload guard. During C3 preparation, a separate read-only same-page reload on
the already-granted C1/C2 target (Work `17c3325950e64`, episode
`09c21ae455176`) returned HTTP 200 and the live Viewer client issued fresh
auth, exact episode, and same-Work series reads, each HTTP 200. This confirms
the ordinary client refresh requests, not a checkout-triggered guard pass. The C1 live
checkout returned HTTP 200 but stopped at
`unexpected_navigation` before same-run native proof; later C2 native and
Discovery evidence does not retroactively confirm C1 consumption.

Normal Batch continues on that Page through the existing Viewer, END and ZIP
packaging. Grant-only confirms the resource through the same entry flow but
creates no page capture, ZIP Artifact or completed Item. Dispatch timeout or
uncertain poststate stops without replay. Synthetic tests cover these paths.
Historical Stage B1 remains an unresolved request without a response and is
not replayed. C1's separate exact Work checkout returned HTTP 200 but the Batch
stopped before same-run native proof, so consumption remains unconfirmed. C2
later showed a positive finite native Work grant and production Discovery
persisted its expiry; a separate direct/no-resource run reached actual Runner
END with 16 pages and a ZIP Artifact. These observations do not retroactively
change C1's Batch consumption state. The exact Work-root charge-status label
remained unverified; C0 had observed the availability marker only on the
episode page. Stage B1's exception-path snapshot remains diagnostics-only and
did not reach END, ZIP, or Artifact. See the isolated evidence record in the
runbook.

C3 used one separately authorized Work Ticket for Source/Item 201, episode
`6759fc2ecbd44` in Work `113178d170944`. The checkout and exact reload returned
HTTP 200, and fresh target-bound auth/episode/pinned `6..6` reads confirmed a
finite `waitAndFree` grant that was persisted before Viewer readiness failed.
The Runner stopped on `off_target_episode_api`; Item 201 stayed pending and no
END/ZIP/Artifact was produced. A later exact-target read-only check confirmed
positive finite native access and no visible Work/Premium entry controls. The
failed C3 Batch recorded only a broad guard reason. A separate read-only page
observed a same-target `/api/episodes/<target>/like` GET with query; it was
aborted before dispatch, with no prefetch flag. This shape is consistent with
the guard reason but was not captured in the failing run. Work and Premium
guards now abort that exact auxiliary GET when exactly one ticket resource is
configured, without a violation or access proof; other suffix/query,
wrong-target, non-GET, iframe and navigation requests remain fatal. The live
request shape was directly observed only on the Work Viewer; Premium handling
is covered synthetically. A corrected zero-resource existing-grant Work entry
reached Viewer readiness; the production guard aborted the observed same-target
`/like` request without a violation or new resource use.

C4 reused the saved C3 Work grant through the direct path. The actual Runner
reached END with 23 pages, completed Item 201, and produced one ZIP Artifact
(10,264,444 bytes); checkout and resource consumption were both zero. The Work
resource state did not change. The saved Source expiry advanced by 0.186209
seconds through the native callback. The isolated pre-packaging capture is at
`.tmp/championcross-tickets/p4-stage-c4/audit/capture`; independent artifact
and visual audit passed for all 23 decoded WebP/VP8L pages, manifest/progress
slot coverage, actual END, ZIP CRC/order/member hashes, Catalog Run/Artifact/Item
state, and first/middle/last visual samples. Report:
`.tmp/championcross-tickets/tester/p4/c4-independent-artifact-audit.md`. No
further ticket use is authorized.

## P5 current live checks

P5 E1 used one Work Ticket on Work `1b5a308a46824`, episode
`0703caaf674a7`. Checkout/reload returned HTTP 200 and fresh native proof
confirmed and persisted the finite grant. The Batch failed before capture while
the Viewer shell/spinner was present but no readable body was found; Item 8
remained pending with no END, ZIP, or Artifact. E1 is preserved and never
replayed. The bounded body wait above covers the observed readiness gap without
relaxing the body or capture gates. A later zero-resource existing-grant Work
initializer reached a readable Viewer. Work2 read-only preflight passed on Work
`f67370b40ec1a`; its target was ungranted and `wfRead` ready, with the guard
unarmed. E2B arms a one-shot exact document-navigation waiter before checkout.
A complete early receipt is committed once and retained, but capture still
requires that HTTP 200 reload and fresh post-reload native proof. Initial body
readiness remains within its absolute deadline; later current-access waits do
not refresh the network and cannot hide completed contradictions. Final
The pre-recovery-delta E2B selection passed 258 tests with 0 skips, and
independent review found no blocker. This is the prior snapshot, not verification
of the recovery-countdown correction below.

Premium E0 read-only inspection saw stock 15 for the actual first planned
candidate, Source/Item 200 / episode `51e7a758cbc50`. One exact `ifRead` opened
a unique modal showing `1枚` and `15日間`; `rentConf` was not clicked, stock
remained 15, and no checkout or gacha was dispatched. The Premium reload,
receipt-retention, and post-reload proof lifecycle has synthetic coverage.
P5 E3 opened this exact entry modal, then stopped at its episode-snapshot
recheck before `rentConf`; checkout and debit were zero. A bounded read-only
comparison found the valid recovery countdown decreased from `50,253` to
`50,250`; the other checked episode fields, account, stock, coins, and pinned
series remained equal and valid. The site-local recheck now accepts only an
equal or decreasing positive integer recovery countdown within its established
maximum, while retaining exact equality for all other episode fields. Unit and
Premium Browser/Batch regression fixtures cover accepted countdowns and
invalid, missing, malformed, boolean, increasing, or unrelated-field changes.
The focused selection passed 20 tests and the affected Premium selection
passed 148 tests, both with 0 skips; independent review approved the recovery
delta. E3B then stopped before confirmation with `premium_ticket_unavailable`,
checkout/debit 0, and stock still 15. Its DOM showed the confirmation button
under `.dialog-content-wrap > .dialog-content > .dialog-btns`; the prior
production selector expected a direct dialog child. The implementation now
matches that exact observed chain and requires exactly one confirmation control
in the owned open dialog. The 9-case focused selector selection and 151-case
affected Premium selection passed with 0 skips; independent review approved the
delta. E3 and E3B are never replayed. E3C sent one exact checkout POST and got
HTTP 200. The Premium client completes in the same document, not by reload.
The initial Batch did not complete automatic receipt proof or write a Source
callback. A separate read-only reconciliation observed stock 15→14, unchanged
coins, and a fresh finite purchased grant on the exact target episode and
pinned series row. This confirms one site-observed debit, but not E3C's
automatic receipt or Catalog callback. E3C produced no END/ZIP/Artifact in its
own run and is never replayed. A later separate zero-resource direct Run 6
completed Item 200 at END23 with ZIP and Catalog Artifact 2. Its first audit
false-failed slot coverage by comparing physical slot IDs 2–24 against
`body_slot_count=23`. Independent same-episode DOM evidence maps wrapper 0 to
top PR, wrapper 1 to the blank lead-in, and body wrappers 2–24; the corrected
independent audit B0 confirms exact coverage and other artifact checks. This
layout proof is prior-DOM evidence, not Run 6 DOM provenance.

E3D used one exact Premium checkout for Source/Item 199 / episode
`298f6ae5ce349`: automatic receipt, stock 14→13, unchanged coins, same-document
Runner END25, ZIP, and Catalog Run 7 / Artifact 3 completed Item 199. Independent
audit B0 passed receipt-to-END/ZIP/Catalog, same-run body slots 1–25, files,
hashes, ZIP integrity, and visual samples. The separate zero-resource revisit
confirmed stock 13, finite grant, no charged marker/actions, and exact identity.
This verifies the Premium same-run flow. E3C and E3D account for two observed
Premium debits; only E3D has confirmed automatic receipt. Work3 also completed
one Work receipt-to-END15/ZIP/Catalog Run 1 / Artifact 1; independent audit B0
and a fresh zero-resource revisit passed. Both requested same-run resource
flows are verified. Current code performs one bounded same-document auth/stock/episode/
pinned-series read set after checkout HTTP 200. Completed contradictions remain
terminal, valid pending auth/stock/episode reads block receipt within the
original deadline, and earlier shorter positive episode timers cap expiry.
The current affected selection has 307 unique passes and 0 skips. The full runs
had one unit test-double setup failure and one Windows path-length failure;
both affected cases passed isolated reruns on the same source. See the ticket
PROGRESS for commands, output, and final review status.

A separate authorized Work2 E4 attempt used Source/Item 72, Work
`f67370b40ec1a`, episode `be2c01c19e134`. Checkout and exact reload returned
HTTP 200, but automatic receipt remained unknown; E4 itself persisted no Source
expiry, cooldown, END, ZIP or Artifact and is never replayed. A fresh read-only
reconciliation later confirmed positive finite native `waitAndFree` access on
the exact episode and pinned `1..5` rows. A distinct zero-resource direct Run 2
used the saved grant and completed Item 72 with audited END20/ZIP/Artifact. This
does not confirm E4's automatic receipt or same-run consumption-to-END.

## Premium Ticket Batch access

Premium is account-wide and resolves one Work at a time. Its candidate pool
keeps Catalog order without a per-Work quota limit; fresh stock N clips the pool
to its first N candidates. Only the first candidate for a Work receives an
entry preflight. Work Ticket ready state skips Premium for that Work, zero
stock stops the pass before entry navigation, and unknown stock/access fails
closed. Work remains on its Catalog URL and local cooldown path.

The resolver visits the site home, optionally uses the daily free gacha when
fresh authenticated state reports `canRollGacha=true` and `gachaTimes=0`, then
reads fresh account stock. A per-BrowserContext latch permits only one possible
bodyless `/api/gacha` dispatch; the client retry after HTTP 429 is denied. After
five seconds it refreshes auth and stock. An optional UI failure can recover
only through read-only home/auth/stock checks; authentication contradiction is
fatal. It does not dismiss an unknown dialog or inspect sibling episodes.

Entry requires the same target identity and account, sufficient fresh stock,
and native eligibility. The adapter opens one exact `ifRead`, rechecks auth,
stock, coins and access, then confirms only a unique modal with price `1枚` and
term `15日間`. It allows one UI checkout with exactly
`{"articleIds":[<target episode id>],"amount":0,"ticketCount":1}`. It
uses the same observed no-header string-body transport and exact content-type
allowlist as the Work path, while retaining Premium's typed payload validator.
It confirms consumption only from HTTP 200, same account, stock minus one, coins
unchanged, and fresh same-target `purchased` access with a positive native
timer no longer than 15 days. The Premium timer is not capped by the Work
Ticket rule and does not update Work resource state. Confirmed consumption is
stored before Viewer readiness. Normal Batch uses the same Page through END/ZIP;
grant-only ends with zero pages and no Artifact, leaving the Item pending.

Premium Browser/Batch fixtures cover the same-document one-readset proof,
receipt persistence, pending/error fences, and no-replay behavior. On E3C, one
exact checkout returned HTTP 200; a later separate read-only reconciliation
observed stock 15→14, unchanged coins, and a fresh finite purchased grant. This
is a site-observed Premium debit, but E3C's automatic receipt/Catalog callback
and same-run END/ZIP/Artifact remain unconfirmed. Gacha has no live spin/result.
Popup dismissal remains unverified and unknown dialogs are left untouched.

## Native access refresh and existing grants

Full and Incremental Discovery join only authenticated, same-Page native access
observations whose query, Work, episode and row identities are exact and unique.
A fresh positive `waitAndFree` or `purchased` row with a bounded positive timer
updates the Source expiry from request start minus one second; Work is capped at
72 hours and Premium at 15 days. A same-run, identity-matched rental countdown
is weaker evidence: it may establish a conservative expiry only when no fresh
native timer or future stored expiry exists, and it never extends that expiry.
Unknown, incomplete, duplicate or contradictory observations preserve the
stored grant. Only the observed exact `hasAccess=false` / `waitAndFree` or
`paidContent` row with a missing or exact-zero timer clears it. `purchased` is a
rental state, never permanent ownership, and never changes the independently
classified public access mode.

A finite grant on an independently verified public `quota` or `paid` Source is
eligible for direct access while fresh target-native proof remains active.
Unrented `paid` and `unknown` Sources remain ineligible. The Viewer accepts the
site's exact quota badge pair or exact paid-price wrapper with fresh matching
native rental proof; historical `mode-read` is not required. Existing grants
are non-consuming in normal Batch. Grant-only skips an already granted target
and leaves the Item pending without an Artifact. A stale Discovery mode may
refresh only when the same-document listing proves exact ordinary, campaign or
member campaign free access; rental state alone does not trigger a free refresh.
The shared confirmed-grant callback remains monotonic and records an initial
bound or extension; it does not persist a shortening or clear. Current-Page
access uses the minimum of the saved Catalog bound, fresh native bound, and
current exact proof. Discovery persists a shorter or cleared bound on its next
Full or Incremental refresh.

The direct native rental gate requires target-specific episode and Work-series
access observations. P3 static and synthetic coverage does not establish that
every omitted-preview target appears in both live native responses. After P3,
C3 confirmed one live finite Work grant for its exact Work/episode; C4 reused
that saved grant in a separate direct run that reached END/ZIP. These checks
verify the observed target, not every omitted-preview target or all Works.

The corrective query evidence is target-specific: the first Catalog quota
target `09c21ae455176` in Work `17c3325950e64` had native
`seriesEpisodeNumber=10`; one bounded `10..10` response returned exactly that
target row. This is an empirical point-response mapping, not proof that the
served UI automatically derives range bounds from the episode number. The
strict probe could not read the header identity, so production DOM and action
gates remain in force. This R3 mapping is historical; it did not establish the
UI range formula. Later C3 fresh native proof and C4 direct capture were for
Work `113178d170944`; they do not generalize the mapping to other Works.

Before using a current rental, each newer same-Work native response that parses
the exact target row is compared against the pinned row. Access or type changes,
invalid timers, pending response bodies, known episode-number/range mismatch,
or a targetless window when the episode number is unknown stop the path. A
newer same-type shorter timer caps the current and callback expiry; a longer
timer cannot extend it. Exact-row identity can bind same-Work observations when
the episode number is absent, but no-row partial responses cannot be presumed
non-covering without a known episode number. Generated point lookups require
the known native episode number and the strict single-target response shape.

The CLI manual and Batch adapter registries, Discovery registry, and Batch
policy registry include Championcross. `crawler.yaml` uses a 10 s delay between
Discovery targets, 1.5 s between Viewer turns, and 5 s between Batch
candidates, with 403, 429, challenge, and CAPTCHA stops enabled. Within each
Work, Discovery waits 3 s before every numeric range navigation, including the
first range after the canonical Work page. This separate site-local gap follows
the neighboring Younganimal Discovery interval; the target delay matches
Hanayume's runtime setting.
The adapter supplies `genre="漫画"` as output metadata fallback so archives
use the manga library folder; existing explicit Catalog/request metadata
continues to take precedence through the packager.

## Registration and preview

The canonical Work URL is accepted by the existing URL resolver and normalized
to `https://championcross.jp/series/<work-id>`. With optional title lookup enabled,
registration reads that canonical document through `registration_document`
and prefills the label if one `og:title` agrees with one `h1.series-h-title`
after excluding `.g-hidden` text. The user confirms the prefilled label.
Unavailable or ambiguous title evidence allows manual entry. A redirect or
conflicting canonical URL blocks the candidate.

An episode URL is held as a
blocked conversion candidate until the user opts into metadata/conversion.
Conversion uses the existing `registration_document` guard for one exact
canonical episode `GET`, with scripts and other requests denied. It requires
the canonical episode to match the input, one `header#xHeader` with a valid
`data-series-hash`, one exact canonical Work link whose Work ID matches that
header, and nonempty link text. The same document supplies the manually
confirmable title. Mismatched or incomplete evidence stays blocked. A proved
episode input saves only the canonical Work URL; it does not open the Work or
episode listing during conversion.

Championcross is in `registration/draft.PREVIEW_SITES`. The existing Work
editor can use the site-local complete public listing preview for range and
exclusion selection. Preview remains read-only; saving updates only the
Watchlist, and Full Discovery/Batch continue as separate explicit operations.

## Verification and limits

`tests/unit/test_championcross_discovery.py` checks strict URL parsing, declared
range validation, exact access classification, and the single aborted telemetry
route. `tests/unit/test_championcross_adapter.py` checks the wrapper-count
bound. The synthetic browser test
`tests/integration/test_championcross_discovery_browser.py` covers full
buffering, positions, all supported access classes, missing rows, exclusion
replay, range redirect rejection, settled user mirrors, malformed markers,
429/challenge stops, and telemetry aborts. The Viewer browser test
`tests/integration/test_championcross_viewer_browser.py` covers Runner output,
rewind, single and spread ordering, odd terminal layout, lazy canvas loading,
non-body slots, fresh-access/work drift, duplicate canvases, and navigation
blocking, and observed telemetry abort rules. Its Batch cases verify free and
active rental planning and exclusion of expired or unproven access, then exercise Catalog →
BatchExecutor → Runner → ZIP → Catalog completion and pending status when END
is not verified. Fixtures contain only synthetic HTML and generated colors;
no real page content is stored.
`tests/integration/test_championcross_registration_browser.py` covers one
inert episode-to-Work conversion, canonical/header/link mismatch rejection,
redirect rejection, guarded series title lookup, and Watchlist preview/save
with no Catalog write.
`tests/unit/test_gui_url_registration.py` verifies the canonical Work URL
uses the existing confirmation flow with a prefilled or manually entered label
and that Championcross is marked preview-capable.

Phase 06 synthetic E2E verified a 32-row listing preview with a saved
exclusion, Full and Incremental Discovery through the CLI path, one direct
eligible free source with quota skipped, and three verified PNG captures. The
run reached END, produced a ZIP and Catalog Artifact, then replanned to zero
candidates. The Lead's affected suite passed 938 tests with no skips.

A guarded production-navigation check reached verified END on episodes
`9be2fa7797f29` (12 body slots) and `39dbff981cfce` (8 body slots). Its
harness substituted slot/identity proof for capture and suppressed pixel
snapshots. Separately, P4 Stage A completed a naturally free production Runner
capture through END and saved a 56-page WebP ZIP. Independent audit verified ZIP
integrity, member order, dimensions and visual samples; the CLI packager removed
the capture directory, so manifest/progress and slot/hash correlation remain
unverified. This does not verify ticket checkout or post-ticket capture.

Live public metadata and Viewer structure observations are recorded in
[`note/17_championcross.md`](../../../../note/17_championcross.md). Synthetic
Viewer, Batch, and registration tests passed. A read-only live Viewer DOM
entry and structure were observed. P4 Stage A also completed a naturally free
production Runner capture through END and saved a 56-page ZIP. Independent audit
confirmed ZIP integrity, ordered WebP members, dimensions and visual samples;
the CLI packager removed the capture directory, so manifest/progress and
slot/hash correlation remain unverified. This does not verify ticket checkout
or post-ticket capture. The Championcross GUI path uses the existing
registration dialog and Work editor; no site-only GUI controls were added.
