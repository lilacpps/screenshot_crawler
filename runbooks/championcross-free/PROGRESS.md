# チャンピオンクロス Free-only Site Adapter — Progress

Initialized: 2026-12-02  
Status: **IMPLEMENTED / SYNTHETIC E2E VERIFIED**
Site key: `championcross`  
Implementation branch: `feat/championcross-free`
Authority: [README.md](README.md), subordinate to `AGENTS.md` and repository design documents.

## Confirmed scope

- User-approved plan: independent Championcross adapter, referencing current Hanayume, Younganimal and HERO'S WEB.
- Samples: https://championcross.jp/series/e1aa05ff39ede and https://championcross.jp/episodes/9be2fa7797f29.
- Full / Incremental Discovery, all public listing entries and evidence-based access classification, Catalog, free/direct Batch, existing GUI registration and preview.
- No ticket, wait, purchase, active rental, grant-only, or resource operations; no schema change or speculative shared refactor.
- Save/capture only content with permission; no protection or access-control circumvention. Use synthetic/authorized fixtures for E2E. Live evidence and permission remain unverified.

## Checkpoints

| Phase | Status | Evidence / remaining work |
| --- | --- | --- |
| 01 Site Probe | VERIFIED (listing and anonymous entry) | Range proof, unconditional sample entry, permission check. Viewer movement/END and exact quota icons tracked in following phases. |
| 02 Discovery | VERIFIED (synthetic), live NOT VERIFIED | 21 passed, no skips, independent BLOCKING 0. Live production stopped on HTTP 429. |
| 03 Viewer / Capture | VERIFIED (synthetic), live save NOT VERIFIED | 11 passed, 0 skipped, independent BLOCKING 0. Live DOM/seek/END observed. |
| 04 Free-only Batch | VERIFIED (synthetic) | 45 policy/registry/runtime checks and two Batch browser checks, independent BLOCKING 0 |
| 05 URL registration / GUI | VERIFIED (synthetic) | Updated conversion suite 9 passed, prior resolver/GUI selection 255 passed, independent BLOCKING 0 |
| 06 E2E / review | VERIFIED (synthetic), live capture NOT VERIFIED | Independent registration and CLI E2E passed; 938 affected tests passed, 0 skips; final audit BLOCKING 0 |

## Baseline / handoff

