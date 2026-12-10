# Comic DAYS adapter

## Body-first full/half back layout (2026-12-10)

The `body-full-back` profile handles the observed odd-total Viewer whose body
starts at area 0 without a dummy or front link. It requires contiguous body
shells and the exact full-back/half-back/ad/Colophon tail, resource counts and
area/slider agreement. Initial slider 1 captures body 0/1; odd sliders advance
by two, and the final body shares its spread with the full back. The half-back/ad
spread must be observed before the lone Colophon can confirm END. Missing or
skipped content remains bounded and fail-closed. No entry, ticket, source-proof,
format or CLI rule changes. An isolated shared-CDP Runner verified the reported
Scene 45② target through all 17 body pages, END and ZIP.

## Premium Ticket / いつでもチケット

Normal Batch follows Work Ticket with the explicit `premium_ticket` pass;
grant-only `all` also runs Work → replan → Premium. `--grant-only work_ticket`
never uses Premium. `--grant-only premium_ticket` is available explicitly.
Existing Catalog order and acquisition scope determine the targets.

Before selecting Premium targets for a Work, the guarded stock resolver visits
the home, waits three seconds, reads that Work page's account stock and Work
Ticket state, and validates native series membership. It selects at most N
quota targets in existing order without opening them individually. Each next
Work refreshes shared account stock. Zero stops the pass; unknown stops closed;
a charged Work Ticket prevents Premium selection. No daily timer or saved
balance is added. Work Ticket keeps the original candidate path: Catalog
cooldown skips run without waits or stock resolver Pages; eligible targets go
straight to exact entry. Only Premium opts into per-Work stock selection, in
both normal Batch and grant-only (including `all`).

Selected entries use only the exact normal `いつでもチケットで読む（無料）`
button, with target/contract/priority and current positive balance rechecked.
Exactly one debit, unchanged Work Ticket state and the same episode's unlocked
viewer confirm use. A click is never repeated. Grant-only leaves the Item
pending without an Artifact; normal Batch captures/packages on the same Page.
The final ticket completes before pass termination. See `note/08_comicdays.md`
for current tests, live evidence and limits.

Already-readable selected Premium targets do not spend again: normal entry
continues with the existing viewer; grant-only skips only that target. Shared-CDP
verification used four Premium Tickets on 宇宙兄弟 #147–150 and left stock 3;
all four normal crawls reached END and packaged 86 pages in isolated output.

## Viewer and Discovery

The adapter supports canonical `comic-days.com/episode/<id>` pages. Discovery
validates the complete official Atom feed against the site's pagination total,
the complete paginated readable-product listing, and the `free_only=1`
subset. It preserves the latest-first site order and classifies each row from
first-party state: `free`, a positively eligible Work Ticket candidate
(`quota`), an active ticket grant (`quota` plus the native
`rental_end_at`), `paid`, or fail-closed `unknown`. All identities, counts,
orders, and access rows are validated before the first record is yielded.
Current readable-product state identifies a coherent, non-rented free row even
before its addition to the official free feed:
`can_read=true`, `is_free=true`, no ticket rental, no ownership, no
unavailability, and no expiry. Comic DAYS also emits such free
rows with `is_support_ticket=true`, numeric `rental_price=0`, and integer
`rental_term=72`; this metadata is supporting evidence and remains `free`,
never `quota`. An episode in the free Atom may also retain an account's active
ticket grant after becoming publicly free. Discovery classifies it as `free`
and clears the Catalog grant expiry when `can_read`, `is_free`,
`has_rented_via_ticket`, and `is_support_ticket` are true, ticket eligibility,
ownership and unavailability flags are false, the rental price is numeric
zero, the rental term and purchase price are null, and the timezone-aware
expiry is in the future. This overlap requires free Atom membership.
If the free feed retains an episode whose current access flags
are non-free or unreadable, Discovery continues with a safe classification:
`paid` only when both flags are false, all purchase/rental flags are false,
`is_support_ticket=false`, all rental metadata is null, and `buy_price` is a
finite positive number. An explicit non-free ticket state (`is_free=false`,
`is_support_ticket=true`) instead uses the existing native ticket/grant checks:
eligible zero-price 72-hour Work Tickets become `quota`; active ticket rentals
become `quota` with the validated expiry. Other unclassified disagreements become
`unknown`. Paid/unknown classifications are excluded from Batch. Missing/malformed access flags, ownership,
unavailability, malformed coherent-free metadata, and listing identity/count/order
failures still stop the complete observation before yielding. Ticket-less direct
initialization still requires the resulting classification to be `free`.
Full Discovery refreshes external access state for pending and completed Items
while preserving completed status, timestamps, artifacts, and saved files.
For works without a Work Ticket contract, the live GraphQL response may
explicitly contain `series.ticket=null`. The adapter preserves that as a
Ticket-not-present state and accepts it only when the target is in the
authoritative `free_only=1` feed and its readable-product row is a coherent
free row. Missing fields and malformed Ticket values still fail closed. The
target-local quota and post-click consumption path requires a Ticket object;
`null` is never treated as `isCharged=false`.
For normal Batch/direct initialization, a present Ticket object is followed by
the target-local GraphQL and viewer-DOM contract; the adapter does not refresh
the complete work listing again. Only the explicit `ticket: null` branch
validates the bounded full Atom, free-only Atom, and pagination total, then
fetches only the 50-row readable-product page containing the target. Its offset
comes from the target's index in the full latest-first Atom feed; every returned
ID and canonical URL is validated and the page must exactly match the full
feed's corresponding slice, including its length and order. The target must be
in the free feed and have coherent free access state. Missing, contradictory,
truncated, duplicate or shifted observations fail closed without scanning other
pages or retrying. All requests share the existing 10-second initialization
access budget. Discovery and complete-listing observations still fetch and
validate every readable-product page.

