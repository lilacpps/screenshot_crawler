# Championcross

**Current implementation snapshot — Discovery, Viewer, direct Batch for free and already-rented episodes, and registration/preview.**
Discovery code is in `discovery.py`, direct access proof is in `access.py`,
and the rental badge and countdown parser are in `rental.py`.
Viewer capture is in `adapter.py` and `native_capture.py`, and URL registration is in
`discovery.py`, all under
`src/screenshot_crawler/site_adapters/championcross/`. Batch policy is in
`site_policies/championcross.py`; CLI registries, `crawler.yaml` defaults,
existing GUI URL registration, and complete-list preview are connected.
PROGRESS gates and the runbook are tracked at
`runbooks/championcross-free/PROGRESS.md`.

## Ticket extension plan — PLANNED / NOT YET IMPLEMENTED

Work/Premium Ticket対応の採用済み実装計画は
[championcross-tickets runbook](../runbooks/championcross-tickets/README.md) と
[PROGRESS](../runbooks/championcross-tickets/PROGRESS.md) で管理する。
Hanayume/Younganimalと同一方式を前提に、DB話URL直行、Work→Premium、optional
gacha、同一Page取得とgrant-onlyを段階実装する計画。現行の自動チケット利用・
grant-onlyは未対応のままで、この文書作成では実操作・production変更は行っていない。
実装がlandした段階で以下の現行snapshotとsite README・上位仕様を同期する。

## Current Discovery behavior

- Accepts only the canonical Work target
  `https://championcross.jp/series/<13 lowercase hex>`. Registration
  normalization supports an optional trailing slash and returns the canonical
  Work URL. Episode URLs are `/episodes/<13 lowercase hex>` and source identity
  is `<work-id>:<episode-id>`.
- Opens the Work route and then every declared numeric range as a separate
  exact main-document `GET`. The route must return HTTP 200 and have one exact
  matching canonical link. A redirect, unexpected main-frame navigation, or
  non-GET request to `championcross.jp` stops Discovery, except the exact
  observed `POST https://championcross.jp/api/missions` telemetry request,
  which is always aborted without failing the listing. Other POSTs are aborted
  and fatal. Shared `AccessGuard` stops on 403, 429, Cloudflare challenge
  markers, and visible CAPTCHA UI.
- Requires one `最新話から` link to the exact `/series/<work-id>/new` route,
  validates one optional no-href `...` overflow marker, and requires a complete
  contiguous numeric map starting at position 1. The live sample
  used 30 positions per nonfinal range, so the current contract requires 30
  and allows a shorter final range. Total count and number of ranges are
  derived from the listing, not fixed to the sampled Work.
- On each range document, the exact canonical URL, Work title, range map, and
  public row snapshot are read twice with a bounded settle interval. The two
  snapshots must match. Each range must contain its declared row count and
  unique canonical episode URLs. Rows receive explicit global display
  positions in oldest-first order, and records are yielded newest-first only
  after the complete listing and final guard checkpoint pass.
- The public owner is the unique `.series-eplist` without `.mode-user`, with
  one direct `.series-eplist-default.mode-last` child containing direct
  `.series-eplist-item[data-e2e="eli"]` rows. In anonymous mode it must be
  visible and positive-size. In the observed authenticated mode it is hidden;
  its ordered canonical links and titles must match the visible
  `.mode-user.mode-has-eps` mirror. The matching mirror row also provides
  corroboration for member-only campaign badges.
  An empty `.mode-no-user` mirror is accepted only at zero height. Transient
  `mode-loading` waits for a settled recognized state; populated loading
  mirrors fail closed. Each public row must have one exact `eliLnk` link, one exact
  `eliTitle` title, and one access wrapper.
- Complete-list preview and exclusion-only discovery use
  `record_listing_preview`, `PreparedListingReplay`, and
  `take_exclusion_replay`. Preview remains read-only. Catalog writes are left
  to `DiscoveryService`.

## Access modes

The public row classification is intentionally narrow:

- `free`: one `SPAN[data-e2e="eliFreeBadge"].mode-free` with exact text `無料`
  or `今なら無料`. The member-only `eliMemFreeBadge` with `今なら無料`
  also qualifies when the settled authenticated listing has the exact matching
  access row. The entire unique access wrapper text must equal the badge label,
  with no quota, paid, out-of-wrapper, or competing label marker.
