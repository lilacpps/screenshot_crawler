# YanmagaWeb Site Adapter

**Implemented scope:** public-list Discovery, the observed rendered-page
Viewer/Capture path, and normal Batch. Batch supports public-free and
first-free direct access, trusted existing grants, and the bounded Yanmaga
`work_ticket` resource path described below. CLI registrations cover
Discovery, manual Crawl/Runner, Batch adapter, and Batch policy. Existing
Planner, Executor, packager, Artifact, and Completed services are reused.
Shared Core exposes only site-neutral access-grant and entry-only hooks.

## Direct episode entry (2026-11-21)

Before capturing a group containing the final body (including a final spread),
wait up to the page-change timeout
(15 seconds by default) for the displayed card to bind to the current episode's
native main-reader response. An empty `#rental` and its empty image list do not
authorize capture. Route, body snapshot, access, menu and ownership checks remain
active while waiting; changed body pixels/sources or missing/conflicting response
evidence stop before the final image is saved. Then wait at most two seconds (capped by the
page-change timeout) for the terminal card's `.next-note > img` requests to finish, then take
a fresh stable capture baseline. These images can move the end-card title while
loading. An unfinished request stops; a failed image is not END evidence. All
normal body/source/pixel and terminal-response checks remain in force. The
capture mismatch error names changed snapshot fields without their values. The
layout change and delayed whole-card insertion were reproduced in synthetic
Chromium from the observed card structure.

The observed native card header, its direct `.episode-modal-text`, and direct
`p.episode-modal-title` / `p.episode-modal-eptitle` children are metadata within
the exact known rental hierarchy. Access words in those work/episode titles
do not indicate a gate. Semantic dialogs, unknown structures and card-external
modal text retain gate detection. Header containers qualify only when all their
text belongs to those title fields; an added login/error message remains a gate.
Completion still requires native response
binding and every existing body/terminal proof. This fixes the December 16
Chapter 17 failure caused by “rental” in the next episode's title.
Isolated shared-CDP checks completed the reported Chapter 17 (18 native WebP
pages) and the prior night's Chapter 16 (20 pages), each with positive END,
one Source GET, fresh existing-rental proof and no first-party non-GET attempt.
Both ZIPs passed order/CRC/Manifest hash audits; all 17/19 previously saved pages
matched the new captures. Normal Catalog/Watchlist and prior artifacts were
preserved. Evidence: `output/verification/yanmaga-20261216/report.json`.
The December 16 six-file Unit/browser selection verified 576 unique cases with
zero skips, including the corrected single-page pre-save-stop expectations
and final header checks. Details and lint limitations are in `note/14_yanmaga.md`.

For a single final body, two narrowly observed card changes can discard the
unstable group and take one fresh complete capture on the same Page. Both
snapshots must bind to the same episode response, and every other ReaderSnapshot
field must be exactly equal. One case is `rental_engagement_exact` changing from
false to true. The other requires a presented title and exact native next/read
control, with both `rental_title_geometry` and `rental_next_geometry` changing.
The fresh capture retains all normal state/source/pixel checks. Body/source,
access, menu, route, card-content changes or a second mismatch stop. No entry
GET, navigation or right operation is replayed. Diagnostics record
`terminal_capture_recaptures`.

The December 17 normal Batch completed 93 candidates and failed two: センゴク権兵衛
Vol.6 changed only those two geometry fields at body 20/20; ヤニねこ 5mg received
its card during capture of the last 4/5 spread. A bounded live response-delay
probe reproduced the latter exact failure before the spread wait was added.
The geometry failure was reproduced synthetically; separate live delayed-like-
note/thumbnail controls completed, so its original asset/timing cause is
unproven. Verification and limits are recorded in `note/14_yanmaga.md`.
Post-change isolated live checks reached END with 20/5 native WebP pages and
one Source GET each, with no first-free entry or first-party non-GET attempt.
The first used a controlled title/next geometry change and exactly one
recapture; the second began final-spread capture before the delayed native
response arrived and waited successfully. Both ZIPs passed order/CRC/hash
audits. Normal Catalog and prior archives were preserved.
Adapter Unit and browser Integration passed 315 cases with zero skips; the
focused 20-case selection also passed. Changed-file Ruff and diff checks passed.
Full-suite and unrelated-area checks were not rerun; repository-wide Ruff still
reports two pre-existing Manga Park DTZ001 findings. See the note for details.

`YanmagaAdapter` validates the saved public episode URL against the configured
`<decoded-work-slug>:<episode-id>` and enters it directly. Capture initialization
never opens the work listing, expands More, or invokes Full Discovery. The
reader's unique menu title fields and same-work `detail_story` link supply
Adapter metadata; Batch's explicit Catalog metadata retains its normal priority.

After `UnknownPageStateError` during direct acquisition, normal Batch can check
the exact current viewer, visible body, absence of access gates,
and known first-free entry state. It records the failure and advances after
Page closure. This check is independent of next links and terminal proof.

The native menu can show a disabled next link with an empty href and inline
opacity 0.3. The adapter treats this exact control as having no next link.
Completion still requires all body pages and the expected current-episode
terminal evidence.

A public episode GET may itself start first-free rental. This is an intentional
entry operation, including for manual `auto`/`direct`. The Adapter never retries
that GET or selects another resource. When the exact first-free completion notice
is present, the existing same-viewer/body/counter/no-gate proof is required.
With a Batch grant observer, a fresh exact finite hourly Rental History grant is
saved synchronously before capture. Without an observer the readable episode may
complete, and the diagnostic state is `discovery_required`; no expiry is invented.
If the initial Runner navigation fails before initialization, no post-navigation
metadata retry is started. Run explicit Full Discovery to refresh changed site
state and recover a finite active rental before replanning the failed Item.
Internal Full-Discovery-based markerless grant recovery has been removed.

An existing stored grant retains its stronger pre-entry contract: the initial
safe account document is `/mypage`; the saved expiry must still be future and
fresh exact Rental History must be active before one Source GET. Expired,
missing, duplicate, conflicting, or unknown evidence stops before Source entry.
This account check never expands a work's episode listing or extends the grant.

`quota/work_ticket`, including grant-only, also starts with the safe account
document and complete bounded Rental History. An active target rental without
a trusted saved grant stops and requires Discovery. After proven absence or an
expired rental, one Source GET displays the native modal. Its exact same-target
POST form, authentication, charge, period and enabled submitter are the live
resource authority; no listing-row marker is needed. Only one normal click is
allowed. The distinct work-ticket notice, fresh active history, consumption
recording and grant-only no-capture contracts remain unchanged. `direct` never
clicks a wait-ticket or paid form.

If that one quota Source GET instead redirects directly to the exact requested
Viewer, entry performs a bounded two-second read-only check for visible body and
absence of an access gate. A readable target without a first-free or work-ticket
completion notice raises `AccessResourceUnavailableError` with reason
`yanmaga_work_ticket_not_required_for_readable_target`, allowing normal Batch or
grant-only to skip the candidate. A wrong episode, rental notice, or unproven body
fails closed with UNKNOWN. There is no Source GET replay, ticket submission,
direct-capture fallback, or inferred grant/Catalog classification. Full Discovery
remains the way to refresh the saved access mode.

This pre-action skip opts into shared Batch Discovery recovery. After Page/guard
cleanup, a complete Full scan of the original key must confirm the same Source is
now public free before a different same-Work/key/resource quota target replaces
that skipped slot. Automatic Full scans are capped at three per site per Batch
run and one per Work across all resource passes; no-change disables further site
refreshes. The recovery never repeats the original Source GET or changes resources.

The 2026-12-09 user failure was Source 51056 (妹は知っている chapter 29): its saved
quota mode was stale while the site redirected to its public Viewer. Shared-CDP
listing inspection confirmed campaign-free classification. The updated production
entry-only path skipped the readable episode with one Source GET and zero
first-party non-GET attempts, with consumption false and no content capture.
After a SQLite backup, ordinary scoped Full Discovery refreshed 101 episodes
(complete/exhausted, one new; free 29 / quota 70 / paid 2), including quota → free
for this Source. Existing Item states, consumption timestamps, resource state,
Runs and Artifacts were preserved. Evidence: `.tmp/yanmaga-grant-20261209/`.
No additional consuming grant-only run was performed.

Completion requires every body index to be captured, the same requested
reader route, the known final counter or exact terminal-only layout, a hidden
menu, and the existing stable viewport/ownership/geometry and exact CTA checks.
The final card must additionally match the reader's own native response for
this current episode. No next-episode control is activated.