- 2026-12-02 JST: Clean worktree before branching. `git fetch origin main` advanced `origin/main` from `91d2263e` to `c974d5d3dd55a9743a4b33de79d11cbb0a9312fa`; `feat/championcross-free` was created from that fetched revision. The requested free-only runbook is present at that revision.
- Current code reference: HERO'S WEB now supports finite active rental in its policy; this is deliberately excluded from Championcross's first release.
- Phase 01 contract: Explorer compares existing repository adapters read-only. Implementer alone observes the shared CDP browser with bounded public series/episode checks and no rights operation or saved site images. Reviewer evaluates the observed facts before production changes. The browser endpoint is reachable at `127.0.0.1:9222`.
- The public episode document links to the sample work. Cached public text does not establish current access, listing completeness, or viewer behavior. No permission for automated site-content saving has been verified. Reference: https://comici.co.jp/terms/.
- Explorer's repository comparison: Younganimal and HERO'S WEB use `/series/<id>/<page>` with up to 30 rows per range. Hanayume uses `/episodes/<seed>/<page>`. Their full-list validation, Catalog position hints and registration hooks inform the implementation. Their access semantics and Viewer layouts require separate evidence on this site.
- OBSERVED, current CDP: the sample series returns its canonical HTTPS URL. Its `/new` link and numeric routes `/1` through `/7` advertise contiguous ranges `1–30` through `181–190`. The initial series offers short oldest/latest previews in separate DOM branches. Initial visible badge examples include `無料`, `今なら無料`, and a positive coin price. Numeric range proof and exact access DOM review are in progress.
- OBSERVED, numeric CDP pages: `/1` through `/7` each return 200 at their self-canonical URL. Every page repeats the same range map and the selected link aliases the bare series URL. The public range root is `.series-eplist-wrap .series-eplist:not(.mode-user)`. The separate `.mode-user.mode-loading` branch is empty with zero height in these snapshots. Row counts are `30 + 30 + 30 + 30 + 30 + 30 + 10`, with 190 distinct canonical episode IDs and contiguous positions. Both `無料` and `今なら無料` have `mode-free`; only the exact public-free badge is evidence of unconditional access. Position 190 has a positive price and coin image in a paid subtree with no normal access text. No image, media, or font data was saved during this probe.
- A later read-only observation confirmed that the shared profile has a Championcross session. The range metadata came from the public DOM branch, but session state cannot establish unconditional Reader access. A temporary anonymous context on the same CDP Chrome is used for that distinction. The official tutorial identifies waiting and instant tickets as separate limits. Neither resource was used. Reference: https://championcross.jp/tutorial.
- OBSERVED, anonymous CDP: the user-specified episode returns 200 with its exact canonical URL and `data-series-id=e1aa05ff39ede`. The Viewer opens without a login dialog. A second series `072e9756539ea` has 30 rows in its first range with exact free, coin-paid and icon-only restricted rows. Same-row SVG attributes `eliWfIcon` and `eliIfIcon` were observed together for `c1e8056b4e0e1`. The same episode's authenticated read-only page showed an explicit wait-free CTA alongside a separate alternative option. The anonymous page showed a registration gate. The exact pair supports `quota` classification; a generic icon count does not. No rights or account action was taken.
- OBSERVED, anonymous direct-entry proof: both `9be2fa7797f29` and `4c540e7f913c1` have one exact canonical episode, one identifying work link in `#xHeader`, matching Viewer work identity, and a hydrated same-episode `mode-current` row under the public `.series.mode-ep .series-eplist` branch. The row has an exact `eliFreeBadge`/`mode-free` span with `無料` and no paid markers. The first snapshot can precede hydration. Bounded same-document checks are sufficient for these examples without visiting the work or another episode during Batch.
- OBSERVED, read-only Viewer movement: the user episode's desktop horizontal RTL spread has 20 physical wrappers and seek `19 → 1` by 2. `ArrowLeft` advances, `ArrowRight` rewinds. The first spread is a top-PR blank and one body canvas; subsequent body canvases are ordered right then left. Body is followed by comic-info and empty PR/pre-last ad states. The terminal seek/counter is `1`/`19`, with root `mode-last-page` and a canvas-free `mode-good` + `mode-last` pair. At 450 px the same episode uses RTL single layout with seek `20 → 1` by 1 and a lone `mode-last` visible at END. The second free sample has 59 desktop wrappers, with the same trailing marker family. Its public seek control reached the sole visible `mode-last` at index 58 with seek `1`/counter `59` and unchanged episode identity. No image extraction or screenshot was performed.
- Phase 02 contract: work URL parser, complete buffered range verification before yield, exact row access evidence, global position hints, Full / Incremental and bounded scope via existing Discovery interfaces. Unknown access remains unknown, and no episode navigation is needed for Discovery. Tests cover malformed/incomplete ranges and Catalog preservation. Registration, Batch wiring and Viewer capture follow their own gates.
- Independent Phase 01 listing review: VERIFIED, BLOCKING 0 for Phase 02. Require a settled public range owner and stable matching snapshots. A populated authenticated replacement or conflicting mirror remains unverified. `今なら無料` remains unknown without separate proof of current non-consuming access. Viewer and quota evidence have their own checkpoint.
- Phase 02 first material review: BLOCKING findings on mismatched JS→Python access fields, pre-follow redirect rejection, settled snapshot/owner proof, and range/row structural validation. Implementer is correcting these before the phase gate.
- Phase 02 synthetic check on the first revised candidate: 12 tests passed and changed-path Ruff passed. The fixture flattened the public root and row owner compared with the later live observation. That mismatch is blocking until both fixture and production selector match the observed nesting and the revised candidate is independently reviewed.
- Additional anonymous DOM observations: the public branch has one `.series-eplist-default.mode-last` row owner. The empty loading-user branch can have positive width and zero height. Free and quota markers occupy the sole nested access subtree of the row link. A stable coin-paid subtree has one positive `eliPrice` and its `eliCoinIcon` child with the site's coin path and alt text. A transient duplicate paid presentation was seen separately and remains unverified.
- First live Discovery candidate stopped at the seed because the range UI contains a non-link `...` overflow control. Both shared and anonymous contexts expose all numeric ranges, including CSS-hidden /3–/6 behind that control. It is safe to skip only the exact no-`href` overflow control and still validate every numbered route. The shared profile also hydrates a visible `mode-user mode-has-eps` owner while its public branch becomes a zero-area `display:none` mirror. On /1 and /7 these branches had matching ordered identity, title and access markers (30 and 10 rows). The implementation must validate this observed shape before using public evidence. No regular Catalog or ticket operations were performed.
- Follow-up live candidates showed a background `POST /api/missions` in the shared profile. Its exact non-navigation request is now aborted before dispatch without blocking the public metadata scan. The next run reached `/3` and stopped when the loading user branch settled between snapshots. Discovery will wait for the observed settled owner state before sampling. The independent review also reproduced malformed empty-mirror and out-of-scope free marker cases in local Chromium. Both need focused regressions before the gate closes.
- The revised production Discovery reached `/4` and the existing AccessGuard stopped it on HTTP 429. The live complete production scan is NOT VERIFIED. Live requests stopped at that point. Prior ordinary read-only probes established all 190 identifiers and Reader DOM behavior. Subsequent integration checks use synthetic fixtures.
- Phase 03 design review: VERIFIED for bounded same-document free proof and ordinary rendered PNG from the observed desktop even/odd spread and narrow single layouts. Require consecutive body coverage before END, with explicit non-body markers and no next-episode navigation. Synthetic browser fixtures cover access drift, inactive or incomplete body, rewind, order and terminal failures. Live saving remains unverified.
- Phase 02 independent final gate: `.venv/Scripts/python.exe -m pytest -q -rs --basetemp output/championcross_experiment/reviewer-p02-final tests/unit/test_championcross_discovery.py tests/integration/test_championcross_discovery_browser.py` gave 21 passed, 0 skipped and 5 environment deprecation warnings. Rechecks confirmed actual empty mirror, access signals scoped to the exact row subtree, whole access text, and only non-navigation mission telemetry exempted from failure while still aborted. BLOCKING 0. Start Phase 03 in `site_adapters/championcross/` plus focused synthetic Viewer tests and site notes.
- Phase 03 early access review: `data-series-hash` belongs to `HEADER#xHeader`. Require that header, its unique series link, and the Viewer `data-series-id` to agree during bounded same-document checks. Visible charge/login gates block entry even if a stale row says free. The reviewer will check these requirements on the full Viewer diff.
- Phase 03 first Viewer review: correct batch `direct` and Catalog target binding, preserve layout proof across dynamic lazy-canvas and navigation classes, capture the exact verified DOM nodes, enforce physical RTL pair order, and handle single/odd/even terminal shapes. Single-page mode starts on the explicit top-PR blank; that initial state must advance to the first body slot without treating it as missing. These findings are blocking until fixed and exercised with synthetic fixtures.
- Phase 03 revised code review: verified direct Runner path from same-document access through three rendered PNG pages to END. Six Viewer browser tests passed independently, zero skips. Single first-body, rewind, work/access drift, duplicate canvas, and foreign navigation were included. Odd spread, delayed/hidden body, visible gate coverage and note synchronization remain at this checkpoint.
- Phase 03 final gate: 11 passed, 0 skipped and 5 environment deprecation warnings in `test_championcross_adapter.py` plus `test_championcross_viewer_browser.py`, independently executed by Reviewer. The fixtures exercise lazy canvas activation, viewport geometry and RTL placement, odd/even spread and single layouts, stale free row with a gate, access drift before END, PNG sequence/manifest, and foreign navigation rejection. For a lone active wrapper, verify its own visibility and exact slot rather than require it to fill a desktop viewport. Scoped Ruff passed, site README and note synchronized, BLOCKING 0.
- Phase 04 contract: `ChampioncrossSitePolicy` selects only available/free directly, with existing Catalog order and no resource passes. Register manual Viewer, Batch Viewer, Discovery and Site Policy in CLI and add site-local runtime settings. Verify success/failure through current BatchExecutor/Runner/packager with synthetic material, non-free and active rental exclusion, final Catalog state, and no new resource handling.
- Phase 04 final gate: independent policy/registry/runtime selection passed 45, 0 skipped. Both focused browser Batch cases passed, 0 skipped and 5 environment deprecation warnings. The positive case plans only free, captures three PNG pages to END, writes the ZIP and a present Artifact, and completes the Item with a successful CrawlRun. The negative case stays pending with a recorded failed CrawlRun, no ZIP and no Artifact when END is missing. Active and expired quota grants are excluded. Scoped Ruff passed after CLI import ordering correction. Reviewer BLOCKING 0. Shared registry/config summary in `note/00_core.md` is to be synchronized with Phase 05.
- Phase 05 contract: add read-only static episode-to-series conversion and complete-list preview eligibility through existing registration interfaces. Keep canonical URL evidence, explicit human confirmation, existing key rules and scope replay; cover wrong host/work and synthetic save/Discovery. The requested episode’s static identity was observed in Phase 01/03 without executing the Viewer.
- Phase 05 final gate: 9 passed, 0 skipped in updated `test_championcross_registration_browser.py`; earlier registration/resolver/GUI selection 255 passed, 0 skipped. The episode conversion uses a single inert canonical document and the unique header’s Work hash, exact canonical link and linked title text. The result stores the Work URL and retains the input URL in the draft. Existing preview support is enabled, and `note/00_core.md`, `note/17_championcross.md` and the note index were synchronized. Scoped Ruff passed, independent BLOCKING 0. Phase 06 exercises the complete exclusion and execution path independently.
- Phase 06 contract: hold production stable for a synthetic CLI/registration audit on isolated Watchlist, Catalog, output, library and metrics. Observe exact selected IDs, non-free/excluded suppression, END, rendered PNG ordering and digests, ZIP integrity, Catalog completion, and incremental replan. Live save remains NOT VERIFIED because permission was not established. The live full Discovery attempt remains NOT VERIFIED after HTTP 429.
- Phase 06 affected regression selection: **938 passed, 0 skipped**, 2092 environment warnings in 189.40 s. Included all `tests/unit/test_championcross_*.py` and `tests/integration/test_championcross_*.py`, plus unit `test_cli.py`, `test_runtime_settings.py`, `test_batch.py`, `test_batch_executor.py`, `test_batch_acquisition_scope.py`, `test_registration_resolver.py`, `test_registration_draft.py`, `test_registration_detail.py`, `test_registration_conversion.py`, `test_registration_service.py`, `test_gui_url_registration.py` and `test_gui_watchlist_editor.py`. Command was `.venv/Scripts/python.exe -m pytest -q -rs --disable-warnings --tb=short --basetemp <short isolated temp>` with worktree-local Playwright Chromium and offscreen Qt. Ruff 0.16.7 on changed sources/tests passed; full `ruff check src tests` reported exactly the two pre-existing ComicFUZ `DTZ001` diagnostics.
- Phase 05 read-only investigation: Explorer identified `registration_hosts`, the CLI Discovery registry and `PREVIEW_SITES` as the existing GUI extension points. A live `registration_document` observation of the supplied episode returned the exact canonical episode and the unique static `#xHeader[data-series-hash]` with the matching canonical work link and title. The restricted one-document route did not hydrate the Viewer. Episode-to-Work conversion can use the existing proof and human-confirmation flow.
- Baseline lint, before production files changed: `ruff==0.16.7` (from `uv.lock`) reports two `DTZ001` findings in `tests/unit/test_comicfuz_policy.py`. The newer `ruff==0.17.6` reports twelve existing findings. Final checks will compare against these baselines.
- Baseline adjacent regression selection: 558 passed and 1 failure in `test_younganimal_rental_history_joins_public_identity_and_clears_stale_grant` at its initial access classification. The failed case passed alone on rerun. Playwright test Chromium was installed in the worktree-local `.venv`; tests require a short explicit temporary directory on Windows to avoid default temp ACL and nested output path-length errors.
- Baseline Batch/CLI/registration selection before wiring Championcross: 473 passed, 0 skipped, using `tests/unit/test_batch.py`, `test_batch_executor.py`, `test_batch_acquisition_scope.py`, `test_cli.py`, `test_registration_detail.py`, and `test_registration_conversion.py` under `tests/unit/`.

