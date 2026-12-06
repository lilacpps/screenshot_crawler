# Manga Park Free Viewer Adapter

## Current scope

This package implements Phase 02 metadata Discovery, Phase 03 free-only Viewer
capture, and Phase 04 direct-only Batch. Phase 05 adds MangaPark Work URL
registration and complete-list editing through the existing generic GUI. The
GUI disables Grant-only unless every selected site advertises grant resources;
MangaPark has none, so its Grant-only control and resource selector stay
disabled. Ordinary Batch and Discovery remain available. The adapter can open
an exact public Free chapter through the Work page and save decoded pixels
currently displayed by the browser. No phase uses tickets, coins, or paid/quota
access.

Register a canonical Work page such as
`https://manga-park.com/title/31705`. A chapter URL alone is rejected because
the Work relationship must be independently confirmed. The site-local Source
locator is the Work URL with a `#chapter-<native-id>` fragment. The Viewer
resolves that fragment against a fresh full Work listing before entering the
in-page reader.

## Discovery contract

`MangaParkDiscoveryAdapter` reads the direct chapter list under
`body#title_page > .main-container > .row.title > .chapter > ul`. It validates
the Work heading, listing and footer, direct row structure, native numeric
chapter IDs, exact `/chapter/<id>` row values, contiguous chapter ordinals,
unique IDs, and non-empty chapter titles. It reads two stable snapshots and
buffers all rows before yielding. Full and Incremental both inspect the full
list; Incremental does not stop early. A broken or incomplete listing yields no
records, so DiscoveryService cannot mark unseen Sources unavailable from a
partial result.

Access classification is based on each complete row:

| Free badge | Row date | `access_mode` |
| --- | --- | --- |
| Exact, visible, loaded Free asset | Any | `free` |
| Absent | Valid visible date | `quota` |
| Absent | Absent | `paid` |
| Unknown, malformed, hidden, or conflicting signal | Any | `unknown` |

The Free asset is recognized only when its `src` is
`/assets/img/mangadetail_badge_free.svg`, its current source remains on the
same site asset path, and the image is complete, visible, and decoded. The
empty badge bucket observed on non-Free rows is treated as absent even though
that bucket has zero dimensions. A structurally incomplete row fails the
listing. `available` describes presence in the public listing; it does not
mean a quota or paid row is eligible for this free-only workflow.

Chapter external IDs are `<work-id>:<chapter-id>`. Global display positions
come from the native one-based chapter ordinal. Adapter results are yielded
newest first for the shared Discovery service. Complete-list preview,
bounded Work-local scope, and exclusion replay use the same validated
inventory. The adapter does not write to Catalog directly.

The adapter uses the existing Playwright `Page` and shared runtime guards. It
allows only the planned Work document GET, disables redirect following for
that document request, blocks same-origin write requests and later document
navigation, stops on 403, 429, challenge, or login/verification gates, caps
rows before serialization, and bounds snapshot evaluation and listing waits.

## Free-only Viewer and capture

`MangaParkAdapter` checks that the Source Work and chapter IDs match the
configured Catalog external ID. It preserves the Catalog's user-defined Work
key. A fresh full listing must still contain exactly one matching Free row,
and its chapter title must be unique within the Work. The exact row and its
relative `/chapter/<id>` value are revalidated immediately before click.

The Playwright click remains bound to that row and a visible exact Free image.
A short-lived capture-phase admission check repeats the Work URL, pinned card,
title, exact badge source, absence of competing badge content, decoded image,
and rendered opacity checks at click dispatch. If the row changes during
Playwright's actionability wait, the click is stopped before the site's
handler runs.

The chapter opens inside the Work page, and the URL must remain unchanged.
The adapter pins the unique Viewer element and checks its chapter title
throughout the run. The page counter and `#minobi` must be inside that Viewer.
Missing startup counter/Minobi nodes and an initializing face are polled
within a bounded wait; duplicate selectors and populated malformed counters
fail closed. A saved reading position is rewound with bounded `ArrowRight`
steps, each requiring an exact reverse slot transition.

Active logical pages are direct children of the active `.manga-face`. The
only accepted HTML page is `.manga-page.manga-page-html` at slot one, with its
direct `.go-to-next-page` child. That intro may appear alone or beside the
first image. Body pages are `.manga-page.manga-page-image` elements with one
direct `img.manga-image`. A spread has at most two decoded, visible images;
two-image DOM order must be right-to-left. A centered odd last image and a
single-body-page chapter are supported. The adapter checks stable counters,
constant totals, image identity, and exact contiguous slot transitions.

Capture copies each displayed, decoded image at its natural dimensions into a
bounded canvas. It saves lossless WebP (VP8L) when every panel decodes back to
the same dimensions and RGBA pixels. If the WebP encoder cannot verify the
whole spread, the same pixels are retained as PNG for that spread. The browser
uses PNG to transfer pixels to the bounded encoder. The adapter has no proven
publisher-original byte source and does not read source/blob bytes. Ephemeral
hashes of `currentSrc` reject reuse across previously captured slots.
Generic screenshot fallback is disabled. Unknown markup, partial spreads,
stale/reused images, page skips, navigation drift, or failed pixel readback
stop the run.