`terminal.py` observes only the main frame's native GET/XHR or fetch to
`/viewer/rental_episode`. It requires exactly `jdcn`, `random_identification`,
`viewer_type=comics`, and the observed `vm=2`; the episode ID must match the
requested target and the 20-character content code must match the viewer's cid
when present. A nonredirected 200 HTML response, at most 512 KiB, must contain
one top-level `#rental`. A shared detached/live DOM projection compares the
title, work title, control href/data-viewer-path, wait text/clock asset,
form action/method/content code/rental type, required cost and share-control
count. Geometry, CSRF, account balances and analytics are excluded. The reader
fills the share URL after insertion; the existing engagement proof separately
validates its current-source URL. Raw HTML and tokens are not retained.

Only the newest eligible request in the current main document can provide
proof. Navigation invalidates old evidence; processing is bounded to four
pending requests/tasks and ten seconds per response. The same endpoint also
serves the native popup iframe document (`popup=true`): that separate surface
neither supplies nor invalidates main-reader evidence. Page close/next prepare
detaches listeners and cancels tasks. Pixel-observer disposal keeps terminal
evidence available for final metadata.

Signup additionally matches its strict `forward` ID to the reader menu's
same-work next link. Wait-countdown, ready-wait and point-rental cards retain
their exact native structure/action/label checks, with the source-bound response
replacing listing-title adjacency. The author-follow-only branch requires no
native next link; engagement retains its current-episode forms/share proof.
The wait-countdown accepts one-digit hours and the site's zero-padded hours
(`あと09:01で無料`), with hours 0–23 and minutes 00–59.
Missing responses, altered titles/forms, wrong IDs/codes, duplicate roots,
unknown request shapes, wrong MIME/status, oversize HTML, hidden or obstructed
cards, access gates and incomplete body sequences cannot prove END.

Live verification used dedicated shared-CDP Pages and isolated output. Parallel
Paradise 345 completed 19 native 1127x1600 WebP pages and END with one Source
entry and no listing expansion. Manifest identity/order/hashes, same-observer
native-pixel references and production ZIP members/CRC/hashes passed
(`output/ydirect/audit.json`). An existing-rental Chapter 10 completed 20 native
WebP pages with no listing GET or first-party non-GET, unchanged grant and no
normal Catalog writes (`output/ydirect/grant-full2/`). A native next/read card
also matched its same-episode response in a UI-only probe; that probe is not a
40-page capture claim. Fresh first-free or Work Ticket consumption was not
repeated live in this change; those paths are covered by synthetic browser tests.
The earlier six-file Yanmaga Unit/browser suite passed 529 tests with zero skips;
`ruff check src tests` and the changed-file diff check passed. Full pytest,
other-site Integration and existing Research suites were not rerun for this
site-local change. Verification details are in `note/14_yanmaga.md`.

## Final-body favorite / like / share card (2026-11-18)

The observed native engagement card is an additional positive END boundary,
limited to the final-body layout after all body indices have been captured.
The adapter requires the known rental hierarchy, loaded note asset, unique
favorite/like/share controls and labels, native same-origin POST form shapes
with hidden episode codes matching the current Viewer `cid`, and a Twitter
share URL for the exact current Source. The whole rental card and final body
must remain visible and unobstructed, with the menu hidden and no conflicting
terminal CTA/title or access gate. An optional single author-follow link must
have the exact known hierarchy, label, loaded assets and presentation, and be
the direct sibling immediately after the engagement buttons. Its HTTPS X
profile URL accepts only no query or the observed exact `?s=20`; other queries,
duplicates, hidden links and misplaced links fail closed. The controls are only
inspected, never used.
Terminal-only `-/N` does not gain this boundary. Diagnostics expose
`engagement_card_exact`; Core timeout and capture behavior are unchanged.

This resolves the normal Chapter 10 part 1 failure for Item 49648 / Source
49955: all 16 pages were saved but the former terminal predicates rejected
the engagement-only card. A fresh shared-CDP Runner verification with isolated
output saved 16 images and reached END, with no first-free entry or first-party
non-GET attempt. The normal Catalog and original failed output were preserved.

The normal Chapter 345 failure for Item 50014 / Source 50321 exposed the
combined engagement/author card and its `?s=20` URL (2026-11-19). Both the saved
diagnostic DOM and a fresh shared-CDP probe confirmed this shape. Previously
the engagement boundary required no author link, while the author boundary
rejected the query. An isolated Runner now saves all 20 pages and reaches END
at `20/20`; every image SHA-256 matches the failed run. No first-free entry or
first-party non-GET attempt occurred, and normal Catalog/Watchlist and failed
output remain unchanged. The latest-listed-episode requirement still applies
to the independent author-card boundary; the engagement boundary proves the
current episode through its own forms/share URL and complete body sequence.

## Rental History pagination and expired-ticket preflight (2026-11-17)

Complete-history observation follows only the observed same-origin native
`/api/mypage/rentals?offset=N` GET link under `#content_more_button`. It validates
the exact known control shape, offset equal to cumulative row count, fresh
response headers and Turbo-stream MIME, then composes exactly the native list
append / More-control replacement streams in detached DOM. No scripts or live
DOM changes run. Sequential indices, exact-target card consistency, 20 rows per response,
50 extra pages, 1,000 rows and 4 MiB total fetched bytes are bounded. Unknown
controls/responses, ambiguous exact-target cards and unfinished paging remain unknown.

An exact native `レンタル期間` / `期限切れ` pair with the observed gray/black
value classes and existing ancestry/visibility checks proves no active rental,
as does target absence in the completed collection. Neither proves a grant.
Active, hidden, conflicting or malformed cards cannot authorize a new ticket.
The charged wait-row, modal, cooldown and consumption/persistence checks remain.
The positive-only countdown API keeps its existing single-document scope.

The normal アポクリファ chapter-28 attempt selected work_ticket but stopped
before entry because its 31-card history exceeded the first 20 cards. The target
expired card was in the final 11-card Turbo page. Shared-CDP read-only validation
now proves it inactive and the ordinary Adapter preflight reaches Source entry;
a diagnostic hook stopped before that navigation. No Source/Viewer request,
ticket POST, resource consumption or normal Catalog mutation occurred. Actual
ticket re-consumption/capture/ZIP was not rerun for this fix.

## Stage 02 historical verification (2026-11-16; C8 verified, Stage 02 PASS with independent BLOCKING 0)

The C sort and canonical/og corrections and the BODY pre-live review passed
independent review with BLOCKING 0. A metadata-only probe verified the Rental
History helper for the already opened `episode-ff-probe-01`: H=17 at
2026-11-15T08:11:29.019643Z produced the conservative
`site_countdown_lower_bound` 2026-11-16T00:11:24.019643Z from GET start plus
(H - 1) hours minus 5 seconds. This is a lower bound, not an absolute expiry.
That probe used zero rights. A separate metadata-only preparation confirmed a
one-candidate direct plan for `episode-ff-capture-01`, position 31, with zero
rights; it is a different episode from the prior position-32 Research release.
The preparation Catalog contained 1 Work, 57 Items, 57 Sources, and 57
SourceTargets. The selected target IDs were Work 1 / Item 27 / Source 27 /
Target 27; these are identifiers, not row totals.

C1 used one additional first-free entry for position 31. The exact Viewer and
first-free completion notice were confirmed, and the finite grant was saved
synchronously before pixel-readiness work. After readiness and rewind, an
intentional `capture_page` failure occurred before the first content page was
saved. The Item remained pending and no image Artifact was created. C2 then
retried without rerunning the external Catalog DiscoveryService; the Adapter
performed its fresh internal listing preflight and used the same future-aware
saved grant. Its grant value remained unchanged, with no new first-free use.
Both C1 and C2 used one Source GET and one Viewer GET, with no other episode or
first-party non-GET request. Research plus C1 make two confirmed first-free
uses total; C2 used zero additional rights, and the additional first-free
allowance is exhausted. The C1/C2 Catalog audit found 1 Work, 57 Items, 57
Sources, 57 SourceTargets, 2 CrawlRuns, 0 Artifacts, and 0 Work-resource rows;
the target IDs remained Work 1 / Item 27 / Source 27 / Target 27.
Ticket, point, coin, and paid actions remain zero. The stored bound represents a
native countdown lower bound, not the site's actual expiry or a fixed 24-hour
lifetime.

Post-C2 metadata-only v4 full and incremental Discovery completed with
zero rights and zero Source/Viewer/first-party non-GET/fatal requests. The
report is `output/yanmaga_access_experiment/stage02/metadata-only-v4-refresh-report.json`
(SHA-256 `0b62fbb74622ef25e30f4f38d64ebc0c30d112365b894a56cc99dc29b85a100b`).
Both snapshots had 57 rows and matching target position/identity; full was
complete/exhausted with 57 observed rows, while incremental had
complete=null/known_streak with five observed rows and did not yield the
target. Fresh history plus the trusted grant preserved its Catalog free
mode and future expiry; flags were reapplied only to the target after each
run. Root's independent audit confirmed the pending Item, unchanged grant,
zero Artifact/quota state, and one direct non-quota plan. No capture was
attempted. The v3 QA report remains unresolved because its raw Discovery result was not
saved; this does not change the later successful v4 metadata refresh. The Stage
02 final gate is PASS; the independent Reviewer reported BLOCKING 0 after Root
completed documentation synchronization.

