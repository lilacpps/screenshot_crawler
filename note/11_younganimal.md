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

### 無法島 Source 33358の一時的な遅延

12月9日05:48 JST開始のgrant-onlyは、作品側access observation待ちで停止した。
同話の非消費確認では、HTTP 200を観測しても本文解析が8秒では終わらず、同じPageで
約2.5秒追加で待つと矛盾のない同一話・作品の権利状態が揃った。
現時点の対象話は `hasAccess=false / accessType=waitAndFree` で、公開無料化ではない。
ユーザー指定により一時的なサイト負荷として扱い、既存の待機時間・判定・diagnosticsは変更しない。
このUNKNOWNを自動Full Discoveryへ変換しない。調査中のcheckout試行・本文/ZIP保存・
通常Catalog書込みは0。証拠は `.tmp/younganimal-33358/production-late.json`。
当該失敗runには応答の未完了/矛盾の詳細がなく、当時の個別応答までは断定できない。

共通復旧の全体回帰では、別の既存direct画像取得case
`test_younganimal_drains_offscreen_prefetch_before_selecting_capture[rendered]` が
generic locator/screenshot fallback未対応のUNKNOWNで失敗した。単独再実行とHEADの
Adapter/Core例外/CLI overlayでも同じ失敗で、quota操作や本件のAPI待機を通らない。
このcapture処理・testは変更していない。全体回帰は未完了としてCore noteへ結果を記録する。

## Homepage prefetch during direct Batch (2026-11-28)

Item 58581 / Source 58888 (第14話①) stopped with `http_403` on both the
40th candidate of one run and the first candidate of the next. The exact
episode document and `/api/book/contentsInfo` returned 200 in both runs.
The denied response belonged to a same-origin homepage `GET /?_rsc=…`
fetch. The logs do not identify the server's reason for rejecting it.

Configured direct Batch installs a filter on the dedicated Page before episode
navigation. It aborts a homepage fetch with a single nonempty `_rsc` value
and `rsc: 1` only from the selected episode's main frame, before dispatch.
Ordinary home navigation, episode and reader requests, and the existing
AccessGuard stops retain their normal behavior. No pacing or CLI setting
changes.

The isolated shared-CDP Runner verified the exact episode through END with
10 captured pages and a 10-member ZIP passing CRC and WebP decode (960x1376).
The Page aborted one
homepage RSC fetch and observed zero homepage RSC responses. The target
document and both contentsInfo requests returned 200. All non-read requests
were blocked for the verification. The normal Catalog and library were not
modified. Scoped verification passed 155 Unit and 5 local browser Integration
cases. The full suite and Research tests were outside the site-local change.

## Initial blank, even body and three PRs (2026-11-22)

Item 52178 / Source 52485 (`5ab62712681e2`, 3月のライオン / Chapter.7 ひな)
failed before capture with `Younganimal PR-tail body mapping changed`.
The existing `top_empty_three_pr` predicate admitted odd bodies only. Its
saved DOM and a bounded shared-CDP public-seek probe instead prove N=28:
top PR 0, exact blank 1, contiguous bodies 2-21 (B=20), CI 22, PR 23-25,
Good 26 and Last 27; min=1/max=27/step=2. All fourteen positions were
observed and rewound to 27. Initial flags are first+top-PR with centers 0/1;
25..7 select body pairs without phase flags; 5 centers CI/PR with CI+PR;
3 centers the PR pair with PR; 1 centers Good/Last with Last+PR and the
unique visible/centered terminal marker. The probe blocked 38 mutating or
off-target requests and performed no entry action. Metadata-only evidence:
`.tmp/younganimal-52178-probe.json` (ignored, no permanent real-site fixture).

Python parsing, native JS layout proof and CI mutation geometry now admit
even B=N-8>=4 with max=N-1, retaining odd B>=3/max=N under the existing
`top_empty_three_pr` variant. Exact capabilities, canvas-free non-body roles,
contiguous known body states, every selected center/phase, frozen mapping,
source/replay/node/write/epoch/post-encode proofs and full coverage before
END remain mandatory. Unobserved shorter shapes and arbitrary PR counts
still fail closed. This is a site-local predicate correction; configuration,
CLI, timeout, Batch/access-resource rules and output contracts are unchanged.

Final-code isolated production Runner verification captured all twenty bodies
in order as native 960x1364 WebPs through END at max_pages=20, then created
and validated the ZIP (CRC, member order, per-member manifest SHA-256 and
decode/dimensions). Complete frozen coverage is slots 2-21. There was one
target main-document request, 38 blocked mutating/off-target requests and
no ticket action. Normal Catalog, Watchlist and library were not written;
this was isolated Runner/packaging verification, not a normal Batch rerun.
Evidence: `output/younganimal-fix-52178/verified-final/live-report.json` and
`verified-manifest.json` (ignored). No separate live source-RGBA equality
claim is made; synthetic browser tests compare native and PNG fallback
outputs with their independent pixel authority. No new setting is needed;
the original normal Batch command can be rerun after restarting its process.

Validation: 503 capture Unit + 26 packaging cases and 124 selected real-browser
Integration cases passed (zero skipped). Browser coverage includes B=20/B=4
native output, forced PNG fallback with independent pixel equality, resumed
entry, complete ordered capture/END/ZIP, role/capability/phase/center drift,
premature END and post-encoding node/seek mutation rejection, plus the
previous one/two-body and PR-tail profiles. An initial browser run exposed
the remaining odd-only native predicate; it was corrected before the final
124-case run and final live verification. Global `ruff check src tests` and
scoped `git diff --check` passed. Full repository and Research/Probe suites
were not run because this changes only the Younganimal layout predicates,
not shared code or research helpers. The remaining normal Batch candidates
have not been rerun or individually live-verified in this fix.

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
The current route and reader header must identify the selected episode and work.
A visible body canvas and no visible access gate allow the skip.
This check is covered by a local browser fixture.

## Premium extension (2026-11-21, implemented and bounded live verified)

`premium_ticket` is the account-wide resource. Current native labels are
すぐ無料チケット / すぐ無料ガチャ. Policy exposes Work -> Premium passes for
normal Batch and grant-only `all`; explicit `--grant-only premium_ticket` is
also supported. Work Ticket retains its one-per-Work / 23-hour contract.
Only Premium opts into the existing per-Work stock resolver. No new CLI flag,
configuration, durable stock/gacha ledger or shared production change is added.

Recovery omission correction (2026-11-25): the interrupted grant-only `all`
run ended on the first Premium snapshot for Source 32857 / episode
`6875351a903aa`, after a successful campaign dismissal. Metrics contain no
403/429/5xx/challenge/CAPTCHA stop. A read-only shared-CDP probe reproduced
the native-state error: exact authenticated IDs, positive stock and an active
`purchased/hasAccess=true` rental were valid, but `episode.series` omitted
`waitAndFreeRecoveryTime`. The parser incorrectly required that optional field.
The same Work's ungranted `ba8bd21945dcc` also omitted it and displayed the
native `wfRead` control with no `ifRead`. Currently served native component
source explicitly uses a falsy recovery for Work-ready entry and a positive
recovery for Premium. Omission is therefore normalized to zero; explicit null,
boolean, negative, string, float and >23-hour values still fail closed. No
Work readiness is inferred from an arbitrary missing response, identity or auth.

The resolver now applies its existing `work_ticket_priority` result to this
native ready shape, selecting no Premium candidates for that Work without
stopping later Works/the whole resource pass. Already-readable entry remains
non-consuming. Positive recovery is still mandatory before a new Premium
checkout and in post-debit confirmation; disappearing recovery after checkout
cannot confirm consumption. The invalid-state error now identifies its response
kind (for example `episode`), without retaining raw payloads or account data.
No CLI/config, Catalog, Core, shared access or Hanayume contract changes.

Read-only verification of the actual production Adapter resolver succeeded for
both the original rental and the same-Work ungranted episode, returning
`work_ticket_priority` and `stop_resource_pass=false`. Optional daily-gacha
preparation was replaced with read-only home/auth/stock hydration for this probe;
all non-read requests were blocked (46 total). No spin, checkout, ticket/coin,
Catalog/Watchlist/library write or full Batch rerun occurred. Evidence and
isolated test logs: `.tmp/ya-premium-state-20261125/` (ignored). Previous live
gacha/checkout results below do not verify a new consuming run for this fix.

Validation: complete Younganimal Premium and optional-daily-gacha browser files,
plus Younganimal live-access, Policy and Batch Unit files: **254 passed, zero
failed/skipped/deselected**, 92.55s, 72 existing Python/pytest-asyncio deprecation
warnings. XML/log: `affected.xml` / `affected.log` in the evidence directory.
Existing tests now cover omitted/zero/positive recovery with ungranted/rental
states, zero/positive stock, both resolver entry points and a 9000-candidate pool;
malformed explicit recovery, no spending on existing grants, and disappearance
after checkout remain guarded. Global `ruff check src tests` and scoped
`git diff --check` passed. Full repository and separate Research/Probe suites
were not run because this changes only the site-local Premium parser/diagnostic
contract, not shared production code or research helpers. `note/00_core.md`
needs no update. Restart the running process before rerunning the original Batch;
no Catalog reset, new setting or data migration is required.

The resolver visits home, waits for positive account authentication and stock,
and closes the optional unique campaign dialog using its `popClose` or legacy
`closeCpPop` button (`button.dialog-btn.mode-campaign` with the observed `button`
or `submit` type, inside
`dialog.dialog.mode-campaign[data-e2e="pop"][open]`).
A scoped locator handler also closes a delayed campaign that obstructs the
gacha link or the spin button on the gacha page. It remains installed through the
spin/settle, closing each popup kind at most once per home/gacha route (one
campaign plus one charge notice per route, four total); unknown,
duplicate or repeated controls are never force-clicked. An absent link continues.
The native gacha permits one click only for `canRollGacha=true,gachaTimes=0`.
Used state continues without clicking even when the home link is still present.
After a successful click, wait five seconds, then fetch new `/api/userPoint`
stock. Result-field parsing, panel verification and the 35-second result wait
are removed. No share, replay or daily-use tracking occurs. Preparation retains
the total 65-second bound. A Playwright/timeout/unknown preparation failure logs
`Younganimal daily gacha: {event: preparation_skipped, error_type: ...}` to job
stdout without raw error text. The resolver recovers read-only home, positive
fresh account auth/header, then freshly requested stock; old stock cannot select
candidates. Unknown stock/auth/access, AccessGuard stops and cancellation remain
fatal. No new setting or output Artifact is introduced.
Expected close-handler errors log `campaign_close_failed` inside the callback;
the blocked original action fails within its existing bound. This avoids a
Playwright event-listener exception leaking into the read-only recovery goto.

Charge-complete notice and popup diagnostics (2026-11-23): the native open
`dialog.dialog[data-e2e="pop"]` containing the exact whitespace-normalized
`「待つと無料」購読中作品のチャージが完了しました。` heading under
`div.dialog-content > h2.dialog-h.mode-waitfree` is closed through its unique
`div.dialog-content > div.dialog-f > button.dialog-f-btn`, whose label must be
exactly `閉じる`, type absent or `button`, and whose form ancestor must be absent.
The read link and top `dialog-close` X are never used. Campaign and notice use
separate temporary locator handlers, allowing sequential and delayed popups;
each kind's close is attempted once per home/gacha route with existing two-second
click/hide bounds. Handlers are removed in reverse installation order even on
failure. Unknown, duplicate, changed or repeated controls are not clicked.

Worker stdout `Younganimal home popup:` JSON has `home_ready`,
`campaign_detected/dismissed`, `charge_notice_detected/dismissed`,
`campaign_close_failed`, `charge_notice_close_failed`, `gacha_preparation_failed`
and `gacha_preparation_skipped` events. The readiness event is emitted when a
modal root exists, even if the gacha entry is absent. Diagnostics retain only
phase, visible modal count (up to four roots), bounded tag/class/`data-e2e`/type/role,
charge-heading marker count, up to eight controls with exact-close/read booleans,
and home-link/spin counts with up to five covering-element ancestors and their
controls. No actual headings, work titles, account/input values, URLs, HTML,
images, response bodies or raw errors are logged. Inspection has a one-second
bound and cannot replace the original error. These are operator stdout logs,
not new metrics or a Catalog/output schema. No setting or CLI flag is added.

The recent job `c56080cf-8b16-4a29-aa4c-3418cce02862` retained only a
`preparation_skipped/TimeoutError`, without popup structure; it cannot prove
which popup obstructed the page. Read-only shared-CDP home checks found no open
popup, but the currently served component source confirms the screenshot's
heading, read link, top X and unmarked footer close (the close handler only
sets popup state false). Current campaign source also explicitly uses `submit`;
the previous tested `button` type remains supported. Evidence:
`.tmp/ya-charge-popup-20261123/evidence.json`. All non-read requests were blocked;
no gacha, read link, rental, ticket, Catalog, Watchlist or library action was
performed. Real dismissal of this notice remains unverified; it is covered by
synthetic browser fixtures. The change is site-local home preparation, so
`note/00_core.md` needs no additional update for this correction.

Validation for the charge-notice correction: the complete Younganimal Premium
browser file, optional-gacha recovery browser file and Younganimal
live-access/policy/batch Unit files passed **224 tests, 0 failed / 0 skipped /
0 deselected**, 70.60s (72 existing Python/pytest-asyncio deprecations). XML:
`.tmp/ya-charge-popup-20261123/affected.xml`. Earlier focused selections passed
16 daily-gacha/popup cases (41 deselected) and six close-rejection/diagnostic
cases (57 deselected), both with zero skips. Coverage includes immediate/delayed
charge notices, absent gacha, sequential charge/campaign, source-observed
campaign submit type, no read/top-X/unrelated clicks, changed heading, missing/
duplicate/footer-label/form-owned close and unknown dialog rejection, structural
diagnostics with content exclusion, five-second settling and fresh-stock/error/
cancellation behavior. `ruff check src tests` and scoped whitespace checks passed.
Full pytest and separate Research suites were not rerun because the change is
site-local home preparation with unchanged shared runtime, resource and capture
contracts. Live checks were read-only source/structure inspections; actual notice
dismissal, gacha or ticket entry was not exercised live for this revision.

The 2026-11-23 correction passed the eight-file affected Unit/browser selection:
**380 passed, 0 failed / 0 skipped / 0 deselected**, 119.63s, 364 existing
Python/pytest-asyncio deprecations; `.tmp/hy-popup-20261123/final.xml`.
Both old/new close markers, home/gacha/delayed overlays, five-second settle,
ignored results, fresh-stock continuation and actual unknown/invalid close
recovery are covered, including preserved fatal stops/cancellation and no writes.
`ruff check src tests` and scoped whitespace checks passed. Full/Research suites
were not rerun because these are site-local preparation changes with unchanged
shared runtime and entry/capture contracts. No new Younganimal live close, spin
or ticket was exercised for this correction; the older live evidence below
does not verify the revised flow.

`/api/userPoint.bonusValue` supplies stock; `paidCoin` stays separate. Home zero
ends the whole Premium pass before episode entry. Otherwise the first Catalog
candidate alone verifies exact work/episode/access IDs, native Work recovery
and episode-wallet stock. Positive recovery is required for Premium; omitted
recovery is native Work-ready zero, while malformed explicit recovery is unknown.
A charged Work Ticket
selects no Premium candidate for that Work. The first N Catalog candidates are
selected for N tickets, with no quota-episode search or per-Work Premium limit.
Every selected entry rechecks live stock, identity/auth and current eligibility.
The next Work refreshes stock; unknown or conflicting state stops closed.

Site-local `premium_access.py` validates `ifRead`, then the open 1枚 / 15日間
confirmation and retained `rentConf` control. Each action is dispatched once.
Its checkout gate allows one exact selected-episode POST with integer amount0
and ticketCount1. Confirmation requires HTTP200, fresh same-account native
`purchased/hasAccess=true`, a positive <=1296000-second timer, continuing Work
recovery, precisely one ticket debit and unchanged coins. Existing bounded
native parsers, aggregate-conflict proof and episode route guard are reused.
At most two read-only refresh rounds share a five-second recovery bound.
The request-start + timer -1 second supplies conservative expiry, additionally
bounded by any agreeing newer series timer. Younganimal's existing no-cap
policy preserves it. Confirmed debit/expiry remain recorded if Viewer or later
capture fails. Normal mode continues on the same Page; grant-only creates no
CONTENT/Manifest/ZIP/Artifact and leaves Item pending. Already-readable entry
spends nothing. A confirmed last ticket finishes its candidate before stopping.
Premium does not update Work cooldown or a durable resource balance/state.

Live evidence (isolated Catalog/Watchlist/output under `.tmp/ya-premium/live/`):

- One gacha POST, native zero result and visible はずれ; no replay/share. The
  initially numeric-only zero-result check stopped closed; the observed label
  is now covered by the corrected synthetic production contract. No second
  live spin was used to retest that correction. Home popup close and already-used
  gacha continuation were verified on the production resolver.
- あそびあそばせ grant-only source34829 (`2daff889b6c82`) consumed18 ->17,
  persisted native15-day expiry, kept Item pending and created zero Artifacts.
- Normal source34828 (`8cf938c20849d`) consumed17 ->16 and completed14 pages
  through END/ZIP, with one Artifact. All14 WebPs decoded (960x1364), unique
  hashes; first/middle/final pages were visually inspected. Work state matched
  the read-only normal Catalog snapshot. Total consumption: **2 tickets**.
- Full and Incremental Discovery each observed154 known records without error;
  both grants remained active as paid rentals. Existing display-based parsing
  conservatively shortened their stored expiry by about two hours, preserving
  quota_started_at. This extension does not change Discovery rental semantics.

Verification: 418 affected Unit cases; 48 Younganimal Premium browser cases;
35 existing Younganimal entry/Work/direct/capture cases; 35 Hanayume Premium
regression cases; 1 rental-history Discovery case, all passed with zero skips.
Ruff `src tests` passed. Deselected cases are outside the chosen affected groups.
Full suite and Research/Probe suites were not rerun: production changes are
site-local and no research helper or shared Core contract was changed.
Live winning gacha, zero/last stock and error cases remain synthetic-only;
the real account was not exhausted. Other Works are not live verified.
Phase contract, file list and evidence paths: `runbooks/younganimal-premium/README.md`.

## Discovery target pacing (2026-12-26)