## Final verification

- The independent Tester used the existing URL resolver, complete listing preview, selection editor and registration save on a 32-row synthetic Work. Position 2 was saved as an explicit exclusion between positions 1 and 3. CLI Full Discovery persisted the retained free and quota sources. CLI plan selected one direct candidate and skipped quota. CLI run issued only the selected episode GET and finished at `end`.
- The three 32×48 rendered PNGs matched the fixture's expected pixel order. PNG SHA-256 matched manifest fingerprints, ZIP members and CRCs matched the pages, and the generated-only intermediate directory was removed after packaging. The ZIP hash and size matched one present Catalog Artifact linked to the successful CrawlRun, Source and completed Item. Incremental Discovery reobserved two existing sources and the next plan had no eligible candidates. Isolated evidence is under `$env:TEMP/ccp06-2f293157/evidence`.
- The first archive audit identified the generic genre fallback in the library path. The adapter now supplies `漫画` as its default genre with explicit metadata retaining priority. The isolated CLI E2E passed again after that correction. The ZIP was filed under `library/漫画/`, with the same three verified rendered pages, successful Catalog completion and zero candidates after incremental replan. Final-run evidence is under `$env:TEMP/ccp06-final-39126020/evidence`.
- Cumulative independent review found BLOCKING 0. Scope covers the new adapter and policy, existing CLI registry and GUI preview extension points, site configuration, corresponding tests and notes. Full pytest was not needed for the site-local implementation and additive registration changes under `docs/TEST_STRATEGY.md`. Ordinary live Viewer DOM entry and terminal movement were observed. Full live production Discovery stopped on HTTP 429. Live capture and save remain unverified.
- The delivery branch is `feat/championcross-free`, based on `c974d5d3`.

