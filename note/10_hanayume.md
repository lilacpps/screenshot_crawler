## 直近通常Batchの接続timeoutと自動復旧確認（2026-12-12）

Batch `63da0eaf-1f2f-4cf3-a728-82ddf2c3aae1` のはなゆめ実行
（20:22:44〜20:50:04 JST、metrics
`20261212T202244768164+0900-hanayume-normal-fe9721c0a44144fd9a2f10e7606bcf9f.jsonl`）は
60 started / 60 completed / 0 failed / 6270 skipped / retry 1。
403・429・5xx・challenge・captchaはすべて0。直前12:42の通常Batchも60/60完了、retry 0。

再試行対象は「コレットは死ぬことにした」第60話③、Item/Source 41395、episode
`2881f2c420a65`。Run 40141は最初の `Page.goto(..., wait_until="commit")` の
10秒timeoutで失敗し、診断URLは `about:blank`、capture未開始、保存数0。
Work/Premiumのclick・checkout・消費確認もすべてfalseだった。
初期接続のtimeoutという観測までで、サーバー/回線/ブラウザのどれが原因かは未特定。

既存の上限1回のfresh Page/Adapter再試行により、Run 40142が同じ話を非消費directで
10ページ取得し、20:49:07 JSTに `end` で完了した。Itemはcompleted、Artifact 29199はpresent。
生成済みZIPをread-onlyで再監査し、CatalogのSHA-256・byte_size一致、ZIP CRC正常、
10枚すべてのWebPデコード成功を確認した。初回失敗の履歴と診断は保持されている。
未解決の候補失敗はなく、この調査でtimeout値・retry回数・実装・設定は変更していない。
通常Catalog/Booksへの書き込み、再crawl、ガチャ、チケット利用は行っていない。
今回はログ・Catalog・既存成果物の照合のみで、追加Unit/Integration/Research/Live/full suiteは実行対象外。

## Premium候補の会員無料化とnative応答（2026-12-12）

06:01 JSTのgrant-only allは、キャンペーンを正常に閉じ、ガチャ後の残数を
再取得した後、最初の候補「コレットは死ぬことにした」第38話①（Source 41447）の
`Hanayume Premium native state is invalid or ambiguous` で停止した。
metricsにcheckoutはなく、popup closeの失敗ではない。後の同一話APIのread-only GETは
HTTP 200、作品/話/accessの3 ID一致、`memberOnlyFree/hasAccess=true` を示し、
`isDisableBonus`、`timeRemainingInSeconds`、seriesの `waitAndFreeRecoveryTime` は省略されていた。
従来はチケット用項目をすべてのaccess種別へ要求していたため、この形式を拒否した。

現在は3 IDが一致し、厳密なboolの `hasAccess=true` と既知の `memberOnlyFree` があり、
上記3項目がすべて省略された形式だけを、既に閲覧可能な状態として受け入れる。
省略値は `None` のまま保持し、未消費チケット・回復時間・レンタル期限を推定しない。
他のaccess種別やdeny、ID不一致、明示null/不正なチケット項目は従来どおりUNKNOWN。
既存の完全なチケット応答とcheckout後の消費/15日期限の検証条件は維持する。

残数resolverは既存の最初の候補だけを確認し、fresh stock以内の既存候補を選ぶ。
会員無料応答の省略値でWork Ticketの優先判定を行わない。各入場は認証と対象identityを
独立確認し、会員無料なら通常Premium取得・grant-onlyの両方で既存の
`AlreadyAccessible(refresh_discovery=True)` を返す。ticket/coin操作、grant保存、
そのPremium attemptでの本文取得は行わない。元Page/guard終了後のFull Discoveryと
別quota候補への再計画は既存の共通処理・回数上限に従う。別resourceへ切り替えない。
native不正エラーには `episode` / `stock` 等の種別だけを付記し、API値は出力しない。
CLI/config/Catalog schemaと共通Batch/Coreは変更していない。

人工Chromiumで旧コードの4件の失敗を再現し、修正後のtargeted 20件がpass。
Premium/optional gachaのbrowser IntegrationとHanayume Adapter/Policy Unitは213件pass、skip 0。
共通のquota Discovery復旧Unit 36件もpassし、計249 unique cases、skip 0。
通常Premiumで会員無料話をcaptureしないことは最終targeted 4件でも再確認した。
変更箇所Ruffとdiff checkはpass。全体Ruffには未変更のマンガPark関連DTZ001が2件残る。
read-only APIの最新応答をproduction schema readerへ渡して受理も確認した。
これは実Pageの入場/自動Full再計画全体のlive成功を意味しない。通常Catalog/Watchlist/ZIPは
変更せず、新しいガチャ・チケット消費は行っていない。他ジョブが共有Chromeを使用中のため
新しいPageによる入場確認は未実施。証拠・ログは `.tmp/hanayume-20261212/`。
Full pytest/Researchはsite-local変更で共通契約と調査helperを変更していないため未実施。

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
The current route and reader header must identify the selected episode and work.
A visible body canvas and no visible access gate allow the skip.
This check is covered by a local browser fixture.

## Discovery: active Premium rental without `mode-read`

Current behavior (2026-11-22 JST): an exact authenticated native `purchased`
grant plus a unique matching-title account row with the sole valid rental
access label may establish a Premium rental even without `mode-read`, but only
when its class set is exactly `series-eplist-item mode-store-item-blank`.
The existing `mode-read` path remains supported. Work Ticket history retains
its read-marker requirement; an unread `waitAndFree` row cannot use this
Premium-only exception. Identity, authentication, single rental/access label,
countdown format/bounds and native denial/zero checks remain required. Unknown
unread classes and duplicate or contradictory metadata still fail closed.
The expiry remains the displayed duration minus one hour; normalized access is
`paid` with a future grant, allowing non-consuming `direct` Policy selection.
There is no CLI, Catalog schema, Core, ticket-entry or consumption change.

Read-only shared-CDP investigation of `takane-to-hana-hanayume` enumerated all
319 public episode rows across 11 validated ranges, then reproduced
`Hanayume public/history access-label conflict lacks an exact active grant`
before the fix and before yielding any records. That diagnostic opened no
Catalog, blocked non-read HTTP methods and made no ticket/control clicks.

The failing row is 第4話① (`9d5e222206beb`, work `3ff0e8f611175`). Its public
copy has no access-text label; the account copy has one exact
`レンタル中 閲覧期限 14日+7時間` label and matching episode/title, but lacks
`mode-read`. A second navigation observed the same row shape immediately,
after another 1.5 seconds, and after another 3.5 seconds. Its natural exact
series-access response reports `purchased`, `hasAccess=true`, and 1235358
remaining seconds. Thus the label difference does not itself demonstrate
contradictory site entitlement. The old implementation required `mode-read`
before calculating `rental_history_until`, rejecting the otherwise active
Premium rental because that calculated expiry was absent. The same
listing's four other public/account label differences pass the current
per-row grant checks. In particular, 番外編 高嶺とJr.と花 has the same public
empty label and account rental label, plus `mode-read`, and is accepted.

This observed Premium row shape is now admitted explicitly in production and
`docs/DISCOVERY_AND_BATCH.md`; it is not generalized to arbitrary unread rows.
The existing full/incremental browser test is extended to read/unread Work and
Premium grants, including the observed 14-day countdown. Additional browser
cases reject wrong/duplicate titles, duplicate/missing rental markers, extra
labels, unknown/missing blank classes and duplicate history identities.
Sanitized metadata evidence (no cookies, account identifiers, or response bodies):
`.tmp/hanayume-conflict-20261122.json` and
`.tmp/hanayume-conflict-confirm-20261122.json`.

Post-fix production `DiscoveryService` verification used only the dedicated
`.tmp/hy22live-f8c2713e/catalog.sqlite`. Full exhausted all 319 records with
`complete=true`, 319 new and no error; incremental exhausted all 319 with
0 new, 319 known and no error (`complete=null` is the incremental contract).
Both saved 第4話① as `paid` with a future rental grant, and Policy selected
eligible `direct` with `consumes_quota=false`. All non-read requests were
blocked, no ticket control was clicked, and the normal Catalog/Watchlist were
untouched. Report: `.tmp/hy22live-f8c2713e/report.json`. Live capture, END/ZIP,
other works and actual consuming Batch were not exercised by this fix.

Verification: the live-shaped full/incremental regression failed twice before
the production fix. The final seven-file Hanayume selection (Discovery,
identity, Policy and Adapter Unit; Discovery, Adapter and Premium browser
Integration) passed **604** tests, **0 failed / 0 skipped / 0 deselected**, in
674.65 seconds. Its 436 warnings are existing pytest-asyncio/Python deprecations.
The new malformed-history fixture initially lacked a canonical base URL; it
was corrected to use the existing fully routed local-page fixture, after which
its eight denial cases and the two original regression cases passed separately
before the final selection. `ruff check src tests` and changed-file whitespace
checks passed. Report: `.tmp/hanayume-conflict-affected-20261122.xml`.
Research/Probe tests and the full repository suite were not run because this
change is restricted to Hanayume Discovery metadata classification; relevant
production Unit, browser Integration and bounded live Discovery were exercised.

## Premium / すぐ無料チケット (2026-11-21)

Status: IMPLEMENTED / TARGETED VERIFIED / BOUNDED LIVE VERIFIED.
`HanayumeSitePolicy` exposes `work_ticket`, then `premium_ticket` in normal
Batch and `--grant-only all`. `--grant-only premium_ticket` uses only Premium;
`--grant-only work_ticket` retains its original Catalog cooldown/direct entry.
Only Premium opts into per-Work stock resolution. Premium has no per-Work
one-ticket limit, cooldown, persisted balance or resource-state row. Acquisition
scope, existing Catalog ordering, source identity and the shared total execution
limit remain authoritative. No Catalog schema/configuration change is required.

`site_adapters/hanayume/premium_access.py` owns bounded same-main-frame native
observations, optional daily-gacha preparation, stock selection and two-step
entry. Before each Premium Work's stock resolution it visits home, waits for
account/stock hydration, closes the unique open campaign
`dialog.dialog.mode-campaign[data-e2e="pop"]` with its scoped
`button.dialog-btn.mode-campaign[type="submit"]` with `popClose` or legacy
`closeCpPop`, and
follows the unique visible `.home-gacha-btn[href="/gacha"]` if present. A
temporary Playwright locator handler also handles advertisements appearing
after hydration over the home link or the gacha spin button. It remains active
through the spin/five-second settle and is removed on every exit. The close is
dispatched at most once per home/gacha route (two total); duplicate, repeated or
unknown dialogs/controls are not clicked. The close/hide waits remain bounded
to two seconds each and navigation uses the supplied timeout. A missing
or hidden entrance after readiness simply proceeds to stock selection. No daily
ledger is kept. Only natural `/api/gacha` `canRollGacha=true,gachaTimes=0` allows
one `gachaExecBtn` click. After a successful click, wait five seconds before
requesting new `/api/userPoint` stock. Gacha result fields and panels are no
longer parsed/verified; the old 35-second result wait is removed. Optional
preparation errors log/skip the gacha without replay and recover only through
read-only home, positive account header and freshly requested valid stock.
Pre-gacha stock never authorizes selection after success or failure. Unknown
stock/auth/access, fatal AccessGuard stops and cancellation still stop. No
share/retry/uncertain-spin replay is implemented. The total 65-second resolver
budget, per-observation bounds and AccessGuard remain separate. Gacha does not
create a candidate attempt, grant or Artifact; no new CLI/config option is added.

Popup diagnostics (updated 2026-11-23): `Hanayume home popup:` JSON lines are
flushed to worker stdout (GUI: `output/management/logs/<job_id>/stdout.log`).
`campaign_detected` and `campaign_dismissed` identify the observed close flow;
`campaign_close_failed` records a rejected/failed handler close. Expected errors
are contained inside the locator-handler callback so they cannot leak into the
next Playwright call and prevent read-only account recovery; the original action
still times out within its existing bound while the popup remains visible.
`home_gacha_navigation_failed`, `gacha_preparation_failed` and
`gacha_preparation_skipped` capture failure structure before read-only recovery.
Evidence is capped at four open dialogs and eight controls each, with bounded
tag/class/`data-e2e`/type/role values. Diagnostics include home/gacha phase, home-link
and spin counts, the element covering each control, up to five ancestors with
up to eight controls each, and up to four visible role/aria/mission modal roots.
Page text, HTML, input/account values, URLs, images, API bodies and credentials
are excluded. Inspection has a separate one-second bound and a diagnostic
inspection error does not replace the original navigation failure, including
custom errors propagated from a Playwright locator handler. `Hanayume daily
gacha:` logs `preparation_skipped` and only the error type, not raw error text. These are
operator stdout diagnostics, not a new metrics/event or Catalog contract.

The 2026-11-23 06:49 JST production failure occurred in Premium preparation,
after 20 successful Work Ticket grants. Metrics show a successful gacha GET but
no gacha POST response and no 403/429/5xx. The old error wrapped both a two-second
click failure and the 35-second result timeout; the gacha GET at 06:49:25.504
and job end at 06:49:27.641 support a click failure rather than a full result wait.
An obstructing introduction popup is plausible, but its original structure was
not logged. The old handler was removed before the spin, leaving gacha-page
introductions uncovered. The revised handler covers that phase as well.
Read-only shared-CDP home/gacha checks on 2026-11-23 saw no visible popup;
current source still declares `closeCpPop` and `popClose`. Evidence is in
`.tmp/hy-popup-20261123/evidence.json`. Non-read requests were blocked; no spin,
ticket, Catalog or Watchlist operation was performed. Revised popup closing and
five-second stock sequencing remain synthetic-browser verified, not live verified.

Validation for the 2026-11-23 revision: the complete Hanayume/Younganimal Premium
browser files, `test_optional_daily_gacha_browser.py`, Hanayume Adapter/Policy
Unit files and Younganimal Policy/Batch/Live-access Unit files passed **380 tests,
0 failed / 0 skipped / 0 deselected** in 119.63s (364 existing Python/pytest-asyncio
deprecations). XML: `.tmp/hy-popup-20261123/final.xml`. The prior focused selection
passed 47 cases, with 71 unrelated cases deselected. Coverage includes old/new
close markers, delayed home/gacha/both-route popups, no result-panel dependency,
five-second settle invocation, fresh-stock selection after success/error,
zero/unknown stock, actual invalid/unknown overlay recovery, no extra writes,
and propagation of access stops/cancellation. `ruff check src tests` and scoped
`git diff --check -- docs note src tests` passed. Full pytest and Research/Probe
suites were not run: production changes are limited to site-local optional
preparation, with shared runtime, entry/capture proof and research helpers unchanged.
Live verification is the read-only metadata/source check above; revised closes,
new spins, five-second timing and ticket entry were not exercised live.

The 2026-11-22 06:43 JST production job failed before any gacha spin because
the open campaign intercepted the home link. The old once-only lookup for
`closeCpPop` did not cover the current control or delayed display. A bounded
read-only shared-CDP check on 2026-11-22 did not encounter an open popup.
Downloaded current site JavaScript declares `closeCpPop` and `popClose`, then
applies both marker spreads to the same campaign button (the latter wins),
with `type="submit"`, `dialog-btn mode-campaign` and the close icon. This
supports the corrected control without claiming an observed live close.
Sanitized structure/source evidence: `.tmp/hy-popup-20261122/evidence.json`.
Non-read requests were blocked; no gacha/spin, rental or ticket action was
attempted and no operational Catalog/Watchlist was modified. Popup closing,
delayed display and failure diagnostics are verified with artificial browser
fixtures; actual popup dismissal remains unverified live for this revision.

Validation for the popup correction: the focused gacha/popup browser selection
passed 12 cases (30 unrelated cases deselected), then the complete Hanayume and
Younganimal Premium browser files plus Hanayume Adapter/Policy Unit files passed
**223 cases, 0 failed / 0 skipped / 0 deselected** in 67.16 seconds. The 297
warnings are existing Python/pytest-asyncio deprecations. Coverage includes
immediate/delayed/absent popup, absent/hidden/already-used gacha, once-only spin,
missing/duplicate/wrong-type close, unknown dialog, no unrelated clicks and
diagnostic content exclusion. `ruff check src tests` and whitespace checks for
the five changed paths passed. Repository-wide whitespace checking also sees
an unrelated existing trailing space in user-edited `watchlist.yaml`; it was
left intact. Research/Probe test suites and full pytest were not run because
this revision is site-local; relevant Unit/browser Integration and bounded
read-only live observation were performed. New live spins, ticket entry,
capture/END/ZIP and the actual popup close were not exercised by this fix.

`/api/userPoint.bonusValue` is account-wide ticket stock; `paidCoin` is separate.
Home zero ends the pass without an episode visit. Positive home stock permits
one first-candidate episode visit, checking exact three-ID native identity,
Work Ticket recovery and the scoped `epChgWalletTicket` count when present.
Zero ends the whole pass, unknown/conflicting state stops closed, and a charged
Work Ticket selects no Premium target for that Work. Only the first N quota
candidates in existing order are selected. No later quota candidate is opened
to search for availability, and next Work's fresh stock is never treated as a
new independent copy of an earlier budget. Every actual entry rechecks its own
Catalog-bound work/episode. No listing/range traversal is introduced.

The existing selected-episode route guard is installed only when leaving
home/gacha for that first episode. It blocks/audits nonselected episode/work
route requests during stock observation as it does during entry. Applying that
entry-only guard to home was rejected by a read-only live check: ordinary home
navigation was outside its observed contract. The corrected boundary passed a
fresh production resolver check: 284 remaining quota candidates, exactly 11
selected from current stock, no ticket use. No existing guard rule was weakened.