- `quota`: exactly one each of the `eliWfIcon` and `eliIfIcon` SVG markers,
  both carrying the exact `series-eplist-item-access-icon` class, and empty
  access wrapper text, with no free, paid, or unfamiliar marker. A single icon
  is `unknown`. This public classification may carry a rental grant when
  the matched authenticated row confirms one.
- `paid`: one settled paid wrapper with one exact positive numeric
  `SPAN[data-e2e="eliPrice"]` and one nested
  `IMG[data-e2e="eliCoinIcon"][alt="コイン"]`, where normalized wrapper text
  equals the price. Ambiguous duplicate/overlay paid roots are `unknown`.
- Everything else is `unknown`, including an unconfirmed member-only campaign,
  blank access wrappers, mismatched labels, and unfamiliar markers.

All listed rows have `available=True` to record listing presence. Full and
Incremental Discovery refresh existing in-scope Catalog sources. A matched
visible authenticated quota row with `mode-read` and one exact `eliRentStat`
badge shows `レンタル中`, `閲覧期限`, and a finite positive countdown.
Discovery keeps `quota` and stores the scan start plus the countdown minus
one hour in `access_granted_until`. Durations of at most one hour supply no
Batch grant. Known free, paid, and quota observations replace or clear the
stored bound. Campaign `free_until` remains unset.

## Viewer and capture

- `ChampioncrossAdapter.resolve_initial_navigation_url` accepts an exact
  canonical episode URL. It blocks redirects, all unplanned main-frame
  navigations, and Championcross non-GET requests. The observed non-navigation
  `POST /api/missions` and the current episode's same-origin main-frame fetch
  `POST /api/episodes/<id>/read` and `/api/episodes/<id>/readCompleted` are
  aborted before dispatch without raising a fatal flag. Other writes fail
  closed.
- Reader initialization waits for a bounded stable same-document proof:
  canonical episode URL, `header#xHeader[data-series-hash]`, unique
  `a.ep-h-main-h-series` work URL, Viewer `data-series-id`, and the current
  public `mode-current` row all identify the same Work/Episode. The row may be
  in either observed preview branch. Free entries use the exact free badges.
  A member-only campaign also requires the matching authenticated badge.
  A rental with a current row requires the exact public quota icons and a
  positive `eliRentStat` countdown on the matching authenticated row.
- Batch sends the exact Catalog episode URL to the Runner for its only
  main-document navigation in each attempt. In the observed two-branch preview
  that omits the exact episode, the canonical episode, marked header title,
  Work header and Viewer Work ID, and current ungated Viewer mode prove its
  direct entry. When a saved rental is absent from both previews, Batch
  also requires a settled authenticated listing and the future Catalog bound.
  Batch does not navigate to the Work or enumerate ranges.
  Explicit URL, Work, or current-row identity mismatches fail before capture.
  An exact charge screen with a visible scoped action raises
  `championcross_direct_entry_requires_login_or_resource` and leaves the
  candidate pending. An unproven identity or ambiguous gate is an unknown
  state. The Batch follow-up check needs the current identity, the gate check,
  and a visible body canvas before treating an unknown state as local.
- Manual crawl opens a separate tab for an omitted-preview campaign or rental
  episode and validates canonical Work ranges until the first exact episode
  match. It retains 3-second range pacing, a 100-range maximum, and a 6-minute
  lookup timeout. That tab closes before capture. The verified campaign or
  rental row must match the Viewer header episode title. Member-only access
  and rental access also require the settled authenticated Viewer branch.
- The same-document entry must have exactly one `.ep-main-content.mode-viewer`
  and no visible `.ep-charge-act-btn` or visible sign-in/register control in a
  dialog. The adapter rechecks the bound episode and these gates directly
  before each canvas capture and when accepting END. A newly visible access
  gate stops the attempt.
