# ebookjapan purchased-only Discovery and Reader capture

This adapter implements authenticated **Full Discovery** for ebookjapan series
listing pages. It emits only books with an unambiguous, visible,
card-local `購入済み` badge. The complete inventory retains every listing
product and its observed oldest-first global position so the existing
`DiscoveryService` can reconcile ownership safely.

The package has a reviewed Reader entry, conditional source ROI C capture with atomic D fallback, normal navigation and scoped terminal-state implementation. The user-approved two-representative scope is complete: Angel 10 passed strict END with 287/287 C/WebP pages and an accepted 13-check C/D ZIP audit; Muda 1 DP1 Run 8 passed strict END at 193/193 pages (191 C/WebP, 2 D/PNG) and a strict 13-check archive audit. Root's final artifact identity/visual/numeric audit passed. The current isolated Catalog has 2 completed Items / 15 pending, 2 successful Runs / 6 failed Runs / 2 Artifacts; the other 15 Muda Items were intentionally excluded, so Full 17 capture is not claimed. The Independent Reviewer B0 accepted Run 8's strict 13-check archive audit and the final artifact identity/visual/numeric evidence. The actual Muda 2 C pilot remains one-cover evidence under incomplete paint history; seven earlier C3 cases remain `NOT_VERIFIED` / `UNASSIGNED`. Current C policy revision `ebookjapan-owned-source-roi-v2-20261109` keeps exact source/ROI and D-reference proof, dimensions, alpha and lossless roundtrip; per exact D reference, the union-pixel count with any RGB channel delta > 2 must satisfy `count * 10000 <= width * height`. Each per-part proof records both reference counts, total pixels and half-open bounding boxes. The output RGBA remains the reconstructed source RGBA. See the owned runbook for evidence and status.

## Angel terminal follow-up (2026-11-10)

A subsequent normal CLI Angel retry saved 287/287 pages (281 C/WebP and 6 D/PNG) but failed final advance with `unknown-terminal-marker`; it produced no verified END, ZIP, Artifact, or Item completion. Root's read-only saved-body audit verified all 287 payload hashes, decodes, dimensions and RGBA, plus the saved C proof metadata. Sequences 8–13 remained D for `source-request-ambiguous`, not pixel outliers; the audit did not rerun source ROI comparison. The separate user Catalog remained pending with zero Artifacts (SHA-256 `2E97E5585B0FA3F63B443C92809606D6ACCA4E355B3049B88D834B3CFB83D514`).

The November shared-browser probe verified the direct-child new-arrival layout in the hydrated lottery/native-header profile. It verified the site frame predicate at the last page with zero captures and Catalog writes. Legacy line-coupon-only acceptance for this module has generated-fixture evidence. See the owned runbook for exact timings and evidence hashes.

## Registration and mode

- Accepted registration URL: exact canonical HTTPS
  `https://ebookjapan.yahoo.co.jp/books/all/<positive-series-id>/` form.
- Query strings, fragments, aliases, foreign hosts, zero/leading-zero IDs and
  ambiguous redirects are rejected.
- Optional registration metadata reads the unique series heading from one
  guarded GET of the exact full-list document. The same-series detail link
  binds the heading to the native series ID. Missing metadata permits manual
  title entry, and the existing confirmation step remains required.
- Full Discovery supports whole-series targets, inclusive volume ranges and
  individual exclusions. `from_url` is the newer boundary and `through_url`
  is the older boundary. Incremental mode is rejected before synchronization.
- The GUI's read-only complete-list preview uses the same authenticated
  listing validation as Full Discovery. It displays all verified volumes,
  newest first, with their titles, product URLs, global positions and ownership
  observations. It works in Watchlist editing and URL registration details.
- For exclusions, Full Discovery replays its own validated observation once,
  on the same Page and target within 30 seconds. The scope is applied to all
  product IDs before filtering to purchased books.

## Full listing proof