On 2026-10-31, item/source `37648` (episode `12207421984303447617`)
reproduced the previous timeout: its Ticket-less work contained 1,767 episodes
and required 36 readable-product pages; the 10-second preflight stopped while
requesting page 19. The target was at latest-first index 3 and positively free.
With the target-page path the same preflight passed in 1.30 seconds using one
readable-product page. Production direct initialization reached `CONTENT` in
1.94 seconds with `resource_consumed=false`. This was a metadata-only check;
operational Batch capture/packaging was not rerun.

## Work-key archive-order inventory

The adapter supplies a complete listing inventory for the shared work-key
archive-order feature and supports site-native bounded `discovery_scope`. It
validates canonical episode boundary URLs against the same complete series
listing, selects the inclusive latest-first slice, and keeps whole-list
positions. The validated identity is `comicdays-series:<id>`; Core maps the
latest-first list to positions `N..1` so oldest content gets the first archive
ordinal. Inventory is exposed only after normal iterator exhaustion and
committed by DiscoveryService only after Catalog finalization. A failed/partial
Full or Incremental run does not publish proof, and adapter reuse clears the
prior in-memory inventory before each run. Successful Full automatically reflects
this key's acquisition flags; `watch scope-sync` is optional maintenance. See
`runbooks/work-key-archive-order/README.md` and `note/08_comicdays.md` for the
shared workflow and isolated-copy commands.

## Watchlist complete-list preview and exclusions

The Work editor supports Comic DAYS through the same fully validated Atom,
free-feed, pagination-total, readable-product and access-classification read as
Discovery. Preview returns all native rows latest-first with whole-list positions,
`comicdays-series:<id>` and a digest, without creating Catalog data or consuming an
access resource. Boundaries and `excluded_external_ids` select the assigned subset;
exclusion-only scopes are supported. Unknown exclusions, exclusions outside the
selected range and invalid/reversed boundaries fail before yielding.

Exclusion preflight binds one complete observation to Page/site/key/Work/URL/scope
for 30 seconds. Discovery consumes it once with no reread. Missing, expired or
mismatched proof blocks an exclusion run instead of silently refreshing it.
Preview and preparation never publish Full inventory; only normal Full iterator
exhaustion does. Partial replacement uses existing `archive_segments` without
moving Source ownership or completion history. Existing ZIPs are untouched.

Read-only shared-Chrome verification for Planetes returned 27 complete rows;
PHASE24/25 were observed as Work Ticket candidates and PHASE26 as paid. The
Magapoke counterpart returned 26 rows. No ticket, purchase, Catalog/Watchlist
write or capture occurred; see `note/08_comicdays.md` for native IDs and evidence.

The shared-CDP direct verification on 2026-10-08 for item `21804` completed
from the initial page through packaging. It used the target-local Ticket/DOM
path instead of the whole-work listing preflight and did not perform a Ticket
purchase operation.

The verified viewer mode is the horizontal RTL canvas viewer. Active pages are
selected from the runtime slider and an explicit body-area layout, rather than
from `now-1/now` alone. The observed 20-page episode has body areas 1..20,
sliders 1, 2, 4, ..., 20, and a terminal tail at 22/23. Volume links,
questionnaire/premium blocks, blank areas, dummy/front-link areas, and the
  colophon are excluded. The front-prefix-tail variant supports these forms:
  `dummy-single` has one dummy area and two exact `front-link-page` areas before
  the body, while `two-front-double` has two exact front-link areas with no
  dummy. Both are followed by full back-link, half back-link, ad, and colophon
  areas. The first form uses slider 1 as the prefix, slider 2 as the first
  single body page, and slider 4 onward for ordinary spreads. The second uses
  slider 1 as the prefix, one validated forward control transition to slider 3,
  and the first body spread consists of the first two consecutive body areas.
  Variant identity comes from the exact two-front prefix, contiguous body-area
  shells, and ordered tail rather than from the first currently mounted canvas.
  Body shells may be canvas-backed, empty during lazy mount, or a
  `page-image js-page-image` placeholder. Unknown `page/js-page` panels, extra
  front links, and paid controls fail closed. Ordinary two-front spreads select
  exactly two consecutive body areas meeting the existing viewport-ratio
  threshold; clipped neighbors are excluded. At the validated tail boundary,
  the final structural body area may be a single content row before the
  full/half back-link pair; this exception does not relax ordinary spread
  validation.