The adapter still permits at most one normal public-episode GET for a fresh,
exact authenticated first-free candidate, after rechecking the current work
identity, visible login evidence, unique visible marker, row, and queryless
source href. The observed public episode route can grant access automatically.
Before any pixel-readiness wait, the adapter requires the same exact Viewer
episode, a unique page counter and visible body wrapper, no known access gate,
the exact first-free completion notice `無料レンタルが完了しました`, and a
fresh finite same-target Rental History proof. It persists an immutable
site-neutral grant synchronously through Batch
before capture readiness. Unknown access, missing or stale expiry, route drift,
or any gate stops without another entry. Existing grants require fresh active
same-target countdown evidence and a still-future stored Catalog bound.

C1/C2 verified grant persistence through intentional capture-hook failures
after readiness/rewind but before the first saved content page. Post-C2
full/incremental metadata Discovery and the one-candidate direct plan were
independently audited. C3 stopped before Source entry on an incorrect QA
request budget. C4 ran once and failed in the normal CLI after one Source
and one Viewer request; no genuine Manifest page progress or ZIP was saved.
The C4 failure does not establish a site failure. Its diagnostics are
preserved. C5 ran once and failed before content capture because the body did
not stabilize. The Item remained pending, the existing grant was preserved,
and no Artifact was created. C6 used the existing grant and verified one Source
302 to exact Viewer 200 chain and one content-info XHR, but the body still did
not stabilize. Its run failed with page_count null; the Item stayed pending,
the grant stayed unchanged, and no Artifact was created. No additional right
was used. C7 then saved 13 native WebP pages and reached reader counter 14/14,
but did not establish END or create an Artifact. Root traced the failure to the
broad modal-class gate matching the nonsemantic inline rental card under the
unique `#rental` auxiliary. The adapter now exempts only the observed static
class/id shapes inside `#rental`; semantic dialogs and existing body ownership,
viewport, menu, pixel, page-count, and positive-END checks remain in force. The
synthetic browser fixture verifies the inline-card final page reaches END and
that a semantic dialog within the same card still stops. The adapter Unit file
passed 10 tests, the Yanmaga adapter browser file passed 106 tests, and the
independent Reviewer reported 8 pass / 0 skip and BLOCKING 0. C8 completed the same target through the ordinary CLI using the existing
future-aware grant. The run succeeded with 14 pages and positive END; Item 27
completed and one Artifact was present. The genuine 14-page Manifest matches
the ZIP exactly. Root's artifact audit passed, and an independent visual check
confirmed the first, middle, and final pages belong to chapter 27, ending with
`第27話 完`. The ZIP has 13 native WebP pages and one safe PNG fallback
for the last page (`segment_source_not_exactly_bound`); no format fallback was
changed. C8 used one Source GET and one Viewer GET, with zero other-episode,
non-GET, or observer-error events and no additional first-free use. The saved
grant stayed unchanged and future-aware; quota and work-resource state stayed
empty.

The passive watcher ended before writing its auxiliary watch-result marker, so
its standard audit command could not run. Root independently audited the
genuine Manifest and ZIP successfully. No marker was fabricated and no retry
was made. Post-capture metadata checks then ran against the completed target. Full
Discovery exited 0 with 57 observed/known rows, `complete=true`, and
`stopped_reason=exhausted`; the before/after Catalog comparison passed. The
incremental CLI also exited 0 without error and observed 5 known rows, 0 new,
then stopped with `known_streak`. Its `complete` value is null, so incremental
completion was not evaluated and is not claimed. The incremental report did not
install the Source/Viewer request observer; those request counts are unknown.
The Catalog retained Source 27 as the only enabled source, Source 28 disabled,
Item 27 completed, the existing Artifact and grant unchanged, and quota state
zero. The post-full plan contained zero candidates because Item 27 was already
completed. Current Discovery installs a temporary locator handler for the native
`body.is-open-popup` / `.js-popup-close` path, including popups appearing during
Sort/More actionability waits. It clicks one innermost visible close control,
confirms dismissal without navigation, and permits at most three dismissals.
Ambiguous or unsuccessful dismissal makes Discovery incomplete before emission;
the handler is removed on success and failure. Registration/rental modal controls
are excluded. Synthetic browser tests cover optional and delayed appearance and
failure cleanup. The site's delivered JavaScript confirms this popup path, but
the intermittent introduction was absent during the current live work-page check,
so real-popup dismissal remains unverified.
The modified adapter enumerated all 57 rows of the dual work through shared CDP
without Catalog writes, episode/viewer/non-GET requests, or remaining handlers.

The earlier bounded work-intro popup observation found a visible
`DIV.mod-modal-close.js-modal-close`, but its one click did not confirm popup
disappearance; the listing remained at 57 rows with no More control, so no
further popup action was attempted. The ignored QA popup helper, including this
observed DIV shape, has only passed compile checks and has not been live tested.
The Stage 02 final gate is PASS. Stage 03 is accepted with qualified composite live evidence and independent BLOCKING 0: wait classification, work-scoped Policy, automatic ticket persistence, grant-only, same-grant capture, positive END, ZIP, and Completed were verified across the bounded runs. Two ticket uses were recorded: dual chapter 29 from frozen exact-history evidence and novel chapter 10 through automatic grant-only persistence. A5 completed the dual chapter-29 same-grant capture with 14 pages and positive END; Root audited the genuine Manifest and ZIP. The grant and work cooldown remained unchanged and A5 used no ticket POST. Post-capture full/incremental Discovery completed and preserved the target, grant, and artifacts with zero Source, Viewer, or native rental POST activity. Stage 04 A6 existing-grant capture on work-novel chapter 10 and A7 public-free capture on work-dual chapter 51 both completed with positive END, ZIP, and Completed; neither changed grant/quota state or used a new right. Independent Tester audits and 261 affected tests passed (0 skipped, 305 deselected). The final Reviewer gate passed with independent BLOCKING 0; the full-suite run was controlled-stopped and is not a full pass.

### Historical latest-listed terminal verification (2026-11-16)

The latest-listed terminal branch was exercised on an isolated copy for chapter
53. It captured 16 pages and reached `stop_reason=end` with the observed
author-follow card. The historical listing-final check has been replaced by
the source-bound response and absence of a native next link.
Source=1, Viewer=1, ticket POST=0. Root audited the 16-page Manifest and ZIP.
The user's normal Catalog and original failed output were left unchanged.

## Discovery

### Native publication-ended row (2026-12-17)

The native linkless `.mod-episode-nopublic` wrapper also represents a retired
publication, including inside a listing. It is distinct from the trailing
upcoming row below. Accept only the observed body/text hierarchy with exactly
two visible plain paragraphs: `.mod-episode-date` with exact text
`公開は終了しました`, and `.mod-episode-title` matching `data-episode-title`.
The common no-link/control/free/price/wait/modal checks, registration/false
attributes, same-work strict hidden URL, and unique episode ID still apply.
Unknown labels, mismatched titles, extra date/control nodes and hidden rows
remain incomplete before emission.

These rows use the site-local `publication_ended=True` snapshot flag, retain
native order/More offsets/display positions, and emit no Catalog record or
acquisition target. Like upcoming rows, they are excluded from Rental History
even when a previous grant names the ID. Their hidden URL is never opened.
Ordinary complete Full Discovery marks an existing omitted Source unavailable
and preserves its Item/history/artifacts. Incremental Discovery does not infer
absence or clear prior availability. A normal published row can be discovered
again through the existing path. Shared Core/Policy/schema/CLI are unchanged.

The reported ヤニねこ listing failed because a publication-ended guest row at
native position 350 was incorrectly required to have an upcoming date and be
last. A read-only shared-CDP probe observed 439 rows, with that ended row and
a separate upcoming row at position 439, and zero episode/viewer/non-GET entry.
Synthetic browser tests reproduce and cover the correction; post-change live
Discovery is pending while another Batch owns shared Chrome. Details are in
`note/14_yanmaga.md`.

### Native upcoming row (2026-11-19)

The observed single trailing `.mod-episode-nopublic` row has no episode anchor
or visible episode title. It instead carries `data-original-url`,
`data-episode-title`, and an exact `次回公開予定：` / Japanese calendar-date pair.
Discovery validates its known hierarchy, visibility, absence of reader/access
controls and price/free badges, `data-is-free="false"`, same-work strict episode
URL, unique ID, and a real date with matching weekday. Unsupported or malformed
rows still stop the whole listing before emission.