## Capture quality follow-up (2026-12-02)

- The preceding implementation saved `rendered_canvas_png`. A read-only
  draw-geometry probe on episode `9be2fa7797f29` observed two body slots whose
  844×1200 HTML Canvas sources were drawn over 891×1267 Viewer canvases.
  The draw used the full source rectangle and an identity transform.
  Image response bytes and Canvas pixels were outside the probe scope.
  The source Canvas observation does not establish a one-to-one original
  JPEG/PNG/WebP response.
- The site-local implementation snapshots only armed body slots after public
  free proof. Full-source draw and rendered pixel replay must agree for
  every slot in the active group. Verified source pixels save as lossless
  VP8L after exact RGBA round-trip, with source PNG on encoding failure.
  Incomplete proof uses the rendered PNG for the entire group. The runtime
  derives dimensions from each draw.
- Normal Viewer entry also emitted a current-episode same-origin read
  telemetry POST. Its observed request class is aborted before dispatch
  without marking the Viewer failed. Other episode writes stay fatal.
- All Championcross Unit and browser Integration files, Core feature tests,
  and packaging tests ran with `pytest -q -rs` and an isolated short temp
  root. **145 passed, 0 skipped**. Synthetic tests covered exact source
  pixels, mutable source reuse, whole-spread PNG fallback, VP8L Manifest
  and ZIP output, and the read telemetry guard. Changed-path Ruff passed
  and the global run reported the same two baseline ComicFUZ diagnostics.
  Live native save and original response-byte provenance remain unverified.