When two full front links are followed by a contiguous, even body run and
then full/half back links, a series-like page, an ad, and a validated
Colophon, the dedicated prefix starts at slider 1. The area count must match
the final slider, with the Colophon at the last area. One validated forward
action reaches slider 3 with the first two ready body canvases. Each later
body spread advances by two slider positions and selects the exact pair at
`now-1, now`. At the tail, the back-link pair and then the series-like/ad
pair must each be visible on their expected spread before the Colophon can
produce END. Both non-body spreads use the normal forward control.
The `dummy-body-full-back` form has an empty dummy at area 0, then a contiguous
body run of either parity, full/half back links, ad and Colophon. The final slider
equals the Colophon index and is one less than the area count. Initialization
waits for body area 1 at slider 1 without advancing. The first turn reaches
slider 2; later turns advance by two. With an even body count, the final body
singleton shares its spread with the full back link. The half-back/ad spread at
`last-2` must settle before the Colophon alone completes at `last`. With an odd
body count, the final two body pages share a spread; the full/half back links at
`last-3` must settle before the ad/Colophon spread at `last-1` completes. Exact
resource counts, clipped visibility, source proof and skipped-spread guards remain
required. Saved Batch diagnostics for items 21985/21986/21987 establish these
structures. Shared-CDP production verification of item 21985 captured all 17 body
pages through END without resource consumption or normal Catalog writes.
See `note/08_comicdays.md`.

In the `single-front-body` form, one full front-link area shares slider 1 with
the first body canvas at area 1. Initialization waits for that canvas at slider
1. Later odd sliders select the two body areas at `now-1` and `now` and require
both to be render-ready. The structure requires contiguous body areas followed
by full and half back links, an ad and the Colophon. Total areas equal
`sliderLast`. With an even `sliderLast`, the full/half back-link spread at
`sliderLast-3` must be confirmed before the ad/Colophon spread at
`sliderLast-1` can end the run (item 22001). With an odd `sliderLast`, the
last body canvas shares `sliderLast-4` with the full back link. The half
back link and ad must be confirmed at `sliderLast-2` before the Colophon alone
can end the run at `sliderLast` (item 21997). The odd layout requires
two-position advances and uses clipping-aware tail visibility.
See `note/08_comicdays.md` for live verification.
The `dummy-front-double` mode handles the separately observed leading-area tail
with one empty dummy, one exact full front-link page, a contiguous body
run, one half back-link, ad and validated Colophon. Slider 1 is the prefix; one
validated forward action reaches slider 2 and requires both first body canvases
to be ready. The body starts at area 2 independently of lazy canvas mounts.
Both even and odd body counts are supported; an odd run ends on a single body
canvas beside the half back-link before the existing Colophon END transition.
Malformed prefixes/body shells/tails do not qualify. Subsequent body selection
and AD/END use the existing leading-area-tail rules; no front-link is clicked.
This corrected item 22405's normalization timeout: read-only shared-Chrome
verification reached all 22 body areas and END without consuming a resource or
writing images/Catalog/ZIP. See `note/08_comicdays.md` for the evidence bounds.
Item 22017 exposed the odd-count variant (15 body pages); shared-CDP verification
initialized in 1.43 seconds and traversed areas 2..16 exactly once through END.
An isolated production Runner/direct crawl also saved all 15 pages and packaged
a CRC-validated 15-entry ZIP without resource consumption or Catalog writes.
The `dummy-two-front-single` mode covers the observed combination of an empty
dummy, two exact full front links, a contiguous body run of at least two areas
(either parity) and the same
half-back/ad/Colophon leading tail. It requires exact area/slider counts and
validated prefix, body shells and half-back structure. One validated forward
action moves from slider 1 to slider 2 and requires the first single body canvas
at structural area 3 to be ready. Later spreads and terminal handling use the
existing leading-tail rules. This fixes item 19316's normalization timeout;
shared-CDP metadata-only verification initialized in 1.15 seconds, observed all
22 body areas (3..24) in order, and reached END. No timeout increase, new
configuration, front-link click or access-resource consumption is involved.
Actual Batch capture/packaging for item 19316 has not been rerun. On 2026-11-20,
item/source 22377 (episode 2551460909617418619) exposed the same layout with
19 body areas (3..21), half-back 22, ad 23 and Colophon/sliderLast 24. The former
even-body restriction prevented prefix recognition and reproduced the 10-second
normalization timeout. Removing only that restriction preserved all structural
and readiness checks. Production direct initialization then completed in 1.12
seconds, traversed all 19 body areas once and reached END with no resource
consumption. See `note/08_comicdays.md` for isolated capture and test results.
  A spread is ready only when every logically expected