The row is retained internally as `YanmagaListingRow.unpublished` for stable
native order, duplicate detection, continuation offsets and next/latest checks.
It emits no Catalog Item/Source/target and is excluded from Rental History
requests even if a previous grant names that ID. Its hidden URL is never
navigated. Only a later normal public row can enter ordinary classification.
Published display positions retain their native values; no Core/Policy/CLI or
Catalog schema changes are required.

This fixes the Chapter 95 preflight for 妹は知っている (Item 50683 / Source
50990), which previously rejected Chapter 98's linkless scheduled row as an
invalid episode URL. Saved diagnostics and a shared-CDP metadata probe confirmed
the shape. A fresh full traversal yielded 98 published records from 99 internal
rows, and an isolated Runner captured Chapter 95's 20 pages through END. No
first-free entry or first-party non-GET attempt occurred; normal Catalog,
Watchlist and failed output remain unchanged. The whole 11-candidate Batch was
not rerun.

`YanmagaDiscoveryAdapter` is registered in the CLI Discovery registry under
`yanmaga`. It accepts a canonical HTTPS work URL on the exact `yanmaga.jp`
host with one work slug, and uses the public episode route
`/comics/<work-slug>/<32-lowercase-hex-episode-id>` as the Catalog web target.
The source identity is `<decoded-work-slug>:<episode-id>` so identical episode
IDs from different works cannot collide. Query strings, fragments, foreign
hosts, work redirects, canonical/`og:url` mismatches, foreign episode links,
and bounded scopes are rejected.

The adapter reads the rendered `.detailv2-episodes` listing and its
`.mod-episode-item` rows. Before yielding anything, it validates the work
identity and every row, expands the native `.mod-episode-more-button` by normal
Playwright click until the control disappears, and requires the rows to be
stable across repeated reads. The continuation must declare the observed
`もっと見る`, optional `data-limit` (1..150; absent means the observed 150-row
page), `data-offset`, `data-sort="older"`, and
the matching work's `/episodes` path. Each expansion must add new, unique rows
at the declared native insertion position while preserving existing row order.
Expansion/row bounds and unsupported controls stop the run as incomplete.
Incomplete results are buffered before yield, so `DiscoveryService` cannot
partially reconcile a full Catalog run or mark prior sources unavailable.

The adapter normalizes the supported listing to oldest-first before emitting
its complete snapshot latest-first for shared incremental Discovery, while
`global_display_position`
comes from the observed full DOM order (oldest is 1). It does not infer or
repair positions from episode IDs, dates, or titles; bounded Discovery is
unsupported and inferred positions are disabled.

The current listing classification recognizes verified public-free and
first-free rows as `access_mode="free"`, and recognizes the wait marker as
`access_mode="quota"` when authenticated exact-row proof is present. Before
ticket use, the Adapter additionally requires a fresh work-level charged
state. Point-only rows with the verified positive numeric price described below
map to `paid`. Rows remain `available=True`; other or unverified states start
as `unknown`.

On an authenticated complete listing, Discovery also makes one bounded
same-work Rental History lookup for unknown/point-only rows and same-work sources with
trusted grants. An exact active Rental History card with a fresh finite native
countdown can promote an unknown/point-only row to `quota` and set the observed
grant expiry. A countdown above the 72-hour Work Ticket bound, up to the
observed ten days, uses `paid` with the observed grant expiry. On subsequent
refreshes, a known paid Source retains its mode as the countdown shortens.
Both active grants qualify for `direct` after exact live revalidation. This
recovers previously absent or unknown Catalog sources without inferring a
consumption time or cooldown. Active evidence without a finite
bound, missing or ambiguous cards, and identity mismatches do not promote a
row; `owned` rows are never imported. Rental History refresh expands the bounded
native GET/Turbo More pages, including for positive-only direct-entry checks.
Discovery uses complete active/inactive observations: confirmed absence/expiry
explicitly clears the grant. A previously known quota or paid Source retains
its mode on an otherwise unknown row after verified expiry. The quota Source
may qualify for the existing Work Ticket pass, and the paid Source is skipped.
Incomplete or ambiguous history cannot clear grants. Refresh never consumes a
resource or changes Item/Run/Artifact state. A trusted free grant retains its
mode and existing expiry when ordinary active history confirms it. Known quota
and paid Sources refresh their grant from each fresh finite history observation.
The lookup is metadata-only and does not open an episode or invoke an access
control.

Rental History can contain the current rental and expired earlier rentals for
the same episode (confirmed for the reported Chapter 54 on 2026-12-25 JST).
After all bounded native pages are read, one exact valid active card plus only
exact explicitly expired cards yields the active grant. All-expired cards prove
inactivity. Multiple active cards or any hidden, malformed, out-of-bound, or
outside-collection target card remain unknown. Native row indices, paging and
fresh-response checks still apply; no card is selected by its list position.
Existing-grant preflight uses the same resolution. The standalone single-card
parser continues to reject duplicate anchors.

On 2026-11-16, an isolated validation and the authorized normal-Catalog full
Discovery both recovered the previously `unknown` work-dual chapters 26, 27,
and 29 as `quota` with finite observed bounds. The normal run preserved their
Source/Item identities and states, Artifacts, acquisition flags, and work
state; its direct plan consumed no resource. Source/Viewer/rental POST counts
were zero. The evidence report is
`output/yanmaga_access_experiment/followup-active/normal-repair-v1/report.json`.
The focused unit/browser and existing-grant checks passed 96 tests, with 0
skips and 126 deselected; the full suite was not rerun.

A public-free row requires one visible `.mod-episode-point--free` element with
exact text `無料`, the exact class name, and computed color
`rgb(220, 0, 0)`. It must have no `.by_wait` or `.js-modal` marker, no exact
`初回無料` label, and no separate exact `無料` badge in
the native `mod-episode-point*` family. This proof is accepted only on a
verified anonymous or authenticated work document.

A first-free row requires a verified authenticated work document, exactly one
`.mod-episode-point--free` marker in the row, exactly one first-free marker,
exact text `初回無料`, and the exact class-token set
`{"mod-episode-point--free", "by_first_time"}`. Wait/modal markers, a public-red
marker, or another conflicting native free badge leave it `unknown`. A numeric
normal point badge may coexist, as observed in the sample. The classifier also
requires the total free-marker count to be exactly one, so any extra or unknown
free badge fails closed.

A point-only row requires a verified anonymous or authenticated work document,
`data-is-free="false"`, and exactly one visible innermost point badge with the
exact class `mod-episode-point--normal` or `mod-episode-point` and a positive
ASCII integer price. The native icon wrapper is not counted again as a second
price. Free/first-free/wait markers or conflicting labels prevent this paid
classification. Zero, malformed, hidden, duplicate, and unknown price badges
stay `unknown`. Free, wait, and confirmed finite Rental History grants retain
precedence; a price alone observes no grant and does not clear a stored grant.
The existing Policy excludes paid rows without a future grant from Batch.
For a paid row with no stored grant, its skip reason is `paid`, so Inventory
counts it as paid rather than unknown. Invalid/expired-grant diagnostics retain
their existing reasons and active-grant direct access remains unchanged.
Full Discovery refreshes existing Sources through the ordinary Catalog upsert.
When a point-only observation replaces a previous free/quota mode with `paid`,
the stored grant expiry is preserved, so the existing active-grant Policy path
still applies.

On 2026-11-18, shared-CDP listing inspection confirmed point-only rows for
妹は知っている chapters 96/97 (70 points) and パラレルパラダイス chapters
345/346/347 (90 points), with `data-is-free="false"` and the native numeric
normal badge. No episode or paid control was opened during that inspection.
Post-change Full Discovery through the ordinary service completed against an
isolated Catalog backup: 98 rows (free 6 / quota 90 / paid 2) and 348 rows
(free 7 / quota 338 / paid 3), with no unknown rows. The five existing Sources
retained their identities; Item states, grants, Artifacts, Runs and work-resource
states were unchanged. Episode/Viewer/non-GET requests were zero. The normal
Catalog was not written. Evidence: `.tmp/yanmaga-point-paid-live-20261118/report.json`.
The affected Discovery/Policy/Adapter unit and Discovery browser tests passed
179 cases in two runs, with zero skipped. After the Policy skip-reason change,
the Policy/Inventory/GUI model group passed 95 tests, with zero skipped.
InventoryService and the GUI status projection on the isolated live Catalog
confirmed paid counts 2/3, unknown 0, and `候補あり` for both works.
`ruff check src tests --no-cache` passed.
Viewer/capture Integration, Research and the full repository suite were not
rerun for this site-local classification change.

