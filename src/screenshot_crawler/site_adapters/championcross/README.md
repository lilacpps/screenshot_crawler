# Championcross Discovery and Viewer

Discovery reads and verifies all public episode ranges before yielding
records. The Viewer requires fresh proof of free access or an existing
rental. It prefers verified source Canvas pixels and
uses rendered Canvas PNG when source evidence is unavailable.
Batch selects available free episodes and quota episodes with active grants
through the existing direct runner, packager, and Catalog completion path.
CLI registries, runtime
defaults, URL registration, and complete-list preview are connected through the
existing GUI registration flow.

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
- The canonical URL, Work title, range map, and public row data are sampled
  twice and must match. All ranges, row counts, IDs, positions, and guard state
  are validated before the adapter yields any record.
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
row with `mode-read` and one exact `eliRentStat` badge confirms an existing
rental. Discovery keeps `quota` and records the scan start plus the displayed
countdown minus one hour as the scheduling bound. A countdown of at most one
hour supplies no Batch grant. Normal free, quota, and paid rows clear a
previous grant when they no longer show the supported rental evidence.

## Viewer and capture contract

- `ChampioncrossAdapter` accepts one canonical `/episodes/<id>` URL. Before
  initialization it requires the exact same-document episode canonical URL,
  unique `header#xHeader` work link with its header `data-series-hash`, the
  Viewer `data-series-id`, and the settled current public episode row to agree.
  The exact badge pairs above apply to either observed preview branch.
  Member-only campaign access requires the matching authenticated current row.
  Current-row rental proof requires the public quota icons and the matching
  authenticated `eliRentStat` countdown.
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
stays pending. Automatic rental and Grant-only are unsupported. Run
Discovery in the signed-in Crawler profile after renting on the site to
refresh the Catalog before Batch.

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
snapshots; live pixel capture and saving remain unverified.

Live public metadata and Viewer structure observations are recorded in
[`note/17_championcross.md`](../../../../note/17_championcross.md). Synthetic
Viewer, Batch, and registration tests passed. A read-only live Viewer DOM
entry and structure were observed; production live capture and save remain
unverified, and automated saving permission is not established. The
Championcross GUI path uses the existing registration dialog and Work editor;
no site-only GUI controls were added.