The unique `ifRead` action opens a confirmation. The unique open target-local
dialog must show exactly `1枚`, `15日間` and `レンタルする` before `rentConf`.
Unique controls, ancestry, actionability, same-element identity, label, type,
cost/inline-handler absence and the confirmation cost/term are checked after
Playwright's trial click. Each action is sent once. A page-local checkout guard
allows only one `/api/checkout/rental` POST with `articleIds=[selected episode]`,
`amount=0`, `ticketCount=1`; wrong/duplicate requests are aborted.

Confirmation combines checkout HTTP 200, exactly one stock debit, unchanged
coins, continuing Work Ticket recovery and exact native `purchased/hasAccess=true`
with a strict bounded timer up to 1296000 seconds. At most two read-only same-Page
account/current-episode refreshes share a five-second recovery window, never
another click. The grant is request-start + remaining seconds - 1. Premium uses
the policy's resource-specific native-only expiry hook, not Work Ticket's
72-hour cap. Confirmed consumption is retained before later Viewer/capture/ZIP
failure; successful entry still requires the matching Viewer and disappearance
of both ticket controls/confirmation. Normal Batch captures on that same Page.
Grant-only captures zero CONTENT, creates no ZIP/Artifact and keeps Item pending.
Last-ticket success completes this candidate before stopping without another
Page/sleep. Already-readable entry spends nothing; grant-only skips only that
target (`stop_work=False`) without fabricating consumption or extending the pool.

`adapter_debug.premium_ticket` separately reports entry-only, first-action
attempt, checkout dispatch and confirmed consumption. The existing `ticket`
diagnostic object remains Work Ticket-specific; its false values do not describe
Premium consumption. No account details, response bodies or secrets are recorded
in these diagnostics.

Live evidence is isolated in `.tmp/hy-premium/`; normal Catalog/Watchlist are
read-only inputs. On 2026-11-21 the authorized daily gacha was clicked exactly
once: native `gachaTimes 0 -> 1`, result 1, visible 1-ticket result. No share or
retry was performed. This proves the spin/result, not a separately attributed
account-balance increase. The first `ifRead` probe only opened the 15-day/1-ticket
confirmation and made no checkout. The subsequent bounded exact confirmation
on 高嶺と花 episode `9d5e222206beb` made one zero-coin/one-ticket checkout, obtained
the exact native `purchased` grant (1295999 seconds) and matching Viewer.
Production guarded resolution then selected 13 of 286 quota candidates without
walking those episodes. Production grant-only on the Catalog-first selected
`6e0cbd2f259d4` confirmed another debit and persisted the native 15-day source
expiry, with Item pending and no Artifact. The subsequent production normal Batch
replanned 285 quota candidates, selected 12 against fresh remaining stock, and
consumed once on `39315af210304` (番外編 高嶺とJr.と花). It preserved the native
15-day expiry, reached END, produced six distinct 960x1508 WebP pages in ZIP and
completed the Item. ZIP decode/count/hash checks and visual inspection of first,
middle and final pages passed. Grant-only has 0 Artifacts; normal has 1. The
preexisting Work Ticket timestamp remained unchanged and no Premium resource
state row was created. Real stock was 14 -> 13 -> 12 -> 11 across the three
ticket uses. Total consumption is **3 of the authorized maximum 5**, with no
further consumption planned. Normal Catalog/Watchlist were not modified.

The affected Unit selection (`test_hanayume_policy`, `test_comicdays_batch`,
`test_batch_executor`, `test_cli`, `test_hanayume_adapter`) passed **417** cases.
The new Premium plus existing Hanayume Adapter and Comic DAYS Work/Premium
browser selection passed **246** cases, no failures or skips. Final guard/strict
checkout-type/transparent-control/diagnostic coverage plus Hanayume Adapter/Policy
passed **168** cases with zero skips. `ruff check src tests` and changed-path
whitespace checks passed. The full repository snapshot ran all **10011** cases
in four file groups: **10003 passed / 8 failed / 0 skipped** initially.
Five Windows long-output-path cases (four existing Work Ticket and one packaging)
passed on dedicated short OS-temp paths. The repair-GUI worker timeout passed
on a standalone rerun and on isolated HEAD/current-code checks; its initial
timing failure is not conclusively attributed. The two remaining failures compare
distributed defaults with preexisting user-edited `crawler.yaml`: Hanayume
Discovery 10000 vs 5000ms, Magapoke page-turn 1500 vs 1000ms and candidate 6000 vs
3000ms. The same two checks pass using isolated tracked HEAD configuration.
User settings and those tests were preserved. Full included 3696 Integration,
6144 Unit and 171 Research cases; final diagnostic/transparent-control tightening
and the additional opacity case are covered by the final targeted 168 cases.
The interrupted earlier partial full run is not counted. Exact evidence and
changed paths are in `runbooks/hanayume-premium/README.md` and
`.tmp/hy-premium/validation-summary.json`.
Revised popup-close and unused-gacha production branches have not been
re-exercised live; synthetic fixtures cover these paths. The historical once-only
gacha probe confirms the site operation. Exhaustion/last-ticket behavior is
synthetic-only because draining the remaining 11 tickets exceeds the approved
research budget. No all-Work live run or independent agent review is claimed.

## Discovery target pacing (2026-12-26)