- The observed horizontal RTL desktop spread has root modes
  `mode-h mode-dir-rtl mode-nav-dir-rtl mode-spread mode-pc`; the narrow
  observed layout is `mode-single mode-sp mode-h mode-dir-rtl
  mode-nav-dir-rtl`. The adapter accepts only these two horizontal RTL
  presentation families. Exact public UI flags observed on the same Viewer,
  including `mode-has-pr`, `mode-has-comic-info`, `mode-has-prev-ep`,
  `mode-ci-page`, `mode-pr-page`, and `mode-lastad-page`, do not change the
  layout signature; unknown or opposite-direction modes remain
  rejected. It derives
  page count from direct `.-cv-pages > .-cv-page` children and validates the
  public seek control: `min=1`, spread `step=2` and
  `max=2*((N-1)//2)+1`, single `step=1` and `max=N`. The current counter must be
  `max - seek_value + 1`. Active physical indices are derived from the same
  formula. In a spread the first active slot is on the right; capture order is
  ascending slot index (right page, then left page). The visible wrapper group
  must match the computed group and meet the witnessed horizontal overlap.
- A body role is inferred only from its position among known markers: at the
  start or after the top PR lead-in, before the comic-info/advertisement/tail
  sequence. The desktop spread with `mode-has-top-emptypage` requires an
  exact top PR slot at physical index 0 and a canvas-free `mode-empty` slot
  at index 1. The flag and role map are bound to the layout signature. The
  first spread is skipped by one normal public seek step, and body tracking
  starts at index 2. A blank elsewhere, a flag/slot mismatch, or a canvas in
  the lead-in causes an unknown state.
  Inactive body wrappers may have no mode classes or canvas yet; this static
  role map is frozen while dynamic loading classes and canvas presence are
  allowed to change. A current body slot is capturable only with
  `mode-loaded mode-rendered` and exactly one positive-size canvas. The adapter
  rewinds using the public seek value, captures only the next contiguous body
  slot(s), advances by the observed step, then seeks to the minimum only after
  all body slots are captured. END requires the same Work/Episode, fresh access
  proof, `mode-last-page`, minimum seek, and exact last active slot group.
- The native observer arms at most two expected body slots after the
  verified direct access. It snapshots a bounded full-page 2D Canvas
  source during a matching draw and releases the group at capture or rearm.
  Every slot must have an opaque sRGB source snapshot. Replaying each draw
  with the recorded destination dimensions and smoothing must reproduce the
  current rendered Canvas pixels exactly. Prepainted pages without a
  qualifying draw, different composition and ambiguous groups use the
  rendered fallback.
- Verified source pixels keep their source dimensions. Python encodes the
  group as lossless VP8L with WebP `method=4` and compares decoded RGBA byte for
  byte. Output provenance is `source_canvas_lossless_vp8l`, or `source_canvas_png` when verified
  source PNGs are kept. Original response-byte provenance remains unverified.
- Rendered fallback reads the active origin-clean Canvas as PNG. Capture
  checks the same DOM nodes, seek, counter, and dimensions before and after
  readback. Tainted/unreadable rendered canvases, duplicate canvases, changed
  state, gaps, or out-of-order slots stop with `UnknownPageStateError`.
  Rendered fallback is marked `rendered_canvas_png` in the manifest.
- Any unexpected episode/work drift raises an error from context/state checks;
  the adapter does not return `NEXT_CONTENT` to let Runner package an earlier
  episode as successful. It never visits another episode to validate the
  current one and performs no login, charge, ticket, coin, purchase, rental, or
  grant action.

## Direct Batch policy

`ChampioncrossSitePolicy` orders candidates by Catalog order. Available
`free` sources and `quota` sources with a future aware
`access_granted_until` use `direct` without a new quota use. Quota without a
valid grant remains pending. The policy exposes no resource passes or
Grant-only path. Unavailable sources are excluded before mode evaluation.
After renting on the site, run Discovery in the same signed-in profile
before planning Batch for the Work. Manual URL crawl supports `auto` and
`direct` for an already accessible episode.

The CLI manual Viewer, Batch Viewer, Discovery, and Batch policy registries
include Championcross. Runtime defaults are 10,000 ms between Discovery
targets, 1,500 ms between Viewer turns, and 5,000 ms between Batch candidates;
HTTP 403/429, challenge, and CAPTCHA stops are enabled. Within each Work,
Discovery waits 3,000 ms before every numeric range navigation, including the
first range after the canonical Work page. This site-local interval matches
Younganimal's in-listing gap; the target delay matches Hanayume's setting. No
shared Batch or Core behavior was changed. The adapter supplies `genre="漫画"` as an output
metadata fallback for the manga library folder; existing explicit
Catalog/request metadata precedence remains in the packager.