Anonymous proof still requires a visible sign-in link, no sign-out or visible
`/mypage` link, current work-document identity, and explicit consistent
`ep.is_logged_in=false` evidence. Positive authenticated proof uses the
observed visible same-origin `/mypage` link with exact path and no credentials,
query, or fragment; no sign-in link; current work-document identity; and no
telemetry overflow. Analytics is supporting evidence only: it may be absent,
but any observed state must be `true`. The observer remains main-frame bound,
resets on navigation, reads only the exact login field, and is detached on all
exit paths.

The Stage 01 `work-dual` snapshot was a historical checkpoint: two first-free
rows were visible in the initial viewport, and its complete 57-row listing
contained 27 first-free rows, 8 public-free rows, and 22 then-unclassified
rows. The wait marker was positively identified and added to the current
classifier in Stage 03; later authenticated Rental History recovery is
described above. This does not establish paid-only or daily-limit behavior. A separate
temporary empty-context comparison saw no `/mypage` link, two sign-in links,
and false login telemetry. No episode or access CTA was opened in Stage 01. A
read-only request observer found analytics POSTs to third-party hosts only and
no first-party Yanmaga POST during that sampled listing read.

All listed rows remain `available=True`. Yanmaga sends `free_until=None` on
each refresh because no explicit free expiry was observed; the existing Catalog
refresh contract clears stale free expiry. No grant is observed, so
`access_granted_until_observed=False` preserves an existing Catalog grant; an
explicitly observed null is authoritative and clears it. Stage 01 had no live
grant evidence. The daily-limit notice scope for red rows remains unknown.
`access_checked_at` and `last_seen_at` use the current aware UTC time.

During Stage 01, the capture adapter remained anonymous-only. Stage 02 adds
the bounded authenticated first-free entry path described above. C8 verified
the existing-grant production capture flow for the selected target; a complete
fresh-first-free capture remains unverified. Missing/contradictory evidence, unknown markers, and unsupported
row identity remain fail-closed. List expansion accepts the observed native
150-row page when `data-limit` is absent, or an explicit canonical integer
limit in 1..150. Empty/malformed limits, unknown offset/sort/path, duplicate
rows, insertion-order drift, and a next offset other than old offset plus
added rows fail closed. The 100-expansion/5,000-row bounds remain. A shared-CDP
read-only check on 2026-11-17 reproduced the former missing-limit error for
サタノファニ, then observed 10→160→310→348 rows, final limit=38 and control
exhaustion. The corrected ordinary DiscoveryService with an isolated Catalog
completed 348 Sources and positions 1..348. Synthetic browser tests cover this
three-page shape and failed-full Catalog preservation. Discovery never opens
an episode to classify access. Row attributes such as `data-is-free` and
`data-modal` are not authoritative: the sampled first-free rows had
`data-is-free="false"` and `data-modal="registration"` without `.js-modal`.

## Stage 02 Discovery sort identity correction (accepted sub-gate)

The initial C sort implementation expected canonical and og:url to stay on the
unqueried work URL after an oldest-first UI navigation. A bounded read-only
production Discovery diagnostic found that the actual sorted work document,
canonical, and og:url all used the same exact-work `?sort=older` shape. Discovery
therefore stopped with the allowlisted reason `redirected_to_different_work_or_route`.
The diagnostic confirmed one base GET and one oldest-sort GET (both HTTP 200),
then no More click attempt, no continuation XHR, no metadata helper call, and no
Source or Viewer route. It used zero additional rights; no first-party non-GET
was observed, and 30 foreign non-GET attempts were aborted.

Discovery now accepts either a matching unqueried canonical/og:url pair, or a
matching exact `?sort=older` pair only when the same inspected document has the
exact same-work older URL and the unique observed oldest-first control is active.
Mixed pairs, extra or duplicate query fields, fragments, userinfo, foreign or duplicate
identity tags, and sorted identity without that UI proof fail closed. Public
input work URLs, episode URLs, and Source targets remain queryless. Legacy pages
without sort controls retain their existing base-URL contract.

A separate earlier read-only Rental History check observed the exact target
card with H=22 and matched it through one same-origin no-store HTML GET (HTTP
200, 33,971 bytes, Age absent, private max-age=0 must-revalidate). The request
started at 2026-11-15 03:10:49.892907 UTC. The then-current diagnostic
recorded 2026-11-16 00:10:49.892907 UTC (GET start plus 21 hours) as its
countdown-derived result; it was not an absolute site expiry. The current
runtime rule is more conservative: `site_countdown_lower_bound` is GET start
plus (H - 1) hours minus 5 seconds, yielding 2026-11-16 00:10:44.892907 UTC
(09:10:44.892907 JST) for H=22. This is also a lower bound, not an absolute
expiry. This countdown observation predates later Lead-authorized
metadata-only listing probes. The latest bounded probe used zero
additional rights and zero Source/Viewer requests, called the production
helper once, and confirmed H=17 with a finite conservative lower bound. This
verifies the helper on the exact already-open target only; it does not verify
production capture or retry recovery.

The production failure document exposed one exact More control with offset 5,
limit 47, older sort, and same-work episodes path. That control was not clicked
in this diagnostic. Synthetic browser fixtures cover the exact sorted identity
pair, the compatible base pair, mixed and unknown query forms, duplicate query
tags, fragments, duplicate canonical/og tags, and sorted identity without a
matching current document or UI proof. Discovery unit tests passed 31 cases;
the Yanmaga Discovery browser file passed 49 cases with 0 skips. The canonical/og follow-up was accepted with independent BLOCKING 0. Stage 02
capture and immediate grant persistence remain incomplete.

## Viewer and capture

`YanmagaAdapter` validates the saved public episode URL against the configured
`<decoded-work-slug>:<episode-id>` and enters it directly. Capture initialization
never opens the work listing, expands More, or invokes Full Discovery. The
reader's unique menu title fields and same-work `detail_story` link supply
Adapter metadata; Batch's explicit Catalog metadata retains its normal priority.

A public episode GET may itself start first-free rental. This is an intentional
entry operation, including for manual `auto`/`direct`. The Adapter never retries
that GET or selects another resource. When the exact first-free completion notice
is present, the existing same-viewer/body/counter/no-gate proof is required.
With a Batch grant observer, a fresh exact finite hourly Rental History grant is
saved synchronously before capture. Without an observer the readable episode may
complete, and the diagnostic state is `discovery_required`; no expiry is invented.
If the initial Runner navigation fails before initialization, no post-navigation
metadata retry is started. Run explicit Full Discovery to refresh changed site
state and recover a finite active rental before replanning the failed Item.
Internal Full-Discovery-based markerless grant recovery has been removed.

An existing stored grant retains its stronger pre-entry contract: the initial
safe account document is `/mypage`; the saved expiry must still be future and
fresh exact Rental History must be active before one Source GET. Expired,
missing, duplicate, conflicting, or unknown evidence stops before Source entry.
This account check never expands a work's episode listing or extends the grant.

`quota/work_ticket`, including grant-only, also starts with the safe account
document and complete bounded Rental History. An active target rental without
a trusted saved grant stops and requires Discovery. After proven absence or an
expired rental, one Source GET displays the native modal. Its exact same-target
POST form, authentication, charge, period and enabled submitter are the live
resource authority; no listing-row marker is needed. Only one normal click is
allowed. The distinct work-ticket notice, fresh active history, consumption
recording and grant-only no-capture contracts remain unchanged. `direct` never
clicks a wait-ticket or paid form.

The public episode route normally redirects to
`/viewer/comics/<same-slug>/<same-episode-id>`. Live navigation also showed the
viewer route with one `cid` query field containing 20 ASCII alphanumeric
characters. The reader identity is always taken from the strict path; only no
query or this single observed query shape is accepted. Duplicate, additional,
malformed query data, credentials, fragments, or a different host/work/episode
are rejected. The opaque `cid` is not included in adapter-owned metadata, and
the original public `source_url` remains the Manifest source. Generic Core
failure diagnostics record the current page URL and can therefore contain this
opaque query value; those ignored diagnostic artifacts are sensitive and must
not be committed.

### Captured pixels and source attribution

No complete page image was observed in the upstream responses. The matching
upstream JPEG is a shuffled tile atlas; the viewer draws those tiles into three
canvas segments and encodes each segment as JPEG at quality 0.9 before creating
the body-image Blob. The saved page is therefore not an unchanged original
server image or the original segment bytes.

For the verified 1125- and 1127-pixel logical-page profiles, the observer runs only in the top-level
Yanmaga viewer document and copies RGBA pixels only immediately before the
observed JPEG encoding call. It associates a copy with a visible segment only
when the generated JPEG payload, the `Blob` bytes, and the `blob:` image source
have one unique fresh candidate with an exact byte match. Regenerated segments
with repeated JPEG payloads additionally require the immediately preceding
same-payload candidate to remain bound, retain its immutable pixels, and carry
complete validated history. The old and fresh dimensions and every RGBA byte
must match; this comparison runs after asynchronous Blob reading, outside the
viewer hooks. A collision with different RGBA, released/rejected history, or
multiple fresh matches remains unavailable. A rejected new Blob preserves any
earlier proven binding. The candidate/pixel/URL limits remain unchanged.
Ambiguous matches, missing or changed sources,
hook conflicts, budget overflow, non-opaque pixels, or unverified styles
reject the native group. The hook preserves the viewer's original call,
arguments, return value, and exceptions and is removed on adapter cleanup.

