# Manga Park current implementation

## ZIP品質検査（2026-12-25）

共通 `maintenance/recrawl.py` に未登録だったArchivePolicyを追加した。既存のcapture出力に合わせ、
WebPのみはPREFERRED_ONLY、PNGを含むZIPはFALLBACK_INCLUDED、JPEG等はUNEXPECTED_FORMAT。
PNGは既知の全spread codec fallbackであり、形式分類から画質や元画像bytesのprovenanceは推定しない。
CLI/終了処理/終了確定が同じpolicyを使い、所有・CRC・ページ数・SHA/サイズの検査を保持する。
取得・free-onlyの入口・出力bytesは変更していない。新たな実サイト取得は行っていない。
関連の品質/巻統合/終了確定3ファイルは397 passed、skip 0、最終GUI6件もPASS（一部重複）。
形式・CLI表示・優先形式の無変更とGUIからの選択再取得を人工入力で検証した。詳細な未実行範囲は `00_core.md`。

## Discovery

`src/screenshot_crawler/site_adapters/mangapark/discovery.py` implements
Phase 02 metadata Discovery; `adapter.py` implements Phase 03 free-only Viewer
capture for Manga Park. Discovery plugs into the existing `DiscoveryService`;
it has no Catalog dependency and performs no direct Catalog writes. The Viewer
opens only verified public Free chapters through a Work page and saves decoded
displayed pixels. Phase 04 adds a direct-only Site Policy and connects the
standard Batch pipeline. Phase 05 uses the existing generic URL registration,
Work editor, and GUI capability checks. No phase uses tickets, coins, or
paid/quota access.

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

Capture draws the displayed, decoded image element at `naturalWidth` and
`naturalHeight` into a bounded canvas. PNG transfers those pixels from the
browser. The adapter encodes lossless VP8L WebP outside the browser and accepts
it only after exact decoded RGBA and dimension checks for every panel. If
that check or the bounded encoder fails, the whole spread keeps its PNG
pixels. After an encode timeout the run continues with PNG to avoid
overlapping encoder work. The Viewer exposes blob-backed images and the
publisher-original bytes remain unverified. Raw source/blob bytes are never
requested. Ephemeral `currentSrc` hashes reject reuse across captured slots.
Generic screenshot fallback is disabled. Unproven viewer state or pixel
readback stops the run.

After all body images are saved, one `ArrowLeft` must show the observed end
marker with the Viewer and Work URL pinned. No next-chapter control is
clicked. `auto` and `direct` are accepted; quota strategies/resources and
entry-only runs are rejected before navigation.

## Free-only Batch policy and output metadata

`MangaparkSitePolicy` uses Catalog ordering. It admits only a same-site,
available `free` Source as `direct`. Manga Park has no observed free expiry
field, so `free_until=None` is allowed. If an expiry is present, it must be a
valid timezone-aware timestamp strictly after planning time; malformed or
expired values are skipped. An active or malformed `access_granted_until` is
also skipped. An expired grant does not authorize a nonfree Source. Quota,
paid, unknown, owned, rental, grant, unavailable, and unsupported modes are
ineligible. There are no resource passes, grant-only flows, or cooldowns.

The manual Viewer, Batch Viewer, Discovery, and policy registries expose the
`mangapark` site key. Runtime pacing in `crawler.yaml` is 5000 ms between
Discovery targets, 5000 ms between candidates, and 1500 ms per page turn; the
403, 429, challenge, and CAPTCHA stop flags are enabled. Adapter output
metadata uses the validated Work title with chapter title, native global
chapter position, and the existing `漫画` genre. Explicit Batch Catalog
metadata takes precedence field by field.

The synthetic Batch browser test uses the standard Planner, Executor,
CrawlerRunner, Packager, and Catalog. It validates the test Manifest against
ZIP page entries and every synthetic image pixel, confirms Catalog completion
and completed-item exclusion on replan, blocks entry after a current Free
marker disappears, keeps an incomplete terminal pending, and confirms a fatal
access stop does not start the next candidate. Fixture traffic is locally
fulfilled or denied.
After a post-entry `UNKNOWN`, the shared Batch continuation check permits
later candidates only when the same Source and pinned Viewer still prove a
visible decoded body without an access gate; the failed chapter remains
pending.

## URL registration and GUI

The existing registration resolver accepts only MangaPark Work URLs at
`https://manga-park.com/title/<positive-numeric-id>`, optionally ending in a
slash. It canonicalizes the slash alias. Chapter URLs alone and non-MangaPark
hosts are blocked; registration requires a manually confirmed Work key, label,
and Watchlist key. `registration/draft.PREVIEW_SITES` includes `mangapark`, so
the existing Work editor can request a complete listing and save exclusions.
Preview/cancel is read-only; confirmed registration writes the Watchlist only
and leaves Catalog unchanged until Discovery.

The shared GUI creates resource selectors only for selected sites with
nonempty `grant_resources`. Grant-only is enabled only when every selected site
advertises resources, and `_show_execution_preview` independently rejects
unsupported or mixed selections before queue submission. MangaPark advertises
no grant resources, so its Grant-only selector and action remain disabled;
ordinary Batch and Discovery are unaffected. If a selected site's capability
temporarily disappears, an explicit resource override is preserved and is
restored as unsupported if it no longer matches the current resource list. No
MangaPark-specific branch was added to the generic GUI.

The offline registration Integration resolves a trailing-slash URL, rejects a
chapter URL and foreign host, previews four synthetic rows, saves one excluded
ID, runs Full Discovery for the remaining three rows, and confirms the standard
Batch Plan selects only the remaining direct Free row. Preview cancellation
and save preserve Catalog bytes; all files are isolated and fixture network
requests are fulfilled locally or denied. Live GUI/registration was not run.
The affected selection covering both GUI files, MangaPark browser Discovery,
and registration Unit tests passed 153 cases with no skips (5 pytest-asyncio
deprecation warnings); scoped Ruff passed. No full-suite run was needed for
this GUI/registration-local phase.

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
unexamined. On 2026-12-06 the Lead ran an isolated read-only CLI verification:
Full Discovery found 230 rows and completed; Incremental observed 230 known
rows and 0 new rows; Batch Plan selected 3 direct candidates and skipped 227
quota candidates. No Reader was entered and no content was saved. Live Batch,
ZIP, and archive behavior remain unverified because live capture authorization
has not been established. Registration and GUI checks are synthetic only.

Discovery tests are in `tests/unit/test_mangapark_discovery.py` and
`tests/integration/test_mangapark_discovery_browser.py`. Viewer/Catalog
identity tests are in `tests/unit/test_mangapark_adapter.py`; synthetic
browser capture and transition tests are in
`tests/integration/test_mangapark_viewer_browser.py`. The browser fixtures
deny unmatched network requests and verify every output WebP and fallback PNG
pixel against generated synthetic source pixels. Site Policy/registry tests are in
`tests/unit/test_mangapark_policy.py`, and the browser module includes the
standard Batch pipeline cases.