Before yielding the first record, the adapter buffers and validates the full
listing. It requires the exact series path, an authenticated account shell and
`/mypage/` control, the native full-list total, the selected `1巻から` order,
stable bottom-of-list snapshots, matching DOM/layout order, unique product IDs
belonging to the same series, and no list-local pagination/load-more control.
The account shell is checked structurally; personal identity text is not
retained. A fresh Page may render its owned card before hydrating the account
shell. The adapter waits within the existing eight-second ownership-settle bound
for the exact visible shell and `/mypage/` link. An owned card alone never proves
the current signed-in session; timeout remains fail-closed.

Every card must have an explicit ownership state:

- **Owned:** one visible card-local `購入済み` badge, with no visible price,
  basket action or conflicting rental/free/trial right.
- **Not owned:** one visible price block and one card-local basket action,
  with no owned or conflicting right. A sale block must show a regular price,
  a positive lower price, and a visible `M/Dまで` deadline in the native roles.
- **Free:** one visible card-local `無料` badge with no purchased badge, price,
  basket action or conflicting right. The product is included in the listing
  preview and inventory; Full Discovery emits purchased products only.
- **Unknown:** hidden, missing, duplicate or contradictory signals. The whole
  Full run fails before yielding any record.

Before trusting hydrated rights, the adapter also parses the bounded body
(maximum 32 MiB) of
the exact HTTP 200, non-redirect main-document `page.goto` response. It retains
only each card's official product path and the expected rights branch. A
unique exact `購入済み` or `無料` span must have no price element or counterpart
badge. A priced card must have one price element and neither exact badge. The
complete static ID/order/branch set must match the hydrated listing, including
a verified ordinary or sale price and one basket action for priced cards,
before any record can be emitted. Unknown, duplicate, hidden/template/noscript, partial, reordered or
mismatched source structure fails closed. Raw HTML is parsed in memory and is
not retained.

The adapter yields owned records only. Their external IDs are the official
product A-IDs, URLs are the exact card product paths, `access_mode` is `owned`,
`available` is true, and global display positions come from the observed
oldest-first listing. Explicit volume labels are used only when present in the
card title. Different product IDs can share a volume label, with each retaining
its native global position. Complete listing inventory records all cards and
marks the purchased books selected by the requested scope through the existing
`CompleteListingInventory` hook.

The Discovery adapter does not write Catalog state, open a book, click a basket
or purchase control, inspect trial content, or implement Batch policy. Existing
`DiscoveryService`, Catalog, GUI registration, shared CDP BrowserSession and
Playwright Page are reused.

## Partial Reader entry slice (Stage 02; not end-to-end)

`EbookJapanAdapter` supports only `access_strategy="direct"` and no quota
resource. Before opening a book it checks the same exact static owned witness
used by Discovery, then waits up to eight seconds for three stable visible
owned-card snapshots. If the static witness says owned but hydration temporarily
shows price/cart, it waits; it never clicks before the visible badge settles to
owned. Immediately before the click it rechecks the target A-ID path, card
title, owned state, and unique observed `読む` action.

When a card caption uses `作品名の先頭...（巻番号）`, Reader entry resolves its
full title from the `alt` of the unique `img.lazy-img` inside that exact
product link. The cover title can end in `作品名（2）` or `作品名 2巻` and
must extend the caption's visible prefix and carry the same volume number.
A missing or conflicting cover title prevents
entry. The resolved title participates in owned-card stabilization and the
pre-click recheck. Discovery continues to use the visible listing caption.

For a caption of the form `作品名（2）`, the same product link's unique cover
can also prove a kan-volume title, bare-number title or subtitle. Its title must have the exact
normalized work name and the same volume in the form `作品名 2` or
`作品名 2 副題` or `作品名 2巻`. Plain bare-number and kan-volume forms may
omit whitespace when the caption proves an unambiguous work name and volume.
The full cover title
must stabilize with the owned card, survive the pre-click recheck and match
the complete normalized Reader title. This is not a general conversion from
parentheses to bare digits: missing or inconsistent cover evidence is rejected.
The Reader title is then pinned.

