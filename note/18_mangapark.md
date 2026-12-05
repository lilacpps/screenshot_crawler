# Manga Park current implementation

## Discovery

`src/screenshot_crawler/site_adapters/mangapark/discovery.py` implements
Phase 02 metadata Discovery and Phase 03 free-only Viewer capture for Manga
Park. Discovery plugs into the existing `DiscoveryService`; it has no Catalog
dependency and performs no direct Catalog writes. The Viewer opens only
verified public Free chapters through a Work page and saves decoded displayed
pixels. Neither phase uses tickets, coins, or paid/quota access. Site Policy,
Batch policy, and GUI wiring are later phases.

Registration accepts only `https://manga-park.com/title/<positive-numeric-id>`
with optional trailing slash and canonicalizes away the slash. A chapter URL
alone is blocked because its Work relationship is not confirmed. Sources use
external ID `<work-id>:<chapter-id>` and a stable locator of
`https://manga-park.com/title/<work-id>#chapter-<chapter-id>` for the future
site-local Viewer preflight.

The adapter reads the exact scoped listing
`body#title_page > .main-container > .row.title > .chapter > ul`. It requires a
unique visible Work heading and listing, the footer, direct rows with the
observed row buckets, a non-empty chapter title, native numeric chapter ID,
exact relative `/chapter/<same-id>` data URL, unique IDs, and contiguous
one-based native ordinal. It waits for badge images, reads two matching
snapshots, checks that the Work URL did not drift, and caps rows at 10,000
before browser-side row serialization. Each snapshot evaluation has a
12-second bound.

Classification is Free-first. A row with the exact same-site, loaded,
visible `/assets/img/mangadetail_badge_free.svg` is `free`, regardless of date.
For an absent badge, a valid visible row date is `quota`; an absent date is
`paid`. Malformed or structurally conflicting badge/date signals are
`unknown`; incomplete identity or row structure fails the whole listing.
An empty Free badge bucket is considered absent even when its layout box has
zero dimensions. The row date is not used as expiry or availability evidence.
All listed rows are recorded as present, while `access_mode` separately
controls later free-only eligibility.

Full and Incremental each read the complete listing, and the adapter buffers
the entire validated result before yielding. Results are emitted newest first
with native global display positions. This supports complete-list preview,
Work-local bounded discovery, and exclusion replay. An incomplete Full run
cannot turn missing Sources unavailable. The adapter uses the shared
`AccessGuard`, rejects 403/429/challenge/login gates, allows only one planned
Work document GET, blocks same-origin writes and unexpected document
navigation, and uses `route.fetch(max_redirects=0, max_retries=0)` so redirects
are not followed.

## Free-only Viewer and capture

`MangaParkAdapter` checks that the Source Work and chapter IDs match the
configured Catalog external ID. It preserves the Catalog's user-defined Work
key. Before reader entry it re-reads the complete Work listing and requires
one matching Free row with a unique chapter title. The exact row and relative
`/chapter/<id>` value are validated immediately before the click.

The final Playwright click is scoped to that row and a visible image whose
source is the exact Free badge. A short-lived capture-phase admission check
repeats the Work URL, pinned card, title, exact badge source, badge text and
child structure, decoded image, and rendered visibility/opacity at click
dispatch. A mutation during actionability waiting is blocked before the site
handler runs. The Work URL must remain unchanged after chapter entry.

The adapter pins the unique Viewer element and title. `#minobi` and the
numerator/denominator counters must each be uniquely scoped inside that
Viewer. Missing startup counters/Minobi and an initializing face are polled
within a bounded wait; duplicates and populated malformed values fail
closed. If a saved reader position is restored, the adapter rewinds with
bounded `ArrowRight` steps and verifies each exact reverse slot transition.

Active pages are direct children of the active `.manga-face`. The optional
HTML intro is a direct `.manga-page.manga-page-html` at logical slot one with
one direct `.go-to-next-page` child; it can appear alone or beside the first
image. Body pages are direct `.manga-page.manga-page-image` nodes containing
one direct `img.manga-image`. The adapter accepts at most two decoded visible
images per spread, requires right-to-left DOM order for pairs, and supports a
centered odd last image and a single-body-page chapter. Counters and totals
must remain stable, and every page transition must advance by exactly the
number of active logical slots.

Capture draws only the already displayed decoded image element into a bounded
canvas and stores PNG pixels. It does not request or read source/blob bytes.
Ephemeral hashes of `currentSrc` reject reuse across captured slots; raw
image URLs are not returned as provenance. Generic screenshot fallback is
disabled. Unknown markup, partial spreads, reused images, skips, navigation
drift, and encoding failures stop the run.

After all body images are saved, one `ArrowLeft` must show the observed end
marker with the Viewer and Work URL pinned. No next-chapter control is
clicked. `auto` and `direct` are accepted; quota strategies/resources and
entry-only runs are rejected before navigation.

## Verification and known limits

The Lead's anonymous live checks on 2026-12-05 verified the layout on
`/title/31705` (Cestas, 230 rows, positions 1–230, three Free and 227 dated
non-Free), `/title/109513` (8 rows), and `/title/553` (110 rows). The Lead also
ran the adapter over Cestas and verified the full inventory without writing
to Catalog or entering a reader.

No actual live non-Free row lacking a date was found, so `paid` is validated by
synthetic fixtures only. A future-dated non-Free row was seen on the client
date 2026-12-05; a date's presence classifies `quota` but does not establish
availability, expiry, or entitlement. On 2026-12-06, the Lead completed a
read-only startup check through the current click-time admission for Cestas
chapter `383635`: direct strategy, custom Work key, expected identity
`31705:383635`, and slot one. No capture method or output artifact was
produced. The live end marker was observed separately during investigation;
live image capture remains unverified. Ticket and quota behavior remain
unexamined. Batch, GUI, ZIP, and packaging are later phases.

Discovery tests are in `tests/unit/test_mangapark_discovery.py` and
`tests/integration/test_mangapark_discovery_browser.py`. Viewer/Catalog
identity tests are in `tests/unit/test_mangapark_adapter.py`; synthetic
browser capture and transition tests are in
`tests/integration/test_mangapark_viewer_browser.py`. The browser fixtures
deny unmatched network requests and verify every output PNG pixel against
generated synthetic source pixels.