The logical `.pt-img` box must match exactly one of two live-verified profiles
at 1.125 CSS scale (logical box tolerance 0.03 CSS px):

| Logical page | Source segments | Verified sample |
| --- | --- | --- |
| 1125×1600 | 1127×536, 1127×536, 1127×538 | Existing 36-page and 62-page samples |
| 1127×1600 | 1129×536, 1129×536, 1129×538 | Parallel Paradise Chapter 345 |

Unknown widths and mixed page/segment profiles remain unsupported; dimensions
are not guessed from an image width alone. The encoder and final Adapter guard
also validate the selected profile. The verified nested DOM is one `.pt-img`
containing three absolute clipped segment hosts, each with one image, at
logical Y offsets 0, 532, and 1064. They
overlap in DOM paint order, and the outer viewer may add a 0 or 2 CSS px right
gutter. The adapter composites the verified pre-JPEG pixels in that order and
crops to the selected logical page, excluding the viewer gutter. It permits
only the observed normal inner/host/image styles and pure horizontal wrapper
translation. The observed host `::after` is accepted only with an exact empty,
fully transparent, non-painting computed style; other generated paint is
rejected. Page/host/image geometry, source bindings, and computed-style proof
are rechecked before accepting the page and atomically across the captured
spread.

The regenerated-segment correction was live verified on `双星のアポクリファ`
Chapter 53: 16 native WebP pages and positive END, including nine regenerated
segment bindings, with zero PNG fallback. The isolated genuine Manifest, ZIP,
and audit are under `output/yanmaga-png-investigation/fixed/`. This confirms the
observed chapter/layout only; missing historical pixels still require fallback.

If pre-JPEG capture reports `segment_source_not_exactly_bound` or
`capture_buffer_overflow`, the next level uses the actual selected DOM images
at intrinsic resolution. Each
browser-owned Blob must have bounded JPEG MIME/signature/Content-Length/body
(at most 1 MiB); current image references, immutable URLs, complete geometry
and style proof, opaque sRGB pixels, and final atomic group proof are required.
The group is composed at the same profile-specific native offsets/crop and saved as
lossless WebP after exact RGBA round-trip verification. No remote resource is
fetched and no pre-JPEG attribution is inferred. Other failures retain PNG.
Buffer exhaustion disables further observer copies without raising any cap;
only this specific overflow permits the independently proven decoded path.
Hook conflicts and other overflow reasons remain rejected. The cumulative
32 MiB encoded-history cap includes retained payload keys even after a page's
raw pixels are released. A long chapter can therefore exhaust it with low
current raw-pixel usage; the 256 MiB raw-pixel cap is independent.
This path records `decoded_viewer_segment_lossless_webp`,
`decoded_visible_image_composition`, and `pre_jpeg_pixels_used=false`; ordinary
pre-JPEG successes set the last flag true. Both pixel paths keep
`source_native_bytes_used=false` and `source_native_pixels_used=true`.
The original native fallback reason is retained; failed decoded attempts also
record `decoded_failure_reason`. Current decoded JPEG pixels are distinct from
pre-JPEG canvas pixels and unchanged original server-page bytes.

`scripts/prepare_recrawl.py --site yanmaga` now supports WebP as preferred and
PNG as fallback, without a positional PNG exception. Its default is dry-run;
`--apply` uses the existing archive-backup and Item-to-pending behavior and
does not itself crawl or spend a right. The normal Chapter 53 dry-run classified
its existing 9-WebP/7-PNG archive as one `FALLBACK_INCLUDED` candidate. No normal
Catalog apply or archive replacement was performed during this fix.

The page is encoded as single-frame lossless WebP (`VP8L`). The encoder checks
opaque pixels and verifies that decoding the WebP reproduces the composed RGBA
pixels exactly. Successful captures use `image/webp` / `.webp`, dimensions
1125×1600 or 1127×1600, and metadata distinguishes reconstructed pre-JPEG viewer pixels
from original bytes (`source_native_bytes_used=false`,
`source_native_pixels_used=true`). Failed proof or encoding uses the existing
rendered locator PNG fallback, except the binding/buffer failures that can first
use the decoded-image level described above. Groups stay at one capture level,
and the explicit fallback reason is retained. PNG is 1266/1268×1800 for the verified
2560×1800 viewport; it is not described as source-native bytes.

The supported reader shape, verified in 36- and 62-page episodes, has a native
page counter and direct `#content-pN` body wrappers, with two consecutive pages
visible as a spread. The adapter uses a bounded normal-keyboard rewind to page
1 and captures unseen native page IDs in order. Every segment must span the
wrapper from left to right within a 3 CSS-pixel rounding tolerance; the final
segment must end between 4 pixels above and 3 pixels below the wrapper bottom.
This matches measured rendered-layout overlap and rejects narrow or oversized
segments; it does not infer arbitrary crops.

At native counter 1, initialization may encounter the observed previous-episode
prompt. A single visible `#wrap-popup` must contain the direct header with exact
`前の話を読みますか？` and one enabled visible direct footer button
`button#popup-cancel-btn` with exact `キャンセル`. The Adapter clicks Cancel
once, waits at most two seconds for dismissal, and revalidates the unchanged
route, first-page counter and total. It then requires the existing stable
hidden-menu/body-ownership proof. It never follows the popup's Read link.
Unknown/duplicate/changed prompts fail closed. Metadata records
`previous_episode_prompt_cancelled`.

The counter can advance before the slide layout. While waiting for the same
turn, a still-stable old captured frame is treated as pending within the
original deadline, without another key press. A new uncaptured body must pass
the usual stable/identity/geometry checks; a layout that never arrives times
out. Initial load and rewind now require the counter's body wrapper to be
visible too, before accepting a stable snapshot or the restored first page.
Diagnostics include the counter, visible/captured indices, entry mode and
terminal-response state. The legacy `history_grant_recovery_state` field stays
`not_attempted`; internal Discovery recovery is no longer performed.

The final spread can lead to a separate terminal-only screen: Chapter 15's
15 body pages were followed by native `-/15`, with every body offscreen to the
right and only the rental card visible. Ordinary body-counter parsing remains
unchanged. The private terminal mode requires exact caption ID/ancestry,
N=1 or N>=3 within the existing bound, the loaded final N wrapper's geometry, zero
visible bodies, and the observed 1272×1800 rental slot in the viewport's right
half. The whole card must be unobstructed at its center and eight perimeter
points. All 1..N body pages and a verified terminal branch remain mandatory;
next/read title/control fields must also match the current-episode native response.
The internal terminal position N+1 never becomes a content identity or image.
Initialization can rewind this known shape through the existing bounded normal
UI path; the dash alone never authorizes completion. The same bounded wait
allows the counter to precede the slide animation without another key press.
Metadata preserves the dash counter and `terminal_only` while explicitly
setting `native_counter_complete=false`. It does not activate any rental CTA.
The Chapter 15 live Batch verification completed all 15 native WebP pages,
positive END, ZIP and Completed in an isolated copy, with the same stored grant
and no new resource use. Genuine outputs and independent audit are under
`output/yanmaga-png-investigation/fixed-odd15-stable/`. Ordinary counter parsing
and content identity still reject terminal-only positions. Chapter 2 part 2
(Item 49662 / Source 49969) also proved this layout with even N=26 and a
next/read card. The former odd-only restriction caused a change-wait timeout
after all 26 pages were saved. Both parities now use the same exact layout,
complete capture sequence and terminal-card proof. A fresh isolated Runner
check reached END at `-/26` with max_pages=26; all 26 saved image hashes
matched the original failed run, with no first-party non-GET attempt or new
first-free use. Evidence is under `.tmp/yanmaga-even-terminal/`.
Two-page dash states and other layouts remain unsupported.

The single-page member-free illustration (Item 49770 / Source 50077) verified
the one-body variant: the delivered reader's D menu-toggle key hides the
known initial overlay without a second body page. The adapter presses it
once only when the single page is obstructed by that known menu, then waits
for the same route/counter, hidden zero-size menu and clear stable body.
An already hidden menu receives no toggle. After saving index 1, one native
next turn can reach the observed `-/1` terminal-only slot. The existing exact
layout, complete capture sequence and positive card proof remain mandatory;
no terminal image or fabricated page 2 is captured. The live isolated Runner
saved one 1125x1600 native lossless WebP and reached END at max_pages=1, with
zero first-party non-GET attempts or new first-free entry.