The same parenthesized caption can also bind the observed space-separated
`作品名 01` through `作品名 09` cover form when the complete normalized base
matches and the explicit caption volume equals that single significant digit.
The base must not end in a digit. Keep the complete cover title as the entry
alias; do not strip leading zeroes from arbitrary titles. Joined padded digits,
three-digit padding, padded kan-volume/subtitle/bonus forms, missing or
inconsistent covers and different volumes remain unsupported. After entry,
the pinned Reader must still retain the complete normalized padded title.

This fixes the DearS volume 7 failure: the owned caption is `DearS（7）`, while
its own cover alt and Reader both say `DearS 07`. A shared-CDP check reproduced
the old zero-page rejection. After the change, a bounded normal Runner check
saved three 843×1200 C/WebP pages with verified source ROI proof and consecutive
ordinals, then intentionally stopped at `max_pages=3`. Encoded/RGBA hashes and
decodes passed audit; full-book END/ZIP was not tested. Normal Catalog,
Watchlist and prior artifacts were preserved; no purchase/basket action was
performed. Details are in `note/15_ebookjapan.md`.
Adapter Unit and Reader browser Integration passed 377 cases with zero skips,
including full neutral Reader→END→ZIP and rejection cases. Changed-file Ruff
and diff checks passed. Repository-wide Ruff retains two unrelated Manga Park
DTZ001 findings; full-suite and unrelated-area checks were not rerun.

The observed `作品名 N巻【特典付き】` cover title is also supported for that
same parenthesized card caption. The exact `【特典付き】` suffix is set aside
only while parsing the cover's work name and volume. Entry and the pinned
Reader title must still match the full cover title, including the bonus marker.
Different volumes, works, bonus text, missing bonus text or unproven covers
cannot use this alias; other suffixes are not inferred.

A short `作品名(N)` caption may omit a hyphen-delimited reading/subtitle.
The same product's unique cover can prove the observed
`作品名 -副題- N巻` form when the complete normalized base and explicit volume
match the caption. The complete cover title must stabilize and survive the
pre-click recheck. Initial Reader matching also applies the existing one-way
`N巻` to `(N)` alias to this cover-proven title. The subtitle is retained in
full; a wrong or unproven subtitle/volume cannot match. The Reader's own exact
normalized title is pinned after entry, as before.

Title comparisons use NFKC and remove Unicode whitespace throughout, including
spaces within the work name, full/half-width spaces, tabs and line breaks.
Owned-card stabilization, the immediate pre-click alias check and the pinned
Reader title use that same normalization; raw output metadata is preserved.
Volume numbers, subtitle/bonus content, product paths and ownership signals
retain their existing checks. Ambiguous joined numeric work names remain unsupported.

Shared-CDP verification on 2026-12-09 confirmed the last form for
『アネモネは熱を帯びる』9巻: caption `（9）`, same-card cover alt and Reader
`９巻`. The bounded normal Runner saved three WebP pages and stopped at
`max_pages=3`; full-book END/ZIP was not tested and no Catalog was updated.

The entry slice accepts only the same-page HTTPS purchased Viewer route
`/viewer/purchased/B<digits>/`, normalized equality with the resolved owned
title or one of the observed title aliases, the observed
harmless onboarding notice, a visible native counter whose total
matches all actual slot nodes, and the observed horizontal RTL spread layout.
It pins the Page document, exact route, slot node references/order and the same
layout element. A resumed Reader is returned to 1/N using the observed native
range `End` key. Readiness waits for the observed full-size, same-dimension
three-argument `drawImage` transfer and complete visible part shape. Scaled or
cropped overloads and changes to title, route, document, slots, layout,
observer state, native canvas reset or canvas dimensions fail closed.