## Original JPEG feasibility (2026-12-02)

- Two normal shared Chrome/CDP loads of public free episode `9be2fa7797f29`
  returned HTTP 200 with exact free proof. The metadata probe matched image
  elements used upstream of the body Canvas to successful `image/jpeg`
  responses. It read response headers and draw geometry only. Request URLs,
  image bodies, Canvas pixels, and screenshots were not retained.
- In the geometry pass, the first three observed body slots used equal-size
  211×300 source and destination rectangles from 844×1200 JPEG images.
  Most draws moved the rectangle to a different position. None of the
  sampled rectangles was fully 8px-aligned. The observer accumulated draw
  history per Canvas, so its draw and URL counts do not prove individual page
  cardinality. The JPEG sampling factors were not inspected.
- The observed layout does not qualify for direct JPEG passthrough or the
  repository's whole-MCU coefficient permutation. Keep saving the verified
  844×1200 source Canvas as lossless WebP for this profile, using the existing
  native PNG and rendered PNG fallbacks. No production changes were needed
  for this investigation. Original-image or live capture/save verification
  on other episodes remains open. Test suites were not rerun for the
  documentation-only follow-up.

## Discovery pacing and Batch verification follow-up (2026-12-02)

- The previous 429 occurred within one Work, on range `/4`. Before this
  follow-up Championcross used a 5s inter-Work delay in `crawler.yaml` and a
  separate 2.5s adapter delay before each range GET. Hanayume uses 10s / 2.5s,
  Younganimal 5s / 3s. The follow-up matches Hanayume's 10s inter-Work
  setting and Younganimal's 3s per-range wait. Page turns remain 1.5s and
  Batch candidate intervals remain 5s, matching both adapters.