body area is visible and has exactly one render-ready canvas; a missing or
hidden second area stays `LOADING`.
The adapter first attempts a strict site-local reconstruction from the exact
blob image drawn into each selected canvas; unsafe or incomplete provenance
falls back to the normal canvas locator capture for the whole spread.
Render readiness is tracked separately from native safety: incomplete or
one-sided spreads remain `LOADING`, while a completed but unsafe canvas may use
the all-spread locator fallback.  Readiness requires the observed 4x4 integer
tile grid to cover both source and destination frame geometry, preserving only
the narrow right edge.  A canvas width/height reset clears the observed draw
generation; a complete redraw is required before it can become ready again.
`clearRect` is treated conservatively as a destructive reset of observed pixel
traces.  A clip operation remains native-unsafe across later base/tile draws
until an actual canvas width/height assignment or
`CanvasRenderingContext2D.reset()` is observed; `clearRect` does not clear the
canvas clipping region.  Source-body
fetch deadlines remain active through `arrayBuffer()` and always clear in a
`finally` path.
If clipping or a fully suppressing composition such as `globalAlpha=0` occurs
during the current base/tile generation, readiness is withheld until reset and
redraw.  A clip applied only after a proved complete composition remains
render-ready for the ordinary whole-spread fallback.
Capture compares the selected identity and generation before source fetch and
again after reconstruction, so a source replacement or canvas mutation fails
closed instead of saving bytes under a stale identity.

A separate `series-like-tail` variant is supported for episodes whose terminal
DOM is `body -> back-link-half -> series-like-page -> ad -> colophon`. The
series-like page must be the exact `test-series-like-page` wrapper with a
`series-like-page js-show-after-load` page containing the two known direct
blocks `series-like-content` and `like-page-app-content`, one image, one
episode-like anchor, and one episode-like button; canvas, iframe, extra
children, unknown panels, and paid controls remain invalid. The body range is derived from the
ordered DOM tail, not from the first currently mounted canvas, so lazy body
unmounting does not erase the variant. This tail is treated as `AD`, and the
following validated ordinary or point-gettable Colophon is treated as `END`
without an additional forward action. Item 22431 exposed this variant in the
initial diagnostic DOM; the capture was previously bounded by normalization
because both the series-like page and recommendation Colophon were outside
the known structural set. The subsequent shared-CDP direct run on 2026-10-07
completed item 22431 from the first body page through `END`, produced the ZIP
and matching status output, and recorded 424 requests with no 403/429/5xx
responses or purchase mutation.

The production native path now attempts a site-local lossless JPEG
coefficient reconstruction first. It accepts only baseline 8-bit sources with
the observed 1x1 sampling and one of two explicit layouts: the existing 4x4
280x400 tile geometry, or the proven 720x1024 grayscale variant with 4x4
176x256 tiles covering 704x1024. Both require a complete bijective block
mapping and preserved untiled right edge; the new layout rejects color sources.
The writer's
quantization/component setup, SOF, sampling, color space, and source APPn/COM
marker payloads are validated after a DCT readback; a single observed leading
duplicate JFIF APP0 generated by the writer may be removed. DHT bytes may be
re-encoded because the decoded coefficients are compared exactly. Progressive,
420/422, misaligned, malformed, post-scan-marker, metadata-changing, stale, or
unsafe sources fail closed to reconstructed PNG parts for the whole spread, and
then to locator capture if PNG reconstruction is unsafe. A spread never mixes
JPEG and PNG parts. The Phase3A evidence remains under
`output/comicdays_phase3a_report/report.json`; live Phase3B reports record the
capture mode and exact manifest/ZIP audit. The bounded 720x1024 proof and
before/after mode counts are summarized in
`docs/research/comicdays_png_fallback_20261006.md`.

At the observed active-grant tail, body slider 17 is followed by slider 19,
which contains exactly one on-screen `js-back-link-page` (two images, no
canvas, wrapped by exactly one `link-page-content`) and one on-screen
`js-page-ad` (two iframes, no canvas, wrapped by exactly one
`ad-nav-area-wrap page-content`), then slider
21's visible `#viewer-colophon` with no body rows; its ten images are under
exactly one `back-matter-content` child. Only that validated,
viewport-intersecting pattern is treated as the generic `AD` transition;
unknown, blank, paid, mixed, or stagnant non-body panels fail closed.  The
adapter records the actual slider before each forward action and requires a
monotonic, bounded transition, so the tail controls are never captured or
clicked.
For `leading-area-tail` only, the same validated layout also accepts exactly
one ad iframe with exactly two `.js-ad-container` slots. Item/source `37739`
failed after saving all 18 body pages on 2026-10-31 at slider 20/21: its failure
snapshot had that exact shape, while the old two-iframe check rejected it.
One advertising endpoint returned HTTP 500 during the run; its causal link to
the missing iframe is unproven. The saved snapshot passes the corrected tail
and Colophon predicates, and artificial-browser traversal reaches `AD` then
`END`. Zero iframes, one iframe without exactly two slots, extra iframes, and
unknown/mixed structures still fail closed. Legacy-tail rules are unchanged.

