## 本文area 0から始まるfull/half back構成（2026-12-10）

12月10日04:50開始の通常Batchでは、スキップとローファー Scene 45②
（Item/Source 21984、episode `316112896863019865`）が2回とも本文0枚で
normalization timeoutになった。保存DOMとshared-CDPでの再現では、dummy/frontがなく、
本文area 0〜16、full back 17、half back 18、ad 19、Colophon 20、sliderLast=21だった。
既存のdummy/front付き構成と混同せず、`body-full-back` として認識する。

この構成は奇数sliderLast、area数との一致、area 0からの連続本文shell、既知の
full/half back・ad・Colophonの順とresource数を必須とする。先頭は本文0/1の見開きで、
1→3→5…と進み、最後の本文16はslider 17でfull backと同居する。
slider 19のhalf back/adをADとして確認してから、21のColophon単独でENDとする。
lazy canvasが未mountでも本文開始indexは0で固定する。初期化時にforwardを押さず、
必要な本文canvasの描画完了を待つ。欠落、slider不整合、本文・末尾の飛ばし、
ad非表示、未知の構造は既存の有界waitで停止する。偶数本文の未観測構成は追加しない。

productionのcapture hookとnon-body判定、遷移元の確認を同期した。
既存dummy/front構成、source/native証拠、PNG/JPEG選択、権利操作、CLIは維持する。
共有CDPの既存grantで同話を隔離Runnerに通し、本文17枚・END・ZIP作成まで確認した。
証拠は `output/verification/batch-sites-20261210/comic-after2/`。
通常Catalog/Watchlist、既存の失敗runには書き込んでいない。
独立ZIP監査で17メンバーのCRCとPillowデコードを確認し、全17枚が
1114×1600 PNGだった。`output/verification/batch-sites-20261210/artifact-audit.json`
に監査結果と各画像のSHA-256/RGBA hashを残す。PNG/JPEGの既存選択は変更していない。
3サイトの影響範囲のUnit/local Chromium Integrationは1269件を検証しskip 0。
初回は1264 passed、Windowsの長い検証パスによる5件の失敗があり、短い
`work/bs10*` でその5件を再実行して全件passした。新構成/既存dummy構成の
targeted 13件もpass。巻き戻しを含む人工testの通常遷移には短すぎた待ち時間を
調整し、本番timeoutは変更していない。ログは同検証rootの
`pytest-affected.log`、`recheck-*-short.log`、`comic-final2.log`。
変更箇所のRuff/whitespace checkはpass。Full pytestとResearchはsite-local変更で
shared Core/調査helperを変更していないため未実施。権利を新しく消費するlive検証は行わない。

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

## 空の先頭枠から本文が始まる構成（2026-12-09更新）

前回の通常Batch `6f098ffc-2391-4a2c-b2c2-868897515dca`（14:43〜17:56 JST）は、
スキップとローファー Item/Source 21986・21987 の初期化でタイムアウトした。
各2回の試行（Run 37702〜37705）は本文0枚のまま失敗している。
保存DOMでは、空のdummy area 0、本文area 1〜14、full back 15、half back 16、
ad 17、Colophon 18で、`sliderNow=1 / sliderLast=18`。front-linkは存在しない。
従来の判定はこの構成を `unknown_body_layout` として待ち続けていた。

12月9日12:38/12:49開始の通常Batchでは、同作品Item/Source 21985が各2回の初期化で
失敗した。保存DOMはdummy 0、本文1〜17、full back 18、half back 19、ad 20、
Colophon 21、`sliderLast=21`。従来の偶数最終slider条件では認識できなかった。
共有CDPの専用Pageで、slider 1→2→4…16→18→20、最後がad/Colophonの構成を確認した。

現行の `dummy-body-full-back` は、空dummy、連続した本文枠、
full/half back・ad・Colophonの順とresource数、最終sliderとarea数の整合を必須とする。
本文開始位置はcanvasのmount状態ではなくarea 1で固定する。
初期化はslider 1の本文1ページがrender-readyになるまで待ち、forwardを押さない。
最初の送りは1→2、その後は2ずつ進む。本文が偶数個なら最後の本文はfull backと同居し、
half back/ad（last-2）の安定を確認してからColophon単独（last）でENDとなる。
本文が奇数個なら最後の本文2枚に続くfull/half back（last-3）の安定を確認し、
ad/Colophon（last-1）でENDとなる。Colophonのarea indexはどちらもlastである。
欠けたcanvas、曖昧な構造、余分な表示、飛ばしたspreadは既存の上限内で停止する。
native sourceの証拠、PNG/JPEGの選択、captureの安定性とaccess判定は維持する。

設定・CLIは従来の `crawl --site comicdays --access-strategy direct` と通常Batchを使用する。
出力は既存manifestとZIP。新しいflagやCatalog変更はない。
外部通信を遮断したローカルChromiumで、両話の保存DOMをproduction hookへ渡し、
`dummy-body-full-back`・slider 1/18・本文選択 `[1]` を確認した。
構造だけの確認結果は `.tmp/batch-fix-saved-dom.json`。新構成と既存版の描画待ち・巻き戻し・
capture・末尾・不正構造・skip停止のChromium targeted testsは23 passed、skip 0。
Adapter browser Integration全件とBatch/native capture/live access Unitは265 passed、skip 0。
結果は `.tmp/batch-fix-comicdays-final.log`。変更PythonのRuffとdiff checkはpass。
Research/full suiteはsite-localなreader構成の修正のため未実行。
12月9日の修正後、Item 21985の実サイト公開無料話をshared-CDPの専用Pageと隔離出力で
production Runnerに通し、本文17枚の保存とENDを確認した。全保存ファイルのSHA-256を
manifestと照合し、`resource_consumed=false`。Page上のnon-GETは遮断し、read-onlyな
GraphQL ticket状態照会だけは既存Adapter経路を利用した。通常Catalog/Archiveは変更せず、
Batch全体の再実行や21986/21987の新たな実サイト取得は行っていない。
証拠は `.tmp/batch-latest/comicdays-layout.json`、`comicdays-verified.json`、`comicdays-after2/`。
奇数本文・本文欠落・末尾飛ばし・ad非表示・slider不整合を含むtargeted Chromium testsは
28 passed、skip 0（183 deselected）。Adapter browser Integration全件とnative capture・
live access・Batch・Policy Unitは279 passed、skip 0。結果は
`.tmp/batch-latest-comic-affected.log`。変更PythonのRuffとdiff checkはpass。
Research、他サイトIntegration、full suiteはsite-localな構成認識と末尾判定の修正のため未実行。

## Dummy and one front link with a full/half back-link tail (2026-11-26)

Item/source 22000 (`3269754496662918445`, スキップとローファー
「Ｓｃｅｎｅ（３７） ドヤドヤの後輩②」) hit the 10-second normalization
bound on both direct Batch attempts with zero saved pages. The saved DOM and a
shared-CDP probe identified an empty dummy at area 0, a full front link at 1,
body areas 2..16, full/half back links at 17/18, ad at 19 and Colophon at 20.
`sliderLast=20`. The previous code reported `unknown_body_layout` at slider 1.

The `dummy-front-full-back` layout requires that ordered structure, a contiguous
odd body run, and `area count == sliderLast + 1`. The adapter uses the existing
validated forward control once from slider 1, where the dummy and front link
fill the spread, and requires the rendered body pair at slider 2. The structural
body indices survive lazy canvas unmounting. Even body sliders select `now, now+1`
through the last pair. The final body slider (`last-4`) saves its single canvas
beside the full back link. The half back link and ad form the `AD` spread at
`last-2`, and the Colophon alone confirms `END` at `last` after that spread.
The existing clipped-visibility threshold distinguishes these panels from
partially visible neighbors. Unproven layout, skipped spreads and missing render
proof stop within the existing bounds. This uses the ordinary CLI, access checks,
and output format.

Shared-CDP production direct verification reached `END` and saved body areas
2..16 once each in order as PNG. The isolated ZIP matched the manifest and passed
CRC validation. The target was live-free and the adapter reported no resource
consumption. The operational Catalog and library were outside the verification
run. The 18-candidate Batch was not rerun because it also includes quota candidates.

Comic DAYS Unit and local browser Integration coverage passed 452 cases with
zero skips. The 10 new browser cases cover rewind, delayed canvas mount,
clipped neighbors, malformed structures and a skipped tail. Full pytest and
Research tests were outside the scope of this site-local correction.

## First body canvas beside a single front link (2026-11-25 / 2026-11-28)

Item/source 22001 (`3269754496662918439`, スキップとローファー Scene 37)
timed out during direct initialization on both Batch attempts, before any page
was saved. The diagnostic DOM and shared Chrome showed one full front link at
area 0, body areas 1..15, full and half back links at 16/17, ad at 18 and
Colophon at 19 with `sliderLast=20`. At slider 1 the first body canvas was already
visible beside the front link. The next slider was 3 and displayed areas 2/3.

Item/source 21997 (`3269754496770608140`, スキップとローファー Scene 39)
timed out twice in Batch run `f2e655b27752448d8ffa2023eb71c7f0`, with zero
saved pages. Both diagnostics recorded slider 1 of 19. The saved DOM and a
shared-CDP probe found one full front link at area 0, body areas 1..14,
full/half back links at 15/16, an ad at 17 and the Colophon at 18. The former
even-`sliderLast` requirement rejected this layout during initialization.

The `single-front-body` layout requires that ordered structure, contiguous body
shells and exact area/slider count agreement. Initialization waits at slider 1
for area 1 to render. Later odd body sliders select `now-1, now`, using the
existing visibility and canvas readiness proof. Structural body indices
survive lazy unmounting. The sequence at the end depends on `sliderLast`.

- Even `sliderLast`. The last body pair is followed by the full/half back-link
  spread (`AD` at `sliderLast-3`) and the ad/Colophon spread
  (`END` at `sliderLast-1`).
- Odd `sliderLast`. The final single body canvas shares `sliderLast-4` with
  the full back link. The half back link and ad form `AD` at
  `sliderLast-2`. The Colophon alone confirms `END` at `sliderLast`
  after that spread. Advances must move two slider positions, and
  clipping-aware visibility separates the tail panels from their neighbors.

An unproved start or tail reaches the existing bounded failure. Normal Batch
uses this path automatically with the existing CLI, access checks and output
format. Browser regressions cover both count parities, rewind from Colophon,
clipped neighbors, unproven starts and skipping the required tail.

Shared-CDP production direct verification reached `END` for both episodes.
Item 22001 saved body areas 1..15 as PNG. Item 21997 was live-free and saved
areas 1..14 in order as PNG, with the first and last areas saved individually.
Both isolated ZIPs had the expected entry counts and passed CRC validation.
The runs reported `resource_consumed=false`. The item 21997 report is in
`.tmp/comicdays-21997-20261128-c5radjfh/report.json`. The isolated runs used
dedicated Pages and separate output paths. They did not change operational
Catalog state or rerun the quota candidates.

The focused regression passed 16 cases. All 483 Comic DAYS Unit and local
browser Integration cases passed with zero skips using a workspace-local
pytest temporary directory. Changed Python files passed Ruff. Repository-wide
Ruff still reports two existing `DTZ001` findings in the ComicFUZ policy tests.
Full pytest and Research tests were outside this site-local change.

## Forward-click timeout recovery (2026-11-23)

Comic DAYS now waits up to 3000 ms for the existing page-forward control to become
actionable, returning immediately when it is ready. On a click timeout with a
known body prestate, the Adapter observes the same Page under the existing
page-change deadline and never clicks again during recovery. Only repeated,
consecutive next-body observations can continue capture. Unknown/skipped/reversed
positions or route changes stop; unchanged/missing body evidence preserves the
original timeout for the existing Batch retry rules.

Recovery requires the production hook to report a complete ready body spread and a valid slider. Existing ticket/normalization, non-body tail traversal and positive-END validation retain their ordinary paths.