That terminal also verified a ready-wait CTA: exact label `「待つと無料....！」で読む`,
native `form.ga-viewer-rental-free-wait` with same-origin POST `/viewer/rental`,
one hidden 20-alphanumeric episode code and `free_rental_if_wait` type, a loaded
same-code thumbnail and no required point cost. Its title and form fields must match
the same-episode native response described below. Other
terminal controls or malformed/conflicting proof stop. The CTA is only read;
the adapter neither clicks it nor changes ticket/Policy behavior. Diagnostics
include `ready_wait_rental_exact`. Evidence: `.tmp/yanmaga-single-page/`.

Completion requires every body index to be captured, the same requested
reader route, the known final counter or exact terminal-only layout, a hidden
menu, and the existing stable viewport/ownership/geometry and exact CTA checks.
The final card must additionally match the reader's own native response for
this current episode. No next-episode control is activated.

`terminal.py` observes only the main frame's native GET/XHR or fetch to
`/viewer/rental_episode`. It requires exactly `jdcn`, `random_identification`,
`viewer_type=comics`, and the observed `vm=2`; the episode ID must match the
requested target and the 20-character content code must match the viewer's cid
when present. A nonredirected 200 HTML response, at most 512 KiB, must contain
one top-level `#rental`. A shared detached/live DOM projection compares the
title, work title, control href/data-viewer-path, wait text/clock asset,
form action/method/content code/rental type, required cost and share-control
count. Geometry, CSRF, account balances and analytics are excluded. The reader
fills the share URL after insertion; the existing engagement proof separately
validates its current-source URL. Raw HTML and tokens are not retained.

Only the newest eligible request in the current main document can provide
proof. Navigation invalidates old evidence; processing is bounded to four
pending requests/tasks and ten seconds per response. The same endpoint also
serves the native popup iframe document (`popup=true`): that separate surface
neither supplies nor invalidates main-reader evidence. Page close/next prepare
detaches listeners and cancels tasks. Pixel-observer disposal keeps terminal
evidence available for final metadata.

Signup additionally matches its strict `forward` ID to the reader menu's
same-work next link. Wait-countdown, ready-wait and point-rental cards retain
their exact native structure/action/label checks, with the source-bound response
replacing listing-title adjacency. The author-follow-only branch requires no
native next link; engagement retains its current-episode forms/share proof.
Missing responses, altered titles/forms, wrong IDs/codes, duplicate roots,
unknown request shapes, wrong MIME/status, oversize HTML, hidden or obstructed
cards, access gates and incomplete body sequences cannot prove END.

A fresh reader can show the native full-screen `#menu` over its first page. The
adapter tolerates only the observed menu/header/controller/transparent-overlay
combination during initialization, advances one body page with the normal
keyboard control, then rewinds to page 1. Capture begins only after the menu is
proven `display:none` with zero dimensions and all eight perimeter hit tests
belong to each captured body wrapper. The verified spread wrappers overlap by
2 CSS px; perimeter samples use a 4 px inset so each sample lies outside that
measured sibling overlap. A separate overlay within the inset still fails
before saving the page; no CSS is changed to conceal reader controls.
For the verified one-page variant, the native D key and strict unchanged-page
wait above replace the page-2 roundtrip. Multiple-page readers retain the
existing roundtrip.

## Batch

`YanmagaSitePolicy` admits a valid available `free` source directly. A
`quota` or `paid` source is also direct only when Catalog has a valid aware
future confirmed grant. Without one, a validated wait-free `quota` source may
use one work-scoped `work_ticket` pass with after-observed-consumption
persistence. Grant-only supports that resource and excludes ordinary `free`
and first-free rows. Invalid or expired grants do not become direct.
`free_until=None` is allowed because current Discovery
explicitly refreshes public-free rows with no observed deadline; NULL alone
does not create a free classification. A valid aware future timestamp is
allowed, while expired/equal, malformed, or timezone-naive expiry values are
ineligible. The shared Planner parses free timestamps before calling Policy,
so a malformed persisted timestamp can fail the whole plan with
`BatchPlanningError`; the shared Planner keeps its existing fail-closed behavior.

The normal Batch Executor creates a fresh Adapter and binds the exact saved
target. Entry uses the direct Source/account checks above, with no work listing
or Full Discovery. The Source modal supplies the exact work-ticket authority.
Source GET may consume first-free access; initial navigation failure is recovered
through explicit Full Discovery, without an automatic second entry.
Wait countdown parsing accepts the observed exact `残りH時間` or `残りD日`
field only when the explicit wait/trusted-history bound permits it (up to 72
hours); ordinary first-free history remains capped at 23 hours and does not
accept day fields. A day countdown D=1..3 yields `site_day_countdown_estimate`
at observation start plus D days minus one hour and five seconds. This is an
eligibility estimate in the existing `access_granted_until`, not an exact
deadline or proven lower bound. Even with a future stored estimate, the exact
active rental must be reconfirmed before Source entry. Unknown/expired history
does not authorize entry or ticket fallback. Hour evidence remains distinct;
H=1 still has no finite lower bound. No fixed grant duration is synthesized.
Entry-only writes no page Manifest or Progress state, captures no image,
creates no ZIP, and leaves the Item pending; failure diagnostics are
metadata-only. Normal capture, positive END, and packaging checks remain strict.
Yanmaga's `prepare_entry_only_page()` skips its capture-only native pixel
observer on the fresh Batch-owned Page; no general Page-reuse guarantee is
added for a Page that already has that observer.

### Stage 03 live and test status

Read-only Discovery observed the image-only wait marker on 22 of 57 `work-dual`
rows and 29 of 37 `work-novel` rows, plus the exact charged label. Read-only
Source GETs for dual chapter 29 and novel chapter 10 showed the exact modal,
three-day period, and episode-bound `/by_free_waits` form. Run 9 stopped before
submit because the client-rendered modal was not yet visible. Run 10 emitted one
native ticket POST, but the then-current production postcondition did not latch
or persist the use. Root later verified the exact native notice, Viewer, and
active history from retained evidence and applied one frozen history observation
to Source 25/work state. Its bound is anchored at observation time, not a claim
about the exact POST timestamp.

Novel chapter 10 grant-only then succeeded with one native wait-ticket POST,
`stop_reason=entry_confirmed`, zero pages, Item 26 pending, and no Artifact. Its
Source grant expiry is `2026-11-17T09:35:11.467066+09:00`; quota start and work
last-consumed time are `2026-11-16T09:35:16.467066+09:00`. Source=3 and Viewer=2
are request totals; route types were not recorded. The successful automatic
notice/history confirmation and persistence are covered by
`stage03/novel/grant_only-report.json`.

Dual chapter 29 same-grant retry attempt 3 had Source=1, Viewer=1, and no native
ticket POST. It saved 13 pages, then failed before END with a reader-gate
timeout; no Artifact was created and the grant remained unchanged. Attempt 4
saved all 14 body pages but failed to recognize the terminal boundary, with no
Artifact. A5 later completed the same target with 14 pages and positive END;
Root audited the genuine Manifest and ZIP. The stored grant and work cooldown
remained unchanged, and no ticket POST occurred. The observed next-chapter card under the
unique `#rental` auxiliary includes point and rental-short metadata; the gate
now excludes the exact `.episode-modal-point`,
`dl.episode-modal-point--posession`,
`dl.episode-modal-point--necessary`, and `.episode-modal-short` nodes there.
Semantic dialogs remain gates, and the existing body ownership, pixel, and END
checks are unchanged. The observed inline wait countdown terminal variant is
accepted only with the current-episode native response binding and no
next/read or signup CTA present. No further ticket action is authorized.

Wait/trusted history accepts exact `残りH時間` or `残りD日` within the explicit
72-hour bound. Day fields use observation start plus D days minus one hour and
five seconds as `site_day_countdown_estimate`, including D=1. Source entry
still requires fresh active history. H=1 remains active without finite expiry.
First-free remains limited to 23-hour hour notation; no fixed grant period is
invented.

Focused synthetic checks: Rental History browser tests 37; wait-ticket/rental-
form adapter browser selection 18 passed / 106 deselected; first-free regression
selection 15 passed / 109 deselected; adapter and policy unit files 41 passed.
The first-free selection initially exposed six cases with a stale fixed-time
fixture; it now uses a test-relative observation and passes. Independent review
of the notice/day/late-record changes passed BLOCKING 0. Five focused browser
cases cover the observed terminal countdown branch, and the Yanmaga adapter
unit file passed 10 tests. Stage 03 is accepted with qualified composite
evidence and independent BLOCKING 0. Post-capture full/incremental Discovery
preserved the target, grant, and artifacts with zero Source, Viewer, or native
rental POST activity. Stage 04 A6/A7 captures, independent Tester audits, and
the 261-test affected scope passed with 0 skips and 305 deselections. The final
Reviewer gate passed with independent BLOCKING 0; the full-suite run was controlled-stopped and
is not a full pass.