Page transitions now keep a change-deduplicated, 64-event `transition_trace` in
adapter debug metadata. It records forward/click/wait phases, elapsed times,
slider positions, body completeness/readiness and hook errors, expected/visible
areas, hashed render signatures, stability counts, and tail/Colophon checks
with iframe/slot counts. Completion, timeout and outer cancellation are recorded.
The trace is reset in `configure_run()` and performs no additional browser or
network operations. It contains no source URLs, image bytes or draw histories.
Failure output is in the candidate's `diagnostics/metadata.json` under
`adapter_debug.transition_trace`; successful captures also include the bounded
trace in manifest page metadata. No CLI/configuration change is needed.

The terminal Colophon has two explicit resource variants. A simple ordinary
Colophon has ten images and a simple `point-gettable-episode` Colophon has
exactly eleven images. The live recommendation form has the known
`viewer-colophon-info-wrapper` plus `days-viewer-colophon-recommend` blocks;
ordinary recommendation thumbnails are allowed to vary in count, while a
point-gettable recommendation form requires one
`reading-completion-point-img` plus ten recommendation thumbnails. All forms
keep the same `#viewer-colophon` / `back-matter` / `back-matter-content`
structure and reject canvas, iframe, unknown children, or unmarked image
surfaces. The observed item `22362` uses the
`leading-area-tail` sequence `body -> back-link-half -> ad ->
point-gettable Colophon`; it is accepted only with those exact markers and
area order. An arbitrary image count or an unmarked eleven-image Colophon
remains unknown and fails closed. Once either validated Colophon is visible,
the adapter ends without pressing the forward control again.
The free 32-page episode has the same indexed back-link/ad wrappers at areas
33/34 and a visible colophon at area 35 while the slider reports 35/36. This
is a normal terminal observation rather than an advertisement skip. The
adapter ends at that colophon and does not press the control again, because a
read-only live check showed that the next press can leave the canonical viewer
scope.
The observed leading-area tail variant uses `last-2`/`last-1` for the
back-link/ad areas and `last` for the colophon. Both this variant and the
legacy `last-3`/`last-2`/`last-1` variant require the exact marker classes,
scope, indices, and stable on-screen geometry; unknown non-body layouts remain
fail-closed.
The front-prefix-tail variant requires consecutive body, full back-link, half
back-link, ad, and colophon areas. The full back-link must expose one link
slot/image and the half back-link two; malformed counts, unknown on-screen
areas, and paid or mixed panels remain fail-closed. In the `two-front-double`
form, body canvases may already be unmounted when the tail is visible; tail
classification therefore keeps the validated two-front structural prefix and
uses the ordered tail regions rather than requiring a body canvas at that
moment. Long-body selection also keeps that structural prefix after lazy
unmounts: item `21750` has body areas 2..42, selects 16/17 at slider 17 and
40/41 at slider 41, then retains area 42 as the final content row at slider
43 while the back-link pair enters view. Slider 45 is the validated
full-back/half-back/ad/colophon `AD` state and slider 47 is the validated
colophon `END` state.

The shared-CDP direct verification for item `21654` on 2026-10-06 completed
from slider 1 through colophon. It advanced once to slider 3, retained the
first spread, captured the next spread, and produced a titleless long-title
archive with a matching status stem and a present Catalog Artifact. The run
performed no ticket purchase, paid operation, or front-link anchor click.

The shared-CDP direct verification for item `21750` on 2026-10-06 completed
the long-body viewer through packaging. It saved 41 body pages, crossed the
slider 17 lazy-mount state and the slider 43 final-body boundary, validated
the 45/47 tail transitions, and produced
`005-第５話-業務用餅六志麻あさｋｉｓｕｉ.zip` with a matching status JSON
stem under the existing title directory. The Catalog Artifact locator was
present. The run recorded 470 requests with no 403/429/5xx responses and no
ticket purchase, paid operation, or front-link anchor click.

The shared-CDP direct verification for item `22358` on 2026-10-07 completed
the normal free path after the Work Ticket GraphQL response explicitly
returned `series.ticket=null`. The target was present in the authoritative
`free_only=1` feed and its coherent free row allowed direct capture without
any DOM fallback or access-control operation. It saved two pages, reached the
normal terminal state, produced a ZIP and matching `crawl-status` stem, and
stored a present Catalog Artifact. The run recorded 308 requests with no
403/429/5xx responses or retries; no Ticket, purchase, or paid operation was
performed.

The shared-CDP direct verification for item `22362` on 2026-10-07 completed
the `leading-area-tail` episode that previously stopped at the final page.
The run retained 38 body pages, recognized the slider 40/41
`back-link-half -> ad -> point-gettable Colophon` tail, and reached `END`
without pressing forward after the Colophon. It produced a ZIP and matching
`crawl-status` stem under the existing title directory; the Catalog Artifact
locator was `present`. The run recorded 419 requests with no 403/429/5xx
responses or retries, and no `Viewer_PurchaseViaTicket` or other paid
operation.