Normal rendered capture hides the toolbar with the public Reader `i` shortcut.
Before pressing it, the adapter pins a fresh content frame and verifies the
current Reader identity, route, viewport, slot/canvas identities, and complete
paint signature. The active element must be BODY with no editable mode or
visible modal. A focused range is blurred only when it is the exact validated
native seekbar; after the final frame read the adapter requires BODY again
without another focus change. After the shortcut it requires the same pinned
frame and checks any still-visible native counter; a hidden counter remains unknown.
It then applies the existing D
surface and two-sample capture checks. Unknown focus, modal UI, ignored keys,
or any frame drift fails closed before coverage is committed. The action does
not depend on a fixed entry viewport, DPR, canvas backing size, or canvas rect;
the existing fit still derives its Page viewport from the live canvas.

Viewport fitting, compositor PNG decoding, and source ROI output share a
per-part processing budget of 4,000,000 pixels, including the observed
1440/1441/1445 × 2048 Reader pages. This is a finite resource bound rather than
one book's exact dimension. A PNG over the limit is rejected before pixel decoding. The fitted
viewport is still limited to 4096 CSS pixels per axis.

The direct capture hook has a bounded budget of at least 60 seconds, preserving
a larger caller setting, plus the Runner's configured timeout grace. Paired D
samples, source/ROI comparison and lossless encoding for a native spread can
exceed the shorter common page-change budget. This site-local override uses
the existing adapter hook; page-change waits remain 15 seconds. No CLI/YAML
change is required, and all capture proof and generic-target rejection gates
still apply. A bounded shared-CDP Runner check on 2026-12-10 saved the cover
and first spread of 『よぅ、アクアリスト』3巻 as three 1440 × 2048 C/WebP
pages; the spread took 19.77 seconds. It stopped at `max_pages=3` without
Catalog/Watchlist writes. Full-volume END/ZIP was not tested in that check.

This observed mutation set is conservative, not a proof that every possible pixel mutation or clipping operation was observed. `capture_page()` first attempts the bounded source ROI comparison. It returns C only when every part passes current document/Image/response/transfer/target binding, complete integer ROI coverage, two exact same-frame D references, exact dimensions and alpha, the v2 RGB outlier rule, and exact lossless output roundtrip. For each D reference independently, a pixel is an outlier when any RGB channel delta exceeds 2; C is allowed only when `outlier_pixels * 10000 <= width * height`. There is no mean-delta or cluster-shape gate. An expected proof-unavailable result captures a fresh full D spread using the existing compositor guards: guarded toolbar hide, clipped/off-viewport/transform/opacity/filter/mask/blend rejection, bounded painted-DOM inventory, and two CSS-scale samples. Fatal rights, route, layout, access, reset, context-loss, or internal errors propagate without D fallback. Per-capture metadata includes run-local slot/part IDs, method/class/revision, safe source-response and ROI facts, source epoch/encoded dimensions, target canvas/token/reset/draw generation, output RGBA hash and separate D-reference hashes, and per-reference outlier counts/total/bounding boxes; it omits raw URLs, response body bytes, pixels, and Playwright objects. `source_epoch` and `source_width`/`source_height` describe source-side ROI input; `width`/`height`, target IDs/tokens and D draw generation describe the emitted target part. The selected Muda 2 history profile remains incomplete and is identified as limited; C proof rests on source lineage and per-part full-pixel comparison, not complete paint-history observation. `native_page_number=None`; generic Core locator fallback remains blocked.

`go_next()` binds the observed non-interactive left-edge hit to the last
committed canvas, frozen slot and paint/geometry state. An even Reader total
can end with a single page at ordinal 0 after the cover and spreads. It must
be the next ordered slot and the only visible slot. A visible counter must
read the exact total. The manifest labels this frame `final_single`. After
full ordered coverage, the left-edge hit may be on the exact
`.comic-viewer__pair--solo-right` wrapper, to the left of its sole pinned slot.

## Terminal completion

`ebookjapan-terminal-v2` uses the same pinned Reader document, purchased route,
layout and slot inventory; complete ordered capture coverage; the bound final
left-edge advance; and a visible, native terminal screen. A visible counter
must parse and equal the full pinned total. No visible body slot/canvas/part,
modal/popover or unknown action outside the known regions may remain.

The two supported terminal families share one classifier and Python verifier:

