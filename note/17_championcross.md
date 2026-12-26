# Championcross

## Ticket Viewerの先頭広告・空白見開き（2026-12-27）

Work/Premium Ticketの通常取得・grant-onlyは、解放確認後のViewerが既知の
「先頭PR＋空白」見開きなら、公開seekを1回だけ進めて最初の本文見開きを表示する。
既存snapshot parserで方向・slot構造・幾何・seek/counterを検証し、安定した先頭
`(top-pr, top-empty)`、`mode-has-top-emptypage`、本文開始index 2を要求する。
操作前に同じ話の現在のnative閲覧権・identity・gateを再検証し、表示状態の変化が
ないことも確認する。操作後は同一layoutの最初の本文slot群への遷移と画面内の
本文Canvasを確認する。未知の空白・modalを閉じる推測操作やseek再試行はしない。

shell待機から本文確認まで元の15秒deadlineを共有する。待機時間や消費・再試行規則、
Core/Batchは変更しない。通常取得はその後に従来どおり先頭へ戻り、本文全slotを取得する。
grant-onlyではcaptureのarm/保存、Manifest、ZIP、Artifact、Item完了を行わない。
後続失敗でも確定済み消費・閲覧権を保持する。

今朝のSource 66663（BREAK BACK・8SET②、episode `79c065e603087`）はPremium消費後の
本文表示確認で停止していた。保存済み閲覧権を使う非消費CDP probeで、seek `31`、
step `2`の先頭PR＋空白、次のindex 2/3に画面外の描画済み本文Canvasを確認した。
5秒後と10秒後も先頭見開きで、閉じるdialog/buttonはなかった。Hanayume/Younganimalの
HOME/GACHA campaign dismissとは異なるViewerのlead-inである。追加チケット操作・
Catalog更新・本文保存は行っていない。

修正後は同じSourceの保存済み閲覧権を使う別のdirect CDP Pageで、現在のnative権利を
確認し、先頭で本文不可視→修正helperによるseek `31→29`→本文可視を実確認した。
checkout dispatchは0、追加消費はfalse。チケット消費直後からの同一run全工程は実サイトで
再実行していない。実サイトでの新しい消費・通常取得・ZIPの検証成功とは扱わない。

検証: 既存Premium Runner testへ先頭PR＋空白を追加し、修正前に同じ本文不可視エラーを
再現した。修正後のtargeted 16件、Adapter/Premium/Policy UnitとViewer/Premium/Premium
Batch browser Integrationの関連6ファイル345件がPASS、skip 0。未知のroot flagと
反映されないseekを検証する2件も最終assertionで再確認してPASS。Work/Premiumの
通常取得とgrant-only、1回だけのcheckout、確定grant保持、通常取得の全本文/END/ZIP、
grant-onlyのArtifactゼロ・pending維持を検証した。変更PythonファイルのRuffと
`git diff --check`はPASS。全体Ruffは変更外の既存DTZ001 2件
（`site_adapters/mangapark/discovery.py:170`、`tests/unit/test_mangapark_policy.py:122`）でFAIL。
site-localのViewer準備のみなのでfull suiteとResearch専用testsは未実行。
共通Core/Batchの契約・実装を変えていないため、`note/00_core.md`の更新は不要。

## Viewer current-row volume-store cell (2026-12-26)

The 10:27 normal Batch failed before saving any page for Item 68309 / Source
68616 (`はるかリセット・特別イラスト`, episode `62bda1b01c368`):
`Championcross episode has no settled same-document direct Viewer proof`.
Metrics recorded zero HTTP 403/429/5xx, challenge and CAPTCHA events. This is
the episode access-proof gate, separate from the earlier Incremental change.
The saved public and authenticated current rows both had exactly two direct
children: an empty `DIV.series-eplist-store-item` followed by the exact episode
link. Both rows retained the correct episode and ordinary free badge. Discovery
already accepts this observed shape; the Viewer proof still required one child.

The access snapshot now accepts the one-link shape or exactly one leading
`DIV.series-eplist-store-item` with no additional classes followed by that link.
The same structural check binds the authenticated mirror. Volume metadata is
not access evidence. Link/title uniqueness, canonical/header/Viewer Work and
episode identity, exact badge/native-rental evidence, settled ownership and
visible gate checks remain required. Unknown or duplicate siblings, wrong
store tag/classes, competing episode links and access markers outside the
access wrapper do not establish direct access. No timeout, retry, runtime,
resource consumption, native capture, shared Core or Batch code changed.

The new empty-store parameter of the existing direct Batch browser test failed
with the same error before the fix. Synthetic coverage extends that test with
ordinary empty-store, member campaign with volume metadata and existing rental
with an empty store cell through END/ZIP/Catalog completion. Additional focused
denial cases cover malformed public and authenticated rows.

Validation: targeted browser selection 29 passed / 77 deselected; disjoint
affected Adapter/Premium Unit and Viewer/Premium browser selection 265 passed /
1 failed / 29 deselected. Combined: 294 unique passes, 1 existing failure, skip
0. `test_work_ticket_native_conflict_before_proof_is_unconfirmed` still expects
two document navigations within its 50 ms reconciliation fixture but observes
one. Running that same test with the unmodified `8032cc88` access snapshot substituted
in memory reproduces the same assertion; the test failure was already recorded
in the Discovery correction below. This access-row fix does not resolve that
separate timing fixture. Changed-file Ruff and `git diff --check` pass; full
Ruff still reports the two existing Manga Park DTZ001 findings.

At verification time, the user's normal Batch was active, so no shared real-browser
operation or live retry of Source 68616 was performed for this change. Its failed CrawlRun,
pending state and original diagnostics are retained. The synthetic direct
Batch cases verify capture through END, archive contents and Catalog completion;
real-site retry of the original episode remains unverified. Full pytest and
Research tests were not run because this changes only site-local access-row
shape recognition and its production browser tests. No shared note update is
needed for Core/Batch/Discovery, whose behavior is unchanged.
Original diagnostics remain at
`output/batch/championcross/item-68309-source-68616-20261226T102705222825+0900-139d18dd0489406d9ee0c3cde6ad10ad/diagnostics/`.

## Discovery target pacing (2026-12-26)

