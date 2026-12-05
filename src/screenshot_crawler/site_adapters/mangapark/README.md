# Manga Park Discovery

## Current scope

This package implements the Phase 02 metadata Discovery adapter. It does not
open chapters, use tickets or coins, or capture reader content. Viewer, free
only Batch policy, and GUI registration remain later workflow phases.

Register a canonical Work page such as
`https://manga-park.com/title/31705`. A chapter URL alone is rejected because
the Work relationship must be independently confirmed. The site-local Source
locator is the Work URL with a `#chapter-<native-id>` fragment; the future
Viewer must resolve that fragment against a fresh Work listing before entering
the in-page reader.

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
unexamined. Live Viewer, Batch, GUI, archive, and output verification are not
part of this Discovery phase.