After all body images are saved, the adapter presses `ArrowLeft` once and
requires the observed end marker while the Viewer and Work URL remain pinned.
It never clicks a next-chapter control. Free-only runs accept `auto` or
`direct`, reject quota strategy/resources, and reject entry-only execution
before Work navigation.

## Free-only Batch policy and output metadata

`MangaparkSitePolicy` keeps Catalog ordering and admits only the correct-site,
available `free` Source as `direct`. An absent `free_until` is allowed because
Manga Park Discovery has no observed expiry field; an explicit expiry must be a
valid timezone-aware timestamp later than the plan time. Active or malformed
`access_granted_until` values are rejected. An expired grant does not authorize
access. Quota, paid, unknown, owned, rental, grant, and unavailable Sources are
skipped. The policy exposes no resource pass, grant-only path, or cooldown.

The manual, Batch adapter, Discovery adapter, and Batch policy are registered
under `mangapark`. `crawler.yaml` sets 5000 ms between Discovery targets and
Batch candidates, 1500 ms per page turn, and enables stop-on-403, 429,
challenge, and CAPTCHA. Adapter output metadata uses the Work title plus
chapter title, the observed native global chapter position, and the established
`漫画` genre. Explicit Batch Catalog metadata retains higher precedence.

The synthetic Batch integration exercises the standard Planner, Executor,
CrawlerRunner, Packager, and Catalog path. It checks ZIP page pixels against
the test Manifest, Catalog completion and replan exclusion, disappearance of
Free before entry, incomplete terminal failure, and fatal access-stop
short-circuiting. All requests in these browser fixtures are locally fulfilled
or denied.

After a post-entry `UNKNOWN`, the common Batch continuation check permits later
candidates only if the same Source and pinned Viewer still show a visible,
decoded body with no access gate. The failed chapter remains pending.

## URL registration and GUI

The existing URL registration flow accepts only the canonical MangaPark Work
path `/title/<numeric-id>` with an optional trailing slash. A slash alias is
normalized to the Work URL; a chapter URL and another host are rejected. The
operator supplies the Work key, label, and stable Watchlist key. Complete-list
preview reads all rows and supports exclusion scopes through the existing Work
editor. Preview and cancel do not write the Watchlist or Catalog; confirmed
save updates only the Watchlist. The generic GUI does not add a MangaPark
branch. Grant-only is independently rechecked before queue submission and is
blocked for MangaPark because the policy advertises no grant resources.

An offline browser integration test resolves a slash alias, rejects chapter
and foreign-host URLs, previews a four-row synthetic listing, saves a scope
excluding one row, runs Full Discovery and verifies the Batch Plan contains
only the remaining direct Free row. It uses isolated Catalog/Watchlist files
and locally fulfilled or denied requests.

## Live evidence and limits

On 2026-12-05, the Lead verified an anonymous public listing for Cestas
(`/title/31705`): 230 direct rows, contiguous native positions 1–230, exact
row IDs/URLs, three Free rows, and 227 dated non-Free rows. Two additional
Works (`/title/109513` and `/title/553`) corroborated the same row structure.
The Lead reran the adapter against Cestas and confirmed the complete inventory
and access counts without Catalog writes or reader entry.

No actual missing-date non-Free row or paid row has been observed live. The
`paid` classification is covered by synthetic fixtures according to the
runbook rule. One dated non-Free row displayed a future date relative to the
probe date; date presence is used only to classify `quota`, and does not infer
current availability or expiry. Ticket, quota, and payment behavior remain
unexamined. On 2026-12-06, the Lead read-only checked the current Viewer
startup on Cestas chapter `383635` using `direct` and a custom Catalog Work
key. The expected `31705:383635` identity and first logical page were
confirmed; no capture method or output artifact was produced. Live end state
was observed separately during investigation, but live image capture has not
been performed. On 2026-12-06, a read-only isolated CLI pass completed Full
Discovery (`new=230`, complete), Incremental Discovery (`known=230`, `new=0`,
exhausted), and Batch Plan (3 direct, 227 skipped as quota, none quota-executed).
It did not start a Reader or save content. GUI URL registration, complete-list
preview, exclusion save, Discovery, and Batch Plan are covered by synthetic
integration tests only; no live GUI or registration check was performed. Live
Batch execution and archive creation are unverified because capture permission
has not been established.

Synthetic Viewer coverage is in
`tests/integration/test_mangapark_viewer_browser.py`; Source/Catalog identity
checks are in `tests/unit/test_mangapark_adapter.py`. Fixtures deny unmatched
network requests and compare every output WebP and fallback PNG pixel with
generated synthetic images. Site Policy and registry tests are in
`tests/unit/test_mangapark_policy.py`; the same browser file contains the
standard Batch pipeline coverage.