`adapter_debug.forward_click` records body positions, stage/outcome, timing,
sample count, a signature hash and bounded control/pointer-hit diagnostics.
No CLI/configuration, output format, quota operation or capture proof changes.
Empty/ad/terminal-only observations do not establish recovery/END. See the
[shared current behavior](00_core.md#forward-click-timeout-recovery-2026-11-23).
Synthetic browser validation is used; new live automatic recovery is unverified.

Verification: 528 unique affected/retry-boundary cases passed (0 skipped),
including 53 recovery browser cases and the Comic DAYS Runner/manifest/ZIP
recovery path. Ruff and diff checks passed. See the shared note for XML paths,
fixture timing adjustment and unrun Full/Research/Live categories.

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
The current URL and the normal viewer's `data-json-url` must identify the
selected episode, with a visible body canvas and no visible conflicting viewer,
ticket or purchase control, or access prompt. Work identity errors can use
this same check. The Item stays pending and the candidate result stays failed
in metrics and CrawlRun history. The next candidate proceeds without retrying
the failed episode. If the body or exact viewer identity cannot be confirmed,
Batch stops. Local browser fixtures exercise both decisions.

### Direct access during document parsing (2026-12-01)

Item/source `19271` (宇宙兄弟 #175, episode `10834108156628531664`)
failed with `Comic DAYS target work identity was missing or ambiguous`.
The episode request returned HTTP 200. The saved HTML had its canonical URL
and series feed links, and the body stopped at the first inline script.
The target aggregate, ticket contract, and viewer were absent, with zero
pages saved. A fresh shared Chrome Page showed the expected aggregate,
contract and normal body viewer for the same episode.

For direct access with a Ticket object, if the first target DOM snapshot
matches the episode but contains no aggregate, contract, viewer or access
controls while the HTML is still parsing, wait for the parser on the same
Page and take one fresh snapshot within the existing 10-second access budget.
The existing identity, ticket contract and viewer checks then apply.
The existing `ticket_trace` records parser state and structural counts for
these snapshots. Browser fixtures reproduce the early observation and
cover a completed document, missing work metadata with a readable viewer,
an empty or stalled document, and a conflicting viewer identity.
The production read-only preflight for #175 passed over shared Chrome CDP
with HTTP 200, one matching aggregate/contract/normal viewer and `free`
access. The readable-viewer predicate also passed. The live Page was already
parsed at the access snapshot. The early snapshot itself was reproduced
with synthetic HTML. The affected Unit/Batch/CLI run passed 536 tests and
browser Integration passed 296 tests, with zero skips. Live verification
stopped at preflight.

## Premium / いつでもチケット (2026-11-21)

Status: **IMPLEMENTED / TARGETED VERIFIED / BOUNDED LIVE VERIFIED**.

`ComicDaysSitePolicy` exposes `work_ticket`, then `premium_ticket`. Normal
Batch executes the existing direct/Work Ticket phase and replans for Premium;
`--grant-only all` uses the same resource-first order with one shared limit.
`--grant-only work_ticket` never selects or consumes Premium. Existing Catalog
ordering, acquisition scope, exclusions and Work Ticket cooldown remain intact.
Premium has no one-per-Work quota limit and no persistent resource balance or
cooldown. Both resources retain observed-consumption commits and the 71-hour
conservative grant fallback; fresh Discovery can supply exact native expiry.

The resource-aware Policy hooks opt into per-Work stock selection only for
`premium_ticket`. Work Ticket/the default pass uses the original candidate
execution path in normal Batch and grant-only (including `all`): Catalog
cooldown skips run consecutively without sleeps, stock resolution or entry
Pages; eligible targets use exact entry. The 23-hour cooldown, one-per-Work
limit and observed-consumption persistence remain unchanged. This removes the
unnecessary 3-second waits between local-only skips introduced by the earlier
site-wide opt-in. No CLI/configuration or output format changes are required.

Cooldown routing correction validation: **393 affected Unit cases and 79
artificial-browser Integration cases passed**, zero skips; Ruff and changed-file
diff checks passed. Six routing regressions cover normal Batch, Work-only and
`all` with four cooldown Works or three followed by one eligible Work. Checks
run consecutively with no sleep or stock resolver, and only eligible entry
opens a Page. Existing Premium bounds/exhaustion/order/limit and native entry
safety tests pass. Live verification, Research and the full suite were not
rerun: this fix changes routing only, without DOM/capture/consumption changes.
The bounded live evidence below belongs to the earlier Premium extension.

The site-local `premium_access.py` resolver validates one Premium Work's Catalog
pool. Its Work Ticket pass-through remains available to direct callers but is
not invoked by normal/grant-only orchestration.
Premium visits `https://comic-days.com/`, waits 3 seconds, then reads the first
candidate's Work page and `Viewer_SeriesTicketQuery`. It requires a nonnegative
integer `userAccount.eventTicketCount` and a positively uncharged Work Ticket.
The home visit is repeated at each Premium Work stock check; no daily timer or
collection ledger is introduced. A charged Work Ticket selects no Premium
targets. Zero returns empty/pass-exhausted and prevents later Work/entry visits;
unknown state stops closed. One full native Atom response checks pool membership
in that series. The first N quota candidates in existing order are selected
before individual entry, also bounded by the shared execution limit. Candidates
beyond N are never opened merely to test eligibility. Stock is refreshed for
the next Work, never copied as a new independent budget for each Work.
A target becoming free/already-granted can reduce spending below N; the selected
pool is not expanded to compensate. Fresh Discovery remains the Catalog access
classification authority. No additional per-episode eligibility exploration is
introduced for such a race.

Entry shares the existing normal/entry-only ticket path. It requires the exact
canonical episode/series/viewer binding, the observed 72-hour contract, a
positive live stock, uncharged Work Ticket and a unique visible/enabled
`use-premium-ticket-button` with `data-ticket-type=premium`, matching rental ID,
normal button behavior and label `いつでもチケットで読む（無料）`. A visible Work
Ticket or paid/cost/inline-handler attributes prevent the Premium click.
Only one click is dispatched. Confirmation requires exactly one stock debit,
unchanged Work Ticket recharge state and a visible matching normal viewer with
neither ticket control remaining. The existing bounded read-only recovery polls
can confirm an interrupted click without retrying it. Capture failure after a
confirmed debit preserves the grant. Last-ticket success signals pass exhaustion
only after this candidate's normal capture/package or grant-only finalization.
Grant-only produces no content Artifact and keeps the Item pending.
If a selected Premium target is already visibly readable with both ticket
controls absent, normal initialization continues without spending. Entry-only
returns `already_accessible` with `stop_work=False`, so another selected target
may proceed without fabricating consumption. The existing Work Ticket mismatch
behavior is unchanged.

Initial shared-CDP investigation observed 宇宙兄弟 native series
`10834108156628504270`, Work Ticket uncharged and Premium stock 7. The native
page calls this resource **いつでもチケット** (the user initially called it
どこでもチケット). A bounded one-click probe on pending Catalog-first #147,
episode `10834108156628527176`, invoked `Viewer_PurchaseViaEventTicket` once.
Immediate observation was interrupted by navigation; a separate non-consuming
read confirmed stock 6 and the same episode's normal viewer. No second click
was made. Fresh isolated Full Discovery observed all 432 episodes and the
native rental grant. Evidence is under `output/comicdays-premium-20261121/`.
Operational Catalog/Watchlist and existing archives are not modified by the
verification; its snapshot Catalog, Watchlist, output and library are isolated.
The authorized total verification budget was at most five tickets; exactly
four were used, leaving **3**. No further consuming verification is planned.

Production CLI evidence in that isolated scope:

- `--grant-only work_ticket --limit 1`: local `work_ticket_cooldown`, no Premium
  selection or consumption, no entry Page.
- `--grant-only all --limit 1`: Work Ticket cooldown skipped, then Premium
  snapshot selected 6 of 264 quota candidates before entry. Exactly one Premium
  was used on #148 (`10834108156628527246`). CrawlRun 27348 succeeded with zero
  pages and `entry_confirmed`; no Artifact belongs to it. The subsequent normal
  run consumed neither #147 nor #148 again.
- Normal `batch run --limit 4`: direct #148 and #147 each reached END with 22
  pages; Work Ticket remained on cooldown. The subsequent Premium pass planned
  263 quota rows, passed only its two remaining execution slots into the stock
  resolver, selected #149 (`10834108156628527352`) and #150
  (`10834108156628528275`), and used exactly two Premium Tickets. They reached
  END with 20 and 22 pages. All four Items became completed with present ZIP
  Artifacts. Native balance was 7 → 6 (probe) → 5 (grant-only) → 3 (normal).
- Audit verified all four ZIP CRCs, image decoding/dimensions, per-image SHA256,
  and the Catalog Artifact ZIP SHA256/byte sizes: **86 pages** (81 JPEG, 5 PNG).
  The capture/format logic was not changed. Work Ticket resource timestamp
  remained `2026-11-21T05:52:47.223095+09:00`; no Premium resource-state row exists.
- Non-consuming reentry on #147 with explicit quota/Premium reached normal
  content readiness; entry-only skipped `already_accessible`. Both left the
  balance at 3 and reported no resource use. A real Work Ticket → Premium
  transition was not exercised because this Work's ticket was already used;
  native priority and ordered switching are covered by synthetic/CLI tests.

Evidence files: `work-only.log`, `grant-all.log`, `normal-batch.log`, the
grant-only `diagnostics/entry_trace.json`, `probe-after-first-ticket.json`,
`probe-report.json`, `reentry.json`, and `audit.json`; archives are in the
isolated `library/漫画/宇宙兄弟/` directory. Production operational Catalog and
archives were not changed. Daily replenishment itself could not be distinguished
because today's ticket had already been collected; the normal home visit/wait
was exercised and no replenishment amount/reset rule was inferred.

Local validation: 276 passed across CLI, Policy, Batch, live access parser,
stock selection and synthetic Work/Premium browser entry tests. Zero/unknown
stock, 1,000-candidate stock bounds, Work priority, exact debit, last ticket,
no retry, explicit resource order/isolation and shared limits are covered.
The initial long-basetemp CLI run hit Windows path length in a work-deletion
fixture; rerunning with a short isolated basetemp passed the suite. Final
targeted run: 276 passed, zero skips, `targeted-final.log`. Ruff passed.
Additional affected Unit/Batch/Browser checks: **337 passed**, zero skips,
`affected-tests.log`. Relevant Comic DAYS/Magapoke viewer and Piccoma stock-entry
Integration: **243 passed**, zero skips, `integration-affected.log`. These are
disjoint from the 276 targeted cases, for **856 related passing cases**.

Complete regression was executed in three isolated file partitions, covering
all **204 files / 9,952 collected cases** with no overlapping or missing files:
**9,945 passed, 7 failed, 0 errors, 0 skipped**. `full-summary.json`, the three
`part-*-plan.json` files, logs and JUnit XML retain exact scope and failures.
Full regression is therefore **not all-green**. Its failures were investigated
without weakening unrelated capture guards or changing user settings:

- Two `test_runtime_settings.py` assertions expect distributed defaults. The
  user's pre-existing `crawler.yaml` customizations set Magapoke pacing to
  1500/6000 ms and Hanayume Discovery pacing to 10000 ms, so those assertions
  differ. Both pass against HEAD's original config in the isolated baseline.
  User settings were retained; `settings-baseline.log` records the comparison.
- Two Hanayume counter checks exceeded their 0.4-second wall-clock assertion
  (about 0.50/0.45 seconds), while observing the expected error. The isolated
  HEAD baseline passed both. After all full-suite workers exited, both passed
  in a current-code quiet rerun.
- ComicFUZ's verified-spread Runner test timed out. The same failure was
  reproduced against unmodified HEAD in an isolated source snapshot. Its final
  quiet current-code rerun passed.
- Two Yanmaga `non_jpeg_blob` pixel-group cases failed. Both passed in the
  current-code standalone rerun, while both reproduced a body-sequence guard
  failure against unmodified HEAD. `yanmaga-rerun.log` and
  `yanmaga-baseline.log` preserve those outcomes.

The final quiet run covering ComicFUZ and both Hanayume cases was **3 passed**
(`quiet-rerun.log`); with the two Yanmaga reruns, all five browser failures
passed standalone. The earlier single-process attempt also had one transient
Comic DAYS leading-tail failure; it passed standalone and in the subsequent
243-case Integration group/full partition. That initial run was superseded by
the complete partitions and is not counted as a completed full run. Its soft
termination did not exit immediately; the verified old pytest PID was force-
terminated later, before final quiet reruns. No unrelated capture changes or
test-threshold relaxations were made on this evidence.

Not exercised live: newly available Work Ticket → Premium switching (this Work
was already on cooldown), depletion to zero (the authorized budget left stock
3), and the actual daily replenishment transition (today was already claimed).
Synthetic/CLI tests cover priority, exhaustion and pass orchestration. Other
sites' live ticket flows were not exercised because their behavior was not
changed. Source-format/capture behavior was left intact. No skipped tests.

Changed files for this extension:

- Implementation: `src/screenshot_crawler/cli.py`,
  `src/screenshot_crawler/site_adapters/base.py`,
  `src/screenshot_crawler/site_adapters/comicdays/adapter.py`,
  `src/screenshot_crawler/site_adapters/comicdays/live_access.py`,
  new `src/screenshot_crawler/site_adapters/comicdays/premium_access.py`, and
  `src/screenshot_crawler/site_policies/comicdays.py`.
- Tests: `tests/unit/test_cli.py`, `tests/unit/test_comicdays_policy.py`,
  `tests/unit/test_comicdays_batch.py`, new
  `tests/unit/test_comicdays_premium_access.py`,
  `tests/integration/test_comicdays_work_ticket_entry_browser.py`, and new
  `tests/integration/test_comicdays_premium_ticket_browser.py`.
- Documentation: the Comic DAYS adapter `README.md`,
  `docs/ARCHITECTURE.md`, `docs/DISCOVERY_AND_BATCH.md`,
  `docs/ACCESS_CONTROL_AND_PACING.md`, `docs/ACCESS_CONTROL_AND_PACING_PLAN.md`,
  `note/00_core.md` and this note. Existing user changes in `crawler.yaml`,
  `watchlist.yaml` and `.gitignore` are retained, not part of this extension.

## Discovery target pacing (2026-11-13)

CLI/GUI Discover uses shared `discovery_inter_target_delay_ms` (3000 ms in
the root YAML) after this target closes, only before another target starts.
The first/single/final target adds no delay; site changes retain the previous
site setting. Existing listing-page waits remain independent. See
[shared runtime details](00_core.md#phase-1-runtime-settings--pacing).
Synthetic CLI/worker ordering is verified; live timing is unverified.

## Watchlist URL registration hook (Stage 06 follow-up, 2026-11-03)

Episode entry normalizes the already supported www/trailing-slash aliases.
Optional one-document metadata requires matching canonical and unique
`#episode-json[data-value]`: readableProduct.id must equal the input episode,
series.id must be numeric and series.title provides the clean Work name.
Present `.series-header-title` must agree. No author/episode title splitting,
Atom/full Discovery, readable-products inventory or new grouping identity proof.
Live 2026-11-03: 14079602755444925507「あくまでクジャクの話です。」、
12207421984407384715「七分の一のサバイバー」、sample10834108156628505403
「宇宙兄弟」verified. Series/work→seed conversion remains unsupported.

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

# Comic DAYS

Shared grant-only entry uses Core `entry_only`: it creates no page Manifest or
Progress state, ZIP, or completed Item; failure diagnostics are metadata-only.
The normal capture path and its output are unchanged (see `note/00_core.md`).

## Two front links with a series-like tail (2026-11-28)

Direct Batch for item `58443`, source `58750`, episode `12207421983796398451`
(第99話) failed before saving any pages. Four failure snapshots from two runs
showed slider 1/49 at two full front links; the reported metrics run
`6efea45ac28b4ae3bf2c208c241a7a30` exhausted both attempts with no HTTP
403/429/5xx. Shared Chrome reproduced the failure in 11.07 seconds with
`access_mode=free` and native capture state `unknown_body_layout`.

The viewer has 49 areas: front links 0/1, body 2..43, full/half back links
44/45, the series-like page and ad 46/47, and recommendation Colophon 48.
The earlier two-front check expected the ad immediately after the back-link
pair, so the inserted series-like area prevented recognition of the first
spread. The normal viewer control confirmed sliders 3..43 (odd, two body
areas each), 45 (back-link pair), 47 (series-like/ad pair) and 49 (Colophon).

The active-body hook and tail observer share a structural check for this
layout. It requires an even contiguous body run, exact front/tail page
structures, matching area/slider counts, and Colophon at the last area.
Initialization advances once at slider 1, waits for both first body canvases
at slider 3, and pins that layout for traversal. Each later transition must
advance by two. The back-link pair and the series-like/ad pair are separate,
ordered AD states; END requires both followed by the visible validated
Colophon. The crawler uses the normal forward control through both AD
states. Timeout, access, capture provenance, output and CLI contracts retain
their existing settings.

Post-fix shared-Chrome verification used the production direct Runner with
the normal one-second body-page pacing, `max_pages=42` and the default
same-content guard. It saved 42 reconstructed JPEGs in reading order, with
identity pairs `2,3` through `42,43`, and returned END. The isolated ZIP has
42 entries and passed CRC, Manifest SHA-256 and image-dimension checks.
`resource_consumed=false`. Evidence is in
`.tmp/comicdays-58443-4wunl8ww/report.json`. Verification used a dedicated
Page and isolated output; the operational Catalog and archive were untouched.

The artificial Viewer test covers the full transition sequence and a
missing visible ad that prevents the second AD state and END. The affected
Comic DAYS Unit and browser Integration selection passed 467 tests with no
skips. Changed-file Ruff and `git diff --check` passed. Repository-wide Ruff
reported two existing ComicFUZ `DTZ001` violations. Full pytest and Research
were outside the scope of this site-local implementation change.

## Odd body count after dummy/two-front prefix (2026-11-20)

Item/source `22377`, episode `2551460909617418619` (あくまでクジャクの話です。
＃４７／配偶者防衛②), failed before capture in metrics run
`53298899bce149e19cd6bafd3a3f20b6`: 11.88 seconds, zero retries and no HTTP
403/429/5xx. Failure DOM and shared-CDP production initialization confirmed an
empty dummy 0, two full front links 1/2, **19** body shells 3..21, half-back 22,
ad 23 and standard Colophon 24, with sliderLast 24 and 25 areas. The
`dummy-two-front-single` predicate previously required an even body count, so
initialization waited at the front links until its 10-second normalization
deadline. A safety-validated normal forward action reached slider 2 / body 3;
metadata-only traversal then observed every body area through END at slider 24.

The predicate now supports either body-count parity while retaining its minimum
two body areas, exact empty dummy/two full front links, contiguous body shells,
strict half-back/ad/Colophon and matching slider/area counts. The first advance
still requires slider 2 and one render-ready canvas at structural area 3.
Ordinary spread selection, lazy unmount, rewind, AD/END, capture provenance,
timeouts, max-pages and same-content guards retain their existing contracts.
This is site-local; no shared Core, Discovery, Batch, access-resource, CLI or
configuration change is required.

Post-fix production direct initialization completed in 1.12 seconds, observed
body areas 3..21 exactly once at sliders 2,4,..20, then AD 22 and END 24.
`resource_consumed=false`; no front-link anchor, ticket or purchase control was
clicked. Dedicated Pages were closed and shared Chrome remained open. Sanitized
post-fix metadata evidence is in `.tmp/comicdays-22377-20261120/report.json`;
the original failure DOM remains in the item-22377 Batch diagnostics alongside
the metrics run above. Operational Catalog/Watchlist/archive state was not modified.

An isolated production Runner/direct crawl also saved **19 reconstructed JPEG
pages**, reached END and produced a CRC-validated ZIP with 19 entries. Manifest
identity groups were `3`, `4,5`, ..., `20,21`, covering every body area once.
The normal 1-second page-turn pacing, max-pages (19) and same-content guards
remained enabled, with `resource_consumed=false`. Evidence is `crawl-report.json`
and `library/` under the same isolated directory. This does not mark the
operational Catalog Item completed or rerun the whole 16-candidate Batch.

Existing artificial-browser tests now cover both body-count parities, lazy
unmount, terminal-state rewind and malformed dummy/front/body/half-back/count
rejection with zero prefix advances. The regression subset failed before the
fix (3 failed, 15 passed) and passed afterward (18 passed, zero skips).
Final affected validation passed **405 tests in 122.03 seconds**, zero skips:
Comic DAYS native-capture/live-access/Batch/policy/Discovery Unit tests and all
three artificial-browser Integration files. `ruff check src tests --no-cache`
and changed-file `git diff --check` passed. Full pytest and Research were not
run for this site-local predicate change; no shared implementation or PoC
contract changed. Operational Batch/Catalog completion remains for the user's
normal rerun; isolated capture/END/packaging are verified.

## Odd body count after dummy/front prefix (2026-11-10)

Item/source `22017`, episode `3269632237261316428` (スキップとローファー
Scene 29), failed during initialization in metric run
`5f49f35db7c849d4913225901dceff7b`: 11.50 seconds candidate elapsed,
zero retries and no HTTP 403/429/5xx. Shared-CDP production direct initialization
reproduced the 10-second viewer normalization timeout. The viewer has empty
dummy 0, one full front link 1, **15** body areas 2..16, half back-link 17,
ad 18, Colophon 19, and sliderLast 19. The previous `dummy-front-double`
predicate required an even body count, so it never exposed the known prefix
advance. A validated normal forward action reached slider 2 / ready areas 2/3.

The predicate now accepts either body-count parity with the existing minimum
of two body areas, exact empty dummy/full front-link, contiguous body shells,
strict half-back/ad/Colophon tail and matching area/slider counts. Its first
transition still requires exactly two consecutive render-ready body canvases.
Ordinary spread selection and final single body/END remain governed by the
existing leading-area-tail logic. No timeout, CLI/configuration, access,
capture-provenance, output or shared Core contract changed.

Post-fix production direct initialization completed in 1.43 seconds, followed
by metadata-only traversal of areas 2..16 exactly once at sliders 2,4,..16,
with the final single body beside the half back-link and END at slider 18/19.
`resource_consumed=false`. Dedicated Pages were closed; shared Chrome remained
open. Sanitized evidence: `.tmp/comicdays-22017-20261110/before-fix.json` and
`report.json`. No ticket/purchase or front-link anchor was clicked, and no
operational Catalog/Watchlist/archive was changed by the probe.

A separate production Runner/direct crawl under the same isolated directory
saved **15 reconstructed PNG pages**, reached END, and produced a valid ZIP
with 15 entries. Manifest identity groups are `2,3`, `4,5`, ..., `14,15`, `16`,
covering every body area once; ZIP CRC validation passed. The normal 1-second
page-turn pacing, max-pages (15) and same-content guards remained enabled.
`resource_consumed=false`; shared Chrome remained open. The isolated Runner
and packaging check does not mark the operational Catalog Item completed or
rerun the whole 25-candidate Batch. Evidence: `crawl-report.json`, `crawl/` and
`library/` under `.tmp/comicdays-22017-20261110/`.

Existing artificial browser traversal cases now cover both body parities,
lazy canvas unmount and resume-from-end, with malformed dummy/front/body/back
and slider-count variants asserting zero prefix advances. Before the fix the
new odd cases failed (4 failed, 4 passed); the focused post-fix group passed
20 cases, zero skips. Final affected validation passed **395 cases in 120.67
seconds**, zero skips: Comic DAYS native-capture/live-access/Batch/policy/
Discovery Unit tests and all three artificial-browser Integration files.
`ruff check src tests --no-cache` and changed-file `git diff --check` passed.
Full suite/Research were not run for this site-local predicate change; no
shared implementation or PoC contract changed. Operational Batch/Catalog
completion remains for the user's normal rerun; isolated capture/END/packaging
are verified.

## Quota-to-free transition before free-feed inclusion (2026-11-06)

Discovery accepts a currently coherent, non-rented free readable-product row
even if the free-only Atom has not included it. `can_read=true`, `is_free=true`,
no ownership/unavailability, no ticket rental or ticket eligibility, null
purchase price/expiry, and the existing plain-free or zero-price integer
72-hour ticket-support metadata checks all remain mandatory for this
free-before-Atom path. The public-free / active-grant overlap below requires
free Atom membership. Listing identity/count/order validation, paid/quota
classification and malformed-state rejection are preserved.

Read-only shared-CDP observation for golden-drop found 149 full entries and 26
free-feed entries. Episodes `14079602755536172113` (#29) and
`14079602755589037702` (#30) were outside that free feed, while current API state
reported `can_read=true`, `is_free=true`, no ticket rental or eligibility,
`is_support_ticket=true`, `rental_price=0`, `rental_term=72`, and null price/expiry.
Both previously classified as unknown solely because the free feed omitted them.
This proves a disagreement between current access state and feed membership,
not the site's caching mechanism or when its feed will update.

Full Discovery refreshes these Sources to free; existing Policy/Planner then
selects pending Items as direct without requiring or consuming quota. Existing
completed Items, timestamps and artifacts stay completed. Refresh existing rows
with `discover --key golden-drop --mode full`; there is no new CLI/configuration.
The ticket-null direct-entry branch retains its additional free-feed requirement;
the verified target-local Ticket/DOM entry for this Work does not depend on it.

Access metadata and isolated verification outputs are under
`.tmp/comicdays-free-transition-20261106/`. Operational Catalog/Watchlist and
archive files are not modified by the verification scripts. No image capture,
packaging, ticket or purchase operation is part of this verification.

Live verification seeded both target Sources as pending quota in an isolated
Catalog and ran production Full Discovery: 149 observed, 147 new, 2 known,
complete/exhausted with no warnings. Both retained their original Source/Item
identities and became free/direct candidates with `consumes_quota=false` and
no resource. Policy also accepted each as direct with zero quota availability.
Separate shared-CDP Pages then ran production direct initialization for both
episodes and reached CONTENT with `resource_consumed=false` and no ticket click.
Dedicated Pages were closed; shared Chrome remained open. Actual Batch image
capture/END traversal/packaging was not exercised for these two episodes.

Validation extends existing classifier, Full-refresh/Batch and artificial
browser preview/replay tests with delayed free-feed inclusion. Before the fix,
the focused regression subset failed four cases and passed four; afterward the
expanded targeted subset passed 30 cases. Final affected Comic DAYS Discovery,
live-access, policy, Batch, native-capture Unit tests, shared Discovery tests,
and all three artificial-browser Integration files passed **443 tests in 147.78
seconds**, with zero skips. `ruff check src tests --no-cache` and
`git diff --check` passed. A preliminary run used an overly long Windows
temporary directory and could not persist one existing grant-entry trace; the
same test passed in the final run under the shorter `.tmp/cdfree-final` root.
Full pytest and Research were not run for this site-local classifier change;
no shared Core/schema/Policy implementation, capture algorithm or PoC changed.

## Dummy/two-front prefix with a half-back-only tail (2026-11-05)

Item/source `19316`, episode `10834108156628525038` (宇宙兄弟 #130), failed
before saving any body page in metrics run
`a837345bcf2746e890d75c5aaf4fefbc`. Candidate elapsed time was 12.05 seconds,
with zero retries and no HTTP 403/429/5xx. Failure HTML and a shared-CDP direct
probe confirmed an empty dummy at area 0, full front links at 1/2, body shells
3..24, half back-link 25, ad 26 and standard Colophon 27; sliderLast was 27.
The old hook selected `leading-area-tail` but exposed no front-prefix mode at
slider 1, waiting for body area 3 while the front links were displayed. The
existing `dummy-single` handling only exposed that prefix with the separate
full-back/half-back tail. The old production initialization reproduced its
10-second normalization timeout. A validated normal forward action reached
slider 2 / ready body area 3, establishing the missing transition.

`dummy-two-front-single` now requires that observed empty dummy and exactly two
validated full front links, a contiguous body-shell run of at least two areas
(either parity), strict half-back,
known ad/Colophon, `sliderLast == Colophon index`, and `area count == last+1`.
At slider 1 the hook reports `front_link_prefix`; initialization uses the
existing safety-checked forward control once and requires slider 2 with one
render-ready body canvas. The structural first body index is 3 independently of
lazy canvas unmount. Ordinary spreads and final single body use the existing
leading-area rules. The separate nonbody observer continues to use the same
leading-tail layout; its AD/END checks need no change. Malformed prefix/body/
half-back/count states do not qualify and cannot trigger this prefix advance.
There is no timeout increase, new CLI/configuration, access rule, capture
provenance or output change. Shared Core, Discovery, Policy and Batch are
unchanged.

Post-fix production direct initialization completed in 1.153 seconds. Bounded
metadata-only traversal observed body areas 3..24 exactly once in order at
sliders 2,4,..24, then existing `END` detection at slider 26 with the Colophon
visible. `resource_consumed=false`; no ticket/purchase or front-link anchor
was clicked. Dedicated Pages were closed and shared Chrome remained open.
Redacted metadata evidence is in `.tmp/comicdays-19316-20261105/before-fix.json`
and `report.json`. No image capture, packaging, operational Catalog/Watchlist
write or ZIP change was performed; actual Batch download remains unverified.

Artificial browser coverage extends the existing prefix-to-END traversal for
both full/half-back and half-back-only tails, and checks late-slider rewind,
lazy body shells, malformed dummy/front/body/half-back structure and mismatched
slider count. The regression subset failed for the new layout before the fix
(2 failed, 6 passed) and passed afterward (8 passed, zero skips).
Affected Comic DAYS native-capture/live-access/Batch/policy/Discovery Unit tests
and all three artificial-browser Integration files passed **364 cases in 106.03
seconds**, with zero skips. `ruff check src tests --no-cache` and
`git diff --check` passed. Full pytest was not run because this is a site-local
layout/normalization fix; Research tests were not rerun because no PoC/probe
production contract changed. Live verification covered initialization and all
body transitions through END; actual Batch image capture/packaging and other
episodes with this exact prefix/tail combination remain unverified.

## Free-period expiration and stale free-feed membership (2026-11-02)

Discovery no longer aborts the entire work when a free-feed entry has current
non-free/unreadable flags. It classifies the observed locked paid shape as
`paid`: `can_read=false`, `is_free=false`, no purchase/point rental/ticket rental
or ticket eligibility, `is_support_ticket=false`, null rental price/term/expiry,
and a finite positive `buy_price`. Explicit non-free ticket rows (`is_free=false`,
`is_support_ticket=true`) use the existing native ticket/grant classifier even
when the free Atom still contains them: coherent locked zero-price, integer
72-hour Work Ticket eligibility becomes `quota`, and valid active rentals become
`quota` with observed expiry. Unsupported terms remain unknown and contradictory
ticket price/expiry/flags still fail closed. Other false-free/readability
disagreements become `unknown`. Missing/non-boolean access flags, ownership/unavailability,
invalid metadata on otherwise coherent-free rows, and identity/count/order
failures still stop before yielding any records. Ticket-less direct entry still
requires classification `free` and rejects `paid`, `unknown` and `quota`; it never
implicitly switches from direct access to ticket consumption.

Read-only shared-CDP API observation for `cooking-papa` found 1,767 full entries,
1,745 free-feed entries and 1,767 matching readable-product IDs in the same
order. The previous classifier rejected 1,709 free-feed entries; its first six
failures had the fully locked paid shape (`buy_price=80`). 36 were coherently
free and 22 further entries were already outside the free feed and paid.
This establishes the mismatch, but does not prove the feed's
cache/expiration mechanism or the precise date public access ended.

Run the existing `discover --key cooking-papa --mode full` to refresh past rows.
Full updates current external access state while keeping completed status,
completion timestamps, artifacts and files. Pending paid/unknown Items remain
pending and are excluded by the existing Batch policy; if coherent free state
returns, pending Items become eligible again. No new CLI/configuration is needed.
The initial production CLI Full Discovery completed against shared-CDP live state
using the dedicated `.tmp/comicdays-expiry-live-20261102/watchlist.yaml` and
`catalog.sqlite`: `observed=1767`, `new=1767`, `known=0`, `complete=True`,
`stopped_reason=exhausted`, with a complete 1,767-source listing proof.
That initial isolated Catalog contains 36 free, 1,691 paid and 40 unknown Sources;
it predates the ticket-classification correction and is not a current-classifier
output. The 40 unknown rows occupy oldest-first positions 36..75. The first
three probed rows exposed the supported locked Work Ticket metadata, revealing
that the initial change incorrectly suppressed native quota classification.
Current code lets those ticket rows reach the original validated ticket matcher.
The operational Catalog/Watchlist and archive files remain untouched. No access
resource click, capture or packaging is part of this verification.

Read-only live reclassification then verified all 40 affected IDs against the
unchanged full/free Atom feeds and native pagination total (1,767). Exactly two
native 50-row pages, offsets 1650 and 1700, matched the corresponding full-Atom
slices. All 40 rows now classify as `quota` using production code; all 40 remain
in the free feed. Metadata-only results are in
`.tmp/comicdays-expiry-live-20261102/ticket-reclassification.json`. This check
does not consume a ticket or prove that the account has a charged Ticket at
execution time; the existing live preflight remains responsible for availability.

Validation: Comic DAYS Discovery/live-access/policy/Batch unit tests, shared
Discovery tests and the artificial-browser listing-preview integration passed
201 cases in 42.03 seconds, with zero skips. Coverage includes feed-listed quota
and active-grant classification, unsupported/malformed ticket rejection,
pending quota Batch eligibility, completed timestamps/artifacts/file preservation,
restored-free eligibility, preview replay, and rejection of quota in ticket-less
direct entry. `ruff check src tests --no-cache` and `git diff --check` passed.
Full pytest and Research were not rerun for this site-local classifier change;
viewer/capture/consumption code was unchanged. Actual Batch capture/packaging and
ticket consumption were not rerun. Full CLI reconciliation was verified before
this follow-up; current ticket classification was live-verified for all affected
rows without another full Catalog write.

## Intermittent tail timeout and transition diagnostics (2026-10-31)

Metrics run `90df8b75ccf744109922bd32f07ee2a9` completed 13 candidates before
item/source `37739`, episode `14079602755529201655`, failed with a page-change
timeout. Its candidate saved 18 native JPEG pages, then stopped after 43.63
seconds including the whole crawl. Existing failure metadata and screenshot
show the known `leading-area-tail` at slider 20/21: body ends at area 18,
back-link 19, advertisement 20, Colophon 21, no unknown or extra on-screen
areas. The ad has one iframe and two `.js-ad-container` slots under the exact
known wrapper. The old tail and Colophon checks required two iframes and could
not accept this state within the unchanged 10-second page-change budget.
The metrics include a `securepubads.g.doubleclick.net/gampad/ads` HTTP 500
during the failed candidate, with no 403/429, challenge or retry. This supports
an advertising-delivery dependency, but does not prove why the iframe was
missing or explain every intermittent timeout.

Only the observed leading-area variant now also accepts exactly one iframe
with exactly two ad slots. All identity, tail position, known wrapper/back-link
structure, no body/extra content, stability and monotonic-progress checks
remain. Zero iframes, extra iframes, or a lone iframe without exactly two slots
still fail closed. Legacy-tail and other tail families are unchanged. Offline
evaluation of the actual saved failure snapshot passes both corrected
predicates; artificial browser tests cover `AD` then `END` and malformed
variants. The failure artifacts are under
`output/batch/comicdays/item-37739-source-37739-20261031T164323424520+0900-d398100987c54950b16e5a7aeb215679/diagnostics/`.
No real-site browser operation, retry, capture, ticket click or operational
Catalog/Watchlist write was performed for this change. Fresh live traversal
of this variant remains unverified.

`adapter_debug.transition_trace` now retains at most 64 metadata events across
forward actions and waits, deduplicating unchanged observations. It records
click start/return, slider from/now/last, elapsed milliseconds, body
completeness/render readiness/hook errors, expected/visible areas, hashes of
the capture signature, stability counters (saturated at the decision threshold
of two), tail/Colophon predicate results,
iframe/slot counts, and wait completion/failure (including outer cancellation).
`configure_run()` clears the trace. It adds no browser queries, network calls,
clicks, sleeps, retries or timeout extension. Canvas source URLs, image data,
draw histories and credentials are excluded; malformed diagnostic fields are
ignored without affecting viewer decisions. The existing Runner writes it to
candidate `diagnostics/metadata.json` on failure, and successful capture page
metadata includes the same bounded history. No CLI/configuration is needed.
Next failures can distinguish no slider progress, incomplete/unready body
rendering, unstable signatures, mismatched snapshots and rejected tail shapes.

Validation: affected Comic DAYS access/Discovery/Batch/policy/native-capture
unit tests and all three artificial-browser integration files passed 324 cases
in 128.84 seconds, with zero skips. After the final trace deduplication change,
the five affected trace/tail/snapshot cases passed again; the two trace cases
also passed after adding saturation coverage. `ruff check src tests --no-cache`
and `git diff --check` passed. Full pytest was not run for this site-local
change; Research was not rerun because no PoC/probe code changed. Verification
used the saved real failure evidence and artificial viewers; live traversal
and operational Batch capture/packaging were not rerun.

## Ticket-less direct access on long works (2026-10-31)

Item/source `37648`, episode `12207421984303447617`, failed during the
10-second access preflight. Metrics run `3f1184f08e13481eaad8c786619d237f`
recorded one failed direct candidate, 12.54 seconds including navigation,
zero retries, and no HTTP 403/429/5xx. Read-only shared-CDP observation confirmed
native series `13932016480031247617`, explicit `series.ticket=null`, 1,767 full
Atom IDs, 1,745 free Atom IDs, matching pagination total, and the target at
latest-first index 3 with coherent free readable-product state. The old
production preflight reproduced the error after 10.08 seconds while requesting
readable-product page 19 of the required 36.

The Ticket-less direct path retains full/free Atom and total/count/subset/order
validation, but reads only the target's 50-row page. Its offset is calculated
from the full Atom index, and every page ID and canonical URL is checked.
The complete returned page must exactly match the corresponding Atom slice,
including the final page length. The target must be positively in the free
feed and pass the existing coherent-free classifier. Unsupported, malformed,
paid, owned, rental-expiry, duplicate, missing or shifted observations fail
closed. The existing 10-second budget covers all requests; no retries or
timeout increases were added. Full Discovery/complete-listing observations
still read every access row through the same extracted page reader.

The same production preflight passed in 1.30 seconds with one readable-product
page after the fix. A fresh production direct initialization on the same
episode reached `CONTENT` in 1.94 seconds, with one readable-product page and
`resource_consumed=false`. Diagnostic pages were closed. No operational
Catalog/Watchlist changes, ticket clicks, capture or packaging were performed.
No CLI or configuration changes are required; an ordinary Batch retry uses the
new path. Actual Batch download/packaging remains unverified for this episode.

Artificial regression coverage includes first/second/final target pages in a
1,767-episode work; exact request offset and one-page bound; count, membership,
order, identity, free-state and body-size rejection; and cancellation of a
stalled target page under a short shared deadline. The affected Comic DAYS
access/Discovery/Batch/policy/native-capture unit tests and all three artificial
browser integration files passed 313 cases in 133.33 seconds, with zero skips.
After tightening the paid-row fixture, the access file passed all 29 cases
again. `ruff check src tests --no-cache` and `git diff --check` passed.
The initial default-temp run had 77 passes and two setup permission errors;
the affected group passed using a dedicated short OS TEMP base with pytest's
cache disabled. Full pytest was not run for this site-local access fix, and
Research tests were not rerun because no PoC/probe implementation changed.

## Dummy/front prefix normalization (2026-10-28)

The direct Batch for item/source 22405, episode `14079602755444925666`, stopped
with `Comic DAYS viewer normalization exceeded its time bound`. Its metric run
`1823577ac42c43cf98693ea54517038a` showed no 403/429/5xx, zero retries and no
resource consumption. The issue was a supported body/tail preceded by an
unrecognized initial prefix, rather than a Watchlist/Discovery change.

Read-only live DOM observation found area 0 empty dummy, area 1 one full
front-link, body areas 2..23, half back-link 24, ad 25 and ordinary Colophon 26.
At slider 1/26 the old hook requested body area 2 while no body area met the
viewport threshold. A normal forward action reached slider 2 and ready areas
2/3; the next reached slider 4 and ready areas 4/5.

The `dummy-front-double` mode requires that exact prefix plus a
contiguous body-shell run, strict half-back shape, known ad/Colophon,
sliderLast equal to the Colophon index and area count equal to sliderLast+1.
The hook reports a front prefix at slider 1; initialization uses the existing
validated forward control once and accepts slider 2 only with two consecutive
render-ready body canvases. The structural first body index is 2 even after
lazy unmount. Existing leading-area-tail selection and AD/END checks are kept.
No time bound, access rule, provenance check, capture mode or output rule changed.

Post-fix production direct initialization on the same episode completed in
1.756 seconds. Bounded metadata-only traversal observed body areas 2..23 once
in order at sliders 2,4,..22, AD at slider 24 and END at slider 26.
`resource_consumed=false`. Dedicated shared-Chrome pages were closed afterward;
no ticket/purchase action, image capture, Catalog/Watchlist write or ZIP change
was performed. Normal Batch download/packaging was not run against operational
data. Artificial fixtures cover prefix skip, late-slider rewind, lazy unmount,
and malformed dummy/front/body/half-back variants with zero unsafe advances.

Validation: Comic DAYS native capture/access/Batch and artificial viewer/Ticket
integration group passed 218 cases. After adding late-slider cases and the final
empty-dummy guard, the affected prefix/normalization/initialize browser group
passed 27 cases (including the nine new variant cases), with zero skips.
`ruff check src tests`, diff checks and independent final review passed. Full
pytest and Research probes were not rerun for this site-local layout correction.
Live verification covered initialization and metadata-only traversal; operational
Batch capture/packaging remains to be retried by the operator.

## Work editor complete listing and exclusions (2026-10-28)

The GUI's complete-listing preview now calls the same validated reader as normal
Discovery: canonical episode/series identity, full/free Atom feeds, pagination
total, ordered readable-product pages and first-party access classification.
It returns every native episode latest-first, positions N..1 and a digest under
`comicdays-series:<id>` without writing Catalog or consuming an access resource.
The reader preserves the existing fail-closed network/count/order/access checks.

Discovery scopes support inclusive boundaries plus `excluded_external_ids`,
including exclusion-only scopes. Unknown IDs or IDs outside the selected interval
fail before yielding. Prepared exclusion observations are bound to Page, site,
key, Work, URL and scope for 30 seconds and consumed once. Missing, mismatched
or expired proof stops an exclusion run without rereading. Preview/preparation
does not publish Full inventory; normal Full exhaustion does, including replay.
Work editing can therefore interleave Comic DAYS segments within Magapoke without
moving Item/Source identities, completion state or archives.

Read-only shared-Chrome verification used new pages for the registered Magapoke
Planetes target and an unsaved Comic DAYS target at episode
`13932016480029865789`. Both production ListingPreviewService results were ready
and complete:

- Magapoke: 26 rows, `magapoke-title:01539`, digest
  `67ac77939c1a582aab7d1aa4afc8c55c2fdfd447799580bae8ff238277878b64`.
  PHASE24/25/26 native IDs: `331464`, `331465`, `331466`.
- Comic DAYS: 27 rows, `comicdays-series:13932016480029851126`, digest
  `55d4382057ce1ed95d5611e8f0b9b8ee1f36d61e885b347b28443dbbab450acf`.
  PHASE24/25/26 native IDs: `13932016480029898555`, `13932016480029899623`,
  `13932016480029900571`. PHASE24/25 were quota candidates; PHASE26 was paid.

The requested draft sequence is Magapoke PHASE1..23, Comic DAYS PHASE24..25,
Magapoke PHASE26. Native chapter choices remain operator-selected; different
site listing totals do not imply automatic title matching. Pages were closed;
no ticket/purchase action, capture or operational Catalog/Watchlist/ZIP write was
performed. GUI button interaction and final Batch download are not live-verified.

Validation uses artificial data and dedicated temporary Watchlist/Catalog/output:
Comic DAYS Discovery/policy/Batch/access, listing preview, Work editor, cross-site
replacement, artificial-browser listing and existing Work Ticket entry regressions
passed 202 tests (zero skipped) under a short OS TEMP base. The earlier long
workspace basetemp run passed 199 and failed one unchanged grant-only test because
its diagnostic entry_trace.json was absent; the whole selected group passed on
the shorter base. The final isolated replacement test was also rerun after test
cleanup and passed, including post-Full Source IDs/history/ZIP preservation.
Full pytest and Research were not rerun for this site-local capability addition.
`ruff check src tests` and diff checks passed. Independent review passed after
adding preview-start cache invalidation and successful/failed-preview stale-proof
regressions; the final review reported no blocking findings.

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
acquisition flags and key order directly, with archive_order or archive_segments
applied at ZIP naming.
No sync stamp or complete-listing proof gates ordinary operation or final renumber;
intermediate numbers may be provisional. Explicit scope-sync remains for deletions
and repair. DB stays v7; optional archive_segments extends saved configuration
JSON without a schema change. File/identity safeguards and
site-specific access/capture behavior are retained; no new live claim is made.

Comic DAYS provides complete-listing evidence and site-native bounded
`discovery_scope` for `archive_order` reconciliation. The adapter validates the
requested canonical episode URLs against the same complete Atom/readable-
product series listing used for Discovery. It uses the full listing's stable
latest-first identities and positions `N..1` (oldest first for numbering),
then emits only the inclusive selected range; positions remain whole-list
positions. A successful Full binds the validated native series identity
`comicdays-series:<id>` to the complete listing. Evidence is saved only after
normal iterator exhaustion and successful Catalog finalization. Incremental,
failed, or early-closed runs do not publish proof. Successful Full also reflects
the classified acquisition flags for this key; Incremental enables observed
Sources. Strict optional scope preview/apply still requires fresh matching
proof and validates ownership; those maintenance requirements do not gate Batch.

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

These commands also apply to Comic DAYS `archive_order` work after a successful
Full provides the complete listing proof. For a scoped target, use a successful
Full with the configured site-native boundary; emitted records retain their
global positions. Optional maintenance apply remains separate. Batch plan is
read-only; use the same copy paths for any separately authorized execution.

## Current implementation

The production adapter is registered as `comicdays` for direct crawl,
Discovery, and Batch policy evaluation. Discovery loads the canonical episode,
derives its series identity, validates the complete official Atom feed against
the site's pagination-information count, the complete paginated readable-
product listing, and the `free_only=1` subset. It yields the full feed in the
observed latest-first order only after all invariants pass. Sources are mapped
from first-party state to `free`, Work Ticket candidate `quota`, active Work
Ticket grant `quota` with native `access_granted_until`, `paid`, or safe
`unknown`. The Atom `updated` value is not copied to `published_at`.
The current readable-product row establishes free access before
free Atom inclusion with coherent, non-rented free state:
`can_read=true`, `is_free=true`, no ownership/unavailability, no ticket
rental, and no expiry. The live Work5 listing also emits two free rows with
`is_support_ticket=true`, numeric zero `rental_price`, and integer
`rental_term=72`; this observed supporting metadata remains `free`.

For a newly public episode with an existing ticket grant, `free` requires both
free Atom membership and current `can_read=true` / `is_free=true`. The overlap
must have `has_rented_via_ticket=true`, `is_support_ticket=true`,
`rentable_via_ticket=false`, no ownership, point rental or unavailability,
numeric zero rental price, null rental term and purchase price, and a valid
future timezone-aware rental expiry. A matching Full Discovery refresh clears
the old Catalog grant expiry. With the free Atom entry absent, this overlap
remains `unknown`.

On 2026-11-27 the shared-CDP listing for
`tsuihou-chito-fuyo-majutsushi` had 108 ordered entries and 107 in the free
Atom. Three Sources previously recorded as `quota` had this overlap:
`2550912965401934325`, `2550912964849502552`, and `2550912964849502549`.
A cookie-free request to the same listing API independently reported
`can_read=true` and `is_free=true` for all three with no ticket rental or
expiry. Production Full Discovery in an isolated Catalog seeded with the
three previous Sources completed with 108 observed, 105 new, and 3 known
(`exhausted`, no warnings). The resulting inventory had 107 free and one
paid. All three known Sources kept their Source and Item IDs, cleared their
old grant expiries, and qualified for direct access with zero quota. The
verification used only listing reads and wrote to the isolated Catalog.
The affected Discovery, live-access, Batch, and policy Unit tests passed
173 cases, and the local browser listing preview and replay tests passed
7 cases, with zero skips. Refresh the target with
`discover --key tsuihou-chito-fuyo-majutsushi --mode full` using the existing
Catalog and Watchlist settings.

A free-feed entry with false `can_read` or `is_free`
instead uses the validated native ticket/grant classifier, the strictly observed
`paid` shape, or safe `unknown` as described
above. Other malformed or contradictory combinations fail closed before any
record is yielded. Work Ticket GraphQL may explicitly return
`series.ticket=null` for a work with no Work Ticket contract. That state is
preserved as Ticket-not-present (`is_charged=None`) and is accepted only for a
direct target that is also present in the authoritative `free_only=1` feed and
passes the coherent free readable-product checks. A missing field, malformed
Ticket value, or Ticket-less non-free target remains fail-closed. Target-local
quota and post-click consumption observations still require a Ticket object,
so an absent Ticket can never be interpreted as an uncharged or consumed Ticket.
For normal Batch/direct initialization, a present Ticket object is now followed
by the target-local GraphQL and viewer-DOM contract without refreshing the
complete work listing. Only the explicit `ticket: null` branch reads the
bounded full Atom, free-only Atom and pagination total, followed by the target's
one 50-row readable-product page. Every page ID and canonical URL is validated,
and its length/order must exactly match the corresponding full-Atom slice.
The target must have both free-feed membership and coherent free state. All
requests share the unchanged access deadline, and missing or inconsistent data
fails closed without another page scan. Discovery retains complete access-row
validation for the whole work.

The shared-CDP direct verification on 2026-10-08 for item `21804` completed
from the initial page through packaging. The adapter used the target-local
Ticket/DOM path and did not stop on the previously observed full-listing
observation timeout; the run completed without a Ticket purchase operation.

The viewer adapter supports the observed horizontal RTL canvas viewer. It
selects only the current slider spread's logically expected canvas-bearing page
areas. Capture attempts lossless JPEG coefficient reconstruction first, then
uses exact canvas-to-blob provenance for all reconstructed PNG parts, and
falls back to locator capture for the entire spread when provenance or pixel
mutation safety cannot be proven. A body spread is complete only when every
expected area is visible with exactly one ready canvas; a missing or hidden
second area remains loading. The 20-page leading-area live variant uses body
areas 1..20 with sliders 1, 2, 4, ..., 20 and terminal sliders 22/23. A
  front-prefix-tail variant supports several forms. The `dummy-single` form
  observed on episode 21652 has one dummy area and two exact `front-link-page`
  areas before the body, followed by `back-link-page` full, `back-link-page`
  half, ad, and colophon areas. Its slider 1 is the front-link prefix, slider 2
  is the first single body area, and slider 4 onward uses the ordinary body
  spread mapping. The `two-front-double` form has two exact front-link areas
  with no dummy, followed by the same body and terminal structure. Its slider 1
  is the prefix; the validated forward control moves once to slider 3, where
  the first two consecutive body areas form the first spread. The variant is
identified from that exact prefix, the contiguous body-area shells, and the
ordered tail; it does not require the first mounted body canvas to remain at
area 2. Canvas-backed areas, empty lazy-mount shells, and `page-image
js-page-image` placeholders are allowed inside the validated body range,
while unknown `page/js-page` panels, extra front links, and paid controls fail
closed. Normal two-front spreads require exactly two consecutive areas whose
viewport intersection ratio meets the existing readiness threshold, excluding
clipped neighbors. At the tail boundary, the observed single final body area
is accepted only when it is the structural last body area immediately before
the full/half back-link pair; ordinary body states remain two-area spreads.
The `single-front-body` form starts with body area 1 already visible beside one
front link and uses `now-1, now` to select later two-area body spreads. With an
odd `sliderLast`, it keeps the remaining single body area beside the full back
link, then confirms the half back link and ad before the Colophon.
The `dummy-front-full-back` form selects `now, now+1` at even body sliders and
keeps the last single body area beside the full back link. Its known tail is
the half back link and ad at `last-2`, followed by the Colophon at `last`.
The `two-front-half-back` form has two full front links at slider 1, a
contiguous odd body run, one half back link, an ad and the Colophon. The
advertised even slider count equals the area count. The validated forward
control advances once to the first ready body pair at slider 3. Later body
sliders advance by two and select areas `now-1, now` until the single final
body area beside the half back link at `last-3`. The next spread at `last-1`
must visibly contain the validated ad and Colophon together before `END`.
Empty body shells preserve the layout while canvases are lazily mounted.
Clipping-aware visibility excludes neighbors, and a missing or skipped spread
fails within the existing bounds. The ordinary direct crawl and Batch use
this form with their existing CLI/configuration and output format.

Shared-CDP verification on 2026-11-28 confirmed sliders `1 → 3 → 5 → 7 → 9`
for Home Room Special (item 59193, source 59500). The episode was live-free.
The production direct crawl reached `END`, and the isolated ZIP contained
five readable JPEG entries with valid CRCs and a matching completion status.
The normal Batch and its Catalog were outside this verification run.
Comic DAYS Unit and browser Integration passed 474 cases with zero skips.
The new browser cases cover rewind, lazy canvas mounting, clipped neighbors,
malformed layouts, missing ad visibility and a skipped final body spread.

Terminal state requires a completed forward
transition to the visible colophon with no active body canvas. URL changes are
reported as `NEXT_CONTENT`. Render readiness is tracked separately from native
provenance: incomplete or one-sided spreads remain `LOADING`, while a
completed but unsafe canvas uses the whole-spread locator fallback. Initialization
positively identifies the horizontal viewer and requires a numeric slider within
the advertised range. Because the shared profile can reopen at the colophon with
no active body canvas, it rewinds with the validated backward control until
slider position 1, then waits for the first fully ready spread. Missing, invalid,
or non-progressing slider/control state fails within the bounded initialization
timeout. The same monotonic deadline covers viewer observation, control
inspection/clicks, transition waits, and final readiness; initialization cannot
  return while the slider is later than position 1 for ordinary layouts or before
  the first body slider for the front-prefix-tail layout. The `dummy-single`
  form normalizes to slider 2. The `two-front-double` and `two-front-half-back`
  forms normalize to their first body pair at slider 3. The
  `dummy-front-full-back` form normalizes to its first body pair at slider 2.
  These forms use the validated forward control once and leave front-link anchors untouched.

The live granted viewer also has a non-body tail between content and the
colophon: body slider 17 advances to slider 19 with one on-screen
`js-back-link-page` (two images, no canvas, wrapped by exactly one
`link-page-content`) and one on-screen `js-page-ad` (two iframes, no canvas,
wrapped by exactly one `ad-nav-area-wrap page-content`), then advances to slider 21 with a visible
`#viewer-colophon` and no active rows; its ten images are under exactly one
`back-matter-content` child. The leading-area variant also accepts exactly one
iframe with exactly two `.js-ad-container` slots in the same known ad wrapper,
as observed in item 37739's saved failure. The adapter treats only these known
viewport-intersecting patterns as `AD`, tracks the actual pre-advance slider,
and requires bounded monotonic progress. Unknown, blank, paid, mixed, repeated,
or retrograde panels fail closed and are never captured or clicked.
Colophon validation has two explicit resource families. A simple ordinary
`#viewer-colophon` has exactly ten direct images, and a simple Colophon whose
area has the `point-gettable-episode` class has exactly eleven. The live
recommendation form has exactly one `viewer-colophon-info-wrapper` and one
`days-viewer-colophon-recommend` block; ordinary recommendation thumbnails may
vary in count, while the point-gettable form requires one
`reading-completion-point-img` plus ten recommendation thumbnails. All forms
retain the single outer `back-matter` and `back-matter-content` structure and
reject canvas, iframe, unknown children, or unmarked image surfaces. Item `22362` observes the
`leading-area-tail` sequence `body -> back-link-half -> ad -> point-gettable
Colophon`; the adapter accepts this exact sequence and ends at the validated
Colophon without another forward action. Eleven images without the marker,
or any other image count, remains unknown and fails closed.
The front-prefix-tail variant instead observes body slider 6 advancing to
slider 7 with an on-screen full back-link and half back-link, then advances to
the validated ad/colophon pair at slider 9. The full back-link has one link
slot/image and the half back-link has two; the adapter keeps both distinct and
does not accept malformed resource counts or unknown on-screen panels. In the
two-front-double form, the body canvases may be unmounted by the time the tail
is observed; the adapter retains the structural prefix and validates the tail
  from its ordered DOM regions instead of requiring a body canvas to remain.
For long episodes, the same prefix remains authoritative after intermediate
lazy unmounts: the verified item `21750` body range is areas 2..42. Its
slider 17 state selects areas 16/17 while clipped areas 15/18 remain excluded;
slider 41 selects 40/41, slider 43 keeps the final area 42 as content while
the back-link pages enter the viewport, slider 45 validates
full-back/half-back/ad/colophon as `AD`, and slider 47 validates the colophon
as `END`.

An additional non-prefix terminal variant is `series-like-tail`: the ordered
DOM is `body -> back-link-half -> series-like-page -> ad -> colophon`. The
series-like region must be the exact `test-series-like-page` area containing
one `series-like-page js-show-after-load` page with the two known direct blocks
`series-like-content` and `like-page-app-content`, one image, one anchor, and
one episode-like button, with no canvas, iframe, or extra child. Its preceding body
range is derived from the validated tail and may contain empty lazy-mount
placeholders; it is not inferred from the first currently mounted canvas. The
tail is accepted only when the half back-link, series-like page, and ad are
consecutive and on screen with the expected resource counts, and the series-
like page is included in the known-page set so it is not rejected as an
unknown panel. Item `22431` exposed this structure: areas 0/1..22/23/24/25/26
were dummy/body/back-half/series-like/ad/ordinary-colophon, with slider 1/26.
The initial failure was therefore a site-local layout mismatch in both the
series-like page shape and the recommendation Colophon, not a network or
Ticket operation; malformed or paid variants remain bounded fail-closed. The
shared-CDP direct verification on 2026-10-07 then completed item `22431` from
the first body page through `END`, produced
`output/Books/漫画/税金で買った本/186-税金で買った本-１８５冊目 Ｌｉｂｒａｒｙ Ｉｎｓｔｒｕｃｔｉｏｎ ｆｏｒ ｌｉｂｒａｒｉａｎｓ-ずいの系山冏.zip`,
and recorded 424 requests with no 403/429/5xx responses or purchase
mutation.

The direct shared-CDP verification on 2026-10-06 for item `21654` completed
through colophon. It recognized slider 1 as the two-front-double prefix, made
one validated forward action to slider 3, retained the first spread (areas 2
and 3), captured the following spread (areas 4 and 5), and validated the
full-back/half-back/ad/colophon tail. No ticket purchase, paid operation, or
front-link anchor click occurred; the run recorded 355 requests with no
403/429/5xx responses. The resulting long-title archive used the conditional
titleless filename
`101-夏休み特別休載漫画-業務用餅六志麻あさｋｉｓｕｉ.zip`, its status JSON used
  the same stem, and the Catalog Artifact locator was `present`.

The shared-CDP direct verification on 2026-10-06 for item `21750` completed
the long-body variant through `END` and packaging. It retained the first
spread after the single safe forward action, crossed slider 17 after lazy
body mounting changes, retained the final body at slider 43, and validated
the full-back/half-back/ad/colophon sequence at sliders 45/47. The run saved
41 body pages, produced `005-第５話-業務用餅六志麻あさｋｉｓｕｉ.zip`, and wrote
the matching `crawl-status` stem under the existing title directory; the
Catalog Artifact locator was `present`. It made 470 requests with no
403/429/5xx responses and performed no ticket purchase, paid operation, or
front-link anchor click.

The shared-CDP direct verification on 2026-10-07 for item `22358` completed
the normal free path after the Work Ticket GraphQL response explicitly
returned `series.ticket=null`. The target was present in the authoritative
`free_only=1` feed and its coherent free row allowed direct capture without
any DOM fallback or access-control operation. It saved two pages, reached the
normal terminal state, produced a ZIP and matching `crawl-status` stem, and
stored a present Catalog Artifact. The run recorded 308 requests with no
403/429/5xx responses or retries; no Ticket, purchase, or paid operation was
performed.

The shared-CDP direct verification on 2026-10-07 for item `22362` completed
the previously failing leading-area variant. It retained 38 body pages,
recognized slider 40/41 as `back-link-half -> ad -> point-gettable Colophon`,
and reached `END` without a further forward action after the Colophon. The
run produced a ZIP and matching `crawl-status` stem under the existing title
directory, with a present Catalog Artifact. It recorded 419 requests with no
403/429/5xx responses or retries and no `Viewer_PurchaseViaTicket` or paid
operation.

Phase3A research used the hook's exact source URL/id and draw generation and
isolated source bytes from the current shared-CDP viewer. The sampled JPEGs
were baseline SOF0, 1125x1600 for free/granted samples and 1127x1600 for the
target episode. They were either grayscale 1x1 or three-component Y/Cb/Cr
4:4:4, all with 8x8 MCU blocks. The runtime mapping is 16 tiles of 280x400
(35x50 coefficient blocks), covering 1120x1600; the final coded block column
is preserved as the 5px or 7px visible right edge. Production now attempts
this coefficient reconstruction first. It requires exact geometry, a
bijective block mapping, source APPn/COM preservation, unchanged quantization,
sampling, colorspace, SOF, and exact post-write coefficient readback. The
writer may re-encode DHT entropy tables, and may remove one observed leading
duplicate JFIF APP0; any other marker change, post-scan marker, unsupported
sampling/progressive source, malformed input, or unsafe canvas falls back to a
whole-spread reconstructed PNG and then locator capture. JPEG and PNG parts
are never mixed within one spread. The bounded source report is
`output/comicdays_phase3a_report/report.json`; current live reports record
capture mode and exact manifest/ZIP audits.

The same lossless path now has one explicit additional geometry whitelist for
the observed 720x1024 grayscale variant: sixteen 176x256 tiles cover
704x1024, preserving the two untouched right-edge coefficient columns. This
variant must be baseline 8-bit, one-component 1x1 sampling; color, subsampled,
progressive, malformed, incomplete, or non-8px-aligned inputs still fall back
to reconstructed PNG. The bounded 2026-10-06 proof used areas 1, 2, 16, and
17 with coefficient readback, metadata/SOF/quantization/sampling/colorspace/
progressive checks, and exact decoded JPEG/PNG pixel equality. The compact
metadata report is `docs/research/comicdays_png_fallback_20261006.md`.
The post-change bounded crawl of the requested 22-page episode reached `END`
with 22 native JPEG pages, including atomic two-part spreads; the same crawl
had 22 reconstructed PNG pages before this whitelist and no locator fallback.

The free 32-page regression has indexed back-link/ad wrappers at areas 33/34
and a visible colophon at area 35 while the slider reports 35/36. The adapter
accepts that observed colophon as terminal; it does not issue another forward
action after it, since a read-only live check showed that such an action can
leave the canonical viewer scope.

The current Comic DAYS policy supports `work_ticket` and `premium_ticket`.
The Work Ticket retains
work-scoped state, `quota_limit=1`, non-deferred quota execution, a 23-hour
cooldown, and `after_observed_consumption` commits. Discovery records the
site's observed 72-hour `rental_end_at` when a grant is active. Generic
observed-consumption commit uses the conservative 71-hour
`access_grant_until()`; a later fresh Discovery refreshes the exact native
expiry. Planner ordering remains the existing Catalog ordering, with at most
one Work Ticket candidate per work. Premium candidates have no local per-Work
limit; their live account stock bounds the selected pool before individual
entry. The stock resolver passes Work Ticket pools through without network
access. Discovery full remains the candidate-state authority.
An episode URL supplied for live verification is the seed for full Discovery
of its native work; the natural Planner candidate may be another episode in
that work. The Catalog classification and existing Planner ordering are kept
unchanged.

Normal quota Batch opens the selected episode once, validates the target-local
identity and contract, uses the exact visible/enabled Work Ticket control once,
confirms positive debit plus unlocked viewer evidence, and continues crawling
on that same Page. Grant-only uses the same entry path, records the resource
state, leaves the Item pending, and creates no Artifact. It requires the unique
visible/enabled Work Ticket control,
matching episode/work identity inside the target locked
`section.private-viewer.js-viewer[data-json-url]` JSON scope and unique
`.read-button-container`; the unlocked capture viewer uses the separate
`section.viewer.js-viewer` scope. The sibling
`[data-aggregate-id][data-type="episode"]` surface binds the work. A separate
paid control may coexist only when its price attributes are explicit and it is
never used; the Work5 preflight observed a separate 90pt purchase control.
If the exact target Work Ticket control is temporarily hidden immediately
after the ticket query, the adapter performs a bounded, read-only
re-observation window. This is allowed only when there is one matching locked
viewer, one enabled series-ticket button with the expected rental id and
button behavior, no identity conflict, and no more than one purchase surface.
It never clicks while the ticket button is hidden. Once it becomes visible,
the existing exact-control validation is still required. A persistent hidden
control, duplicate control, malformed identity, or paid/ambiguous structure
remains `unknown` and fails closed; it is not reinterpreted as positive paid
state during viewer hydration.
It clicks once only, latches the first positive native rental and
work-level debit/recharge observation. The common positive confirmation
requires the canonical target episode, work, and viewer JSON identities to
match, exactly one visible normal viewer with no private viewer, the target
Work Ticket control to be gone, and `chargedAt` to be newer than both the
pre-click value and current observation time. Grant-only does not require
body/capture readiness. Normal quota continues on the same Page into the
existing initialize, viewer normalization, and capture guards; if those
guards fail closed, the recorded consumption is retained.

For the 2026-10-06 race investigation, `ComicDaysAdapter` keeps a bounded
metadata-only `ticket_trace` (160 events) and clears it in `configure_run()`.
It records navigation/entry timing, ticket GraphQL status and elapsed time,
sanitized DOM viewer/control state, the pre-click decision, click return/error,
state-changing plus final post-click polls, and confirmed/unconfirmed entry
outcomes. It never stores GraphQL bodies, cookies, authorization values, HTML,
or image bytes. Failure diagnostics expose this trace through the existing
`adapter_debug` metadata. Generic successful grant-only execution writes the
same adapter metadata to `diagnostics/entry_trace.json` with candidate identity
and resource fields; no access or capture semantics are changed by this
instrumentation.
Discovery and Policy never click or consume an access control. A
candidate-local Catalog/live identity mismatch skips only that candidate with
`comicdays_discovery_refresh_required`; no alternate candidate or paid fallback
is attempted for that candidate. A changed or unknown Work Ticket contract is
the pass-wide stop case. Positive `isCharged=false` is a separate
`work_ticket_cooldown` outcome. The dated live evidence below predates this
then-current Work Ticket flow; resolver/replan references there are historical.
Current isolated Test A evidence (2026-10-04) used seed
`12207421984217275863` and the natural Planner quota episode
`12207421983943213206` in work `comicdays:series:12207421983893924879`.
Grant-only opened the candidate once and recorded one exact Work Ticket click,
positive native debit plus unlocked target evidence, zero paid operations, and
zero resolver calls. The Item remained pending and no Artifact was created.
The CLI then returned `AccessConsumptionUnconfirmedError` after the positive
consumption latch; no second click or same-work retry occurred. The isolated
Catalog retained the resource timestamp. The policy's calculated 71-hour
fallback is `2026-10-07T16:35:36.501568+09:00`; its pre-Discovery source
snapshot was not captured. A complete post-grant Discovery refreshed native expiry and
`access_checked_at`. Adapter instrumentation recorded three small ticket
GraphQL checks and zero adapter whole-work listing calls. The browser page's
own JavaScript emitted 31 Atom/readable-product requests; these are separated
from crawler-side adapter traffic in
`output/tmp/comicdays_phase2a_liveA_20261004/evidence/request_classification.json`.
The bounded diagnostic then observed the correct normal viewer and identity but
the capture hook stayed incomplete with
`expected_body_area_not_visible_or_extra` (expected area 2 and no visible body
areas). This was the normal-crawl readiness failure reproduced on the initial
slider state. The 2026-10-06 fix keeps the capture hook fail-closed for
unexpected or non-contiguous visibility, but accepts slider position 1 when
exactly two consecutive body areas starting at the first body area are visible;
that is the observed initial double-page spread without a leading dummy area.
The corresponding browser regression covers the initial double spread and the
existing single-page and later-spread families. Grant-only confirmation still
uses the separate target-local debit/unlock evidence and does not depend on
capture readiness.
The 2026-10-06 shared-CDP direct Batch crawl of episode
`12207421983796398402` used the new front-prefix path, saved 43 native pages,
reached `END`, and completed Item/source 21652. Because the normalized work
title is at least 50 characters, the resulting titleless ZIP and matching
`crawl-status` JSON were persisted under the existing
`genre/title` directory; the absolute archive path was 193 characters and the
Catalog Artifact was `present`. The first captured identity was slider 2 /
area 3 and the final body identity was area 44,45. No ticket purchase or
front-link anchor click was performed.
The historical A/2R/3P raw directories under `output/tmp` are currently
unavailable; the original Catalogs, raw events, and positive-consumption files
cannot be revalidated. The reviewer verified the A evidence before the raw
artifacts disappeared, but the disappearance cause and any recovery location
are unknown, and no raw evidence was reconstructed. Future B/C evidence uses
an explicit protected task directory outside `output/tmp`.
The protected 2026-10-04 normal quota Test B then used source165
(`10834108156719217950`) in work
`comicdays:series:10834108156713445245` from the protected task directory
`output/comicdays_one_navigation_liveB_20261004_protected_1859/`. The real
Planner/Executor/Runner/Adapter path used one crawler target navigation and
one `Viewer_PurchaseViaTicket` mutation with positive debit/unlock evidence,
zero paid/premium operations, and no resolver/replan. The same Page captured
28 native JPEG pages, reached `END`, packaged a CRC-valid ZIP, and completed
the Item with a present Artifact. Adapter target GraphQL checks were 3 and
 adapter whole-work listing calls were 0. Raw AccessEvent classification
 recorded 31 page-JavaScript listing requests (Atom 28,
 `readable_product_pagination_information` 2, and
 `pagination_readable_products` 1); the harness's limited marker pattern
 counted 30. Page.goto and Locator.click were not directly instrumented: the
 one crawler target open is inferred from target-document ordering, and the one
 exact ticket click is inferred from the single `Viewer_PurchaseViaTicket`
 mutation plus positive debit/unlock evidence because reload removed selector
 metadata from the DOM listener. The protected audit is
`normal_batch_report.json` in that task directory, with a pre-package output
copy under `evidence/normal_batch/pre_package_output`. The B-run snapshot was
Ledger A=1, B=1, C=0; the corrected grant-only Test C below brings the current
task ledger to A=1/B=1/C=1.

The corrected isolated 2026-10-04 grant-only Test C used seed
`12207421983645809730`; full Discovery selected source39, episode
`2550912965783608326`, in work `comicdays:series:14079602755643699323`.
The production CLI exited successfully after one positive debit/unlock, left
 the Item pending, created no Artifact or images, and persisted the work resource
 state. The `consumed_at + 71h` value was calculated from policy; a separate
 pre-refresh source/SQLite snapshot of that value was not persisted. A second production
grant-only run selected another same-work quota candidate but stopped at the
Catalog-only `work_ticket_cooldown` gate with zero page, goto, click, or request
activity. A subsequent isolated full Discovery observed 63/63 and refreshed the
native expiry to `2026-10-07T19:22:14+09:00`.

 Durable page AccessEvents recorded three site-JavaScript
 `Viewer_SeriesTicketQuery` requests; the adapter-specific GraphQL call count is
 unknown because its wrapper output was not persisted. The quota path has zero
 whole-work adapter calls by code-path verification, rather than a persisted
 runtime counter. The C harness installed direct `Page.goto` and `Locator.click` wrappers, but a
harness-only nested-async error while writing post-Discovery output lost those
in-memory callback records. Durable production AccessEvents recover one
crawler target open, one same-target site transition, one
`Viewer_PurchaseViaTicket` mutation, and zero paid mutations; the report marks
these recovered counts separately from direct wrapper callbacks. Full audit:
`output/comicdays_grant_only_liveC_20261004_protected_1920/grant_only_report.json`.
The charged ticket state must include a native `chargedAt` baseline before a
click; a missing baseline is unknown and fails closed. Executor also rejects a
populated candidate external ID that differs from the current Catalog source
before any page is opened.
Comic DAYS Batch treats `Work.work_key` as the site-neutral stable Catalog
identity. Quota and grant-only execution therefore accepts arbitrary stable
keys such as `uchu-kyodai`; it neither rewrites the key during Discovery nor
uses it as the native series identity. Before a Work Ticket click, the adapter
checks the Catalog `Source.external_id` against the canonical episode URL and
then validates the live episode URL, native series/aggregate binding, private
viewer, ticket control, and viewer JSON as one target-local site-native
identity. The live series ID is used only for that page-local evidence and is
never compared with `Work.work_key`.

Candidate-local identity or locator mismatches use
`comicdays_discovery_refresh_required` with `stop_resource_pass=False`; they
skip only that candidate, do not click, and do not record consumption. A
changed/unknown Work Ticket contract such as a non-72-hour rental remains a
pass-wide stop. Work Ticket cooldown remains work-scoped (`work_id × site ×
resource`) and is written only from confirmed native consumption via the
`after_observed_consumption` path. Free/direct candidates may use arbitrary
Work keys as well.

The repaired live verification used the shared CDP endpoint and isolated
output/library paths. It captured 32 pages and reached `END`; manifest and
progress were copied before packaging to
`output/comicdays_c2_live8_evidence/`. The archive in
`output/comicdays_c2_library8/` matched all manifest fingerprints and
dimensions. The first identity was area 1 / slider 1 and the last body identity
was area 32 / slider 33; the following terminal state was the visible colophon.

Status: **PHASE 5 FINAL SAME-NORMAL-CLI GRANT→REPLAN→DIRECT CRAWL VERIFIED / 4 TICKETS TOTAL / PAID 0**

The fresh temporary-Catalog production CLI direct Batch check for already-
granted work2 completed 17 native body pages, reached `END`, produced a
17-entry ZIP with valid CRCs, completed the Item, and stored a present archive
Artifact. The Catalog has no `quota_resource_states` row because no grant was
needed. Fresh Discovery afterward preserved completion, the native
`access_granted_until`, and the Artifact while updating `access_checked_at`.
The bounded 2026-10-03 Phase5B production CLI run completed work1 free Phase A
with 32 pages and an archive, then consumed exactly one Work Ticket for work4
source168. The native grant and work-scoped resource state were persisted, but
the run stopped at the first post-grant viewer readiness check before Phase C;
no retry or extra ticket was made. A production-hook cold navigation probe on
the already-granted episode observed 42 total native page areas and the first
render-ready body row at about 2 seconds. Fresh Discovery then refreshed the
exact native 72-hour expiry and advanced `access_checked_at`; Item168 remained
pending. That historical third-ticket run stopped before Phase C; the later
authorized fourth-ticket Work5 run verified the complete same-normal-CLI
grant-only → replan → direct crawl → packaging flow.

The subsequent non-consuming Phase5C recovery used the same isolated Catalog
and selected source168 as a direct active-grant candidate. It completed 38
native PNGs, reached `END`, packaged a verified ZIP, completed Item168, and
left the Work Ticket resource timestamp unchanged. Fresh Discovery preserved
the completed Item/Artifact and exact native expiry while advancing
`access_checked_at`. A fresh Work5 Discovery then validated 77 records (1
paid, 4 free, 72 quota). Its real BatchPlanner/resolver preflight selected
source75, verified native integer term 72, `isCharged=true`, canonical episode
and work identity, one exact visible/enabled ticket control, and a distinct
paid control. This was the read-only preflight before the authorized fourth
ticket; the subsequent normal Batch run completed the flow with source75.
Across four tickets, paid operations remained at zero.

A separate fresh work1/work4 preflight used the real `BatchPlanner` ordering:
one direct source and 159 deferred Work Ticket candidates. The resolver
skipped work1 because its resource was on cooldown and selected work4 source
168, episode `13933686331677356244` (the actual order-3 candidate). Its native
72-hour term, ready resource, canonical identity, exact visible/enabled locked
ticket control, and distinct paid control were verified read-only. The later
bounded Batch run used exactly one ticket for this candidate; paid operations
remained at zero.

The quota entry stage keeps one shared 10-second monotonic page-change budget
across pre-observation, control/click, native grant confirmation, and viewer
readiness; a separate 3-second read-only recovery window is used only after a
possibly dispatched click. Ordinary quota initialization also needs metadata
and viewer normalization, so the Runner-facing site-local budget is 35 seconds
including those stages and headroom, without changing the page-change default.

The 2026-10-03 read-only/controlled live evidence used work
`2550689798737278979` (episode `12207421983645809792`) and work
`2551460909766308490` (episode `2551460909766314566`). Each observed grant
lasted 72 hours via native `rental_end_at`; the Work Ticket resource became
ready again after 23 hours via its separate `chargedAt` signal. The first
work's successful click run lost its durable click-result file during an early
helper iteration; the later repair on work2 retained an atomic pre-state,
exact-control guard, `Viewer_PurchaseViaTicket` operation, post-state, refresh,
and new-page evidence. No paid operation was executed.

The final current-code direct live run used fresh isolated paths under
`output/comicdays_c2_final_*`. `CrawlerRunner` returned `END` with 32 native
PNG outputs. Manifest identities covered ordered unique area IDs 1 through 32;
all outputs were 1125x1600 and native. Before packaging, manifest/progress and
RunResult evidence were copied to
`output/comicdays_c2_final_evidence13/`. Normal packaging produced a 32-entry
ZIP with valid CRCs and matching manifest SHA256/dimensions; the crawl source
directory was removed after successful packaging.
The bounded normal Locator probe observed a 1008x624 viewport at DPR 1.5,
recorded center hit-testing and `trial=True` success for three forward
transitions, and retained its script as
`output/comicdays_forward_stability_probe_v2/probe.py`. A subsequent fresh
current-code crawl produced the same per-page SHA256 sequence as the earlier
C2/C3 archives; the crawl harness did not claim to enforce that viewport. The
earlier 1-second actionability failure remains an observed failure without a
definitive root-cause claim.

The final C3 E2E used the registered Discovery, Policy, and viewer Adapter
registries with the explicit experiment Catalog
`catalog_comicdays.sqlite` and an isolated watchlist under
`output/comicdays_c3_e2e11/`. Discovery completed with 79 sources: four
currently `free` and 75 `unknown`; the full feed count matched the observed
pagination total. The normal Batch plan selected the target episode as a
`direct` candidate with `consumes_quota=false` and no quota resource. The
registered `BatchExecutor` then persisted a successful `CrawlRun`, completed
the Item, and stored a present archive Artifact. It reached `END` with the
ordered body areas 1 through 32, native 1125x1600 PNGs, and a 32-entry ZIP
whose CRCs, SHA256 values, and dimensions matched the pre-package manifest.
Retained evidence is under `output/comicdays_c3_evidence11/`; no ticket,
point, coin, purchase, login, or next-episode action was used.
The isolated C3 watchlist deliberately supplied a stable label as the initial
Catalog Work title. The library directory therefore follows the explicit
Catalog metadata, while the titleless ZIP filename uses the order/author
components because the title exceeds the 50-character threshold, and the
manifest `content_context.title` records the verified Comic DAYS page title.
Shorter titles include the title in the same stem. This preserves the documented
field-level metadata precedence while retaining the observed series title in
crawl output.

The production hook reports render readiness only after the latest full-base
generation has the observed four-column by four-row, non-overlapping integer
tile grid in both source and destination rectangles, preserving only the
narrow right edge.  An arriving subset or area sum/percentage is insufficient.
`wait_for_change` also requires slider/page-area progression and a fully ready
spread, so same-area repaint does not advance.  The
artificial Chromium integration covers rewind from a resumed slider, a
two-canvas RTL spread, one-side-unready loading, a safe outside spacer, unsafe
mutation fallback, ad exclusion, the `CrawlerRunner` path, `END`, and URL-change
`NEXT_CONTENT`.

Canvas width/height assignment and `clearRect` conservatively invalidate the
observed draw/readiness trace; a complete redraw is required.  A `clip()` call
is sticky native-unsafe across later full-base/tile generations until an actual
canvas width/height assignment or `CanvasRenderingContext2D.reset()` is observed;
`clearRect` does not clear the canvas clipping region.  Native source-body deadlines
remain active through `arrayBuffer()` and clear in `finally`; the browser
integration includes a headers-success/stalled-body case proving abort and
settlement.
Readiness also withholds a composition drawn under the persistent clip or a
fully suppressing supported-state case such as `globalAlpha=0`; a clip applied
only after an already complete composition remains eligible for whole-spread
fallback capture.

This note records the bounded C0 and C1 access/listing live observations for the target episode
`https://comic-days.com/episode/2550689798754939004`.  The probe was run on
2026-10-02 through the shared Crawler Chrome CDP endpoint using
`poc/comicdays_probe.py` and `poc/comicdays_c1_access_probe.py`; the redacted
reports are under `output/comicdays_probe_c0i/` and
`output/comicdays_c1_access_probe_v5/`.  Capture/terminal evidence is under
`output/comicdays_c1_capture_probe_v13/`.  It did not launch Chrome, select a profile, log in,
or click any ticket, point, coin, purchase, or next-episode control.

## Observed identity and listing

- The target is episode ID `2550689798754939004`, titled `第１話 かみあそび？`.
- The page exposes a series RSS link whose series ID is
  `2550689798737278979`; its corresponding Atom endpoint is
  `/atom/series/2550689798737278979`.
- The Atom response was HTTP 200 and contained 79 entries in latest-first
  order.  Each entry supplied a stable `comicdays:episode:<id>` identity,
  canonical `/episode/<id>` link, title, and updated timestamp.  The target
  appeared as the oldest observed entry in this feed.  The feed did not expose
  an access classification in the fields inspected.  `updated` is retained as
  feed metadata only; no publication-date meaning was established.
- The page also fetched `/api/viewer/readable_product_pagination_information`,
  which reported `is_support_ticket=true`, `per_page=50`,
  `readable_product_index=0`, and `readable_products_count=79`.
- The page issued `GET /atom/series/2550689798737278979?free_only=1`.
  This official free-only response was HTTP 200 and contained four entries in
  latest-first order: episode IDs `12207421983645809804` (第78話),
  `12207421983645809798` (第77話), `2550689798754939012` (第2話), and
  `2550689798754939004` (第1話).  The C1 parser was tested against an inline
  Atom shape containing a CDN thumbnail link followed by a canonical episode
  link; it selects the `/episode/<id>` link and verifies the ID relationship.
- The volume page showed the separate paid-book state `ログインして読む 795pt`.
  No login, point purchase, bulk purchase, ticket, or other access control was
  clicked.  The paid volume state must not be confused with the free-only
  episode listing.
- The free-only Atom response proves a positive site-native free-listing signal
  for the four current entries, including the target.  For this target work,
  the full Atom feed was validated against the observed readable count of 79;
  completeness/generalization for other works, expiry/rotation behavior, and
  whether a free episode can ever transition to a ticket gate remain
  unverified.

## Observed viewer

- The viewer root is `section.viewer.js-viewer` with
  `data-json-url="/episode/<id>.json"`; that JSON URL returned HTTP 400 in this
  guest probe and is not a usable listing/source contract.
- The viewer is horizontal RTL: `.content-inner.scroll-horizontal.js-horizontal-viewer`
  contains `.image-container.js-viewer-content.is-spread` and 36 page areas,
  followed by a back-matter `#viewer-colophon` area.
- The initial slider state was page 1 of 36.  Five canvas page images were
  initially mounted; each observed canvas was `1125x1600` and had class
  `page-image js-page-image`.
- The normal forward control is `.page-navigation-forward.js-slide-forward`.
  A bounded sequence of 17 forward clicks advanced the slider by two pages at
  a time from 1 through 35 without changing the episode URL.  As pages became
  active, the site loaded HTTP 200 JPEG responses from the CDN
  `/public/page/2/` route.  The first content canvas is area 1; initial area 0
  is an image-only prefetch/link slot.  At slider 35/36, areas 33 and 34 are
  image/blank terminal-side slots and area 35 is the visible
  `#viewer-colophon`; these are not additional manga canvases.
- The bounded terminal-resume probe in
  `output/comicdays_terminal_resume_probe_v8/report.json` confirmed free-feed
  membership, normal forward progression from slider 1 to the viewport-visible
  colophon at slider 35/36, and a visible backward control with no episode href
  or forbidden access label. One backward action moved to slider 33, and bounded
  backward actions returned to slider 1 with body canvases restored on the same
  episode URL. Before every forward/backward activation it revalidated free
  membership, the exact episode path, a single visible control, and the absence
  of an episode href or forbidden access label; unsafe or ambiguous cases stop
  with zero control clicks. Its DOM click fallback is used only for the
  validated terminal backward anchor because Playwright actionability was
  obstructed there. The probe did not click any episode link or access control.
- The page visibly included `作品チケット対象（ログインが必要です）` and the
  API reported ticket support.  C1 now has the official `free_only=1` episode
  signal, but no ticket action was invoked and no positive ticket-consumption
  or no-consumption transition was inferred.

## Source and capture evidence

The target uses HTTP 200 `image/jpeg` page responses, but the displayed
`canvas.page-image.js-page-image` has no usable network source.  The site
decodes each response into a `blob:` image and draws a full 1125x1600 base
followed by a 4x4 grid of 280x400 tiles.  The source/destination rectangles
were recorded from runtime `drawImage` calls; the observed tile placement
transposes the grid while the base preserves the untiled five-pixel edge.
The strict research extractor now requires one canvas identity, one latest full
base generation, all 16 exact tiles, matching source identity, identity
transform, source-over/alpha-one/no-filter state, integer equal-size
rectangles, and complete non-overlapping source/destination bijections.  It
rejects mixed/incomplete sequences, later incomplete redraws, extra
`drawImage` calls, and in-canvas tile mutation; only a draw proven wholly
outside the canvas with a safe identity state may be ignored as a spacer.
The C1 research hook did not monitor `clearRect`/`fillRect`; the production hook
now records destructive mutations and resets conservatively.  After selection, the probe fetched
the exact in-page `blob:` URL for
the selected visible canvas probe ID: first area 1 selected probe/canvas 1
(509,643 bytes, diagnostic MAE about 16.8), normal spread area 4 selected
probe/canvas 4 (479,795 bytes, MAE about 11.3), and final content area 32
selected probe/canvas 32 (520,567 bytes, MAE about 10.4).  MAE is diagnostic;
source selection is by exact visible probe ID, not lowest difference.

Native `toDataURL('image/png')` was attempted after selecting the first page,
normal spread, and final content canvas.  Both visible and retained
intermediate canvases raised a browser `SecurityError` because they are
tainted by cross-origin content.  Native pixel export is therefore unavailable
for this guest session.  First, normal-spread, and terminal references remain
visual diagnostic artifacts under `output/comicdays_c1_capture_probe_v13/`; no
page images or response bytes are repository fixtures.

The production hook caps a source body at 2,000,000 decimal bytes, retains at
most 256 image references, and keeps separate rolling 6,000-record draw and
mutation traces. Image references are not evicted; once that cap is exhausted,
a new image becomes an unsupported mutation. A source fetch failure,
oversized/invalid payload, or unsafe provenance falls back to whole-spread
locator capture only after the selected spread is positively render-ready.
Missing or incomplete readiness remains `LOADING` and ends at the bounded
timeout. Exhaustion behavior for unusually long runs and other works remains
unverified.
The latest unsafe mutation sequence is retained separately in a WeakMap keyed
by the canvas object, so rolling trace eviction cannot revive native capture.
An actual reset clears that marker; a complete later base/tile generation can
recover native capture.

The first and normal-spread references were visually inspected.  The final
candidate and post-forward state both remained slider 35/36 with the colophon
in the viewport.  A forced normal forward action returned without a slider or
URL change, so the colophon plus unchanged terminal state is the observed
positive end condition.  The `次の話を読む` colophon link was observed but
not clicked.

## Remaining verification and constraints

- Discovery and Policy classify Work Ticket candidates and active grants, and
  the Adapter implements the bounded `quota`/`work_ticket` entry path. The
  same-normal-CLI grant-only → replan → direct crawl → packaging flow was
  verified on Work5 with one ticket. Point, coin, purchase, rental, owned, and
  login flows remain unsupported; publication dates are not inferred from Atom
  `updated`.
- The research helper bounds page-side fetches with `AbortController`, wraps
  Playwright evaluation in a Python timeout, caps response-body inspection to
  first-party pagination/profile endpoints, and has focused tests proving a
  stalled page evaluation coroutine is cancelled.  The full probe also has a
  60-second outer deadline so cancellation reaches the existing page/session
  cleanup path.  The focused test does not claim BrowserSession or remote Page
  cleanup semantics.
- The capture probe has strict runtime provenance tests and reports 32 canvas
  content areas in canonical area order.  Area 0 is a volume/link ad, area 33
  is a questionnaire/premium ad, area 34 is blank, and area 35 is the
  colophon; they are excluded from content selection.  Exact blob-to-render
  association was proven for the representative first, middle, and final
  content areas in this viewer session; behavior across other works remains
  unverified.
- `NEXT_CONTENT` remains guarded by URL/context change; the observed colophon
  link is not followed by the production crawl. Loading/interstitial behavior
  outside the verified horizontal viewer and feed rotation/expiry behavior
  remain unverified. The earlier direct full live crawl is preserved in
  `output/comicdays_c2_live8_evidence/`; the current-code final evidence is in
  `output/comicdays_c2_final_evidence13/`.