The site-local capture hook caps each source body at 2,000,000 bytes (decimal),
retains at most 256 image references, and keeps separate rolling draw and
mutation traces of 6,000 records each. Image references are not evicted: once
the reference cap is exhausted, a new image is recorded as an unsupported
mutation. A source-body fetch failure, oversized/invalid payload, or unsafe
native provenance uses the normal whole-spread locator fallback only when the
selected spread is positively render-ready. Missing or incomplete render
readiness remains `LOADING` and reaches the bounded timeout instead of
capturing a blank or partial spread. Behavior for unusually long runs that
exhaust these caps is not verified across other works.
The latest unsafe mutation sequence is retained separately in a WeakMap keyed
by the canvas object, so rolling trace eviction cannot revive native capture;
an actual reset clears that marker and a complete later base/tile generation
can recover native capture.

Initialization positively identifies the horizontal viewer and requires a
numeric slider within its advertised range.  A shared-profile reopen at the
colophon may have no active body canvas; the adapter rewinds with the validated
backward control first, then waits for the first fully ready spread.  Missing,
invalid, or non-progressing slider/control state fails within the adapter's
bounded initialization timeout.  The timeout is one monotonic budget covering
viewer observation, rewind control inspection/clicks, transition waits, and the
  final readiness check; initialization cannot return while the slider is later
  than position 1 for ordinary layouts or before the first body slider for the
  front-prefix-tail layout. In the `dummy-single` form initialization reaches
  slider 2; in the `two-front-double` form it reaches slider 3 and requires the
  two-area first spread. Both forms use the validated forward control exactly
  once and never click a front-link anchor. In `single-front-body`, the first
  canvas is already on slider 1, so no forward action is needed during initialization.
  In `dummy-front-full-back`, the dummy and one front link fill slider 1.
  Initialization advances once and requires the rendered body pair at slider 2.
  The last body canvas shares slider `last-4` with the full back link. The half
  back link and ad form the next spread at `last-2`. The Colophon at `last`
  confirms `END` after that spread.

Discovery, Policy, and the exact ticket entry paths are implemented and
synthetic-browser verified. The current policy uses `work_ticket` with work
scope, `quota_limit=1`, non-deferred quota execution, a 23-hour resource
cooldown, and observed-consumption commits. Generic observed-consumption
commit uses the policy's conservative 71-hour value; a later fresh Discovery
refreshes the source with the exact native `rental_end_at` when available.
Batch Planner selects one Work Ticket Catalog candidate per work. Batch opens that target
once, validates target-local identity/contract/control state, clicks exactly
once, confirms consumption from target-local unlock plus the work ticket debit,
and continues on the same Page for normal quota crawling. Grant-only leaves
the Item pending and creates no Artifact. The stock resolver passes Work Ticket
candidates through locally, retaining the existing target entry contract.
For live verification, the supplied episode URL seeds full
Discovery for its native work; the natural Planner candidate may be another
episode in that work, while Catalog classifications and ordering remain
authoritative. Entry accepts only the unique visible
enabled series-ticket control with the exact observed Japanese label and
matching episode identity inside the target locked
`section.private-viewer.js-viewer[data-json-url]` JSON scope and its unique
`.read-button-container`; the unlocked capture viewer uses the separate
`section.viewer.js-viewer` scope. The sibling
`[data-aggregate-id][data-type="episode"]` surface binds the native work
identity. `Work.work_key` remains a site-neutral stable Catalog identity, so
quota and grant-only runs accept arbitrary stable keys such as `uchu-kyodai`.
The adapter does not derive or compare native series identity from that key.
Before a Work Ticket click it validates the Catalog `Source.external_id`,
canonical episode URL, live episode/series binding, private viewer, ticket
control, and viewer JSON as one target-local site-native identity. A
candidate-local mismatch uses `comicdays_discovery_refresh_required` with
`stop_resource_pass=False` and performs no click or consumption accounting.
Only a changed or unknown Work Ticket contract (for example, a non-72-hour
rental) stops the resource pass. Work Ticket cooldown remains work-scoped
(`work_id × site × resource`) and is based only on confirmed native
consumption.

Paid and Premium controls are never Work Ticket fallback paths; the live Work5 guard
observed the purchase control separately with a 90pt price. Consumption is latched
once after positive native rental and work-ticket debit/recharge evidence. A
transiently hidden exact Work Ticket control is re-observed for a bounded,
read-only window after the GraphQL ticket query. This is allowed only for one
matching locked viewer, one enabled series-ticket button with the expected
rental id and button behavior, no identity conflict, and no more than one
purchase surface; the hidden control is never clicked. Once visible, the
existing exact-control check still runs. A persistent hidden or duplicate
control, malformed identity, or paid/ambiguous structure remains `unknown` and
fails closed; only a purchase-only target can be classified as positive
`paid`.