## URL registration and GUI preview

- A canonical Championcross Work URL resolves purely to itself and carries the
  URL-derived identity `championcross-series:<work-id>`. With the GUI's title
  lookup enabled, `UrlResolver.observe` reads only the exact canonical Work
  document through `registration_document`. A unique `og:title` must match a
  unique `h1.series-h-title` after excluding `.g-hidden` text. The label is
  prefilled for user confirmation. Unavailable or ambiguous title evidence
  allows manual entry. A redirect or conflicting canonical URL blocks the
  candidate.
- Strict episode URLs are blocked conversion candidates until the existing
  GUI's explicit metadata action invokes `UrlResolver.observe_conversion`.
- Conversion uses `registration_document` for one exact canonical episode
  document request. Scripts and all other requests remain blocked. The static
  document must have its exact canonical episode URL, one `header#xHeader`
  with a valid `data-series-hash`, one canonical Work link whose full href is
  exactly the corresponding Work URL, and nonempty link text. Header identity
  and Work-link identity must agree. That verified Work-link text is the
  manually confirmable title. Missing, duplicate, redirected, or mismatched
  evidence stays blocked. The conversion proof binds the input episode to the
  canonical Work URL and is not saved to Watchlist.
- `registration/draft.PREVIEW_SITES` includes Championcross. The existing Work
  editor can request full listing previews and use current range/exclusion
  selection. Watchlist save remains an explicit, separate operation; it does
  not run Discovery or Batch. GUI is data-driven; no Championcross-only widget
  was added.

## Live evidence and limits

On 2026-12-06, Incremental Discovery of `きみは四葉のクローバー` in the shared
signed-in Crawler Chrome refreshed all 106 existing episodes. The matching
authenticated rows for episodes 101 and 102 showed `14日+23時間` and
`2日+23時間` respectively. Catalog saved both as quota with future grant
bounds, and Batch plan selected both as `direct`, with zero quota uses in
the plan. The production route guard and access check opened both episode
URLs and revalidated their access. Episode 101 was absent from both previews
and used its saved grant. Episode 102 had the matching authenticated rental
row. No live panels were saved.

A live GUI check through the shared Crawler Chrome prefilled the official Work
title for `e1aa05ff39ede`, without the hidden site-name prefix. The draft still
required confirmation, and the isolated Watchlist and Catalog were unchanged
by URL analysis.

Read-only public-page probes used an anonymous BrowserContext connected to the
existing Crawler Chrome through CDP. No image data, screenshot, account
history, or protected source was read or saved.

- The supplied Work `e1aa05ff39ede` had range controls `1-30`, `31-60`,
  `61-90`, `91-120`, `121-150`, `151-180`, and `181-190`. Those seven ranges
  returned 30, 30, 30, 30, 30, 30, and 10 public rows, covering 190 unique
  episode IDs and contiguous positions. The implementation derives these
  values from the observed controls.
- Public links used `/episodes/<13 lowercase hex>`. On range routes, the
  selected numeric control rewrote to the canonical Work URL and carried
  `mode-current`; the adapter accepts that alias only for the current range.
- A single `...` range control had no `href` attribute and no route; numeric
  links for every page remained present in the DOM. Only that exact no-href
  placeholder is ignored.
- Exact public free evidence includes `eliFreeBadge` with `無料` and
  `今なら無料`. On 2026-12-02, episode `56ac2733cfc53` had the latter
  badge and its Work range naturally reported `accessType=trial` and
  `hasAccess=true`. Its Viewer opened in both the shared signed-in profile and
  a temporary anonymous context. Both previews omitted the episode. The
  listing lookup and Viewer recheck succeeded using read-only Chrome transport
  in the probe. The sandbox blocked Playwright's separate HTTP client, so
  the production no-redirect transport was exercised with synthetic fixtures.