- Verification uses the canonical Work for episode `9be2fa7797f29` and a
  dedicated Watchlist and Catalog. Live scope covers full Discovery, Batch
  planning, and supported free Viewer navigation without image readback or
  saves, limited to two episodes. The CLI Batch archive and Catalog completion
  path uses three synthetic episodes. The AccessGuard stops the live run on
  a new access restriction.
- Live CLI Full Discovery with the proposed 3s delay set in the verification
  process exhausted the listing and committed 190 sources. The Work root and
  ranges `/1`–`/7` each returned HTTP 200, including the former `/4` stop.
  Actual request-start intervals were 4.85–7.10s, including the page load
  and validation. Access counts were 10 free, 1 paid, 179 unknown and no
  confirmed quota in this Work. The isolated Batch Plan selected 10 direct
  free sources. Its read-only Viewer sample is `9be2fa7797f29` and
  `39dbff981cfce`. A single-Work run does not exercise the inter-Work setting.
- First read-only Viewer verification reproduced an RTL layout rejection on
  the supplied episode before body readback. Both episodes exposed the
  required horizontal RTL spread markers and additional ordinary UI flags.
  The second also exposed the previous-episode flag. After passing those
  exact flags in a diagnostic run, both Viewers stopped on an unexpected
  write. The supplied episode emitted a same-origin main-frame fetch POST
  to the exact current episode's `/readCompleted` path after its body slots.
  This request was aborted before dispatch. Production changes are scoped to
  the observed mode flags and that exact read-completion request class.
- The next read-only run reached the last-body/CI spread, where the public
  seek and slot order were correct, but the root acquired `mode-ci-page` and
  `mode-pr-page`. A bounded tail check of both free episodes additionally
  observed `mode-lastad-page` on the prelast-ad spread and a true END marker
  at the minimum seek. The compatibility change accepts these exact root
  flags and retains independent wrapper, geometry, body sequence, and END
  proofs.
- The final Viewer recheck used the patched production parser and navigation
  for both planned free sources. Episode `9be2fa7797f29` visited all 12 body
  slots and `39dbff981cfce` visited all 8, both reaching the verified END in
  desktop spread mode. The probe accounted for each slot using body identity
  and fresh free proof and disabled native pixel snapshots. It did not call
  the capture method or package real images. Batch archive verification on
  the real site remains unverified under the runbook's authorization rule.
  The isolated live Catalog and Viewer summary are under
  `output/championcross_experiment/pacing-mx5ub7dn/live`.
- Independent pacing review passed with BLOCKING 0. The reviewer ran 28
  runtime, pacing, CLI/GUI, and browser integration checks with zero skips.
  `note/00_core.md` and the Championcross site notes describe the separate
  inter-Work and range waits.
- The Lead's affected suites passed 79 Discovery, registration, settings and
  policy tests, and 92 Viewer, Core and packaging tests before the last
  supplemental mode change. Both runs had zero skips. The full suite was
  outside the selected scope for Championcross-local logic and scalar config.
- Independent Viewer reviews reported BLOCKING 0. Four focused cases verified
  witnessed and unexpected root modes and the exact telemetry abort paths.
  The final three late flags and the body/CI transition were rechecked in
  two focused cases. Both review runs had zero skips. Scoped Ruff passed.
- The isolated synthetic CLI run discovered 32 sources and planned 29 direct
  free candidates, with one quota, one paid, and one unknown source skipped.
  `batch run --limit 3` reached END on the three latest eligible fixture
  episodes. Catalog had three completed Items and three present Artifacts.
  All three ZIPs passed CRC checks and contained three VP8L WebP pages each.
  The fixture initially served the oldest candidate URLs, and was corrected
  to match the actual latest-first plan. The successful output and metrics
  are under `output/championcross_experiment/pacing-mx5ub7dn/synthetic-final`.
