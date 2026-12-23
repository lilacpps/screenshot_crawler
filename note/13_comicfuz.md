## Batch entry without Charge and five-extra viewer (2026-12-22)

Normal Batch run 45935 (Work409/chapter8649, ハナヤマタ) timed out in
initialization before saving any page. Its saved Work HTML has a complete
158-row listing and no Charge component. A bounded shared-CDP observation
confirmed the login presentation, exact target runtime chapter, empty rental
marker, amount 30, and no Charge. Header/account links alone remain neither
access evidence nor a reason to grant or deny an episode.

For `direct + work_ticket` revalidation, target-row hydration now checks the
existing route, native target, heading/runtime Work and chapter joins before
requiring Charge. It then runs the unchanged row-local access classifier.
Recognized current free/paid/quota rows take the existing typed no-action skip;
they do not open the target viewer or start a resource action. An unknown row
must still pass the unchanged strict rental snapshot, including the joined
Charge object, before a zero-cost viewer request. Consuming ticket entry keeps
its Charge readiness requirement. Neither timeout budgets nor retry policy
change. The synthetic CLI/Batch case verifies continuation to another Work.

An isolated production Runner check on the current shared session skipped
Work409/chapter8649 as `current_access_quota`, with one zero-cost Work preview,
zero target viewer requests and a `not_attempted` observation. To retrieve the
existing rental, the operator must restore the intended account in shared
Crawler Chrome. No operational Catalog, Watchlist, ticket history or archives
were changed. Evidence is `.tmp/cfz-batch-20261222/verified-242b4ecb/report.json`.
The preceding probe lacked the Batch access-attempt observer and therefore
reported an observer-configuration error; it did not exercise Batch completion.

Run 45729 (Work3140/chapter82267, SSSオフショット103) independently failed
the old manifest whitelist before saving pages. Anonymous shared-CDP evidence
confirmed exactly one blank-first body page, followed by five extras with roles
`linked, linked, linked, unlinked, linked`, then `googleAds` and `lastPage`.
Only this one-body/blank-first variant is added. Its groups are `(0,)` body,
then `(1,2)`, `(3,4)`, `(5,)` as AD. Each extra group must advance once in order
after complete body capture; a skipped/reordered group or early END fails
closed. Other five-extra body counts, opening modes and role orders remain
unsupported. Only body index 0 enters the output.

The isolated production Runner reached positive END with those three AD turns
and packaged one body PNG. ZIP CRC, member order and every member SHA-256
matched the in-memory pre-package manifest. The anonymous guard forwarded one
zero-cost target viewer exchange, two zero-cost Work previews and two last-page
metadata requests; ticket/point actions were blocked. The previous manual
role/turn probes blocked the last-page metadata endpoint and did not establish
END. The successful check allowed that read endpoint. Evidence and the archive
are in `.tmp/cfz-batch-20261222/verified-2a8e1f43/`; the operational failed Run
and pending Item remain preserved for normal subsequent execution.

CLI/configuration and output formats are unchanged. The associated Unit and
local Chromium regressions cover missing Charge, strict rental/consuming-entry
boundaries, exact five-extra role and opening restrictions, ordered advancement,
body-only packaging and rejection of early END. Repository-wide Ruff currently
reports two unrelated existing DTZ001 findings in Manga Park; changed files pass.
The affected ComicFUZ adapter/discovery/work-ticket/policy Unit and four local
Chromium Integration files passed 426 cases with zero skips. The final adapter
Unit and targeted Batch regressions passed 27 cases with zero skips after the
last defensive guard edit. `git diff --check` passes. Full repository pytest
and separate Research/Probe suites were not run for this site-local change;
authenticated rental capture remains unverified until the account is restored.

## quota候補の公開無料化からの自動復旧（2026-12-09）

Adapterの既存の肯定的な「対象話が操作前から読める」判定は、共通Batchへ
`refresh_discovery=True` を通知する。通常のunavailable、identity不一致、timeout、
UNKNOWN、残数切れでは通知しない。元Page/borrowed guardが終了してから同じ登録keyを
Full Discoveryし、元の同一Sourceがavailable/freeへ変わった場合だけ、同じWork・key・
requested resourceの別quota候補を再計画する。元のスキップ枠に最大1候補を使い、
元話のentry replay、他resourceへの切替、grant-onlyでの公開無料話captureは行わない。
Policy/cooldown/stock resolver/消費確認は既存の経路で再評価する。

自動Fullは1 site・1 Batch run全体で最大3回、同一Workは最大1回。
全resource passで予算を共有し、失敗・中止でも返却しない。完全な同期でもfree化を
確認できなければ、そのrunでは同じsiteの追加自動Discoveryを止める。
不完全同期、access拒否、所有不一致、消費不明は停止する。CLI flagは追加せず、
ログにFull開始・結果・上限/無変化によるskipを記録する。詳細は [Core note](00_core.md)。
変更は人工Unit/Integrationで確認し、この共通復旧のための新たな実サイト権利消費は行わない。
既存の通常閲覧や既存grantの非消費captureは維持する。

## Common Batch retry boundary (2026-11-22)