The root `crawler.yaml` sets `discovery_inter_target_delay_ms: 15000` for
Championcross, one of the supported Comici+ sites. CLI/GUI applies it after this
target's Page/CDP cleanup and before the next target, across incremental, full
and bounded Discovery. First/single/final targets add no wait; listing-page and
Batch pacing remain independent. Config loading and the 15-second wait are
verified with fake sleep; live timing and error recovery are unverified. See
[shared runtime details](00_core.md#phase-1-runtime-settings--pacing).

## ZIP品質検査（2026-12-25）

共通 `maintenance/recrawl.py` に未登録だったArchivePolicyを追加した。既存のcapture出力に合わせ、
WebPのみはPREFERRED_ONLY、PNGを含むZIPはFALLBACK_INCLUDED、JPEG等はUNEXPECTED_FORMAT。
native codec fallbackとrendered fallbackのPNGを形式だけで区別せず、画質やprovenanceは推定しない。
CLI/終了処理/終了確定が同じpolicyを使い、所有・CRC・ページ数・SHA/サイズの検査を保持する。
取得・権利操作・出力bytesは変更していない。新たな実サイト取得や権利消費は行っていない。
関連の品質/巻統合/終了確定3ファイルは397 passed、skip 0、最終GUI6件もPASS（一部重複）。
形式・CLI表示・優先形式の無変更とGUIからの選択再取得を人工入力で検証した。詳細な未実行範囲は `00_core.md`。

**Current implementation snapshot — Discovery, Viewer, free and finite-grant direct Batch, Work/Premium Ticket resource paths, and registration/preview.**
Discovery code is in `discovery.py`, direct access proof is in `access.py`,
and the rental badge and countdown parser are in `rental.py`.
Viewer capture is in `adapter.py` and `native_capture.py`, and URL registration is in
`discovery.py`, all under
`src/screenshot_crawler/site_adapters/championcross/`. Batch policy is in
`site_policies/championcross.py`; CLI registries, `crawler.yaml` defaults,
existing GUI URL registration, and complete-list preview are connected.
Free-crawl gates remain at `runbooks/championcross-free/PROGRESS.md`.
Ticket implementation and P4 verification gates are tracked at
`runbooks/championcross-tickets/PROGRESS.md`.

## Current Discovery behavior

Incremental now uses the shared five-known boundary. The 95-known synthetic
fixture reproduced the former 95-record scan before the fix. The targeted and
disjoint affected selections passed 126 cases with zero skips. A read-only
shared-CDP check on the 906-source Work returned positions 906 through 902 after
only the Work and last numeric-range documents; no Catalog synchronization was
run. Other Works and live new-source runs remain unverified. Full details and
the comparison across all 16 sites are in
[the incremental audit](incremental_discovery_audit.md).

- Accepts only the canonical Work target
  `https://championcross.jp/series/<13 lowercase hex>`. Registration
  normalization supports an optional trailing slash and returns the canonical
  Work URL. Episode URLs are `/episodes/<13 lowercase hex>` and source identity
  is `<work-id>:<episode-id>`.
- Opens the Work route and then the required numeric ranges as separate
  exact main-document `GET`. The route must return HTTP 200 and have one exact
  matching canonical link. A redirect, unexpected main-frame navigation, or
  non-GET request to `championcross.jp` stops Discovery, except the exact
  observed `POST https://championcross.jp/api/missions` telemetry request,
  which is always aborted without failing the listing. Other POSTs are aborted
  and fatal. Shared `AccessGuard` stops on 403, 429, Cloudflare challenge
  markers, and visible CAPTCHA UI.
- Requires one `最新話から` link to the exact `/series/<work-id>/new` route,
  validates one optional no-href `...` overflow marker, and requires a complete
  contiguous numeric map starting at position 1. The live sample
  used 30 positions per nonfinal range, so the current contract requires 30
  and allows a shorter final range. Total count and number of ranges are
  derived from the listing, not fixed to the sampled Work.
- On each range document, the exact canonical URL, Work title, range map, and
  public row snapshot are read twice with a bounded settle interval. The two
  snapshots must match. Each range must contain its declared row count and
  unique canonical episode URLs. Rows retain explicit global display positions
  in oldest-first order. Full and complete-list preview read every range;
  unscoped Incremental reads ranges newest-first, stopping browser reads at
  five consecutive run-start known identities. New identities reset the streak.
  Only that validated newest prefix is yielded newest-first after guard cleanup.
  Each visited range still validates all of its up-to-30 rows. Initial runs or
  runs without a known boundary read the complete listing. Explicit scope and
  exclusion validation still read the complete listing before slicing/replay;
  their Catalog Incremental sync now also uses the common five-known stop.
  Untouched older rows and grants require Full to refresh and are never marked
  unavailable merely because an Incremental stopped early.
- The public owner is the unique `.series-eplist` without `.mode-user`, with
  one direct `.series-eplist-default.mode-last` child containing direct
  `.series-eplist-item[data-e2e="eli"]` rows. In anonymous mode it must be
  visible and positive-size. In the observed authenticated mode it is hidden;
  its ordered canonical links and titles must match the visible
  `.mode-user.mode-has-eps` mirror. The matching mirror row also provides
  corroboration for member-only campaign badges.
  An empty `.mode-no-user` mirror is accepted only at zero height. Transient
  `mode-loading` waits for a settled recognized state; populated loading
  mirrors fail closed. Each public row must have one exact `eliLnk` link, one exact
  `eliTitle` title, and one access wrapper.
  The episode link is a direct row child, either alone or preceded by one exact
  `DIV.series-eplist-store-item`. This optional volume-store cell may contain
  a store link/volume label or be empty. It supplies no episode identity or
  access permission, and the same shape check permits authenticated rental
  countdowns. Other siblings, duplicate episode links/titles/access wrappers,
  and malformed row markers remain incomplete; access signals outside the
  wrapper still classify as unknown.
- Complete-list preview and exclusion-only discovery use
  `record_listing_preview`, `PreparedListingReplay`, and
  `take_exclusion_replay`. Preview remains read-only. Catalog writes are left
  to `DiscoveryService`.

Live verification on 2026-12-26 used the shared CDP Chrome and the production
Discovery adapter on `haruka-reset-championcross` / Work `82594f4a166ec`.
The old one-child row rule reproduced the reported incomplete error on range 1:
its 30 public rows each had a volume-store cell before the episode link.
The corrected rule completed all 10 declared ranges with 282 unique episode
identities, contiguous positions 1–282, 120 free and 162 quota observations.
This was adapter-only read-only enumeration: no Catalog writes, Viewer entry,
store navigation, ticket consumption, or capture. Synthetic browser coverage
includes populated/empty cells, rental countdown preservation, unchanged
access ambiguity handling, and rejection of unknown/duplicate siblings or
competing episode links.

Validation for this correction: Discovery Unit 24 passed; the affected Adapter/
Policy Unit plus Discovery/Registration/Viewer browser selection had 187 passed,
1 failed, and 0 skipped (211 unique passes in total). The failure was
`test_work_ticket_native_conflict_before_proof_is_unconfirmed`: it expected a
second document navigation within its 50 ms reconciliation fixture, but only
one was observed. An isolated rerun failed identically; replacing the changed
row reader in memory with the unmodified HEAD implementation also reproduced
the same assertion. This existing Viewer test failure remains unresolved by
this site-local Discovery correction. Changed-file Ruff and `git diff --check`
passed. Repository-wide Ruff reported two existing DTZ001 findings in
`site_adapters/mangapark/discovery.py` and `tests/unit/test_mangapark_policy.py`.
Full pytest and Research/capture/resource Live checks were not run because no
shared, capture, or resource contract changed.

## Access modes

The public row classification is intentionally narrow:

- `free`: one `SPAN[data-e2e="eliFreeBadge"].mode-free` with exact text `無料`
  or `今なら無料`. The member-only `eliMemFreeBadge` with `今なら無料`
  also qualifies when the settled authenticated listing has the exact matching
  access row. The entire unique access wrapper text must equal the badge label,
  with no quota, paid, out-of-wrapper, or competing label marker.
- `quota`: exactly one each of the `eliWfIcon` and `eliIfIcon` SVG markers,
  both carrying the exact `series-eplist-item-access-icon` class, and empty
  access wrapper text, with no free, paid, or unfamiliar marker. A single icon
  is `unknown`. This public classification may carry a rental grant when
  the matched authenticated row confirms one.
- `paid`: one settled paid wrapper with one exact positive numeric
  `SPAN[data-e2e="eliPrice"]` and one nested
  `IMG[data-e2e="eliCoinIcon"][alt="コイン"]`, where normalized wrapper text
  equals the price. Ambiguous duplicate/overlay paid roots are `unknown`.
- Everything else is `unknown`, including an unconfirmed member-only campaign,
  blank access wrappers, mismatched labels, and unfamiliar markers.

All listed rows have `available=True` to record listing presence. Full and
Incremental Discovery refresh the Catalog sources they actually observe;
Incremental leaves older unobserved grants unchanged. A matched
visible authenticated row with one exact `eliRentStat`
badge shows `レンタル中`, `閲覧期限`, and a finite positive countdown.
Discovery keeps the independently classified public mode. A display countdown
is weaker than a fresh native timer and supplies a conservative expiry only
when no native timer or future saved grant exists. Durations of at most one
hour supply no direct grant. Public free, paid, or quota labels alone do not
replace or clear a saved grant. Campaign `free_until` remains unset; exact
native update and clear rules follow below.

## Viewer and capture

- `ChampioncrossAdapter.resolve_initial_navigation_url` accepts an exact
  canonical episode URL. It blocks redirects, all unplanned main-frame
  navigations, and Championcross non-GET requests. The observed non-navigation
  `POST /api/missions` and the current episode's same-origin main-frame fetch
  `POST /api/episodes/<id>/read` and `/api/episodes/<id>/readCompleted` are
  aborted before dispatch without raising a fatal flag. Other writes fail
  closed.
- Reader initialization waits for a bounded stable same-document proof:
  canonical episode URL, `header#xHeader[data-series-hash]`, unique
  `a.ep-h-main-h-series` work URL, Viewer `data-series-id`, and the current
  public `mode-current` row all identify the same Work/Episode. The row may be
  in either observed preview branch. Free entries use the exact free badges.
  A member-only campaign also requires the matching authenticated badge.
  A rental with a current row requires either the exact public quota icons or
  the exact paid-price wrapper, plus a positive `eliRentStat` countdown on the
  matching authenticated row.
- Batch sends the exact Catalog episode URL to the Runner for its only
  main-document navigation in each attempt. In the observed two-branch preview
  that omits the exact episode, the canonical episode, marked header title,
  Work header and Viewer Work ID, and current ungated Viewer mode prove its
  direct entry. When a saved rental is absent from both previews, Batch
  also requires a settled authenticated listing and the future Catalog bound.
  Batch does not navigate to the Work or enumerate ranges.
  Explicit URL, Work, or current-row identity mismatches fail before capture.
  An exact charge screen with a visible scoped action raises
  `championcross_direct_entry_requires_login_or_resource` and leaves the
  candidate pending. An unproven identity or ambiguous gate is an unknown
  state. The Batch follow-up check needs the current identity, the gate check,
  and a visible body canvas before treating an unknown state as local.
- Manual crawl opens a separate tab for an omitted-preview campaign or rental
  episode and validates canonical Work ranges until the first exact episode
  match. It retains 3-second range pacing, a 100-range maximum, and a 6-minute
  lookup timeout. That tab closes before capture. The verified campaign or
  rental row must match the Viewer header episode title. Member-only access
  and rental access also require the settled authenticated Viewer branch.
- The same-document entry must have exactly one `.ep-main-content.mode-viewer`
  and no visible `.ep-charge-act-btn` or visible sign-in/register control in a
  dialog. The adapter rechecks the bound episode and these gates directly
  before each canvas capture and when accepting END. A newly visible access
  gate stops the attempt.
- The observed horizontal RTL desktop spread has root modes
  `mode-h mode-dir-rtl mode-nav-dir-rtl mode-spread mode-pc`; the narrow
  observed layout is `mode-single mode-sp mode-h mode-dir-rtl
  mode-nav-dir-rtl`. The adapter accepts only these two horizontal RTL
  presentation families. Exact public UI flags observed on the same Viewer,
  including `mode-has-pr`, `mode-has-comic-info`, `mode-has-prev-ep`,
  `mode-ci-page`, `mode-pr-page`, and `mode-lastad-page`, do not change the
  layout signature; unknown or opposite-direction modes remain
  rejected. It derives
  page count from direct `.-cv-pages > .-cv-page` children and validates the
  public seek control: `min=1`, spread `step=2` and
  `max=2*((N-1)//2)+1`, single `step=1` and `max=N`. The current counter must be
  `max - seek_value + 1`. Active physical indices are derived from the same
  formula. In a spread the first active slot is on the right; capture order is
  ascending slot index (right page, then left page). The visible wrapper group
  must match the computed group and meet the witnessed horizontal overlap.
- A body role is inferred only from its position among known markers: at the
  start or after the top PR lead-in, before the comic-info/advertisement/tail
  sequence. The desktop spread with `mode-has-top-emptypage` requires an
  exact top PR slot at physical index 0 and a canvas-free `mode-empty` slot
  at index 1. The flag and role map are bound to the layout signature. The
  first spread is skipped by one normal public seek step, and body tracking
  starts at index 2. A blank elsewhere, a flag/slot mismatch, or a canvas in
  the lead-in causes an unknown state.
  Inactive body wrappers may have no mode classes or canvas yet; this static
  role map is frozen while dynamic loading classes and canvas presence are
  allowed to change. A current body slot is capturable only with
  `mode-loaded mode-rendered` and exactly one positive-size canvas. The adapter
  rewinds using the public seek value, captures only the next contiguous body
  slot(s), advances by the observed step, then seeks to the minimum only after
  all body slots are captured. END requires the same Work/Episode, fresh access
  proof, `mode-last-page`, minimum seek, and exact last active slot group.
- The native observer arms at most two expected body slots after the
  verified direct access. It snapshots a bounded full-page 2D Canvas
  source during a matching draw and releases the group at capture or rearm.
  Every slot must have an opaque sRGB source snapshot. Replaying each draw
  with the recorded destination dimensions and smoothing must reproduce the
  current rendered Canvas pixels exactly. Prepainted pages without a
  qualifying draw, different composition and ambiguous groups use the
  rendered fallback.
- Verified source pixels keep their source dimensions. Python encodes the
  group as lossless VP8L with WebP `method=4` and compares decoded RGBA byte for
  byte. Output provenance is `source_canvas_lossless_vp8l`, or `source_canvas_png` when verified
  source PNGs are kept. Original response-byte provenance remains unverified.
- Rendered fallback reads the active origin-clean Canvas as PNG. Capture
  checks the same DOM nodes, seek, counter, and dimensions before and after
  readback. Tainted/unreadable rendered canvases, duplicate canvases, changed
  state, gaps, or out-of-order slots stop with `UnknownPageStateError`.
  Rendered fallback is marked `rendered_canvas_png` in the manifest.
- Any unexpected episode/work drift raises an error from context/state checks;
  the adapter does not return `NEXT_CONTENT` to let Runner package an earlier
  episode as successful. It never visits another episode to validate the
  current one and performs no login, charge, ticket, coin, purchase, rental, or
  grant action.

## Direct Batch policy

`ChampioncrossSitePolicy` orders candidates by Catalog order. Available
`free` sources and `quota` sources with a future aware
`access_granted_until` use `direct` without a new quota use. Quota without a
valid grant remains a quota candidate. The policy exposes ordered
`work_ticket` and `premium_ticket` resources. Work selection follows Catalog
order and is limited to one candidate per Work; it does not navigate to a Work
listing or probe sibling episodes. Unavailable sources are excluded before mode
evaluation. A confirmed Work Ticket consumption records the existing work-scoped resource state with a
23-hour minimum cooldown and stores the native grant expiry on the selected
Source. The local cooldown is checked before Page creation. After renting by
other means, run Discovery in the same signed-in profile before planning Batch
for the Work. Manual URL crawl supports `auto` and `direct` for an already
accessible episode.

For `quota/work_ticket`, the adapter attaches its bounded native observer
before the exact Catalog episode navigation. It requires a positive auth
identity, exact episode and Work identities, current episode native
`waitAndFree` state, `hasAccess=false`, `isDisableBonus=false`, a
`seriesHash`-bound series-access row, and one unique visible enabled uncovered
`wfRead` button with the exact observed class, parent scope and text. A visible
`ifRead` sibling may coexist. Missing recovery time is accepted only with the
observed site-client falsey recovery check and exact actionable button;
positive, null, malformed or conflicting recovery fails closed. The only
permitted action is one selected UI click followed by one target-bound POST
`/api/checkout/rental` with `{"articleIds":[<episode id>]}`. Existing
`missions/read/readCompleted` POST telemetry remains aborted before dispatch.
No resource fallback or retry is allowed.
The served no-recovery component supplies this compact JSON string body without
setting a Content-Type header. A local synthetic Chromium request emitted
`text/plain;charset=UTF-8`; the site-local guard accepts that exact normalized
browser default and preserves its prior `application/json` support. Bare plain,
other charsets, extra plain parameters, and other media types remain blocked.
This transport compatibility test does not establish the missing effective
headers or rejection cause of the historical live Stage B1 attempt.
After dispatch, any missing or contradictory proof, observer overflow, account
change, or non-200 response other than 403/429 becomes an unconfirmed fatal
outcome; it is never an expected resource-unavailable skip. HTTP 403/429 remain
fatal access stops. A possible debit is not recorded as consumption without the
complete native grant proof.

The adapter confirms use only from that checkout response plus fresh same-
account episode and Work-hash-bound series access for the same target. Both
must report the Work grant; the episode's positive native countdown is bounded
to at most 72 hours and converted from request start with a one-second safety
bound. Recovery is bounded to 23 hours. A one-shot dispatch event and a shared
bounded reconciliation deadline handle the route callback arriving after the
Playwright click returns. Confirmed consumption and its native expiry are
reported to the Batch persistence callback before Viewer readiness checks. A
later Viewer/capture failure preserves the source grant and Work resource state
while leaving the Item pending. A confirmed Work grant is checked against
newer same-kind native contradictions and current Viewer DOM gates before each
capture and at END; no GET is made for every page.

The served Work success callback reloads the current episode document. The
site-local guard allows one exact canonical same-episode main-frame GET only
after the exact checkout Request receives HTTP 200. It consumes the permit
before transport, rejects query/fragment/off-target/repeated navigation and
redirects, clamps the permit to the existing reconciliation deadline, and
revokes it on every entry exit. For this reload only, native confirmation
requires positive same-account auth and exact target episode/pinned-series
requests that all started after the reload began. Current-grant checks apply
the same three-request generation boundary. Old auth or native rows cannot
prove the refreshed document. Missing or pre-reload observations wait only
within the existing bounded reconciliation; wrong, negative, or malformed
fresh evidence leaves the attempted use unconfirmed.
The checkout-triggered reload guard has synthetic Browser coverage. During C3
preparation, a separate read-only same-page reload on the already-granted C1/C2
target (Work `17c3325950e64`, episode `09c21ae455176`) returned HTTP 200 and the
live Viewer client then issued fresh auth, exact episode, and same-Work series
reads, each HTTP 200. That confirms the ordinary client's refresh requests; it
is not a checkout-triggered guard pass. C1 live returned HTTP 200
but stopped at `unexpected_navigation` before same-run native proof; C2 later
native proof and Discovery persistence are separate current-grant observations
and do not retroactively confirm C1 consumption.

For `quota/premium_ticket`, the site-local resolver visits home and may perform
one optional free gacha UI action per BrowserContext run when fresh authenticated
state reports `canRollGacha=true` and `gachaTimes=0`. It blocks the served
client's second bodyless gacha POST after HTTP 429, preserves a possible-dispatch
latch across resolver pages, waits five seconds, and then reads fresh stock.
Authentication contradiction is fatal. Other optional UI failures recover only
through bounded read-only home/auth/stock checks; no unknown popup is closed.
Only Premium opts into the per-Work stock resolver. Fresh stock N clips Catalog
ordered candidates to the first N; zero stops before entry navigation, unknown
stock fails closed, and only the first candidate receives an entry preflight.
Work-ready state skips Premium for that Work. No Work listing or sibling episode
is probed.

Premium entry uses one exact `ifRead` opening and one selected confirmation in a
unique modal showing `1枚` and `15日間`. The one allowed checkout body is
`{"articleIds":[<target episode id>],"amount":0,"ticketCount":1}`. Confirmation
requires fresh same-account auth, stock and coin checks. Consumption proof is HTTP
200, same account, stock minus one, unchanged coins, and fresh same-target native
`purchased/hasAccess=true` access with a positive timer no longer than 15 days.
A shorter newer native timer constrains the expiry; it cannot extend the original
grant. Work Ticket expiry rules and Work resource state do not apply to Premium.
The confirmed grant is persisted before Viewer readiness. Normal Batch continues
on the same Page through END/ZIP; grant-only ends with zero captures and Artifact
and leaves the Item pending. Uncertain post-dispatch outcomes stop without replay.
Synthetic resolver, entry and Batch tests exercise clipping, no-retry, the exact
dialog/payload, cancellation, failures, and grant persistence. Live E3D verified
one normal Premium receipt, finite native timer (within the 15-day purchase
term), stock 14→13, unchanged coins, and same-run END25/ZIP/Catalog Run 7 with
independent audit B0 and a successful zero-resource revisit. E3C separately
produced a site-observed debit (stock 15→14) and purchased grant, but no confirmed
automatic receipt or same-run capture. No live gacha spin was performed. Historical Stage B1
remains an unresolved request without a response and is not replayed. C1's
separate exact Work checkout received HTTP 200 but the Batch stopped before
same-run native proof, so its consumption remains unconfirmed. C2 later showed
a positive finite native Work grant and production Discovery persisted its
expiry; a separate direct/no-resource run then reached actual Runner END with
16 pages and a ZIP Artifact. These C2 observations do not retroactively change
C1's Batch consumption state. The exact Work-root charge-status label remained
unverified; C0 had observed the availability marker only on the episode page.
The Stage B1 exception-path capture snapshot remains diagnostics-only and did
not reach END, ZIP, or Artifact.

C3 used one separately authorized Work Ticket on Source/Item 201, episode
`6759fc2ecbd44` in Work `113178d170944`. The exact checkout and same-target
document reload returned HTTP 200; fresh auth, episode, and pinned `6..6`
series observations proved a positive finite `waitAndFree` grant. The adapter
persisted the grant expiry and Work resource state. The original Batch then
stopped before Viewer readiness with `AccessConsumptionUnconfirmedError`
caused by `UnknownPageStateError`, broad guard reason `off_target_episode_api`;
Item 201 remained pending, with no END, ZIP, or Artifact. The confirmed Work
use is retained and never replayed. A later exact-target read-only page
confirmed matching positive native rows and no visible `wfRead`, `ifRead`,
`rentConf`, or `チャージ済` marker. Work-root status remains unverified.

The C3 Batch retained only the broad `off_target_episode_api` reason. During a
separate read-only reconciliation, the same current episode issued
`GET /api/episodes/6759fc2ecbd44/like` with a query as a main-frame fetch; it
was not marked as a prefetch and was aborted before dispatch. The original
failed Batch path was not captured, so this later request shape is consistent
with the guard reason but not proven to be its trigger. Work and Premium guards
now quietly abort this exact same-target auxiliary GET when exactly one ticket
resource is configured, without marking a violation or using its response as
access proof. Other episode suffix/query requests, wrong targets, writes, frame
requests, and navigation remain fail-closed. The live request shape was
directly observed only on the Work Viewer; Premium handling is synthetic. The
local guard correction passed targeted and affected synthetic Browser tests
and independent review. A corrected zero-resource existing-grant Work entry
then reached Viewer readiness with fresh native proof; the same
current-episode `/like` GET was aborted by the production guard without a
violation, and no new action occurred.

C4 reused only the saved C3 grant for a direct/no-resource Batch. The actual
Runner reached END with 23 pages; Item 201 completed and Run 2 produced one ZIP
Artifact (10,264,444 bytes). The Work Ticket state was unchanged, no checkout
request or resource consumption occurred, and the saved Source expiry moved
forward only by the native callback's 0.186209-second delta. Output, metrics,
and the pre-packaging capture snapshot are isolated under
`.tmp/championcross-tickets/p4-stage-c4/`. Independent image, manifest, ZIP,
and Catalog artifact audit passed: 23 decoded WebP/VP8L pages, manifest and
progress slot coverage, actual END, ZIP CRC/order/member hashes, Catalog
Run/Artifact/Item state, and first/middle/last visual samples. Report:
`.tmp/championcross-tickets/tester/p4/c4-independent-artifact-audit.md`. No
additional ticket use is authorized.

### Native grant refresh and existing direct rentals

Full and Incremental Discovery join same-Page authenticated native access
responses only when the Work query, canonical target, episode ID, and unique
native row match. Fresh positive `waitAndFree` and `purchased` timers set the
Source's conservative deadline from request start minus one second, bounded to
72 hours for Work and 15 days for Premium. A fresh native positive can replace
an older deadline because it proves a current renewal. Display countdowns are
weaker: an identity-matched active rental label can set a conservative deadline
only when no native timer and no future saved deadline exist; it never extends
or shortens a saved future bound. Missing, malformed, incomplete, duplicate or
contradictory native observations preserve the saved grant. A clear requires
fresh matching authentication and query, a unique exact target row,
`hasAccess=false`, `accessType` equal to `waitAndFree` or `paidContent`, and a
missing or exact-zero timer. Other combinations remain unknown. `purchased`
does not mean permanent ownership, and a rental overlay never replaces the
independently classified public access mode.

An active finite grant on public `quota` or `paid` is eligible for non-consuming
direct access after the Viewer revalidates both the exact access marker and
fresh target-native grant. The exact paid-price wrapper is supported for an
unread rental; `mode-read` is not required. Unrented `paid` and `unknown` remain
ineligible. The shared confirmed-grant callback is monotonic: it records an
initial or later expiry extension, but does not persist a shorter future bound
or clear. During the current Page, the effective access deadline is the minimum
of any saved Catalog bound, the fresh native bound, and current exact proof;
the shorter native deadline still stops capture and END. Discovery persists
shortening or explicit clearing on its next refresh. Normal Batch may continue
on the same Page without checkout, while grant-only returns an
already-granted expected skip with no access attempt, Artifact, or Item
completion. Neither path updates Work cooldown state. Only exact same-document
ordinary, campaign, or member-campaign free proof requests a Discovery refresh;
an active rental does not use the public-free refresh path.

P4 corrective query evidence is limited to the first Catalog quota target
`09c21ae455176` in Work `17c3325950e64`: its exact native episode number was 10,
and one bounded `10..10` response returned the unique target row. This is an
empirical response mapping for that target, not proof of the served UI's
automatic range formula. The strict probe could not read the header identity;
the production DOM identity and action gates remain unchanged. This R3 mapping
is historical and did not verify the UI's automatic range formula. Later C3
fresh native proof for Work `113178d170944` and C4 direct capture do not
generalize that mapping to other Works.

All current access consumers compare newer same-Work observations containing
the exact parsed target row with the pinned row. Access/type changes, invalid
timers, pending response bodies, and a known episode number paired with a row
from a non-covering query fail closed. If no native episode number is known,
an exact target row can bind that Work observation, but a missing row cannot be
assumed to come from a non-covering partial window. A shorter same-kind timer
caps the current expiry before capture and before a grant callback; a longer
timer cannot extend the existing bound. Generated point lookups still require
a known native episode number and the strict one-row response shape.

The synthetic direct-rental cases include target episode and Work-series native
rows. They do not prove that every omitted-preview live target appears in both
responses. No P3 live ticket, gacha, capture, or save action was performed.
After P3, C3 confirmed one live Work Ticket use with a positive finite native
grant; its Batch stopped before END. C4 reused that saved grant in a separate
direct/no-resource run that reached END/ZIP with 23 pages and completed Item
201. This verifies the observed target path, not every omitted-preview target.

Normal Batch uses the same Page through Viewer capture, END and packaging.
Grant-only confirms resource use through the same target entry and returns with
zero pages and no Artifact, leaving the Item pending. Synthetic Browser and
Batch tests cover exact checkout, delayed dispatch, uncertain 402/500 outcomes,
fatal 403/429, normal ZIP completion, grant-only persistence, and confirmed use
followed by Viewer failure. C3 directly confirmed one live Work Ticket use and
the fresh positive post-checkout native grant. Its original Batch did not reach
END; C4 later used the saved grant without another checkout and completed a
separate direct run. P4 Stage A also completed a naturally free production
Runner capture and ZIP with 56 pages and END; the packager
removed the capture directory, so manifest/progress and slot/hash correlation
remain unverified. This free baseline does not verify ticket entry or capture
after ticket use.

The CLI manual Viewer, Batch Viewer, Discovery, and Batch policy registries
include Championcross. Runtime defaults are 15,000 ms between Discovery
targets, 1,500 ms between Viewer turns, and 5,000 ms between Batch candidates;
HTTP 403/429, challenge, and CAPTCHA stops are enabled. Within each Work,
Discovery waits 3,000 ms before every numeric range navigation, including the
first range after the canonical Work page. This site-local interval matches
Younganimal's in-listing gap; the target delay matches Hanayume's setting. No
shared Batch or Core behavior was changed. The adapter supplies `genre="漫画"` as an output
metadata fallback for the manga library folder; existing explicit
Catalog/request metadata precedence remains in the packager.

## URL registration and GUI preview

- A canonical Championcross Work URL resolves purely to itself and carries the
  URL-derived identity `championcross-series:<work-id>`. With the GUI's title
  lookup enabled, `UrlResolver.observe` reads only the exact canonical Work
  document through `registration_document`. A unique `og:title` must match a
  unique `h1.series-h-title` after excluding `.g-hidden` text. The label is
  prefilled for user confirmation. Unavailable or ambiguous title evidence
  allows manual entry. A redirect or conflicting canonical URL blocks the
  candidate.
- Strict episode URLs are blocked conversion candidates until the existing
  GUI's explicit metadata action invokes `UrlResolver.observe_conversion`.
- Conversion uses `registration_document` for one exact canonical episode
  document request. Scripts and all other requests remain blocked. The static
  document must have its exact canonical episode URL, one `header#xHeader`
  with a valid `data-series-hash`, one canonical Work link whose full href is
  exactly the corresponding Work URL, and nonempty link text. Header identity
  and Work-link identity must agree. That verified Work-link text is the
  manually confirmable title. Missing, duplicate, redirected, or mismatched
  evidence stays blocked. The conversion proof binds the input episode to the
  canonical Work URL and is not saved to Watchlist.
- `registration/draft.PREVIEW_SITES` includes Championcross. The existing Work
  editor can request full listing previews and use current range/exclusion
  selection. Watchlist save remains an explicit, separate operation; it does
  not run Discovery or Batch. GUI is data-driven; no Championcross-only widget
  was added.

## Live evidence and limits

On 2026-12-06, Incremental Discovery of `きみは四葉のクローバー` in the shared
signed-in Crawler Chrome refreshed all 106 existing episodes. The matching
authenticated rows for episodes 101 and 102 showed `14日+23時間` and
`2日+23時間` respectively. Catalog saved both as quota with future grant
bounds, and Batch plan selected both as `direct`, with zero quota uses in
the plan. The production route guard and access check opened both episode
URLs and revalidated their access. Episode 101 was absent from both previews
and used its saved grant. Episode 102 had the matching authenticated rental
row. No live panels were saved.

A live GUI check through the shared Crawler Chrome prefilled the official Work
title for `e1aa05ff39ede`, without the hidden site-name prefix. The draft still
required confirmation, and the isolated Watchlist and Catalog were unchanged
by URL analysis.

Read-only public-page probes used an anonymous BrowserContext connected to the
existing Crawler Chrome through CDP. No image data, screenshot, account
history, or protected source was read or saved.

- The supplied Work `e1aa05ff39ede` had range controls `1-30`, `31-60`,
  `61-90`, `91-120`, `121-150`, `151-180`, and `181-190`. Those seven ranges
  returned 30, 30, 30, 30, 30, 30, and 10 public rows, covering 190 unique
  episode IDs and contiguous positions. The implementation derives these
  values from the observed controls.
- Public links used `/episodes/<13 lowercase hex>`. On range routes, the
  selected numeric control rewrote to the canonical Work URL and carried
  `mode-current`; the adapter accepts that alias only for the current range.
- A single `...` range control had no `href` attribute and no route; numeric
  links for every page remained present in the DOM. Only that exact no-href
  placeholder is ignored.
- Exact public free evidence includes `eliFreeBadge` with `無料` and
  `今なら無料`. On 2026-12-02, episode `56ac2733cfc53` had the latter
  badge and its Work range naturally reported `accessType=trial` and
  `hasAccess=true`. Its Viewer opened in both the shared signed-in profile and
  a temporary anonymous context. Both previews omitted the episode. The
  listing lookup and Viewer recheck succeeded using read-only Chrome transport
  in the probe. The sandbox blocked Playwright's separate HTTP client, so
  the production no-redirect transport was exercised with synthetic fixtures.
- Episode `abeb8c7ce6e85` showed the member-only `eliMemFreeBadge` with
  `今なら無料` and natural `accessType=memberOnlyFree` with
  `hasAccess=true` in the signed-in profile. The current row was in the
  other observed preview branch. Listing classification was `free` when
  signed in and `unknown` when anonymous. Viewer proof succeeded signed in.
  The anonymous page showed charge controls and no Viewer access proof.
  These checks used no tickets and captured no panels.
- The follow-up read-only Batch entry probe opened `56ac2733cfc53` directly
  in the shared profile. The omitted-preview proof and recheck succeeded
  with one main-document request and no additional tab. The anonymous entry
  for `abeb8c7ce6e85` reached the scoped charge gate and returned the
  unavailable-candidate result after one episode request. These probes used
  ordinary Chrome navigation and saved no Viewer content.
- On a different public Work, a quota candidate had exactly the `eliWfIcon`
  and `eliIfIcon` SVG markers. An anonymous direct route showed a registration
  gate; a separate authenticated-profile observation displayed the ordinary
  `待つと無料で読む` action for that same public identity. The action is outside
  the direct path. The exact icon pair is kept as `quota` and
  single/unfamiliar icons remain `unknown`.
- In the authenticated default profile, a visible `.mode-user.mode-has-eps`
  branch and hidden public branch were observed. Their ordered public episode
  links and titles matched on the checked ranges. The adapter also checks the
  authenticated row's access marker for member-only campaign classification.
- A settled paid row showed one
  `.series-eplist-item-access-paid > span.eliPrice` with positive numeric text
  and a nested `eliCoinIcon` image with `alt="コイン"`. A transient multiple
  wrapper shape was not stable enough to classify and remains `unknown`.
- A production adapter smoke used the shared authenticated Crawler Chrome. It
  safely aborted the exact `POST /api/missions` before dispatch, read ranges
  `/1` through `/3`, then stopped when `/4` returned HTTP 429. Discovery
  yielded no records and wrote nothing, and no live requests were made after
  the stop. The complete seven-range/190-row result above comes from separate
  earlier bounded public probes and does not mark this production scan complete.
- Read-only Viewer probes on episodes `9be2fa7797f29` and `4c540e7f913c1`
  confirmed same-document current-row free proof and the work identity fields.
  The first row could be a placeholder before hydration, so production waits for
  a bounded stable snapshot. No Viewer canvas pixels, screenshots, or source
  image data were read during these probes.
- Two free episode Viewers exposed stable horizontal RTL presentation and a
  bounded set of root UI flags. On `9be2fa7797f29`, the Viewer emitted a
  same-origin main-frame `POST /api/episodes/<current-id>/readCompleted` fetch
  after body slots rendered. The request was aborted before dispatch; no
  access or charge action was taken. Other write shapes remain fatal.
- A guarded production-navigation check initialized the real adapter and
  reached verified END on episode `9be2fa7797f29` with 12 body slots and
  episode `39dbff981cfce` with 8 body slots. The harness substituted slot and
  identity proof for capture and suppressed pixel snapshots; it read and saved
  no real pixels.
- The 2026-12-03 failure on free episode `5e051cb4d16fa` (Item 61949,
  第35話②) exposed the desktop top-empty profile. The diagnostic HTML and a
  guarded metadata-only check at 1920×945 showed 24 wrappers, seek 1–23 by 2,
  and a top PR/blank spread at seek 23. With the fix, the adapter followed all
  15 rendered body slots in order (physical indices 2–16) and verified END at
  seek 1 on slots 22–23, using identity checks in place of pixel capture.
  A synthetic Batch test verifies the corresponding 15-page ZIP and Catalog
  completion. The browser regression tests reject an absent flag, absent
  blank, interior blank, and a canvas inside the blank. The Championcross
  Unit and browser Integration selection passed 98 tests with zero skips.
- A follow-up draw-metadata probe of `9be2fa7797f29` observed an 844×1200
  source Canvas drawn to an 891×1267 Viewer Canvas. Both the first body and
  a prefetched body slot showed a full-source draw with identity transform.
  Source and destination sizes are checked at runtime. The probe recorded
  draw types and geometry without reading image bodies or Canvas pixels.
- A subsequent metadata-only probe on the same free episode matched upstream
  image elements to ordinary `image/jpeg` responses. The first three observed
  body slots drew 211×300 rectangles from 844×1200 images without scaling.
  The draw history included position changes, and no sampled rectangle was
  fully aligned to an 8px grid. The JPEG responses are inputs to the page
  composition. The observed geometry rules out direct passthrough and the
  existing whole-MCU coefficient permutation for this sample. Source-native
  capture starts at the assembled 844×1200 Canvas. JPEG sampling factors,
  live saved pixels, and other episode profiles remain unverified.
- Synthetic Viewer and Batch fixtures exercise native VP8L output, exact
  pixels despite reuse of the source Canvas, the whole-group rendered
  fallback on a composition mismatch, native PNG when the encoder is
  unavailable, and Manifest and ZIP format metadata.
- For one desktop Viewer, `.-cv-pages` had 20 wrappers, seek range 1–19 with
  step 2, and an even two-slot terminal spread (`mode-good`, `mode-last`). A
  second desktop Viewer had 59 wrappers, max 59, step 2, and a lone `mode-last`
  terminal wrapper. At 450×860, single-page mode had 20 wrappers, seek 1–20,
  step 1, and a lone terminal wrapper. A first-page top PR slot and intervening
  `mode-ci`, PR, and prelast-ad wrappers were observed. The root mode and
  wrapper count are runtime evidence; no fixed sample count or canvas size is
  hardcoded.
- Synthetic browser tests cover a 32-position two-range Work, exact access
  markers, listing integrity, exclusion replay, and redirect rejection. The
  Viewer fixture covers lazy body canvas activation, single and spread modes,
  odd/even terminal layouts, fresh access and work drift, duplicate canvas,
  alternate navigation, Runner manifest output, and the wrapper-count limit.
- The campaign regression selection passed 89 Championcross Unit and browser
  Integration tests, with zero skips. Synthetic Batch covers ordinary free,
  public campaign, authenticated member campaign, and a campaign episode
  omitted from both Reader previews.
- The direct-entry regression selection passed 93 Championcross Unit and
  browser Integration tests, with zero skips. It verifies exactly one episode
  request for each successful Batch attempt, including the omitted preview.
  It covers foreign canonical, Work, and current-row identity and the
  exact charge gate. Each failed entry leaves the Item pending and creates no
  artifact. The manual omitted-preview test still visits the Work and range.
- `tests/unit/test_championcross_policy.py` checks free and future rental
  decisions, unavailable sources, malformed or expired grants, and resource
  exclusion. Synthetic Batch browser cases exercise free and rental sources
  through Catalog → BatchExecutor → Runner → ZIP → Catalog completion.
  Rental cases with a present or omitted current preview use one episode
  request, record no new quota use, and stop if access changes before capture.
- `tests/integration/test_championcross_registration_browser.py` checks one
  inert episode conversion, exact identity binding, rejection of mismatched
  Work/canonical/link data and redirects, safe static Work-title observation,
  and a registration preview/save that stores the Work URL without changing
  Catalog. Targeted GUI tests check label prefill and save, manual confirmation,
  unavailable CDP fallback, and preview-site eligibility.
- Phase 06 synthetic E2E verified a 32-row listing preview with a saved
  exclusion, Full and Incremental Discovery through the CLI path, one direct
  eligible free source with quota skipped, and three verified PNG captures.
  The run reached END, produced a ZIP and Artifact, then replanned to zero
  candidates. The Lead's affected suite passed 938 tests with no skips.
- The Phase 02–04 selected suite plus CLI registry and runtime settings tests
  passed locally (83 passed, 0 skipped, 9 pytest-asyncio deprecation
  warnings). Registration resolver, GUI, and browser conversion selection
  passed (255 passed, 0 skipped, 14 pytest-asyncio deprecation warnings).
  Scoped Ruff passed.

## Current live verification status

- Historical B1 remains an unresolved Work request and is never replayed. C1's
  same-run automatic receipt also remains unconfirmed. C2/C4 were separate
  direct/no-resource runs; C3 confirmed one automatic Work receipt and persisted
  its grant, but its original Batch failed before END. C4 reused that saved grant
  in a separate direct Batch and passed actual END/ZIP/Catalog and independent
  artifact audit.
- P5 E1 used one Work Ticket on Work `1b5a308a46824`. Exact checkout and reload
  returned HTTP 200 and fresh native proof confirmed/persisted the finite grant.
  The Batch stopped before capture because its immediate body check found the
  Viewer shell/spinner but no readable canvas. The Item stayed pending; there
  was no END, ZIP, or Artifact, and the attempt is never replayed.
- E2A waits for the existing exact visible-body gate within the original
  bounded Viewer deadline. E2B keeps Work and Premium initial current-proof and
  final Viewer DOM checks within that same absolute deadline. A checkout flow
  arms an exact one-use canonical document reload waiter before the consuming
  click. A complete early native receipt is committed once and retained, but
  capture still requires the accepted HTTP 200 reload document and complete
  fresh post-reload native proof. Later quota checks may wait once for
  identified valid pending native observations within the existing six-second
  bound and saved expiry; known contradictions remain terminal, and the wait
  issues no network refresh. A natural pinned range with one exact target row
  remains valid when the native episode number is absent; a known number must
  match. The same-target `/like` GET is aborted before dispatch for exactly one
  configured ticket resource and is never native proof. The live request shape
  was observed on Work; Premium handling is covered synthetically. The final
  The pre-recovery-delta E2B snapshot passed 258 tests with 0 skips: 199 adapter/premium-access unit
  and full Viewer tests, 54 Premium Browser/resolver tests, and 5 Premium Batch
  cases. Separate commands and the earlier fixture-failure run are recorded in
  the ticket PROGRESS.
  A zero-resource normal Work Ticket initializer using E1's saved grant
  (Source 8 / episode `0703caaf674a7`) reached a readable Viewer without capture
  or save. Separately, Work2's ungranted pre-debit E0 showed a ready `wfRead`
  and an unarmed guard; it was not a saved-grant initializer.
- A separate authorized E4 normal Work2 attempt used Source/Item 72, episode
  `be2c01c19e134`. Checkout/reload returned HTTP 200, but automatic receipt was
  UNKNOWN and no Source expiry/cooldown callback was persisted. Item 72 was
  pending without END/ZIP/Artifact when E4 stopped; E4 is never replayed. A separate
  read-only reconciliation then confirmed positive finite native `waitAndFree`
  access on the exact episode and pinned `1..5` row. A later separate
  zero-resource direct Run 2 used that saved grant and completed Item 72 with
  actual END20, ZIP, and independent artifact audit. That later run does not
  establish E4's automatic receipt or same-run consumption-to-END.
- Premium E0 showed fresh stock 15 and the exact one-ticket/15-day modal for
  Source/Item 200 / episode `51e7a758cbc50`. The modal was opened through one
  `ifRead` and showed `1枚` / `15日間`; `rentConf` was not clicked. Stock stayed
  15, checkout and gacha dispatches were zero. The later E3C checkout/reconcile
  observed one Premium grant; its own Batch still had no END/ZIP. E3D later
  produced a second site-observed Premium debit (stock 14→13) and confirmed the
  receipt plus same-run END25/ZIP/Catalog Run 7 with independent audit B0. Thus
  two Premium debits are site-observed, but E3C's automatic receipt remains
  unknown. Gacha live use remains zero. The later E3
  attempt stopped before confirmation with checkout/debit zero. Read-only
  comparison found the only changed episode field was a valid recovery
  countdown decrement from `50,253` to `50,250`; the other checked native and
  account/stock/coin/series fields remained equal. A narrow implementation delta
  accepts only positive, non-increasing integer recovery countdowns while
  preserving exact comparison for all other episode fields. Its focused tests
  passed 20 focused and 148 affected cases, both with 0 skips; independent
  review approved the recovery delta. E3B also stopped before confirmation with
  checkout/debit 0 and stock 15. Its actual `rentConf` button was nested under
  `.dialog-content-wrap > .dialog-content > .dialog-btns`, while the prior
  selector required a direct dialog child. The exact-chain selector and owned
  dialog uniqueness check are implemented. The 9-case focused selector
  selection and 151-case affected Premium selection passed with 0 skips, and
  independent review approved the change. E3 and E3B are not replayed. E3C
  sent one exact checkout POST and received HTTP 200. The Premium client uses a
  same-document mutation, not a document reload. E3C's initial Batch did not
  complete automatic receipt proof or write a Source callback. A later separate
  read-only reconciliation observed stock 15→14, unchanged coins, and a fresh
  finite purchased grant on the exact target episode and pinned series row. This
  confirms one site-observed Premium debit/grant, but not an automatic receipt,
  Catalog completion, or same-run END/ZIP. E3C produced no Artifact in its own
  run and is never replayed. A later separate zero-resource Run 6 used the
  saved grant and completed Item 200 at END23 with ZIP and Catalog Artifact 2;
  this does not retroactively establish E3C's receipt or same-run END. Its
  initial artifact report falsely flagged slot coverage by treating the 23-body
  count as physical maximum index. Independent prior same-episode DOM evidence
  maps wrapper 0=top PR, 1=blank lead-in, and body wrappers 2–24. The corrected
  independent audit B0 confirms all body slots and artifact checks; the layout
  proof is prior-DOM evidence, not Run 6 DOM provenance. E3D used one Premium
  checkout for Source/Item 199 / episode `298f6ae5ce349`: receipt confirmed,
  stock 14→13, unchanged coins, same-document END25, ZIP, and Catalog Run 7 /
  Artifact 3 completed Item 199. Independent audit B0 verified same-run slots
  1–25, formats/hashes, progress, ZIP CRC/order/member hashes, visual samples
  1/13/25, and separate zero-resource revisit. Work3 used one Work Ticket for
  Source/Item 49 / episode `6cfec75258a9d` / Work `534bba8740256`: receipt
  confirmed and the same execution reached END15, ZIP, and Catalog Run 1 /
  Artifact 1, with independent audit B0 and fresh zero-resource revisit. Both
  requested Work/Premium same-run flows are verified. The two successful
  same-run verifications used Work 1 and Premium 1; total site-observed Premium
  debits were 2 including E3C. Gacha and coin spend were zero; historical Work
  attempts remain separately ledgered. Current Premium code performs
  one bounded same-document auth/stock/episode/pinned-series read set after
  checkout HTTP 200. It preserves completed contradictions, waits for all valid
  pending auth/stock/episode reads within the original deadline, and caps grant
  expiry by the earliest positive postcheckout episode timer. The current
  affected selection has 307 unique passes and 0 skips; one test-double setup
  failure and one Windows path-length failure passed isolated reruns on the
  same source. See the ticket PROGRESS for
  commands and output.
- P0 and later bounded probes used only the supplied episodes and Work roots.
  The natural range observations are not complete listing scans. A blue
  `チャージ済` marker was visible on the target episode page; Work-root status
  was not observed in the listing. The marker indicates ticket availability,
  not target access. The R3 `10..10` response mapping is one target-specific empirical
  response, not proof of the UI range formula or generalization to other Works.
- P4 Stage A free capture reached END and produced a 56-page ZIP; independent
  audit confirmed ZIP order/CRC, dimensions and visual samples, while
  manifest/progress slot/hash correlation remained unavailable because the
  packager removed the source capture directory. C2 and C4 have separate
  complete direct-run audits; do not combine them with C3 or E1 into one-run
  evidence.
- E3C used one Premium checkout and a later read-only reconciliation confirmed
  the site debit/grant; its automatic receipt and same-run capture remain
  unconfirmed. No gacha spin occurred. Any additional resource attempt needs a
  separate bounded Lead gate; E1 and E3C are preserved and must not be replayed.