The isolated 2026-10-04 grant-only Test A used seed
`12207421984217275863` and the native work's natural quota candidate
`12207421983943213206`. It recorded one candidate navigation, one exact Work
Ticket click, positive native debit/unlocked evidence, zero paid operations,
and zero resolver calls. The Item stayed pending with no Artifact. The outer
CLI then returned `AccessConsumptionUnconfirmedError` after the positive latch;
no click or same-work retry followed. The Catalog retained the resource
timestamp; the policy's calculated 71-hour fallback is
`2026-10-07T16:35:36.501568+09:00`, while the pre-refresh source snapshot was
not captured. A complete Discovery refreshed the source with native expiry.
Adapter instrumentation saw three small ticket GraphQL
checks and zero adapter whole-work listing calls; 31 Atom/readable-product
requests came from the page's own JavaScript and are tracked separately.
The bounded post-run diagnostic found the native normal viewer and correct
identity but capture-hook state `expected_body_area_not_visible_or_extra`
(expected area 2, no visible body areas). The 2026-10-06 fix accepts the
observed initial double-page spread when slider position 1 has exactly two
consecutive visible body areas beginning at the first body area; unexpected or
non-contiguous visibility remains fail-closed. Grant-only consumption
confirmation remains target-local and does not treat capture readiness as debit
evidence.
The 2026-10-06 shared-CDP direct Batch crawl of episode
`12207421983796398402` used the front-prefix path, saved 43 native pages,
reached `END`, and completed Item/source 21652. Because the normalized work
title is at least 50 characters, the resulting titleless ZIP and matching
`crawl-status` JSON were persisted under the existing
`genre/title` directory with a 193-character absolute archive path; the
Catalog Artifact was present. It began at slider 2 / area 3 and ended after
body area 44,45. No ticket purchase or front-link anchor click occurred.

## Output naming

Comic DAYS uses the shared packaging rule. When the normalized and sanitized
work title is shorter than 50 characters, the title is included in the ZIP and
matching `crawl-status` stem. At 50 characters or longer, the title is omitted
from both stems but remains in `output/Books/<genre>/<title>/`.

Common post-click confirmation checks the same episode's matching canonical
episode/work/JSON identity, exactly one visible normal viewer, no private
viewer, and no remaining target Work Ticket control; `chargedAt` must be newer
than the pre-click value and current observation time. It does not require
body/capture readiness for grant-only. Normal quota continues on the same Page
through the existing initialize, normalization, and capture guards. A
subsequent viewer failure preserves the first observed consumption.
Candidate-local Catalog/live disagreement skips only that candidate with
`comicdays_discovery_refresh_required`; no alternate candidate or paid control
is attempted for it. A changed/unknown Work Ticket contract remains a
pass-wide stop. A positive work-ticket `isCharged=false` is reported
separately as `work_ticket_cooldown`. Discovery and Policy never click or
consume an access control.

The historical A/2R/3P raw directories under `output/tmp` are currently
unavailable; their original Catalogs and raw evidence cannot be revalidated.
The reviewer verified the A evidence before disappearance; the cause and any
recovery location are unknown, and no raw evidence was reconstructed. Future
B/C live evidence uses an explicit protected task directory outside
`output/tmp`.

The protected 2026-10-04 normal quota Test B used
`output/comicdays_one_navigation_liveB_20261004_protected_1859/` and natural
Planner source165 (`10834108156719217950`) in work
`comicdays:series:10834108156713445245`. The real Planner/Executor/Runner/
Adapter path used one crawler candidate navigation, one site-owned
`Viewer_PurchaseViaTicket` mutation with positive debit/unlock evidence, zero
paid/premium operations, and no resolver or post-grant replan. The same Page
continued through normal capture to `END`, packaging a 28-page native JPEG ZIP
and completing the Item with a present Artifact. Adapter target GraphQL checks
 were 3 and adapter whole-work listing calls were 0. Raw AccessEvent
 classification recorded 31 page-JavaScript listing requests (Atom 28,
 `readable_product_pagination_information` 2, and
 `pagination_readable_products` 1); the harness's limited marker pattern
 counted 30. Page.goto and Locator.click were not directly instrumented: the
 one crawler target open is inferred from target-document ordering, and the one
 exact ticket click is inferred from the single `Viewer_PurchaseViaTicket`
 mutation plus positive debit/unlock evidence because reload removed selector
 metadata from the DOM listener. Full audit:
`normal_batch_report.json` in the protected task directory. Ledger A=1, B=1,
C=0 tickets at the B snapshot; the corrected grant-only Test C below brings
the current task ledger to A=1/B=1/C=1.

The corrected isolated 2026-10-04 grant-only Test C used seed
`12207421983645809730`; full Discovery selected source39, episode
`2550912965783608326`, in work `comicdays:series:14079602755643699323`.
The production CLI exited successfully after one positive debit/unlock, left
 the Item pending, created no Artifact or images, and persisted the work resource
 state. The `consumed_at + 71h` value was calculated from policy; a separate
 pre-refresh source/SQLite snapshot of that value was not persisted. A second production
grant-only run selected another same-work quota candidate but stopped at the
Catalog-only `work_ticket_cooldown` gate with zero page, goto, click, or request
activity. A subsequent isolated full Discovery observed 63/63 and refreshed the
native expiry to `2026-10-07T19:22:14+09:00`.

 Durable page AccessEvents recorded three site-JavaScript
 `Viewer_SeriesTicketQuery` requests; the adapter-specific GraphQL call count is
 unknown because its wrapper output was not persisted. The quota path has zero
 whole-work adapter calls by code-path verification, rather than a persisted
 runtime counter. The C harness installed direct `Page.goto` and `Locator.click` wrappers, but a