- `dead-end`: one `.book-last-dead-end`, its direct inner and one direct
  `.next-item.book-last-dead-end__next` with the exact normalized native notice
  and no controls inside the notice.
- `book-last`: one `.book-last`, its direct inner and one direct
  `div.next-item.book-last__next` plus `div.cta-button.book-last__cta`.
  Button names, labels and inner wrappers do not define completion.

Both must be visible in the viewport, belong to the sole pinned Viewer/layout,
and retain the observed shell/custom-cell chain. Missing native markers or
next-volume regions may hydrate within the existing 20-second bound. Malformed
or duplicate native evidence, changed Reader identity, modal state and unknown
actions outside the known regions fail closed. Body disappearance alone is
insufficient. Runtime END additionally requires every frozen slot to have been
captured, with the final advance bound to the last committed frame.

Direct inner recommendation/review/banner regions and the pinned Viewer's
direct header/footer/UI are ancillary. Their presence, order, wrappers,
card/control counts, visibility, labels, link paths, queries, origins and
fragments do not determine END. Links and controls inside these regions and
the next-volume regions are never followed. Unknown actions outside them still
prevent completion. These rules replace the former lottery/header,
author/arrival and wrapped-recommendation variants, including the temporary
`?type=serialStory` exception.

Safe terminal diagnostics report the contract revision, family and fixed
reason, native marker/region evidence, body absence and ordered capture
coverage. They no longer export recommendation URL checks or exhaustive
module/header/action partitions. CLI/YAML, entry rights, source/pixel proof,
capture order, image output and packaging are unchanged.

Bounded shared-CDP probes on 2026-12-13 confirmed final `[1, 0]` content and
the v2 terminal predicate for the owned 167-page 『雑貨店とある』4巻,
203-page 『よぅ、アクアリスト』3巻 and 287-page Angel 10. They did not
capture full volumes or update Catalog/Watchlist/archives. The final removal
of next/CTA button dependencies has generated-browser validation; a further
live probe was blocked by another process holding the normal Catalog lock.
The native next/CTA regions were already present in the live observations.
See `note/15_ebookjapan.md` for evidence and validation limits.

## Stage 03 source-native research update

### Current same-URL response selection (2026-11-10)

The capture path freezes up to four already-loaded, same-document Image
Request/Response pairs for the current Image's exact `currentSrc`. Multiple
requests alone no longer force D. Every pair must retain its exact object
identities, HTTP 200/non-redirect WebP metadata and body-read eligibility.
An old-document, pending, incomplete or invalid member prevents adoption.
The cohort shares an 8 MiB encoded-byte budget and a five-second body-read
budget; each response body is read once and no extra request is issued.

Identical bodies are compared once. Distinct bodies are independently decoded
at the observed source dimensions, reconstructed with the current complete
ROI geometry, and compared to both exact same-frame D references using the
unchanged v2 RGB/alpha rule. C requires either one passing candidate or exact
RGBA equality across every passing reconstructed part. Merely falling within
the same tolerance does not make two differing outputs equivalent. No match,
conflicting passing output, exceeded bounds, or unavailable proof returns the
complete fresh D spread. Existing frame/source/target drift and access-stop
errors remain fatal. The frozen cohort and every held response are checked
again after asynchronous work; late requests invalidate that attempt without
retrying it. Each spread part must pass independently.

Safe `source_roi_proof.source_response` metadata adds `candidate_count`,
`verified_candidate_count`, `selection_status` (`unique_request`,
`unique_verified_candidate`, `equivalent_bytes`, `equivalent_verified_pixels`)
and `candidate_policy_revision=ebookjapan-response-candidates-v1-20261110`.
The selected response is a verified input for the C output, not a claim that
one particular equivalent HTTP event supplied the Image. This does not promote
C to original-byte A/B capture. The source ROI pixel policy revision stays v2.