## Verification and limits

Synthetic Unit and browser-backed Discovery tests cover strict URL identity,
free marker/anonymous proof, initial-free badge conflicts, telemetry conflict,
subframe and overflow rejection, listener cleanup, hidden/foreign rows,
canonical mismatch, sort drift, unsupported paging, no-progress and failed
continuation requests, native expansion/order, full/repeat and
latest-first incremental Catalog behavior, access refresh, failed-full
preservation, completed Artifact retention, and duplicate pagination rows.
The real shared-CDP run on `ウサギとカメのゆる山歩` observed 13 unique rows after
native continuation exhaustion. Full Discovery completed 13 records;
incremental observed the five-item shared known streak. The current snapshot
classified five rows `free` and eight `unknown`, with global positions 1–13.
No episode was opened during this Phase 02 verification. This proves the
currently served listing snapshot, not the site's lifetime or unpublished
catalog.

The first Phase 03 shared-CDP run used rendered locator PNGs; that run is now
historical evidence of the safe fallback path. The N2 source-native-pixel
follow-up on the same red-free Chapter 1 completed with `stop_state=end`, a
36-page Manifest, and 36 `image/webp` files at 1125×1600, all using
`native_pre_jpeg_lossless_webp` with no fallback. An independent offline audit
found 36 distinct hashes, matched every file to its Manifest fingerprint,
decoded every file as one VP8L frame, and confirmed fully opaque pixels.
Pages 1, 18, and 36 were visually compared with the earlier rendered controls:
they contain the same full body page without reader UI, ads, or rental overlay;
this visual comparison is not a byte-identity claim. The WebP encoder itself
verifies exact RGBA round-trip equality for each accepted capture. Manifest
`source_url` remains the public episode URL. No next-episode control or paid
resource was activated. The current normal Chapter 11 native-WebP Batch/ZIP E2E
passed below; independent all-20-page RGBA reference equality also passed.

The observer retains copied source pixels under a fixed 256 MiB
(`268,435,456` byte) raw-pixel cap. This is not a preallocation and does not
measure total JavaScript heap or Chrome RSS. Other bounds remain 192 total
candidates, 48 pending candidates/tasks, 32 MiB encoded payload characters,
192 URL bindings, and 1 MiB per segment. No compression occurs in viewer hooks.
The cap covers the known 36-page profile's 108 source segments totaling
261,283,680 bytes (about 249.2 MiB), with finite remaining capacity. It is not
a claim about other layouts or whole-process memory.

A browser-backed eager-preload test binds 60 exact canvas/Blob candidates
before capture, retains 145,157,600 bytes, captures page 1 as native WebP, and
checks one-page release accounting. A separate numeric-boundary case verifies
acceptance exactly at the limit and rejection of the next segment before pixel
copy. The current Unit + browser Integration selection passed **76 tests**,
**0 skipped**, with 23 existing pytest-asyncio/Python 3.14 deprecation warnings
(209.57 seconds). Full `ruff check src tests` passed. Both the N2 capture and N4
cap changes have independent Reviewer BLOCKING 0. The earlier Chapter 11 Batch
ZIP result was for the historical rendered-PNG path; the current native-WebP
packaging result is recorded below.

A bounded isolated normal Chapter 11 CLI run with `--max-pages 1` observed 21
exact-bound candidates / 50,805,160 raw bytes before its first capture,
5,807,040 encoded characters, no in-flight reads or observer errors, and a
native 1125×1600 WebP for page 1. Releasing that page reduced retained pixels
to 43,547,280 bytes. The command intentionally stopped at the one-page limit
and exited 1; it did not reach END, ZIP, Artifact, or Completed. That diagnostic
did not establish page IDs for every other retained candidate. A later normal
Chapter 11 native-WebP Batch/ZIP E2E passed; the one-page diagnostic itself did
not reach END or packaging.

The shared Discovery service currently uses a known-source streak of five;
Yanmaga does not override that shared behavior. The authority documents also
mention a default of two, so that shared discrepancy remains unchanged and is
recorded for follow-up without broadening this adapter.

The daily-limit applicability to the red-free state and broader Yanmaga reader
layouts remain unverified. Phase 03 passed independent review with BLOCKING 0,
including the bounded geometry hardening re-review. Phase 04 Batch
policy/registry and synthetic Batch-to-ZIP/Completed behavior passed
independent review with BLOCKING 0.

The first isolated Phase 05 normal-CLI attempt selected Chapter 11 as the first
eligible candidate, captured 20 body pages, and failed closed at the chapter
boundary because its next episode is a registration-only signup card. It
created no ZIP or successful Artifact and did not mark the Catalog Item
Completed. The attempt also exposed first-page reader chrome on a fresh viewer.
A corrected official-menu roundtrip produced a clean first-page capture. A
subsequent retry failed before capture because a 1 px perimeter sample on p3
landed on the adjacent validated p2 wrapper at their measured 2 px overlap;
the same points 4 px inward belonged to p3. The adapter now uses the measured
4 px inset; the geometry fix passed independent review.

The next retry failed after 20 body PNGs because the signup URL's `forward`
query was not supported yet. Read-only comparison showed its single 32-lowercase-
hex value matched the unique immediately following row in the fresh same-work
listing, and the visible rental title matched that row's normalized title. The
CTA was not activated. The adapter now accepts only that strict token-to-row
binding; it does not interpret the token as a URL or navigate to the CTA.

The current independent ordinary CLI E2E passed for the observed Chapter 11
candidate using the N2 native-WebP capture path. Full Discovery returned 13,
incremental returned five known rows, and the first plan contained five
`free/direct` candidates, eight `unknown` skips, and quota 0. Normal Planner
order selected Item/Source 2 (`aac67662e0d47437726ee7034126a8ea`).
`batch run --limit 1` exited 0 with `stop_reason=end` and a successful 20-page
CrawlRun. All 20 ordered Manifest entries are native-pixel 1125×1600 lossless
WebP (`VP8L`), with distinct hashes and no fallback. The ZIP contains exactly
those ordered Manifest pages, passes CRC, and every payload matches its
Manifest fingerprint. Archive SHA-256 is
`8d32c1ba953e2093e4c42945ce8bd1c2ff940884d2c343f6b68dc5ba6d4232b5`, size
18,830,115 bytes; Manifest snapshot SHA-256 is
`e4d0bdec2c96606023a10c085dd100d8c952b5a598f9e6343f50ea7da2d68daa`. Tester
and Root independently audited all 20 members. Tester visually checked
first/middle/last body pages; Root's all-page contact sheet showed body pages
without reader UI or terminal-card contamination. The Artifact is present and
matches the archive; Item 2 is completed. Full/incremental rediscovery
preserved Source/Item IDs, positions, completion time, and Artifact; the final
plan had four direct, eight unknown, and one completed skip. No ticket, point,
grant, login, purchase, quota, signup, or next-episode action occurred.

The run is isolated under `output/yanmaga_experiment/nv-e2e3/q/primary/`.
The Watchlist explicitly supplied label `yanmaga-usagi`; this is not an
assertion about the site's displayed work title. Detailed independent audits
are `archive-audit.json` and `root-independent-audit.json` in that folder.
The prior Chapter 11 E2E under `phase05-independent-token/` remains historical
evidence for the rendered-PNG path.

The unique task metrics file was emitted to the CLI's default `output/metrics`
location and moved by exact path into isolated QA; the Watchlist, Catalog,
archive, and capture output used dedicated paths throughout. The Phase 05
independent Reviewer accepted the implementation and documentation with
BLOCKING 0; the N2 capture and N4 cap reviews also passed with BLOCKING 0. The
implementation commit recorded in the progress ledger predates the N2/N4
follow-ups. The CLI E2E verifies one currently free candidate and the observed
reader layout only. The site's daily-free-limit applicability remains unknown,
missing or conflicting anonymous telemetry remains `unknown`, and other
layouts remain unsupported. A complete original server page response was not
observed in these probes. The current verified layout reconstructs pre-JPEG
viewer pixels and emits lossless WebP; `source_native_bytes_used` remains
false. The rendered locator PNG (1266/1268×1800) is retained only as the
fail-closed fallback. Independent reference capture completed 60 segments for the same 20-page Chapter 11 run without overflow, send failures, or scan errors. Pillow-composited RGBA references exactly match the decoded ZIP WebP pixels on all 20 pages; Root's independent result is recorded at `output/yanmaga_experiment/nv-e2e3/q/primary/root-independent-pixel-equality.json`. The earlier zero-snapshot control was a QA observer initialization issue, and the QA-only four-contender lock fixture passed. No production code changed for that QA harness correction.