CLI/GUI Discover uses shared `discovery_inter_target_delay_ms` (15000 ms in
the root YAML) after this target closes, only before another target starts.
This applies to incremental, full and bounded Discovery.
The first/single/final target adds no delay; site changes retain the previous
site setting. Existing listing-page waits remain independent. See
[shared runtime details](00_core.md#phase-1-runtime-settings--pacing).
Synthetic CLI/worker ordering is verified; live timing is unverified.

## Stage07 complete-list preview / exclusion replay (2026-11-03)

Read-only preview covers every declared public numbered range with the existing
3s pacing, exact Work/range/row/total validation and a stable second row snapshot.
Only the unique public epList root under the unique main is inventory; account
history loading, skeletons or malformed history copies do not contaminate this
public-only path. Ordinary Discovery keeps its previous account/history checks.
Scripts, resources, redirects and POSTs are denied; no reader/normal Full/job or
store write is used. Public badges alone never create account grants.
Latest-first native positions are N..1. Exclusion preflight buffers these records
for one-shot exact-Page/full-target/30s replay; missing/stale/substituted proof
fails before IO/writes. Scope/order/segments and stable IDs are not rewritten.
2026-11-03 live series7103c2c1e9f08 returned156unique rows156..1 and a valid
one-hole plan; no save/Full/ticket/purchase/Capture occurred. Synthetic browser
tests include unresolved account skeletons, incomplete ranges and same-proof
isolated Catalog replay; test/review details are in registration PROGRESS.md.
Other Works/account states are not live-proven.

## Watchlist URL registration hook (Stage 06A, 2026-11-03)

Series entry; series identity.
Strict new-entry URL validation is supplied by registration/resolver.py and the
site-owned pure hook. Existing Discovery input, capture and access semantics
are unchanged. Title is unknown unless independently observed; no identity is
inferred from a label. Optional exact-series document observation requires a
unique matching canonical, unique og:title, and document title matching the
observed `<work> - <author> | ヤングアニマルWeb` shape. Redirects, subresources
and POSTs are blocked. Episode-to-series conversion remains unsupported.
Shared-CDP live check for series 7103c2c1e9f08 returned 藍より青し on
2026-11-03 05:54 JST; no episode/reader, resource, Discovery or data write occurred.
Complete-list preview now follows the separate Stage07 contract above.
The registration Page is dedicated and its restrictive route remains through
caller cleanup until Page close, including error/delayed-script paths. It is
never reused for reading or Discovery; shared browser/context routing is untouched.
Final Page-lifetime guard live recheck on the same series7103c2c1e9f08 passed at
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

# 11. Younganimal current implementation

Shared grant-only entry uses Core `entry_only`: it creates no page Manifest or
Progress state, ZIP, or completed Item; failure diagnostics are metadata-only.
The normal capture path and its output are unchanged (see `note/00_core.md`).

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

Younganimal now supplies target-bound complete-listing proof for its validated
full work-range inventory (`younganimal-work:<work_id>`) and supports native
bounded `discovery_scope`. Existing global positions are assigned from the
complete public work listing before slicing; authenticated account user rows
are excluded from this inventory. Only normal Full exhaustion publishes
proof, and successful Full also reflects classified acquisition flags for this
key. Incremental enables observed Sources; failed/partial runs keep existing
flags. Missing proof rows still block strict optional reconciliation, but
incomplete proof/sync state alone does not block Batch.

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
Younganimal Discovery. Batch plan remains read-only; use the same copy paths
for any separately authorized execution.

The older isolated Batch receipts later in this note that used an empty
Watchlist predate the shared v7 gate. They verify the site adapter/capture
behavior for those historical runs, not current Batch eligibility or a current
operational procedure. Current verification must use an explicit matching
Watchlist; scope-sync is optional maintenance.

## Initial canvas quiet failure diagnostics (2026-11-06)

Item/Source 35787, episode `811cf7640931d`, stopped before saving any page with
`Younganimal first canvas or wrapper identity/dimensions changed before quiet settle`.
The original metrics show failure about 2.7 seconds after candidate start, but
the original diagnostics retain neither side of the identity comparison. The
exact cause (node replacement, dimensions or canvas generation) is unresolved.
Two bounded direct shared-CDP initialization probes on the same episode succeeded;
the original intermittent failure was not reproduced. Additional first-image
delay and resize-event probes also initialized without that failure. These are
initialization observations, not full capture/END/ZIP verification.

At the user's direction this change adds diagnostics only. The existing exception,
identity comparison, one-second quiet requirement and five-second deadline are
unchanged; no retry, acceptance of changed canvases, seek recovery or access-resource
behavior is added. On this comparison failure, existing Runner diagnostics now
include `adapter_debug.capture.initial_canvas_quiet` in `diagnostics/metadata.json`:
`status=identity_changed`, elapsed/required/stable quiet milliseconds, expected slots,
`changed_fields`, and structural `initial`/`current` snapshots. Snapshots retain
viewer/pages/seek node IDs, DOM/capture epochs, viewport/DPR, seek, active/ready slots, typed nav/
splash state, and at most two wrappers' canvas node/parent IDs, dimensions,
generation and write counts. Unknown numeric values become null. No pixel bytes,
pixel fingerprints, source URLs, signed query parameters or account state are
added to these records. No new output file or CLI/config option is introduced.

Synthetic browser regressions force same-dimension buffer reset, width/height
change, canvas/holder/wrapper replacement and viewer/pages/seek replacement.
Each still raises the original error before any artifact and persists both
structural snapshots with the changed field identified. Existing malformed/
unsettled UI cases remain covered. The cause must be reassessed from a future
failure's metadata before changing the runtime behavior. Shared Core is unchanged,
so `note/00_core.md` requires no update.

Validation: capture Unit 479 and selected browser Integration 20 passed, zero
failed/skipped. The Integration selection covers the nine injected identity
failures, three existing UI failure cases and eight existing bounded initial
native redraw cases; metadata persistence and zero saved pages are asserted.
Global `ruff check src tests` and `git diff --check` passed. Full repository,
unrelated Integration and Research/Probe tests were not run for this diagnostic-only
site-local change. No full live capture or normal Batch rerun was performed.

## Current verification snapshot (2026-11-04)

### Normal Batch prefetch timeout (2026-12-01)

Item 58429 / Source 58736 (講座13) reached the first visible body at seek
19. Physical slot 3 stayed in `mode-req-render mode-loading` after the
five-second prefetch wait, so the attempt saved zero pages. The diagnostic
identified the pending slot. It did not identify why the load stalled.

When an exact direct viewer has a pending offscreen load at the deadline,
the adapter rechecks the same seek, viewport, role mapping, wrapper and
active-canvas identities, and readable active pixels with no new canvas
writes. It reports `PageChangeTimeoutError` and records
`prefetch_wait.retryable=true` only after those checks. Normal Batch can use
its existing single retry on a fresh Page after revalidating the direct
candidate. Viewer drift, unreadable pixels or a prefetch whose state cannot
be classified still fail as UNKNOWN. Neither path offers locator targets.
The capture proof and five-second prefetch budget still apply.

An isolated shared-CDP direct run of the exact episode reached END with
14 ordered 960x1364 WebP pages. ZIP CRC and full decode passed in
`.tmp/dec01-batch-live/younganimal/`. The live run did not reproduce the stalled
prefetch. Local Chromium fixtures exercise the typed timeout, native and
rendered success, seek drift, wrapper replacement and an active-canvas write
while a prefetch is pending.

### Capture versus offscreen prefetch: Item/Source 35445

The normal direct Batch on episode `64f1700ff1ea6`, work `2021bfca96ab9`,
saved 13 native pages and then rejected slots 14/15 at seek 11 with
`native_reader_layout_changed`. The complete two-record mutation journal in
`output/batch/younganimal/item-35445-source-35445-20261104T204229764732+0900-de7b8423110b4613a5c6524e6e9c4e99/diagnostics/metadata.json`
shows body wrapper 18 removing `mode-loading` and adding `mode-loaded` while
Python encoded the selected spread. Global DOM generation advanced 750 -> 752
and capture generation 732 -> 734. Route, seek, viewport, physical mapping,
viewer/wrapper/canvas identities, dimensions, exact rectangles, ready/visible
state, generation/write counts, source replay and selected RGBA all matched.
This is an in-flight prefetch completion competing with the strict global
capture epoch; the diagnostic shows no selected-page pixel or layout change.

`YounganimalAdapter._capture_page_selected` now checks the parsed body wrappers
before selecting either a native proof or a rendered capture. If an inactive
body has `mode-loading` or `mode-req-render`, `_wait_for_prefetch` waits within
`PREFETCH_READY_TIMEOUT_MS=5000`, using the existing 100 ms observation polling.
It requires the same seek, active/ready slots, viewport, frozen role/range
mapping, every wrapper identity and active canvas identity/dimensions/generation.
Once no body prefetch is pending, the existing stable-observation helper
requires matching active pixel/epoch signatures on two consecutive polls.
Untouched/unrequested base wrappers are not required to load, and no request,
seek, redraw, reload or entry action is added by this wait. See the December 1
entry for timeout classification. Failure/cancellation releases the bounded
candidate/proof window.

No mutation is exempted from the capture epoch. All native source/replay,
selection/post-encoding, rendered atomic PNG, contiguous-coverage, END,
max-pages and same-content guards remain. A new load completion after selection
still fails closed. The prefetch wait adds no in-page retry or CLI setting.
Top-level `prefetch_wait` debug/manifest metadata records `status`
(`not_started`, `not_needed`, `waiting`, `settled`, `timeout`, `invalidated`),
initial physical `slots`, and `seek_value` for the current capture attempt.

Synthetic browser regression covers a delayed offscreen load in the same
19-body layout, complete native and rendered capture through END/ZIP with
decoded pixel equality, timeout, wrapper replacement, and seek drift before
selection. The existing post-encoding rejection matrix also covers a new
offscreen loading-to-loaded transition after selection, which must save no
artifact and retain no proof or candidate.

An isolated shared-CDP direct Runner verification completed all 19 pages as
native WebP through END and ZIP on 2026-11-04. All manifest SHA-256 values,
decoded dimensions and ZIP CRC/count checks passed. The archive SHA-256 is
`6f93bc42baba119a3882a86ea3add1c437a66a6e097bc53f471f4d699c7a0fac`.
The first 13 decoded pages also exactly match the original failed run's saved
RGBA, and the corrected run includes the remaining six pages.
Evidence: `.tmp/ya35445-fix/live-2/report.json`. Every live capture reported
`prefetch_wait.status=not_needed`, so this verifies full episode compatibility;
the deliberately delayed live path is recorded separately below.
No independent live draw-time source-RGBA comparison is claimed. The probe
used one owned Page, direct identity configuration and dedicated output/library,
with no Catalog writes, ticket operation or normal-library replacement.
Its page route aborted 37 non-read POST requests; this is not an audit of all
site-side effects. An initial harness invocation stopped before navigation
because it lacked the Batch target identity; only the corrected second run
is the live Capture/END/ZIP evidence.

A second isolated same-episode direct run delayed each of four naturally
requested body-image paths (suffixes 16..19) by three seconds, once per path,
before continuing the ordinary request. No extra image/API request was issued.
It exercised the new readiness wait at seek 13 with pending physical slots
16/17, and at the original failure seek 11 with pending slots 18/19.
Both waits reported `settled`; all 19 pages remained `native_source_canvas`
WebP and reached END/ZIP. Every decoded page matched the undelayed run's RGBA,
and all SHA/dimension/ZIP checks passed. The delayed archive SHA-256 is
`3e6090ca1fe9ed852c70333bfa6fb90903f5ed8bfa48ac75f0a54b9c6069180b`;
evidence is `.tmp/ya35445-fix/live-delayed/report.json`. This was instrumented
network latency, not a claim about naturally reproducing the exact original
timing. The same direct/no-Catalog/no-ticket constraints applied and 37 POSTs
were aborted. Timeout and drift rejection remain synthetic verification.

Validation: `tests/unit/test_younganimal_capture.py` (478 cases) plus
`tests/integration/test_younganimal_adapter_browser.py` (406 cases) passed:
884 passed, zero skipped, five existing Python 3.14/pytest-asyncio event-loop
deprecation warnings, 780.48 seconds. The final six-case prefetch/post-selection
subset also passed after making fixture completion scheduling independent of
initialization speed; it overlaps the 884 cases and is not counted again.
`ruff check src tests` and scoped `git diff --check` passed. Repository-wide
pytest, Research/Probe and separate Discovery/Policy suites were not run:
the change is confined to this site's capture readiness, with no Core, data
model, Discovery, access-policy or resource behavior change.

### Initial blank, odd body and one trailing PR: Item/Source 36917

The free direct Batch failed before capture with `Younganimal PR-tail body
mapping changed`. Its initial-blank/single-PR branch supported even bodies
only; the 20-second wait could not resolve a stable unsupported odd shape.
The bounded shared-CDP public-seek probe reproduced the rejection at all nine
seeks on `0677335912071` and rewound to 17. Observed roles are top PR 0,
exact empty lead 1, eleven bodies 2-12, CI 13, PR 14, Good 15 and Last 16.
Seek min=1/max=17/step=2 has first+top-PR at 17 (centers 0/1), body pairs
without phase flags at 15..7, final body/CI with CI+PR at 5 (12/13),
PR/Good with PR at 3 (14/15), and Last-only at 1 (16). Last is the unique
visible/centered terminal marker only at minimum seek.

`top_empty_single_pr_odd_body` derives odd B=N-6>=5 and max=N, separately
from even B>=4/max=N-1. Python parsing, native layout proof, CI geometry
and resumed-entry rewind use the same variant. Exact roles/capabilities,
phase/center/range checks, initial blank skip, frozen body coverage before
END, native replay/node/write/epoch/post-encode checks and atomic PNG fallback
remain mandatory. No counts/IDs are allowlisted. Shorter unobserved shapes,
arbitrary PR counts and drift fail closed. No CLI/config, timeout, pacing,
access/resource, shared Core, Batch or schema change is introduced;
`note/00_core.md` needs no update. The original Batch command can be rerun.

Production Batch on an online-backup Catalog with an explicit copied matching
Watchlist completed eleven bodies through END and ZIP at max_pages=11
(CrawlRun 14870). All members are ordered native 848x1200 lossless VP8L WebPs.
Full decode, unique hashes, manifest/frozen slot coverage, CRC, Artifact
SHA-256/size and isolated Item completion checks passed; ZIP size 5,306,399
bytes. Pages 1/6/11 were visually checked without missing regions or viewer
chrome. The normal Item/Source/runs/artifacts were checked unchanged and Item
36917 remains pending for the user's normal rerun. The request guard blocked
35 mutating requests and observed no checkout attempt; baseline probe blocked
36. This is production-proof/output verification, without an independent
live source-RGBA equality claim. Other episodes/layouts remain unverified.
Sanitized evidence and isolated scripts are ignored under
`output/younganimal-fix-36917/`; no real-site fixtures or credentials are added.

Validation: capture Unit 478, packaging 26 and selected browser Integration
143 (104 layout/drift/post-encode cases plus 39 existing native Runner cases)
passed, 647 distinct cases, zero failed/skipped in the final selections.
New B=11/B=5 synthetic cases cover complete ordered source-RGBA equality,
native and forced rendered fallback, resumed END entry/rewind, draw before
translation, final single body, CI-widget stability, END/ZIP, structural drift
and post-encoding replacement/seek rejection. Initial setup failures from
the default pytest temporary directory and Windows long paths were resolved
using dedicated writable/short temporary paths; no production change was
made for them. Existing asyncio deprecation warnings remain. Global Ruff and
scoped diff checks passed. Full repository, unrelated browser, Discovery,
Policy/access and Research suites were not run for this site-local layout fix.

### Coin-only paid classification (2026-10-24)

Discovery recognizes the authenticated, canonical work/episode-bound native
`paidContent` + `hasAccess=false` state with an omitted
`timeRemainingInSeconds` field as `paid`. A positively observed denial clears
a stored grant. Exact free and active rental labels retain precedence; no
paid-content timer creates or shortens a grant. Null/zero/positive/malformed
timers, true/unknown access, absent/conflicting rows, foreign work and missing
authentication cannot establish an unpaid coin episode and preserve stored
grants. Unknown values remain fail-closed. There is no price/text heuristic,
new API request, setting, CLI option, Core/Policy/schema or capture change.
The existing Policy excludes paid rows without active rentals from Batch;
the GUI counts them as paid rather than unknown after the next Discovery.
Existing stored states are refreshed by normal Full or Incremental Discovery,
not by a database backfill. No normal Catalog/library was changed in this work.

Shared-CDP inspection on 2026-10-24 verified coin icon/70-coin DOM prices and
matching `paidContent` denials on Asobi Asobase range 5. A production adapter
Full traversal then returned all 154 episodes: 3 free, 133 quota, and 18 paid
(including two active rental observations). All sixteen previously unknown
Sources became paid without grants. The dedicated Page blocked 140 mutating
POSTs and no ticket/purchase control was clicked. Only natural listing GETs
were observed; the normal Catalog was read-only. The earlier one-range probe
blocked nine POSTs. Reduced evidence and the bounded verification script are
ignored under `output/younganimal-paid-20261024/`; no account identifier,
cookies, signed URL or comic content is retained. This verifies this work's
observed coin-denial shape, not every paid/owned access state or all works.

Validation: 93 Discovery/Policy Unit cases and all nine Discovery browser
Integration cases passed with zero skipped. The final Full/Incremental refresh
and rental-to-denial browser selection was rerun (two passed). Coverage includes
unknown-to-paid refresh, stale-grant clearing, paid exclusion from Batch,
free/rental precedence, unavailable authentication and contradictory timers.
Global `ruff check src tests` and scoped `git diff --check` passed. An initial
Unit run passed 90 cases but hit a temporary-directory permission error in one
fixture; the complete rerun with an isolated writable basetemp passed. Research
and full repository suites were not run for this site-local classification
change. Shared Core behavior is unchanged, so `note/00_core.md` is unchanged.

### Initial blank plus one trailing PR: Item/Source 36943

Item/Source 36943 (`9537ccc6e3c6e`, ペンと手錠と事実婚 / 第1話)
failed before capture with `Younganimal PR/Good/Last tail roles changed` inside
the existing 20-second readiness bound. Failure metrics
`17c11ed2fe1b463ab3f61e68617aff29` and a bounded shared-CDP probe show fifty
wrappers: top PR 0, exact empty lead 1, body 2-45 (44 pages), CI 46, one PR
47, Good 48 and Last 49; seek min=1/max=49/step=2. This differs from 36832's
no-extra-blank odd-body single-PR profile. The prior top-empty PR-tail branch
recognized only three PRs and fell through to the two-PR tail check.

`top_empty_single_pr_even_body` supports this observed structural family:
positive top-empty/horizontal/spread/RTL and PR/CI/Good capabilities, no
vertical/single modes, exact canvas-free top PR/blank/CI/PR/Good/Last roles,
and contiguous known even body B=N-6>=4. The exact public range is
min=1/max=N-1/step=2. Counts and IDs are derived, not allowlisted. The odd-body
counterpart is supported separately above. Shorter unobserved shapes, arbitrary
PR counts, missing roles, wrong ranges/phases/centers and non-body canvases
remain rejected. Previous single-PR/three-PR and two-PR profiles are retained.

All 25 live public seeks were checked and rewound:

| Seek | Centered wrappers | Phase | State |
|---|---|---|---|
| 49 | 0, 1 | first + top-PR | exact initial blank |
| 47..5 by -2 | 2/3..44/45 | none | body pairs |
| 3 | 46, 47 | CI + PR | CI + single PR |
| 1 | 48, 49 | Last + PR | Good + unique visible/centered Last |

The existing single public step skips only the proven initial blank; resumed
entry explicitly rewinds to that blank before the first body pair. Python,
native JavaScript and CI mutation geometry use the same exact mapping.
PR-tail seek/phase arithmetic now distinguishes the even physical total's
Good/Last terminal spread from a Last-only terminal wrapper; body parity
alone cannot identify it when an initial blank is present. The legacy shorter
two-PR top-empty validator no longer revalidates an already proven PR-tail
as its different layout. Frozen coverage, exact selected centers, native
source/replay/pixel equality, identity/generation/write, post-encode proof and
complete-body-before-END guards remain. Native lossless WebP and atomic PNG
fallback are unchanged. There is no CLI/config, access/resource, pacing,
timeout, shared Core, Batch or schema change; `note/00_core.md` is unchanged.
Use the normal `batch run --site younganimal` command.

The baseline probe reproduced rejection at every public seek, blocked 31
mutating requests and observed zero checkout attempts. Production Batch for
the current free Source, with an online-backup Catalog and explicit copied
matching Watchlist, completed all 44 bodies and END with max_pages=44
(CrawlRun 14126). All members of the 22,945,884-byte ZIP are ordered, unique,
single-frame native 848x1200 lossless VP8L WebPs without rendered fallback.
Retained manifest slot coverage, full decode, fingerprints, CRC, Artifact
SHA-256/size and isolated Item completion checks passed. Thirty mutating
requests were blocked and no checkout was attempted. Normal Item/Source/
runs/artifacts were checked unchanged and the Item remains pending for a
normal rerun. Metrics `2fccdc621bbb400fba968126946228a8` show one completion
and zero failure/retry/403/429/5xx/challenge/CAPTCHA. p1/p22/p44 were visually
checked without missing regions or viewer chrome. This is production-proof/
output verification, not a separate live source-RGBA equality measurement.
Evidence/scripts remain ignored under `output/younganimal-fix-36943/`; no
real-site fixture, authentication state or signed source is committed.
Other episodes/layouts remain unverified.

Validation: all 465 capture Unit cases and all 26 packaging cases pass with
zero skipped. The 54-case focused browser selection passed, including B=44
and boundary B=4, resumed END entry, draw-before-translation, full native
source-RGBA/PNG fallback equality, disjoint CI-widget mutations, profile drift
and post-encoding replacement/seek rejection. The final affected browser
selection passed 140 cases (0 failed/skipped, 240 unrelated cases deselected,
301.09s; five existing asyncio deprecation warnings), including the corrected
test-only expected seek value. The selection covers top-empty/single-PR/three-PR,
tail post-encoding mutation guards and all native spread Runner profiles.
Combined with Unit and packaging, 631 distinct selected cases passed. Global
Ruff and scoped diff checks passed. Full repository and unrelated browser,
Discovery/Policy/access/Research suites were not run for this site-local
capture/layout change.

### Odd body plus one trailing PR: Item/Source 36832

Item/Source 36832 (`a35f2207af39f`, ペンと手錠と事実婚 / 第65話➀)
failed before capture with `Younganimal PR-tail body mapping changed` inside
the existing 20-second readiness bound. Metrics
`c9f6da25cbca46adb359affa1417a1eb` and saved diagnostic roles show sixteen
wrappers: top PR 0, body 1-11, CI 12, one PR 13, Good 14 and Last 15, with
seek min=1/max=15/step=2. The previous single-PR profile required even body
count and rejected this stable odd-body combination; increasing the wait
would not resolve it.

`standard_single_pr_odd_body` now supports this exact structural family:
horizontal/spread/RTL, positive PR/CI/Good capabilities, no top-empty,
vertical or single flags, exact canvas-free top PR and CI/PR/Good/Last roles,
contiguous known odd body B=N-5>=5, and min=1/max=N-1/step=2. Counts and IDs
are derived, not allowlisted. Unobserved shorter odd-body single-PR shapes (B<5), an
unproven blank/single-PR combinations, arbitrary PR counts, body gaps, wrong
capabilities/ranges/centers and non-body canvases remain rejected. Existing
even-body single-PR and both three-PR parity profiles retain their contracts.

All eight live public seeks were checked and rewound to the start:

| Seek | Centered wrappers | Phase | State |
|---|---|---|---|
| 15 | 0, 1 | first + top-PR | first body |
| 13..5 by -2 | 2/3..10/11 | none | body pairs |
| 3 | 12, 13 | CI + PR | CI + single PR |
| 1 | 14, 15 | Last + PR | Good + unique visible/centered Last |

Python parsing, native JavaScript layout proof and CI mutation geometry use
the same odd single-PR mapping. Existing public seek, frozen role/coverage,
source/replay/pixel, identity/generation/write, final-center, post-encode and
complete-body-before-END guards remain mandatory. Native lossless WebP and
atomic rendered PNG fallback are unchanged. No CLI/config, access/resource,
pacing, timeout, shared Core, Batch or schema change is introduced, so
`note/00_core.md` needs no update. Use the normal `batch run --site younganimal`
command; normal Catalog state remains pending for an ordinary rerun.

The bounded baseline shared-CDP probe reproduced the original rejection at
every seek, blocked 31 mutating requests and observed zero checkout attempts.
Production Batch for the current free Source, using an online-backup Catalog
and explicit copied matching Watchlist, then completed all eleven bodies
through END with max_pages=11 (CrawlRun 14121). Every ordered ZIP member is native 848x1200 lossless VP8L
WebP, with unique hashes, no rendered PNG fallback and all eleven frozen
body slots covered. The retained manifest, full decode, ZIP CRC, Artifact
SHA-256/size and isolated Item completion checks passed; archive size is
5,742,540 bytes. Thirty mutating requests were blocked, no checkout was
attempted, and normal Item/Source/runs/artifacts were checked unchanged.
Metrics `dfdf132302704781bdbf5c486f7104d9` show one completion and zero
failure/retry/403/429/5xx/challenge/CAPTCHA. p1/p6/p11 were visually checked
without viewer chrome or missing regions. This live audit verifies the
production proof/output path; no separate live source-RGBA equality is claimed.
Evidence is ignored under `output/younganimal-fix-36832/`; no real-site fixture,
cookie or signed source is committed. Other episodes/layouts remain unverified.

Validation: 49 targeted Unit/browser tests passed (0 skipped), including all
observed phases, structural/phase/terminal/native selection rejection, B=11
and boundary B=5 native Runner/END/ZIP source-RGBA equality, disjoint CI-widget
mutation handling, and forced rendered PNG pixel equality. The complete
affected capture Unit/browser Integration/packaging selection passed 838 tests
(0 failed, 0 skipped, 656.67s; five existing asyncio deprecation warnings).
Global Ruff and scoped diff checks passed. Full repository and separate
Research/Discovery/Policy/access suites were not run for this site-local layout
change. The first isolated CLI invocation hit CP932 output encoding
before starting a candidate; its UTF-8 rerun completed without a code change.



### Ticket-entry category prefetch: Items 33403, 36914 and 52086

The 2026-10-22 06:01:52 JST grant-only attempt on episode `c54c96563dfb3`
/ work `94d9f27c19815` failed before any ticket action. Its diagnostic
`ticket_action_attempted` is false; the corresponding metrics contain zero
`/api/checkout/rental` requests and no HTTP 403/429/5xx. The first rejected
request was the natural main-frame, non-navigation GET fetch for the exact
path `/category/manga/day/2/1`. A bounded shared-CDP read-only reproduction
confirmed both `_rsc` query and `rsc` header markers. The same error reason
alone did not identify this path; diagnosis used the retained first-failure
request and the live trace.

The 2026-10-25 07:36:21 JST grant-only attempt on Item/Source 36914
(episode `261961fc76595`, work `2a1c114334a86`, 第24話①) failed on the
different exact path `/category/manga/day/1/1`. Its retained diagnostic also
shows `ticket_action_attempted=false`; metrics run
`37f1bed5905849ce9a9d656d01d19116` contains zero rental-checkout requests and
zero HTTP 403/429/5xx. A bounded shared-CDP baseline reproduced that natural
non-navigation main-frame GET fetch and confirmed both RSC markers.

The 2026-11-23 07:38:34 JST grant-only attempt on Item 52086 / Source 52393,
episode `d981278f4fe8d` / work `8f7368e602ae0` (3月のライオン Chapter.100 泳ぐ人①),
failed on `/category/manga/day/5/1`. Both retained failures (07:37 and 07:38) show
`ticket_action_attempted=false`, main-frame non-navigation GET/fetch and the
same first fatal path. The later metrics run
`12f3fc693918451e92be6175741a0ada` contains no rental-checkout response or
403/429/5xx. The shared-CDP baseline reproduced that exact natural request and
confirmed both `_rsc` query and `rsc` header markers, with zero clicks/checkouts.

`live_access.guarded_route_reason()` now recognizes those three exact paths under the
existing known-page predicate: exact HTTPS site origin, GET, fetch, main frame,
no navigation, and both RSC markers. The route is recorded and aborted before
downstream dispatch while the selected episode operation continues. Recognition
does not authorize visiting a category page. Other category paths, suffixes,
trailing slashes and other signatures remain fatal. Existing target identity,
auth, one-click, consumption proof, HTTP/access-stop, and unknown-route checks
are retained. No CLI/configuration, shared Core, Catalog or resource-policy
change is required.

Evidence: `output/younganimal-error-33403/baseline.json` and `fixed.json`.
Each probe owned one Page and made one main-document request to the exact
episode, blocked all 26 mutating requests, and observed zero click events and
zero checkout attempts. The baseline reproduced the fatal category route;
the fixed production guard recorded four known-page prefetches including the
category path, with no failure and the canonical URL unchanged. No ticket use,
normal Catalog/library write, capture or consuming grant-only retry was made.
The fix verifies route handling; fresh consuming entry remains unverified here.

36914 evidence is ignored under `output/younganimal-error-36914/`: the bounded
`probe.py`, `baseline.json`, and `fixed.json`. Each probe used one owned Page,
one exact episode main document, unchanged canonical URL, zero click events
and zero checkout attempts. All mutating requests were blocked (26 baseline,
24 fixed). The fixed production guard recorded three known-page prefetches,
including day/1/1, with no fatal reason. Only the owned Page was closed; no
normal Catalog/library write, capture or consuming grant-only retry was made.
There is no new CLI/configuration, generic access/resource or shared Core
behavior, so `note/00_core.md` needs no update. Rerun the existing Batch
command to use the fix; unknown routes still fail closed.

52086 evidence is isolated in `.tmp/ya-rsc-20261123/`: the bounded `probe.py`,
`baseline.json` and `fixed.json`. Each probe used one owned Page and one exact
episode main document, with unchanged canonical URL, zero clicks, zero checkout
attempts and zero category responses. All mutating requests were blocked (23
baseline, 21 fixed). The baseline reproduced `unknown_rsc_page_route`; the fixed
production guard recorded/aborted day/5/1 as one of three known-page prefetches,
with no fatal reason. No normal Catalog, Watchlist, library, capture, ticket or
consuming grant-only retry was performed. The current revision extends only the
site-local exact-path abort predicate; no shared runtime/resource/CLI contract
changes and no `note/00_core.md` update are needed for this correction.

2026-11-23 validation: the complete live-access, policy and batch Unit files plus
the complete Premium browser file passed **197 tests** (68 existing deprecation
warnings, 52.76s). The Adapter browser `-k 'ticket or grant'` selection passed
**28 cases**, with 407 unrelated cases deselected (5 existing deprecation
warnings, 69.70s). Both runs had zero failures/skips. XML evidence is
`.tmp/ya-rsc-20261123/affected.xml` and `browser.xml`. This covers strict day/5/1
signature/near-miss rejection, abort before downstream dispatch, normal Capture/END,
grant-only continuation, Premium regressions, unknown-route diagnostics and
post-consumption failure/cancellation persistence. `ruff check src tests` and
scoped `git diff --check -- src tests note docs` passed.

The initial broader `-k 'prefetch or route'` selection also selected a legacy
rendered-capture case: 127 passed, 1 failed, 428 deselected, zero skips.
`test_younganimal_drains_offscreen_prefetch_before_selecting_capture[rendered]`
expects the unsupported rendered fallback and fails with `Younganimal generic
locator and screenshot fallback is unsupported`. The same isolated case fails
with the HEAD route classifier restored in memory by
`.tmp/ya-rsc-20261123/check_baseline.py`; no production file was reverted.
This preexisting capture-fixture mismatch is unresolved and outside this
exact-route correction. Full pytest and separate Research/Probe suites were not
run because shared Core, capture, Catalog/resource policy and research helpers
are unchanged. Live verification covers read-only route handling only; consuming
grant-only/normal ticket entry was not replayed.

Validation covers 128 live-access/policy/batch Unit cases and 24 real-browser
ticket-entry Integration cases, including normal Capture/END and grant-only
continuation with zero downstream category dispatch, malformed signatures,
unknown-route diagnostics before click and consumption persistence after a
later failure. The expanded day/1/1 signature regression failed on the original
code and passes after the fix. All selected tests pass with zero skipped, using
isolated workspace basetemps (356 unrelated browser cases deselected).
Existing pytest-asyncio deprecation warnings remain. Global `ruff check src tests`
and scoped `git diff --check` pass. Full repository pytest, unrelated
Discovery/Viewer Integration and standalone Research tests are outside this
small site-local routing change; live verification is the non-consuming route
probe above, not a consuming entry run.

### Remaining PNG fallback correction after recrawl: 36225 / 35454

Read-only Catalog and ZIP inspection found 275 latest successful Younganimal
archives: 256 WebP-only and 19 containing PNG. Thirteen have one leading WebP
followed by PNG, four are PNG-only, and two (34226 / 36040) have only their
first page in PNG. The PNGs have rendered bitmap dimensions; the scan does not
identify native codec fallback. Evidence and the complete item list are in
`output/younganimal-fallback-investigation-20261021/offline-archive-audit.json`.
This is a snapshot of the selected latest successful archive per completed
Item, not a scan of backup ZIPs or a claim that every remaining item has one
cause.

The reported examples are current recrawls, not old files: 36225 completed at
2026-10-21 12:26:58 JST (11 pages: one 960x1364 WebP and ten 933x1327 PNGs),
and 35454 at 12:16:55 JST (21 pages: one 960x1376 WebP and twenty 925x1327
PNGs). Both ZIP CRC checks pass. Their normal temporary capture directories
are no longer retained, so historical per-page fallback reasons cannot be
read back from the Catalog.

Bounded pre-fix shared-CDP probes reproduced both as `standard_odd_body`:
the first body is native, but the next two spreads report
`native_candidate_missing_or_stale`. At seek 15 on 36225, bodies 2/3 draw
while centered wrappers remain 0/1; at seek 13, bodies 4/5 draw while centers
remain 2/3. 35454 has the same ordering at seeks 25 and 23. The full native
source canvases and supported fractional destination rectangles are present.
The old `exactStandardOddBody(..., forDraw=true)` rejected those draws because
its lead-bearing branch unconditionally checked final centers. The candidate
was discarded before selection; a longer later wait could not recover it.
Baseline reports are `baseline-36225.json`
and `baseline-35454.json` under the evidence directory above.

Current native proof defers those geometric checks only at draw time, including
the first body's lead center during rewind. Exact roles, capabilities, phases,
range, route and active slots remain required. Selection and post-encoding
verification retain all final centers, replay RGBA, identity, writes/epochs,
paint, dimensions and geometry checks. Earlier diagnostic-only counterfactual
reports (`counterfactual-36225.json` / `counterfactual-35454.json`) independently
verified source RGBA on the first five pages of each example.

The two first-page-only cases were separately sampled with unchanged capture
behavior: 34226 is `standard_single_pr` and 36040 is `top_empty_no_pr`.
Both returned five native WebP pages, including the first, in this probe.
Their historical initial PNG cause remains unconfirmed; missing draw-time
evidence during initialization is a hypothesis for these two, not a diagnosis.

The other 15 archives with extensive PNG were then individually probed with
unchanged capture behavior (`remaining-<item>.json`). All are
`standard_odd_body`; all reproduce the same center-gate rejection and
`native_candidate_missing_or_stale` in their sampled subsequent spreads.
Thus this defect is live-confirmed on all 17 extensive-PNG cases, without
claiming attribution of every historical page or a complete-episode fix.
The three-body 35268 sample captures its complete three bodies; the other
samples capture five bodies each. No END/ZIP verification is claimed.

An additional initialization failure was observed on 35414 / 35416 / 35418:
their sampled first body also falls back. Every recorded full-frame first-body
draw at max seek occurs before `mode-has-comic-info` is set, making both the
existing and counterfactual odd-layout predicates false. The later stable
layout is valid, but the first-body candidate has already been missed. A
subsequent redraw at the next seek is no longer eligible as the first active
body. This is separate from the final-center gate. The historical first-page PNGs of
34226 / 36040 and of the four PNG-only ZIPs cannot be attributed retrospectively
without their original per-page traces.

For early full-frame canvas-source draws rejected because no strict layout is
available, the native observer retains only a weak target-node marker, never
unproven source pixels. A successful later candidate clears that marker.
After known-layout readiness and initial UI/pixel quiet, initialization checks
whether the first active body still has such a missed draw and no current
candidate. Only then, and only when another body spread exists, it clears the
bounded native window and uses the public seek once to the next body spread
and once back to the first. Both seeks must restore exact frozen mapping,
expected active/ready slots, readable stable pixels and unchanged rendered
dimensions, within existing bounded waits; initial UI/pixel quiet is required
again. Captured-slot coverage remains empty throughout this initialization.
The later capture must independently pass every existing native proof.
`initial_native_redraw` diagnostics report the two seek values, initial slots
and `started` / `redrawn` status. This hint never authorizes capture.

There is no reload, ticket/entry action, new CLI/config option or Core change.
Missing source evidence without an observed early draw causes no extra seek.
Single-body episodes have no next body to visit and retain PNG fallback.
An unsupported source after the one revisit still falls back atomically to
rendered PNG; there is no retry loop. Unknown layout, route or dimensions during
the revisit stop the run. A first isolated live audit encountered
`native_replay_pixel_mismatch` after the revisit and correctly retained PNG;
that guard is unchanged, and this change does not promise WebP for unsafe
evidence. A diagnostic forced-candidate-loss probe on 35414 verified the
two public seeks and native recovery without weakening replay.

All 21 final successful probes use one owned Page/main-document per target,
strict `direct` entry, and block mutating requests. Two of the additional
targets use existing grants; no new resource is requested. Probes restore the
original public seek and close only their owned Page. No ticket action, normal
Catalog/library write, or durable image output was performed. The isolated
probe stored metadata and hashes, not source images. Those pre-fix checks are
bounded diagnosis, not complete episode re-acquisition.
`verify_evidence.py` passes for the 17 reproduced center-gate cases, the two
unreproduced first-page-only cases, ten independent counterfactual source-RGBA
checks, restored seeks, no adapter ticket action, and unchanged hashes of all
19 normally selected fallback archives. `evidence-summary.json` summarizes
the pre-fix reports.

Fix verification uses `output/younganimal-fallback-fix-20261021/` and isolated
Runner/ZIP output under its `verified/` directory, never the normal Catalog or
library. Final verification covers **all 19 previously flagged episodes / 227
body pages**, with zero PNGs: every episode reaches END at max_pages, every
decoded WebP matches an independent draw-time source RGBA SHA-256, and every
isolated ZIP passes CRC, manifest order, dimensions and encoded SHA checks.
Each final report has one main-document request, blocked mutating requests,
no adapter ticket action and its original public seek restored. Final warm
runs did not request an initial revisit; the new recovery branch is covered
by synthetic late-capability cases and the separate forced-loss live probe.
`live-summary.json`, per-Item `live-report.json` / `live-manifest.json`, and
`verify_live.py` contain the final evidence. The earlier 35414 replay-mismatch
audit remains an unsuccessful all-native audit, not a passing run.

During this work, separate maintenance relocated the 19 original archives
to `output/reimport-backup/20261021-134355+0900/` and updated their Catalog
locators. The verifier follows the exact original item/hash through the
read-only Catalog and confirms that all 19 original byte hashes are preserved.
This fix and its probes do not write the normal Catalog, publish the isolated
ZIPs to the normal library, or restore/undo that concurrent maintenance.

Validation: **588 Unit tests passed** across the five Younganimal Unit files
(1.26 seconds, existing warnings). **352 unique Adapter browser Integration
cases passed**, covering the complete current file in partitions: the original
33 native Runner cases, three added odd B=3/11/21 Runner cases, 314 other
cases, and two additional initial-recovery variants covered in the eight-case
initial-recovery selection (six overlap the 314). The 314-case partition took
527.85 seconds; all partitions have zero skipped tests. The synthetic odd-body
viewer now draws before CSS centering, matching live evidence; full Runner
pixel/END/ZIP checks therefore regress the old missed-candidate bug. Initial
tests cover late capability on standard odd, no-top-PR odd and single-PR
layouts, single-body/no-source avoidance, one-attempt unsupported fallback,
frozen-mapping and dimension drift. Existing mutation, cancellation, whole-spread
fallback, route/access and postproof tests also pass.

The first browser attempt used a nonexistent basetemp parent. A later overly
long Windows basetemp prevented atomic diagnostic metadata creation in an
existing route test; a short workspace basetemp restored that test without
production changes. These are not passing attempts. Final logs are under
`output/younganimal-fallback-fix-tests/`: `unit.log`, `native-r2.log`,
`odd-r3.log`, `browser-r2.log`, `initial-final.log` and `collected.txt`.
`ruff check src tests`, scoped `git diff --check`, and offline `verify_live.py`
pass. Full repository pytest, unrelated Discovery browser Integration and
existing Research/Probe suites were not selected because there is no shared
Core, browser/session, policy, Catalog, entry/Discovery or research-implementation
change. Real-site full-episode verification is the nineteen-case run above.

### No lead wrapper, CI present, even body: Item/Source 36105

Normal Batch `7e860551efc745a7b7ad429a2c6e8d16` stopped before capture on
`847b9bebb9373` / work `c90adbd082b78` (#3 原告八日堂、被疑者栖佑、共犯疑い大桑。②)
with `leading PR placeholder changed`. It has twelve body wrappers without a
lead and with CI. The preceding no-lead/CI implementation supported odd bodies
only. The mismatch cannot be repaired by waiting longer. Original metrics have
219 requests and zero HTTP 403/429/5xx, challenges, CAPTCHA or retries.

Bounded shared-CDP metadata evidence:
`output/younganimal-fix-36105/metadata-probe.json`. All nine public seek states
were checked without pixel reads; the starting seek 17 was restored and 32
mutating requests were blocked. Exact roles: body 0-11, CI 12, PR 13-14,
Good 15 and Last 16; N=17/min=1/max=17/step=2.

| Seek | Centered wrappers | Phase/state |
|---|---|---|
| 17 | 0, 1 | first-only / first body pair |
| 15..7 by -2 | 2/3..10/11 | no phase flags / body pairs |
| 5 | 12, 13 | CI+PR / CI and first PR, no body capture |
| 3 | 14, 15 | PR-only / second PR and Good, no capture |
| 1 | 16 | Last-only / unique visible and centered Last |

The explicit `no_lead_ci_even_body` profile derives even B=N-5>=6 and max=N.
It shares the odd family's positive horizontal/spread/RTL and PR/CI/Good
capabilities, absent top-empty/vertical/single flags, exact canvas-free
CI/PR/PR/Good/Last tail and contiguous known body classes. All selected centers,
phase flags and seek bounds must match. Both profiles initialize/rewind to
body 0/1; every frozen body is mandatory before END. Even bodies finish at
seek 7, with two following non-body spreads and Last-only END. Odd bodies
retain their final body/CI at 5 and Good/Last with Last+PR at 1. Python parsing,
native proof and CI mutation geometry derive the same parity map. The native
and CI classifiers exclude these proven no-lead profiles from the older
lead-bearing odd-body candidate, even though max=N is shared by two distinct
structures. Parity alone never authorizes roles or source attribution.

Source replay, retained nodes/write epochs, draw-to-selection translation,
post-encoding proofs, atomic rendered PNG fallback, bounded waits, max_pages
and premature-END checks remain. No ID/count allowlist, Core, resource, CLI
or timeout change was made. B<5 no-lead/CI shapes remain unsupported.

Isolated direct production Runner evidence:
`output/younganimal-fix-36105/verified/live-report.json` and `live-manifest.json`.
With max_pages=12 it captured every body slot 0-11 in order, reached END at
seek 1 and packaged twelve native 960x1364 WebPs, zero PNG fallbacks. Every
decoded output matches an independent draw-time source RGBA SHA-256; this
proves source canvas pixels, not original response bytes. ZIP CRC, decode,
manifest order, dimensions and encoded hashes pass. Archive SHA-256:
`58342ea45f43f0fd69517934f0605e69ec6c0cd808464c18dabb5dafb0d5d68b`.
One main-document request, 30 blocked mutating requests and no adapter ticket
action were observed. Only the owned Page closed. The normal Catalog/library
and remaining 40-candidate normal Batch were not modified or rerun.

Synthetic coverage extends the existing no-lead/CI tests for B=12/B=6 native
capture and B=12 rendered fallback through END/ZIP at max_pages, rewind from
END, all phases and source RGBA equality, capability/role/range/center/Last
rejection, direct native profile drift, pure translation versus size/relative
changes, post-encoding canvas/seek changes, CI widget mutation geometry and
premature END. B=6 is a structural boundary fixture, not another live sample.
Final validation: **588 passed** across the five Younganimal Unit files
(1.12 seconds, 199 existing warnings), and **196 passed / 145 deselected** in
the affected Adapter browser Integration selection (497.17 seconds, five
existing warnings). Zero skipped tests. Browser selection was
`no_ci or no_lead or lossless_native_spreads_after_pixel_proof or
tail_profile_post_encoding or pure_translation or ci_scroll`.
The two CI-overlap cases were strengthened to overlap only body slot 0 and
rerun successfully (3.40 seconds); these overlap the 196 cases, not additional
unique tests. The focused three even-body Runner cases also passed as an
overlapping subset. Evidence is under `output/younganimal-fix-36105/`, including
`browser-affected.log` and `parsed-metadata.json`. `ruff check src tests` and
scoped `git diff --check` pass. Full repository, unrelated entry/Discovery
Integration and Research/Probe suites were not selected because this is a
Younganimal-only viewer/capture change with no shared runtime, data model,
entry/discovery or research implementation change. The actual affected
episode was live-verified above; no normal Batch/Catalog completion is claimed.

### No lead wrapper, CI present, odd body: Item/Source 36053

Normal Batch `ec4ea73797bf4647875cc3d590fb63ea` stopped before capture on
`a56d3710a458c` / work `b3a7e90ee680a` (うそつきパラドクス / 時間外手当①-1)
with `leading PR placeholder changed`. The viewer has no lead wrapper but
does have CI; the existing no-lead profiles required CI to be absent. This
is a structural mismatch, not a loading delay. Original metrics show zero
HTTP 403/429/5xx, challenges, CAPTCHA or retries.

Bounded shared-CDP metadata evidence is in
`output/younganimal-fix-36053/metadata-probe.json` and `metadata-ci-probe.json`.
Both checked all ten public seek states and restored their starting seeks
(19 and 9 respectively), blocking 32 and 30 mutating requests. No pixels were
read by these metadata probes. Exact roles are body 0-14, CI 15, PR 16-17,
Good 18, Last 19; N=20, min=1/max=19/step=2.

| Seek | Centered wrappers | Phase/state |
|---|---|---|
| 19 | 0, 1 | first-only / first body pair |
| 17..7 by -2 | 2/3..12/13 | no phase flags / body pairs |
| 5 | 14, 15 | CI+PR / final body and CI |
| 3 | 16, 17 | PR-only / PR pair, no capture |
| 1 | 18, 19 | Last+PR / Good and unique visible/centered Last |

The explicit `no_lead_ci_odd_body` profile derives odd B=N-5>=5. It requires
positive horizontal/spread/RTL and PR/CI/Good capabilities, absent top-empty,
vertical and single flags, exact canvas-free CI/PR/PR/Good/Last roles,
contiguous known body classes, min=1/max=N-1/step=2, all phases and every
selected center. Initialization and rewind require both body pages 0/1;
END still requires every frozen body slot to have been captured. Python,
native selection/postproof and CI mutation geometry use this same map.
Incoming draws retain the existing replay and equal-size translation proof;
selection/postproof require final geometry. The separate even-body profile is
described above; B<5 no-lead/CI layouts remain unsupported. There is no episode-ID/count allowlist, setting,
CLI, timeout, Core or access-resource change.

The first isolated run captured ten native pages then stopped on two identical
class assignments in the offscreen CI widget. Its diagnostic proves unchanged
selected nodes, write counts, geometry and replay/pixels. The second metadata
probe confirms the existing exact `.-cv-ci.-cv-page-content > .-cv-ci-content`
hierarchy and base/scroll-bottom states. Only after strict new-profile proof
does the existing CI class-transition/geometry classifier apply. Unknown
classes, body mutations, invalid profiles and overlapping CI scroll transitions
remain capture mutations; there is no global epoch bypass. A subsequent audit
attempt stopped because its all-native assertion rejected the valid whole-spread
rendered fallback after rewind; this is not a production failure or passing run.

Final isolated direct production Runner evidence:
`output/younganimal-fix-36053/verified-final/live-report.json` and
`live-manifest.json`. With max_pages=15 it captured slots 0-14 in order,
reached END at seek 1 and packaged fifteen native 960x1344 WebPs with zero PNG
fallbacks. Every decoded output matches an independent draw-time source RGBA
SHA-256; this proves source canvas pixels, not original response bytes. ZIP CRC,
decode, manifest order, dimensions and encoded hashes pass. Archive SHA-256:
`debd8a0f65957d10461e0dab9cf1e4d4eead57fe3e99fa363af96cb4326f2e50`.
One main-document request, 31 blocked mutating requests and no adapter ticket
action were observed. Only the owned Page closed. The normal Catalog and
library were not modified; the remaining normal Batch has not been rerun.

Synthetic tests cover B=15/B=5 native capture, B=15 rendered fallback,
rewind from END, exact source RGBA/ordered ZIP through END at max_pages,
capability/role/range/phase/center/Last rejection, native profile drift,
draw-to-selection translation versus resizing, post-encoding canvas/seek
changes, CI same-class/scroll transitions, overlap/unknown/body mutation
rejection and premature END. B=5 is a structural boundary fixture, not another
live-observed episode. Final validation: **556 passed** across the five
Younganimal Unit files (1.16 seconds, 199 existing warnings), and **312 unique
Adapter browser Integration cases passed** across two partitions. The broad
browser attempt passed the first 112 cases, then a full-size rendered-PNG
pixel-audit case hit its short processing bound; that unchanged case passed
alone in 21.23 seconds. This pixel-audit Runner test now uses a test-only
10-second operation budget plus the existing grace for rendered fallback,
without added sleeps or a production timeout change. The failed case and all
remaining cases then passed as a 200-case partition in 459.26 seconds (five
existing warnings). The selected node IDs are in
`output/younganimal-fix-36053/browser-remaining-nodes.txt`; logs are
`browser-all.log`, `browser-remaining.log` and the isolated recheck output.
There were zero skipped tests. `ruff check src tests` and scoped
`git diff --check` pass. Full repository, unrelated Discovery Integration and
Research/Probe suites were not selected: this changes only Younganimal's
viewer/capture contract and its regression tests, with no shared runtime,
data-model, discovery or research implementation change. The final live
verification above covers the affected episode; normal Batch/Catalog
completion is not claimed.

### Initial empty lead, no CI, odd body: Item/Source 35865

Normal Batch `128c228275a8467095e2902474c2711c` completed the preceding
Item 35815 through END, then stopped before capture on `b4dd7f6fe26b2` /
work `932cedf273921` (ナナとカオル Last Year / 第6話 いい子じゃない証明②).
The new error was `PR/Good/Last tail roles changed`. Its saved diagnostic DOM
has exact empty lead 0, eleven bodies 1-11, PR 12-13, Good 14 and Last 15;
N=16/max=15 and no comic-info capability. The previous top-empty/no-CI
candidate required max=N and even B, so this odd-body layout fell through
to a CI-bearing profile. Increasing the timeout cannot repair the mismatch.
Batch metrics record zero HTTP 403/429/5xx, challenges, CAPTCHA or retries.

Bounded shared-CDP metadata evidence:
`output/younganimal-fix-35865/metadata-probe.json`. It reproduced the original
parser rejection at all eight public seek states, blocked 29 mutating requests
and restored the starting seek 15. It read structural metadata without pixels.

| Seek | Centered wrappers | Phase/state |
|---|---|---|
| 15 | 0, 1 | first-only / empty lead plus first body |
| 13..5 by -2 | 2/3..10/11 | no phase flags / body pairs |
| 3 | 12, 13 | PR-only / PR pair, no capture |
| 1 | 14, 15 | Last+PR / unique visible and centered Last |

The explicit `top_empty_no_ci_odd_body` profile derives odd B=N-5>=5,
min=1/max=N-1/step=2, with positive top-empty/horizontal/spread/RTL and PR/Good
capabilities, no comic-info/vertical/single flags, exact canvas-free empty
lead and PR/PR/Good/Last tail, and contiguous known body classes. All phases
and selected centers must match. The lead is not a blank-only spread: first
body 1 must be ready at max, including after rewind. Both Python parsing and
native JS proof derive the shared no-CI PR/Last phase map from wrapper parity:
even N uses max=N-1, no PR flag at 5, PR at 3 and Last+PR at 1; odd N retains
max=N, PR at 5/3 and Last-only at 1. The four explicit profiles retain their
different lead/body boundaries and minimum body counts. Wrapper parity alone
does not authorize a layout: exact roles, capabilities, range, phase and geometry
are all mandatory. There is no episode-ID/count allowlist, timeout increase,
Core/resource/CLI change or CI mutation exception. Frozen mapping, complete
body coverage before END, native source/replay/node/write/epoch/post-encode
proof and atomic rendered PNG fallback remain. Other roles/tails and shorter
unsupported layouts still fail closed.

Isolated direct production Runner evidence is
`output/younganimal-fix-35865/verified/live-report.json` and `live-manifest.json`.
At max_pages=11 it captured all body slots 1-11 in order, reached END at seek 1,
and packaged eleven native 960x1364 WebPs with zero PNG fallbacks. Independent
draw-time source RGBA SHA-256 equals every decoded output. This proves source
canvas pixels, not original response bytes. ZIP CRC/decode/order/dimensions and
manifest encoded hashes pass; archive SHA-256 is
`d349fc01eb869711a79dee1b7bcd679b1cade49e7de9ac60dea78a0a1e0b3a9d`.
There was one target main-document request, 30 blocked mutating requests and
no adapter ticket action. Only the owned Page closed. The normal Catalog and
library were not modified; this is isolated Runner/packaging, not a rerun of
the remaining normal Batch or a Catalog completion.

Existing synthetic fixtures cover the new B=11 and boundary B=5 profile,
native and rendered paths through END/ZIP at max_pages, rewind from initial
END, exact source RGBA, bad ranges/roles/canvases/capabilities/phases/centers/
Last markers, draw-to-selection geometry and post-encoding canvas/seek changes.
B=5 is synthetic structural coverage, not another live-observed episode.
Final affected validation: **526 passed** across the five Younganimal Unit
files (1.39 seconds, 200 existing warnings), and **120 passed**, 163 deselected
in the Adapter browser Integration selection (292.67 seconds, six existing
warnings). There were zero failed/skipped tests. Browser selection was
`no_ci or no_lead or lossless_native_spreads_after_pixel_proof or
tail_profile_post_encoding or pure_translation`, covering all four no-CI
variants and the existing native spread/geometry/post-encoding families.
Both selections used separate workspace `--basetemp` directories.
`ruff check src tests` and scoped `git diff --check` pass. Full suite,
unrelated Integration and Research/Probe suites were not selected because
the change is confined to this site's parser/native layout contract and does
not change shared runtime/data models or research implementation. The remaining
55-candidate normal Batch was not rerun; its predecessor Item 35815 is already
recorded completed through END in the user-triggered normal Batch metrics.

### No lead wrapper and no CI, even body: Item/Source 35815

Normal Batch `99e8ff1f10364dd0a07a4b15c97d6236` stopped before capture on
`3a61cfb8d02ff` / work `932cedf273921` (ナナとカオル Last Year / 最終話①).
Its error was `leading PR placeholder changed`: the no-lead/no-CI detector
supported only odd B and max=N. The actual N=16/max=15 layout has even B=12
and fell through to a profile requiring a lead placeholder. This is a structural
mismatch, not loading delay. Metrics record zero HTTP 403/429/5xx, challenges,
CAPTCHA or retries.

Bounded shared-CDP observations are saved in
`output/younganimal-fix-35815/metadata-probe.json`: no lead or CI, contiguous
body 0-11, canvas-free PR 12-13, Good 14 and Last 15. All eight public seek
states were checked and the starting seek 15 restored. Thirty-five mutating
requests were blocked. Snapshots were parsed offline with the corrected
`expected_url` argument; the initial diagnostic console's missing-argument
messages are a probe-call error, not an additional production failure.

| Seek | Centered wrappers | Phase/state |
|---|---|---|
| 15 | 0, 1 | first-only / first body pair |
| 13..5 by -2 | 2/3..10/11 | no phase flags / body pairs |
| 3 | 12, 13 | PR-only / PR pair, no capture |
| 1 | 14, 15 | Last+PR / unique visible and centered Last |

The explicit `no_lead_no_ci_even_body` variant derives even B=N-4>=6,
min=1/max=N-1/step=2. It requires positive horizontal/spread/RTL and PR/Good
capabilities, absent top-empty/comic-info/vertical/single flags, exact
PR/PR/Good/Last roles without canvases, contiguous known body classes, exact
phase flags and every selected center. Initialization and rewind require both
first body pages 0/1. The odd no-lead and top-empty/no-CI variants retain their
different range, PR and Last contracts. Python parsing and native JS proof
agree. Draw-time positioning may settle later under the existing replay and
equal-size translation proof; selection/post-encoding still require final
geometry. Frozen mapping, all-body coverage before END, native source/replay,
node/write/epoch, atomic PNG fallback, max_pages and bounded waits are retained.
There is no CI mutation exception, new setting, CLI, resource or Core change.
Shorter no-CI no-lead bodies and other tails remain unsupported. The distinct
CI-bearing odd-body family is documented above. B=6 artificial coverage is a
structural boundary, not live evidence.

Isolated direct production Runner evidence:
`output/younganimal-fix-35815/verified/live-report.json` and `live-manifest.json`.
With max_pages=12 it captured every body slot 0-11 in order, reached END at
seek 1, and produced twelve native 960x1364 WebPs with zero PNG fallbacks.
An independent draw observer's source RGBA SHA-256 equals each decoded output;
this proves draw-time source pixels, not original response bytes. ZIP CRC,
decode, order, dimensions and manifest encoded hashes pass. Archive SHA-256:
`3320f896f130e54227989847f9bcba949aadb976174e244fd065b88b4e3a29aa`.
One target main-document request, thirty-five blocked mutating requests and
no adapter ticket action were observed. The normal Catalog and library were
not modified, and only the owned Page was closed. This verifies isolated
Runner/packaging; the original 55-candidate Batch has not been rerun.

Tests extend existing no-CI fixtures for B=12/B=6 native capture, B=12 rendered
fallback, resumed seek rewind, source RGBA/END/ZIP at max_pages, capability,
role, canvas, phase, range, Last and center rejection, geometry changes and
post-encoding seek/canvas changes that save no artifact. Validation results
are **491 passed** across the five Younganimal Unit files and **98 passed**
(163 deselected) in the affected Adapter browser Integration selection, zero
failed/skipped. Browser selection: `no_ci or no_lead or
lossless_native_spreads_after_pixel_proof or tail_profile_post_encoding or
pure_translation`; duration 246.10 seconds with six existing warnings. Unit
selection used an isolated workspace `--basetemp` and finished in 1.20 seconds
with 200 existing warnings. An earlier Unit attempt stopped after 421 passes
on denied access to the default external pytest temp directory; the full
selection passed after relocating temporary output into the workspace.
The final capture Unit rerun passed all 335 cases after the readability-only
PR-center predicate adjustment. `ruff check src tests` and scoped
`git diff --check` pass. Full suite, unrelated Integration and Research/Probe
suites were not selected for this site-local change, which touches no shared
runtime/data model or research implementation. No normal Batch/Catalog
completion is claimed.

### No lead wrapper and no CI: Item/Source 35814

Normal Batch `0be4eb4073ce404ab5593b27b2486c70` failed before capture on
`07e91638d2a1b` / work `932cedf273921` (ナナとカオル Last Year / 最終話②).
Its N=17/max=17 structure was mistaken for the standard odd-body candidate;
the missing comic-info capability caused the reported readiness timeout.
The saved DOM and bounded shared-CDP probe instead prove no lead wrapper,
no CI wrapper, thirteen contiguous body slots 0-12, PR 13-14, Good 15, Last 16.
This is a structural mismatch, so a longer wait cannot resolve it.

`no_lead_no_ci` requires positive horizontal/spread/RTL and PR/Good flags,
absent top-empty/comic-info/vertical/single flags, exact canvas-free
PR/PR/Good/Last roles, contiguous known body classes, derived odd B=N-4>=5,
and range min=1/max=N/step=2. No episode IDs or wrapper totals are allowlisted.
Every phase and centered wrapper must match:

| Seek | Centered wrappers in the live B=13 sample | Phase/state |
|---|---|---|
| 17 | 0, 1 | first-only / two body pages |
| 15..7 by -2 | 2/3..10/11 | no phase flags / body pairs |
| 5 | 12, 13 | PR-only / final body plus first PR |
| 3 | 14, 15 | PR-only / PR plus Good, no body capture |
| 1 | 16 | Last-only / unique visible and centered Last |

Initialization and public rewind require both first body pages ready, followed
by the existing UI-settle/quiet proof. Physical slot identity starts at zero;
saved artifact sequence remains one-based. Python parsing and native layout
proof use the same body/tail map, range, phases and final centers. Native
draw-time observation alone permits pending CSS translation: the exact roles,
capabilities, seek and expected body slots must already match, while selection
and post-encoding proof still require every final wrapper center. The existing
source/target replay RGBA, retained node/write/epoch and equal-size wrapper/target
translation checks bind the incoming draw to the selected body. There is no CI
mutation exception for this profile. Frozen mapping, all-body coverage before
END, source replay/node/write/epoch proof, atomic rendered PNG fallback,
max_pages, timeouts and access rules remain unchanged. The even-body no-lead
variant is described above; other tails and shorter layouts remain unsupported.

Evidence: `output/younganimal-fix-35814/metadata-probe.json` checks all nine
public seek states without pixel reads and restores the starting seek. The
initial layout-only fix still produced two native WebPs and eleven rendered
PNGs with `native_candidate_missing_or_stale`. The bounded read-only draw probe
`output/younganimal-native-35814/baseline-draw-probe.json` establishes why:
at seek 15 the incoming slots 2/3 draw while centers remain 0/1; at seek 13
slots 4/5 draw while centers remain 2/3. Centers settle correctly afterwards,
but the old unconditional draw-time center check discarded the candidates.
An artificial fixture with this order failed before the correction and now
passes source-native capture. Extending waits would not recover a missed draw.

Current direct production Runner verification on the existing grant is in
`output/younganimal-native-35814/verified/live-report.json` and
`live-manifest.json`: max_pages=13, all slots 0-12 captured in order through END
at seek 1, **13 native 960x1364 WebPs and zero rendered PNG fallbacks**.
A separate draw observer's source RGBA SHA-256 matches the decoded output for
every page; ZIP CRC, decode, manifest order, encoded hashes and dimensions pass.
The check proves draw-time source canvas pixels, not original response bytes.
One target main-document request, no checkout POST and no adapter ticket action
were observed. Normal Catalog and library were not modified; only the owned
Page was closed. A convenient copy is `output/younganimal-native-35814/35814-native.zip`,
SHA-256 `e3418a294152fa8ab77f28b8987b8669092dac12116674414aad6c0cea956817`.
This verifies Runner/capture/packaging, not a new Catalog completion or ticket
consumption. The first additional audit attempt stopped before saving pages
because its independent filter incorrectly excluded fractional destination sizes;
it is not a passing run. The corrected audit follows the existing subpixel
destination rule without changing production draw bounds. Natural site traffic
and site-side reading effects are not excluded.

Synthetic coverage extends the existing no-CI cases for all phases and missing
capabilities, changed roles/ranges/centers/Last markers. Browser coverage includes
B=5/B=13 native source RGBA and B=13 rendered fallback through END/ZIP, resumed
seek rewind to the first pair, and direct native collector rejection of drift.
No-CI fixtures now draw before repositioning, matching the live evidence. Both
no-CI variants additionally cover equal-size translation versus resizing/relative
drift, and post-encoding canvas replacement/seek changes that save no artifact.
The new structure adds no setting or CLI option. Existing completed mixed-format
archives are not rewritten by the code change; the verified replacement ZIP is
available at the isolated path above. The final capture Unit file passed 295
cases; affected browser Integration passed 76 cases (163 deselected) in 165.54
seconds, including both no-CI variants, native Runner spread families, geometry,
direct collector rejection and post-encoding failures. There were zero failed
or skipped tests; the browser run reported five existing pytest-asyncio
deprecation warnings. The earlier focused/geometry/postproof runs overlap these
final selections and are not additional unique cases. `ruff check src tests`
and scoped `git diff --check` passed. Full-suite and unrelated Research/Discovery
runs were not needed for this site-local native observer change. This verification
does not run a normal multi-candidate Batch or modify Catalog completion; it
deliberately uses isolated Runner/packaging output.

### Odd body plus three trailing PRs: Item/Source 35766

Normal Batch `7c508b7bf8ca4334bd6914847d1d9756` failed before capture on
`f6064d438ba06` (ナナとカオル / 第2話 交渉①) with
`PR/Good/Last tail roles changed`. The saved layout has 18 wrappers, no extra
initial blank, eleven bodies and three trailing PRs. The previous three-PR
detector required an odd wrapper count and max=N, so it missed this max=N-1
shape and fell through to the old two-PR tail check. Increasing the wait
cannot resolve that structural mismatch.

Bounded shared-CDP metadata report:
`output/younganimal-layout-35766-probe-20261020/report.json`. It reproduced the
old rejection through six seconds, checked every public seek and rewound to
17, blocked 32 mutating requests and attempted zero checkouts. Exact roles:
top PR 0, body 1-11, CI 12, PR 13-15, Good 16, Last 17.

| Seek | Centered wrappers | Phase | State |
|---|---|---|---|
| 17 | 0, 1 | first + top-PR | first body |
| 15..7 by -2 | 2/3..10/11 | none | body pairs |
| 5 | 12, 13 | CI + PR | CI + first PR |
| 3 | 14, 15 | PR | other PR pair |
| 1 | 16, 17 | Last + PR | Good + unique visible/centered Last |

`standard_three_pr_odd_body` is an explicit three-PR profile with no top-empty,
vertical or single flags, positive horizontal/spread/RTL and PR/CI/Good
capabilities, exact canvas-free lead/tail roles, and a contiguous known body
region. Derived B=N-7 is odd and at least three; min=1/max=N-1/step=2. Tail
recognition is independent of the subsequent validated seek/parity relation.
The CI phase is at P+2=5 and END has Last+PR flags and Good/Last centers,
distinct from the even-body three-PR profile's CI phase P+4=7 and Last-only
END. Python parsing, native JS layout proof and CI mutation geometry all use
this distinction. The odd-body single-PR profile is described above. Arbitrary PR counts, missing body/role
proof, wrong flags/ranges/centers, canvas changes and premature END still fail
closed. Existing top-empty and prior parity profiles retain their contracts;
no Core, resource, fallback, retry or production timeout policy was changed.

Unit tests cover all nine observed phases and capability/blank/range/body/
tail/canvas/CI/Last/center mutations. Browser fixtures extend the existing PR
tail Runner tests with B=11 and boundary B=3, verify native source RGBA through
END/ZIP and disjoint CI-widget mutation behavior, and reject direct native
profile drift, premature END and post-encoding canvas/seek changes. Synthetic
B=3 is structural coverage, not a separately live-observed episode.

Isolated normal Batch evidence: `output/ya35766-live-20261020/report.json`.
Only pending free Source 35766 was cloned to a dedicated Catalog; direct entry
blocked mutating requests and used no ticket. It captured all eleven slots
1-11 as native 960x1364 WebP, independently equal to draw-time source RGBA,
reached END with max_pages=11, created a CRC/decode/order-checked eleven-entry
ZIP and completed only the isolated Item. Thirty mutating requests were
blocked and zero checkout attempts occurred. Normal Catalog/archives and
settings were not modified. Only the owned browser Page was closed.

Final complete affected selection: **475 passed**, zero failed/skipped/
deselected, five existing pytest-asyncio deprecation warnings, in 379.74
seconds. Files: `tests/unit/test_younganimal_capture.py` (263 cases) and
`tests/integration/test_younganimal_adapter_browser.py` (212 cases), using
`-q -p no:cacheprovider --disable-warnings --tb=short --maxfail=1` and an
isolated short temporary directory. This includes every prior layout, the
previous top-empty/three-PR fix and the new odd-body three-PR tests. The new
focused browser selection separately passed 11 cases in 14.17 seconds. Ruff
`src tests` and whitespace checks passed. Full repository/Research test suites
were not selected because the production change is site-local, with no shared
runtime, data-model or research changes. Live verification above covers the
actual failing episode; no ticket-consuming scenario was needed or attempted.

### Initial blank plus three trailing PRs: Item/Source 35765

Normal Batch `c6b82ccc69f7498583eecd3ca5ae7eb7` failed before capture on
`a4457c04d74fc` (ナナとカオル / 第2話 交渉②) with
`PR/Good/Last tail roles changed`. The saved 17-wrapper layout combines the
known initial blank and three-PR structures, which were previously supported
separately. It has top PR 0, exact blank 1, body 2-10, CI 11, PR 12-14, Good 15
and Last 16. Waiting cannot change this valid role sequence into the old
two-PR top-empty sequence.

The bounded shared-CDP metadata probe
`output/younganimal-layout-35765-probe-20261020/report.json` reproduced the old
rejection and checked every seek 17..1 by -2 before rewinding to 17. It blocked
37 mutating requests and attempted zero checkouts. Exact observations:

| Seek | Centered wrappers | Phase | State |
|---|---|---|---|
| 17 | 0, 1 | first + top-PR | initial blank |
| 15..9 by -2 | 2/3..8/9 | none | body pairs |
| 7 | 10, 11 | CI + PR | last body + CI |
| 5 | 12, 13 | PR | PR pair |
| 3 | 14, 15 | PR | PR + Good |
| 1 | 16 | Last only | unique visible/centered Last |

`top_empty_three_pr` requires the positive top-empty flag, exact top-PR lead
and separate canvas-free blank, exactly three PRs, and contiguous derived body
slots starting at 2. B=N-8 must be odd and at least three with max=N, or even
and at least four with max=N-1; min=1/step=2, horizontal/spread/RTL and
PR/CI/Good capabilities, and no vertical or
single mode. Selected centers and phase flags must match at every seek.
Initialization/rewind recognizes only this positively proven blank and uses
one public seek step to the first body pair. Python parsing, native JS layout
proof and CI mutation geometry share the role map. The even-body map uses
body pairs through seek 7, CI/PR at 5, PR/PR at 3 and Good/Last with Last+PR
at 1, as verified on Item 52178 / Source 52485 above. Arbitrary PR counts,
changed roles/ranges, wrong Last and premature END remain
fail-closed. Every body slot is still required before END; source/replay,
node/write/generation, final geometry, post-encoding proof and size guards stay
unchanged. Existing profiles retain their contracts. No Core, access-resource,
PNG policy, retry or production timeout changes were made.

Synthetic Unit tests cover all nine observed seek states and invalid blank,
canvas, capability, phase, center, tail, range and Last mutations. Extended
browser fixtures exercise B=9 and structural boundary B=3 through native
RGBA-equal capture/END/ZIP, including incoming draws before final translation
and permitted disjoint CI-widget mutations at seek 7. Browser rejection cases
cover profile drift, premature END and canvas/seek changes after encoding.
These alternate body totals are structural regression coverage, not additional
claims of live-verified episode shapes.

An isolated normal Batch copied only pending free Source 35765 to a dedicated
Catalog and used `direct`, with all mutating requests blocked. Evidence:
`output/ya35765-live-20261020-2/report.json`. It completed all nine body slots
2-10 as native 960x1364 WebP, independently equal to draw-time source RGBA,
reached END at max_pages=9, packaged a nine-entry CRC/decode-checked ZIP and
marked only the isolated Item completed. Thirty-three mutating requests were
blocked; zero checkouts, HTTP 403/429/5xx, challenge/CAPTCHA and retries occurred.
The normal Catalog, its pending Item 35765, settings and existing archives were
not changed. An earlier isolated attempt failed before site access because
shared CDP was closed; the shared launcher/profile was verified and restarted
before the successful run. Only the owned Page was closed after verification.

Affected verification covered 445 distinct cases: 242 capture Unit and 203
real-browser Integration cases, zero skipped. The first complete affected run
had 444 passes and one PNG positive-path timeout under the test's four-second
Core call budget (369.56 seconds total). The committed-module control passed;
an instrumented current-module rerun also passed with capture calls around
1.1-2.1 seconds, confirming timing sensitivity rather than a role rejection.
Only that PNG positive test's `adapter_timeout_grace_ms` was raised from 2,000
to 6,000 (eight-second total call budget); it passed in 19.87 seconds. Production
timeouts were not changed. All six extended top-empty Runner/END/ZIP cases
also passed after adding initial-seek-at-END rewind coverage (13.79 seconds).
The other affected cases passed in the complete selection; no full repository
suite is claimed. Full suite/Research were not selected because this change
is site-local and touches no shared runtime or research code. Ruff `src tests`
and whitespace checks passed.

### Three trailing PRs: Item/Source 35579

Normal Batch run `f067d1301504474a9f87c5aa63d1b0cf` failed on episode
`be702296e543c` (work `b10a2a258e602`, ナナとカオル / 第100話 失われた誇り①-1)
before Capture in 22.836 seconds with `PR/Good/Last tail roles changed`.
HTTP 403/429/5xx, challenges/CAPTCHA, and retries were all zero. Saved HTML:
`output/batch/younganimal/item-35579-source-35579-20261019T202845772787+0900-f6b94f78787842cc992092aa87133770/diagnostics/`.
Its fully formed seventeen-wrapper Viewer has **three** trailing PR wrappers.
The old parser supported one-PR and two-PR sequences, so waiting could not fix
the rejection. The extra PR also moves the final body/CI seek from 5 to 7.

The bounded metadata-only shared-CDP probe
`output/younganimal-layout-35579-probe-20261019/report.json` reproduced the old
rejection through six seconds, verified every public seek 17..1 by -2 and rewound
to 17. It blocked 37 mutating requests with zero checkout attempts. Exact roles:
top PR 0, body 1-10, CI 11, PR 12-14, Good 15, Last 16.

| Seek | Centered wrappers | Phase flags | Role |
|---|---|---|---|
| 17 | 0, 1 | first + top-PR | top PR + first body |
| 15..9 by -2 | 2/3..8/9 | none | body pairs |
| 7 | 10, 11 | CI + PR | final body + CI |
| 5 | 12, 13 | PR | first two PRs |
| 3 | 14, 15 | PR | third PR + Good |
| 1 | 16 | Last only | unique visible/centered Last marker |

`standard_three_pr` now recognizes this family with exactly P=3 PRs, derived
even B=N-P-4>=4, exact top-PR lead, contiguous known body classes and exact
CI/PR/PR/PR/Good/Last tail without canvases. The positive horizontal/spread/RTL
and PR/CI/Good capabilities are mandatory; top-empty/vertical/single are forbidden.
Seek is min=1/max=N/step=2. The shared PR-tail helpers explicitly support P=1
and P=3, preserving the existing `standard_single_pr` variant, and derive CI,
every PR, Good, Last and final-body seek P+4 from P. An arbitrary PR count is
not accepted. The two-PR and other profile guards are retained. Every selected
center and phase must match, the Last marker must be unique/visible/centered,
and all frozen contiguous body slots are still required before END.

Python parsing, native JS proof and CI mutation geometry share this role map.
Existing draw-time immutable source, full-frame fractional draw replay, paint,
node identity, dimensions, generation/write, byte bounds, pure same-size
translation and full RGBA checks remain. Source draw observation may precede
settled centers under that existing proof; selection/postproof require the exact
final geometry. CI widget mutation exceptions retain the disjoint/contained
active-body geometry and capture-epoch proof. No retry, timeout increase, generic
blank skip, PNG fallback change or access-resource change was introduced.

Isolated standard CLI Batch evidence is `output/ya35579-live/report.json` and
`postflight.json`. Read-only SQL copied exactly this source into a private Catalog
with an empty Watchlist, preserving its grant through 2026-10-22T07:29:57+09:00.
Planner selected direct=1/quota=0. Standard Executor/Runner/packager/metrics used
shared CDP, an owned Page, max_pages=10, a mutating-request blocker and independent
draw-time source audit. All ten ordered physical body slots were native 960x1364
WebP, every RGBA byte equal to source, and six captures reached END and produced
a CRC-valid ten-member WebP ZIP with isolated Item completed. This proves decoded
source equality, not transport-byte identity. Artifact hash and size matched:
5,605,663 bytes, `ec86bcd185ddf8e63ca666450a843e4e6e9132bb1096b1f56aeb80d4dac6c0de`.
SQLite integrity_check returned ok. Metrics run `f5d25350cc91413ca2d025f1c3993b6b`
completed in 26.953 seconds with 255 requests and zero failed candidates, HTTP
403/429/5xx, challenges/CAPTCHA, and retries. Thirty-six mutating requests were
blocked and zero checkout attempts occurred. Only the owned Page closed. The
normal Catalog's Item 35579 remains pending with its same grant, and normal
archives were not modified.

Synthetic fixtures now parameterize explicit PR counts while retaining all
prior default shapes. Coverage includes every live P=3 phase, P=1/P=3 role,
capability, range, CI-phase and interstitial-phase rejection, bad Last markers,
direct native rejection and premature END, post-encoding replacement, unsupported
P=5 rejection, B=10/B=4 source RGBA through Runner/END/ZIP and permitted disjoint
CI-widget changes at seek 7. The first focused run had 67 passes and one fixture
failure because its hard-coded invalid max=13 was valid for the new P=3 sample;
the mutation now changes max relative to the fixture's actual range. Production
range proof was not changed for that correction.

The final complete affected selection passed **412 cases**, zero failed/skipped/
deselected, five existing pytest-asyncio deprecation warnings, in 376.09 seconds:
`tests/unit/test_younganimal_capture.py` and
`tests/integration/test_younganimal_adapter_browser.py`. Command:
`.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp output/ya35579-f
tests/unit/test_younganimal_capture.py tests/integration/test_younganimal_adapter_browser.py --tb=short`.
Log: `output/ya35579-tests.txt`. This includes every previously supported capture
profile, earlier short/odd-body changes and ticket/route diagnostics. Ruff
(`src tests`) and changed-file diff whitespace checks passed. Full repository,
unrelated Discovery and standalone Research-helper suites were not rerun for
this site-local change; complete affected synthetic Unit/browser and bounded
live metadata/standard Batch verification cover the contract. Core/Catalog/
access/pacing have no new changes, so `note/00_core.md` needs no synchronization.
Unobserved PR counts remain unsupported and unproven sources retain the existing
PNG fallback; the observed verification above produced ten native WebP pages.

### One-body bonus Viewer: Item/Source 35233

Normal Batch run `467bd2ca7d34430d812534a2acacd157` failed on free episode
`ccae6b96885d7` (work `e594f5430dabe`, 俺は何度でもお前を追放する / おまけ)
before Capture in 22.380 seconds, with `physical page wrappers are incomplete`.
HTTP 403/429/5xx, challenges/CAPTCHA, and retries were zero. Saved HTML:
`output/batch/younganimal/item-35233-source-35233-20261019T180118309347+0900-2635f64bca5f4f1296372ad1ee7d534f/diagnostics/`.
The fully formed Viewer has only one body page and seven wrappers, below the
previous eight-wrapper minimum. Its seek max is seven, like the two-body bonus,
but the tail positions and terminal flags differ. A count-only minimum decrease
would not establish correct body and END semantics.

The metadata-only shared-CDP probe
`output/younganimal-layout-35233-probe-20261019/report.json` reproduced the old
rejection through six seconds, observed every public seek 7/5/3/1 and rewound
to 7. Thirty-two mutating requests were blocked with zero checkout attempts.
Exact roles are top PR 0, body 1, CI 2, PR 3-4, Good 5, Last 6:

| Seek | Centered wrappers | Phase flags | Role |
|---|---|---|---|
| 7 | 0, 1 | first + top-PR | top PR + only body |
| 5 | 2, 3 | CI + PR | CI + first PR |
| 3 | 4, 5 | PR | second PR + Good |
| 1 | 6 | Last only | unique visible/centered Last marker |

`standard_one_body` now recognizes this exact one-body map, distinct from
`standard_two_body`. Both require positive horizontal/spread/RTL and PR/CI/Good
capabilities, absent top-empty/vertical/single modes, exact lead/tail classes,
known contiguous body states, zero non-body canvases, range min=1/max=7/step=2,
and every selected center and phase. The shared short-layout JS helper derives
CI and all tail roles from the one/two body count, and filters the nonexistent
second centered wrapper at one-body END. Python uses the same map, including
CI/PR and PR/Good interstitial states; after the sole body is captured, Runner
seeks to minimum and requires the unique visible/centered Last plus full frozen
body coverage. Fewer than seven wrappers and unknown short shapes fail closed.
No episode-ID exception, generic blank skip, retry, timeout increase, or access
change was introduced. Existing source/full-frame draw, paint, immutable source,
node identity, dimensions, generation/write, same-size translation, full RGBA
replay and post-encoding proof remain. Selection/postproof still require final
centers even where source draws precede final CSS translation.

The isolated standard CLI Batch evidence is `output/ya35233-live/report.json`
and `postflight.json`. Read-only SQL copied exactly this free source to a private
Catalog with an empty Watchlist; Planner selected direct=1/quota=0. Standard
Executor/Runner/packager/metrics used shared CDP and an owned Page, max_pages=1,
mutating-request blocker and independent draw-time source audit. The single
output was native 960x1376 WebP, every RGBA byte equal to source, and the run
reached END, produced a CRC-valid one-member WebP ZIP and marked the isolated
Item completed. This proves decoded source equality, not transport-byte identity.
Artifact SHA-256 and size matched: 916,815 bytes,
`399b54f60ce6d055e152965db2054ae2233e2392ba39ba49fdcbe79ef0c52da7`.
SQLite integrity_check returned ok. Metrics run `6cc12fcca7e64bbc8f45b24aae33fb64`
completed in 9.393 seconds with 228 requests and zero failed candidates, HTTP
403/429/5xx, challenges/CAPTCHA, and retries. Thirty mutating requests were
blocked, zero checkout attempts occurred, and only the owned Page closed.
The normal Catalog still has pending Item 35233; normal archives and access
state were not modified.

Existing synthetic short-profile cases were parameterized for one/two bodies:
all phases/roles/ranges/centers, missing capabilities, tail canvases, incorrect
Last markers, direct native rejection, premature END before coverage, post-encode
replacement, source RGBA, permitted disjoint CI-widget changes, full Runner/ZIP
completion. The focused selection passed 59 cases, 317 deselected, zero failed/
skipped, five existing pytest-asyncio deprecation warnings in 13.75 seconds.
The final complete affected selection passed **376 cases**, zero failed/skipped/
deselected, five existing pytest-asyncio deprecation warnings, in 274.30 seconds:
`tests/unit/test_younganimal_capture.py` and
`tests/integration/test_younganimal_adapter_browser.py`. Command:
`.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp output/ya35233-f
tests/unit/test_younganimal_capture.py tests/integration/test_younganimal_adapter_browser.py --tb=short`.
Log: `output/ya35233-tests.txt`. The short basetemp avoids the previously observed
Windows diagnostic temporary-path limit. This selection includes the preceding
odd-body and two-body changes and existing ticket/route/capture behavior. Ruff
(`src tests`) and changed-file diff whitespace checks passed. Full repository,
unrelated Discovery and standalone Research-helper suites were not rerun for
this site-local change; synthetic Unit/browser plus bounded live metadata and
standard Batch verification cover the changed contract. Core/Catalog/access/
pacing have no new changes; `note/00_core.md` needs no synchronization. Unknown
short layouts still fail closed, and unproven sources retain the existing PNG
fallback; the verified run above produced native WebP.

### Two-body bonus Viewer: Item/Source 35228

Normal Batch run `287fd51f31e24502b80dfe34b85b0c41` failed on free episode
`9f869e61ae122` (work `e594f5430dabe`, 俺は何度でもお前を追放する / おまけ).
It failed before Capture in 22.112 seconds with `physical page wrappers are
incomplete`; HTTP 403/429/5xx, challenges/CAPTCHA, and retries were all zero.
The saved HTML is under
`output/batch/younganimal/item-35228-source-35228-20261019T173419871705+0900-ba1739668c7c44579189f4869935363e/diagnostics/`.
It has a fully formed eight-wrapper two-body layout and seek max 7. The generic
Python and native/CI layout guards required nine wrappers, so waiting longer
could not resolve the rejection.

The bounded metadata-only shared-CDP probe
`output/younganimal-layout-35228-probe-20261019/report.json` reproduced the rejection
through six seconds and checked all public seeks 7/5/3/1, then rewound to 7.
It blocked 32 mutating requests with zero checkout attempts. The exact roles
are top PR 0, body 1-2, CI 3, PR 4-5, Good 6, Last 7:

| Seek | Centered wrappers | Phase flags | Role |
|---|---|---|---|
| 7 | 0, 1 | first + top-PR | top PR + first body |
| 5 | 2, 3 | CI + PR | second body + CI |
| 3 | 4, 5 | PR | both PRs |
| 1 | 6, 7 | Last + PR | Good + unique visible/centered Last |

The minimum wrapper guard now admits eight only through explicit
`standard_two_body` proof: horizontal/spread/RTL and PR/CI/Good capabilities,
no top-empty/vertical/single modes, exact top-PR lead and five-tail roles,
exact two-body interval with known loading/rendered classes, zero non-body
canvases, range min=1/max=7/step=2, and every observed center/phase. Unknown
short layouts still fail closed; the separately verified seven-wrapper one-body
profile is documented above. Python parsing,
native layout proof and CI geometry agree on the new variant. Initialization
captures body 1; seek 5 captures body 2; END still requires both frozen body
slots and the unique visible/centered terminal marker. Existing source/draw,
node/paint/write/generation, immutable snapshot, full RGBA replay, same-size
translation, byte limits and post-encoding proof remain. Draw-time binding may
precede final CSS translation only under that existing proof; selection and
postproof require the exact final centers. No retry, extra navigation, deadline
increase, generic blank skip, or access-policy change was introduced.

The isolated standard CLI Batch evidence is `output/ya35228-live/report.json`
and `postflight.json`. Read-only SQL copied only this free source into a private
Catalog and empty Watchlist. Standard Planner/Executor/Runner/packager/metrics
ran through shared CDP with direct=1/quota=0, max_pages=2, an owned Page, mutating
request blocker and independent draw-time source audit. Both physical body
slots were native 960x1376 WebP, every RGBA byte equal to source; the run reached
END, created a CRC-valid two-member WebP ZIP and marked the isolated Item
completed. This is decoded source equality, not transport-byte preservation.
Artifact hash and size matched: 664,227 bytes,
`3473687fceaf27dc580ce4aac3099b994fd02be73e7232de0d5d3165223929c6`.
SQLite integrity_check returned ok. Metrics run `4733748f40cf4162881126e63e01c572`
completed in 10.858 seconds with 232 requests and zero failed candidates,
HTTP 403/429/5xx, challenges/CAPTCHA, and retries. Thirty-one mutating requests
were blocked, zero checkout attempts occurred, and only the owned Page closed.
The normal Catalog's Item 35228 remains pending; normal archives and access
state were not modified.

Synthetic tests cover all four phases, exact roles/capabilities/range/centers,
invalid Last markers, native collector rejection, premature END before coverage,
post-encoding replacement rejection, source RGBA for both captures, disjoint CI
widget changes, and Runner/ZIP completion. The initial fixture audit expected
rendered slot 3 even though it is CI in this profile; it was corrected to audit
the two actual body slots, without changing production. The focused final
selection passed 32 cases, 317 deselected, zero failed/skipped, five existing
pytest-asyncio deprecation warnings (8.60 seconds).

The final complete affected selection passed **349 cases**, zero failed/skipped/
deselected, five existing pytest-asyncio deprecation warnings, in 268.27 seconds:
`tests/unit/test_younganimal_capture.py` and
`tests/integration/test_younganimal_adapter_browser.py`. Command:
`.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp output/ya35228-f
tests/unit/test_younganimal_capture.py tests/integration/test_younganimal_adapter_browser.py --tb=short`.
Log: `output/ya35228-tests.txt`. The short basetemp avoids the Windows temporary
path-length problem documented in the previous snapshot. This full selection
includes the preceding no-top-PR odd-body fix and the existing ticket/route cases;
no test assertion was relaxed for path length. Ruff (`src tests`) and changed-file
diff whitespace checks passed. Full repository, unrelated Discovery, and standalone
Research-helper suites were not rerun for this site-local capture change; synthetic
Unit/browser and isolated live metadata/Batch verification cover the changed
contract. Core/Catalog/access/pacing have no changes in this fix, so
`note/00_core.md` needs no additional synchronization. Other unobserved short
profiles remain unsupported, and the existing unproven-source PNG fallback remains.

### No top PR with odd body: Item/Source 35225

Normal Batch metrics run `e05e23b6032f48abae61244b307bbdc4` failed on free episode
`fe0edd24d59ae` (work `7103c2c1e9f08`, 藍より青し / 第一話 縁ーえにしー).
It stopped before Capture in 22.214 seconds with the seek-range rejection and zero
HTTP 403/429/5xx, challenge/CAPTCHA, or retries. The saved HTML at
`output/batch/younganimal/item-35225-source-35225-20261019T171042252727+0900-29f20c42b35045e686e5123d984bb9b3/diagnostics/`
has 35 wrappers, seek max 35, positive top-empty capability, and exact empty/no-PR
slot 0. The former `top_empty_no_pr` branch required max=N-1; this odd-body
variant instead requires max=N. It is a structural mismatch, not slow loading.

The metadata-only shared-CDP probe
`output/younganimal-layout-35225-probe-20261019/report.json` confirmed the range
rejection through six seconds and observed every public seek from 35 through 1,
then rewound to 35. It blocked 32 mutating requests with zero checkout attempts.
The exact map is empty lead 0, body 1-29, CI 30, PR 31-32, Good 33, Last 34:

| Seek | Centered wrappers | Phase flags | Role |
|---|---|---|---|
| 35 | 0, 1 | first only | empty lead + first body |
| 33..7 by -2 | 2/3..28/29 | none | fourteen body pairs |
| 5 | 30, 31 | CI + PR | CI + first PR |
| 3 | 32, 33 | PR | second PR + Good |
| 1 | 34 | Last only | unique visible/centered Last marker |

`top_empty_no_pr_odd_body` now derives B=N-6, odd and at least three, with exact
empty lead and five-tail classes, contiguous known body states, and zero non-body
canvases. It requires top-empty, horizontal/spread/RTL, and PR/CI/Good capabilities;
vertical/single modes are forbidden. Range is min=1/max=N/step=2. All selected
centers and phase flags must match, including visible/centered unique Last, and
the frozen complete body interval is still required before END. The count 29,
wrapper count 35, and episode ID are not production exceptions. The even-body
no-top-PR profile retains max=N-1; standard odd-body behavior retains its top PR.
Python observation, native layout proof, and CI geometry use the same mapping.
Existing exact odd-body helpers now accept an explicit no-top-PR mode; default
calls preserve the former standard profile. CI scroll-widget exceptions still
require the existing disjoint/contained active-body geometry and epoch proof.

For this explicit no-top-PR odd family only, draw-time source binding may precede
final CSS translation. The draw-time route/seek/role, source/full-frame draw,
nodes, dimensions, generation/write/context and immutable source snapshot gates
remain. Selection/postproof require exact final centers and the existing same-size
pure translation plus full replay RGBA. The bounded draw trace
`output/younganimal-png-investigation-35225-20261019/report.json` observed incoming
2/3 draws at seek 33 while centers were still 0/1, then native capture of that
pair. No new retry, timeout increase, public-seek refresh, blank skip or weaker
source/pixel proof was introduced.

The first isolated auditing Batch in
`output/younganimal-no-top-pr-odd-batch-live-20261019/report.json` parsed the new
layout but stopped at its audit assertion because the first native candidate was
missing/stale and production returned the permitted rendered PNG. That attempt
is not successful native verification. The separate bounded draw trace saw early
draws with no proven native layout, followed by a later proven redraw of slot 1
and native 1/2/3 capture. Which initial layout condition was incomplete is UNKNOWN;
native availability at load is not guaranteed. Production still falls back for
an unproven source, rather than inferring provenance or reusing a stale snapshot.

The final independent normal CLI Batch evidence is
`output/younganimal-no-top-pr-odd-batch-live-20261019-attempt2/report.json` and
`postflight.json`. Read-only SQL copied exactly this free source into an isolated
Catalog with an empty Watchlist. Standard Planner selected direct=1/quota=0, and
Executor/Runner/packager/metrics used shared CDP and an owned Page. The auditing
Adapter compared all outputs to independent draw-time source copies. It completed
29 ordered native 960x1364 WebP pages (fifteen captures), every RGBA byte equal to
source, reached END, produced a 29-member CRC-valid WebP ZIP, and marked the
isolated Item completed. This is decoded source equality, not transport-byte
preservation. ZIP SHA-256 and size matched Artifact: 16,677,529 bytes,
`8682f22c93ffa07062a1b6a174c0575ac1b79e3ca39b321de28ba650ee705903`.
SQLite integrity_check returned ok. Metrics run `532e5c30b234450d8e474b0790e24fdd`
completed in 50.071 seconds with 254 requests and zero failed candidates, HTTP
403/429/5xx, challenges/CAPTCHA, and retries. Thirty mutating requests were blocked;
zero checkout attempts were observed. The normal Catalog still has pending Item
35225; normal archives and access state were not modified. Only the owned Page
was closed.

Synthetic regressions cover both top-PR/no-top-PR odd profiles, B=29 metadata,
all phases and exact roles/centers, missing capabilities/halves, invalid Last,
direct native collector rejection, B=7 and B=3 full native pixel/END/ZIP runs,
incoming draws before translation, disjoint CI-widget changes, post-encoding
replacement and premature terminal seek. The focused selection passed 38 cases,
283 deselected, zero failed/skipped, five existing pytest-asyncio deprecation
warnings (6.60 seconds).

The complete affected selection exercised 321 cases: 319 passed and two existing
route-diagnostic tests failed to find metadata.json (265.76 seconds, five existing
warnings, zero skipped). Command:
`.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp
output/younganimal-no-top-pr-odd-final-pytest-20261019
tests/unit/test_younganimal_capture.py tests/integration/test_younganimal_adapter_browser.py --tb=short`.
Log: `output/younganimal-no-top-pr-odd-final-tests-20261019.txt`.

Both failures were reproduced with the long basetemp, then both passed unchanged
in 3.61 seconds with short basetemp `output/ya35225-r`, using the exact two test
node IDs: `test_younganimal_unknown_ticket_route_persists_first_failure_before_click`
and `test_younganimal_work_ticket_route_drift_after_proof_keeps_consumption_pending`
in `tests/integration/test_younganimal_adapter_browser.py`. Zero failed/skipped,
five existing warnings. A bounded synthetic atomic-write probe in the long failed
directory confirmed FileNotFoundError for the sibling `.path-probe.json.tmp`
(destination absolute path length 260, temporary path longer); evidence is
`output/younganimal-35225-path-probe-20261019.json`. This is the Windows path-length
limit of the chosen test directory, not a Viewer or route-decision regression.
Use a short basetemp for future runs. No production filesystem or diagnostic
change, test assertion relaxation, or additional site retry was made. All 321
affected cases therefore have passing evidence across the full selection and
the two-case short-path recheck; this is not one clean 321-case invocation.

Ruff (`src tests`) and diff whitespace checks passed. Full repository, unrelated
Discovery and standalone Research-helper suites were not rerun for this site-local
Viewer/capture change; synthetic Unit/browser tests and bounded live metadata,
draw-trace, and standard Batch verification cover the changed contract. Shared
Core, Catalog, access policy and pacing are outside this change, so no additional
`note/00_core.md` update is needed. The initial native audit's missing-candidate
limitation above remains: no guarantee of native availability during loading.

### Single trailing PR Viewer: Item/Source 34211

Normal Batch run `e05dba45a6f54557b94b47264e9a3401` stopped on episode
`1517292f23ad0` (番外編 ポーラの水浴び), after 35 completed candidates, with
`PR/Good/Last tail roles changed`. Its candidate failed before capture in 21.918 seconds;
the summary recorded zero HTTP 403/429/5xx, challenges/CAPTCHA, and retries. The matching
saved HTML is under
`output/batch/younganimal/item-34211-source-34211-20261019T103450371155+0900-92d8c989135a421eab77e58570884893/diagnostics/`.
It has eleven wrappers and seek max 11, with only **one** trailing PR, rather than the
previously supported two-PR tail. Increasing the readiness timeout would not resolve
that structural mismatch.

The bounded metadata-only shared-CDP probe
`output/younganimal-layout-34211-probe-20261019/report.json` reproduced the rejection
after three and six seconds and verified all public seek positions, then rewound:

| Seek | Centered wrappers | Phase flags | Role |
|---|---|---|---|
| 11 | 0, 1 | first + top-PR | top PR + first body |
| 9 | 2, 3 | none | body pair |
| 7 | 4, 5 | none | body pair |
| 5 | 6, 7 | CI + PR | last body + CI |
| 3 | 8, 9 | PR | single PR + Good |
| 1 | 10 | Last only | unique visible/centered Last marker |

The new `standard_single_pr` profile derives body count `B=N-5`, requiring even B>=4,
the exact top-PR lead, contiguous known body classes, exact CI/PR/Good/Last roles with
zero tail canvases, horizontal/spread/RTL and PR/CI/Good capabilities, and absent
top-empty/vertical/single flags. The range must be min=1/max=N/step=2. Python observation,
native JS layout proof, and capture observer CI geometry share that mapping. Every phase
and selected center must match; no episode ID or fixed total is allowlisted. The four-tail
profile is distinguished from the existing five-tail profiles. Missing/unknown roles,
changed capabilities/ranges, extra selected centers, and invalid Last markers fail closed.
END still requires all frozen contiguous body slots. Source snapshots may precede final
translation only at draw time, under the already established exact route/seek/node,
generation/write/context, same-size translation, full-frame fractional draw replay, and
RGBA proof. Selection and postproof still require final centers. No new retry, deadline
increase, PNG fallback rule, or shared Core/access change was introduced.

The standard CLI Batch validation is
`output/younganimal-single-pr-batch-live-20261019/report.json`. Source 34211 was copied
using read-only SQL into an isolated Catalog, preserving its existing grant through
2026-10-22; Planner selected direct=1/quota=0. An auditing Adapter subclass blocked
mutating requests and compared each capture to an independent draw-time source copy.
It completed six ordered native 960x1364 WebP pages (physical 1-6), every RGBA byte equal
to its source, reached END, created a six-member CRC-valid WebP ZIP, and marked the
isolated Item completed. This proves decoded source equality, not response-byte
preservation. ZIP SHA-256 and size matched the Artifact record (2,589,609 bytes,
`faf8a0e82ac2dd9b147a1889491a556b9d32e8831143e37695847de18e91d061`);
SQLite integrity_check returned ok. Metrics run `1cf638404e934546a26b517a72955ab2`
completed one candidate in 16.065 seconds with 234 requests and zero failed candidates,
HTTP 403/429/5xx, challenge/CAPTCHA, and retries. It blocked 35 mutating requests and
observed zero checkout attempts. The normal Catalog still has pending Item 34211 and
the same grant; existing archives were not modified. Only the owned Page was closed.

Regression coverage uses synthetic pages, not saved site artwork: all seek phases,
role/capability/range/center/Last rejection, direct native collector rejection, source RGBA
through END/ZIP for B=6 and the B=4 boundary, permitted disjoint CI widget changes, and
post-encoding canvas replacement/root mutation rejection. The initial focused run exposed
a synthetic fixture whose listing pushed the Viewer below the viewport; its single-PR
fixture now fixes the Viewer to the viewport, matching the observed site. No production
visibility check was relaxed. The corrected focused selection passed 34 cases, 254
deselected, zero failed/skipped.

The complete affected selection (`tests/unit/test_younganimal_capture.py` and
`tests/integration/test_younganimal_adapter_browser.py`) exercised 290 cases: 289 passed
and one existing whole-spread fallback test failed under its short operation budget
(342.41 seconds; five existing pytest-asyncio deprecation warnings; zero skipped).
Log: `output/younganimal-single-pr-final-tests-20261019.txt`; basetemp:
`output/younganimal-single-pr-final-pytest-20261019`. The failure was also reproduced
alone. The Runner caught a capture timeout and attempted its generic locator path, which
this Adapter correctly rejects. A bounded timing trace of the original test subsequently
passed, recording 3.22-3.70 seconds per two-canvas readback against that test's four-second
outer operation budget (two seconds plus two seconds grace). This supports timing
instability rather than a changed layout decision; it does not assign a machine-load cause.

That existing atomic fallback/cleanup fixture now uses synthetic 98x133 bitmaps, retaining
its full sixteen-body Runner/END, clipped first candidate, missing second-half candidate,
whole-spread PNG, cache cleanup, and dimension assertions. It tests atomic fallback, not
large-bitmap throughput. Full-size pixel/proof fixtures and production timeouts are
unchanged. A final seven-case recheck passed in 5.81 seconds: the corrected test, four
following odd-body rejection cases (also verifying fixture globals are restored), and both
single-PR post-encoding mutation cases; 152 deselected, zero failed/skipped, five existing
warnings. Together with the unchanged passing cases, all 290 affected cases have passing
evidence; this is not a claim of one clean 290-case invocation. Commands used
`.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp <isolated output>`.
The final selection used the browser test file with
`-k 'unsafe_or_missing_native_half or odd_body_native_collector_rejects or replacement_single_pr or root_class_noop_single_pr'`
and basetemp `output/younganimal-single-pr-final-recheck-20261019`.

Ruff (`src tests`) and diff whitespace checks passed. Full repository, unrelated Discovery,
and standalone Research/Probe-helper suites were not rerun: production changes are local
to Younganimal Viewer/capture contracts with complete affected Unit/browser coverage and
an isolated live Batch. Core, Catalog, access policy and runtime pacing have no new changes
in this fix, so `note/00_core.md` requires no additional synchronization.

### Shorter top-empty Viewer: Item/Source 33100

User normal Batch metrics run `641c9898f3a24e519fb1434f5a38357a` failed on episode
`24c5d5dae77b0` (`act.1 少年達 ~Downtown boys~②`) before capture, after 23.780 seconds.
The summary reports zero HTTP 403/429/5xx, challenges/CAPTCHA, and retries. The saved HTML
under `output/batch/younganimal/item-33100-source-33100-20261019T091919973178+0900-a31a48741fc9401192662fecf9c42b1c/diagnostics/`
has 18 physical wrappers, a top-empty flag and exact blank slot 1, but max seek 17. The old
top-empty parser required max seek to equal wrapper count, so waiting longer could not fix
this structurally unsupported layout. Its timeout preserved only the exception class.

The bounded shared-CDP metadata report `output/younganimal-layout-33100-probe-20261019/report.json`
reproduced the exact range rejection in samples through six seconds. Normal public seeks
17,15,13,11,9,7,5,3,1 confirmed top PR 0, blank 1, body 2-12, CI 13, PR 14-15, Good 16,
and Last 17, then rewound to 17. At 17 the centered pair is 0/1 with first+top-PR flags;
15 through 7 select body pairs with no phase flags; 5 selects last body 12 plus CI 13 with
CI+PR flags; 3 selects PR 14/15 with PR; 1 selects Good 16 and Last 17 with Last+PR and
the unique visible/centered Last marker. This probe saved metadata, blocked mutations,
used no checkout, and closed only its owned Page.

Python parsing, native layout proof, and active-body geometry now accept that shorter
top-empty family with even wrapper count and max=N-1 only when the derived odd body has
at least three slots, the full horizontal/PR/CI/Good capability set is positive, vertical/single
modes are absent, blank/body/five-tail roles are exact, and every selected pair and phase
matches. Body slots remain frozen and contiguous; initialization still advances past only
the proven blank, the last single body is captured at seek 5, and END requires all body
slots plus the observed Last proof. The original odd-count top-empty, standard, odd-body,
no-PR, and no-CI contracts remain supported. This is structural support, not an episode-ID
or fixed-page-count exception.

The first instrumented Batch validation reached CONTENT but returned rendered PNG because
incoming pairs are drawn before CSS translation reaches their final centers. The bounded
draw trace `output/younganimal-png-investigation-33100-20261019/report.json` recorded seek 15
with body 2/3 draws while centers were still 0/1, and seek 13 with body 4/5 draws while
centers were still 2/3. Full-frame source/destination checks passed. Only draw-time source
observation may now precede those final centers; its phase, exact seek/role/node binding,
generation/write, context/paint, source rectangle, and immutable snapshot checks remain.
Selection/postproof still require exact final centers and phases, existing same-size pure
wrapper/target translation proof, and full RGBA replay. Missing halves, changed sizes/offsets,
and unknown layout do not become successful native captures. The fractional draw correction
is retained. No capture retry, deadline increase, or weaker pixel proof was introduced.

Readiness failures now include the bounded static parser message (256 characters) in
`adapter_debug.capture.viewer_readiness.last_error_message` and the timeout exception for
CLI/metrics correlation. The production readiness deadline remains 20 seconds. Unit and
browser regressions cover all phases, capability/blank/tail/range/center/Last rejection,
direct native-collector rejection, source RGBA through END/ZIP, a source draw before final
translation, and persistence of the timeout's parser reason. The final affected selection
passed 262 cases, 0 failed/skipped/deselected (five existing pytest-asyncio deprecation
warnings; 266.32 seconds): `tests/unit/test_younganimal_capture.py` (111 cases) and
`tests/integration/test_younganimal_adapter_browser.py` (151 cases). Command:
`.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp
output/younganimal-short-top-final-pytest-20261019 <the two files>`. Log:
`output/younganimal-short-top-final-tests-20261019.txt`. The earlier 261-case run predates
the draw-time translation correction; the final focused 24 cases and full 262 cases passed
after that correction and are overlapping selections, not additive totals. Ruff (`src tests`)
and changed-file diff checks passed. Full repository, unrelated Discovery, and standalone
Research/Probe-helper suites were not rerun because this is a site-local Viewer/proof change
with complete capture Unit and browser Integration coverage. Shared Core and Catalog code,
schema, access policy, and runtime pacing did not change; their notes need no synchronization.

The final isolated normal CLI Batch evidence is
`output/younganimal-short-top-batch-live-20261019-attempt4/report.json`. One exact free
source was copied through read-only queries into its own Catalog; the standard CLI Planner,
Executor, Runner, packager, metrics, and shared CDP lifecycle were used with a source-auditing
Adapter subclass and mutating-request blocker. It completed eleven native 960x1364 WebP
pages (physical 2-12), reached END, created a CRC-valid eleven-member WebP ZIP, and marked
the isolated Item completed. Every output matched a separate draw-time source copy in every
RGBA byte before advance. This is decoded source equality, not response-byte preservation.
ZIP hash and size matched its Artifact record; SQLite integrity_check returned ok. Its metrics
run `c0eb8329b59c4235b97cfe8869e6aab4` completed one candidate with zero failed candidates,
HTTP 403/429/5xx, challenges/CAPTCHA, and retries (238 requests, 25.248 seconds).
Zero checkout attempts were observed; the source was free. The normal Catalog, its pending
Item 33100, and existing archives were not modified. The first two isolated harness setups
failed before browser access because SQLite integer boolean fields had not been converted
for the Catalog API; attempt 3 exposed the draw-time center issue above. Those failures are
retained and are not successful verification claims. No extra ticket was used.

### PNG fallback investigation: Item/Source 33083

Read-only inspection of the user's completed `act.10 街 ~Downtown~①` ZIP found ten PNG
members, all 933x1327. Catalog Run 12027 reached END with ten pages in metrics run
`bb610d9cc2d84ba887950c9be7c26f95`. The packaged ZIP contains images only; its removed
temporary manifest and the completion metrics do not retain per-page capture/fallback reasons.

A bounded shared-CDP probe on the same episode `f14dc7e0ac3f4`, using its existing grant
and blocking mutating requests, reproduced `mode=rendered_canvas_png` with
`native_fallback_reason=native_candidate_missing_or_stale` for physical slot 1 and spread 2/3.
The observed source-to-body draw was `[0,0,960,1364,0,0,933,1327.5]` into a 933x1327
bitmap. Active-slot samples had valid layout/location, bounded dimensions, no unsafe clip,
identity transform, alpha 1, source-over, no filter/shadow, and sRGB/unorm8 contexts, but
`fullFrame=false`. The pre-fix native observer's `fullFrame` required all eight arguments to be
safe integers and the destination to equal the bitmap exactly; the fractional height therefore
prevented candidate creation. Its replay also substituted integer bitmap dimensions rather
than retaining the observed draw rectangle. Hanayume's earlier fractional-destination correction
was site-local and did not change this observer. The subsequent Younganimal correction is below.

This is rendered-size fallback, rather than native PNG retention after a WebP codec failure.
The original ZIP confirms PNG dimensions for all ten pages; the new probe establishes the
specific fallback reason/source/draw geometry for the first three physical pages only, and
does not reconstruct historical per-page reasons. Evidence:
`output/younganimal-png-investigation-33083-20261019/report.json` and its adjacent ignored
probe script. It attempted zero rental checkouts, reported no resource consumption, closed
only its owned Page, and did not write the normal Catalog or archives. That investigation
checkpoint changed only this note and ran no pytest suite. Its live coverage is limited to the
two captures described above; the implementation and validation below are a separate checkpoint.

### Fractional destination capture correction

The native observer now accepts finite destination draw dimensions only when their floors equal
the positive, bounded target bitmap dimensions. Both origins remain exactly zero; the source
rectangle must be exactly the full native source. This admits the observed 0.5px height overhang
without accepting underfill, a whole-pixel overhang, source crop, nonzero offset, or nonfinite
geometry. Each candidate retains all eight draw arguments and replays them unchanged during
selection and postproof, rather than substituting integer bitmap dimensions. Native output
retains the actual source dimensions. Native context/paint, immutable snapshot, exact full-pixel
replay, node/episode/seek, frozen body mapping, generation/write, memory bounds, and all-or-none
spread gates remain strict. This change does not weaken post-selection mutation failures or
the existing fallback rules for genuinely unsupported native evidence. Codec failure may still
retain the same verified source PNG. No CLI/configuration or shared Core change is needed.

The added browser regression family uses patterned mutable sources and checks native WebP
RGBA after source clearing for fractional width, height, and combined subpixel overhangs.
Negative cases alter one spread half using underfill, whole-pixel overhang, cropped source,
nonzero destination origin, or nonfinite geometry and verify whole-spread rendered fallback
with exact rendered RGBA. The focused family passed eight cases (0 failed/skipped, 135 unrelated
cases deselected). The complete affected selection passed 238 cases, 0 failed/skipped/deselected:
`tests/unit/test_younganimal_capture.py` (95 cases) and
`tests/integration/test_younganimal_adapter_browser.py` (143 cases), including Runner-to-END,
packaging, whole-spread fallback, native postproof mutation, and ticket-entry boundaries.
Command: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp
output/younganimal-fractional-pytest-20261019 <the two files>`. The result was 268.67 seconds
with five existing pytest-asyncio deprecation warnings; the log is
`output/younganimal-fractional-tests-20261019.txt`. `ruff check src tests` and changed-file
`git diff --check` passed. Full repository, unrelated Discovery tests, and standalone
Research/Probe-helper tests were not rerun: the production diff is limited to the Younganimal
native rectangle gate/replay and the complete capture Unit/browser Integration boundary passed.

Isolated live verification is `output/younganimal-fractional-live-20261019/report.json`,
generated by the adjacent ignored script. The affected active-grant Source 33083 and exact-free
control Source 33096 (`d661579d9e75d`, same work) each reached END with ten native
960x1364 lossless WebP pages, with zero rendered fallback captures.
An independent draw observer copied each complete source before rendering; decoded capture
RGBA matched those copies on all twenty pages. Both runs used one owned shared-CDP Page at a
time, blocked mutating requests, attempted zero rental checkout requests, reported no resource
consumption, and observed zero HTTP 403/429/5xx responses. The normal Catalog, Item status,
and existing ZIPs were not changed. These were direct Runner checks; live standard Batch and
packaging were not rerun. This is source-canvas pixel equality, not original response-byte proof.

### Preparing existing PNG archives for re-crawl

The shared GUI and CLI scanner skips archived Works. Use `--work-key` for
exact Work scope and `--watchlist` for a separate Watchlist. The current
transactional preparation and recovery are described in [Core](00_core.md).

`scripts/prepare_recrawl.py` now explicitly supports Younganimal with WebP preferred and
PNG fallback. This is a ZIP-member extension policy: PNG-only and WebP/PNG mixed archives
are FALLBACK_INCLUDED, WebP-only is PREFERRED_ONLY, and unknown formats remain unexpected.
A native-size codec-fallback PNG also matches; the classification does not infer pixel fidelity.
Default operation is dry-run, scoped to completed Items with exact site and optional Work title.
`python scripts/prepare_recrawl.py --site younganimal --catalog catalog.sqlite --ignore-missing`
found two candidates among eight completed Items on 2026-10-19: Item 25335 (`1.冬のキリン`,
`スピカ～羽海野チカ初期短編集～`, six PNG members) and Item 33083 (`act.10 街 ~Downtown~①`,
`ホーリーランド`, ten PNG members). Six archives were preferred; unexpected/broken/missing/
ambiguous counts were zero. The report is `output/younganimal-recrawl-dry-run-20261019.txt`.

Adding `--apply` moves each candidate ZIP to `output/reimport-backup/<timestamp>/`, preserves
its library-relative path where possible, updates the existing Artifact locator, and returns
the Item to pending. Source grants, cooldowns/quota state, prior CrawlRuns, and archived bytes
are retained; the command does not crawl or acquire access. Add `--work "ホーリーランド"` to
limit preparation to that exact title. The subsequent normal `batch run --site younganimal`
includes other pending Younganimal Items too; Batch has no `--work` filter.

Only dry-run was executed against the real Catalog; no real ZIP move, status reset, or re-crawl
was performed for this script extension. The existing preparation Unit suite was expanded and
passed 29 cases (0 failed/skipped; one existing pytest-asyncio warning), including format policy
and synthetic apply with byte-preserving backup plus unchanged Source and historical CrawlRun.
Ruff and changed-file diff checks passed. Browser Integration, standalone Research/Probe, live
apply/re-crawl, and full repository pytest were not rerun because only the preparation script's
static site policy changed. Shared Core, Catalog schema, Batch, and Viewer code are unchanged
by this extension; the earlier Viewer correction above is a separate change.

The known-page RSC prefetch handling recognizes same-origin
`/store_items/<positive-id>` and the exact observed `/category/manga/day/{1,2,5}/1`
GET fetches on the main frame with no navigation
and both `_rsc` query and `rsc` header markers. Like the existing known-page
prefetches, these requests are aborted before downstream dispatch without
failing the selected episode. Other signatures and unknown routes remain fatal.
Fatal route errors now include their classification in the exception message,
and `diagnostics/metadata.json` exposes
`adapter_debug.ticket_action_attempted` and `adapter_debug.ticket_route_guard`.
The latter contains the first fatal reason/request, total blocked count, and
bounded known-page prefetch count/paths. The request stores host (253 characters),
path (512), method (16), resource type (32), and navigation/main-frame flags;
it omits credentials, query/header values, fragments, and bodies. Guard-internal
errors may have no request details. No CLI/configuration change is required.

The follow-up passed 94 live-access/policy/batch unit tests and 24 ticket-entry
browser Integration tests, with 0 skipped, plus an earlier overlapping 73-test
route-focused selection. Tests verify normal and grant-only continuation with
zero downstream product-prefetch dispatch, rejection of near-miss signatures,
first-failure diagnostics before clicking, and post-consumption diagnostic and
quota preservation. `ruff check src tests` and `git diff --check` passed.
Read-only live verification on `f14dc7e0ac3f4` used the updated production guard:
`/store_items/1888` was recorded and aborted, guard failure remained null,
the target URL remained exact, and click events/rental-checkout attempts were
both zero. It blocked 28 non-GET/HEAD requests. Evidence:
`output/younganimal-error-33083-fixed-readonly.json`. A consuming grant-only
retry, full repository suite, unrelated Viewer/capture Integration cases, and
standalone Research tests were not run; the change is limited to site-local
route classification and diagnostic reporting.

The work-ticket implementation, the narrow 78 CI-widget change, and the
horizontal top-empty/no-CI Viewer profile passed independent source review. The
earlier seven-file Younganimal selection covered 379 tests with 0 skipped:
95 capture-unit tests, 133 adapter-browser tests, and 151 tests across the other
five files. After the final no-CI marker and fake-widget test corrections, its
10 affected adapter cases were rerun and passed; those are part of, not in
addition to, the 133 adapter-browser cases. `ruff check src tests` and
`git diff --check` passed. The full repository suite was not run. An earlier
106-test adapter-browser run was incomplete after a prolonged hang of unknown
cause and was superseded by the completed focused selection; no RAF or
production-timeout change was made.

The fresh-quota normal Batch run on episode `849948508c8bc` / work
`71460b2b6686f` used one retained wait-free click and one target-bound rental
checkout (HTTP 200, exact target in `articleIds`). Authenticated native state
changed from `hasAccess=false`, `waitAndFree`, timer missing to
`hasAccess=true`, `waitAndFree`, 259147 seconds remaining. Consumption was
recorded at `2026-10-19T00:06:51.538338+09:00`; the grant expires at
`2026-10-22T00:05:58.369033+09:00`, and the local 23-hour cooldown ends at
`2026-10-19T23:06:51.538338+09:00`. No balance delta is claimed.

The same Page reached END on the 12-body standard Viewer and produced 12 ordered
934x1329 PNGs. ZIP CRC, full decode, order, MIME/dimensions, manifest,
Catalog completion, and Catalog/archive SHA checks passed. The Item completed;
the Run succeeded with page_count=12. Archive SHA-256 was
`cf4a3f5d897f762dc042d770f3ad04ebb192ad2855255d8cb7711dca321de0c1`
(11,388,813 bytes). This is not a source-native format or per-image hash claim.
The sanitized audit is `output/younganimal_work_ticket_tester/normal-849-attempt1-postflight.json`.

Eight ticket uses are recorded: all five original uses, DD9 (use six), 849
(use seven), and the user-triggered 8d92 run (use eight). Two of three
additional candidate authorizations were used;
`4ba85f4c9e538` was unopened and unused. Existing-grant direct captures on 856,
0634, C781, and 78 passed through END/ZIP (28, 15, 7, and 12 pages); the 0634
capture used the earlier count-specific fix, while C781 used the parametric
`standard_odd_body` profile. The separate 849 fresh-quota run is the verified
normal entry path. DD9's third normal attempt consumed its ticket but failed
before Capture on an unsupported `mode-v`/`mode-single` no-seek/no-CI Viewer;
that shape remains fail-closed. The earlier 78 action sentinel is absent, so
its click/checkout counts remain UNKNOWN.

Episode `8d92e88ab93ec` / work `cded52d3dfcd3` used a ticket at
`2026-10-19T05:58:32.801441+09:00`; its 23-hour cooldown ends at
`2026-10-20T04:58:32.801441+09:00`, and the observed grant expiry is
`2026-10-22T05:57:58.790933+09:00`. The earlier run failed before Capture
because the Viewer had an unsupported horizontal top-empty/no-CI layout. Its
metadata has since been mapped and the strict `top_empty_no_ci` capture profile
implemented and synthetic-verified. A later existing-grant direct run on the
updated implementation completed 10 pages through END/ZIP; it consumed no
additional ticket. The earlier quota-use run remains a failed-before-Capture
historical Run, and its Source grant/quota timestamps and Work consumption
timestamp were preserved.

The 849 navigation audit recorded one owned Page, one Python initial goto, zero
reload attempts, two same-target main-document requests, and four same-target
navigation/frame events of unknown cause. Seven off-target episode RSC GETs
were aborted; no series/off-target main-frame navigation occurred. Natural
mission/reward, read-completion, pixel/analytics, notification, and points
traffic was observed, so no claim of zero total site traffic or known initiators
is made. Phase 04 passed; the remaining authorized `4ba85f4c9e538` was not
needed. Full details are in the Younganimal work-ticket progress log.

The capture-start gate requires the Viewer navigation panel to be closed, no
`.-cv-splash` nodes, and the first body canvas/capture epoch to remain stable for
1 second within a 5-second bound. UI reappearance resets the quiet interval;
missing or unsettled metadata fails closed.

The current CI-widget exception is narrow. On the exact canonical child, exact
base-to-overflow and overflow-to-same-overflow writes require strict before/after
widget and selected-body geometry plus active-body proof. The legacy exact
base-to-base and scroll-bottom-to-same-scroll writes remain canonical-identity
no-ops; the existing base-to-scroll-bottom exception retains its geometry
requirement. Other transitions, extra/combined classes, namespaces, wrong
parents, or ambiguous geometry fail closed. Global DOM generation, native proof,
identity/epoch, frozen mapping, and END requirements remain unchanged.

## Historical verification snapshot (2026-10-18; superseded by the current checkpoint above)

Rental Discovery and direct reader entry are supported. Full live Discovery of
the supplied work enumerated six public positions and selected three current
rentals in an isolated Catalog. Episode `37d94ac0d8242` remained at position 2
with `access_mode=paid` and a conservative rental grant. Final-code Batch
captured all 28 body pages through END and packaged 28 CRC-valid ZIP members.
The only main-frame Crawl document navigation was the exact supplied episode
URL; no listing route was visited during Crawl and no quota consumption was
recorded. The report is
`output/younganimal_rental/crawl_20261012_065928/report.json`.

On 2026-10-18, one authorized research action was observed on episode
`856137d88753b` / work `8246f8b8b2e6c`. The exact wait-free control, same-row
`waitAndFree` false-to-true transition, target-bound successful checkout, and
same-Page ready Viewer were adjudicated as one resource use. Its 23-hour
minimum same-work cooldown ends at `2026-10-19T05:05:50.550591Z`.

A second authorized use occurred through live `--grant-only work_ticket` on
episode `e15e15c6ec11a` / work `128888a1fb162`. The CLI returned
`entry_confirmed` with `resource_consumed=true`, and the isolated Catalog
recorded `quota_started_at=2026-10-18T17:14:10.767250+09:00` and
`access_granted_until=2026-10-21T17:13:58.168443+09:00`. Pre/post native state
changed from authenticated `waitAndFree` without access to authenticated
`waitAndFree` with access and a positive 259187-second timer. One retained free
control click was delegated, and one target-bound checkout returned HTTP 200;
no balance-delta claim is made. The Item stayed pending with zero captured pages
and no artifact/ZIP. The trusted DOM event list was empty, so trusted-event proof
is NOT VERIFIED. The same-Page audit recorded two selected-episode main-document
requests and zero series/off-target main-document requests; source contains no
post-click goto/new-Page call, but the second request's initiator is unknown.
Do not repeat the action to repair telemetry. Its local 23-hour cooldown ends at
`2026-10-19T07:14:10.767250Z`.

One normal Batch work-ticket use occurred on episode `0634e2ac53df6` / work
`145fe0e303563` at `2026-10-18T17:32:39.739556+09:00`. The target-bound
checkout and authenticated native `waitAndFree` transition confirmed the third
resource use; the isolated Source recorded grant expiry
`2026-10-21T17:31:58.911149+09:00`. The CLI then failed Viewer readiness with
`PageChangeTimeoutError`: no stable known layout within 20 seconds, Capture
`not_started`, zero pages, pending Item, and no artifact. The 23-hour minimum
cooldown ends `2026-10-19T16:32:39.739556+09:00`. No quota-consuming retry
occurred. A later direct run used the already-active grant without consuming a
resource; details are recorded below. Evidence:
`output/younganimal_work_ticket_tester/NORMAL_BATCH_0634_REPORT.md` and
`output/yanc-0634/younganimal/`.

A bounded read-only diagnostic on this already-granted exact episode confirmed
the canonical route/work header, positive authentication, and current native
`hasAccess=true`, `accessType=waitAndFree` state with a positive timer. It made
one direct load, blocked 25 non-GET/HEAD requests before dispatch, had zero
checkout mutations and zero click events, and closed its Page. Two existing
`SNAPSHOT_SCRIPT(pixelSlots=[])` observations 5.03 seconds apart were fully
sanitized to structural metadata. The first snapshot had one Viewer root but no
`#xCVPages` or seek control and failed parser root-selector validation. The
second had 21 wrappers and live seek value 21, min 1, max 21, step 2; the unique
Last marker was at slot 20 and the tail roles were CI/PR/PR/Good/Last at
16-20. Slots 1-15 were body-class candidates; only 1-3 had loaded/rendered
925×1329 canvases, 4-5 were loaded without canvases, and 6-15 had only
`-cv-page`. The earlier read-only snapshot was rejected because the standard
parser expected `seek_max=len(slots)-1` (20 for these 21 wrappers). A later
bounded public-seek probe on the exact active grant observed values 21, 19, 7,
5, 3, and 1 mapping to body slot 1; body 2-3; body 14-15; CI/PR 16-17;
PR/Good 18-19; and Last 20. The `standard_odd_body` profile recognizes a
conditional structural family: no top-empty flag; positive
`mode-has-pr`, `mode-has-comic-info`, and `mode-has-good-page`; exact lead,
contiguous odd body B>=3, and CI/PR/PR/Good/Last tail roles; and seek min=1,
max=wrapper_count, step=2. Every accepted member also requires exact marker
sets and selected wrapper centers at maximum, body, CI/PR, PR/Good, and minimum.
Live B=15 metadata (21 wrappers, body 1-15, tail 16-20) establishes the
observed structure. Its separate existing-grant direct Capture through END/ZIP
ran under the earlier count-specific `standard15_body` fix, before the current
parametric generalization. Live B=7 metadata (13 wrappers, body 1-7, tail
8-12) confirms its marker/center mapping but does not itself establish Viewer
readiness. A later existing-grant direct Capture on C781 completed B=7 through
END/ZIP on the current parametric implementation. Synthetic B=9 full Runner coverage passed. Python
parsing, JS capture geometry, and native proof apply the same contract;
unsupported shapes remain fail-closed. At this 2026-10-18 snapshot, a fresh
quota-consuming run through END/ZIP had not yet validated that path; the later
849 run is recorded in the current snapshot above. The public-seek
probe restored value 21, read metadata only, and made no capture, click, or
checkout. Evidence:
`output/younganimal_work_ticket_tester/readonly_viewer_diag_0634.json`,
`public_seek_metadata_0634_attempt3.json`, and
`saved_viewer_structure_0634.json`.

An independent direct Batch capture on the already-active grant for episode
`856137d88753b` / work `8246f8b8b2e6c` completed 28 pages through END and
produced a 28-member CRC-valid ZIP with zero click/checkout and no new ticket
use. It validates the existing-grant direct path only. Evidence:
`output/younganimal_work_ticket_tester/direct-one-shot-856.json` and
`direct-postflight-856.json`.

After the earlier count-specific `standard15_body` fix, direct Batch on the already-granted episode
`0634e2ac53df6` / work `145fe0e303563` also exited 0 and completed a new Run
with 15 pages through END. The Page audit recorded one owned Page, one goto,
and one main-document request, with zero reloads, off-target/series navigation,
commerce clicks, or checkout POSTs. The prior failed Run, Source grant/quota
timestamps, and Work last-consumed time were unchanged. The ZIP contained 15
ordered 925×1329 PNGs; CRC, decode, manifest order, Catalog completion, and
archive SHA validation passed. No per-image hash or source-native format claim
is made. Independent review passed. Evidence:
`output/younganimal_work_ticket_tester/direct-postflight-0634.json` and
`direct-preflight-0634-provenance.json`. This verifies direct capture with an
existing grant. At this 2026-10-18 checkpoint, fresh quota consumption through
same-Page END/ZIP remained pending; it was later verified on 849.

The second normal quota attempt, using the fourth ticket overall, was on episode
`c7819ded99f66` / work `5d1e949cd0b52` at `2026-10-18T18:33:53.283098+09:00`.
One exact wait-free click, target-bound checkout HTTP 200, and authenticated
native `waitAndFree` false-to-true transition confirmed resource use. The Source
grant expires at `2026-10-21T18:32:56.842671+09:00`; the same-work 23-hour
cooldown ends at `2026-10-19T17:33:53.283098+09:00`. The CLI then failed before
Capture with `PageChangeTimeoutError`; the Item remains pending with no pages,
END, ZIP, or Artifact. A bounded read-only follow-up on the active grant
verified exact work/auth/native state and a 13-wrapper profile. Public seek
values 13, 11, 7, 5, 3, 1 mapped to body slot 1, body 2-3, body 6-7, CI8+PR9,
PR10+Good11, and Last12. Marker flags matched. The current parser recognizes
this as a B=7 member of `standard_odd_body` only when its positive capability
flags, exact wrapper roles, marker phases, and selected centers validate. The
diagnostic observed nav-open and one splash
marker throughout, so it does not establish Viewer readiness. It made no click,
checkout, image read, or Capture call. Evidence: `output/younganimal_work_ticket_tester/normal-postflight-c781.json` and
`output/younganimal_work_ticket_tester/public_seek_metadata_c781_attempt1.json`.
No balance-delta claim is made. At this 2026-10-18 checkpoint, the original five uses were exhausted and the
user had authorized three additional candidate uses on `dd9facaba1704`,
`849948508c8bc`, and `4ba85f4c9e538`. DD9 had passed one-work Discovery and its
first normal Batch attempt failed before Page creation during Core/Playwright
CDP attach without consuming a ticket. The later DD9 and 849 attempts and the
current 7-use ledger are recorded in the current snapshot above.

On frozen implementation commit `f2d7ad8`, direct Batch on C781's already-active
grant exited 0 and captured 7 ordered 925x1329 PNGs through END. ZIP CRC,
decode, manifest order, Catalog completion, and archive SHA checks passed. The
old failed Run, Source grant/quota timestamps, and Work `last_consumed_at` were
unchanged. It used one Page, one initial goto, and one main-document request;
two same-target frame events were recorded with cause UNKNOWN. No commerce click
or checkout occurred. No per-image hash or source-native format claim is made.
Evidence: `output/younganimal_work_ticket_tester/direct-postflight-c781.json`
and `output/ydr-c781/runDB/precli-baseline.json`. This verifies existing-grant
capture only.

The final bounded read-only recheck of `77d27c1572ac7` matched the exact route,
work header `a3ca78e2ee97a`, and positive authentication. Natural
series-access responses had no target row; no current episode access record or
free-ticket/charge control appeared. Eligibility is UNKNOWN. The probe used one
canonical goto, no click or checkout, and no explicit series/other-episode
request. One main-document request and two same-target frame navigation events
were recorded; the latter's cause is UNKNOWN. First-party read/mission POSTs
and two off-target RSC reads generated during hydration were aborted before
network; one incidental other-episode-like GET API path and same-target reader
subpath GETs were observed. These were site-generated incidental requests,
not explicit probe requests. No retry or ticket use followed. Evidence:
`output/younganimal_work_ticket_tester/readonly-77-final.json`.

At the 2026-10-18 checkpoint, DD9 (`dd9facaba1704` / work
`06e1b9373ea6e`) had passed isolated one-work Discovery. Its first normal Batch
attempt failed at Core/Playwright CDP attach before Page creation, with no
resource use. After the user reported restarting shared Chrome, a standard
attach-only health check passed; the attach cause remains UNKNOWN. The second
attempt then failed closed as `work_ticket_unavailable` without click or
resource use. The third DD9 attempt consumed use six but failed before Capture
because the saved Viewer was an unsupported `mode-v`/`mode-single` shape without
the supported seek/CI layout. The grant and Work timestamp persisted; no capture
support was added for that shape.

The subsequent 849 (`849948508c8bc` / work `71460b2b6686f`) one-work Discovery
and normal Batch passed, consuming use seven and completing same-Page Capture
through END/ZIP. At that checkpoint, two of three additional authorizations
were consumed;
`4ba85f4c9e538` remains unopened and unused. A zero-resource DD9 public-mode
probe did not click because its exact control was not visible/in scope and one
unknown mutation was aborted; no Viewer mode change or capture support was
established. The complete evidence at that checkpoint is summarized in the
following historical snapshot; the current eight-use ledger is at the top of
this note and in `runbooks/younganimal-work-ticket/PROGRESS.md`.


## Registration and crawl entry

The CLI registers Younganimal for Discovery, manual Crawl, Batch adapter, and
Batch Site Policy. All paths use the repository's shared CDP BrowserSession and
Playwright Page; the adapter does not launch Chrome or select a profile. The
policy selects available free sources, paid sources with a future observed rental
grant, and explicitly identified work-ticket quota sources. Batch supports the
non-consuming `direct` strategy and the explicit `quota + work_ticket` entry; the
quota path remains bound to the strict external work/episode identity. No shared
Core or Catalog schema changes were made.

Manual Crawl requires:
- source URL: the exact canonical episode URL, for example
  https://younganimal.com/episodes/55889b8a851cb
- environment value YOUNGANIMAL_WORK_URL:
  https://younganimal.com/series/&lt;13-lowercase-hex-work-id&gt;

Both manual and Batch Crawl navigate directly to the canonical episode URL.
The configured manual work URL validates the episode header's exact same-work
link; it is never visited by Crawl. The adapter does not traverse or read episode
listing rows during Crawl. Exact route/header identity and the strict body-canvas
viewer parser provide entry proof. A visible `.ep-main-content.mode-charge` /
`.ep-main-content .ep-charge`, or a visible reader control for すぐ無料で読む,
待つと無料で読む or この話をレンタルする, stops entry without clicking.
The check repeats before viewer observations. Missing/unknown reader state
remains fail-closed. No login, ticket, coin, point, purchase, rental activation,
or next-episode action is performed.

## Discovery

Discovery accepts only a canonical first-party series URL matching
https://younganimal.com/series/<13-lowercase-hex-work-id>. Episode seeds are
rejected before AccessGuard startup/navigation because only a series URL defines
the supported Discovery scope. Episode URL parsing remains available for public row identities and
bounded-scope boundaries. This is a Lead-approved safety deviation from the
original episode-seed plan; the work ID from the supplied target is an example,
not an allowlist.

The Discovery adapter validates the canonical work title and buffers the complete
declared range map before yielding. It checks each route against the same range
map, declared row count, unique episode IDs, and first-party canonical URLs.
Output order is latest-first while global display positions remain the
oldest-first whole-work indices. Inclusive bounded scopes retain global positions.
An optional epListUser root is awaited until `mode-loading` clears within 12
seconds. Its canonical unique episode IDs and titles are validated; matching
public/user identities must have identical normalized titles. User rows supplement
public access observations but never add Items or positions. Duplicate IDs,
malformed identities and conflicting titles fail buffered Discovery. User rows
outside the current public range are not yielded.
The observed 最新話から control is accepted
only at the same-work /new path. An optional ... placeholder is ignored only when
the raw anchor has no href; unknown controls and route changes fail closed.

One exact row-local 無料 label maps to free. A matching user's exact normalized
`レンタル中 閲覧期限 D日+H時間` label maps to paid with
`access_granted_until = observation time + D days + H hours - 1 hour`.
This is a conservative lower bound, not exact expiry; days 0..14, hours 0..23
and a positive lower-bound duration are required. Other countdown formats,
near-expiry durations, 待つと無料, blank, repeated and unrecognized
labels remain unknown. Free takes precedence over rental on the same identity.
Unknown observations preserve a stored grant; a positively observed exact
denial or valid grant refreshes it. Policy selects only a strictly future,
timezone-aware paid grant as non-consuming `direct` / `active_rental`;
unavailable, expired and malformed grants are excluded.

An exact public row-local `今なら無料` label is initially unknown and becomes
free only after the existing natural-response observer supplies fresh positive
authentication and a unique same-work/episode native permission: `trial` or
`memberOnlyFree`, `hasAccess=true`, with the timer field omitted. This includes
both ordinary campaign and member-only campaign free episodes. No native type
alone makes an unrecognized/blank/duplicate badge free. Missing, foreign,
duplicate, unauthenticated, denied, unsupported or timer-bearing native evidence
leaves this badge unknown and preserves stored grants. A proven campaign free
observation clears stale grant metadata. No expiry is inferred: `free_until`
remains NULL. Existing Policy selects this free Source as non-consuming direct;
the adapter still checks the current exact episode header and reader gate.
Both Full and incremental use this rule; restart a running GUI and rediscover
the work to refresh its stored access modes.

The 2026-10-25 shared-CDP work `2a1c114334a86` Full probe reproduced 114 rows:
4 free, 82 quota, 2 paid, 26 unknown before the fix. All 26 unknown rows had the
exact campaign badge, with 4 native `trial` and 22 native `memberOnlyFree`
positive permissions and no timer. Fixed Full Discovery produced 30 free,
82 quota, 2 paid, zero unknown. Reduced evidence is in
`.tmp/younganimal-nowfree-before.json`, `.tmp/younganimal-nowfree-row.json`,
and `.tmp/younganimal-nowfree-live.json`; no normal Catalog or Watchlist write,
capture, ticket click or purchase occurred. The probes blocked all non-read
request methods. This verifies access classification, not all-page capture.
The same shared-CDP read-only check opened campaign episodes `5fef69b018bd0`
(`trial`) and `e5d35b742b4ba` (`memberOnlyFree`). Both passed the existing
exact episode/work header and direct reader gate, with viewer canvases present,
without a reader-control click or image readback. Reduced entry evidence is
`.tmp/younganimal-nowfree-entry.json`. No full capture/END/ZIP was attempted.
Validation: Discovery Unit, Policy Unit, Batch Unit, and browser-backed
Discovery Integration passed together (123 passed, zero failed/skipped).
`ruff check src tests` passed. The final pytest log is
`.tmp/younganimal-nowfree-final-tests.log`. Full suite and Research tests were
not run because this is a site-local Discovery classification change; shared
Core, Policy/resource rules, viewer and capture code are unchanged.

During the existing canonical work-listing traversal, Discovery observes the
site's natural `GET /api/series/access` and `GET /api/auth/session` responses;
it issues no additional request. A positive integer session user and an exact
response `seriesAccess.seriesId` matching the canonical work are required
before joining episode rows by ID. `accessType=waitAndFree` is classified:
`hasAccess=false` with a missing or exact zero timer is a `quota` candidate;
null, positive, or malformed timers remain unknown. An exact active row with a
valid positive `timeRemainingInSeconds` is a manually used ticket grant; its
conservative expiry is request-start plus timer seconds minus one, shortened
when the account rental label provides an earlier lower bound. An exact
`accessType=paidContent`, `hasAccess=false` row with an omitted timer maps to
`paid` and clears a stored grant as a positive denial. Other paid-content
access/timer combinations remain unknown and preserve a stored grant;
paid-content timers do not create or shorten a rental grant. Other access
types, contradictory timer states, foreign/duplicate or missing rows, and
unavailable authentication remain unknown. Native observations do not
override an exact free label or active rental. The live listing
observation confirmed this schema and positive auth; no ticket was used during
Discovery.

The 2026-10-23 hours-only audit confirmed a remaining display-parser limitation:
`レンタル中 閲覧期限 7時間` alone remains unknown because the rental-label
pattern requires days plus hours. A bounded shared-CDP check of Holyland episode
`51213d19d6ea3` and Peliliu episode `a93f6d01d1a78` observed that exact label;
both were recovered as `quota` with a future grant by the existing authenticated
native access join. Unlike Hanayume's rejected public/history label conflict,
this unrecognized label alone does not raise DiscoveryIncompleteError. Without
usable native proof it cannot establish a grant from the hours-only display;
previous stored grants retain the existing preservation behavior. This audit
did not change the parser or run complete Discovery. Mutating requests were
blocked and the normal Catalog was read only. All 62 Younganimal Discovery Unit
cases passed with zero skips. Evidence:
`.tmp/younganimal-rental-hours-audit-20261023.json`.

The Younganimal Policy exposes a `work_ticket` resource pass scoped to a work,
with quota limit one and a local minimum 23-hour cooldown after observed
consumption. A longer configured cooldown is honored. A subsequent account-wide
Premium pass is described at the top of this note. The Work Ticket path uses
explicit quota/work_ticket entry: it verifies the canonical target, exact work
header, positive auth and current native `waitAndFree` state before considering
one exact free control. Already-active grants are non-consuming direct access
in normal Batch and skip grant-only. A single retained control is clicked once
after a trial and final same-Page checks; repeated attempts are forbidden.
Consumption is exposed immediately after a post-click target-bound successful
checkout plus the exact same-work/episode native false-to-true transition. A
valid positive native timer supplies a conservative expiry; otherwise expiry is
unknown. Normal Batch hands that same Page to the unchanged Viewer/Capture/END/ZIP
flow; grant-only creates no capture/package and leaves the Item pending. The
route guard aborts and records recognized same-work read-only RSC GET prefetches
without failing the episode run. Phase 04 observed one off-target episode `GET`
fetch with the `_rsc` query key and an `rsc` header. The exact same-origin
canonical route signature is now recorded and aborted before reaching the
network handler, without retaining or using query/header values or its
response; the selected episode run may continue. The guard retains an internal count capped
at 16 and up to 16 sanitized paths. Known-page counts/paths are also exposed
through diagnostic metadata. Missing either marker,
another method, resource, navigation, or frame shape, other series routes,
off-target navigation, unexpected subframe navigation, and unknown RSC routes
remain fatal. Immediately before the action latch, both route evidence and
recorded 403/429 access stops are checked again. The post-consumption route-drift failure branch remains covered by a synthetic
regression. The later live 849 normal run passed with the reviewed route guard
enabled, but did not itself trigger route drift. Exact other-episode page paths
are classified before the generic static-resource pass-through; asset suffix
paths keep their previous handling.
The later zero-dispatch guard trace also observed same-origin RSC GET fetches
for `/` and `/store_items/series/<positive-id>/<positive-id>`, plus Stripe
controller/m-outer and Facebook `/tr/` third-party subframe navigations. These
route families now have narrow abort-only predicates; requests never reach the
downstream test/application handler, and bounded diagnostics store paths only.
Stripe matching ignores URL fragments. The earlier zero-dispatch trace omitted
request-fragment presence; the later 849 production audit classified an observed
subframe as `facebook_known_subframe_navigation`. The audit records that bounded
classification, not the fragment value. No resource use is attributed to the
zero-dispatch trace.

A 2026-10-19 read-only investigation of failed grant-only Item/Source `33083`
(episode `f14dc7e0ac3f4`, work `ce92c1172487c`) initially reproduced an unsupported
same-origin `GET`/`fetch` RSC prefetch to `/store_items/1888`, with both `_rsc`
query and `rsc` header markers, on the main frame without navigation. The
pre-fix guard classified this as fatal `unknown_rsc_page_route`; its abort-only
store predicate covered `/store_items/series/<id>/<id>`, not individual
store-item pages. The updated predicate and verification are described in the
current snapshot above. The selected episode URL remained exact. The bounded probe
made one navigation, observed zero click events and zero rental-checkout
attempts, and aborted 28 non-GET/HEAD requests. Sanitized evidence is
`output/younganimal-error-33083-readonly.json`.

The original metrics run `32012afaa3b14a07a3ba1c8f9d0dd10a` failed before the
adapter's ticket-action latch with `UnknownPageStateError`, no retry, no
403/429/5xx responses, and `resource_consumed=null`; diagnostics retained the
exact target URL and Capture `not_started`. Its fatal guard reason/path was
not persisted, so the reproduced store prefetch is a supported explanation,
not proof of the original blocked request's exact identity. No ticket retry or
Catalog update was made during the investigation or the later fix verification.

An earlier seven-file Younganimal regression selection passed 313 tests with 0
skipped: capture+adapter passed 162 (5 existing warnings), and the remaining
policy/live-access/discovery/batch-unit plus Discovery-browser files passed 151
(203 existing warnings). The final seven-file selection later passed 322 tests;
see the current verification snapshot above. The route-drift fixture triggers the exact
series main-frame navigation only after positive consumption proof and asserts the guard's observed rejection. Phase 04
grant-only and both-mode before-Page/site cooldown verification passed. One
normal Batch ticket grant was confirmed; its first Viewer attempt failed before
Capture. Direct Batch on that episode's already-active grant later completed 15
pages through END and passed ZIP/Catalog validation with no further resource
use. The conditional `standard_odd_body` signature is implemented consistently
in Python parsing, JS geometry, and native proof, and passed independent review
plus focused synthetic checks. The live B=7 existing-grant direct capture
passed on the current parametric implementation; the B=15 existing-grant direct
capture ran under the earlier count-specific `standard15_body` fix, before the
current generalization. Synthetic B=9 Runner coverage passed. At that checkpoint, fresh quota-consuming
normal END/ZIP remained pending; the 849 result is recorded in the current
snapshot above. The full repository suite was not run.
Full Discovery buffers before yielding, so an incomplete
traversal cannot mark unseen sources unavailable. Maximums are 100 ranges and
3,000 rows.

Incremental Discovery refreshes the entire validated requested scope rather
than stopping at a newest known streak: old episodes can gain or lose rental
access. The adapter's existing stop hook returns CONTINUE. All ranges were
already buffered before yielding, so this adds no browser requests. Incremental
still does not reconcile unseen sources as unavailable.

Discovery waits 3 seconds before every numeric range route. A Playwright
DOMContentLoaded timeout is retried only when the exact current attempt proves one
matching main-frame document request and its matching response is HTTP 200, and
the current route remains exact after the timeout and again after a 2-second
backoff plus AccessGuard check. There is at most one retry per route and two
retries per work. Unknown response evidence, non-200, redirect/drift, other
Playwright errors, and access stops are not retried. Request/response listeners
are removed on every path, and no response body or retry header is read. The
earlier /3 timeout cause remains unknown; this recovery does not assign a cause.
AccessGuard cleanup is bounded. After the native access observer drains its
bounded response tasks, Discovery checks AccessGuard again before constructing
or yielding any records. A fatal response arriving during the final body drain
therefore leaves the full listing uncommitted.

## Viewer layout and capture

A metadata-only direct target probe, after a fresh exact-free listing proof,
returned HTTP 200 at the supplied episode route. The embedded public row proved
one exact target route, work aee4fa742b0fe, and exact label 無料. The report is
ignored at
output/younganimal_experiment/phase03a_viewer_probe_20261011_direct_target.json;
it contains metadata and in-page pixel digests, not page images, HTML, or response
bodies. The reported prior-listing-age value is invalid because it mixed a
monotonic timestamp with file modification time; age is UNKNOWN.

Observed viewer contract in that probe:
- unique #comici-viewer, #xCVSeekBar, and #xCVPages;
- 22 direct physical wrappers; public seek min=1, max=21, step=2;
- physical slot 0 is the exact mode-empty/mode-pr/mode-top-pr lead-in with no
  canvas; body slots 1–16 are contiguous; tail roles are CI at 17, empty PR at
  18–19, Good at 20, and Last at 21;
- public seek values 21,19,…,1 were observed. A resumed value was rewound to 21
  using the public control. At minimum seek 1, #xCVLastPage was visible in slot 21;
- body canvas bitmaps sampled in the probe were 984×1329, with 656×886 CSS bounds.
  The first-state source trace also saw WebP transport images at 960×1297 and
  960×1296 intermediate tiled draws. It did not link those responses to individual
  body slots or prove original-byte/pixel reconstruction.

The resource summary also lists api-ai.comici.jp image responses. They are
treated as tracking/pixel traffic, not body-source evidence, and that host is
excluded from the Younganimal AccessGuard relevant-host profile. The profile
includes the observed site, viewer-image, and public-content image hosts.

The initial probe's same_candidate_identity field compared slot/canvas IDs and
indices; it did not prove JavaScript object identity, mutation generation, or
write continuity. Its body_continuity_proven and end_semantics_proven flags are
false because that diagnostic did not assert those contracts. Attempt 9 later
verified the production Runner's strict mapping, ordered body capture, native
output, and terminal checks on both final-code profiles.

The live sample has 22 wrappers and 16 body slots, but the adapter does not fix
that count. It validates the exact observed lead/tail role classes and their
positions, then derives the contiguous body interval and requires the public
seek range to match the physical wrapper count. A second exact-free work exposed a distinct top-empty profile. Its observed sample had 51 wrappers and seek 1..51 by 2. The root flag `mode-has-top-emptypage` is required; in that sample, slot 0 was the exact lead-in, slot 1 the centered `-cv-page mode-empty` wrapper with no canvas, body slots were 2..45, and tail roles were CI 46, PR 47-48, Good 49, Last 50. At max seek 51, first/top-PR flags accompanied the centered blank. One public step to 49 centered body slots 2 and 3 and cleared those transient flags. This bounded evidence is in `output/younganimal_experiment/blank_variant_probe/blank_wrapper_probe_20261011.json`. It did not test terminal seek, a full 44-page crawl, native capture, or a challenge detector. The production parser does not allowlist 51: it accepts the dynamic profile only with the positive root flag, exact lead/blank/tail roles, contiguous derived body interval, and `min=1`, `step=2`, `max=wrapper_count` relation. Other wrapper totals for the standard profile have not been individually verified live. No generic blank skip is inferred. Unrecognized wrapper classes, interior gaps,
changed range/route, duplicate canvas candidates, unreadable pixels, and
incomplete spreads fail closed. It rewinds any resumed public seek to the maximum and
requires the first body canvas to stay unchanged for 1 second within a 5-second
bound. Before that interval starts, typed read-only metadata must show the viewer
navigation panel closed and no `.-cv-splash` nodes. Reappearing UI resets the
interval; malformed metadata or UI that remains active through the same deadline
fails closed. Capture stability uses a separate epoch; raw global DOM
generation remains available in diagnostics. Subsequent seeks use the public range value with ordinary
input/change events. After all body slots are captured it seeks to the minimum and reports END
only when the unique Last marker is visible and no body wrapper center is in view.

The top-empty profile's slot 1 is a non-body initial blank and is skipped only after max-seek structural proof and one public seek step to `max - step`; both first body slots must be ready. Known temporary body classes (`-cv-page`, `mode-loading`, `mode-loading mode-req-render`, `mode-loaded`, and `mode-loaded mode-rendered`) remain structural states only. An active blank/loading body cannot be captured. Unknown wrappers fail closed.

The shorter top-empty variant also supports even N and max=N-1, only with the exact
horizontal/PR/CI/Good capability set, absent vertical/single modes, exact blank and
five-tail roles, and derived odd body B>=3. It checks every selected center and phase;
seek 5 is last body+CI, seek 3 is PR/PR, and seek 1 is Good/Last with Last+PR.
Item 33100's eleven-body live verification and bounds are recorded in the current snapshot.

### One-body standard layout

`standard_one_body` is the verified seven-wrapper shape: top PR 0, body 1,
CI 2, PR 3-4, Good 5, Last 6, range min=1/max=7/step=2. It requires the same
positive horizontal/spread/RTL and PR/CI/Good capabilities and exact role/no-tail-
canvas proof as the two-body profile, without top-empty/vertical/single modes.
Every selected center and phase is checked: 7 first/top-PR with body 1, 5 CI/PR
with CI+PR, 3 PR/Good with PR, 1 Last-only with a unique visible/centered marker.
END requires the sole frozen body slot to have been captured. The shared native
and CI geometry helpers distinguish the one/two body maps while retaining strict
source/replay, identity/write/epoch, disjoint CI geometry and final-center proofs.
The current snapshot records max_pages=1 live source RGBA/ZIP/Catalog validation
and parameterized rejection tests. Unproven shorter/other shapes remain unsupported.

### Two-body standard layout

`standard_two_body` admits exactly the observed two-body/eight-wrapper shape
with range min=1/max=7/step=2, top PR 0, body 1-2, CI 3, PR 4-5, Good 6 and
Last 7. The root must be horizontal/spread/RTL with PR/CI/Good capabilities,
without top-empty/vertical/single flags; every role class and non-body no-canvas
condition must hold. Every phase and selected center is checked: 7 first/top-PR,
5 second body/CI with CI+PR, 3 both PRs with PR, 1 Good/Last with Last+PR and a
unique visible/centered Last marker. Both body slots are required before END.
Native capture and CI mutation exceptions use this same map and existing strict
source/replay and disjoint geometry proofs. No arbitrary short/incomplete layout
is accepted. The current snapshot records the two-page source RGBA/ZIP/Catalog
live verification with max_pages=2 and the synthetic rejection/coverage tests.

### Horizontal layout with one trailing PR

`standard_single_pr` supports the separately observed four-tail CI/PR/Good/Last shape,
with an exact top-PR lead, no top-empty flag, contiguous even body B=N-5>=4, horizontal/
spread/RTL and positive PR/CI/Good capabilities, no vertical/single flags, and range
min=1/max=N/step=2. Non-body wrappers have exact classes and no canvases. Unlike the
two-PR profiles, seek 3 centers PR/Good and seek 1 centers only Last, with Last-only phase
and a unique visible/centered marker. Maximum has first/top-PR; body pairs have no phase
flags; seek 5 captures the final single body beside CI with CI+PR. All selected centers
must match, all body slots must be captured before END, and native capture retains the
same source/replay/identity/mutation proof. CI widget mutations require the existing
strict disjoint geometry checks using the derived CI index. Live B=6/N=11 evidence for
Item 34211 and synthetic B=4 coverage are recorded above. Other unknown shapes remain
unsupported; neither counts nor episode IDs are allowlisted.

`standard_single_pr_odd_body` separately requires odd B=N-5>=5 and max=N-1,
with CI/PR at seek 3 and Good/Last at seek 1 (Last+PR). All exact roles,
phase/center, native/CI proof and full body coverage gates remain; see the
36832 verification above. Shorter odd single-PR shapes remain unsupported.

`top_empty_single_pr_even_body` separately supports an exact extra blank at
slot 1, even B=N-6>=4, and max=N-1: the first ordinary seek step selects
body 2/3, seek 3 is CI/PR, and seek 1 is Good/Last with Last+PR. The
36943 section above records all phase, proof, coverage and live checks.

`top_empty_single_pr_odd_body` retains that exact blank and tail with odd
B=N-6>=5/max=N. Seek 5 selects final body/CI with CI+PR, 3 selects PR/Good
with PR, and 1 selects only Last with Last-only. Initialization/rewind prove
the initial blank before the first body pair. The 36917 section records the
live evidence; all frozen role/coverage, source/replay and geometry guards
remain shared with the even-body counterpart.

### Horizontal layout with three trailing PRs

`standard_three_pr` uses a top-PR lead, contiguous even body B=N-P-4>=4,
CI, exactly P=3 empty PR wrappers, Good and Last; range is min=1/max=N/step=2.
It requires horizontal/spread/RTL and PR/CI/Good capabilities with no top-empty/
vertical/single flags, exact non-body classes and no canvases. The shared PR-tail
proof helper supports explicit P=1/P=3 only and derives all role indices and
final body/CI seek P+4. For P=3, seek 7 is final body/CI with CI+PR, seeks 5/3
are PR/PR then PR/Good with PR, and 1 centers only Last with Last-only and a
unique visible/centered marker. Initial maximum and body-pair flags/centers are
also exact. END still requires complete frozen body coverage. Native source/
replay, identity/write/epoch and CI disjoint-geometry checks remain. The current
snapshot records existing-grant live B=10 evidence, synthetic B=4/B=10 captures
and rejection of unobserved PR counts and incorrect CI/interstitial phases.

With the exact extra blank at slot 1, `top_empty_three_pr` derives B=N-8:
odd B>=3/max=N ends on a final single body/CI at 7 and Last-only at 1;
even B>=4/max=N-1 has the final body pair at 7, CI/PR at 5 and Good/Last
with Last+PR at 1. Both require the exact capabilities/roles, every phase
and center, initial blank/rewind proof and complete frozen body coverage.
The 52178/52485 checkpoint above records the even-body evidence.

### Horizontal no-top-PR layout with odd body

`top_empty_no_pr_odd_body` uses the positive top-empty flag and an exact empty
slot 0 without PR markers or a second blank. It has contiguous odd body B=N-6>=3
and exact CI/PR/PR/Good/Last tail with no canvases, horizontal/spread/RTL and
positive PR/CI/Good capabilities, and no vertical/single modes. Range is
min=1/max=N/step=2, whereas the existing even-body no-top-PR layout uses max=N-1.
At maximum the lead and body 1 are selected with first-only; intermediate seeks
through 7 select body pairs without phase flags. Seeks 5/3 select CI/PR then
PR/Good with CI+PR then PR flags, and 1 selects only Last with Last-only and a
unique visible/centered terminal marker. Every selected center is checked. END
requires complete frozen body coverage; no initial blank skip is inferred.
Native capture keeps exact source/replay/node/write/epoch proof and requires
final centers at selection/postproof, even when the incoming draw occurs before
translation. Unproven native candidates retain the existing rendered fallback.
The current snapshot records B=29/N=35 live evidence, all source RGBA/ZIP/Catalog
checks, initial audit limitations, synthetic B=3/B=7 tests, and unsupported shapes.

### Horizontal top-empty layout without a CI slot

A bounded public-seek metadata probe on already-granted episode
`8d92e88ab93ec` observed a distinct horizontal `top_empty_no_ci` profile:
15 wrappers, seek `min=1`, `max=15`, `step=2`; root flags for horizontal,
spread, RTL, top-empty, PR, and Good; and no comic-info, vertical, or
single-page flag. Slot 0 is the empty lead-in, body slots 1-10 are contiguous,
and the tail is PR 11-12, Good 13, Last 14. The selected centers were 0+1 at
15, 2+3 at 13, 4+5 at 11, 6+7 at 9, 8+9 at 7, body 10 plus PR 11 at 5,
PR 12 plus Good 13 at 3, and Last 14 at 1. All ten body canvases were observed
ready when selected. The probe used only the public seek control and metadata;
it did not read image pixels or run Capture.

The parser, capture geometry, and native proof use the same strict structural
contract: `ci_slot=None`, explicit PR/Good/Last roles, `B = wrapper_count - 5`
even and at least four, exact horizontal/root flags, exact role classes and
seek range, and the observed center/marker state at each phase. The profile
starts with body slot 1 at maximum seek; it does not skip the lead-in as a
blank-only page. At the minimum it accepts END only after all derived body
slots were captured, the unique `#xCVLastPage` marker is visible and centered,
and the final Last wrapper remains centered. No CI mutation exception is
available in this profile; the existing native identity,
generation/write, replay-pixel, frozen-role, readiness, and post-encode proofs
remain unchanged. Synthetic B=6 and B=10 full Runner fixtures pass ordered
capture, pixel comparison, END, and ZIP checks. Marker identity, parent,
visibility, viewport, role, and fake-CI mutation cases fail closed. An
existing-grant direct Batch on 8d later parsed the final state as
`top_empty_no_ci`, B=10, N=15, `ci_slot=None`, seek=1, and END. The same Page
completed 10 ordered PNGs at 925x1329; ZIP CRC, decode, manifest order and
metadata, Catalog completion, and Catalog/archive SHA checks passed. The
archive SHA-256 is `c21eabe0f0c67459bf95fb789c5175b3d865d79d30621f4a177465e532d04772`
(11,643,064 bytes). No source-native format or per-image-hash claim is made.
The direct run used one owned Page and one adapter `goto`, with no reload,
commerce click, or checkout POST. The audit recorded one main-document request
and two frame-navigation events whose cause is unknown; natural read-completion,
mission/reward, and pixel/analytics traffic also occurred, with no claim about
all resulting site-side effects. Evidence: `output/younganimal_work_ticket_tester/direct-8d-fix/postflight.json`,
`output/younganimal_work_ticket_tester/direct-8d-fix/sentinel.json`,
`output/younganimal_work_ticket_tester/direct-8d-fix/page-audit.jsonl`, and
`output/younganimal_work_ticket_tester/direct-8d-fix/pre-package-manifest.json`.

The separate `no_lead_no_ci` variant starts its body at slot 0 and requires
absent top-empty capability, odd B=N-4>=5 and the same exact four-tail roles.
At maximum seek both slots 0 and 1 are body pages; no blank or lead is skipped.
Its remaining phases and Last proof match the no-CI table above. Current
Item 35814 live evidence and output-format limits are recorded in the current
verification snapshot. The top-empty even-body variant retains slot 0 as its
empty lead and B=N-5; removing a flag without changing roles is rejected.

The separate `no_lead_no_ci_even_body` variant also starts at body slot 0,
but requires even B=N-4>=6, max=N-1, no phase flags at seek 5 (the final body
pair), PR-only at 3 (two PR wrappers), and Last+PR at 1 (Good/Last).
All other no-CI structural and source/capture guards remain. Live B=12
Item 35815 and synthetic B=6/12 coverage are detailed in the current snapshot.

The separate `top_empty_no_ci_odd_body` variant retains the exact empty lead 0
and starts at body 1. It derives odd B=N-5>=5, with max=N-1, no phase flags at
seek 5, PR-only at 3 and Last+PR at 1. The maximum selects empty lead plus
first body, so initialization/rewind capture body 1 without a blank-only skip.
All selected centers, exact roles, capabilities and unique visible/centered
Last remain mandatory. Live B=11 Item 35865, synthetic B=5/11 and output proof
are detailed in the current snapshot. These four profiles cover both observed
lead configurations and both body parities under their explicit structure.

The separate `no_lead_ci_odd_body` family has no lead and retains CI, with odd
B=N-5>=5, max=N-1 and exact CI/PR/PR/Good/Last tail. It starts with body pair
0/1, uses CI+PR on final body/CI at seek 5, PR-only on the PR pair at 3 and
Last+PR on Good/Last at 1. All flags, centers, exact roles and unique visible
Last must match, and every body must be captured before END. The existing CI
mutation classifier is available only after full structural/phase/geometry
proof; source replay, identity, epochs and post-encoding checks remain.
Live Item 36053 and synthetic B=5/15 coverage are detailed in the current
snapshot. The separate `no_lead_ci_even_body` profile derives even B=N-5>=6,
max=N, body pairs through seek 7, CI/PR at 5 (CI+PR), PR/Good at 3 (PR) and
Last alone at 1 (Last-only). Both profiles require body 0/1 after rewind and
use the same strict roles/source/CI-geometry proofs. Live Item 36105 and
synthetic B=6/12 coverage are detailed above; shorter shapes remain unsupported.

Before capture selection, the adapter drains already-pending inactive body
loads within five seconds while preserving the route, frozen layout, seek,
viewport and selected canvas identity. It then requires two matching stable
pixel observations. Unrequested wrappers need not load. An isolated prefetch
timeout with a stable, readable direct viewer can use the normal Batch retry.
`prefetch_wait` records the pending slots and classification. The same wait
and post-selection epoch checks apply to both capture paths.

The adapter prefers verified C source-native pixels when every active half has a
supported full-frame draw candidate. The observer copies the source canvas into a
private immutable canvas at draw time, then replays the source-to-target draw using
runtime dimensions and captured smoothing/context state. It selects the native
snapshot only when replay RGBA exactly matches the active body canvas and the full
strict Python viewer parser validates the current spread against the frozen
body/tail mapping, layout variant, and seek bounds recorded at initialization.
A single-use post-Python proof binds the route, viewer/wrapper/canvas nodes, physical slot, seek, dimensions,
generation/write counts, layout, readiness and pixels. Unsupported, clipped,
incomplete, over-bound or mismatched candidates fall back for the whole active
spread to D. Any mutation after native selection fails with UnknownPageStateError.
PNG encoding and hashing stay outside the draw hook. Verified native PNG is
converted to VP8L WebP only when the decoded RGBA is identical; otherwise the same
verified PNG is retained. Candidate and proof references are bounded. A failed or
cancelled selection clears the bounded window even when Python did not receive its
token; successful cleanup releases only the selected slots so later draw-time
candidates remain available. Rendered observations and native pre/post proofs all
retain the frozen mapping.

D rendered body-canvas PNG remains the atomic fallback. A document-start observer
records canvas object IDs, dimensions, Canvas 2D writes, dimension resets, viewer
mutations, and RGBA fingerprints. One synchronous capture retains actual DOM
references and checks route, seek, roles, dimensions, generation/write counters,
layout, and pixels. Python decodes every PNG and checks its RGBA fingerprint
against the in-page readback. Generic locator/screenshot fallback is disabled.
Neither path hard-codes Hanayume dimensions or wrapper arithmetic.

Bounded source attribution reports are ignored at
`output/younganimal_experiment/native_attribution_probe_20261011_retry2.json` and
`native_attribution_validation_20261011.json`. Slots 1, 8, 9, and 16 have sampled
draw-time snapshot/replay and selected target node/generation/write/layout/pixel
proof. For sampled first/middle paths, actual response bytes were WebP at
960×1297, tiled as sixteen 240×324 pieces into a 960×1296 intermediate, then
scaled to the 984×1329 body canvas. The nonidentity map and pixel difference rule
out saving those sampled response bytes as-is; JPEG DCT does not apply to those
WebP samples. Slot 16 response-byte attribution remains UNKNOWN. This is not an
all-page original-byte claim; no research image bodies were saved.

## Current verification status (2026-10-19)

At this historical checkpoint, Phase 04 had passed independent review. The
seven-file Younganimal selection then passed 322 tests, 0 skipped, with 207
existing pytest-asyncio warnings; Ruff and diff checks passed. The full
repository suite was not run. The separate fresh-
quota normal run on 849 completed same-Page Capture -> END -> ZIP, with a
completed Catalog Item and independently validated archive; its exact evidence
and limitations are in the current snapshot above and
`runbooks/younganimal-work-ticket/PROGRESS.md`.

The ledger at that checkpoint recorded seven uses (five original plus DD9 and
849). Two of three additional uses were consumed; `4ba85f4c9e538` remains
unopened and unused.
Existing-grant direct runs on 856, 0634, C781, and 78 passed END/ZIP. Normal
quota attempts on 0634, C781, 78, and DD9 each persisted resource use but failed
before artifacts. DD9's third attempt failed before Capture because its Viewer
had unsupported `mode-v`/`mode-single` classes and no supported seek/CI layout;
that DD9 layout remains unsupported. The missing 78 action sentinel leaves
its click/checkout counts UNKNOWN. The earlier incomplete 106-test run had an
unknown hang cause and was superseded by the saved 322-test run; no timeout/RAF
behavior was changed.

The fresh 849 run recorded one Page, one Python initial goto, zero reloads,
two same-target main-document requests, and four same-target navigation/frame
events whose cause is UNKNOWN. Seven off-target episode RSC GETs were aborted.
Natural site traffic occurred; this is not a claim that all traffic was zero or
that every initiator is known. No balance delta, source-native format, or
per-image hash is claimed.

## Historical native geometry diagnostic (2026-10-11)

A bounded diagnostic observed a same-size pure translation between draw and selection for slot 2: target x moved from -947.333 to 944.667, and the wrapper shared that displacement. Relative offset, actual node identities, dimensions, generation/write counters, paint state, exact replay pixels, readiness, visibility, and centering remained valid. The underlying CSS cause is UNKNOWN. The reviewed C change permits only that equal-size target/wrapper translation with unchanged relative offset at selection; all identity, generation/write, paint, source snapshot, replay, frozen mapping, and visibility gates remain. Post-encode verification still requires exact full rectangles and rejects any later movement. Synthetic browser tests prove two-half VP8L RGBA equality, whole-spread D fallback for size/relative-offset changes, and failure after post-encode movement. Any native coverage gain on other pages remains UNKNOWN until a later standard Runner audit.

## Historical failure-diagnostics iteration (2026-10-11)

The top-empty 44-page live attempt 3 failed at native postproof before any
page save. The exact failed proof subcondition was not retained by its Runner
harness, so it remains UNKNOWN. The local diagnostics-only change preserves the
static failure reason and a bounded expected/observed report for canonical
episode path (never query/hash values), seek, DOM epoch, node-reference
identity, wrapper count, active slots, viewport, selected canvas generation
and write values, dimensions, rectangles, and readiness/context. Pixel and
replay equality are read only for the exact proof target/wrapper/holder and
exact proof dimensions within the existing pixel bound; otherwise the booleans
are null. Rectangle equality uses raw DOM values before the reported
coordinates are rounded. A 64-record journal returns allowlisted target
area/node/slot, safe class flags or changed booleans, and bounded child/tag
summaries. Mutation generations advance for the entire observer batch before
summaries are attempted; a failed summary is contained, later records continue,
and missing coverage is explicit. Overflow also marks coverage incomplete.
Initial quiet metadata is retained through Runner exceptions. This earlier
iteration did not change capture gates and was not live-run.

## Historical capture-epoch implementation checkpoint (2026-10-11)

Top-empty Batch attempt 5 failed closed before saving a page. The isolated
report is `output/younganimal_experiment/phase04_batch_e2e_20261011/attempt-5/offline-final-audit.json`.
The provided-target 16-page Batch still passed with all pages native; the
top-empty first spread failed native postproof with global DOM epoch 682 to
684 and capture epoch 677 to 679. Both complete records were class mutations
associated with physical CI slot 46, but `canonicalCiWrapper=false` and
`canonicalCiClassNoop=false`. The prior attempt-4 interpretation that these
were CI-wrapper no-ops is withdrawn.

A separate one-capture bounded probe at
`output/younganimal_experiment/canonical_ci_role_probe_20261011/attempt-3/canonical-ci-role-probe-attempt-3.json`
observed an ordinary class assignment on a nested `DIV.-cv-ci-content`. Its
immediate parent was the sole-child `DIV.-cv-ci.-cv-page-content`, directly
under the canonical `DIV.-cv-page.mode-ci` wrapper; the target and wrapper
were wholly outside the viewport. The target's class changed only from
`{-cv-ci-content}` to `{-cv-ci-content, mode-scroll-bottom}`. The single probe
capture returned successfully, but it was not a Runner crawl or saved page.
Connecting that observed transition to attempt 5's failure is an inference
across separate attempts, not a directly recorded identity match.

The local, not-yet-reviewed change keeps the raw global DOM generation
incrementing for every observed mutation and adds a separate capture-stability
epoch. It exempts only an ordinary class mutation on the exact, offscreen,
sole-child nested CI widget under the canonical CI wrapper. Allowed token sets
are base-to-base, scroll-state-to-the-same-scroll-state, or base-to-scroll-state
using ASCII HTML whitespace tokenization. Reverse transitions, unknown tokens,
namespace or missing values, other ancestors or widgets, IDs, viewer changes,
and structure still advance the capture epoch. Candidate draw-to-selection
eligibility, global generation, native post-encode proof, Python quiet
signatures, rendered-D before/after checks, frozen mapping, node, generation /
write, layout, context, readiness, pixel proofs, and cleanup remain unchanged.

Synthetic browser coverage captures all 44 top-empty pages as native VP8L,
matches every decoded RGBA to independent fixture-source pixels, reaches END,
and verifies ZIP bytes. Twenty-two fixture verifications include the approved
CI serialization and widget transition; negatives cover unknown tokens,
reverse transition, non-CI lookalikes, reparenting/replacement/missing widget,
and namespace changes, with no save, locator fallback, or leaked proof.
Focused browser/unit selection passed 29 tests, 0 skipped, with 5 existing
pytest-asyncio warnings; the complete capture unit file passed 32 tests, 0
skipped, with 1 existing warning. Ruff, compileall, and `git diff --check`
passed. These are synthetic results. At this historical checkpoint, independent
review and another top-empty live run were pending; attempt 9's final-code
independent audits are recorded in the current verification snapshot above.
## 作品の終了処理での公開巻情報

GUIの取得元参照と `/series/<id>` の作品URL入力に対応。公開話一覧を最初から最後まで読み、各巻の開始話に対応するストアIDと実巻番号から区間を決める。同じ巻のページをまたぐ表示をまとめ、巻の対応が曖昧なら自動確定せず次の検索または手動設定に進む。専用Pageで公開作品・話一覧の文書だけを読み取る。

ホーリーランドで364話行・18巻を確認した。3月のライオンの末尾一覧とスピカの一覧では話行に巻の標識を確認できなかった。
