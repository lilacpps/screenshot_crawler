# Manga Park current implementation

## Discovery

`src/screenshot_crawler/site_adapters/mangapark/discovery.py` implements
Phase 02 metadata Discovery for Manga Park Work pages. It plugs into the
existing `DiscoveryService`; the adapter has no Catalog dependency and
performs no direct Catalog writes. This phase does not enter a reader, use
tickets or coins, or capture pages. Viewer, Batch policy, and GUI wiring are
later phases.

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

## Verification and known limits

The Lead's anonymous live checks on 2026-12-05 verified the layout on
`/title/31705` (Cestas, 230 rows, positions 1–230, three Free and 227 dated
non-Free), `/title/109513` (8 rows), and `/title/553` (110 rows). The Lead also
ran the adapter over Cestas and verified the full inventory without writing
to Catalog or entering a reader.

No actual live non-Free row lacking a date was found, so `paid` is validated by
synthetic fixtures only. A future-dated non-Free row was seen on the client
date 2026-12-05; a date's presence classifies `quota` but does not establish
availability, expiry, or entitlement. Ticket semantics and all later Viewer,
Batch, GUI, ZIP, and output phases remain unverified here. Focused coverage is
in `tests/unit/test_mangapark_discovery.py` and
`tests/integration/test_mangapark_discovery_browser.py`.