- Episode `abeb8c7ce6e85` showed the member-only `eliMemFreeBadge` with
  `今なら無料` and natural `accessType=memberOnlyFree` with
  `hasAccess=true` in the signed-in profile. The current row was in the
  other observed preview branch. Listing classification was `free` when
  signed in and `unknown` when anonymous. Viewer proof succeeded signed in.
  The anonymous page showed charge controls and no Viewer access proof.
  These checks used no tickets and captured no panels.
- The follow-up read-only Batch entry probe opened `56ac2733cfc53` directly
  in the shared profile. The omitted-preview proof and recheck succeeded
  with one main-document request and no additional tab. The anonymous entry
  for `abeb8c7ce6e85` reached the scoped charge gate and returned the
  unavailable-candidate result after one episode request. These probes used
  ordinary Chrome navigation and saved no Viewer content.
- On a different public Work, a quota candidate had exactly the `eliWfIcon`
  and `eliIfIcon` SVG markers. An anonymous direct route showed a registration
  gate; a separate authenticated-profile observation displayed the ordinary
  `待つと無料で読む` action for that same public identity. The action is outside
  the direct path. The exact icon pair is kept as `quota` and
  single/unfamiliar icons remain `unknown`.
- In the authenticated default profile, a visible `.mode-user.mode-has-eps`
  branch and hidden public branch were observed. Their ordered public episode
  links and titles matched on the checked ranges. The adapter also checks the
  authenticated row's access marker for member-only campaign classification.
- A settled paid row showed one
  `.series-eplist-item-access-paid > span.eliPrice` with positive numeric text
  and a nested `eliCoinIcon` image with `alt="コイン"`. A transient multiple
  wrapper shape was not stable enough to classify and remains `unknown`.
- A production adapter smoke used the shared authenticated Crawler Chrome. It
  safely aborted the exact `POST /api/missions` before dispatch, read ranges
  `/1` through `/3`, then stopped when `/4` returned HTTP 429. Discovery
  yielded no records and wrote nothing, and no live requests were made after
  the stop. The complete seven-range/190-row result above comes from separate
  earlier bounded public probes and does not mark this production scan complete.
- Read-only Viewer probes on episodes `9be2fa7797f29` and `4c540e7f913c1`
  confirmed same-document current-row free proof and the work identity fields.
  The first row could be a placeholder before hydration, so production waits for
  a bounded stable snapshot. No Viewer canvas pixels, screenshots, or source
  image data were read during these probes.
- Two free episode Viewers exposed stable horizontal RTL presentation and a
  bounded set of root UI flags. On `9be2fa7797f29`, the Viewer emitted a
  same-origin main-frame `POST /api/episodes/<current-id>/readCompleted` fetch
  after body slots rendered. The request was aborted before dispatch; no
  access or charge action was taken. Other write shapes remain fatal.
- A guarded production-navigation check initialized the real adapter and
  reached verified END on episode `9be2fa7797f29` with 12 body slots and
  episode `39dbff981cfce` with 8 body slots. The harness substituted slot and
  identity proof for capture and suppressed pixel snapshots; it read and saved
  no real pixels.
- The 2026-12-03 failure on free episode `5e051cb4d16fa` (Item 61949,
  第35話②) exposed the desktop top-empty profile. The diagnostic HTML and a
  guarded metadata-only check at 1920×945 showed 24 wrappers, seek 1–23 by 2,
  and a top PR/blank spread at seek 23. With the fix, the adapter followed all
  15 rendered body slots in order (physical indices 2–16) and verified END at
  seek 1 on slots 22–23, using identity checks in place of pixel capture.
  A synthetic Batch test verifies the corresponding 15-page ZIP and Catalog
  completion. The browser regression tests reject an absent flag, absent
  blank, interior blank, and a canvas inside the blank. The Championcross
  Unit and browser Integration selection passed 98 tests with zero skips.
- A follow-up draw-metadata probe of `9be2fa7797f29` observed an 844×1200
  source Canvas drawn to an 891×1267 Viewer Canvas. Both the first body and
  a prefetched body slot showed a full-source draw with identity transform.
  Source and destination sizes are checked at runtime. The probe recorded
  draw types and geometry without reading image bodies or Canvas pixels.