Normal CLI/GUI Batch can retry an eligible acquisition timeout once on a fresh
Page/Adapter, using the same target and freshly validated non-consuming direct
access. If both attempts end in eligible acquisition timeouts, both Pages close,
and both CrawlRun failures are saved, the Item remains pending and later
candidates can run. AccessGuard rejection, UNKNOWN/proof/guard
errors, cancellation, output/Catalog failures and grant-only never retry. New quota
intent cannot replay; only confirmed observed consumption with a persisted grant
can authorize direct recovery. First-attempt diagnostics/history remain; final
candidate counts and --limit count once. See [shared current behavior](00_core.md#normal-batch-single-retry-2026-11-22).
Adapter navigation/capture proof is unchanged. Local synthetic/browser coverage
is available; no new real-site retry verification was performed.

For a non-consuming direct `UnknownPageStateError`, normal Batch may skip the
episode for the current run after recording the failure and closing the Page.
The current route must identify the selected chapter and show a loaded image
from its body inventory. Visible access prompts or a blocked rental flow stop Batch.
This check is covered by a local browser fixture.

## Discovery target pacing (2026-11-13)

CLI/GUI Discover uses shared `discovery_inter_target_delay_ms` (3000 ms in
the root YAML) after this target closes, only before another target starts.
The first/single/final target adds no delay; site changes retain the previous
site setting. Existing listing-page waits remain independent. See
[shared runtime details](00_core.md#phase-1-runtime-settings--pacing).
Synthetic CLI/worker ordering is verified; live timing is unverified.

## Read-only complete-list preview (2026-11-29)

The Watchlist and Work editors can temporarily fetch all episode names from a
public `/manga/<id>` document, including rows outside the saved scope. The
existing `?position=thumbnail` entry resolves to that canonical document for
the fetch. The adapter checks the canonical URL, Next.js route and native Work
ID, then parses nonempty chapter groups in their supplied newest-first order.
It rejects duplicate chapter IDs, malformed groups and unrecognized listing
shapes. Rows use `<work_id>:<chapter_id>` and full-list positions. The preview
describes the currently served list. Access stays `unknown` until normal
Discovery reads the rendered rows. The editor supports nonempty contiguous
ranges and open ends. Individual exclusions fail closed because ComicFUZ has
no same-observation exclusion replay.

The dedicated Page uses the existing document guard to block scripts,
redirects and other requests. Preview does not start the frontend's viewer
bootstrap or write the Catalog or Watchlist. Normal Discovery keeps its
existing hydrated listing, access and bounded-scope checks.

Shared-CDP live verification returned 158, 34 and 242 rows for Work409,
Work1970 and Work3140 respectively, with one successful Work document GET
per preview and no POST. The Work1970 ordered IDs and positions exactly
matched all 34 rows from the prior isolated normal Discovery. The current
public frontend maps the native group/row arrays directly into the list and
has no paging branch in that projection. There is no independent declared
total in the sampled Work documents. A guarded hydration check confirmed that
the public Work page tried the viewer API when scripts were enabled, which is
why the preview keeps scripts disabled.

The related Unit and local Chromium selections passed 301 tests with zero
skips. The ComicFUZ policy tests explicitly remove timezone information from
their inputs when checking that the planning clock and ticket consumption
timestamp require a timezone. Repository-wide Ruff and `git diff --check` pass.

## Relative rentals after rediscovery (2026-11-30)

Normal Discovery stores `unknown` when the rendered row combines `無料`
with a relative rental marker. For an available source with an exact-format
native work/chapter ID, a timezone-aware `quota_started_at` at or before now,
and no finite grant, ComicFUZ Site Policy schedules the existing `direct` +
`work_ticket` revalidation for both `quota` and `unknown`. Both GUI inventory
and normal `batch plan` reflect that candidate from the existing Catalog and
Watchlist. This also covers a Full Discovery after a `discovery_scope` edit.

The direct path confirms the live target rental and the zero-cost viewer
exchange before capture. An `unknown` source stays ineligible for a consuming
or grant-only pass. A relative countdown does not create a finite expiry. An
`unknown` source without usable history remains in 要確認. The change requires
no Catalog rewrite or rediscovery for existing `unknown` rows with usable
history.

The local Chromium regression changes the Watchlist scope, runs Full Discovery,
checks inventory and both Batch plans, then captures through END and verifies
the ZIP with exactly one zero-cost viewer request. The live Catalog is checked
read-only for the affected Work1906/51507 and Work2430/36231 candidates. This
policy change was not exercised in a new live viewer or ticket attempt.
The related Unit and local Chromium tests passed 510 cases with zero skips.

## Watchlist URL registration hook (Stage 06A, 2026-11-03)

Work entry and exact position=thumbnail hint; work identity.
Strict new-entry URL validation is supplied by registration/resolver.py and the
site-owned pure hook. Existing Discovery input, capture and access semantics
are unchanged. Title is unknown unless independently observed; no identity is
inferred from a label. Optional exact-work document observation requires matching
canonical, unique `__NEXT_DATA__` page `/manga/[mangaId]`/query.mangaId and
unique og:title equal to document.title. Redirects/subresources/POSTs are blocked.
Viewer-to-work conversion remains unsupported. One-work shared-CDP live check
passed for work 1970 (城下町のダンデライオン), 2026-11-03 05:54 JST; no reader,
Discovery, Catalog/Watchlist/ZIP write or resource operation occurred.
Complete-list preview uses the separate public chapter-group check above.
The registration Page is dedicated and its restrictive route remains through
caller cleanup until Page close, including error/delayed-script paths. It is
never reused for reading or Discovery; shared browser/context routing is untouched.
Final Page-lifetime guard live recheck on the same work1970 passed at
2026-11-03 07:43 JST: title and pure validation accepted; one document GET only.


Registration document observation now replaces response CSP with script-src
'none', object-src 'none', worker-src 'none' and form-action 'none'. This blocks
inline viewer bootstrap as well as external scripts, while inert JSON and static
metadata stay readable. The route guard remains installed until dedicated Page
close; lifecycle tests inject timers via Page.evaluate independently of CSP.
This affects metadata observation only, never ordinary Discovery/capture Pages.
Zeblack's fixed public metadata API does not navigate an HTML Page.


CSP-guard live regression passed on the same previously verified Work at
2026-11-03 08:20 JST: title and pure resolution validation accepted; one
work/listing GET only. Evidence: coverage-followup-other-four-live.json.

# 13. ComicFUZ 現行実装ノート

## Work Ticket current status (2026-11-25; Phases 01-04 PASS; Final Gate 04 Reviewer BLOCKING=0; three confirmed uses, two potential uses)

Latest Phase 04 accounting: Work3152 run4 and Work3342 run5 remain unknown/potential (one each; aggregate 2). Work3500 run6, Work3315 run12 and Work1970 run15 are three confirmed uses. Run6 recorded `2026-11-24T17:11:33.940579+09:00` without finite expiry. Run12 for Work3315:66009 has a persisted positive marker/source/work-ledger state, then failed before capture at `ComicFUZ first-party work or episode metadata differs from the free listing row`; preserve it and do not retry. Run15 for Work1970:74891 recorded `2026-11-25T06:11:00.447399+09:00`, matching Source 387 and Work 6 ledger, with `access_granted_until=NULL`; its same-Page normal capture reached positive END/ZIP/Completed. The relative rental `残り3日` is not an absolute expiry. Work3500 run10 and Work3315 run14 completed non-consuming direct capture; Work3152 run11 completed a genuine free capture. Work3667 remains quarantined. Preserve all runs and unknown history; no further ticket action is authorized.

The run9 bounded native role probe observed the exact UUL tail `[unlinked_extra, unlinked_extra, linked_extra, google_ads, last_page]` after body indices 0-11. Those four role samples did not capture page-turn groups. Run10 actual normal direct capture and independent archive audit verified the blank-first `(11 body, 12 unlinked extra) -> (13 unlinked extra, 14 linked extra) -> END` alignment. The nonblank final-body-only `(10,11) -> (12,13) -> (14) -> END` alignment remains synthetic-only. The adapter supports the exact UUL tail without reindexing body pages; initial restore has a narrow allowance only for the exact UUL group while uninitialized and with no capture history. Capture, identity, advancement and END retain their normal history checks. Independent review passed with BLOCKING=0.

The inventory Result field is a display-only projection: it strips the prefix only for the exact versioned confirmation marker with a valid timezone-aware ISO timestamp and separator, then retains the entire original reason suffix. Unknown/malformed marker strings remain raw. The stored Catalog `stop_reason` is unchanged.

The same-day Work3500 grant-only local skip was separately run with Page creation, `goto`, and network access guarded before the original methods. It returned `work_ticket_daily_reset` and `2026-11-25T00:00:00+09:00`; the isolated Catalog and run history were unchanged. Grant-only received 79 natural image HTTP requests, but read/saved image bodies, ZIPs, and Artifacts were zero. The live response's independent native metadata projection was not retained, so no details are inferred from it. Exact artifacts and the initial non-invoked preflight attempt are in the [Phase 04 progress ledger](../runbooks/comicfuz-work-ticket/PROGRESS.md#phase-04-work3500-grant-only-and-same-day-local-skip-2026-11-24-one-confirmed-use-stop).

Phase 04 A adds a fail-closed same-operation path for the observed relative rental marker `残り2日`: a positive matched ticket response and fresh exact-target React state must agree on the same relative marker and complete zero-point metadata. This marker permits only the current entry; it is not converted to an absolute expiry and does not create a future source grant. A separate non-consuming Work3342 snapshot saw the raw marker; a bounded Work3500 scalar probe confirmed SSR has an own typed amount 30 with no type field while row and runtime share the exact Chapter and point objects whose generated amount/type are known zero. The separate probe is not run5 response proof. Phase 04 A passed independent synthetic review. Run4/run5 remain untouched and no ticket action occurred during these probes. Detailed evidence and sanitizer boundaries are in the work-ticket progress ledger.

Phase 04 B introduced the non-consuming direct revalidation now used for a selected Catalog `quota` or `unknown` source with a recorded quota timestamp and no finite source grant. The timestamp is only a planning hint. The adapter revalidates the selected current Work row and exact chapter-native relative rental, then requires one strict `useTicket=false` viewer response with both point amounts zero before existing capture/END. Work3500 run10 completed the normal direct path through END/ZIP/Completed with the source quota timestamp and Work resource ledger unchanged and no source grant. The B-only `rental_listing` snapshot requires identical row/runtime Chapter and point objects, typed runtime zero, and own nonnegative SSR target amount (its meaning remains unknown and it is not current price or rights authority). This B snapshot requires an observed exact pair of row base and already-viewed classes, with an optional literal root `false`. Mixed pairs, extra root classes, descendant `false`, and unfamiliar price or access markers fail closed. Availability may be true or false independently of an active rental. Historical failures: runs7-9 failed closed before completion; run10 is the successful B capture. Work3152 run4 and Work3342 run5 remain unknown/potential, and Work3667 remains quarantined.

The accepted row-root pairs are `Chapter_chapter__wJPBe` with `Chapter_chapter__alreadyViewed__BYLMn` and `Chapter_chapter__yBHGE` with `Chapter_chapter__alreadyViewed__n_0yI`. The B-only recovery badge accepts either `Charge_charge__JSGmu` or `Charge_charge__ZMeYL` paired with literal `undefined`. It still requires matching native recovery state, visible label, and icon. Saved Batch diagnostics from 18:32 and 18:34 JST on 2026-11-25 showed the updated row pair with root `false`, `無料`, and `残り2日` and the updated badge for Work409/chapter2920 (item 57016, source 57323). The browser-backed Batch fixture reaches END and packages the archive with both updated class checks. Separate browser cases cover the previous row pair and reject a mixed pair.

For the same target, a live observation recorded the zero-cost viewer request 9 ms after `DOMContentLoaded`. The direct rental route guard now stays active after that event while awaiting its one matched request and response within the existing 15-second response budget. Missing, conflicting, or consuming requests fail closed. The Batch browser fixture sends the matched request after page load to cover this timing.

Work1906/chapter51450 (item 57770, source 58077) reached the canonical viewer
with HTTP 200 and populated Next.js data, then failed before saving any pages
in normal Batch metric run `5e2c52a0873e4564aaaf86c8fa00abb8`. The old
readiness check could pass with one matching React object even if other
same-work objects were still present when the strict snapshot ran. A local
Chromium fixture with two such objects reproduced the reported
`viewer_work_data_missing_or_ambiguous` error. The saved production HTML
does not retain the React references at the failing poll, so the actual count
and duration of the gap are unverified.

After the matched zero-cost response, direct rental now polls the strict
snapshot in the existing 15-second readiness window. One evaluation checks
the exact viewer URL, the populated or exact-empty Next.js shell, one same-work
runtime object, and one exact chapter. The returned fields still have to agree
with the current listing and matched response. If the runtime state remains
ambiguous, the adapter stops before capture. The local browser fixture verifies
END after the ambiguity clears and a bounded stop when it persists, with one
zero-cost request and zero ticket consumption in both cases. The authenticated
live replay was blocked by automatic approval review due to potential ticket
consumption. All 392 ComicFUZ Unit and local browser Integration cases passed
with zero skips. Changed Python files passed Ruff. Repository-wide Ruff
reports two existing `DTZ001` findings in ComicFUZ policy tests. Full pytest
and Research tests were outside this site-local change.

Work409/chapter2920 has a nonblank first spread and an odd contiguous body prefix followed by two linked extras, `google_ads`, and `last_page`. The live turns reached body indices 0–9 in pairs, then (10 body, 11 linked extra), (12 linked extra), and positive END. The final standalone linked extra may advance once after the expected mixed spread and complete body capture. END requires that advance. The live direct Runner and packager saved 11 body PNGs through END. The isolated verification ZIP matched the manifest entry order and every page hash, with CRC valid and no ticket consumption. Work409/chapter2919 verifies the blank-first alignment of this tail in the public-free path below.


The current synthetic route contract accepts only the exact canonical target
viewer path or the exact same path with the sole query `ticket=true`. It rejects
Work paths, wrong chapters, any other/extra query, empty query or fragment
delimiters, explicit ports, credentials, and alternate schemes. The controller
precheck, final navigation wait, native viewer snapshot, and adapter reader
identity share this predicate. The first fixed route-failure reason is retained
if a later route error occurs. Normal Batch and grant-only synthetic E2E cover
both URL forms; the canonical positive branch performs a hard document
navigation and makes one viewer API request from the new document. At that
route-contract checkpoint, the live modal CTA had not been clicked, so this
verified implementation behavior only, not the real CTA route or ticket
response. These tests caused no additional live action; at that time run4 was
unknown/potential use 1. The focused URL unit group passed
26 cases, the ticket-controller browser group passed 63, and the normal/grant-
only adapter E2E selection passed 4 (103 deselected, 0 skipped). Scoped Ruff,
`py_compile`, and `git diff --check` passed. Independent review passed 39
selected synthetic cases in total (including five hard-navigation/Work-replan
cases), 0 skipped, BLOCKING=0; the affected Adapter Unit selection passed 9.

Discovery recognizes an exact visible row-local `無料` marker as `free`, a
single visible price slot containing the observed public gold/silver icon alt
and matching static asset as `paid`, and a fully hydrated, joined row whose
price/access region is genuinely empty as `quota`. Unknown, hidden, incomplete,
conflicting, duplicate, or unfamiliar rights markers stay `unknown`. The
classifier does not use first-party `pointConsumption` or `badge` fields.

ComicFUZ Site Policy currently admits only `work_ticket` for quota, uses Work
scope and a one-candidate-per-Work limit, and computes retry at the next
00:00 JST boundary; the generic `work_ticket_cooldown_hours` value is ignored.
Free remains direct. A source-level active episode grant is also direct and
non-consuming, independently of the Work daily reset; a grant expiring exactly
at the current time is not active. Normal Batch and explicit grant-only both
have a site-local quota entry path. Quota entry uses the one Catalog-selected
chapter's regular work page, exact row selection, and its single visible
`チャージで読む` modal action. It does not rerun full-list
Discovery, inspect another episode, or invent a ticket deep link. A confirmed
grant is read directly on the canonical viewer route. Premium Ticket, coin,
medal, and paid paths remain unsupported.

Shared Planner and Executor call the site-owned unresolved-quota-history hook.
Running attempts and untrustworthy quota history hold that Work. A well-formed
failed quota run with unknown consumption stays in history and allows a later
invocation, even on the same JST day, to run the ordinary live preflight. The
adapter skips the Work before the CTA if the target is already usable, the
charge is unavailable, or the live listing and ticket state cannot be confirmed
(`ticket_preflight_state_unconfirmed`). A possible debit still stops the
current attempt when its result is unknown. Confirmed consumption with exact
candidate/source/work/target binding writes a versioned confirmation marker to
the existing CrawlRun `stop_reason` and drives the daily cooldown. A later
capture failure retains that proof. Retry timestamps in inventory
are shown only while strictly in the future. Phase 02 tests and live evidence
passed independent review with BLOCKING=0. Gate03 also passed independent
synthetic review with BLOCKING=0. Phase 04's first isolated preflight found that
the actual listing exposes work charge state through a shared runtime
`webMangaViewerData` object, while the Charge component's direct props contain
only availability and label presentation. The adapter now joins the exact
runtime chapter through the same object referenced by the heading and Charge
component, and rejects missing, duplicated, mismatched, or separate messages.
The initial synthetic adapter timeout was caused by a duplicate global
`webMangaViewerData` declaration in listing/viewer fixture scripts; the listing
fixture is now IIFE-scoped. The first isolated `3667:76588` grant-only CLI run
failed inside `observe_target_row`'s `_snapshot` at the list-container lookup
before strict access classification, modal, controller, or charge action: the
visible list had not hydrated by the immediate snapshot. A bounded diagnostic
observed zero matching containers just after DOMContentLoaded and one visible
container with 25 headings 1.2 seconds later. The adapter now waits up to its
existing bounded timeout for the selected list/heading and known runtime
message to attach; already observed route, duplicate-container, SSR work/target,
or runtime identity/count/target contradictions fail immediately. Full chapter
ID-order comparison remains in the subsequent strict snapshot. Strict access
classification and ticket proof checks are unchanged. Synthetic tests cover
DOM+runtime delay, runtime-only delay, timeout without action, duplicate
containers, and invalid runtime data before Charge mounts; delayed-list normal
Batch, grant-only, and unavailable-work replan pass. Independent readiness
review reports BLOCKING=0. The isolated attempt left one failed pre-action
`DiscoveryIncompleteError` CrawlRun in `%TEMP%/cfzgt1/catalog.sqlite`; its item
is pending and source/resource/grant/artifact state is empty. Preserve this
run and keep work 3667 quarantined; do not retry it. The attempt consumed zero
tickets. Work 3152's first grant-only attempt ended with the typed
`target_ticket_modal_not_exact` no-action sentinel. After the modal-scope
correction passed review, one Lead-authorized reattempt (CrawlRun 3) ended with
the same pre-click no-action reason. A passive Page observer recorded one
canonical viewer endpoint POST/200, but its body was rejected by the strict
request decoder as unknown; chapter/useTicket/point flags were not established
and the event is not classified as a consuming request. The post-run Catalog has
no Work 3152 quota start, grant expiry, resource state, or Artifact; the Item
remains pending and the previous runs are unchanged. The separate non-consuming
probe observed the exact native available state and modal without clicking the
CTA. That sentence described the earlier checkpoint; later Lead-authorized non-consuming probes and the current stop state are recorded below and in the Phase 04 ledger.

Current Phase 04 modal scope is based on the observed visible
`div[class*="Dialog_modal__"]` root. The target title is a unique exact
`p[class*="Dialog_chapter__mainText__"]`; the CTA is a unique exact visible
anchor inside that root. The unique ticket amount is a direct-text `1` in
`p[class*="Dialog_items__amount__"]`; visible unknown/extra price markers,
other access controls, duplicate title/dialog/amount, or disabled CTA fail
closed. The root contains the target title, CTA, price, Cancel, app, and comments
controls while the parent body wrapper also contains the same-label background
chapter `h3`. Read validation, trusted-click arming, and final CTA locator use
this same modal scope and visible-state contract. Native consumption proof,
zero-point request validation, route guard, and one-click latch were unchanged.
The public `5061` asset (32,022 bytes, SHA-256
`81b37aa63715952b699341c36226472198b088ed7613a14c2bc8fb07395d267c`) was
fetched without credentials or referrer and its bounded excerpt records the
Dialog control CSS mapping, not a saved Dialog JSX caller. Real post-consumption
request flags and grant expiry remain unverified. The isolated 3152 attempt and
modal probe each observed an endpoint POST/200 event with flags unrecorded; do
not interpret those events as a ticket charge or claim endpoint HTTP count zero.

After the no-action CrawlRun 3, one bounded non-consuming modal diagnosis
found the exact false gate: the visible Dialog contains an exact app-caption
anchor with an empty class and an exact app-caption button with the observed
`Dialog_appflow__button__` prefix. The previous inspector expected only the
button, so `allowedControls.app` is 2 and `allowedControlShapes.app` is false.
The exact target title, charge CTA, ticket amount, Cancel/comments controls,
unknown-control count, native state, and unchanged-before/after state all pass.
The probe clicked only the target row; charge and other control clicks were 0.
The shared inspector now accepts exactly that observed app-caption pair: one
classless `A` and one `BUTTON` with the known
`Dialog_appflow__button__` prefix. It rejects third app controls, unfamiliar A/B
classes, unknown role-button tags, and unknown captions; it does not assume a
containment relationship. The same inspector still gates reading, trusted-click
arming, and final CTA selection; all ticket/native/API/price guards remain
unchanged. The corrected synthetic controller browser module passed 57 cases, the
affected ComicFUZ Unit group passed 64 cases, and the normal/grant-only/
unavailable-work E2E selection passed 3. Scoped Ruff, compile, and diff checks
passed. Independent review covered 17 modal cases and 3 adapter E2E cases
(20 passed, 142 deselected, 0 skipped), BLOCKING=0. This is synthetic
verification only; no live CTA or additional CLI attempt was made. The sanitized
modal diagnostic is in the Phase 04 ledger.

The public first-party client binds `/v1/web_manga_viewer_2` to
`WebMangaViewer2Request` and `WebMangaViewer2Response`; the similarly named
legacy `/v1/manga_viewer` message is not the endpoint contract. Request fields
are deviceInfo=1, useTicket=2, consumePoint=3, chapterId=4, and
chapterArgument=5. Ticket requests require exact chapter/work identity,
BROWSER device, an explicit true `useTicket`, and zero free/paid points.
Response fields include viewerData=2, chapter groups=5, manga=11, and current
chapterId=12. Manga fields 1/12/13/18 carry mangaId/isTicketAvailable/
isChargeNeeded/chargeStatus; Chapter fields 1/5/10 carry chapterId/
pointConsumption/endOfRentalPeriod. The viewer's bound client decodes that
response and supplies the resulting `E.data` as
`webMangaViewerData` to the same component.
The sanitized public asset names, byte counts, SHA-256 values, binding excerpt,
and native field map are recorded in
`runbooks/comicfuz-work-ticket/PROGRESS.md` and the local evidence artifact
`.tmp/comicfuz-work-ticket/evidence/public-bundle-provenance.json`.
The listing Charge presentation/dataflow was also checked against the sanitized
public bundle evidence `phase04-charge-source-provenance-3667.json`; the
same-object runtime chapter projection for `3667:76588` is in
`phase04-runtime-chapter-projection-76588.json`. The runtime chapter is the
authority for point type and rental defaults because SSR omits them; SSR values
are not completed from assumptions. These bounded live reads did not click the
charge control or open a viewer for the quota target.

The controller records consumption only after the exact same-Page main-frame
ticket request returns HTTP 200 on the same JST date and its exact native
response positively shows ticket availability true→false, charge-needed true,
and the precise `0時に回復!` recovery text for the same work/chapter. The
request start time is the observed `consumed_at`; no server consumed timestamp
was found. A future aware expiry is stored only if the response and fresh React
projection agree. If consumption is proven but route/readiness/expiry later
fails, the consumed resource is retained with unknown expiry and cannot be
retried. A Work attempt stays unknown when the controller has neither
consumption proof nor a conclusive no-action result. No fixed 72-hour expiry
is used.

The endpoint route is limited to the known API host/path and rejects noncanonical
scheme, port, credentials, query, fragment, path, or method before forwarding.
The bounded response read validates declared Content-Length and uses the
remaining action deadline, with a two-megabyte post-read cap. Once the operation
is terminal, both in-flight handlers and later same-Page ticket POSTs abort
before forwarding. A typed no-action result, including the exact viewer 404
with no ticket request forwarded, remains eligible for Batch replanning. Its
strict CrawlRun evidence accepts the executor's pre-initialization
`page_count=None` or exact zero pages. `configure_run()`
resets the previous entry proof while retaining the new target identity,
existing-grant context and observers. Fresh expiry is checked again immediately
before grant commit; if it expired while waiting for viewer state, consumption
remains confirmed with expiry absent.

A bounded free-viewer probe on work 3667/chapter 76561, using canonical viewer
URL without a ticket query, observed `webMangaViewerData.manga` and `.chapters`
in React props. The generated Manga prototype defaults are
`isTicketAvailable=false`, `isChargeNeeded=false`, `chargeStatus=""`; Chapter
`endOfRentalPeriod` has an inherited empty default. `isRead` is not used as an
access predicate. The default interpretation is restricted to this observed
generated-message shape; a missing or plain empty object stays unknown. No image
body or ticket response was read during that probe. Live consume response
values, server time and a real grant expiry remain unverified. Gate03 passed
independent review. The bounded Phase 04 readiness review also passed with
BLOCKING=0; synthetic tests cover delayed DOM/runtime, runtime-only delay,
timeout without action, duplicate-container rejection and known runtime
contradictions. One isolated CLI attempt on `3667:76588` failed before row
observation or charge action with `DiscoveryIncompleteError`; the failed
CrawlRun remains in the isolated Catalog and work 3667 is quarantined. A
read-only DOM count observed zero matching containers immediately after
DOMContentLoaded and one visible container with 25 headings 1.2 seconds later.
The adapter now has a bounded presence wait before its unchanged strict
snapshot. The attempt consumed zero tickets; sanitized metrics and diagnostic
artifact paths are documented in `runbooks/comicfuz-work-ticket/PROGRESS.md`.
This described an earlier checkpoint. Later free-only observations and the current ticket stop state are recorded above and in the Phase 04 progress file. Full suite history and live-audit boundaries remain in that progress file.


### Phase 04 non-consuming sequence evidence (2026-11-24)

- Run4's exact allowlisted reason is `ticket_request_or_response_missing`. Its single decoded target request used `useTicket=true` with both point fields zero; the response status was not observed. The metrics API status=200 record is not attributed to that request. Treat this as unknown/potential consumption 1; DB absence of a grant/resource row is not a no-consumption proof. Do not retry the quota target or rewrite the run.
- Current Work3152 availability/rental state was read on a separate non-consuming Page. Availability remained true with the recognized charge presentation; rental was the known inherited empty default. This current snapshot does not negate a possible earlier consumption.
- A free-only probe on Work3152 used one canonical Work navigation and the nine Catalog-known free sources as the full candidate set. The normal bootstrap was decoded as false/zero cost with `chapterId` omitted and `chapterArgument` present, on the Work main frame, HTTP 200. Only selected source `3152:40956` was row-clicked after exact live `free` classification, native/runtime identity/order join, and known runtime point type/amount defaults of zero. Its UI `isReading` prop was false; source `3152:40905` was the one candidate with `isReading=true`. The UI click navigated to the canonical viewer route before one main-frame `useTicket=false`, point-zero request. No Dialog appeared; no charge CTA or other row was clicked. The viewer request's response status was not captured, so the free-path observation proves route order but not response success.
- For `3667:76561`, an earlier over-broad diagnostic guard aborted two unrecognized Work-page bootstrap requests before hydration and no row was selected. Its readiness failure may have resulted from the diagnostic abort. A follow-up Work3152 free probe passed the ordinary zero-cost bootstrap before installing a strict zero-envelope guard after free proof.
- A diagnostic-only envelope parser passed 3 synthetic acceptance and 11 rejection cases. Production ticket decoding remains unchanged and strict. It retains `chapterId`/device omission as unknown and never treats `chapterArgument` as chapter or resource authority.
- A quota-row route probe used one Work3152 navigation and one `46873` row selection. Native state matched strict quota preconditions. The unique React chapter prop exposed `onSelect`, while `isReading` was absent; it was not interpreted as false. The user-authorized non-consuming row selection opened an exact Dialog with one enabled charge CTA, one direct price `1`, matching target title and only known controls. The page remained on the Work route; the guarded interval forwarded and blocked zero viewer API requests. CTA and other-control clicks were zero.
- The visible modal CTA anchor classified as the Work route with no `ticket`, `free`, `paid`, or `chapterId` query; no `href`/`as` props appeared among its React fiber ancestors. Public `5061` and viewer-route assets were fetched without credentials or referrer and stored only as SHA-256, size, and bounded sanitized excerpts. The generic `chapter` ticket branch excerpt is not bound to the modal CTA. The exact CTA navigation/request order remains unknown. No raw URL/query, headers, request/response body, image body, or Catalog data was saved. Sanitized artifact: `.tmp/comicfuz-work-ticket/evidence/phase04-ticket-link-route-3152-46873.json`; metadata scan found none of the prohibited raw fields.
- Evidence is sanitized under `.tmp/comicfuz-work-ticket/evidence/phase04-free-transition-3667-76561.json`, `.tmp/comicfuz-work-ticket/evidence/phase04-3152-and-3667-nonconsume-diagnostics.json`, and `.tmp/comicfuz-work-ticket/evidence/phase04-ticket-link-route-3152-46873.json`. These probes did not read/save image bodies, invoke paid/premium/ticket controls, write Catalog state, or resolve the run4 outcome. At that checkpoint, no further ticket or site action was authorized without a new Lead instruction; later run4/run5 outcomes and the current stop state are summarized at the start of this note and in the progress ledger.

## Login-independent public-free access (2026-11-22)

Discovery and public-free capture work with the existing shared-Chrome session
whether logged in or anonymous. Neither path requires `/account/signin` nor
rejects sign-out/my-page links. The old anonymous-only gate rejected the user's
logged-in work 3140 before any records were emitted: the initial server-rendered
sign-in link disappeared during hydration and the settled header showed
`/mypage`. Login-header changes are unrelated to work/chapter identity.

Access classification uses a visible exact row-local `無料` marker for `free`,
recognized S/G icons in the visible price slot for `paid`, and only a fully
hydrated, identity-joined row with a genuinely empty price/access region for
`quota`. Incomplete, hidden, conflicting or unfamiliar markers remain
`unknown`; login, account rights, rentals, stock and balances never independently
prove access. The existing direct/free capture adapter still validates the
complete same-work listing and exact target free row before reader navigation,
then binds native episode/title/page-role and visual-safety proofs. The separate
quota entry path validates only its selected exact target row and modal before
the one ticket action. No login/logout, Premium Ticket, coin, medal or paid
operation is added.

Live verification used the shared browser over CDP and a dedicated Page with an
isolated Catalog under `.tmp/comicfuz-login-20261122/`. The old code reproduced
the anonymous-state error with 0 observations; the corrected Full Discovery
completed with 241 records, and a repeat completed with 0 new / 241 known. A
separate temporary anonymous browser context on
the same remote browser showed the same 241 native rows and 241 exact free
markers, so the current count is not inferred from the logged-in user's rights.
The user's session and operational Catalog were preserved. This live check
opened only the work listing, not a reader or purchase/resource UI. A subsequent
signed-in normal Batch capture through positive END is verified for chapter
82123 as described below; nonfree rejection is covered synthetically.

Validation: all 118 affected ComicFUZ Unit/Integration cases passed in three
isolated invocations (48 Discovery/Unit + 1 route-drift + 69 other viewer cases),
with zero skips. The first combined run stopped progressing at the route-drift
case and was interrupted, so it is not counted as a successful run; that case
passed alone and the remaining viewer module passed separately. Targeted login
and identity checks had also passed (17 cases). `ruff check src tests` and scoped
`git diff --check` passed. Full repository pytest was omitted for this site-local
change; Research helper tests were omitted because no durable research code
changed. This was the verification selection for the initial login-state fix;
the subsequent Batch compatibility changes and verification are described next.

### Public-free client-rendered viewer (2026-11-25)

The failed normal Batch for Work409/chapter2919 (item 57017, source 57324) was public-free direct and used the canonical viewer. Its saved HTML contained one viewer Next.js script with empty `query` and `pageProps`, plus the target reader title. An earlier implementation admitted runtime metadata for this shell only with a confirmed quota entry.

For public-free `auto` and `direct`, the adapter binds the exact free row, work/chapter, and normalized episode label from the complete fresh listing to the Page that opens the canonical viewer. Runtime validation for the exact empty shell requires that public-free binding, the matched direct-rental binding described below, or the confirmed quota binding. The same React object, native work/chapter, chapter title and subtitle, page-role manifest, and visible reader title must agree. Initialization may wait for missing hydration within the existing deadline. The first valid runtime snapshot binds the reader document. The cached identity can be used only at verified END with the same entry and document, matching title, full body capture, and cleared terminal shells.

The two-linked-extra tail requires a contiguous prefix of at least three body pages. A blank-first odd or nonblank-first even body count fills the last body spread, so both linked extras form one separate spread. Live turns showed `(11, 12)` body and `(13, 14)` linked extras on Work409/chapter2919, and `(12, 13)` body and `(14, 15)` linked extras on Work474/chapter2622, each followed by positive END. With the opposite parity, the last body shares a spread with the first linked extra and the second linked extra appears alone. In both cases the exact extra group advances once after the complete body prefix is captured, before END is accepted. Browser-backed Batch fixtures exercise public-free empty SSR and existing-rental direct entry, verify the body-only archives, and reject END after a skipped extra pair. An unbound shell, mismatched runtime identity, and document replacement still fail closed.

An isolated post-fix live direct Runner and packager reached END for Work409/chapter2919 and saved 13 JPEGs with zero ticket consumption. The ZIP's member order, page hashes, and CRC matched the captured manifest. That live run received populated SSR. The empty shell is confirmed by the earlier saved failure and exercised through packaging in the browser-backed fixture.

### Public-free viewer HTTP 404 and home redirect (2026-11-25)

Normal Batch metrics for Work409/chapter2917 (item 57019, source 57326) recorded HTTP 404 on the exact viewer document and HTTP 200 on the site home document 78 ms later. The failing metadata read reported a destroyed execution context before any page was saved. A subsequent live run returned HTTP 200 on the same viewer and exposed the matching empty-SSR runtime identity.

After the existing fresh public-free listing check, the adapter reads the exact viewer document response at commit. On its first HTTP 404 it allows up to one second to observe the same site's exact home URL. That observed redirect permits one navigation retry to the same target within initialization. A static 404 or a second 404 yields the candidate skip reason `comicfuz_public_free_viewer_404`. The candidate remains pending for a later Batch. Other status or target mismatches fail closed. A successful navigation waits for DOM readiness and verifies the canonical route before reader metadata validation. The browser fixture verifies recovery, the bounded skip cases, and failure on unexpected redirects or HTTP status.

The isolated post-fix live Runner received HTTP 200 with populated SSR and packaged exactly 13 JPEG body pages through positive END. The ZIP order, hashes, and CRC matched the captured manifest, and ticket consumption was zero. The 404 recovery and skip branches were exercised with the browser fixture.

### Public-free viewer with four extra pages (2026-12-05)

Work3140/chapter82138 (IDOL×IDOL STORY！ 第101話, item 59884, source 60191)
failed during initial manifest validation with no saved pages in normal
Batch metric run `591f8f8a8b1241ed89cc5d8dad646dfa`. The site reader exposed
27 ordinary body images at indices 0–26, linked extras at 27 and 28, an unlinked
extra at 29, and a linked extra at 30, then `googleAds` and `lastPage`.
An anonymous shared-CDP observation of the canonical viewer using an isolated
browser context and zero-cost request observed the opening pair `(0,1)` and
the final sequence `(26,27) → (28,29) → (30,) → terminal panel`.

Work3140/chapter82264 (IDOL×IDOL STORY！ SSSオフショット102, item 62023,
source 62330) failed at the same validation stage with zero saved pages in run
`34aa21e0b18c4609ac7209c6ba2885f5`. The viewer reported a blank first spread
and exactly one body image. A shared-CDP observation in an anonymous context
confirmed the same four-extra role sequence with groups `(0,) → (1,2) →
(3,4) → terminal panel`.

The adapter accepts the observed blank-first layout with exactly one body page,
as well as the nonblank layout with an odd body prefix of at least three pages.
The mixed spread in the latter layout contributes only its body page. Both
layouts require the two extra-only groups to advance in order after full body
capture, followed by the same-episode END proof. Both use existing direct
crawl and Batch entry, CLI and output formats. Browser Batch regressions verify
CRC-valid body-only ZIPs, rejection of unverified opening layouts and no
Artifact when the final extra group is skipped.

The isolated post-fix production Runner for chapter82264 passed the fresh
free-listing check, advanced both extra groups and reached END. The ZIP has
one PNG matching the manifest page by SHA-256 and a valid CRC. The run admitted
one zero-cost target viewer request and two zero-cost Work preview requests.
Ticket and point consumption were zero. The sanitized report and ZIP are under
`.tmp/cfz-82264-20261205/verified-fee732cf/`. The operational Catalog and the
remaining Batch candidates were outside the run.

The 2026-12-05 change passed all 233 ComicFUZ adapter Unit and browser
Integration cases with zero skips, plus `ruff check src tests` and the scoped
diff check. Full repository and separate Research suites were outside this
site-local viewer change.

An isolated production direct Runner passed the fresh public-free listing
check, saved 27 PNGs in body order through positive END, and packaged a
27-entry ZIP with a valid CRC. The run forwarded a zero-cost target viewer
request after two zero-cost Work previews and consumed no ticket. The archive
and sanitized report are under `.tmp/cfz-82138-20261128-147341e3/`; the
operational Catalog and the rest of the Batch were outside the run.

The 2026-11-28 check for chapter82138 passed 12 adapter Unit cases and 43
affected browser Integration cases with zero skips.

### Work Ticket viewer preparation and HTTP 404

Normal quota Batch and `--grant-only work_ticket` (including the Work Ticket pass in `--grant-only all`) fetch the public Next.js viewer JSON once from the same Work Page after live quota preflight and before selecting the row. The GET uses the current listing's `__NEXT_DATA__.buildId` and the selected chapter ID. It omits credentials and rejects redirects. The response must be HTTP 200 JSON with the expected Next.js static-page marker and matching Work and chapter IDs. Missing, invalid, or timed-out data skips with `ticket_viewer_data_unconfirmed` before any ticket action. This GET prepares the site's viewer document cache. Ticket consumption still requires the trusted modal click and the existing target-bound request/response proof.

On 2026-11-29, both grant-only runs saw HTTP 404 on the canonical viewer document after the CTA for chapters 2924, 2801, 38327, 2621, and 51504. None recorded a post-click viewer API call. An anonymous HTTP check reproduced the five viewer document 404s. All five public JSON responses bound the selected Work/chapter, and each canonical viewer document subsequently returned HTTP 200. Two additional samples, 38306 and 51510, each returned two consecutive HTML 404 responses with `x-nextjs-cache: MISS`, followed by a public JSON 200/MISS and a canonical HTML 200/HIT.

The local Chromium fixtures reproduce the cold-document failure until the metadata GET and verify the normal quota and grant-only paths through their respective success results. They also verify that absent, redirected, or mismatched metadata leaves the Item pending before the modal. A non-consuming live check of the updated grant-only entry on Work409/chapter2924 observed the preparation GET 200, one native modal action, the canonical document 200, and the exact target ticket request. The probe blocked that request before network transmission. A real debit and confirmed grant after the change remain unverified.

The grant-only Batch for Work474/chapter2621 (item 57623, source 57930) logged `attempting`, then an HTTP 404 on the exact canonical viewer document and HTTP 200 on the site home about 0.2 seconds later. No viewer API response was recorded after `attempting`. The entry controller waited for the ticket response until the Runner interrupted `initialize_entry_only`. Catalog CrawlRun 31093 remains a failed attempt with unknown consumption, the Item pending, and no quota start or grant expiry on the source. The finished failure now permits a fresh live preflight in a subsequent invocation.

If the direct, canonical main-frame GET document still returns HTTP 404 after the trusted CTA click, the response can end entry if the route guard has admitted no consuming request and has seen no route failure. The response must be from outside a service worker. The controller closes the forwarding gate and records `not_attempted` with reason `ticket_viewer_document_404`. Batch skips the candidate and can continue the resource pass. The single-click latch and route guard stay in place on that Page. The skip writes no access grant, quota consumption, or Artifact, and the Item remains pending. A missing API result after possible forwarding is recorded as unknown and ends that attempt. The 404 alone does not determine whether ComicFUZ will serve the chapter on a later request.

The local Chromium Batch fixtures verify the 404 and home redirect with zero forwarded requests and preserve the unknown result after a forwarded request. A later invocation checks the current site state even after a same-day failure. Browser fixtures exercise unavailable, unconfirmed, and available preflight states, including continuation to another Work. A read-only live listing check found work 474 currently charged and chapter 2621 without a rental marker. A copy of the user's Catalog retaining run 31093 selected `474:2621` for grant-only and passed the Executor's local gate. Consuming live verification has not been run, and the historical Catalog entry is preserved.

### Existing rental with an even blank-first body prefix (2026-11-26)

Work474/chapter2618 (item 57626, source 57933) failed before capture during non-consuming direct rental revalidation. Its native manifest has 12 body images, linked extras at indices 12 and 13, then `google_ads` and `last_page`. Live page turns showed a single opening body page, the last mixed spread (11 body, 12 linked extra), standalone linked extra 13, and positive END. The adapter now accepts this even blank-first alignment with the same full body sequence and single final-extra advance requirements. A live isolated capture with populated SSR reached END and packed 12 body PNGs. The ZIP matched order, CRC, and the hashes of the captured files. Ticket consumption was zero.

The same existing rental also served the exact empty Next.js viewer shell during live investigation. After the existing matched `useTicket=false`, zero-point response, the readiness check accepts that exact shell and still requires the target runtime message and the existing rental/identity cross-checks. The reader can use empty-SSR runtime identity only with the same successful direct rental result, Page, target, title, and route guard, and with the existing document and END-cache checks. Browser-backed direct rental fixtures cover both populated and empty SSR through packaging with the 12-body alignment.

### Existing rental with an even nonblank-first body prefix (2026-11-30)

Work474/chapter2622 (item 57622, source 57929) opened through non-consuming `direct` / `work_ticket` rental revalidation. The former parity restriction rejected its populated viewer manifest before binding the body indices. The read-only Batch continuation check requires those indices to identify the visible body, so the original candidate error ended the Batch with zero saved pages.

The live reader showed `isFirstPageBlank=false`, body indices 0–13, linked extras 14–15, then `google_ads` and `last_page`. The adapter applies the two-linked-extra grouping rule above. The two extras advance together as AD after the last body spread. Skipping the extra spread fails END validation. An isolated BatchExecutor run on a copy of the Catalog and Watchlist reached END and recorded Completed. Its ZIP contains exactly 14 decodable PNG body pages. Manifest spread/part order, member hashes, ZIP CRC, Catalog Artifact hash and byte size all matched. Ticket consumption was zero, and source quota timestamps and the Work resource ledger were preserved.

## Work 3140 / chapter 82123 Batch compatibility (2026-11-22)

The reported item 56381 / source 56688 failed because Discovery normalized the
listing label to `第12巻 特典情報` while native `chapterMainName` contained an
ideographic space (`第12巻　特典情報`). Native main titles now use the same Python
`" ".join(value.split())` rule before comparing them with the bound listing
label. Work/chapter IDs, other characters/punctuation, subtitle binding and
rendered-title checks remain strict; no fuzzy matching or Unicode folding is
used. Synthetic title variants cover ordinary, ideographic and repeated mixed
whitespace; native main-title, work-ID and chapter-ID drift still fail closed.

The exact native manifest observed on this chapter has ordinary body indices
0-1, three extras 2-4 with link flags `(true,false,true)`, and `googleAds` /
`lastPage` slots 5-6. A sanitized runner probe showed a pending transition from
the captured final `(1,2)` spread toward extra-only `(3,4)`, with active rows
`[1,2,3]`: the old body and new unlinked extra were clipped, while linked extra
2 was ready. The existing body-to-body overlap wait is extended only for this
known three-extra shape on that path: all body indices must already be captured, the prior
group must be `(extra-1,extra)`, and no extra-tail advance may have occurred.
Only a contiguous duplicate-free subset of the exact prior/next group union,
with both groups represented and at least one not-ready row, can wait. Exact
native roles and dimensions remain bound, including `unlinked_extra`; ready
images retain their source/visual checks. The overlap is never captured.
That path retains its single extra-group turn, timeout, strict capture and
positive-END requirements. The alternate extra layout is described below. Synthetic cases cover both overlap
sizes, persistent transition failure, malformed roles, all-ready wide shapes,
unsafe ready pixels and descriptor dimension mismatch.

The logged-in no-next END panel also includes a second direct
`ChapterLastPage_lastpagetitle__*` block headed `チャージが回復した作品`.
The adapter now selects the existing positive recommendation block by its
expected `この作品を読んだあなたにおすすめ` heading before requiring uniqueness.
The three exact action labels, one matching viewer title, full captured body
prefix and cleared/matching inactive image shells remain mandatory. Duplicate
matching recommendation blocks, missing/hidden evidence and partial panels
still fail. No account section or action is clicked.

Normal CLI `batch run --limit 1 --max-pages 10` succeeded for the same failed
Catalog item/source using a SQLite backup, single-key Watchlist and dedicated
outputs under `.tmp/comicfuz-82123-20261122/`. It reached positive END and saved
two unique, decodable 1351x1920 JPEGs in the isolated `241-...` ZIP, with a
present Artifact and Completed item. CRC and Catalog Artifact SHA-256/size
checks passed. Both ZIP payloads equal the prior same-chapter body-prefix
evidence saved before the extras-transition failure. The successful attempt's
pre-package Manifest was not retained, so that specific comparison is not
claimed. Audit: `.tmp/comicfuz-82123-20261122/audit.json`. The operational Catalog,
Watchlist and library were not updated. No ticket/charge/medal/purchase action,
Policy change, Core change, new CLI/configuration or output format is introduced.

Verification covered all 8 ComicFUZ adapter Unit cases and 84 viewer Integration
cases with passing results across the isolated invocations, with zero skips.
The broad viewer invocation finished with 82 passed / 1 failed (one route-drift
case was selected separately and passed). Its failure was the existing normal
signed-in Runner fixture's 800 ms page-change budget during the final turn;
the case passed alone. That success-path fixture now uses the same bounded
2-second budget as its Runner config, allowing the 350 ms animation, repeated
stable reads and browser overhead; both anonymous/signed-in variants then
passed. Production timeout settings and negative timeout tests are unchanged.
Earlier broad attempts were stopped when new live findings required another
implementation iteration, and are not counted as successful complete runs.
Targeted title/identity (10), overlap (18) and account-END/duplicate-END (2)
selections also passed. Reports are under the same isolated directory.
`ruff check src tests` and scoped `git diff --check` passed. Full repository
pytest was omitted for this site-local change; durable Research helpers were
not changed, so their separate tests were omitted. Only the exact reported
chapter was live-crawled; the other pending chapters were not batch-executed.

## One-body-page / two-extra-group layout (chapter 81871, 2026-11-22)

The next reported failure, item 56382 / source 56689, is work 3140 / chapter
81871 (SSSオフショット101). Shared-CDP probing confirmed one native body image
at index 0, the already supported three-extra manifest at indices 1-3 with
link flags `(true,false,true)`, and `googleAds` / `lastPage` at 4-5. Native
`isFirstPageBlank=true` renders `(0,)`, then `(1,2)` with roles
`(linked_extra,unlinked_extra)`, then a single `(3,)` linked extra, followed by
the positive next-chapter END panel. No next chapter was opened.

The previous adapter accepted only the other extra alignment: final mixed
`(body, first linked extra)` followed by `(unlinked extra, linked extra)`.
It stopped after saving body 0 because the first extra pair used a different
role order. The adapter now tracks a bounded tuple of advanced extra groups.
After all body indices are captured, the exact last rendered group chooses
one of the two observed paths: a final mixed group requires the remaining
extra pair; a final body-only group requires the first two extras and then
the final linked extra. Native indices/roles, complete body prefix and prior
group are mandatory, and each group receives at most one ArrowLeft. The
maximum is two extra-group advances. Stale groups wait under the existing
deadline and cannot receive another turn. Skips, unexpected order or role,
early extras, and missing positive END still fail closed. Neither extra path
produces CONTENT or image artifacts.

The existing pending-overlap check uses the exact next extra group from the
same bounded state, including body-only to extra-pair and extra-pair to single
extra transitions. A duplicate-free contiguous subset of the prior/next union,
both groups represented and at least one not-ready row are still required.
Ready images retain native dimension, source and visual-safety checks;
arbitrary wide shapes and all-ready wide rows are still rejected.

Normal CLI `batch run --limit 1 --max-pages 10` completed this exact item/source
using a read-only SQLite backup, a single-key Watchlist and dedicated outputs
under `.tmp/comicfuz-81871-20261122/`. The prior completed chapter 82123 was
excluded by normal planning. Chapter 81871 reached positive END, created a
present ZIP Artifact and marked the isolated Item Completed. Its ZIP contains
only one 1351x1920 JPEG. CRC/decoding and Catalog Artifact SHA-256/size checks
passed; its bytes equal the native body-prefix evidence from the bounded
same-chapter runner probes. The successful Batch's pre-package Manifest was
not retained, so that specific comparison is not claimed. Audit:
`.tmp/comicfuz-81871-20261122/audit.json`. Operational Catalog/Watchlist/library
were preserved. No resource operation, site-ID/title special case, shared
Core/Policy, CLI or output-format change was introduced. Other pending
chapters were not batch-executed.

Validation for this layout change: all 99 distinct affected cases (8 adapter
Unit + 91 viewer Integration) passed across small completed invocations, with
zero skips. The completed reports cover 9 Unit/route cases, 17 Batch/overlap
cases, 11 invalid-overlap cases, 2 skipped-extra/capture-denial cases, 15
opening/restore cases, 13 capture/terminal guards and two remaining groups of
16 cases each. The initial broad browser run stopped during Windows async
fixture teardown and was interrupted; it is not counted as a complete pass.
Its transient invalid-overlap fixture could disappear after 160 ms before a
poll saw it, so invalid variants now persist until validation (11 passed).
The new singleton capture-denial case was already blocked by the layout guard;
its message assertion now expects that guard rather than the pair's no-body
message (both cases passed). These fixture changes do not alter production
timeout or safety checks. `ruff check src tests` and scoped `git diff --check`
passed. Full repository pytest was omitted for the site-local scope; no durable
Research helper was changed, so separate Research tests were omitted.

## Final full body spread / chapter 80350 (2026-11-22)

The reported item 56394 / source 56701 is work 3140 / chapter 80350 (第96話).
A bounded shared-CDP runner reproduced failure after capturing body indices
0-23, with last rendered/captured group `(22,23)` and a pending next turn.
Native `isFirstPageBlank=false` opens with `(0,1)`; the current manifest has
26 ordinary body images, extras 26-28 with flags `(true,false,true)`, followed
by `googleAds` and `lastPage` at 29-30. Active transition rows were `[22,23,24]`,
with clipped old/new outer rows and ready body 23; body 25 and the extras were
still outside the viewport.

The pending-overlap predictor incorrectly appended first extra 26 to the
expected final body pair `(24,25)`, then rejected that impossible three-image
prediction before applying the existing wait allowance. It now appends the
first extra only when the expected final body group contains one image.
A complete final body/body group is predicted as exactly two body images in
either native opening mode. All other requirements remain: exact contiguous
prior/next indices and roles, duplicate-free union with both groups represented,
at least one not-ready row, native dimensions and ready-image source/visual
safety, the existing bounded deadline, and no capture during overlap. No
page-role whitelist, END condition, retry/pacing limit or Core code is relaxed.

Existing synthetic overlap tests now include both three/four-row transitions
into the final body pair for a false-mode opening and a true-mode final pair.
Expected captured identities follow the declared opening mode, and all body
pages must be captured in order through positive END. A persistent false-mode
final-pair overlap must still time out without an Artifact or Completed item.
The existing mixed body/extra and both extra-only paths are retained.

CLI/Executor live verification used a read-only SQLite backup, a single-key
Watchlist and dedicated outputs under `.tmp/comicfuz-80350-20261122/`. A temporary
Executor package-function hook copied `manifest.json` before calling the normal
packager; no production code or package behavior was changed by that hook.
`batch run --limit 1 --max-pages 80` completed the exact reported item/source
through positive END, ZIP/Artifact creation and isolated Completed status.
The ZIP contains 26 unique JPEGs: first two 1512x2150, remaining 24 1351x1920.
Every member name/order, SHA-256 and dimension matches the pre-package Manifest;
native body pair identities cover 0-25, excluding extras 26-28. All members
decode, CRC passes, and Catalog Artifact hash/size matches the ZIP. Evidence:
`manifest-before-package.json` and `audit.json` in the isolated directory.
The operational Catalog/Watchlist/library were preserved. No ticket/charge/
medal/purchase or next-chapter operation occurred. Other pending episodes were
not batch-executed.

Verification: all 103 distinct affected cases (8 adapter Unit + 95 viewer
Integration) passed, zero skips. The targeted overlap/persistent-overlap group
passed 14 cases; the Unit group passed 8; the remaining 81 cases passed in four
small completed browser invocations (21/20/20/20), avoiding the previously
observed long-module Windows teardown stall. The opening-mode matrix now
covers final body/body and final body/extra transitions for both native modes.
`ruff check src tests` and scoped `git diff --check` passed. Full repository
pytest was omitted for this site-local predicate change. No durable Research
helper changed, so separate Research tests were omitted. Live scope remains
the exact reported episode, rather than the entire pending Batch.

## Initial manifest readiness / chapter 73083 (2026-11-22)

The reported item 56437 / source 56744 is work 3140 / chapter 73083
(Episode.79). Its production diagnostics show `saved_pages=0`, empty content
context and the manifest-disappeared error before initialization completed;
the saved HTML already contains opening images page_0 through page_3. The
implementation had bound a manifest once, then treated any subsequent missing
read as fatal even while waiting for the initial images to settle or rewind.
This readiness gap is consistent with the evidence. The exact transient was
not reproduced in a fresh pre-fix runner or a pre-fix isolated CLI retry;
both reached END. A particular React/hydration event is therefore a hypothesis,
not a newly observed live fact.

During initialization only (`_initialized=false` with explicit initial-loading
permission), `_validate_reader_identity` may now return not-ready after a
previously established manifest becomes temporarily unavailable. Initial body
stability and rewind loops reset their counters, skip image processing and wait
under their existing page-change deadlines. They do not clear or replace the
first bound manifest, advance again while waiting, return CONTENT, or capture
from cached metadata. Work/chapter/title/subtitle/route checks still run before
that not-ready result. Once a current manifest returns, all descriptors,
body/extra roles, chapter identity and native first-page mode must equal the
original binding before normal image validation resumes. Permanent absence
times out; changed manifests or metadata fail immediately. Detect/capture
after initialization still reject disappearance. The existing positive-END
exception remains separate and unchanged.

Synthetic browser fault injection removes the real fixture image-fiber props
after the first successful read, then restores them only after a missing read
has actually been observed. It covers single and pair openings, a gap during
rewind, non-returning metadata, changed native dimensions and chapter-ID drift.
No case captures during initialization; negative cases stop. The existing
post-initialization disappearance test now checks both detect and capture.
The initial-gap exception is not enabled for normal page turns or capture.

Post-fix CLI/Executor verification used a fresh read-only SQLite backup,
single-key Watchlist and dedicated outputs under
`.tmp/comicfuz-73083-20261122/verified/`, with a temporary pre-package Manifest
copy hook and a guard refusing any candidate other than source 56744. The exact
item completed with positive END, a present ZIP Artifact and isolated Completed
status. Native `isFirstPageBlank=false`; body indices are 0-28, extras 29-31,
then `googleAds` / `lastPage`. The ZIP contains 29 unique 1351x1920 JPEGs.
All member names/order, SHA-256 and dimensions match the pre-package Manifest;
all decode, CRC passes, and Catalog Artifact hash/size matches. Evidence:
`manifest-before-package.json` and `audit.json` in that directory. The original
live gap did not recur in this check, so recovery from that exact live event is
not claimed; its controlled equivalent is covered by browser tests. Operational
Catalog/Watchlist/library were preserved. No ticket/purchase/account action,
shared Core/Policy, CLI, timeout configuration or output-format change was made.
Other pending episodes were not batch-executed.

Validation for the initial-readiness change: all 110 distinct affected cases
(8 adapter Unit + 102 viewer Integration) passed with zero skips. The targeted
group passed 9 cases, Unit passed 8, and the remaining cases passed in four
small completed browser runs (24/23/23/23). The new cases prove an actually
observed missing read before restoring fixture data, including both opening
modes and rewind; permanent and changed-data cases cannot initialize.
Strict detect/capture rejection after initialization also passed. `ruff check
src tests` and scoped `git diff --check` passed. Full repository pytest was
omitted for this site-local initialization change; no durable Research helper
changed, so separate Research tests were omitted. The original live timing
event remains unreproduced; successful exact-target live capture and byte-level
archive checks are separate from the deterministic missing-read tests.

## Shared Catalog v7 / automatic acquisition scope (2026-10-23)

The site behavior below uses Catalog v7 and an explicit matching Watchlist.
Discovery never migrates Catalog implicitly. Successful Discovery automatically
reflects the current key's acquisition flags; Incremental enables observed
Sources, while failed runs preserve existing flags. Batch uses current flags
without requiring a sync marker, matching fingerprint, or complete evidence.
Temporary extra acquisitions and provisional ordinals are accepted. Target
`enabled` controls Discovery only. `watch scope-sync` remains optional strict
whole-Work maintenance; access/resource and output guards are unchanged.
See `note/00_core.md` for the current shared contract. This common change has
synthetic/local-browser coverage; it has not been live-verified on this site.

Current shared simplification (2026-10-24): GUI/Batch/audit/renumber use current
acquisition flags and key order directly, with archive_order applied at ZIP naming.
No sync stamp or complete-listing proof gates ordinary operation or final renumber;
intermediate numbers may be provisional. Explicit scope-sync remains for deletions
and repair. DB stays v7 and no JSON fields are added. File/identity safeguards and
site-specific access/capture behavior are retained; no new live claim is made.

ComicFUZ now supplies target-bound complete-listing proof for its validated
current public work listing (`comicfuz-work:<work_id>`) and supports native
bounded `discovery_scope`. Existing latest-first listing order and global
positions are retained before slicing. The page identity/list snapshot is
rechecked before emission; proof is published only after a normal Full
iterator exhaustion. Successful Full also reflects classified acquisition
flags for its key. Incremental enables observed rows; failed/partial runs keep
existing flags. Missing proof rows still block strict optional reconciliation,
but do not block Batch merely because proof/sync state is incomplete.

A Full run still invalidates strict maintenance proof/sync state as appropriate,
but Batch does not use that marker. Continue from Discovery to Batch directly;
optional scope preview/apply can reconcile an entire Work without Discovery.
No Source is moved between keys or deleted.

Optional strict maintenance examples (scope-sync is not required for Batch).
Use the same isolated Catalog, Watchlist and library paths under COPY_ROOT:

    python -m screenshot_crawler.cli catalog migrate --catalog <copy/catalog.sqlite> --backup-dir <copy/backups>
    python -m screenshot_crawler.cli watch scope-sync --watchlist <copy/watchlist.yaml> --catalog <copy/catalog.sqlite> --work-key <work-key> --dry-run --json
    python -m screenshot_crawler.cli watch scope-sync --watchlist <copy/watchlist.yaml> --catalog <copy/catalog.sqlite> --work-key <work-key> --apply --json
    python -m screenshot_crawler.cli batch plan --site <site> --catalog <copy/catalog.sqlite> --watchlist <copy/watchlist.yaml> --library-dir <copy/Books>

The scope-sync apply example can also be used after a successful full scoped
ComicFUZ Discovery. Batch plan remains read-only; use the same copy paths for
any separately authorized execution.

## Work 3140 compatibility (2026-10-17)

The work-3140 compatibility fix (`f847af0`, developed on `fix/comicfuz-3140-page-roles`) is included in `main`.

2026-10-17 isolated normal-CLI verification for work 3140 / chapter 81136 (第98話 無敵の魔法): full Discovery observed 233 records, with 134 free candidates and 99 unknown skips. `batch run --limit 1` reached positive END, produced 29 JPEG pages, a present Artifact, and Completed status. All ZIP members decoded; CRC and 29 unique payload hashes passed. The first two pages are 1512x2150 and the remaining 27 are 1351x1920. Catalog Artifact SHA-256 and byte size match the archive. First/middle/last samples were visually inspected; the last saved image is the work relationship chart, while all three marked extras are excluded. Evidence and archive audit are isolated under `output/comicfuz-3140-role-probe/`. No pre-package Manifest copy was retained in this run, so member-to-Manifest comparison is not claimed. The other 133 free candidates were not crawled. Login/resource/purchase flows remain unsupported and were not used.

Verification selection (2026-10-17): 116 affected ComicFUZ Unit, browser Integration, and CLI tests passed in five isolated groups, with zero skips; `ruff check src tests` and `git diff --check` passed. An earlier combined invocation stopped making progress and was terminated; it is not counted as a pass. Separate focused runs also passed. Full suite was omitted for this site-local change; separate Research tests were omitted because no durable PoC/research helper changed. The normal-CLI live and archive audit above are separate from synthetic tests.

## Phase 02: public-list Discovery

`ComicFuzDiscoveryAdapter` is the site's Discovery implementation and uses the shared `BrowserSession`-provided Playwright `Page` through `DiscoveryService`; it does not launch Chrome, connect to CDP, or write Catalog directly. The current CLI also registers ComicFUZ manual crawl and normal Batch. This Phase 02 section describes Discovery's own boundary, not the current site's complete registration state. Phase 01 observations and current phase gates are in `runbooks/comicfuz-free/PROGRESS.md` and `runbooks/comicfuz-free/research/phase01-20261012.md`.

The accepted input is `https://comic-fuz.com/manga/<numeric-work-id>` with no query or the observed decorative `position=thumbnail` query. The adapter rejects other hosts, routes, fragments, ports, credentials, and query parameters. After navigation it requires the current URL and canonical link to remain on the requested work. Work identity is rechecked at every snapshot and immediately before the first emitted record; delayed route or canonical-link changes fail closed. Login state and account-header changes do not gate listing observation or free classification.

The public Next.js `#__NEXT_DATA__` route `/manga/[mangaId]` supplies `props.pageProps.chapters`, grouped as objects with `chapters` arrays. Discovery flattens those groups and joins every record by exact sequence and normalized label to headings under the unique `div[class*="title_detail_chapters__list__"]`. A heading must have the observed two-level detail/row parent, the row must contain exactly one chapter heading, and each row identity must be unique. Exactly one visible row-local `p[class*="Chapter_chapter__price_free__"]` with exact text `無料` proves `free`. A single visible price slot with the recognized public S/G icon alt and matching static asset proves `paid`; a fully joined row with a genuinely empty price/access region proves `quota`. Hidden, incomplete, malformed, conflicting, duplicate, or unfamiliar rights markers remain `unknown` or invalidate the listing. `pointConsumption`, `badge`, dates and account/resource fields are not access or expiry proof.

The adapter requires nonempty groups, numeric unique chapter IDs, nonempty labels, exact hydration/DOM count and order, row visibility, no semantic paging/expand controls, stable repeated snapshots, and an unchanged snapshot after scrolling to the bottom. All records are buffered until every check passes because `DiscoveryService` upserts as the adapter yields. It emits all observed identities, including unknown rows, with composite external ID `<work-id>:<chapter-id>`, viewer target `/manga/viewer/<chapter-id>`, `kind=episode`, raw native chapter label, `free_until=None`, and `available=True`.

`DiscoveryService` initializes `Work.title` from the Watchlist label; set that label to the work's actual title. The adapter exposes the page title as `canonical_title`, but the existing shared service does not overwrite Work metadata from it.

The currently served public list is newest-first. After validating the whole list, global display positions are assigned as the reverse ordinal (oldest is position 1). An optional inclusive scope uses observed viewer URLs and must resolve both boundaries inside the same validated work list; positions are preserved from the full list. Incremental traversal remains latest-first and uses the existing shared known-streak limit of five. A full run reconciles only the currently served public list and does not claim that hidden historical/backend chapters do not exist.

## Verification and limits

Phase 01 live evidence on 2026-10-12 confirmed an anonymous `/account/signin` header, canonical work 1970, 34 unique hydrated chapter IDs and exact ordered DOM-label joins, four exact row-local public-free markers, and no pagination/expand control in the observed listing. The current-public-list completeness and reverse native order were accepted by independent review (BLOCKING=0) and Lead. The seed evidence is in the sanitized runbook report; no image bytes, signed URLs, screenshot, or comic content is retained.

Synthetic unit and browser-backed Catalog tests cover URL validation, hydration parsing, visible positive-free/unknown classification in logged-in and anonymous sessions, full and bounded positions, incremental known-streak behavior, hidden or duplicate free markers, delayed route/canonical drift, account-header hydration without failure, access refresh to unknown with expiry clearing, completed Artifact preservation, incomplete-full availability preservation, and rerun stability. The Phase 02 live isolated Catalog/Watchlist run and independent review are recorded in the progress ledger. This historical Discovery stage did not test charge, ticket, or medal mechanics; current Work Ticket implementation and gate status are at the top of this note.

## Phase 03: public-free viewer and manual crawl (original anonymous live run PASS)

Manual crawl first buffers and validates the current same-work public listing and checks the exact target row is positively marked `無料` before opening the viewer. It binds the exact work/chapter route and first-party viewer hydration, independently of account-header state: `mangaId` must match the configured work, `chapterMainName` must match the freshly verified row label, and `mangaName` supplies the work title in output metadata. The viewer title must match the listing-bound main title plus the independently bound optional native subtitle, after whitespace normalization. Existing Runner max-pages and same-content guards remain enabled; the adapter does not launch Chrome or modify Core. Any route change before positive END fails closed; `NEXT_CONTENT` is not accepted.

The supported reader manifest has a contiguous prefix of ordinary unlinked image descriptors, followed either by one of the exact native extra tails `[linked extra]`, `[linked, unlinked, linked]`, `[unlinked, unlinked, linked]`, `[linked, linked]`, or `[linked, linked, unlinked, linked]`, or by the exact no-extra tail `[googleAds, lastPage]`. Every supported form ends with exactly `googleAds` followed by `lastPage`; no other terminal sequence is accepted. The no-extra form requires at least one body; blank-first requires an odd body count and nonblank-first an even body count. The blank-first 11-body shape was observed once on Work3315 chapter 66009. Run14 then captured its 11 body pages in order through positive END, ZIP and Completed during non-consuming direct revalidation of the existing rental; an independent archive/DB audit passed. This verifies capture and page-turn behavior for that observed blank-first no-extra shape under direct access, not a fresh quota-consuming entry. The nonblank-first even 10-body shape remains synthetic-only. The legacy three-extra shape was observed on work 3140, chapter 81136 (第98話): body indices 0-28, extra indices 29-31, and terminal slots 32-33. The UUL shape was observed read-only on Work3500 chapter 65256: body indices 0-11, unlinked extra indices 12-13, linked extra 14, then terminal slots 15-16. Run9 role-probe samples were identical and did not capture page-turn groups. Run10 actual blank-first capture verified `(11 body, 12 unlinked extra) -> (13 unlinked extra, 14 linked extra) -> END`; the nonblank final-body-only `(10,11) -> (12,13) -> (14) -> END` alignment remains synthetic-only. Only the ordinary prefix is captured; its work-related introductory/relationship charts are retained. Descriptor indices and dimensions must join exactly to rendered `page_N` identities. Any final mixed spread must be fully ready; only its body half is saved. For the legacy `(linked, unlinked, linked)` tail, the two supported layouts are final `(body, first linked extra)` followed by `(unlinked extra, linked extra)`, or final body-only followed by `(linked extra, unlinked extra)` and then `(linked extra)`. Each exact extra group is AD, never capture, with at most two extra-group turns and one turn per group; the no-extra form has no extra turn. Index/role/prior-group history rejects skips and repeated advances. Repeated extra tails time out without further turns. Missing/clipped halves, unsafe pixels, body gaps, changed manifests, other extra/link sequences, parity-mismatched no-extra manifests, and unverified terminal states fail closed. Synthetic normal Batch also combines the exact empty-SSR quota binding with the blank-first 11-body no-extra path through END/ZIP; this combined empty-SSR/no-extra fresh quota same-Page capture remains live-unverified. No arbitrary `isExtraPage` semantics are accepted.

END still requires the entire body prefix to be captured, matching episode identity, and cleared or matching inactive image shells. A positive panel can be the original next-chapter panel, or the observed no-next latest-episode panel: exactly one visible last-page root, direct three-action block with exact labels お気に入り / いいね / コメント, a visible direct recommendation block with the expected heading, and exactly one shown matching viewer title. The latter title may be below the viewport; hidden titles and ambiguous/partial panels are rejected. It requires no next-chapter link/panel, never infers END from their absence, and never clicks any action or recommendation. First-party `chapterMainName` remains bound to the freshly verified listing label. Optional `chapterSubName` is bound separately; the viewer title must match the whitespace-normalized main title plus subtitle. Absent/null subtitles are empty; other non-string subtitles and subtitle drift fail closed.

The initial body group is bound to the native boolean `viewerData.isFirstPageBlank`: `true` requires body index `(0,)`, and `false` requires `(0, 1)`. Bounded anonymous probes observed chapter 80641 with `true` and a single first page, and chapter 23325 with `false` and the first pair `(0,1)`. The chapter 23325 projection has body indices 0-14, linked extra 15, `googleAds` 16, and `lastPage` 17. The false value was inherited through the viewer-data prototype in the observed page and is read as a normal JavaScript boolean; the adapter does not require an own property. A missing/nonboolean flag, a flag change after binding, or a false-mode opening with only one mounted half cannot be captured. Both `(0,)` and `(1,)` remain loading until the complete first pair is stable. Synthetic browser tests cover inherited false, pair restore, delayed and permanently missing left/right halves, flag absence/type/drift, all 15 body pages through positive END, and the final `(14, linked-extra 15)` spread while excluding the extra from capture; they also retain the original true/single-page mode. The first Phase 05 normal Batch attempt for chapter 23325 failed during initialization with `ComicFUZ reader did not restore to its first body page`; a later normal Batch run completed 15 pages and is audited below.

During `wait_for_change` only, a pending page turn may contain a transient three- or four-row snapshot when it is a duplicate-free contiguous subset of the exact last-rendered and next expected rendered groups, represents both groups, and has at least one not-ready row. Every row remains joined to a known native index/role; descriptor dimensions are checked when its image has loaded. The adapter distinguishes an ancestor's overflow clip from other visual effects. A viewport-contained outgoing row may be clipped during the slide if overflow is its only visual issue and its source and natural dimensions match the recorded prior image. The adapter resets the stability counter and waits under the existing page-turn deadline. Capture still requires a stable and fully verified spread. Incoming crops, other effects on ready rows, and other wide shapes fail closed. Initialize, detect, identity, and capture continue to enforce the normal one/two-row contract.

On 2026-11-27, direct rental run 30793 for work 370 / chapter 38324 stopped after `page_5|page_6` and seven saved images. Replaying the saved DOM and its public CSS at viewport width 1905 with a 1890-pixel viewer and synthetic images reproduced the error while `page_5|page_6` slid out and `page_7|page_8` entered. The outgoing image could pass the viewport bounds check while extending past the viewer's overflow edge. The recorded diagnostics lack the exact computed geometry at the failing poll. Browser regression tests verify ordered capture through END, timeout with no Batch artifact for a persistent overlap, and rejection of an incoming crop, an altered outgoing source, a filter, and a stationary crop.

The post-fix CDP run of chapter 38324 revalidated its existing rental via `direct` + `work_ticket`, saved native body indices 0–14 in order, and reached positive END without consuming a ticket. The isolated Runner output is `output/verification/cfz-38324-overlap-20261127-78865a9e`. The run did not sample an overlap requiring the new wait condition. Local Chromium replay verified that condition across 29 clipped slider positions. The live check produced an isolated manifest and page files. Batch ZIP and Catalog completion for this chapter remain unverified.

Run10 live capture verified the blank-first UUL transition; the nonblank UUL group alignment and nonblank-first no-extra alignment remain synthetic-only. Run14 direct capture verified the blank-first 11-body no-extra transition through positive END under an existing rental. Synthetic tests also cover four-image unions, malformed roles, all-ready wide rejection, and capture/state guards.

END requires one of the positive same-episode panels described above, cleared/matching rendered shells, and completed capture of every native-prefix body index. It is never inferred from count, dimensions, alt ordering, or a quiet viewport. The original 2026-10-13 isolated run produced ten body JPEGs.

A previous isolated 11-JPEG ZIP is rejected: Root's independent audit found its last member was a recommendation image for another work. The corrected isolated run on 2026-10-13 saved exactly ten body JPEGs and reached positive END. Root independently decoded all archive members, checked CRC and unique hashes, and visually checked first/middle/last samples; the final member is chapter body. A viewer-delivered blob JPEG probe verified complete framing, native dimensions, and sampled browser-decoded pixel equality. This proves current viewer-delivered bytes only; it does not prove upstream publisher-master identity. If exact complete blob bytes are unavailable, the adapter captures the current authorized `HTMLImageElement` at its natural pixel dimensions into PNG and rechecks node/source identity. The site AccessProfile includes the public host, `api.comic-fuz.com`, and the observed image host for generic AccessGuard monitoring; adapter capture does not invoke resource or charge APIs. The original public-free runbook deferred charge, ticket and medal handling within its free-only scope; current Work Ticket support is described at the start of this note.

Image capture rejects filters, masks, crop, opacity, blend, rotation/reflection, perspective, individual `rotate`/`scale`/`translate`, legacy clip, and unverified object-fit. Only no effect or positive axis-aligned 2D transforms are allowed. After common page-role and episode-identity validation, capture stops only if neither verified viewer-delivered source bytes nor safe native-pixel PNG readback is available. Viewer response observation is limited to 16 entries, a 2-second body-read deadline, and 4 MiB declared and returned body limits. Playwright `Response.body()` buffers before return, so the returned-size limit cannot bound pre-return memory. Reads and listeners are canceled or cleared at failure, END, and page close. Adapter manifests/metadata omit blob and signed source URLs; this is not a guarantee about generic Core diagnostics. The safe first-party projection omits signed image URLs, leaving same-dimension descriptor replacement unverified by descriptor-to-blob URL hash comparison; native index, role, title, dimensions, current image binding, and geometry are checked.

Phase 03 implementation review and isolated live artifact verification are recorded in `runbooks/comicfuz-free/PROGRESS.md`; Reviewer reported BLOCKING=0, Tester and Root's archive audits passed, and Lead accepted the phase. Phase 04 direct-only Batch policy and registry passed independent review with BLOCKING=0. Charge/ticket/medal behavior remains deferred.

## Phase 05 current status (2026-10-13)

The first isolated normal Batch attempt for chapter 23325 (global position 3) failed during initialization with `ComicFUZ reader did not restore to its first body page`; the original diagnostic log confirms this error, not an unsupported-spread error. A bounded follow-up probe established the native false-mode opening pair `(0,1)`, which is now implemented and independently reviewed. A subsequent normal CLI Batch run completed 15 JPEG pages and reached END. Its ZIP contains 15 decodable 1350x1915 JPEG members with passing CRC and unique payload hashes; the Catalog Artifact SHA-256 and byte size match the archive. The pre-package QA manifest copy was not captured for this successful run, so comparison of saved archive members against the manifest at packaging time is still unverified.

Chapter 80641 (global position 33) initially had multiple normal-CLI failures after five captures with `ComicFUZ visible page spread has an unsupported shape`. A saved error-only snapshot showed a transient contiguous overlap `[3,4,5]` while a page turn was pending; the site-local wait-only fix now waits for the exact expected next spread under the existing deadline, without allowing overlap capture or relaxing detection/capture guards. A fresh normal Batch retry completed ten body JPEGs and reached positive END. The pre-package manifest snapshot is `output/comicfuz_experiment/phase05-tester-20261013/final-fix-80641/qa/manifest-before-package.json`; its audit passed at `.../qa/final-archive-manifest-audit.json`. Root independently audited the ZIP against both the manifest and the Phase 03 reference archive: 10 ordered 1353x1920 JPEGs, CRC PASS, 10 unique SHA-256 values, and all page payloads byte-equal to the reference. Archive SHA-256: `44c92fc64d3c7b3fbb2e8f1c8ff7959354510f370444280fec9c851cfade4836`. An earlier validator-logging diagnostic success remains timing-sensitive and is not treated as normal-CLI evidence. The successful retry verifies this sampled shape; it does not guarantee universal or long-term repeatability. The other two currently free candidates, chapters 23142 and 23002, were not crawled.

## Historical Phase 04 snapshot (2026-10-13; superseded by Phase 02 above)

At the original Phase 04 checkpoint on `main`, `ComicFuzSitePolicy` admitted only sources where `site=comicfuz`, `available=true`, and `access_mode=free`; its only strategy was `direct`. The current Work Ticket branch extends Discovery and policy as described at the top of this note. The historical tests and live captures below describe the original free-only implementation and do not establish current quota entry support.

The CLI Batch adapter and Site Policy registries now include ComicFUZ. Batch reads optional `COMICFUZ_WORK_URL` from the selected environment file and otherwise derives the canonical same-work listing from the validated composite Catalog identity; any supplied URL must match the target work. The adapter validates the same-work public listing and exact current free row before opening the viewer. `batch plan` uses Catalog position and provisional archive numbering; `batch run` uses the standard BatchExecutor, Runner, ZIP packager, Artifact, and Completed lifecycle. The original public-free Phase 04 did not change shared Core or Catalog schema; shared Catalog v7 now automatically reflects acquisition scope through Discovery, without a mandatory sync gate. Charge/ticket/medal handling was deferred by that historical free-only phase; current Work Ticket support is described at the start of this note.

Synthetic policy/planner and browser-backed Batch integration cover the allowed/rejected access states, direct-only resource contract, global display-position prefixes, Discovery-to-Catalog-to-Plan-to-Runner-to-ZIP completion, rediscovery/replan retention of the completed artifact, loss of free proof before reader entry, route drift, unknown END, and packaging failure. Failed Batch attempts leave the Item pending with a failed CrawlRun and no Artifact. Reviewer selected 20 tests and reported 20 passed, 0 skipped, BLOCKING=0. Phase 05 isolated E2E is complete; the final overall Reviewer gate passed with BLOCKING=0 and the Lead accepted Phases 01-05. The original implementation commit `4b64a3c` is now included in `main`.


Phase 04 modal diagnostic on Work 3152 / chapter 46873: one Page navigation and
one target-row selection, zero CTA/other-control clicks. Native ticket state was
available before and unchanged after selection; `rental_value=""` with
`rental_present=false` is the observed strict generated-prototype empty default,
not unknown. The modal had an exact enabled CTA, a target title `p`, one price
`p.Dialog_items__amount__*` with direct text `1`, and exactly the known app,
comments, and Cancel controls. The production helper's old count of 29 came
from the page-level ancestor that included background links; the new root
`Dialog_modal` isolates it. Sanitized evidence is in
`runbooks/comicfuz-work-ticket/PROGRESS.md` and the linked metadata artifact.
No real ticket has been consumed, and the one viewer POST/200 event's request
flags are unknown.

### Same-page empty-SSR ticket reader identity (synthetic-only fallback; Run15 mode not retained)

Work3315 run12 positively confirmed a ticket use, then failed before capture because the viewer's exact Next.js route shell had own empty `query` and `pageProps`; its stored error was `ComicFUZ first-party work or episode metadata differs from the free listing row`. A separate non-consuming viewer probe observed populated runtime React metadata, but it does not prove the earlier run's same-operation state. For quota entry, the adapter permits this exact empty SSR shell only for the bound confirmed quota `work_ticket` operation on the same Page, Controller, proof object, work/chapter/external ID and request timestamp. It requires one valid Next script, exact viewer page, own empty query/pageProps, one shared complete runtime object across image/H2 refs, exact typed work/chapter IDs, unique chapter IDs, valid title/subtitle/page metadata, and a unique visible title matching the native chapter. Malformed/conflicting native data and ambiguous references fail immediately; only missing runtime/title presence can wait within bounded initialization. Full SSR remains strict, and malformed full-SSR manifests cannot become loading or be hidden by END cache. Cache is available only after complete body capture at positive END on the same binding with matching END title and clear terminal shells. Focused synthetic tests pass. Run15 independently completed a fresh quota same-Page capture through END/ZIP/Completed, but its observer did not retain SSR/runtime mode, so it does not establish that the empty-SSR fallback was exercised live; run12 remains a confirmed-consumption failure before capture.

Run12 consumption proof used the WebMangaViewer2 schema-decoded `isTicketAvailable=false` default when that protobuf field was omitted on wire, together with the other exact positive transition evidence. This does not establish explicit encoded-false presence or authorize filling any other absent field; missing plain-object data remains fail-closed. Work1970 run15's observer recorded a schema-decoded false state but did not claim explicit wire presence; its matching target request was independently paired to HTTP 200 and the persisted marker/source/Work ledger agree. The observer did not retain SSR/runtime mode, so the fresh same-Page END/ZIP success does not independently prove the empty-SSR fallback. Work3500 run10 and Work3315 run14 are non-consuming direct captures; Work3152 run11 is free. Work3152 run4 and Work3342 run5 remain unknown/potential, and Work3315 run12 remains a confirmed-consumption failure before capture. No further ticket action is authorized.
## 作品の終了処理での公開巻情報

GUIの取得元参照と `/manga/<id>` の作品URL入力に対応。公開作品ページにある話グループの巻区切り（`bookIssueHeader`）から巻番号と範囲を確定する。グループと話は公開データの並びを古い順へそろえ、「最新エピソードはこちら！」の無番グループは本編巻から分けて表示する。専用Pageで公開作品の文書だけを読み、サンプル本文や閲覧権利のリクエストを行わない。

ハナヤマタで158話行・10巻、IDOL×IDOL STORY！で番号付き11巻と最新話グループを確認した。巻区切りの形式を確認できない場合は検索または手動設定を使う。