The seven earlier C3 candidate-comparison cases across eleven parts remain `NOT_VERIFIED` / `UNASSIGNED`; the two latest final comparisons passed independent Reviewer B0 but did not by themselves establish source provenance. An earlier Muda 1 final metadata candidate remained UNKNOWN at a 320 x 49 div; the later Stage 05 Muda 1 Run 2 failure after 191 C pages is separate, stopped on an unsafe intersecting DIV, and has an unknown cause. A separate actual-source v5 pilot independently accepted one Muda 2 cover under conditional C. These samples do not generalize to all 17 works.

The source helper has 35 B0-accepted tests. The Page-only `__ejSourceObserver` hook joins generated Offscreen ROI/transfer records to the existing D callback; 31 local generated-Chromium cases pass, including reset, unknown-mutation, stale-bitmap, bounded-eviction, and source-instrumentation diagnostics. The same `_research_compare_source_capture(page)` pipeline now serves public `capture_page()` and generated fixtures: it binds the current document image `currentSrc` to a frozen bounded cohort of non-redirected 200 responses, reads each body once within shared size/time limits, selects a uniquely verified or exact-output-equivalent candidate as described above, replays source ROIs, compares each reconstructed part against two exact same-frame D references, then verifies a lossless output roundtrip. The local independent audit verified 256 ROIs at 1088 x 1600, exact D references, RGB max 0, alpha exact, and exact lossless WebP roundtrip. C1 Muda 2 `current` remains false; v3 diagnostics report install-unknown 1/current-slot-unknown 0, so the accepted Muda 2 limited-history profile does not assert complete paint history. Immediately before result, each part rechecks current source context/dimensions, latest transfer, source and target own-dimension absence, reset sequence, source identity and target binding; final same-dimension reset, source width shadow and context-loss races fail fatally. Raw URL/body/pixels and Playwright objects are never projected. No live page/body or shared Chrome was used for the local generated-browser checks. Full affected test and audit details are in the [owned progress ledger](../../../../runbooks/ebookjapan-owned/PROGRESS.md).

The rotated tile layout observed in 『暁のヨナ』48巻 is supported through
90-degree steps with zero translation and integer 1:1 geometry. Each draw must
have the accepted paint state. Reconstruction handles implicit clipping at the
right and bottom canvas edges and proves full, once-only coverage before the
same D pixel comparisons. The proof reports the clockwise rotations in
`roi_quarter_turns` alongside the source crops in `roi_six_integer_rows`.

**Source-host and actual capture evidence:** A metadata-only normal-owned Muda 2 observation established `prod-contents-br-page.akamaized.net` as an exact currentSrc host with stable natural size 1280 x 1792, one exact current-document Request match and no overflow; it read no body or pixels. Evidence: `output/ebookjapan_experiment/e2e-validation/source-url-metadata-20261109/source-url-metadata-live-v1.json` (SHA-256 `58cd4c442f4160cb39ba0e74752760ba006a95b4de054967991e8ecd2b5f7487`). Host matching is exact; suffixes and wildcards are not accepted. The later actual-source v5 pilot passed for one Muda 2 cover: `output/ebookjapan_experiment/e2e-validation/source-c2-pilot-20261109/source-c2-pilot-live-v5-schema-correct.json` (SHA-256 `E96C58A2CE0B691455310912C946521E73F0CEA1A939703D39456D917A540D76`), with 256 ROIs, 1088 x 1600 output, two exact D references, RGB maxima [1,1,2], alpha mismatch 0 and exact lossless WebP roundtrip. This single verified capture is distinct from the earlier seven C3 candidate records, which remain unassigned.

## Access and limits

The AccessGuard watches `ebookjapan.yahoo.co.jp` and source image responses
on the exact observed hosts `cache2-ebookjapan.akamaized.net`,
`ebookjapan.akamaized.net`, and `prod-contents-br-page.akamaized.net`; it stops
on a relevant 403, 429, challenge or CAPTCHA. The adapter performs no DRM bypass, token
extraction, key extraction or decryption. Live evidence verifies Full listings for both works, the 17-item Plan and the two completed representative C/D Batches. Current Catalog: 2 completed Items, 15 pending, 2 successful Runs, 6 failed Runs and 2 Artifacts. The other 15 Muda Items were intentionally excluded. Final Reviewer B0 accepted the Run 8 strict audit and artifact identity/visual/numeric evidence. The full suite remains incomplete as recorded in `PROGRESS.md`.