CLI/GUI Discover uses shared `discovery_inter_target_delay_ms` (15000 ms in
the root YAML) after this target closes, only before another target starts.
This applies to incremental, full and bounded Discovery.
The first/single/final target adds no delay; site changes retain the previous
site setting. Existing listing-page waits remain independent. See
[shared runtime details](00_core.md#phase-1-runtime-settings--pacing).
Synthetic CLI/worker ordering is verified; live timing is unverified.

## Stage07 complete-list preview / exclusion replay (2026-11-03)

Read-only preview now covers every declared numbered public range with the
existing 2.5s pacing, exact Work/range/total/row checks and a second stable row
projection. Scripts, subresources, redirects and POSTs remain denied. No viewer,
account grant observation, normal Full job or store write builds the preview.
Latest-first positions are N..1. One-shot exclusion replay uses the exact same
records, Page and full target with a30s TTL; absent/stale/substituted proof fails
before reread or writes. Ordinary Discovery retains its authentication, history
and access logic. Public `今なら無料` without authenticated evidence stays unknown.

A legacy seed absent from the complete list may be resolved only by two fixed
GET /api/episodes/<13hex> observations: legacy and native responses must agree on
the same Work, native episode ID, access episode ID and positive indexId; the
unique native ID must belong to that list. A seed already present adds no GET.
This membership proof retains stored URL/key/work_key, not an identity migration.
Live a41bc4b15117c maps to1edba4755a65b, index616524, Work21a029642f10f.
2026-11-03 live preview returned249unique rows249..1 and a valid one-hole plan.
No save/Full/ticket/purchase/Capture was performed. Synthetic browser/replay,
alias rejection, existing Discovery and independent review results are recorded
in registration PROGRESS.md. Other Works/account states are not live-proven.

## Watchlist URL registration hook (Stage 06 follow-up, 2026-11-03)

Registration additionally normalizes `/episodes/<13hex>/<positive page>`
(and observed www/trailing-slash aliases) to the canonical base episode URL.
The existing RANGE_PATH alone defines this conversion; Discovery parsers do
not change. Optional one-document metadata requires matching canonical and a
unique `#xHeader a.ep-h-main-h-series` with a strict official series href.
Its clean anchor text supplies the Work name; native grouping identity remains
unknown, with explicit human confirmation required. Series→seed is unsupported.
Live 2026-11-03: a41bc4b15117c/9→base「幸福喫茶３丁目」、54dd60ba608d6
「猫に青春」、sample8c6f15923caa0「Ｓ・Ａ(スペシャル・エー)」verified.
Sample label uses half-width S/A: preserve the official title rather than
silently editing the existing label; normalization is only a verification aid.

Strict new-entry validation stays in registration/resolver.py and site-owned
hooks. Metadata is optional (GUI checkbox initially on); safe canonical URLs
with missing metadata retain explicit human confirmation, while identity or
navigation contradictions block. Human labels never become site evidence.
Each document observer denies scripts/images/iframes/POSTs and redirects and
keeps its guard until the caller closes the dedicated shared-CDP Page.
Registration performs no ticket/point/purchase/Capture, full Discovery or
Watchlist/Catalog/ZIP/history write. Tests use artificial isolated data. URL/label
samples from operational Watchlist were read only with the user's explicit
permission, never used as a runtime title lookup or copied into fixtures.
Existing Discovery/scope/order/segments/access/capture behavior is unchanged.
Evidence and test/review results: runbooks/watchlist-url-registration/PROGRESS.md.


Registration document observation now replaces response CSP with script-src
'none', object-src 'none', worker-src 'none' and form-action 'none'. This blocks
inline viewer bootstrap as well as external scripts, while inert JSON and static
metadata stay readable. The route guard remains installed until dedicated Page
close; lifecycle tests inject timers via Page.evaluate independently of CSP.
This affects metadata observation only, never ordinary Discovery/capture Pages.
Zeblack's fixed public metadata API does not navigate an HTML Page.

# Hanayume current implementation


Shared grant-only entry uses Core `entry_only`: it creates no page Manifest or
Progress state, ZIP, or completed Item; failure diagnostics are metadata-only.
The normal capture path and its output are unchanged (see `note/00_core.md`).

## Previously read target without a current rental (2026-11-06)

The exact account target classes `mode-current mode-read mode-store-item-blank
series-eplist-item` with no `eliRentStat` are now recognized as the ungranted
account-row shape (`blank`). `mode-read` alone is reading history, not proof of
an active grant. Native `waitAndFree/hasAccess=false` with null or zero remaining
seconds and the existing exact actionable `待つと無料で読む` control remain
required before a single ticket action. Native positive access without rental
proof still fails closed; one valid rental marker keeps this same class shape
on the existing active-grant path. Unknown rental text, extra classes and the
unobserved read/store-start shape without rental proof remain unknown. This is
a site-local predicate correction: no Core, Catalog, CLI, retry, consumption
confirmation or Discovery contract changes.

User Item/Source 43407 (`45918a7ecfcc9`, Work `807c6d6a5a90c`) failed twice
before action, including metrics run `d6c0950bde78462ebe0c61a9f5d944c4` at
2026-11-06 06:05 JST. Both saved HTML snapshots show this history-only shape;
metadata reports `click_attempted=false`, `consumption_confirmed=false`, zero
fallback reads and zero saved pages. A bounded read-only shared-CDP probe
reproduced it: exact current endpoint IDs match the selected episode/work,
`hasAccess=false`, `accessType=waitAndFree`, remaining seconds null; the natural
series row also reports `read=true` and `hasAccess=false`. The scoped control
is visible/enabled with the exact free-reading label. All non-read requests
were blocked, no click occurred and only the owned Page was closed. Sanitized
metadata evidence: `.tmp/h43407/probe.json`; post-fix offline classification of
that exact snapshot is `ungranted` (`.tmp/h43407/classification.json`). No normal
Catalog, Watchlist, quota state or archive was changed. A consuming live ticket
attempt has not been rerun; normal/grant-only transitions are tested with
synthetic browser routes.

Validation: the complete `tests/unit/test_hanayume_adapter.py` and
`tests/integration/test_hanayume_adapter_browser.py` run passed 247 tests,
zero failures/skips/deselections (293 existing asyncio deprecation warnings;
87.08 seconds), report `.tmp/h43407/affected.xml`. The history-only regression
failed before the fix, then passed with normal/grant-only one-click confirmation
and native-positive/no-rental rejection coverage. `ruff check src tests` and
`git diff --check` passed. Full repository pytest and Research helper suites
were not run for this site-local predicate correction; consuming live grant
verification remains unperformed.

Current capture correction (2026-10-19): finite fractional destination dimensions are supported
only when truncation yields the exact target bitmap size. Source rectangles remain complete,
origins zero, and exact observed-rectangle pixel replay plus post-encoding proof remain required.
The failing Item/Source 27945 now reaches END with nine independently verified native pages;
details and validation are in the fractional-destination section below.

Updated: 2026-10-18. Phases 01-04 are complete at source/test checkpoint `467dc69a1ca093ac07e6024b5bddb6575d6cf24c`; implementation, tests, and live verification passed independent review; the focused Hanayume adapter Unit suite plus explicitly selected adapter-browser cases at this checkpoint passed 103 tests, 0 failed, 0 skipped/deselected (266 pytest-asyncio deprecation warnings; 7.36s). The two-class ungranted account-row correction passed independent review with 0 blockers. This result is a separate current snapshot; earlier 342-, 333-, 147-selected-plus-3, and 92-case results are not additive. The pre-guard full-repository snapshot at `1256d3b` remains 3718 passed and 2 failed (0 skipped/deselected; 4737 warnings; 1581.78s), predating later guard/adapter changes: Kadocomi's test-only redirect fixture repair passed its focused check, while the Younganimal cause remains unknown. No changed-source full-repository pass is claimed. Stage 5ca6372 live serial Batch validation passed on existing-grant `49b7e11049871` and free `8c6`; the route-guard error-code follow-up passed independent review. The 9a grant-only run confirmed a second ticket use. The first 0699 normal attempt confirmed checkout and a native grant but failed to persist it; its original reconciliation branch is unknown. A later native-first correction passed review. Full/incremental Discovery and normal direct Batch on existing-grant 0699 then preserved its future episode expiry, reached END with a 30-page PNG ZIP, and used no new checkout or work cooldown backfill. The prior `1d10701c05629` attempt is independently confirmed pre-click by source order: its exact current API was `waitAndFree/hasAccess=false` with null remaining time, a valid ungranted state; checkout/read POSTs were 0. Offline HTML plus a bounded read-only probe showed the exact target row as `mode-current mode-store-item-start` without rental markers. The narrow two-class recognition change passed the 103-case suite and independent review; exact button-label/actionability checks are unchanged. The fresh normal consuming Batch on 1d107 passed the Tester audit with one checkout, a fresh exact current-episode native grant, source/work persistence, END, and a verified 30-page PNG ZIP. Confirmed live ticket use is four on distinct works; the final independent live Reviewer gate passed with 0 blockers, completing Phase 04. Earlier direct Batch and R9 evidence remains historical below.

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

Hanayume now supplies a target-bound complete-listing proof for its validated
full range inventory (`hanayume-work:<work_id>`) and supports native bounded
`discovery_scope`. Its existing oldest-first global positions are retained
before the inclusive scope slice; account user rows do not become public
inventory Sources. Only a normal Full iterator exhaustion publishes proof,
and successful Full also reflects classified acquisition flags for this key.
Incremental enables observed Sources. Failed/partial runs keep existing flags.
Catalog Sources absent from proof still block strict optional reconciliation,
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
Hanayume Discovery. Batch plan remains read-only; use the same copy paths for
any separately authorized execution.

## Episode identity changes

Hanayume native API evidence can prove an old episode URL now resolves to a
new stable episode identity, but it does not prove body bytes are unchanged.
Automatic carry-forward is restricted to an exhausted unbounded Full listing and
strict typed payload checks: exact old URL HTTP 200 without redirect, new
`episode.id`, `summary.id`, and `access.episodeId`, consistent `indexId`, and
matching work/series. A separate GET of the new endpoint and injective mapping
are required. Title, position, contentId, and neighboring rows are never
enough. The common explicit maintenance fallback is documented in
`docs/HANAYUME_SOURCE_IDENTITY.md`; it uses a dry-run token and transactional
apply, preserving Item/Source history and invalidating listing proof. No
schema version change or alias table is used; historical CrawlRun snapshots
already retain the old external ID.

When `_wait_for_native_ticket_state` reaches its existing deadline without an
exact selected-episode access row, its `PageChangeTimeoutError` now retains the
original English cause and appends the operator guidance:
`Catalogの話IDが古い可能性があります。対象作品 (work_key='…')のFull Discovery (discover --mode full)
を再実行してください。` The possibility wording is deliberate: missing API
evidence can have other causes. No timeout, request, click, retry, identity
acceptance, Catalog or grant behavior changes. The exception text propagates
through the existing Grant-only candidate error, metrics and job monitor.
Configured Batch includes its actual opaque `work_key` in this original
timeout text. The outer normal/grant-only candidate error also includes the
Source's actual Watchlist `key`, Catalog `work_key`, and current matching
Watchlist `label`. The shared display lookup requires exact Source key/site/Work
ownership; otherwise it marks the Catalog title `[Catalog名]`. Thus the reported
case identifies `key='fruits-basket', work_key='fruits-basket',
label='フルーツバスケット'`, without mistaking a Work key for a Discovery key.
No key is invented when the Source lacks Discovery ownership. These are display
fields; the adapter still checks the same exact episode and access state.
The work-key guidance and shared label/key error-context follow-up passed the
288-case affected Unit/display selection, with zero skips; details are in
`note/00_core.md`. No additional live ticket operation or Discovery was performed.

The 2026-11-05 `fruits-basket` Item/Source 29601 grant-only failure has
`click_attempted=false`, unconfirmed consumption and zero fallback reads.
Its 05:43 metrics show no checkout request. The selected URL/API ID was
`376f7d49f5a1d` in work `322e0e262f919`, while the natural current-episode API
used `df63aca517926` and both five-row series-access responses omitted the old
ID. One owned shared-CDP Page, with all non-read requests blocked and no clicks,
confirmed that the old exact API returns HTTP 200 without redirect but reports
`episode.id=access.episodeId=df63aca517926` in the same work. This explains
why exact old-ID evidence never arrived. The probe is not the complete
two-endpoint identity-maintenance proof or a body-equivalence proof; Batch does
not adopt the returned ID. Sanitized evidence: `.tmp/h29601/probe.json`.
No ticket was used and the operational Catalog/Watchlist/archives were not changed.
The requested change is the actionable Full Discovery hint, rather than automatic
identity maintenance during grant-only.

Validation: `tests/unit/test_hanayume_adapter.py` passed 105 cases, zero skipped
(289 existing Python 3.14/pytest-asyncio deprecation warnings). The new missing
native-state case uses a fake clock and a Page without click/navigation methods
to check bounded read-only failure, preserved unconfirmed consumption, and the
Full Discovery guidance. `ruff check src tests` and scoped `git diff --check`
passed. Browser Integration, Research and full repository pytest were not run
because only the timeout wording changed; the live check was read-only and did
not repeat grant-only or any ticket action.

Copy-only live validation for `ng-life` confirmed the old/new API identity
relation above. An exhausted Full run retained the completed old Item/Source,
removed only the empty donor, preserved every CrawlRun/Artifact/quota row,
recovered Scope Sync, and performed zero ZIP operations. A separate CLI
dry-run/apply copy confirmed plan-token binding and byte-stable dry-run behavior;
the operational Catalog and ZIPs were not touched. This proof covers native
identity metadata, not equality of episode body bytes.
The observed old endpoint `90fac353b1178` returned
`episode.id=5fa301a1e55e3`, `series.id=ca6472995ecea`, and
`indexId=summary.indexId=609597`, with matching summary/access IDs; an
independent new-endpoint GET returned the same tuple without redirect.
The affected shared suite passed 477 tests with no failures or skips, the
existing Hanayume browser enumeration suite passed 15 tests with no skips, and
an isolated Batch plan kept the retained completed source unscheduled with
archive stem `001-NGライフ-scene1` and zero ZIP operations.
The focused identity/maintenance regression set passed 45 tests with no
failures or skips; its 118 warnings are existing pytest-asyncio deprecations.
An existing donor with a manual `Item.item_title` is treated as non-pristine
and is refused, preserving that operator metadata.
The final repository run collected 5,508 tests: 5,506 passed, 2 failed, and
0 skipped. The Piccoma geometry failure passed on an isolated rerun; the other
failure is the pre-existing runtime-settings expectation for bookwalker200
against the user `crawler.yaml` value 0. No identity test failed, and the
independent final compare confirmed schema v7 plus unchanged original
Source/Item graphs for both NG Life entries.

## Registration and browser use

`HanayumeDiscoveryAdapter` is registered in the CLI Discovery registry. `HanayumeAdapter` is registered in the manual Viewer and Batch adapter registries; `HanayumeSitePolicy` is registered in the Batch policy registry. All paths use the shared Crawler Chrome through the existing CDP `BrowserSession` and Playwright `Page`; none launches Chrome or selects a profile. Discovery writes through the existing `DiscoveryService` and Catalog schema. Batch uses the existing Planner/Executor/Runner/Packager; no site-specific Core branch or Catalog schema was added.

The strict Watchlist episode URL is `https://hanayume.com/episodes/<13-lowercase-hex-id>`. Episode IDs are paired with the work ID from the unique `#xHeader a.ep-h-main-h-series` link. Episode pages use `div.ep-main.series-safe-filter-target[data-e2e="pageEpisode"] > div.series.mode-ep` (the inner `.series` has no `data-e2e`) > `.series-eplist-wrap` > direct `.series-eplist-main`. Canonical series routes use `div.series.mode-series-top.series-safe-filter-target[data-e2e="pageSeries"]` as the wrapper parent. Both require a unique public `epList` direct under main; `eli` rows are descendants within `.series-eplist-default.has-store-item.mode-last`. The header work link is outside the episode-list subtree. Global series links are not used because related works appear on the page.

## Enumeration and ordering

The observed listing declares ten contiguous oldest-first ranges, from `1-30` through `271-296`. Discovery reads the whole declared range set, then navigates each numbered route once with finite navigation, DOM, and observation timeouts plus fixed 2,500 ms inter-range pacing in full, incremental, and bounded Discovery. The wait runs after reading one numbered range and before navigating to the next; no pacing is added before the first numbered range. This site-local constant is independent of shared runtime pacing settings. Every page must return HTTP 200 at the exact requested route, preserve its work identity and full range set, and expose one selected marker whose exact label matches the range. The actual page URL must equal the declared route. Live evidence showed the active selected anchor points to the seed episode path on all ten ranges; only that unique selected anchor may use this exact seed alias. All nonselected range links must retain their exact numbered paths.

The 2026-10-18 pacing correction passed all 43 Discovery Unit cases plus the browser-backed full/incremental/bounded case (44 passed, 0 skipped), and `ruff check src tests`. Unit coverage pins the 2,500 ms production default; the browser test substitutes a short delay and records the wait before the second numbered range in each mode. No wall-clock live-site timing verification was performed for this correction. Research/Probe and the full suite were not rerun because the change is limited to the site-local Discovery delay.

Each range must contain its declared number of unique episode IDs. All ranges are buffered before the adapter yields any record, in both full and incremental modes. Global positions are assigned in oldest-first order before the complete records are reversed to latest-first output or sliced by inclusive bounded scope. Split episode labels remain separate as observed; display numbering is not used to derive identity or position. Missing/duplicate rows, foreign work context, route/range drift, invalid labels, or an AccessGuard stop make Discovery incomplete and prevent Catalog source updates.

## Access classification

Access badges are read only from each exact episode row. One exact `無料` label maps to `access_mode=free` regardless of login state. One exact `今なら無料` label maps to `free` only when the current attempt has verified authentication on the exact canonical `/series/<work-id>` route. That check requires one `#xHeader.h` with the observed `hUserMenu` link, nested `hUserIcon`, `signoutBtn` under `.h-usermenu`, and no login anchor. Missing or ambiguous auth markers mean there is no authentication proof for `今なら無料`; missing, duplicate, conflicting, or unsupported row labels remain `unknown`. If the route and listing structure are already exact, the adapter polls for the complete positive marker set for at most five seconds at 150 ms intervals; route or listing drift still fails immediately. Authentication is not persisted or cached across attempts. Catalog stores `access_mode` only; raw badge labels remain site-local diagnostic/helper values.

The natural first-party `GET /api/series/access` response is reduced to exact `seriesId` / `episodeId` access rows; Discovery does not issue an extra API request. A matching `accessType=waitAndFree` promotes an otherwise unknown row to a nominal `quota` candidate (an exact free badge remains direct free). This status never authorizes Batch entry. Full and incremental Discovery reconcile all already-buffered rows, so old grants are refreshed beyond the generic known-row streak without adding range pages. Each authenticated range waits up to five seconds for the episode-local account root to reach its observed ready state before taking the history snapshot. A positive manual grant requires current authenticated series markers and the exact work/episode native row with `hasAccess=true`, `accessType=waitAndFree`, and strict integer `timeRemainingInSeconds` from 1 through 259200. If the exact episode row is present in the account preview, it must also show `mode-read` and one `eliRentStat` rental-expiry marker; a present row without these markers does not grant access. If the exact episode is absent from the preview, absence is not negative evidence and the exact native active row may prove the grant. Unknown, loading, no-user, malformed, or contradictory account state fails Discovery closed or preserves the prior grant. The overall series-auth hydration deadline means authentication was not established; if one observation times out at that deadline, the exact work route is rechecked and the result is unauthenticated/unknown. An earlier observation timeout and any route drift remain incomplete; this does not affirm authentication or weaken the entry proof. Expiry is conservatively anchored at the natural request start plus `remainingSeconds - 1`; an exact matching wait-and-free row with zero remaining seconds clears stale `access_granted_until`. Missing, malformed, mismatched, unauthenticated, or history-unconfirmed access data leaves the existing grant unchanged. No history label or class by itself creates a grant. A public/history badge mismatch requires this exact authenticated active Work Ticket grant or the verified premium-ticket rental described below; other mismatches make Discovery incomplete.

The saved reports have distinct scope: `output/hanayume_experiment/tester/login-nowfree-metadata-20261010T210447Z-86b4f281.json` includes series row/auth metadata and an `episode_route.reader` pilot at counter 1/17 with one 828x1329 canvas for target `90868f4de278f`. The later `output/hanayume_experiment/tester/r3-auth-marker-20261010T214015Z-6fc6ccb8.json` records series auth/listing markers only; it contains no viewer-entry result. Neither is a logged-in Batch artifact. Logged-out gated samples showed signup/login CTAs with zero canvases; a ready Viewer overlapping an entry dialog has not been observed, so universal overlay detection is not claimed. No account, ticket, coin, purchase, or quota action is performed.

### Coin-only episode classification

An otherwise unknown public row becomes `paid` only with fresh canonical-series
authentication and an exact same-work/episode natural `GET /api/series/access`
row with `accessType=paidContent`, strict `hasAccess=false`, and an omitted
`timeRemainingInSeconds` field. `HanayumeNativeEpisodeAccess` records positive
omission separately from the existing bounded seconds value, because explicit
null, malformed and out-of-range timer values also reduce to None. Such timer
fields never prove this coin-only denial; missing, duplicate, foreign,
unauthenticated and unsupported native evidence preserves stored grants. An
exact denial sets `access_granted_until_observed=true` with no expiry, clearing
stale Catalog grants. Exact free classifications retain precedence and the
existing public/history conflict gate still applies. Active premium-ticket
rentals retain the separate `purchased` proof below. Existing SitePolicy excludes
paid Sources without a future grant and does not substitute a Work Ticket.

No CLI, shared Core, Catalog schema, browser, capture, or resource-consumption
code changes are needed. Restart a running GUI and rediscover the work to update
stored access modes. Full and incremental both refresh the already-buffered
listing, including old known rows.

On 2026-10-25 the read-only shared-CDP probe for Fruits Basket another work
`efb306158cdd3` reproduced 30 episodes: 7 free, 20 quota, and 3 unknown. The
three unknown rows at positions 28..30 were exactly `paidContent`, false access,
with the timer omitted. Reduced shape evidence is
`.tmp/hanayume-coin-shape.json`; the original full report is
`.tmp/hanayume-coin-before.json`. The fixed adapter Full probe produced 7 free,
20 quota, 3 paid and zero unknown. These probes blocked all non-read requests
and did not write the normal Catalog or Watchlist, click a reader control,
consume a ticket/coin, or capture images. This evidence establishes Discovery
classification only; it does not verify all Hanayume works or full capture.
Isolated `DiscoveryService` verification then exhausted 30 records in both Full
and incremental with 7 free, 20 quota, 3 paid, and zero unknown. Between passes,
the isolated Catalog was seeded with stale quota/grant state on the three paid
rows; incremental restored paid, cleared the grants, and Policy excluded all
three without any live resource operation. Evidence:
`.tmp/hanayume-coin-verify-71853c5e/report.json`. The normal Catalog remains
unchanged; the operator must rediscover to refresh it.

Validation: the affected Discovery/identity/Policy/Adapter Unit group passed
218 cases. Browser regression coverage passed 113 cases across the affected
selection and targeted rerun, with zero skipped. The initial selection had four
failures in the newly extended fixture's stale-grant setup because it used an
unsupported Catalog keyword; the fixture now uses `record_quota_access`, and
all four Full/incremental plus in/out-of-preview cases passed on rerun. Logs:
`.tmp/hanayume-coin-unit-final3.log`, `.tmp/hanayume-coin-tests.log`, and
`.tmp/hanayume-coin-refresh-tests.log`. `ruff check src tests` and diff whitespace
checks passed. Research, full repository suite, all-work live Discovery, and
capture/END/ZIP live checks were not run: this is a site-local classification
change, and live verification covers Discovery persistence and Policy only.

### Premium-ticket rental expiry

The API name `purchased` can represent an already active premium-ticket rental;
it does not establish permanent ownership. Discovery accepts its public/history
badge difference only with fresh series authentication, an exact same-work/episode
native `purchased` row with `hasAccess=true` and no explicit zero timer, and a
unique matching-title account row with one `eliRentStat` marker that is also its
sole access label. The row must have `mode-read` or exactly the live-observed
`series-eplist-item mode-store-item-blank` classes. Unknown unread classes remain
unsupported. The latter shape is a Premium-only grant proof; Work Ticket
history still requires `mode-read`.
The exact displayed `D日+H時間` or `H時間`
countdown supplies `access_granted_until`: observation start plus the displayed
duration minus one hour, matching the display granularity conservatively.
Days are bounded to 0..14 and hours to 0..23; zero/one-hour lower bounds,
unsupported units and malformed text establish no grant. The native 72-hour
Work Ticket timer limit remains unchanged and is not used to calculate this
premium-ticket expiry. Exact free labels keep precedence; other verified premium
rentals use `access_mode=paid` with the display-derived expiry, never `owned`.

Hanayume SitePolicy selects an available paid source as non-consuming `direct`
only before its stored expiry. A paid source without a future expiry is skipped
and never falls back to a Work Ticket. Discovery records no ticket use or work
cooldown and introduces no premium-ticket consumption operation. Existing
`waitAndFree` grants retain their native-second expiry calculation. No CLI,
shared runtime, Catalog schema or resource-selection change is needed.

On 2026-10-24 a read-only shared-CDP observation found S・A's account rows
showing `12日+1時間` while natural native `purchased` rows contained about
1,042,000 remaining seconds. The old 72-hour parser reduced those seconds to
`None`; the API did not omit the timer. The user identified these as premium-ticket
rentals. Reduced evidence: `.tmp/hanayume-purchased-20261024.json`.
Post-fix full and incremental Discovery through `DiscoveryService` and a dedicated
Catalog both exhausted all 296 records. Each produced 18 paid premium rentals
with display-derived expiry, and Policy selected all 18 as non-consuming direct.
No work-ticket resource state was created. The normal Catalog was untouched;
non-read requests were blocked throughout. Evidence:
`.tmp/hanayume-premium-live-20261024-4d2581e7/verification.json`.

Validation for this change: Discovery Unit/Policy plus the focused synthetic
browser selection passed 147 cases (59 unrelated cases deselected); Batch
Planner/Executor Unit plus both quota/paid direct-browser cases passed 140 cases.
Zero tests were skipped. `ruff check src tests` and `git diff --check` passed.
Synthetic paid direct Batch reached END with four pages, no ticket click, and no
work-ticket resource state. Actual premium-rental Batch capture, all 26 live
Watchlist works, Research tests and the full suite were not run; this change is
site-local and live verification covers Discovery/Policy only.

### Work Ticket rental-expiry display formats

Work Ticket Discovery accepts the exact `レンタル中 閲覧期限 ` prefix followed by
`N日+H時間`, `H時間`, or `M分` (M=1..59) in the single episode-local
`eliRentStat` marker, with `mode-read` still required. The hours-only and minutes-only
forms are live-observed below one day and one hour respectively. Zero/out-of-range
minutes, other units and trailing text remain unrecognized. This
marker does not prove access by itself. Work Ticket grants require fresh authentication,
exact work/episode native `waitAndFree`, `hasAccess=true`, and strictly positive
bounded remaining seconds are still required for the Work Ticket public/history
badge exception. Premium-ticket rentals use the separate display-derived proof above.
Work Ticket expiry continues to use the native request timestamp and seconds.
Pacing, retry, source identity and resource consumption remain unchanged. The shared
Discovery result now carries the specific incomplete reason to the CLI (see `00_core.md`).

On 2026-10-24 shared-CDP investigation reproduced failure after all 161/144/125
rows were enumerated for `ng-life`, `boku-no-chikyuu-wo-mamotte` and
`souryuu-no-sobayounin`. Each had one minutes-only Work Ticket rental rejected
despite authenticated exact native active access. Separate exact-row observations
at 05:47 JST recorded `5分`/`6分`/`6分` with native remaining seconds
327/381/376. Evidence: `.tmp/hanayume-failed-before-minutes-fix-20261024.json` and
`.tmp/hanayume-minute-rows-20261024.json`. Mutating requests were blocked and
the normal Catalog was untouched. The minute recognition fix keeps native expiry;
premium-ticket display expiry still rejects minutes. The existing synthetic full/
incremental public/history test reproduced two failures before this fix and now
covers minute support, zero/out-of-range minutes, malformed text, denial and expiry.

The post-fix NG Life run exposed a second independent failure: the old Watchlist
seed `90fac353b1178` was absent from the fully validated 161-row public listing.
The seed-membership guard remains unchanged. The same-work first numbered range
showed exact free `scene1` at `5fa301a1e55e3`; only the `ng-life` Watchlist URL
was changed to that observed episode, preserving key/work identity and all other
entries. The old seed's absence is confirmed; its publication/removal reason is
unknown. Evidence: `.tmp/hanayume-seed-investigation-20261024.json`.

With the corrected seed, isolated shared-CDP `DiscoveryService` full runs exhausted
161/144/125 records and stored exactly those source counts for the three works.
All returned `complete=true`, `stopped_reason=exhausted`, `error=None`, with no
observed first-party HTTP errors. The normal Catalog was untouched and non-read
requests were blocked. Evidence:
`.tmp/hanayume-minutes-live-20261023T210025Z/report.json` (2026-10-24 JST).
The original minute rentals had expired by these final runs: live evidence proves
the original display shape and final full synchronization, while synthetic tests
verify the minute recognition with still-positive native seconds. This does not
claim a post-fix live minute grant, all 26 works, live incremental, or Batch capture.

The affected Discovery/CLI/Hanayume Unit/Policy/browser run initially had 385
passes and four Batch failures under a long Windows temporary path (0 skips).
The same four failed with the pre-fix row parser; two exposed WinError 206/3
directly and two stopped before their expected click. All four passed when
rerun with short `--basetemp=.hm` (4 passed, 139 unrelated cases deselected),
without any production change. Use a short workspace-relative basetemp for
these nested Batch artifact tests. Reports: `.tmp/hanayume-minutes-affected.xml`
and `.tmp/hanayume-minutes-short-path.xml`.

Final whole-repository verification used short `--basetemp=.hf`: 5,428 passed,
2 failed, 0 skipped (3,317.30 seconds). The BookWalker late-original-candidate
timing case passed its isolated rerun; its full-run failure cause is unproven.
The runtime-settings case still fails because the pre-existing user edit sets
BookWalker `page_turn_delay_ms=0`, while the distributed-config test expects 200.
That user setting and BookWalker code/tests were not changed. Isolated reruns
were 1 passed/1 failed. Both whole-tree Ruff and whitespace checks pass. Reports:
`.tmp/hanayume-minutes-full.xml` and `.tmp/hanayume-minutes-full-reruns.xml`.
The six CLI reason-display/continuation cases also pass after explicitly isolating
the extended CLI test's Catalog path.

On 2026-10-23 both user-reported works failed after complete range enumeration:
Colette episode `085170c091205` and Soredemo episode `1fa3ff2c23d27` had a
`7時間` rental marker and positive native access, but the old days-plus-hours-only
pattern rejected their history proof. Investigation evidence is retained at
`.tmp/hanayume-discovery-exact-snapshots-20261023.json`.

The browser-backed public/history test is parameterized across full
and incremental modes for days-plus-hours, hours-only, Work Ticket minutes,
trailing text, native denial, and zero native remaining seconds. Both hours-only
positive cases failed before the fix. The affected Unit/browser selection passed
86 cases and failed two separate Batch duplicate-native-response cases; seven
additional grant-refresh/auth cases passed. No cases were skipped. Restoring the
old production regex in an isolated test process reproduced those same two Batch
failures (`window.ticketClicks` was `None`, expected `1`); their root cause remains
unresolved and this fix does not modify Batch. `ruff check src tests` passed.
Research tests and the full suite were not run for this site-local parser change.

Post-fix shared-CDP full Discovery through `DiscoveryService` and a dedicated
Catalog completed Colette's 313 rows and Soredemo's 328 rows. The affected
episodes were stored as `quota` with a future native-derived grant expiry. The
normal Catalog was untouched, mutating requests were blocked, and the Colette
request audit recorded no checkout request. The first Soredemo verification
attempt returned no affected Source; the verification harness raised
`StopIteration` before saving its Discovery result or inner error, so that
attempt's cause is unknown. A bounded follow-up using the production adapter
with exception logging completed all 328 rows without an adapter error. This
does not introduce a production retry or establish universal repeatability.
Evidence: `output/hanayume-discovery-hours-fix-20261023-0690b772/report.json`
(Colette) and `soredemo-report.json` in the same directory. Live incremental,
Viewer capture, and consuming Batch were not run for this Discovery-only fix.

## Access guard and CLI

The local profile marks `hanayume.com`, `www.hanayume.com`, and the observed image host `viewer.hanayume.com` as relevant. The shared AccessGuard stops on relevant HTTP 403/429, an explicit `cf-mitigated: challenge` header, or the shared conservative visible-provider CAPTCHA UI check. No broad page-body text detector or speculative host is configured. Page evaluation and access-state observations have site-local timeouts. The shared guard now propagates cancellation from a pending visible-provider locator check so its monitor can close cleanly.

Use the existing CLI form `python -m screenshot_crawler.cli discover --key <watch-key> --mode full|incremental --watchlist <path> --catalog <path>`. Normal operation uses the caller's explicit Watchlist and Catalog paths; research/live verification used only isolated files under ignored `output/hanayume_experiment/`.

## Viewer capture

Manual Viewer capture accepts the exact supported episode URL, verifies its scoped work link, then opens the exact canonical same-work `/series/<work-id>` route to read the finite range set and fresh auth markers. It stops on one unique target row in the bare listing or first observed numbered range; otherwise it follows the observed numbered routes with current-range, unchanged-range-set, declared row-count, and page-local unique-ID checks, exhausting ranges only when the target is absent. `今なら無料` requires the attempt-local verified series auth result; `無料` does not. After opening the exact episode, the adapter rechecks same-work identity and either the exact target row or, when that target is absent there, an episode preview matching the nonempty, unselected fresh bare-series preview by complete ordered ID/label signature or exact reverse. Login/paid entry dialogs or missing viewer structure fail closed without clicking. Unrelated page-wide purchase/resource copy is not inspected as an access gate.

The reader contract remains the observed desktop `mode-spread` layout. Viewer counters and `#xCVPages` wrappers are checked together, active slots must be structurally valid and fully visible, and capture proceeds in contiguous page order. Verified source-canvas pixels are read at their actual native dimensions; source unavailability stops capture without rendered PNG or generic locator/UI screenshot fallback. Only after every body slot is captured does the observed terminal state produce END; the adapter never follows a next-episode card.

For the R8-probed leading-empty layout, `mode-has-top-emptypage` must be present and physical slot 1 must be exactly `-cv-page mode-empty` with no canvas. That slot is excluded from the body; physical body slots are frozen from 2 up to the exact validated CI slot (exclusive), giving 11 body pages for the original 17-page two-PR episode. The initial counter-1 state must also contain `mode-first-page`; the adapter uses one normal public seek step to counter 3, then captures body slots 2/3 onward. The top-empty flag, exact blank lead-in, and body-slot tuple remain bound through native collection and verification. Unflagged blanks, interior empty slots, changed layout, missing spread sides, or incomplete terminal coverage fail closed. Archive capture order is sequential while identities retain physical slot IDs.

### Supported counter/physical-wrapper variant: episode `e2a7ca7bd6dd7`

Investigation on 2026-10-11 reproduced the normal Batch failure for Item/Source `25142` (`番外編 食の都③`). The failing metrics run `4082ffbbf88447dca0c2032c5562bf51` stopped after 1.946 seconds with `Hanayume viewer page-wrapper count is incomplete`; its summary records no HTTP 403/429/5xx, challenge, or CAPTCHA event. Two bounded fresh-page CDP metadata probes reproduced a stable counter `1/17` with **17 physical wrappers**, rather than the former parser's required `total + 1 = 18`. The first probe retained that shape through 8.671 seconds, excluding a short initialization delay as the explanation for the observed mismatch.

There is no `mode-has-top-emptypage` flag: slot 1 is rendered body, slots 1–11 precede `mode-ci` at 12, PR placeholders at 13/14, `mode-good` at 15, and `mode-last` at 16. Every trailing role is one physical slot earlier than the former `total`-based contract. A normal public seek `Home` produced counter `17/17`, seek value 1, and `mode-last-page` with the same 17 wrappers. The probe rewound to counter 1 and closed only its own page. The metadata probe alone did not establish captured coverage; the subsequent standard Batch verification below did. The viewer's internal rounding/padding algorithm remains unproven and is not used as an implementation assumption.

Current behavior accepts the existing `wrapper_count == total + 1` layout, and additionally the observed `wrapper_count == total` variant only for an odd total, with or without the top-empty flag. The flagged shorter variant was confirmed on episode `7c893d766d5ac` on 2026-10-18 as detailed below. Let `last_slot = wrapper_count - 1`. Both variants require the exact top PR and a validated CI/two-or-three-PR/good/last suffix relative to `last_slot`; unknown/missing tail classes fail closed. Body slots are frozen from 1 (or 2 for the exactly validated flagged leading blank) to immediately before CI. The original two-PR layout ends at `last_slot - 5`; the three-PR correction below ends at `last_slot - 6`. The public counter/seek validation remains unchanged. For the original unflagged target this yields exactly physical slots 1–11, rather than incorrectly treating slot 12 (`mode-ci`) as body; the newly confirmed flagged target uses slots 2–11.

Native collect and post-encode verification independently validate this physical tail and exact body tuple. Proofs also retain the wrapper count; count/tail/flag drift rejects the capture, with no generic screenshot fallback. Leading-empty validation remains exact and now also supports the confirmed shorter odd-counter variant. Synthetic tests cover both flagged and unflagged shorter layouts, complete native capture to END, rejected tail/count/flag changes, missing spread halves, and premature END alongside the prior layouts.

Probe evidence: `output/hanayume-wrapper-investigation-20261011.json`; bounded metadata probe: `output/hanayume_wrapper_probe.py`. Post-fix standard CLI Batch evidence: `output/hanayume-wrapper-live-20261011-bc7bbdb0/verification.json`, prepared/audited by `output/hanayume_wrapper_live_verify.py`. The affected target completed 11 pages, ordinary control `90868f4de278f` completed 12, and leading-empty control `c8904d8e3f912` completed 11; all reached END, completed their isolated Items, and created present ZIP Artifacts. All 34 members decoded as 960x1540 VP8L WebP; ZIP CRC, sequential member names, whole-archive size/SHA-256, SQLite integrity, and crawl-status page counts passed. Packaging removed generated source directories as designed. The initial audit incorrectly expected retained manifests; its correction audited the existing completed target ZIP without repeating that crawl. No independent source-canvas RGBA comparison or visual review was performed for these 34 pages, and those historical 134-page proofs are not extended by this run.

Each live case used a dedicated Catalog/output/library and working directory (including metrics). Exact available/free source, target, work, and item metadata were copied from the explicitly selected normal Catalog through a read-only connection; only the isolated retry Item was set pending. The normal Catalog, including the affected Item's existing skipped status, was not written. Access eligibility, pacing, CLI, and max-pages/same-content safeguards did not change. Adapter/native Unit + viewer browser Integration: 115 passed, 0 skipped; Discovery/policy Unit + Discovery browser Integration: 69 passed, 0 skipped (184 total). Ruff (`src tests`) and diff checks passed. All three live metrics summaries recorded zero HTTP 403/429/5xx and zero retries. Full suite was not run because this is confined to the Hanayume viewer/native layout contract; research-helper tests were not needed for production acceptance.

## Viewer layout failure diagnostics (2026-10-18)

User grant-only metrics run `ac9462d6318f488b9f2d00fd6a69e903` failed on Item/Source
`28587`, episode `3eaecb5b69d55`, after 4.281 seconds, with
`Hanayume viewer page-wrapper count is incomplete`. The candidate records
`resource_consumed=true`; the summary has zero 403/429/5xx/challenge/CAPTCHA events and
zero retries. The saved HTML is
`output/batch/hanayume/item-28587-source-28587-20261018T073900955376+0900-855ce707dce04104917dd1eb791cb88c/diagnostics/page.html`.
Offline inspection found a unique Viewer/pages/seek, counter 1/21, 21 direct page wrappers,
and `mode-has-top-emptypage`: top PR at slot 0, empty slot 1, `mode-ci` at 16, PR at 17/18,
good at 19, and last at 20. The pre-fix parser required 22 wrappers for that flagged
21-counter layout; its shorter odd-counter variant excluded the top-empty flag. The old
metadata did not preserve the exact rejected observation, so that report alone could not
distinguish transient mounting from a stable unsupported layout.

The subsequent user failure on Item/Source `28987`, episode `7c893d766d5ac`, metrics run
`c4c2f18a10c946b99de4b886caed4215`, preserved the exact rejected observation: counter 1/17,
17 wrappers, top-empty flag, exact empty slot 1, `mode-ci` at 12, PR at 13/14, good at 15,
and last at 16. The diagnostic observation 5.754 ms later was identical. Its ticket metadata
records entry-only, click-attempted, and confirmed consumption, with zero fallback reads.
The candidate failed after 3.945 seconds; the batch summary has zero 403/429/5xx/challenge/
CAPTCHA events and retries. A separate bounded same-episode metadata probe using the existing
recorded grant observed that complete layout at 1, 2, 4, and 6 seconds after DOMContentLoaded.
This establishes the flagged shorter layout as the cause for this failure, rather than a
missing wrapper that merely needs more startup time. Evidence:
`output/hanayume-viewer-layout-28987-20261018.json`. The probe used an owned new Page through
shared CDP, blocked mutating requests, made no ticket clicks, and closed only its own Page.

Python parsing and the native observer's shared collect/verify body-layout validation now
accept an odd total with `wrapper_count == total` even with the top-empty flag. Exact empty
slot 1 with zero canvases, physical top PR/five-tail roles, counter/seek agreement, frozen
body slots, proof identity/count/flag stability, and complete body coverage before END remain
required. Even-total shorter layouts and missing/changed structures still fail closed. This
changes no ticket eligibility/confirmation, pacing, retries, or Catalog contracts.

Post-fix direct initialization on the already-granted 28987 target passed at counter 3/17,
17 wrappers, with body slots 2–11. A public metadata-only seek reached terminal UI 17/17 and
rewound to 1/17 before cleanup. There were zero checkout attempts, zero captured body pages,
and no new resource consumption or normal Catalog writes. Evidence:
`output/hanayume-viewer-layout-fix-28987-20261018.json`. This verifies initialization and
terminal metadata only; full real capture/packaging and a new consuming grant-only attempt
were not run. Synthetic tests verify native output through END and the real grant-only
Runner/Executor success/failure paths without spending another live ticket.

The adapter now retains a bounded projection of each latest Viewer observation before parsing,
including the rejected sample if parsing/identity/layout validation fails. The existing Runner
failure writer saves it at `diagnostics/metadata.json` under
`adapter_debug.viewer.failure.observation`, with the original error. The projection includes
counts of Viewer/pages/seek roots, Viewer classes (including top-empty), current/total text,
seek values, viewport, wrapper count, slot indices/classes, canvas count/dimensions/readiness,
and a monotonic observation timestamp. It retains at most 128 slots (first/last 64 on larger
episodes), at most 64 class names per node, and at most 160 characters per scalar string;
`omitted_slots` records truncation. It never copies URLs, PNG/base64, canvas pixels, native/API
payloads, credentials, cookies, or browser storage into these new metadata fields.

After an observation failure, `collect_debug_metadata()` makes one read-only metadata snapshot
with a one-second timeout, saved separately as `viewer.at_diagnostics`. A timeout/evaluation
failure records only its exception type and preserves the original failed sample. This is
diagnostic observation only, not a readiness retry. `adapter_debug.ticket` adds entry-only mode,
click-attempted, confirmed-consumption, and fallback-read count. No CLI/config changes are
required. The diagnostics do not change initialization waits, click/consumption rules, or retry
behavior. The existing generic diagnostic writer still writes HTML/screenshot;
its behavior and the shared Core contract are unchanged, so no Core note update is required.

Unit tests cover rejected missing-wrapper observations, preservation when the later
snapshot has 22 wrappers or evaluation fails, exclusion of URL/pixel/transport details, and
bounded slot retention. Browser-backed grant-only tests exercise success and wrapper-count
failure through the real Runner/Executor diagnostics path, preserving confirmed consumption
and source grant, a pending Item, one ticket click, zero CONTENT captures, and no ZIP.
The final affected run (Hanayume adapter/native Unit, complete adapter-browser Integration,
grant-only success/failure for both layouts, and full/incremental/bounded Discovery) passed
221 cases with zero failures or skips (288 existing deprecation warnings; 86.53 seconds);
`ruff check src tests` passed. Research/Probe helper
tests and the full repository suite are not required for this site-local layout correction;
the live evidence and its verification limits are explicitly described above.

## Post-encoding verification diagnostics (2026-10-11)

The user-reported Item/Source `25190` failure stopped at physical body slot 1 with zero saved pages,
`native_target_changed_after_encoding`, and a candidate duration of about 2.8 seconds. Read-only
inspection found 13 saved diagnostic failures with that reason, all at zero saved pages / slot 1.
This supports an initialization race hypothesis but the old boolean verification result does not
identify its cause. The pre-fix readiness checks stabilized counter/seek/active/ready/layout metadata,
without checking canvas generation, writes, or bitmap dimensions. The additional initial-canvas
quiet wait described below addresses that gap; post-encoding pixel proof remains unchanged.

Native post-encoding verification now returns a structured result while retaining the existing
strict gates and one-shot proof deletion. The legacy observer `verify(token)` still returns a
boolean for probe compatibility; production uses `verifyDetailed(token)`. Failures retain the
first failed gate and a bounded selected-row comparison: wrapper/canvas identity equality,
generation/write counts, bitmap dimensions, wrapper/canvas rectangles, readiness/visibility,
viewport, seek, page counters, body slots, and top-empty flag. Pixel comparison on failure reads
only the same selected canvas with unchanged dimensions and records `equal`, `different`,
`unreadable`, or `not_compared`; no pixels, PNG/base64, credentials, or browser storage are added
to these diagnostics. A same-pixel redraw still fails the original write/generation gate.

The existing failed-run path persists these details at
`output/batch/hanayume/<run>/diagnostics/metadata.json` under
`adapter_debug.capture.verification`; `adapter_debug.capture.encode_elapsed_ms` times Python
encoding, and verification `elapsed_ms` is the browser interval since proof collection, including
transport, Python decoding, and encoding. The terminal error/metrics includes
`(verification=<reason>)`. Missing observer/proof, observer integrity loss, timeout, evaluation
failure, and malformed verification results remain fail-closed with distinct reason codes.
The diagnostics addition alone introduced no CLI/config change, readiness delay, automatic retry,
capture fallback, navigation, or Core change. The current startup wait is described below.
Capture-attempt cleanup releases the same resources and preserves the
diagnostic metadata. Only existing Hanayume source/tests/README and this site note are changed;
the shared Core note needs no update because its existing diagnostics contract is unchanged.

Synthetic browser tests cover changed pixels, same-pixel redraw, bitmap reset, canvas replacement,
visibility/position/counter/layout drift, and persistence through the existing failure diagnostics
writer. Unit tests cover verification timeout/evaluation/malformed-result failures. No real-site
reproduction was performed when adding these diagnostics. The subsequent user-run failure below
provides the first detailed live observation.

User-run diagnostic analysis, Item/Source `25220` (`第38話③`, episode `6ef7cf9906de5`):
metrics run `fe912201adfa42d1922adc51d9fa20cf` failed on 2026-10-11 at the first body slot,
zero saved pages, after 2.925 seconds. The saved evidence is
`output/batch/hanayume/item-25220-source-25220-20261011T112455149880+0900-54c915f4d76c4997b58687d06ac11729/diagnostics/metadata.json`.
The gate was `canvas_generation_changed`: generation 4 -> 6 and writes 8 -> 12 during a
461.6 ms browser proof interval; Python WebP encoding took 336.691 ms. Wrapper and canvas object
identities matched. Before/after selected-row metadata was exactly equal: 828x1329 bitmap,
552x886 displayed canvas, the same wrapper/canvas rectangles, ready/visible flags and classes.
Counter 1/15, seek 15, viewport 1906x986, body slots and wrapper count were unchanged.
Failure-only full RGBA comparison was `equal`. Thus the observed failure is strict invalidation
of the same selected canvas after bitmap reset activity despite identical final pixels; it is
not evidence of a page transition, changed final dimensions, canvas replacement, or a pixel
mismatch. The metric summary recorded zero 403/429/5xx/challenge/CAPTCHA events.

Generation +2 / writes +4 is consistent with width and height being reassigned (including
same-value setters) followed by one drawImage, because each reset adds one generation/write and
drawImage adds two writes. This specific call sequence is a hypothesis, not an observed stack
or operation trace: reset(), dimension-attribute APIs and context lost/restored events can also
increment generation. The reset initiator and transient intermediate pixels remain unknown.
The same Item completed in 11.643 seconds in run `0bd98ee7cb504c3eafd67871edcb7398`, starting
2026-10-11 11:25:28.978 JST, about 34 seconds after the failed candidate started. Neither candidate
used CLI retries. These facts support an initial-render reset/redraw race for this case, without
proving that all older failures have the same cause. This checkpoint changes only the site note;
no implementation, wait/retry policy, tests, or real-site browser operation is changed.

Validation: `tests/unit/test_hanayume_adapter.py` plus
`tests/integration/test_hanayume_adapter_browser.py`: 122 passed, 0 skipped;
`tests/unit/test_hanayume_native_capture.py`: 4 passed, 0 skipped.
`ruff check src tests` and `git diff --check` passed. The pytest runs emitted existing
asyncio event-loop-policy deprecation warnings. Full suite and Research/Live verification were
not run: this change adds site-local failure diagnostics, and synthetic browser tests exercise
the relevant proof gates and actual diagnostics persistence without operating the shared viewer.

## Observed Yona PNG fallback and native dimension limit (2026-10-18)

Read-only inspection of the Hanayume `akatsuki-no-yona` Catalog artifacts found 20 completed
archives containing 595 pages, all PNG at 846x1329. The interrupted next Item/Source `26977`,
episode `b0115b14b2324`, retained 11 pages in its manifest; every page records
`capture_mode=rendered_body_canvas_png`, `reason=native_candidate_missing_or_stale`, and
`source_native=false`. This is the clean rendered-canvas fallback, not a source-sized native
PNG retained after a WebP encoder failure. The output dimensions are the displayed canvas
bitmap dimensions and therefore can change with the Viewer geometry.

A bounded read-only live draw-metadata probe on that same free episode observed full-frame
draws from `HTMLCanvasElement` sources at **960x1508** into **846x1329** target canvases.
Observed draws use the complete source/destination rectangles, identity transform, alpha 1,
`source-over`, and filter `none`. The production observer reports integrity true, no disabled
reason, and zero native candidates. The pre-fix `exactFullFrame` condition required
960x1540 source dimensions, so these 960x1508 draws were excluded before candidate creation.
Later native replay/encoding/dimension checks also assumed 960x1540; changing only the
first condition would not provide support. That fixed dimension contract dates to native
capture commit `202f61a`, preceding the later wrapper-layout correction.

Probe evidence is `output/hanayume-yona-native-draw-26977-20261018.json`. Only metadata was
recorded; no source pixels, native replay equivalence, or alternate-dimension native output
were verified. Mutating requests were blocked; checkout attempts and new resource consumption
were zero. The probe closed only its own shared-CDP Page and did not write the normal Catalog
or existing archives. The new observation explains this episode's absent native candidates;
it is not an all-page source-dimension survey of all 20 archives. The subsequent variable-size
implementation and verification are described below; existing archives remain unchanged.

### Variable native dimensions and strict failure behavior

At the user's request, the source observer now reads actual source dimensions rather than
requiring 960x1540. The source rectangle remains exactly full-frame; destination rectangles follow
the fractional-destination contract below, with the original
identity-transform, context/paint, opacity, episode/slot, generation/write, wrapper identity,
and pixel replay checks. Each source is independent; a spread may contain different sizes.
The immutable snapshot, replay rectangle, pixel-count checks, exported PNG dimensions, Python
decode, lossless WebP encoding, and capture metadata all use that source's dimensions.

Both source and display canvases must have strictly positive integer dimensions no greater
than 4096 per side and at most 4,000,000 pixels. Before snapshot allocation, the observer enforces
eight cached candidates and 12,000,000 cached source pixels (about 48 MB RGBA); overflow latches
failure. Python also validates native dimension limits before decoding the PNG. Existing encoded
image byte limits and bounded capture/encode timeouts remain unchanged. These are resource guards,
not a claim that every image/source/context format is supported.

Native source absence, unsupported dimensions, missing observer, invalid replay/context, stale
candidate, or source readback failure now returns an error without reading/saving the display
canvas. An incomplete native spread cannot produce partial captures or fall back to a rendered
spread. The adapter also rejects legacy/non-native capture results. The terminal error includes
the failed reason and explains that rendered PNG fallback is disabled; failure diagnostics retain
the observed per-slot source dimensions when available. A failure after native encoding still
uses the original strict post-encoding proof and never retries or weakens it. If only lossless
WebP encoding fails, the same verified source PNG may be retained at its original dimensions;
this does not restore the removed rendered-canvas fallback.

No new CLI/config is required. No normal Catalog state, completed status, old ZIP, access rule,
ticket operation, or browser ownership contract changes. Variable-size captures are verified in
synthetic tests and a separate isolated live run; detailed results are recorded below.

Final validation: 236 Hanayume adapter/native Unit and adapter-browser Integration cases passed
(0 failed/skipped; 284 existing deprecation warnings; 79.40s). The full Discovery/Batch browser
file passed 96 cases (0 failed/skipped; 5 warnings; 265.69s), for 332 distinct affected cases.
Six Discovery-to-Batch ZIP and grant-only success/failure cases were additionally rerun after
the final source API-shadow rejection gate (all passed). Ruff (`src tests`) and diff checks pass.
Coverage includes 960x1540, 960x1508, 1200x1600 and 640x480 through complete native capture to END;
mixed-size spreads retain each source size and last-pixel values after the mutable source is
cleared. Unsupported source dimensions stop the real Runner with an empty manifest and no body
files. The reduced-cache-budget test preserves normal drawing while making capture fail closed.
Missing observers, stale/reset/tampered targets, and replay errors now stop rather than render-fallback.
Codec-failure tests still preserve exactly the same original-size source PNG.

Live evidence is `output/hanayume-native-size-live-20261018/report.json`. An isolated direct
Runner run reached END on Yona Item/Source 26977 with 30 native 960x1508 lossless WebP pages;
the ordinary control Source 25326 (`90868f4de278f`) reached END with 12 native 960x1540 pages.
An independent document-start hook copied the source canvas at draw time, outside the production
observer. Its deferred readback matched decoded output RGBA for all 42 pages before advance.
This is decoded source-canvas equality, not original JPEG proof. Both runs used owned new Pages,
blocked mutating requests, had zero checkout attempts, and made no normal Catalog/old archive
writes. The control's first verification script used a nonexistent result `page_count` accessor
after END; its 12 verified pages and END were retained and the count was reconciled from the
existing manifest without another control crawl. After the final source API-shadow gate, a
fresh one-page Yona smoke passed at 960x1508 WebP with the normal strict proof and no consumption;
its evidence is `final-source-guard-smoke.json` in the same directory. The isolated outputs are
retained; the prior 20 completed PNG archives are unchanged and were not automatically reacquired.

### Post-recrawl Yona 764x1200 verification

The user's normal recrawl on 2026-10-18 completed Item/Source 26957, episode `209e25d120624`,
第274話, at END with 30 WebP pages. Read-only inspection of its current ZIP found all 30 at
764x1200. This does not contradict the prior 960x1508 observation on Item/Source 26977,
episode `b0115b14b2324` (a different episode); source dimensions are not work-wide constants.

A bounded direct probe on the completed 26957 episode observed full-frame draws from 764x1200
source canvases into the Viewer's 846x1329 display canvas. Five naturally delivered Viewer JPEG
responses also decoded as 764x1200. Production capture on the first body page returned
`source_canvas_lossless_webp`, `reason=null`, with source/output dimensions both 764x1200.
Thus this observed output preserves the supplied source size; the Viewer is enlarging it for
display, rather than the crawler downscaling a 960x1508 source. The JPEG observations cover the
natural first-page/preload responses, not an independent all-30-page response attribution audit.
No claim of original JPEG byte preservation is made.

Evidence: `output/hanayume-yona-26957-source-dimensions-20261018.json`. Checkout attempts and
new resource consumption were zero; only the owned shared-CDP Page was closed. No production
code, normal Catalog state, or archives were changed by this investigation. Only this note is
updated, so no production test rerun is needed. The per-episode observation must not be used to
force 764x1200 or 960x1508 onto other episodes.

### Preparing existing Yona archives for re-crawl

The shared GUI and CLI scanner skips archived Works. Use `--work-key` for
exact Work scope and `--watchlist` for a separate Watchlist. The current
transactional preparation and recovery are described in [Core](00_core.md).

`scripts/prepare_recrawl.py` now has an explicit Hanayume archive policy: WebP is preferred,
PNG is the fallback format. This labels formats, not pixel fidelity; native-size codec-fallback
PNGs also match, so use the dry-run before applying. For the known resized Yona archives,
`python scripts/prepare_recrawl.py --site hanayume --work "暁のヨナ" --catalog catalog.sqlite
--ignore-missing` selects completed Items for that exact site/title. The 2026-10-18 real
dry-run found 20 candidates (Items 26957–26976), all FALLBACK_INCLUDED, with zero preferred,
unexpected, broken, missing, or ambiguous artifacts. Its report is
`output/hanayume-yona-recrawl-dry-run-20261018.txt`; no real apply was performed.

Adding `--apply` moves each selected ZIP to `output/reimport-backup/<timestamp>/`, updates its
Artifact locator, and marks the Item pending. Work/key deletion can stage the recorded ZIP
from this backup root. If the recorded backup is absent, its preview shows a warning and can
remove the stale Catalog record during the selected deletion. Prior runs/artifacts and source/work access state
are retained. Merely resetting status would leave the existing ZIP at its destination and can
cause a packaging name collision. Normal Batch, without `--grant-only`, performs the later
recrawl. Its `--site hanayume` scope includes other pending Hanayume Items; `--work` is supported
by this preparation script only. This statement describes the historical
pre-v7 preparation helper: current Batch requires an explicit matching
Watchlist and uses Catalog acquisition flags automatically reflected by
Discovery. Scope-sync is optional; target enabled controls Discovery only.

Changed files for preparation support: `scripts/prepare_recrawl.py`, its existing Unit tests,
and the Core/site notes. All 24 preparation tests passed, zero skipped, plus Ruff on the script
and tests. Synthetic apply covers Hanayume backup/locator/pending behavior and byte preservation.
No browser/Live/full-suite rerun is needed for the static policy addition; existing capture code
is unchanged by this preparation support.

Full repository and Research/Probe helper suites were not run: this change is confined to
Hanayume production capture and its synthetic fixtures. No newly consuming ticket run was needed;
the existing grant-only/access behavior is covered by the browser tests without live consumption.

## Initial body-canvas quiet wait (2026-10-11)

After rewind, ordinary-layout initialization waits at counter 1 / body slot 1; top-empty
initialization first performs its existing intro seek, then waits at counter 3 / body slots 2/3.
These first-body readiness waits now require 1000 ms of unchanged selected-canvas state, sampled
every 100 ms, with a separate 5000 ms deadline including observation calls. Native-observer
generation/write counts and ephemeral wrapper/canvas IDs join the existing counter, seek,
active/ready/body layout, plus selected-row bitmap dimensions, classes, geometry and viewport.
Any observed change restarts the quiet interval. The strict parser still rejects UNKNOWN/layout
drift; persistent rendering/loading times out rather than capturing or navigating past it.

Sampling is metadata-only: it does not encode, hash, read pixels, delete source candidates, or
create native proofs. Node identity tracking uses a WeakMap; only selected rows are returned.
If the source observer is unavailable or fails its integrity check, initialization can complete
the quiet interval using visible metadata only, but capture fails closed without rendered PNG. Diagnostics
mark this distinction with `adapter_debug.initial_canvas_settle.canvas_tracking=false`.
The settle diagnostic also records status, quiet/timeout/elapsed milliseconds and the final
selected-row generation/write/identity sample. Successful tracked waits use `canvas_tracking=true`.
These fields carry no pixels or credentials and require no new CLI option.

Only the first body capture gets this extended quiet wait. Ordinary page-turn pacing/readiness,
native source attribution, WebP/PNG encoding, post-encoding proof, ordered page coverage and END
are unchanged. A reset during later native encoding still stops with the existing detailed error;
no automatic capture retry or acceptance of stale/same-pixel proof is added. This is mitigation
based on the observed initial-reset race, not a guarantee against arbitrarily late initialization.

Synthetic browser tests reproduce a late same-pixel bitmap reset for ordinary and top-empty
layouts, require a fresh quiet interval and verified native capture, and reject continuous resets
at the deadline. Observer-missing capture now stops without a rendered-PNG fallback. Existing post-encode
generation/write/identity/layout/position failure tests continue to require rejection.
Validation: affected Adapter/native-capture Unit tests passed (45); Adapter browser Integration
passed (87), totaling 132 unique cases with zero skips. The new stalled-observation Unit test
also proves the initial quiet deadline bounds the observation itself. Ruff and diff checks passed;
existing asyncio deprecation warnings remain. Before the main merge, the standard full suite
was run in an isolated merged worktree containing both Hanayume and main's existing Piccoma
changes: 2214 passed, 0 skipped, 587.26 seconds. Ruff and the complete staged diff check passed.
Two pre-existing trailing blank lines in runbook Markdown were removed during that diff check;
no runbook behavior changed. No separate Research/Live probes were added for this merge.
No new live run is performed while the user's two existing Batch processes are active; the shared
browser remains untouched. Live reduction in failure frequency needs subsequent user runs.
Source changes are limited to Hanayume Adapter/native observer, their Unit/Integration tests,
README and this site note; the shared Core note is unchanged because Core behavior is unchanged.

## R5 bounded readiness handling (independent review PASS; final E2E PASS)

On an exact canonical series route with a structurally valid listing, authentication polling waits at 150 ms intervals for at most five seconds for the complete positive marker set. The route and listing are revalidated on every poll. Deadline means authentication was not proven and exact `今なら無料` remains unknown; it is not treated as proof of logout. Viewer initialization waits up to five seconds for the known unique current/total counter nodes to contain text before the first strict observation; duplicates or malformed nonempty values still fail closed.
The probe `output/hanayume_experiment/tester/runs/r5-auth-preflight-20261010T225759Z-d73d76a9/probe_report.json` observed the positive marker set at 150 ms after an initially absent snapshot. `r5-auth-preflight-20261010T225635Z-7417bdd0/probe_report.json` recorded successful auth preflight followed by a missing Viewer counter. The counter's delayed transition itself was not directly observed; delayed and never-present cases are covered by synthetic fixtures. Final E2E passed after these bounded readiness checks.

## R4 public-list correction (independent review PASS)

Discovery recognizes the observed `pageSeries` ancestry on the canonical work route and the separate episode route `pageEpisode` ancestor > `series.mode-ep` child (without `data-e2e`). It reads rows only from the unique direct public `epList`; rows are descendants inside the observed `.series-eplist-default.has-store-item.mode-last` child, so readiness waits for rows beneath the root rather than direct root children. A directly scoped `epListUser` history sibling is ignored for enumeration, while overlapping row labels are compared; only the exact authenticated active manual-grant row may have a different public/history badge. Other conflicts and unknown/nested/duplicate roots fail closed. Runtime preflight applies the same public-root rule. Complete range validation, row uniqueness, global positions, and buffering are unchanged.

## R2 reviewer correction checkpoint (independent local review PASS; final all-page native E2E PASS)

The episode entry check requires the unique public `epList` directly under `.series-eplist-main` in the verified `pageEpisode > series.mode-ep > wrapper > main` ancestry. It permits only the observed direct `epListUser` sibling, checks overlapping copies for identical labels, and rejects unknown target-like copies, duplicate roots, unknown roots, and nested branches. Native proof records the exact episode pathname at draw time and checks saved Canvas context/transform APIs and paint descriptors. Native source copies are made at draw time; readback/replay/encoding occur only after selection. A native proof exception or miss uses clean rendered PNG for the whole spread; an unreadable selected rendered canvas fails closed. Only one proof is outstanding, and selected-slot cleanup preserves future preloads. The R1 focused replay/readback ran synchronously inside the draw wrapper; it did not demonstrate deferred replay.

R2 independent local review passed BLOCKING 0 (109 tests, 0 skipped; Ruff/diff PASS). The final E2E verified 134/134 native 960x1540 source-canvas pages with exact independent RGBA matches and no rendered fallback. The earlier R1 synchronous replay control did not prove deferred replay; the production and final independent draw-time audit did.

## Batch policy and execution

`HanayumeSitePolicy` admits available `free` sources as direct, available `quota` sources with a future `access_granted_until` as non-consuming direct, and other eligible `quota` sources as one `work_ticket` candidate scoped to `work` with `quota_limit=1` and `after_observed_consumption`. It declares the same resource for grant-only. The local work-ticket recovery check is at least 23 hours; caller configuration may lengthen it but cannot shorten it. Batch uses only the selected Catalog episode URL and validates the exact work/episode, target-local hydrated `epListUser` root, native eligibility, and unique enabled free-reading control under the observed central charge ancestry. Preview rows require unique canonical episode links and exactly one title each; WF/IF icon counts remain diagnostic only and are not identity or access evidence. Read-only observations showed non-target rows without either icon, a target blank row with both, and a target read row with neither account-row icon while the public copy had both. Target identity, target-specific classes/rental state, native identity/access, and the scoped control remain independently validated. After the isolated 9a failure-before-click exposed the unsupported icon requirement, the icon-only predicate was removed; focused synthetic verification passed 77 adapter Unit cases, 22 ticket-selected Adapter browser cases (87 intentionally deselected), and 48 ticket-selected Discovery/Batch browser cases (41 intentionally deselected), all with zero skips. Three supplementary absent-preview denial cases passed with zero skips. Independent review passed; no live click was performed for this correction. Ordinarily the target account-preview row is present and must show a known blank/read state. The exact observed ungranted account classes `mode-current mode-store-item-blank` and `mode-current mode-store-item-start` are both accepted only with zero rental markers; the `store-item-start` class alone does not prove an active grant. A false `waitAndFree` current row may have `timeRemainingInSeconds=null`; a strict positive integer is required only for active-grant proof. A read-only probe of 1d107 confirmed this exact row shape, and the two-class predicate passed independent review at checkpoint `467dc69a1ca093ac07e6024b5bddb6575d6cf24c`. The exact history-only `mode-current mode-read mode-store-item-blank series-eplist-item` row without a rental marker is also ungranted; `mode-read` alone does not prove current access. If both unique, nonempty public and account previews are structurally valid but omit the selected episode, the same-page exact `/api/episodes/<episode-id>` response must match `episode.id`, `episode.series.id`, and `episode.access.episodeId` to the selected Catalog work/episode, with strictly typed `hasAccess`, `accessType`, and bounded `timeRemainingInSeconds`. This exact current-episode proof is required to establish an ungranted prestate in both the initial and final pre-click snapshots when the target is absent; a series-level false row alone cannot authorize a click. Duplicate/malformed rows, another `mode-current` row, and any present contradiction still fail closed. The exact visible/enabled free-reading control remains mandatory before one click.

The CLI prints the policy-owned next check time for both normal quota and grant-only local cooldown SKIPs when `grant_only_retry_at()` supplies one. If the hook is absent or returns `None`, the output remains reason-only; metrics still record the local skip reason without a retry timestamp. These Catalog-only skips do not open a Page or wait.

Native consumption confirmation requires a same-page checkout `POST /api/checkout/rental` HTTP 200 after the attempted click plus fresh exact native grant evidence. A fresh current-episode `waitAndFree` transition from `hasAccess=false` to `true`, with positive bounded remaining time and all three current endpoint IDs matching the Catalog work/episode, latches `AccessConsumption` before post-action account-list DOM validation. A later account-list, Viewer, capture, or packaging failure cannot erase that confirmed consumption. If a later-started exact series response includes the target, it must also report active `waitAndFree`; expiry is the earlier of the current and series request-start plus `remainingSeconds - 1` values. A newer parsed series denial, paid/unknown target state, duplicate target row, or identity conflict blocks the latch; a later series snapshot that simply omits the target is not a denial. When no fresh current positive proof is available, the existing stricter series-positive response plus exact `mode-read`/rental-history path remains supported. That read row accepts the observed `mode-store-item-start` or `mode-store-item-blank` class only with one rental-expiry marker; a blank row without that marker cannot establish a grant. If the natural current response is missing or the newest native state still explicitly reports `hasAccess=false`, the same Page may make at most two exact read-only GETs within one attempt-scoped five-second recovery deadline. The budget does not reset on exception-path reentry; no navigation or ticket retry occurs. Confirmation time anchors the 23-hour work cooldown. The source grant uses conservative native expiry, capped by policy fallback at confirmation plus 72 hours. An invalid native expiry does not erase confirmed consumption: the generic executor records the policy fallback when possible, then reports the metadata error. Normal Batch continues in the same Page through Viewer capture, END, and ZIP; grant-only validates same-page Viewer readiness with zero CONTENT page captures, zero ZIP, and no completion. A failing candidate may still emit a generic UI screenshot diagnostic. A configured direct candidate fails closed on the exact observed central Work Ticket/login gate during initialization and again at each Viewer CONTENT state, before capture; ordinary free direct and anonymous free paths remain supported. Manual Discovery grants remain target-local and do not invent work cooldowns. Unknown, paid, owned, and rental remain ineligible. No Catalog schema or site-specific Core branch was added; `AccessConsumption` carries an optional generic native expiry. For identity-bound configured Batch, `configure_run` installs a Page route guard before the selected episode `goto`; manual entry and Discovery are unaffected. It passes the exact selected canonical episode document and selected-page RSC, and leaves API/static/image content routes outside guarded `/episodes/*` and `/series/*` families untouched. It aborts only a known nonselected route-data request matching the observed HTTPS/allowed-host, no-userinfo/default-port, GET, single nonempty `_rsc`, `rsc: 1`, `fetch`/`other`, optional `next-router-prefetch: 1` shape and a 13-lowercase-hex episode/work path with an observed range-number or `old` suffix. This conservative signature identifies route data but does not claim every such request is a Next prefetch. Unknown IDs/suffixes, malformed signatures, off-target documents, non-GET requests, or other unrecognized episode/work routes are aborted and latch fatal before ticket click/capture. A response from any off-target episode/work route increments a distinct escaped-response counter and latches fatal. Audit metadata contains only counters and a fixed reason code; it omits request URLs/query values. Stage 5ca6372 live serial validation used the already-granted `49b7e11049871` (30 PNG pages, 925x1329) and free `8c6` work (VP8L); both reached END and passed ZIP audit, with zero checkout and no work quota consumption. Page A closed before Page B opened. Two observed off-target RSC attempts in that run were blocked with Chromium's default `ERR_FAILED`; the explicit `blockedbyclient` error code is covered by synthetic tests, which report `net::ERR_BLOCKED_BY_CLIENT.Inspector` and zero off-target responses. The bounded post-commit live error-code re-audit passed with zero off-target responses; no additional ticket was used for that audit. The later 9a grant-only live check confirmed ticket use. The initial 0699 normal Batch observed checkout HTTP 200 and current-episode false-to-true native access but did not persist consumption in the then-current adapter; the native-first correction later passed independent review and the 342-case affected suite. Full/incremental Discovery and normal direct Batch on the already-granted 0699 source then passed without reconsumption. The separate 1d107 quota candidate stopped before click: source-order review places its UnknownPageStateError before exact-control validation and before `_ticket_click_attempted`; the exact native response reported matching IDs and `hasAccess=false/accessType=waitAndFree`, for which null remaining seconds is valid ungranted state. Offline HTML and a bounded read-only probe found the exact account/public target row as `mode-current mode-store-item-start` with no rental marker. Checkout/read POSTs were 0; the original Tester unresolved label is superseded by source-order adjudication. The targeted two-class recognition change passed 103 unit/browser tests and independent review; the final normal consuming Batch passed Tester and independent Reviewer audit with one checkout, fresh current-episode native grant, source/work persistence, END, and a verified 30-page PNG ZIP. Cumulative confirmed live ticket use is 4.


The document-start source observer copies an opaque sRGB/unorm8 full-frame canvas at its actual bounded dimensions. The cache holds at most eight candidates and 12,000,000 source pixels (about 48 MB RGBA). Exact target, wrapper/slot, generation/write/dimensions, safe geometry/context, and same-episode provenance must remain valid. Validated native pixels are encoded as strict single-chunk VP8L lossless WebP method 4 only after full RGBA round-trip validation; encoder failure returns the same verified source PNG at the same dimensions. Missing, over-limit, or unsafe native proof stops capture without rendered PNG. The historical final run verified 134 pages at 960x1540 with independent RGBA equality; the variable-size live run described above adds a separate 960x1508 case. This is decoded source-canvas fidelity, not original JPEG bytes or tile reconstruction.

Phase 03 verification: the affected unit suite passed 370 tests with 0 skips. The full
Hanayume Discovery/Viewer browser group completed with 166 passed, 1 failed, and 0 skipped. Its one failure was in the
existing `same-width-attribute` rendered-PNG fallback case. Its test-only default
initial-canvas settle deadline was 800ms and expired with about 6 microseconds left
before `Page.evaluate` under the broad run. That fixture default is now 2000ms;
production capture proof and deadlines are unchanged. The exact fallback case and
four explicit settle variants passed 5/5 after this adjustment. The seven focused
ticket/gate cases passed 7/7. Selected ComicDAYS/Zeblack browser tests previously
passed 242/242. `ruff check src tests` and `git diff --check` pass; no test was
skipped or deselected. The formal Phase 03 Reviewer result is PASS / BLOCKING 0.
The Lead full-suite run on the pre-guard source snapshot `1256d3b` completed with
3718 passed, 2 failed, 0 skipped/deselected, 4737 warnings, and 1581.78s. The
failures were a Kadocomi synthetic redirect fixture denied by the environment and a
Younganimal rendered-PNG case that ended after seven saved files with a generic
fallback error. The Kadocomi test-only fixture/validator follow-up passed its focused
selection (6 passed, 227 intentionally deselected); the exact Younganimal case passed
an isolated timing trace, which did not establish the original cause. No production
change was made for either site.

The first broad changed-source Hanayume browser run had 237 passed and two failures
in fixture Discovery setup for logged-out targets. Exact isolated reruns passed; the
failure cause was not preserved. A separate fake-clock/FakePage test then proved a
deadline-boundary inconsistency in the auth observation helper: its inner timeout at
or after the total auth deadline was reported as incomplete rather than unauthenticated
unknown. This controlled bug reproduction is not proof that it caused those earlier
failures. The minimal site-local fix preserves exact route validation and returns
unauthenticated only when the total deadline has expired. Four new unit contracts
cover deadline expiry, an earlier observation timeout, route drift at timeout, and
cancellation. The auth-focused family passed 16 tests (110 intentionally deselected).

Final affected Hanayume suite (unit adapter + unit Discovery + both browser files)
passed 281 tests, with zero skips/deselections, 225 pytest-asyncio deprecation
warnings, in 263.35s. The temporary ignored diagnostic recorded expected malformed /
incomplete fixture cases; neither of the prior failed nodes emitted an exception or
incomplete Discovery result on this final run. This does not explain the earlier
failures. Route-guard selected tests passed 22 (119 intentionally deselected), and
independent route-guard unit validation passed 27. The two initial full-suite failures
remain recorded above; no full-suite rerun was performed on the changed source.
The post-change route-audit command
`.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp=.p6 tests/unit/test_hanayume_adapter.py tests/integration/test_hanayume_discovery_browser.py -k "batch_route_handler_passes_selected_and_blocks_unknown or batch_route_signature or discovery_to_batch_zip_completes_only_eligible_candidate or batch_route_guard_fails_closed_before_ticket_or_capture"`
passed 32 tests, with 120 intentionally deselected, zero skipped, 95 pytest-asyncio
deprecation warnings, in 15.71s. Its browser family observed four blocked off-target
requests as `net::ERR_BLOCKED_BY_CLIENT.Inspector` and zero off-target responses.
`ruff check src tests` and `git diff --check` both passed after this documentation
synchronization. The only confirmed ticket remains the Phase 01 authorized grant on
`49b7e11049871` / Work `34bf61d51ebc3`; no tickets were used in Phase 03/04 follow-ups.
The bounded post-commit live error-code audit passed with zero off-target responses.
The independent review of the current-episode fallback fix passed with zero blockers. The fixture-only delayed-body correction passed its focused family and the five-file affected suite (333 passed, 0 failed, 0 skipped/deselected; 306 pytest-asyncio warnings; 459.91s) before the preview-icon correction. The later icon fix passed its selected Unit/browser tests and three supplemental denial cases. Live grant-only on `9a2b14d706281` confirmed a second ticket use. The following normal quota Batch on `06994043345b1` confirmed a third site ticket use through checkout HTTP 200 plus a fresh exact current-episode `false → true` access transition, but the adapter reported unconfirmed consumption and persisted neither source grant nor work quota state; the Item stayed pending and no artifact was produced. Offline review of that trace is pending. Do not retry or spend another ticket. Current CLI output work does not change adapter confirmation behavior. Exact debit and recovery counters remain unknown.

## R9 configured Batch live verification

The configured direct-entry target `aca2240729bd0` completed 10 pages at END. Its isolated artifact audit passed for a 7,161,994-byte ZIP containing 10 960x1540 single-chunk VP8L WebP pages (SHA-256 `69e1ff1fcd1bc460e3ab76d28289454cd2432e74c9b23d25f74b35baa37232c9`). Batch metrics counted 260 requests (257 HTTP 200, 3 HTTP 204), one canonical episode document request, zero series/range document requests, and zero 403/429/5xx, challenge/CAPTCHA aggregate events, or retries. Independent source-canvas RGBA equality was not measured.

A separate normal-control run used standard full-mode Discovery with one isolated Watchlist entry, created one source in a new isolated Catalog, and then ran standard Batch. The `90868f4de278f` item completed at END with 12 pages, zero quota-resource rows, and one present 7,256,143-byte ZIP. Read-only artifact audit passed ZIP CRC/order/member hashes and archive hash/size checks; all 12 members are 960x1540 VP8L WebP. Batch document metrics counted one canonical episode document and zero series document requests. There was one HTTP 502 from a relevant non-document Hanayume episode resource; the run completed with zero retries and no 403/429 or aggregate challenge/CAPTCHA events. Independent visual review of first/middle/last samples passed. The report and sample images are in `output/hanayume_experiment/tester/runs/r9-control-diagnostic-20261011T015208Z/`.

The control CLI emitted a new metrics file at `output/metrics/20261011T105245520580+0900-hanayume-normal-2b28c7b9cef6484db24baf49b8aeec01.jsonl` despite isolated Catalog/output arguments; it was left untouched. The initial control attempt failed at Discovery with a generic report and no per-target logs; its cause is unknown, no Batch ran, and the later successful attempt does not establish the cause. R9 code/test and manual-preview evidence are recorded in `runbooks/hanayume-free/PROGRESS.md`. These two new R9 cases do not expand the separate historical 134/134 independent RGBA proof.

## Verification and limits

R4 route-specific public-root correction passed independent review and a fresh full Discovery validated 296 rows. R5 readiness corrections passed 264 affected tests (0 skipped; 333 deprecation warnings), independent review, and full `ruff check src tests`. The initial logged-in Batch preflight stopped before capture because positive auth markers were not yet present; the R5 probe later observed them at 150 ms, and the final E2E completed all four candidates. The full suite was not rerun after later site-local changes; its earlier 2,037-pass result is historical.

The logged-in one-episode Viewer pilot evidence is `output/hanayume_experiment/tester/login-nowfree-metadata-20261010T210447Z-86b4f281.json`; it records a ready 1/17 viewer for one exact `今なら無料` target at 828x1329, with no ticket/purchase/quota action. The later `output/hanayume_experiment/tester/r3-auth-marker-20261010T214015Z-6fc6ccb8.json` supports the series auth-marker check only and has no viewer-entry result. Neither report proves all-page capture or a logged-in Batch artifact. Full-work 296-row, three-episode rendered-PNG E2E remains historical and does not verify R2 native WebP output.

## Final live E2E (2026-10-11; Tester PASS / BLOCKING 0)

Final run 20261010T231618Z-a02345e9 performed fresh standard Discovery, validated all 296 rows, applied the standard inclusive Watchlist scope, synchronized four records into a new isolated Catalog, and ran standard Batch for these four candidates. No Catalog backup was reused. The full-work observation had 296 unique IDs and contiguous global positions 1-296: 3 exact `無料` and 293 exact `今なら無料`. The fresh authenticated attempt classified all as free; the four scoped records were selected latest-first.
The four selected episodes were `90868f4de278f` (12 pages), `2ec9c6b024ee0` (50), `9202b052ad237` (40), and `8c6f15923caa0` (32). All reached END and completed their Catalog items. The four ZIP artifacts passed CRC, Manifest order, member-count, and SHA-256 checks; all four are present.
All 134 body pages are 960x1540 original source-canvas pixels encoded as single-chunk VP8L lossless WebP. An independent document-start hook copied the source canvas at draw time; deferred RGBA readback matched all 134 output pages exactly before advance. Rendered fallback count was zero. Tester visual review passed 12 first/middle/final samples. Access metrics recorded 2,426 requests, zero 403/429/challenge/CAPTCHA events, and CLI-reported retries 0. Quota-resource count remained zero and quota/grant state remained unchanged.
The prior 122-page logged-out PNG run remains historical fallback evidence, not native proof. The initial discovery/preflight failures and an ignored Tester slot-attribution mismatch are recorded in `runbooks/hanayume-free/PROGRESS.md`; each was followed by a bounded fix or evidence correction before the final passing run.
Limits: no original JPEG bytes or DCT coefficient reconstruction is claimed. The observed display canvas was 828x1329 (CSS 552x886, DPR 1.5); native capture avoids that resize. The tested 385px tile height rejected the specific MCU-8 DCT permutation. The historical rendered-PNG fallback has since been removed; current variable-size capture requires verified native proof or stops. A ready Viewer overlapping a login/paid-entry dialog and universal overlay detection remain unverified.
Final independent review PASS / BLOCKING 0.

## R7 leading-empty failure evidence (historical cause checkpoint; implementation is described below)

The later user Batch failure for item/source `25036` maps to episode `c8904d8e3f912` in work `1f9f5b0d4cd52`. Three saved diagnostic directories under `output/batch/hanayume/item-25036-source-25036-*` have sibling `diagnostics/page.html` snapshots showing the same initial state: counter `1/17`, 18 wrappers, and wrapper slot 1 with classes `-cv-page mode-empty`, no canvas, and a 946x886 inline box. The sibling `diagnostics/metadata.json` files record `captured_body_slots=0` and `body_total=null`; they do not contain the wrapper/class snapshot. The error is `Hanayume body slot has an unknown state class`. The parser treats indices 1 through 12 as body slots and rejects `mode-empty` before active/ready checks. The saved screenshot visibly identifies a top empty lead-in (“次のページから始まります”) beside a volume-promotion panel.

A single guarded metadata-only probe passed the existing same-work free preflight: the exact target row was `今なら無料` and authentication was verified on the canonical series listing. No reader control, capture, image readback, purchase, quota, ticket, or grant action occurred. Snapshots were scheduled at offsets 0, 150, 500, 1500, and 3000 ms; actual elapsed offsets were 0, 182, 548, 1534, and 3032 ms. Slot 1 remained `mode-empty`, had no canvas, and was centered in the viewport throughout; the viewer retained `mode-first-page` and `mode-has-top-emptypage`. Slots 2 and 3 changed from offscreen `mode-loading mode-req-render` placeholders to offscreen `mode-loaded mode-rendered` canvases (828x1329) by actual elapsed 548 ms. This is bounded evidence of a stable empty lead-in for this episode, not a claim that every `mode-empty` slot has the same role.

The live seek property was min 1, max 17, step 2, value 17 while the counter was 1/17; the saved HTML `value` attribute was 1. The strict viewer parser still stops at slot 1 before capture or END. No general skip or body-count adjustment is justified without proving the page-to-counter mapping and terminal coverage. The previous four-episode/134-page PASS applies only to those verified targets/layouts and does not cover this episode.

Evidence: `output/hanayume_experiment/tester/runs/r7-first-slot-20261011T000424Z-fd0e6310/probe_report.json` and the ignored probe `output/hanayume_experiment/tester/r7_first_slot_metadata_probe.py`. The user Batch metrics contained 445 requests (443 HTTP 200, 2 HTTP 204), one failed candidate, and CLI retry count 0; the probe observed no 403/429/challenge/CAPTCHA. At this checkpoint no production or test files had changed; R8 below supersedes the no-fix status.

## Fractional destination draw dimensions (2026-10-19)

User metrics run `ad9622c2079f48ba8846a8767001dc33` failed for Item/Source 27945,
episode `a087973196a9d` (`第10翼②`), before saving a page. Its failure metadata records
ready physical slots 2/3, native sources 960x1364 (inside the supported bounds), display bitmaps
934x1329, and `native_candidate_missing_or_stale`. The one-second initial quiet interval completed;
the metrics have zero HTTP 403/429/5xx, challenge, CAPTCHA, or retry events.

The bounded shared-CDP draw probe `output/hanayume-draw-probe-20261019/report.json` reproduced
the failure. Its observed drawImage rectangle is `[0,0,960,1364,0,0,934.5,1329]` into a
934x1329 target, with identity transform, alpha 1, source-over, no filter/shadow/clip, and
sRGB/unorm8 source/target contexts. The former integer-only, exact-target-size rectangle check
excluded this draw before snapshot creation. This is a distinct cause from the historical
initial-reset race and fixed-source-dimension failures above.

The observer now accepts finite destination width/height only when their floors equal the
positive, bounded target bitmap dimensions. This permits the observed subpixel overhang but
rejects underfill, a whole-pixel overhang, source crops, nonzero origins, and nonfinite sizes.
Source dimensions and the entire source rectangle remain exact. Each candidate retains all
eight actual draw arguments. Replay uses them unchanged rather than substituting integer target
dimensions, preserving exact full-display RGBA comparison. Native opacity, immutable draw-time
snapshot, paint/context, episode/slot, generation/write, cache/memory bounds, all-or-none spread,
post-encoding proof, and no-rendered-fallback rules remain in force. Output remains native-size
lossless WebP, or the same verified native PNG on codec failure. No CLI/config change is needed.

Live evidence: `output/hanayume-fractional-live-20261019/report.json`, generated by the adjacent
ignored Python verification script. A direct Runner run on the affected active grant reached
END with nine 960x1364 lossless WebP pages; ordinary free control Source 25326,
episode `90868f4de278f`, reached END with twelve 960x1540 lossless WebP pages. A separate
document-start draw hook copied the full source before production observation; all 21 decoded
outputs matched those independent snapshots in every RGBA byte before advance. This proves
decoded source-canvas equality, not original JPEG byte preservation. Both Pages blocked mutating
requests, attempted zero checkout requests, and reported no resource consumption. Only owned
Pages were closed. The normal Catalog, Item status, and existing archives were not written.
This verification used Runner; standard Batch orchestration and packaging were not rerun live.

Synthetic browser coverage uses patterned mutable sources to check fractional width, height,
and combined subpixel overhangs, native dimensions, and exact source RGBA after the source is
cleared. Negative cases retain strict failure for underfill, whole-pixel overhang, crop, offset,
and nonfinite geometry. The complete affected suite passed 244 cases, 0 failed/skipped/deselected
(284 existing pytest-asyncio deprecation warnings; 91.02 seconds):
`tests/unit/test_hanayume_adapter.py`, `tests/unit/test_hanayume_native_capture.py`, and
`tests/integration/test_hanayume_adapter_browser.py`. Command: `.venv/Scripts/python.exe -m pytest
-q -p no:cacheprovider --basetemp output/hanayume-fractional-pytest-20261019 <the three files>`.
The initial run had nine tmp_path setup errors because the default
`AppData/Local/Temp/pytest-of-kensu` directory was inaccessible; the explicit isolated workspace
base temp resolved them without fixture or production changes. The first focused geometry run
passed 8 cases (124 unrelated cases deselected). `ruff check src tests` and changed-file
`git diff --check` passed. The full repository suite and Research/Probe helper tests were not
run because the production change is limited to Hanayume draw geometry/replay, with its complete
adapter/native Unit and browser-backed Integration contracts covered. Shared Core, Discovery,
Batch orchestration, access policy, and their notes are unchanged.

## R8 top-empty layout implementation (implementation review PASS / BLOCKING 0; artifact audit PASS / BLOCKING 0)

The bounded mapping probe `output/hanayume_experiment/tester/runs/r8-topempty-mapping-20261011T001336Z-a1f9f190/probe_report.json` used one fresh exact-target/authenticated preflight and metadata-only observations. At counter 1/17, the viewer had `mode-has-top-emptypage` and `mode-first-page`; slot 1 was exactly `-cv-page mode-empty`, centered, and canvas-free. The top-empty marker remained present at counters 1 through 17; `mode-first-page` appeared only at counter 1 and the terminal marker only at 17. The public seek property was 17 at counter 1; eight ordinary step-2 seek changes reached counters 3 through 17. Body candidates 2 through 12 were active and ready exactly once across counters 3 through 13; counter 15 showed promotional slots and counter 17 showed the known terminal tail. No pixels or image bytes were read. The probe observed no 403/429/challenge/CAPTCHA.

Production derives and freezes an explicit physical `body_slots` tuple using `last_slot = wrapper_count - 1` and the exact validated CI position: normal layout starts at 1; the narrowly flagged layout starts at 2; both end immediately before CI. The physical tail must be exactly CI, two or three PR wrappers, good, last. For two PR wrappers the final body slot remains `last_slot-5`; for three it is `last_slot-6`. Both Python and native collection/post-encoding proof enforce this tail. For the R8 layouts `last_slot == total`, so their bounds and identity numbering remain unchanged. It accepts the leading blank only with the exact viewer flag, exact slot-1 class set, and zero canvas; `mode-first-page` is required for the initial counter-1 intro, followed by one public seek to the ready counter-3 spread. Capture identity, sequential body coverage, END, and native proof use physical slots. Synthetic browser tests cover top-empty success, missing first marker, failed initial seek, interior empty state, layout drift before/after native encoding, missing spread side, and premature END. Two R8 standard CLI E2E cases passed; see the R8 live verification below and the newer wrapper-variant verification above.

### Three-PR tail correction (2026-10-21)

Source 36494, episode `3a165f3a11574` (`おまけ.鍵とお嬢`), failed before
capture with `Hanayume body slot has an unknown state class`. Its saved
diagnostic has 11 counters and 11 wrappers: top PR 0, exact flagged blank 1,
body 2–4, CI 5, PR 6–8, good 9, last 10. The previous fixed five-slot tail
misclassified CI 5 as body. This was a viewer layout issue, independent of
Discovery access classification and recrawl Item status.

The adapter now recognizes the exact CI marker at either observed tail
position, validates the entire two/three-PR suffix, and derives body slots
before CI. It does not skip arbitrary PR/empty/unknown body slots. Native
capture uses the same bound at collection and after encoding. Sequential
coverage, frozen body slots, empty-lead-in proof, active spread checks,
no rendered fallback, and full-coverage END remain required. No configuration,
CLI, output format, shared Core, Discovery, or Batch policy change is needed.

Live verification used the shared CDP BrowserSession with serial owned Pages
and first-party mutations blocked. The affected episode saved exactly three
960x1508 WebP pages (body 2–4) at END. Ordinary two-PR control Source 25326,
episode `90868f4de278f`, saved twelve 960x1540 WebP pages at END. Both isolated
ZIPs passed CRC, manifest order/member count, and full image decode checks.
Checkout attempts were zero and adapter consumption was false. Read/readCompleted
and mission POSTs were blocked. Normal Catalog access was read only, so the
pending Item and normal archive were not updated. Evidence and the adjacent
verification script: `output/hanayume-tail-live-20261021/report.json`. This
was Runner plus standard packaging; normal Batch orchestration was not rerun.
Independent source-canvas RGBA comparison was not measured in this live run.

Regression coverage extends the existing top-empty parser/capture-to-END and
post-encoding drift tests for the observed three-PR shape. Additional parser
cases reject changed body/CI/each PR/good/last classes. The focused 20-case
Unit/Integration run passed with zero skips. The complete affected suite
(`tests/unit/test_hanayume_adapter.py`, `tests/unit/test_hanayume_native_capture.py`,
`tests/integration/test_hanayume_adapter_browser.py`) passed 255 tests,
0 failed/skipped/deselected, 284 existing pytest-asyncio deprecation warnings,
100.00 seconds. Command: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider
--basetemp output/hanayume-tail-affected-r2-20261021 <the three files>`.
The first affected run passed 253 and failed two existing 0.4-second initialization
timing assertions (actual 0.494/0.465 seconds); the expected immediate exceptions
were correct. Both passed an isolated rerun, then the entire suite passed
without changes to production timeouts or test timing limits. The initial new
fixture had a stale seek maximum of 9 for the 11-counter variant; correcting
the fixture resolved that focused failure. `ruff check src tests` and changed-file
`git diff --check` passed. Full repository and Research/Probe suites were not
run because only Hanayume viewer/native layout changed; relevant browser
Integration and bounded live verification were completed. No shared/site-other
note update is needed.

R8 post-fix standard CLI E2E and independent artifact audit (2026-10-11)

The Tester summary is `output/hanayume_experiment/tester/runs/r8-standard-summary-20261011T003109Z-1e6a033f/tester_report.json`. Two separate isolated Catalogs each ran fresh standard Discovery for one Watchlist target and standard CLI Batch with `--limit 1`; no Catalog backup, user Catalog, in-process observer, timing hook, or CLI retry was used. Case artifacts are under `r8-standard-topempty-20261011T002945Z-f731eae9/` and `r8-standard-ordinary-20261011T003026Z-ba275b57/`.

Episode `c8904d8e3f912` completed 11 physical body pages; ordinary-layout control `90868f4de278f` completed 12. Both runs reached END, succeeded, completed their isolated Catalog Items, and produced present ZIP Artifacts with verified CRC, member order, member hashes/sizes, and whole-ZIP hash/size. Read-only SQLite audit passed. All 23 output members were 960x1540 single-chunk VP8L lossless WebP. Six independent visual samples (first/middle/final for both episodes) passed. The standard capture gate completed, but `capture_mode` was not persisted and the Tester did not independently compare source-canvas RGBA for these 23 pages; exact source-pixel equality is therefore not claimed here. This differs from the prior 134-page E2E, which had independent RGBA proof.

The two metric summaries recorded 610 and 448 requests, respectively, with zero 403, 429, or 5xx responses and zero CLI-reported retries. Aggregate `batch_summary` counters reported zero challenge/CAPTCHA events; this does not prove detection of every possible challenge UI. Quota-resource states were zero and no grant timestamps or entitlement changes were found. Independent read-only audit confirmed ZIP/member hashes and sizes, CRC/order, SQLite integrity, exact target eligibility, END/page counts, completed items, and present Artifacts: PASS / BLOCKING 0. Final documentation review: PASS / BLOCKING 0.
# Catalog修復 Stage 01（2026-11-11）

`maintenance/hanayume_repair.py` と `gui/catalog_repair.py` はFull済み作品も含め、
旧unavailable/現行availableのpending/completed、手動Item title/note、全Run/Artifact、
Target、flags/position、Watchlist scope/order/segmentsを比較する。availableは現行候補であり
ID刷新世代を証明しない。strict native work ID/episode URL・同Catalog Work・同非NULL keyで
候補を制限。話数ラベル/タイトル/番号/前後ラベル/近接順序/ZIP記録を推測として表示する。
話番号は先頭の `N.` を優先し、途中の `ACT.1`（編内の章番号）と混同しない。
`第N翼` とピリオド付き `ACT.N` も認識する。異なる既知番号は近接位置だけで結ばない。
`#N` / `#N.M` も認識する（全角の＃・数字・小数点はNFKCで正規化）。
`#2` と `#2.5` は別番号で、小数部を整数へ切り捨てず文字列のまま比較する。
末尾の丸数字partは番号から分離し、完全ラベル一致のpartを先に1対1へ取り分ける。
`♭N` とその丸数字partも認識し、先頭のゼロを含む番号文字列を保持する。
`♭-001`・`♭064 Side B` 等はこの通常話番号として解釈せず、同名ラベル等の候補判定に留める。
`episode.N` とその丸数字partも認識し、先頭ゼロを保持する。大小文字や全角英数字・ピリオドは
既存のNFKC/casefoldで正規化する。`episode.EX` 等の特別表記を通常話番号へ寄せない。
`其ノ一`〜`其ノ九十九` の正規の漢数字表記も1〜99として認識し、末尾の丸数字partは分離する。
この形式では数字の連記・百以上・番外等の未知suffixを話番号として推定しない。
丸数字をpartとして保持し、scene2⑤をscene25と誤解しない。話数ラベル全体と解析した話数番号が
一致し、旧新の両方向で一意なら、最初に1対1推測として取り分ける。scene4①/②/③の同part同士を
番号一致の弱い辺で3対3にまとめない。重複数は上位8辺への制限前に数え、同名が複数ある場合に
任意の1組を選ばない。手動タイトル・表示位置が異なっても完全ラベル一致を優先する。
`RepairLink.match_rule=label_number_unique` と根拠をJSONへ保存し、GUIは「ラベル一致で1対1推測」、
summaryは「ラベル・話番号で1対1推測」を別集計する。取り分け後の残りだけを旧Sourceごと上位8辺の
連結成分にする。API証拠は推測より、人間のメモはAPI表示より優先。APIなしの1対1も本文確定ではない。

専用 `site_adapters/hanayume/repair_probe.py` は通常Discoveryの16件制限と独立。
GUIが共有BrowserSessionへCDP接続し所有Pageだけを閉じる。plain-text robots.txtと
exact `/api/episodes/<13hex>` GET以外をrouteで遮断、viewer/checkoutは開かない。
逐次、再試行なし。既定は旧100件/GET200回/180秒/開始間隔2秒/offset0。
最大旧500件/GET1000回/600秒、間隔0.5–30秒。GETは旧/独立新とも予算を消費し、
新endpointは同attempt内cache。各fetch5秒abort/外側6秒、body2MB上限、総deadlineと停止操作。
CDP接続は別途15秒以内。robots文書のnavigationも解析deadlineに含む。
401/403/429/5xx/通信失敗は停止、その他未証明結果は不明として続行。予算が旧/新の途中で
尽きた場合は次offsetでその旧IDを再解析。部分証拠は同snapshot内で累積できる。

既存strict API parserを再利用し、旧と新のexact nonredirect HTTP200、episode/summary/
access/series/indexの一致と現行Catalog候補への帰属を確認。同新IDへ複数旧IDが集まれば
多対1、同indexが複数新IDに現れれば矛盾として不明。人間の指定がAPIより表示上優先し、
API観測は詳細へ保持する。Stage 01の本文同一性証明は常に0で、completedを引き継がない。
ZIPはItemの全Artifact記録であり、別Sourceの取得分も含む。ファイルstat/hashや画像参照は行わない。

対応指定/保留/再取得は確認用メモだけ。左右の任意複数行、旧だけの保留、新だけの再取得、解除に対応。
補足メモは任意で、空欄のまま対応指定できる。他作品/key/site/不正URLを拒否するが、
本文の意味上の誤対応は検出しない。左右の複数選択は選択した行全体で1グループとなる。
指定後は下のリストの該当行を自動選択してスクロールし、操作欄の近くに反映結果を表示する。
入力・選択エラーも同じ場所に表示する。任意メモはJSONを明示保存した場合に含まれる。
JSONはexclusive新規保存で上書き不可。Stage 02から読込・対応の再編集ができる。
作品再解析/終了で未保存メモは消える。対応無しは旧側だけの履歴保管メモとして指定できる。
scope/segmentsの旧ID anchorは表示だけで置換しない。ZIP画像プレビューとStage 03採番/削除は未実装。
Stage 02は別画面の明示apply。通常Discovery/Batch/Grant-onlyの実装・16件制限には影響しない。

実CatalogのNGライフで旧161/現行候補154をread-only確認。2026-11-11のbounded live metadata
確認は旧3件/GET4回で1件のstrict ID対応、2件不明。Catalog/Watchlistの前後SHA-256一致。
本文比較、取得、ZIP操作、チケット消費は実施していない。詳細結果・テスト・既知制約は
`runbooks/hanayume-catalog-repair/PROGRESS.md`、設計は同READMEを参照。

同日のユーザー確認後、上記ラベル優先方式を採用。NGライフは1対1ラベル推測145組、
複数候補は50→2グループ（scene2の5対1、scene3の4対1）になった。追加の実サイト通信なし、
Catalog/Watchlistの前後SHA-256一致。Unit/Qt/合成Chromiumを含む修復機能39件成功、skip0。

2026-11-13の実Catalog read-only再解析では、天使禁猟区は先頭の10対7候補が
第1〜3話それぞれの2対1候補へ分離し、残り234組を完全ラベル1対1推測として表示する。
東京クロノスも先頭22対13候補が6対1・3対1・3対1へ分離し、完全ラベル1対1推測75組。
最終回①〜③の3組は従来どおり通常の1対1候補。両作品とも本文同一性は未証明。
Catalog/Watchlistの前後SHA-256一致、追加の実サイト通信・運用データ変更は行っていない。
同変更の検証は修復解析・Qt・合成Chromium・Stage 02移行・Stage 03A履歴ZIPの6ファイルで
128件成功、skip0。`ruff check src tests --no-cache` 成功。site-localな解析/GUI変更のため
full suiteと追加のlive/Research probeは未実施。実サイトの本文照合は行っていない。

同日のパレス・メイヂ調査では、`其ノ一` 等が話番号未認識のため冒頭を22対13に連結していた。
漢数字対応後は其ノ一〜三がそれぞれ旧①〜④→現行1話の4対1候補となり、其ノ四以降は
完全ラベル一致の1対1候補101組として分離する。読み取り専用解析で確認済み。
天使禁猟区2作品は現在snapshot上で漢数字対応の前後の候補が同一であることを確認した。
Catalog/Watchlistの前後SHA-256一致。修復解析・Qt・合成Chromium・Stage 02移行の
4ファイル127件成功、skip0、ruff成功。漢数字parser内の変更のためStage 03A/full suiteと
追加のlive/Research probeは再実行していない。今回の確認で運用applyや本文照合は行っていない。

フルーツバスケットanotherも `#N` / `#N.M` 未認識により、`#1.5` から `#4②` までを
旧9対現行7の候補に連結していた。小数付き番号対応後は `#1.5` / `#2.5` / `#3.5` / `#8.5` を
それぞれ同名の現行話へ1対1で分離。完全ラベル1対1推測は合計26組、残りは
`#2①②`→`#2` と `#3①②`→`#3` の2対1候補2組となる。
実Catalog/Watchlistを読み取り専用解析し、前後SHA-256一致を確認。本文同一性は未証明。
パレス・メイヂと天使禁猟区2作品は現在snapshot上で小数番号対応の前後の候補が同一。
修復解析・Qt・合成Chromium・Stage 02移行の4ファイル141件成功、skip0、ruff成功。
小数番号parser内の変更のためStage 03A/full suiteと追加のlive/Research probeは未実施。
GUI再起動後の作品再解析で新候補を生成する。保存済みJSONの対応は自動更新されないため、
そのJSONをStage 02へ渡す場合は再解析後に新規JSONを保存して使用する。

2026-11-14の覆面系ノイズ調査では `♭` 未対応により、冒頭の♭001〜♭006付近を
旧12対現行8の候補に連結していた。`♭N` 対応後は `♭002①②③`→`♭002` と
`♭003①②③`→`♭003` の3対1候補2組へ分離。完全ラベル1対1推測303組、
別表記の `♭-001` と `♭064 Side B` は通常話に混ぜず、それぞれ同名の1対1候補となる。
実Catalog/Watchlistの読み取り専用再解析で前後SHA-256一致を確認。本文同一性は未証明。
パレス・メイヂ、天使禁猟区2作品、フルーツバスケットanotherは現在snapshot上で
`♭N` 対応の前後の候補が同一。修復解析・Qt・合成Chromium・Stage 02移行の
4ファイル152件成功、skip0、ruff成功。parser内の変更のためStage 03A/full suiteと
追加のlive/Research probeは未実施。運用applyは行っていない。

同日の墜落ＪＫと廃人教師調査では `episode.N` 未対応により、冒頭のepisode.01〜05付近を
旧8対現行6の候補に連結していた。対応後は `episode.02①②`→`episode.02` と
`episode.03①②`→`episode.03` の2対1候補2組へ分離。完全ラベル1対1推測241組、
番外編①〜③と `episode.EX` は通常話に混ぜず、それぞれ同名の1対1候補となる。
実Catalog/Watchlistの読み取り専用解析で前後SHA-256一致を確認。本文同一性は未証明。
パレス・メイヂ、天使禁猟区2作品、フルーツバスケットanother、覆面系ノイズは
現在snapshot上で `episode.N` 対応の前後の候補が同一。修復解析・Qt・合成Chromium・
Stage 02移行の4ファイル165件成功、skip0、ruff成功。parser内の変更のため
Stage 03A/full suiteと追加のlive/Research probeは未実施。運用applyは行っていない。

## Stage 02 移行プレビューと適用（2026-11-11）

保存報告を現在の作品全graphと照合し、GUIで採用方針を変更できる。
ユーザーが確認した「旧completed→新pendingは旧を利用、新旧completedは新、
分割/統合も旧が揃えば利用、不明なら新側再取得」を自動方針として実装。
技術的な本文同一性を主張せず、対応と取得利用を人間が採用するcheckboxを必要とする。
1対1・旧Itemの兄弟Sourceなし・pristine donorは既存identity maintenanceを利用。
旧Item/Source IDs、manual title/note本文、既存Run/Artifact/ZIP/quotaを維持し、現行外部状態と位置は新側を採用。
donorに履歴/手動編集があれば自動方針は新側へ回す。明示旧利用や分割/統合は
旧Artifact参照によるexternal coverageとし、現在Itemに偽のcompleted/Run/Artifactを作らない。
同Itemのaliasは一つの取得単位として、採用した旧Source群の最新成功Artifactを検証する。
古いZIPへの暗黙代用はしない。欠落/壊れた最新ZIPなら新側再取得へ回すか明示旧利用を拒否。

履歴保管は担当OFF＋`history:hanayume-repair:<元key>`への所属移動。
同transactionで非現行local bindingをscope configuration historyへ登録する。
これはネイティブlisting証拠ではなく手動保管設定。現行Fullのenableと分離され、
Scope Syncも既存removed-key規則でOFFを維持する。identity変更で旧IDが空く場合は
旧Itemに非現行alias Source/Targetを作りidentityを予約し、quota/grantは複製しない。
サイトが旧IDを再掲載したら既存の所有権guardで止め、明示再確認が必要となる。
旧IDのscope/segments anchorはblock。新側だけは新規取得候補、未対応旧側は保留としてapplyを止める。
「対応無し」は現行対象から外す意味で、旧Item/Run/Artifact/ZIPの物理削除はしない。

設定/CLI: Stage 01の上部ボタン、または `python -m screenshot_crawler.gui
--repair-migration output/hanayume-repair.json`。previewは新規JSONへ保存可能。
GUIは適用前（旧/新）と適用後の現行Item/Source ID・statusを別表示し、残す/物理削除するDB行を明示する。
選択行の説明に正確なItem/Source/Target ID、新URL、旧ID保管alias、採用ZIPを表示する。
旧取得の1対1継承では旧Item/Sourceを現行に残し、新側の履歴/編集のない空DB行だけを物理削除。
同transactionで保持Sourceのexternal_idとURLを新IDへ更新する。Discoveryは(site, external_id)で照合するため、
新IDは旧completed Itemを参照し、空donorをpendingとして再作成しない。
合成Full連続2回で新ID一意・旧DB ID/取得済み状態/全履歴維持を通常/order/segmentsの3構成で検証済み。
新旧pendingで新側を採用/再取得する場合は、旧側にCrawlRun/Artifact/利用・grant/owned権利、
手動title/note、別Source、個別Target設定がないとき旧Item/Source/Targetを削除し、新pendingだけを残す。
保護対象のある旧pendingは理由をGUI表示して履歴保管する。plan/tokenに削除IDを含め、
残す新Itemへ監査markerを記録。操作IDは方針version 2を含む。alias採番後に空の旧DB行を削除し、
当該Work/siteのlisting証拠を無効化する。旧IDは予約せず、旧ID自体が再公開されれば新規pendingとなる。
preview JSONにはoutcomes/after_summary（旧pending/新donor削除件数を区別）を追加し、
方針変更/失敗では古い表示を消す。生成alias IDは適用時採番。表示機能はCatalogを変更しない。
Catalog/Watchlist lock、全Work running Run拒否、状態/報告/ZIP token再検証、verified backup、
BEGIN IMMEDIATE内再検証、単一transaction、FK/最終ZIP検証、監査markerによる冪等性を実装。
Watchlist/ZIP/チケット状態は書き込まず、Batchやsite通信も行わない。
external参照は旧Artifactのままなので現在ItemのZIP件数は0でもnote/planに参照を残す。
兄弟Sourceを巻き込むstatus変更、古い/偽造/重複報告は拒否する。採番とファイル衝突対処は別Stage。

実Catalog隔離copy確認: 13組reuse_identity、141グループuse_new（新取得済み8話と未取得133話）。
現行154 Sourceはcompleted21/pending133。元の旧Sourceは13件を現行に継承、旧pending132件を削除、
16件を履歴保管し、旧ID保管aliasを13件追加（履歴Source合計29）。新側の空donor13件も削除。
scene15③の旧pending Source #32061はCrawlRun1件/Artifact0件のため保管する。
全Run/Artifact/resource履歴のhash一致、
再apply no-op、Scope preview ready、通常Batch候補1件で重複なし（他は既存paid/quota制約）。
運用Catalog/Watchlist/元JSONのSHA不変。実サイト通信・本番apply・ZIP変更は未実施。
現行証拠: `output/hanayume-repair-stage02-pending/{operational-preview,copy-verification}.json`。
以前の `hanayume-repair-stage02/` は旧pendingも保管する旧方針での検証出力。

## Stage 03A 履歴専用ZIPの分離

Stage 02の別ボタンからpreview/applyする。移行前は移行planの投影予定で、applyを禁止する。
移行後に実Catalogから再検証し、全Sourceが履歴key＋取得担当OFFのItemのZIPを別フォルダへ移す。
通常のdiscovery_keyはWatchlist keyに対応するが、`history:...` はDB内部用bindingのみ。
無範囲Fullはmissing/unavailableを含め同keyの全Sourceを担当ONにするため、履歴所属を分けてOFFを維持する。
completed自体でもBatch対象外であり、履歴pendingと現役/履歴ZIPの区別のために担当/所属を明示する。
旧取得のidentity継承は同Itemに現行Sourceがあるため、旧ID保管aliasがあってもZIPを現役の場所に維持。
旧Artifact coverageとして現行external Itemが使うZIPと、他Item/Work/path共有も移動しない。
既定先: `output/Books-history/hanayume/<work_key>/artifact-<id>/<元名>`。
全Artifact locatorを新pathへ更新し、ZIP bytes/名前、Item/Source/Target/全Run/quota/Watchlistは保持する。
旧status/manifest snapshotは不変。採番/不要ZIP削除と、残るsidecar衝突の対処は別Stage。
backup/snapshot再検証/Catalog lock/BEGIN IMMEDIATEとpersistent recovery journalを必須とする。
同一filesystemでhardlink可能な保存先に限定し、移動先は排他作成で上書きしない。
例外時はDB/file復元を確認。不明/復元失敗はRECOVERY_REQUIREDで停止し、未解決journalがあればapplyしない。
process強制終了はjournal/backup/manifestからの明示復旧が必要。本番ZIPは未移動。

## Work完全削除での履歴ZIP（2026-11-18）

共通削除Service/GUIは`Books-history`配下のCatalog所有ZIPも通常ZIPと同じ検証を通して退避する。
退避先は`output/trash/work-deletion/<操作ID>/Books-history/hanayume/<work_key>/artifact-<id>/<元名>`。
通常ZIPの`Books/…`と区別し、manifestのsource/destinationと共通復旧intentへ記録する。
履歴ZIPを`Books`へ戻す操作やCatalog locatorの事前修正は不要。履歴分離時に残した旧statusは
推測探索/移動せず残す。所有不明、他Work共有、size/SHA不一致、alias、許可root外は停止する。
CLI `work delete --history-root`でcustom履歴rootを指定でき、省略時はLibraryの兄弟`<Library名>-history`。
実サイトAdapter/Discovery/履歴分離そのものは変更しない。今回の確認は隔離退避・復旧と
実Catalog/ZIPのread-only診断であり、本番Work削除は実行していない。

## ユーザー適用後の通常GUI表示（2026-11-11）

ユーザーがStage 02を適用後、通常GUIで履歴が「未管理 / 所属不明」になったため表示を修正。
監査marker＋保存binding＋Work/site＋担当OFF/unavailableを照合し、prefixだけでは履歴にしない。
旧Itemだけの保管は「履歴保管（旧話）」、現行managed Itemと同Itemの旧IDは「移行済み旧ID（参照用）」。
いずれも選択不能・取得対象外。進捗列は対象外、候補列は—、詳細はSource数と元Itemの取得状態を表示。
親NGライフの進捗/同期状態は現行担当を基準にし、履歴の存在を要確認/所属不明として扱わない。
本当に所属が不明なSourceは従来どおり未管理。登録もれ/無効bindingを隠さず、取得規則は変えない。
実Catalogは現行154 Source（completed21/pending133）、旧話履歴16（completed15/pending1）、旧ID参照13。
全36 ZIP Artifact中15件のlocatorがBooks-history配下で、ユーザーによる分離後のDB状態も確認した。
これは保存先参照の確認であり、今回の通常GUI検証ではZIPの存在/hashは再検証しない。
今回の修正は表示のみ。先行節の「本番未適用/未移動」は実装時点の記録であり、現時点ではユーザー適用済み。
通常GUIの履歴分類は再読込時の対象候補だけをindexする。全Item/全Workのbindingを一律に
展開せず、47,646 Sourceで約36〜46msだった処理を約5.2msに削減した。判定条件/分類結果は維持。
スクロール時にこの分類やZIP hashは実行しない。作品ビューの描画改善はnote/00_core.mdを参照。
## 作品の終了処理での公開巻情報

GUIの「作品を自動探索」は取得済み話ZIPのSourceにあるシリーズIDを使い、公開 `/series/<id>` の話一覧へ進む。作品URLの直接入力にも対応。全範囲を列挙して巻の開始話・巻番号・ストアIDを読み取る。ページ先頭で同じ巻が再表示される場合は一つの区間にまとめる。巻リンクを伴わない明示的な末尾グループは本編と別に表示する。共有CDP上の本文へ遷移しない専用Pageを使う。

暁のヨナでは295話行と本編48巻を取得。第2巻は第6話、第3巻は第12話から始まる。春の嵐とモンスターで、明示された最終巻の後ろにストアリンクを伴わないグループを観測した。公開一覧に巻の標識が揃わない形式は作品名検索または手動設定に進む。