- A subsequent metadata-only probe on the same free episode matched upstream
  image elements to ordinary `image/jpeg` responses. The first three observed
  body slots drew 211×300 rectangles from 844×1200 images without scaling.
  The draw history included position changes, and no sampled rectangle was
  fully aligned to an 8px grid. The JPEG responses are inputs to the page
  composition. The observed geometry rules out direct passthrough and the
  existing whole-MCU coefficient permutation for this sample. Source-native
  capture starts at the assembled 844×1200 Canvas. JPEG sampling factors,
  live saved pixels, and other episode profiles remain unverified.
- Synthetic Viewer and Batch fixtures exercise native VP8L output, exact
  pixels despite reuse of the source Canvas, the whole-group rendered
  fallback on a composition mismatch, native PNG when the encoder is
  unavailable, and Manifest and ZIP format metadata.
- For one desktop Viewer, `.-cv-pages` had 20 wrappers, seek range 1–19 with
  step 2, and an even two-slot terminal spread (`mode-good`, `mode-last`). A
  second desktop Viewer had 59 wrappers, max 59, step 2, and a lone `mode-last`
  terminal wrapper. At 450×860, single-page mode had 20 wrappers, seek 1–20,
  step 1, and a lone terminal wrapper. A first-page top PR slot and intervening
  `mode-ci`, PR, and prelast-ad wrappers were observed. The root mode and
  wrapper count are runtime evidence; no fixed sample count or canvas size is
  hardcoded.
- Synthetic browser tests cover a 32-position two-range Work, exact access
  markers, listing integrity, exclusion replay, and redirect rejection. The
  Viewer fixture covers lazy body canvas activation, single and spread modes,
  odd/even terminal layouts, fresh access and work drift, duplicate canvas,
  alternate navigation, Runner manifest output, and the wrapper-count limit.
- The campaign regression selection passed 89 Championcross Unit and browser
  Integration tests, with zero skips. Synthetic Batch covers ordinary free,
  public campaign, authenticated member campaign, and a campaign episode
  omitted from both Reader previews.
- The direct-entry regression selection passed 93 Championcross Unit and
  browser Integration tests, with zero skips. It verifies exactly one episode
  request for each successful Batch attempt, including the omitted preview.
  It covers foreign canonical, Work, and current-row identity and the
  exact charge gate. Each failed entry leaves the Item pending and creates no
  artifact. The manual omitted-preview test still visits the Work and range.
- `tests/unit/test_championcross_policy.py` checks free and future rental
  decisions, unavailable sources, malformed or expired grants, and resource
  exclusion. Synthetic Batch browser cases exercise free and rental sources
  through Catalog → BatchExecutor → Runner → ZIP → Catalog completion.
  Rental cases with a present or omitted current preview use one episode
  request, record no new quota use, and stop if access changes before capture.
- `tests/integration/test_championcross_registration_browser.py` checks one
  inert episode conversion, exact identity binding, rejection of mismatched
  Work/canonical/link data and redirects, safe static Work-title observation,
  and a registration preview/save that stores the Work URL without changing
  Catalog. Targeted GUI tests check label prefill and save, manual confirmation,
  unavailable CDP fallback, and preview-site eligibility.
- Phase 06 synthetic E2E verified a 32-row listing preview with a saved
  exclusion, Full and Incremental Discovery through the CLI path, one direct
  eligible free source with quota skipped, and three verified PNG captures.
  The run reached END, produced a ZIP and Artifact, then replanned to zero
  candidates. The Lead's affected suite passed 938 tests with no skips.
- The Phase 02–04 selected suite plus CLI registry and runtime settings tests
  passed locally (83 passed, 0 skipped, 9 pytest-asyncio deprecation
  warnings). Registration resolver, GUI, and browser conversion selection
  passed (255 passed, 0 skipped, 14 pytest-asyncio deprecation warnings).
  Scoped Ruff passed.

## Not implemented or verified

- A read-only live Viewer DOM entry and structure were observed. Production
  Viewer capture and save remain **NOT VERIFIED**; no real canvas was captured.
- The site handles login and any ticket, coin, purchase, or rental acquisition.
- Service terms permit in-service use but do not establish automated saving
  authorization. Real-site capture and save remain **NOT VERIFIED**; no live
  content was captured.
- Ownership and unobserved access layouts remain unknown until
  non-consuming evidence proves a precise classification.