## Batch plan order

The EbookJapan Site Policy opts into `display_position` candidate ordering.
Within each Work, first-seen `discovery_key` groups remain contiguous and keep
their first-appearance order; candidates within a group sort by positive
integer `Source.display_position`, ascending and stable for ties. A NULL key is
one group at its first-appearance position among explicit keys, and missing or
invalid positions remain stable at the end of their group. `selected_keys` continues to filter the plan. An
owned Source without a positive integer position is skipped with
`owned_display_position_invalid` until Full Discovery repairs the Catalog
metadata. `archive_order` is used for archive naming and does not determine
Batch execution order.

The normal CLI Plan was rechecked on the isolated Stage 05 Catalog: 17
candidates appeared as Angel 10, then Muda positions 1 through 16. The Catalog
SHA was unchanged, and the read-only evidence is recorded in the owned
runbook. This confirms Plan ordering only; no capture was run.

## Live verification

On 2026-11-07, the existing CLI Full path completed against two isolated
Watchlist targets and an isolated Catalog:

- Angel listing: 10 total cards, only position 10 owned; 1 Source emitted.
- Mudazumo listing: 16 total cards, all 16 owned; 16 Sources emitted.
- Full reruns preserved Source IDs and Item statuses.

The first live attempt failed closed with zero emitted records because an early
generic pager heuristic matched unrelated controls. It was narrowed to the
native listing header and bottom region. Browser fixtures cover an unrelated
outside-list `次へ`/numeric control, a statically owned card temporarily
hydrated as price plus basket for 2.6 seconds before its badge returns, a
verified zero-owned listing, and an unresolved static/dynamic mismatch that
preserves prior Catalog state.

The exact main-document responses were inspected in memory using regular
shared-CDP navigation; only structural summaries were saved. Product paths and
static ownership bits matched dynamic Full Discovery. Angel positions 1–9 each
had one static price element and no exact purchased span; position 10 had one
exact purchased span and no price element. Position 10 also had a second
non-purchase tag span, so matching uses the exact purchase label rather than
total tag count. Mudazumo's 16 cards each had one exact purchased span and no
price element; position 16 had an extra unrelated tag span. In both listings
the complete static bitset and order matched the hydrated UI. Static price
elements did not contain a positive price string, so they are not a not-owned
authority. The original responses did not include the account shell or native
total string; they did include the selected oldest-first sort control. Dynamic
authentication, native total/sort and visible card rights remain mandatory.
Raw HTML and inline JSON are not retained.

## Capture-stage research boundary

The Discovery module does not capture page images. The Stage 04 owned/direct Batch run 4 reached strict END after 287 ordered D pages and produced an isolated 209,716,162-byte ZIP with retained manifest. Strict audit passed 11 checks and independent current-ZIP review plus Reviewer B0 were accepted. The first three terminal failures are historical; attempt 3 has no terminal snapshot. Repeat Full preserved Source identity, run history, ZIP, and status hash/mtime; repeat Batch made zero new runs, HTTP requests, or artifacts and left the Catalog SHA unchanged. Actual GUI validation used isolated clone `gui/r11` with real MainWindow/Controller/worker and no fakes; it succeeded with 1 skipped, 0 started, 0 HTTP. Stage 05 Full 17 / Plan 17 preflight passed (26 inventory entries, 17 owned Source/Items pending, 0 CrawlRun rows and 0 Artifact rows), evidence SHA-256 `7b8ffde11bee85b21514e412eff97e8ecdf8272bf303f3408103ea66b6c2836b`; no Stage 05 multi-work capture had run at that earlier preflight checkpoint. The later two-representative capture scope is complete as described above; the other 15 Items are intentionally excluded and Full 17 capture is not claimed. See `PROGRESS.md` for artifact references and historical context.