harness-only nested-async error while writing post-Discovery output lost those
in-memory callback records. Durable production AccessEvents recover one
crawler target open, one same-target site transition, one
`Viewer_PurchaseViaTicket` mutation, and zero paid mutations; the report marks
these recovered counts separately from direct wrapper callbacks. Full audit:
`output/comicdays_grant_only_liveC_20261004_protected_1920/grant_only_report.json`.

The dated live evidence below predates the current non-deferred, one-candidate
design; references to a Comic DAYS resolver or replan describe historical runs.
A fresh
temporary-Catalog production CLI direct run for an already-active grant
completed the 17-page crawl, reached `END`, packaged a 17-entry ZIP, and left
the Item completed with a present Artifact and no quota-resource consumption.
The bounded 2026-10-03 reserved-ticket production Batch attempt completed the
work1 32-page free Phase A, then consumed exactly one Work Ticket for work4
source 168. Its grant and work-scoped resource state were persisted, but the
same run stopped during the first post-grant viewer readiness check before
Phase C. A production-hook cold-navigation probe later observed the unlocked
viewer become render-ready at about 2 seconds; no retry or additional ticket
was used. Fresh Discovery updated the Catalog to the exact native 72-hour
expiry. That historical third-ticket run stopped before Phase C; the later
authorized fourth-ticket Work5 run verified the complete same-normal-CLI
grant-only → replan → direct crawl → packaging flow.
The later non-consuming Phase5C recovery ran source168 directly from the same
isolated Catalog, completed its 38-native-PNG crawl and ZIP, and preserved the
unchanged Work Ticket resource timestamp. Fresh Discovery afterward preserved
the completed Item, Artifact, and native expiry while advancing
`access_checked_at`. A new Work5 Discovery produced 77 validated records
(1 paid, 4 free, 72 quota); its real resolver preflight selected source75 and
verified native term 72, `isCharged=true`, canonical identity, one exact
enabled ticket control, and a distinct paid control. No ticket was used in
this preflight.
The separate non-consuming work1/work4 preflight used the real
`BatchPlanner`: one direct source and 159 deferred candidates. It skipped
work1 because its Work Ticket was on cooldown and selected work4 source 168
(`13933686331677356244`) as the first live candidate; the native 72-hour term,
ready resource, exact locked control, and distinct paid control were verified
read-only. The later bounded Batch attempt used exactly one ticket for this
candidate; paid operations remained at zero. Across the four-ticket ledger,
paid operations remained at zero. The Work4 active-grant recovery produced 38
native PNGs at 1125x1600; the Work5 ticket crawl produced 20 native PNGs at
1121x1600. The historical cold-viewer value 42 was a total page-area count,
not a body PNG count. Generic 4x4 native geometry and known tail handling
remain unchanged. A dedicated CDP operation logger was not installed for the
fourth probe; exact guard, native pre/post state, resource timestamp, SQL
phase transition, and fresh Discovery state are retained as evidence.
Ownership, unavailable, point, premium, paid, login, and non-72-hour new-ticket
states fail closed or remain unsupported. Whole-work Discovery aborts on an
unsupported or contradictory access row; only observed native tail patterns
are skippable, and existing long-run capture caps remain bounded.

The quota entry stage keeps one shared 10-second monotonic page-change budget
across pre-observation, control/click, native grant confirmation, and viewer
readiness; a separate 3-second read-only recovery window is used only after a
possibly dispatched click. Ordinary quota initialization also needs metadata
and viewer normalization, so the Runner-facing site-local budget is 35 seconds
including those stages and headroom, without changing the page-change default.

## Isolated operation

Use an explicit experiment Catalog and an isolated watchlist when running the
real-site path. Discovery reads the watchlist target; Batch runs from the
already populated Catalog and therefore does not take a watchlist argument.

```powershell
.\.venv\Scripts\python.exe -m screenshot_crawler.cli watch add `
  --watchlist output\comicdays-watchlist.yaml `
  --key comicdays-target `
  --work-key comicdays:series:2550689798737278979 `
  --site comicdays `
  --url "https://comic-days.com/episode/2550689798754939004" `
  --label "かみあそび！～カードゲーマー少女の日常～"

.\.venv\Scripts\python.exe -m screenshot_crawler.cli discover `
  --site comicdays --mode full `
  --watchlist output\comicdays-watchlist.yaml `
  --catalog catalog_comicdays.sqlite

.\.venv\Scripts\python.exe -m screenshot_crawler.cli batch run `
  --site comicdays --limit 1 `
  --catalog catalog_comicdays.sqlite `
  --output-root output\comicdays-batch `
  --library-dir output\comicdays-library
```

The representative direct run uses the adapter's bounded viewer
normalization/rewind guard. Grant-only Work Ticket runs use the generic Batch
entry-only lifecycle; the Item remains pending until the subsequent replan
selects its active grant for direct crawl. The controlled live evidence used
four Work Tickets total and zero paid operations, confirmed a 72-hour episode
grant and separate 23-hour work-ticket cooldown, and verified the complete
Work5 grant-only → replan → direct crawl → packaging cycle.
