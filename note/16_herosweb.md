# HERO'S WEB current implementation

## Discovery target pacing (2026-12-26)

The root `crawler.yaml` sets `discovery_inter_target_delay_ms: 15000` for
HERO'S WEB, one of the supported Comici+ sites. CLI/GUI applies it after this
target's Page/CDP cleanup and before the next target, across incremental, full
and bounded Discovery. First/single/final targets add no wait; listing-page and
Batch pacing remain independent. Config loading and the 15-second wait are
verified with fake sleep; live timing and error recovery are unverified. See
[shared runtime details](00_core.md#phase-1-runtime-settings--pacing).

## 再開位置のPR初期化待機（2026-12-10）

17:13〜17:14の通常Batchで8話（Source 57084 / 57090 / 57106 / 57108 /
57123 / 57124 / 57125 / 57126）が本文0枚で
`Viewer layout is not the observed RTL spread` により停止した。
直前の画面外先読み修正後、57127〜57129の3話は通常Batchで成功しており、今回は
取得中の画素変化ではなく、再開位置における `mode-has-pr` の初期化待ちが原因だった。

共有CDPの専用Pageで8話すべてを修正前に再現し、判定へ渡ったsnapshotを保存した。
wrapper数 / seek max / 復元seekは、39/39/25、33/33/11、31/31/11、39/39/29、
27/27/19、35/35/31（2話）、33/33/11。全例で欠けていた必須root modeは
`mode-has-pr` だけで、復元seekが示す可視本文2slotと次の本文1slotが
`-cv-page mode-loading mode-req-render`、他の本文は `-cv-page`、全wrapperにcanvasなし。
従来の17-wrapper/seek13と45-wrapper/seek41だけを認める固定tupleが、この同じ構造を拒否した。
証拠は `output/verification/herosweb-capture-20261210/init-before-<source>/hydration.json`。

現在は固定tupleを使わず、次をすべて満たす初期化中のsnapshotだけを既存の最大20秒の
待機へ戻す。URL/canonical、単一Viewerの構造・可視性、role順・node ID・seek範囲等は、
`mode-has-pr` だけを補った比較用snapshotで通常のstrict parserを通す。
復元seekが示す本文pairと次の本文が正確にpendingで、他の本文は空、全canvasなし、
実際のactive slotもそのpairと一致し、終端等のdynamic modeがないことを要求する。
比較用layoutは採用・freeze・captureしない。実際のPR classが現れた後に通常のstrict
安定化・freeze・先頭への巻戻し・first-body検証を通って初めて取得可能とする。
別の必須class欠落、未知role、identity/seek不整合、canvas出現、pending位置の不一致は
この待機例外で許容しない。PRが現れなければ従来の有界timeoutで停止する。
待機中も既存のepisode/access/route guardを確認する。draw-time native proofのpending-PR例外
（seek max / pair 0のみ）、capture比較、権利・resource処理、CLI・設定は変更しない。

修正後は外からの初期化待ちを一切加えず、通常initializeで8話すべてが先頭本文slot 1へ
巻戻ることを確認した。監査は同rootの `init-eight-audit.json`。
さらにSource 57123の20本文、57084の32本文を、初期化前の待ち・遅延制御なしの通常
Runner + Packagerで全ページ・実際のEND・隔離ZIPまで確認した。52枚すべてnative
lossless WebPで、全memberのCRC・通しslot順・encoded SHA-256・decoded RGBAとsource
RGBA、16-tile履歴・replay一致・materialization後の画素安定性・lossless検証フラグを
別プロセスで照合済み。証拠は同rootの `init-full-after-57123/`、
`init-full-after-57084/` の `report.json` / `manifest-proof.json` /
`artifact-audit.json` / `library/` と `init-full-audit.json`。
初期化関連の重点17件と、残りのUnit（native capture / Discovery / Policy）・local Chromium
Adapter Integration 195件がpass、計212 unique cases、skip 0。重点17件を残りの実行から
除外して重複実行を避けた。初回の再現テストでは新20-body profileの成功・timeout契約が
修正前に失敗し、修正後は成功した。新しい不正snapshot検証ではpending欠落/過剰、
canvas出現、active位置、canonical、seek、未知role、終端modeを拒否し、provisional layoutを
freezeしないことも確認した。既存first-body/native proofとPR未出現のtimeoutを維持する。
ログは同rootの `init-targeted.log`（17 pass / 83 deselected、97.64秒）と
`init-affected.log`（195 pass / 17 deselected、333.30秒）。deselectedは相互の実行範囲分離で、
未検証caseやskipではない。既存pytest-asyncio deprecation warningsは各実行5件/77件。
変更箇所Ruffと `git diff --check` はpass。全体Ruffは変更外のManga Park
`discovery.py` と `test_mangapark_policy.py` の既存DTZ001計2件で停止する。
Full pytest / Research / Discovery専用browser Integrationはsite-local初期化判定だけの変更で
Core・Discovery・Catalog・Batch・調査helperを変更していないため未実施。
通常Batch全体の再実行は行っていない。以前の診断用初期化待ちによる成功だけでなく、
今回の8話・2話の確認はproduction初期化をそのまま使用した結果である。
通常Catalog/Watchlist/既存ZIP・失敗履歴は変更していない。

## 取得中の画面外先読み完了（2026-12-10）

同日14:40〜14:43の通常Batchは、本文取得の途中で複数話が
`body canvas changed while capture bytes were materialized` により停止した。
Source 57127（第25話）の既存レンタルを共有CDP・専用Pageで調査し、画像受信を800ms、
native materialization後を1200ms遅延させる有界なprobeで同じエラーを再現した。
seek 29の表示本文slot 6/7は不変で、画面外slot 10/11のclassだけが
`mode-loading` から `mode-loaded` へ変化していた。両slotは前後ともintersection 0、
canvasなしだった。全wrapperを比較する署名が、この先読み完了まで本文変更と扱っていた。
修正前の証拠は `output/verification/herosweb-capture-20261210/before-lag-57127/`
の `comparisons.json` と `report.json`。

capture前後の比較では、body wrapperが前後とも非active・intersection 0・canvasなしで、
class集合が正確に `{-cv-page, mode-loading}` → `{-cv-page, mode-loaded}` となる場合だけ、
比較用snapshotのclassを揃える。node・geometry・seek・URL・active slot・他のmode、
全canvasのnode/寸法/epoch/generation等は従来どおり比較する。loaded→loading、
部分表示、canvasの追加や書換え、別のclass変化をこの例外で許容しない。
native/PNG共通の比較条件であり、source/pixel proof、PNG fallback、全本文の順序とEND、
既存のnavigation-close限定再取得は維持する。新たな待ちや再試行は追加しない。
肯定確認した先読み完了slot数を `capture.offscreen_preload_completions` に記録する。
Core/Discovery/Catalog/Batch/権利処理・CLI・設定の変更はない。

修正後の同じSource・遅延条件では、先読み完了17slotを肯定確認して全28本文・END・
隔離ZIPまで成功した。28枚すべて844×1200のlossless WebPで、通しslot順、ZIP CRC、
encoded SHA-256、保存画像decoded RGBAとnative source RGBA、16-tile履歴、replay一致、
materialization後の画素安定性、lossless検証フラグを照合した。
証拠は同rootの `after-lag-57127/report.json`、`manifest-proof.json`、
`artifact-audit.json`、`library/`。
この前後比較probeは、既知の再開位置の初期化制約を避けるためrequired classの自然な
hydrationを最大10秒待ってから通常initializeを呼んだ。capture/advance/END/packagingは
本番のまま実行しており、新たなproduction初期化対応や通常Batch全体の成功とは扱わない。
この比較時点の初期化制約は、その後の冒頭のPR待機修正で対応済み。
初期化待ちなしのSource 57128は修正前の別probeで20枚・END・隔離ZIPまで成功し、
Source 57129は既知のclass hydrationで取得開始前に停止した。これらの記録も同rootに保持。
通常Catalog/Watchlist/既存ZIP・失敗Runは変更していない。既存レンタルの閲覧だけを使用し、
権利取得操作やresource消費は行っていない。

回帰テストはPNG/nativeそれぞれで、空の画面外先読み完了による全6本文・END・ZIP成功と、
表示本文書換え、画面外canvas追加・geometry変更、逆向きのloading遷移、表示本文loading、
部分表示wrapperの拒否を検証する。重点19件（既存navigation-close境界5件を含む）はpass。
関連Unit（native capture / Discovery / Policy）とlocal Chromium Adapter Integrationの
計205件がpass、skip 0（448.11秒）。重点19件はこの205件に含まれる。
実行コマンドは `.venv/Scripts/python.exe -m pytest tests/unit/test_herosweb_native_capture.py
tests/unit/test_herosweb_discovery.py tests/unit/test_herosweb_policy.py
tests/integration/test_herosweb_adapter_browser.py -q --tb=short`。
ログは同検証rootの `affected.log`。変更箇所Ruffと `git diff --check` はpass。
全体Ruffは変更外のManga Park `discovery.py` と `test_mangapark_policy.py` の既存DTZ001
計2件で停止する。pytestの既存asyncio deprecation warningsは77件、skipはない。
Full pytest / Research / Discovery専用browser Integrationは、site-local capture比較だけを
変更し、Core・Discovery・Catalog・Batch・調査helperを変更していないため未実施。
通常Batch全体は再実行していない。再開位置による初期化制約は上記のPR待機修正で対応済み。

## PNG取得中のnavigation自動close（2026-12-10）

12月10日の通常Batchで、神無き世界のカミサマ活動 第24話
（Item 56821 / Source 57128、episode `2d7d343741ade`）が本文0枚のまま
`body canvas changed while capture bytes were materialized` で停止した。
同じ既存レンタルの最初のmaterializationを4秒遅くするshared-CDP probeで再現し、
比較署名の差分は `mode-nav-open` の消失だけだった。native証拠が得られずPNGへ
fallbackしたため、fully-native限定の従来のmode例外は適用されていなかった。

PNG取得前後の比較はstrictのまま保持する。不一致がこのmodeの消失だけで、
URL/canonical/seek、active slot、全wrapper/canvasのnode・epoch・generation・geometry等が
完全一致する場合だけ、その取得群を破棄し同じ画面を最大1回、新しく取り直す。
上記のcanvasを持たない画面外先読み完了だけは、共通のcapture比較条件で正規化する。
二度目もstrict比較を行い、不一致は停止する。canvas書換え、別seek、他modeの変化、
権利/route不明では撮り直さない。新たなentry、ticket、navigationは行わない。
診断の `capture.navigation_close_recaptures` に回数を残す。
fully-nativeの既存mode例外とsource/pixel証拠、PNGへのfallback条件・形式は維持する。

修正後は同じ遅延条件で1回の撮り直し後、本文20枚・END・隔離ZIPまで成功した。
証拠は `output/verification/batch-sites-20261210/hero-slow-after/`。
通常Catalog/Watchlistと失敗runは変更していない。
独立ZIP監査で20メンバーのCRCと全画像のデコードを確認し、全20枚が
936×1330のrendered PNGだった。`output/verification/batch-sites-20261210/artifact-audit.json`
に各画像のSHA-256/RGBA hashを残す。このrunではnative証拠が得られず、既存の
PNG fallbackを使用した。native不成立の原因調査はcapture停止修正とは別に扱う。
3サイトのUnit/local Chromium Integrationは1269 unique casesを検証しskip 0。
初回1264 pass、長いWindows検証パスで失敗した5件は短い作業パスで全件pass。
PNGの取り直し成功、canvas変更の停止、既存fully-native mode例外と他mode/seek変更の
拒否を含むtargeted 5件もpass。変更箇所のRuff/whitespace checkはpass。
Full pytest/Researchはsite-local変更でshared Core/調査helperを変更していないため
未実施。ログは同検証rootの `pytest-affected.log`、`recheck-*-short.log`、
`hero-targeted.log`。5件の再実行結果は `recheck-short.log`、
`recheck-hero-short.log`、`recheck-yan-short.log` にある。
通常の権利消費を伴うBatch全体は再実行していない。

## WebPとPNG fallbackの描画サイズ依存を修正（2026-12-10）

本番のJS/Python native proofは、934×1329という固定target-size条件を使わない。
8個のdraw引数が有限数で、source全体 `[0,0,sourceWidth,sourceHeight]` をdestination原点
`[0,0]` から描き、destination幅・高さのfloorが同じ時点のtarget canvas幅・高さに
完全一致する場合だけsource replayへ進む。targetは正の整数寸法で最大3,000,000画素とする。
これはcanvasの整数寸法へ切り捨てられる小数付きdrawサイズに対応する規則で、
任意のcrop/offset、canvasより小さい描画、1px以上の超過は受け付けない。
viewportの変更で既存の固定値へ合わせる運用は不要となる。

対応sourceは引き続き1440×2048 / 844×1200の観測済み16-tile profileのみ。
source/context/seek/node/epoch/generation/geometryの既存検証、source replayとtargetの
RGBA完全一致、非同期materialization後のtarget画素安定性、spread all-or-none、
lossless WebPのdecoded RGBA照合を維持する。画素証拠不足は従来どおりPNG fallback、
ページ/権利/identity変化は停止する。元HTTP bytesの取得・形式を保証する変更ではない。

修正後のshared-CDP Runner + Packager検証ではviewport 1906×987 / DPR 1のまま、
Source 57112の32枚すべてを1440×2048、Source 57127の28枚すべてを844×1200の
lossless WebPで保存し、両話の実際のENDと隔離ZIPを確認した。全60画像についてZIP順序・CRC、
保持したmanifestのencoded SHA-256、native proofのsource RGBA hashと保存画像のdecoded RGBA、
source寸法、target 936×1330、replay/history/WebP検証フラグを照合済み。
証拠は `output/verification/herosweb-size-20261210/source-57112-settled/` と
`source-57127-settled/` の `report.json` / `manifest-proof.json` / `library/`。

このfull live検証では、下記の既知の再開位置によるclass hydration問題を避けるため、
検証用Pageの通常initialize呼出前にrequired classが自然に揃うまで最大10秒待った。
productionのcapture・advance・END・packagingはそのまま実行した。待ちを加えない最初の
Source 57112は取得開始前にlayout UNKNOWNで停止しており、その記録も同rootの
`source-57112/report.json` に保持する。これはWebPのサイズ制限とは別の初期化制約で、
このサイズ修正時点ではproductionの対応profileや初期化waitを広げていなかった。
現在は同型の再開位置初期化を冒頭のPR待機で扱う。通常Batch全体の再実行成功とは扱わない。
既存閲覧権利を使用し、Catalog/Watchlist/既存ZIPへwriteしていない。

今回変更したproductionはsite-localの `herosweb/adapter.py` と `native_capture.py` のみ。
README、本note、`test_herosweb_native_capture.py`、`test_herosweb_adapter_browser.py`、
`test_prepare_recrawl.py` を同時更新した。共通recrawl productionは既存対応のため変更しない。
検証はUnit 175件（native 47 / prepare-recrawl 128）、local Chromium Integration 79件の
計254 unique casesがpass、skip 0。初回Unit 174件の後に巨大整数のrejectを1件追加して
native 47件を再実行した。Integrationは全体78件pass後、追加したreplay-mismatchを含む
negative 5件を別実行し全件pass。source A/B、旧/新targetサイズ、crop/offset/extent不整合、
非有限/不正引数、replay不一致、既存identity/seek/geometry/reset/PNG fallbackを確認した。
ログは同検証rootの `unit.log`、`native-final.log`、`targeted.log`、`negative.log`、
`affected.log`。変更箇所Ruffと `git diff --check` はpass。全体Ruffには変更外の
Manga Park `discovery.py` / `test_mangapark_policy.py` の既存DTZ001が2件残る。
既存pytest-asyncioのdeprecationとpytest cache書込み拒否のwarningはあるがtest skipはない。
Full pytest / 既存Research群は、site-local captureと既存recrawlのcoverage追加に限定し、
shared Core・Catalog・Batch・PoCを変更していないため未実施。

### 修正前の原因確認

直近25個の既存HERO'S WEB ZIPを読むと18個がPNGのみ、7個がWebPのみだった。
この25個はすべて同じWorkの取得結果で、全サイト・全履歴の原因を集計したものではない。
今回のlive比較では、画像のsource寸法や16-tile履歴だけでは形式差を説明できず、
materializationの固定target-size条件が主要因と確認できた。

修正前のJS `safeDraw` はtarget canvasが934×1329、実draw引数のdestinationが
934.5×1329の場合だけsource replayへ進む。Pythonのnative proof検証も同じdraw引数に
固定されている。viewportが1906×987だとtargetは936×1330になり、source candidateの
node/seek/layout binding、sRGB/unorm8、16回のdraw履歴が揃っていてもこの条件を外れる。
同じ初期化待ちを使った明示的な987高の再確認でも、destinationは936×1330.5となり、
第40話の3枚すべてが936×1330 PNGだった（`format-57112-v987/report.json`）。
この棄却は粗い診断理由 `source_candidate_unavailable` として表れるため、その文字列だけで
元画素が取得できなかったとは判断できない。

同じ既存レンタルの2話について、専用Pageだけのviewportを制御して各3ページを比較した。

| Source | source canvas | viewport 1906×987 | viewport 1906×986 |
| --- | --- | --- | --- |
| 57112 / 第40話 | 1440×2048 | 936×1330 PNG ×3 | 1440×2048 lossless WebP ×3 |
| 57127 / 第25話 | 844×1200 | 936×1330 PNG ×3 | 844×1200 lossless WebP ×3 |

986高ではtarget 934×1329、draw引数934.5×1329となり、既存のsource/pixel/replay証拠が
すべて通った。第40話の新WebP 3枚は過去のWebP ZIPの同じ3枚とdecoded RGBAが完全一致。
4サンプル計12ファイルのencoded SHA/寸法を各manifestと独立照合した。
証拠は `output/verification/batch-sites-20261210/hero-archive-formats.json`、
`format-57112*/report.json`、`format-57127*/report.json`、`format-audit.json`。

これは原HTTP画像bytesの形式差ではなく、検証済みsource画素をlossless WebPにする経路と、
描画済みtarget canvasをPNG保存する経路の差である。source 844×1200の例ではPNG側が
拡大描画後の936×1330になっている。未対応のsource/profile/描画状態など他のfallback条件も
残るため、過去の全PNGが同じ高さ差で発生したとは断定しない。

調査はin-memoryのobserver診断追加だけで、source画素・signed URLは診断へ追加保存しない。
一部のresumed readerでは構造classがまだhydrateしていない初期化が停止したため、
比較probeでは既知の構造classの自然な表示を最大10秒待ってから通常初期化した。
これは調査のタイミング制御であり、新たなproduction初期化対応ではない。
この原因調査時点では本番の固定サイズ条件を変更していなかった。現在は上記の可変サイズ
proofへ置換済み。通常viewport設定、source profile、形式選択、Catalog/Watchlistは維持する。

## prepare_recrawlの既存対応と検証（2026-12-10）

`maintenance/recrawl.py` は既に `herosweb` のArchivePolicyを持つ。WebPのみは
`PREFERRED_ONLY`、PNGを含むZIP（native codec fallbackのPNGも含む）は
`FALLBACK_INCLUDED`、JPEG等の未対応形式は `UNEXPECTED_FORMAT` となる。
形式の検査なので、PNGがrenderedかsource-nativeかを拡張子だけで区別しない。

読み取り専用の一覧は次のとおり。正式なsite keyは `herosweb`。

```powershell
.venv/Scripts/python.exe scripts/prepare_recrawl.py --site herosweb --show-all
```

既存CLI/scan/applyの共通経路を使用し、新たなsite分岐やaliasは追加しない。
`--apply` では既存の所有・hash・lock・preview検証後、対象ZIPを退避して対応Artifactを更新し、
Itemをpendingへ戻す。Sourceの既存権利とRun履歴は保持する。今回実データへのapplyは行わない。
既存のテストへheroswebを加え、WebP/PNG/混在/不正形式、CLI表示、PNGの退避とpending化、
WebPのみの無変更を隔離したsynthetic Catalog/ZIPで検証する。

## Discovery and registration (Phase 02)

`src/screenshot_crawler/site_adapters/herosweb/discovery.py` implements
read-only Work registration metadata, complete range listing previews and
Discovery. The CLI Discovery registry and manual crawl registry include
`herosweb`; `registration.draft.PREVIEW_SITES` enables its complete-list
preview. Phase 04 registers the direct-only Batch adapter and site policy.

Work title extraction removes the exact leading site boilerplate
`HERO'S Web（ヒーローズウェブ）公式サイトの` and trims surrounding whitespace.
The same site-local normalization applies to URL registration metadata and
Discovery Work/range headers, so later Discovery keeps the clean title.
Occurrences inside a title are preserved; a boilerplate-only heading provides
no title and fails the existing missing-title checks. Existing saved titles
are not migrated by this change. Synthetic Unit/browser regression tests
cover this normalization; this title fix has not been live-verified.

The supported Work URL is canonical HTTPS
`https://heros-web.com/series/<13 lowercase hexadecimal Work ID>` with no
query, fragment or credentials. Discovery freezes Work identity/title/range
metadata, loads every numeric range as a full document, and validates exact
range coverage, same-Work routes, row counts, unique ordered episode IDs and
two stable observations. It waits at least 3.2 seconds between range loads and
buffers all records before yielding, including Incremental mode. The Work
page's latest-episode preview and SPA-retained range rows are not complete-list
evidence.

Authenticated range pages can contain a current owner and a duplicate mirror.
The owner must be exactly one CSS-visible positive-size root. One zero-size
mirror is accepted only beneath the observed plain `.series-eplist` parent
with a `block / none / block` style chain and complete ordered row equality,
apart from the exact authenticated rental differences described below.
The authenticated owner may instead be beneath the observed
`.series-eplist.mode-user.mode-has-eps` wrapper. Anonymous roots are also
under the plain `.series-eplist` wrapper, not direct children of
`.series-eplist-main`. Unexpected ancestry, extra rendered roots, malformed
mirrors, duplicate/divergent rows and hydration drift fail closed.

Access classification is exact-row scoped:

- `無料` with `.mode-free` and `data-e2e="eliFreeBadge"` is `free`.
- `今なら無料` with `data-e2e="eliMemFreeBadge"` is `free` only with positive
  same-document `/api/auth/session` user evidence and a stable positive
  account header. For a positive current session, Viewer and Discovery wait
  passively up to five seconds for two equal positive header snapshots while
  rechecking current URL, document generation and the existing AccessGuard.
  Anonymous, stale and unknown auth remain `unknown`.
- `paid` requires the observed exact-row paid-item tree, a positive variable
  price (`data-e2e="eliPrice"`) and the first-party coin icon
  (`/images/icons/coin.svg`, `alt="コイン"`,
  `data-e2e="eliCoinIcon"`).
- `quota` requires one each of the same-row
  `.series-eplist-item-access-icon[data-e2e="eliWfIcon"]` and
  `eliIfIcon` markers, without competing signals. Partial, duplicate,
  conflicting or unfamiliar structures remain `unknown`.
- An authenticated exact `eliRentStat` span, with two plain BR children and
  no competing signals, recognizes `レンタル中 閲覧期限` followed by
  `D日+H時間`, `H時間` or `M分` as an already acquired rental. It stays `quota`.
  Discovery records the scheduling bound `access_granted_until` as scan start
  plus the displayed duration minus one hour for rounding. Hours must be 0–23
  with or without days, and the total must be at most 15 days. Minute-only
  displays accept 0–59 minutes and clear the scheduling grant because the
  conservative duration is nonpositive.
  Fresh known free/quota/paid observations explicitly clear or replace grants.
  Unknown evidence preserves them.

For a positive current authenticated session, the visible owner can display
this exact rental while the hidden public list retains its exact quota pair
or paid coin-price structure. Ordered identity, title, date and all other row
metadata must match. The visible rental stays `quota` and supplies the
conservative grant. When a later complete scan sees the price on the visible
owner, it records `paid` and clears the grant. Anonymous rental differences,
malformed access trees, unrelated differences and competing signals fail closed.

The adapter uses only naturally emitted site data. Presence in the complete
listing supports `available=True`; only the explicit rental proof supplies a
finite grant. It does not
open a ticket, wait, coin, purchase, login or rights-acquisition flow.

The exact expected main-document GET is fetched with redirects/retries
disabled. Redirect responses are aborted before the destination request;
other statuses/headers/body are forwarded so the existing AccessGuard remains
authoritative. Discovery aborts non-GET requests to the observed first-party
host; other subresources keep their existing route. Viewer entry aborts all
non-GET requests before dispatch. Relevant unknown writes and unsafe
navigation fail closed; irrelevant external non-navigation writes are aborted
and recorded. The current HERO page fails closed if its own service-worker
controller is active or its expected document did not traverse the guard.
This is not a global service-worker guarantee.

## Normal Batch retry (shared generic contract)

HERO'S WEB inherits the generic Normal Batch retry policy; its Site Policy does
not add or override retry behavior. An eligible acquisition timeout may receive
one retry on a fresh Page for the same Item/Source/Target after the configured
inter-candidate pacing, for at most two attempts total. The retry rechecks the
exact target and current direct/free eligibility before entry. If both attempts
time out within the shared eligibility rules, both Pages close, and both failed
CrawlRuns are saved, the Item remains pending and the Batch continues. AccessGuard
403/429/challenge/CAPTCHA stops, UNKNOWN state, same-content/max-pages failures,
capture/native-proof failures and other non-eligible errors do not retry. The
contract is defined in `docs/DISCOVERY_AND_BATCH.md`. Local merge validation is
tracked in [PROGRESS.md](../runbooks/herosweb-free/PROGRESS.md); post-merge live
verification has not been performed.

For a non-consuming direct `UnknownPageStateError`, normal Batch may skip the
episode for the current run after recording the failure and closing the Page.
The route and reader header must identify the selected episode and work, with a
visible body canvas and no visible charge or login gate. A local browser fixture
covers this check.

## Manual Viewer and capture (Phase 03)

`HeroswebAdapter` supports only `auto` and `direct`. It rejects quota/resource
strategies before navigation. Manual entry requires fresh same-Work free
evidence; a title match or historical Catalog classification is insufficient.
It binds the exact Work and episode route, then rechecks the current header,
free proof, Viewer roles, public seek, active body canvas, draw epoch and stable
pixels.

Verified live profiles:

- Work `dca88b215773f`, episode `4fe9831c6f540`: 17 wrappers and 10 body slots.
- Work `0f023839d7bca`, episode `b92706d1ebe2e`: 45 wrappers and 38 body
  slots; the row was `今なら無料`, and entry required fresh authenticated
  same-Work evidence after its header hydrated.
- Work `0f023839d7bca`, episode `e1d105f22de45`: 22 wrappers and 15 body
  slots, public seek 1–21 by 2. A bounded live probe verified first pair
  (lead PR/body 1), body 2/3, final body 14/15, and terminal Good/Last.

Public seek maximum is the largest odd integer at or below the wrapper count:
`2 * floor((wrapper_count - 1) / 2) + 1`. Initialization/loading, Python layout
validation and the native draw observer use the same rule. Even body counts
retain a lone terminal Last wrapper; odd body counts end in the exact frozen
Good/Last pair. END still requires minimum seek, `mode-last-page`, that exact
terminal slot set and complete ordered body coverage. Arbitrary shortened seek
ranges and missing/unknown roles remain rejected. No timeout, access, route,
pixel-proof or same-content guard is relaxed. The earlier direct-entry live
sample covered only an even body count and did not expose this preexisting
layout assumption. Failure evidence: Batch Run 29127 (Item 56761 / Source
57068). Live layout probe: `output/herosweb-odd-e1-probe/snapshots.json`.
The corrected same-episode identity-bound direct Runner completed all 15 body
slots in order, including final pair 14/15, then reached actual END at seek 1
and produced an isolated ZIP. All 15 members are valid 1440x2048 WebPs; ZIP CRC
and Pillow image verification passed. Exactly one episode document navigation
was observed, with no Work listing navigation. Normal Catalog/Library were not
modified. Evidence: `output/ho-live-be28109b/verification.json` and the retained
pre-packaging `manifest-proof.json` beside it. This verifies Runner + Packager
on the supplied target; Catalog Batch orchestration is covered by synthetic
browser tests for both odd/even bodies, native WebP and rendered PNG fallback.

The adapter captures body slots in observed order, excludes lead/CI/PR/Good/
Last wrappers, and accepts actual terminal END only after all body slots are
captured. It never advances to another episode. The original Phase 03/05
Runner artifacts were 10 and 38 rendered-canvas PNGs at 934×1329 and passed
their ZIP/image audits. They remain valid historical fallback artifacts; the
later A10 and B14 full runs verify source-native output at the two observed
profiles. Original response bytes are unproven; scrambled JPEG responses are
not saved as finished pages. The
current runtime also contains the separately reviewed source-native path
described below. The A03 first-body attempt and its later successful full-run
successor A10 are historical checkpoints; current full-run evidence is listed
below. Do not use A03's earlier pre-manifest failure as the current run status.

## Current verification and limits

After the exact-route redirect guard and positive-session header hydration
changes, isolated Full and Incremental Discovery both succeeded for the two
supplied Works. The audit found 21 and 87 unique Work-bound sources, complete
positions 1–21 and 1–87, and stable source/item ID digests across Incremental.
Access counts were 84 free, 20 quota, 4 paid and 0 unknown. A and B Runner
artifacts and terminal proofs were independently audited. Detailed commands,
review status and isolated evidence paths are in
`runbooks/herosweb-free/PROGRESS.md`.

Phase 06 source-native capture is now independently verified for both observed
profiles: A10 saved 10/10 VP8L pages at 1440x2048; B14 saved 38/38 VP8L pages
at 844x1200. Both matched retained source-PNG RGBA, verified full ordered tile
history/replay/stability, reached actual END and passed ZIP/Catalog audits.
B14 audit: `output/herosweb_experiment/native-independent/live-20261123-03/proofs/B14-full-independent-audit.json`.
Original JPEG bytes or lossless JPEG reconstruction remain unproven; this does
not establish that such recovery is impossible.

## Direct-only Batch policy (Phase 04)

`HeroswebSitePolicy` allows `available=True` free Sources and quota Sources
with an aware future `access_granted_until`, using `direct` and catalog
ordering. The latter has reason `active_rental` and never consumes quota.
Quota without an active grant, paid, unknown, owned, rental, grant and
unavailable modes remain ineligible. This policy does not expose access
resources, ticket passes or grant-only passes. Discovery alone refreshes the
already acquired rental grant. The CLI Batch adapter and policy registries include `herosweb`;
runtime uses 1500 ms page turns and 5000 ms between candidates.
For GUI Inventory, available quota Sources without an active rental set the existing display-only
`pending_quota` flag and appear as `quota`/Quota対象残. The shared Inventory
projection maps `paid_not_supported` to `paid`/有償未取得. They retain the
`quota_not_supported`/`paid_not_supported` rejection reasons and remain
ineligible for Batch without an active rental, with no supported resources.
Active quota rentals project as direct/取得対象. Known quota/paid Sources
are no longer counted as unknown/要確認. The earlier display-only correction
required no rediscovery; rental eligibility requires fresh Discovery to
observe its grant. Restart an already-running GUI to load the changed policy.

On 2026-11-27, authenticated range 3 of Work `0f023839d7bca` showed
`レンタル中 閲覧期限 57分` for the completed episode `b5a81e9e1753e`.
The day/hour-only parser had rejected the owner/mirror pair and aborted Full
Discovery before the five rentals for chapters 64–67 could reach the Catalog.
After recognizing the minute-only display, a standard Full refresh observed
all 87 existing rows. The short rental's scheduling grant was cleared, and
Batch Plan returned five `direct` candidates (chapter 65 has two parts) and
zero consuming candidates. The before/after audit verified existing
Item/Source IDs, acquisition flags, Item status, and CrawlRun/Artifact counts.
Discovery/Policy and Discovery/Batch Unit tests passed (169), and the
Discovery browser Integration passed (23, including long and minute-only
rentals in the same range). Live verification ended at candidate planning.

On 2026-11-28, authenticated range 3 of the same Work showed
`レンタル中 閲覧期限 22時間` for episode `99e21927cdea0` alongside the hidden
public quota badge pair. The parser lacked the hours-only form, so mirror
validation stopped the scan. The corrected CLI Full Discovery completed on
the live site and wrote all 87 Sources (19 free, 66 quota, 2 paid) to an
isolated Catalog. The affected Source stayed `quota` and received a finite
scheduling grant. The browser regression covers a 21-hour scheduling bound
for the `22時間` label and clearing the grant on a later complete observation
of the quota badges.

On 2026-12-03, an authenticated Full Discovery of the same Work stopped on
range 3. Five visible `eliRentStat` rows showed `5日+17時間` while their hidden
public rows showed the exact `eliPrice` and `eliCoinIcon` structure with a
90-coin price. The corrected CLI Full Discovery completed across all three
ranges and saved all 87 Sources in an isolated Catalog (5 free, 78 quota,
4 paid). All five affected Sources were `quota` with finite grants and no
recorded quota start. Verification opened only the Work and range listings.
All 25 Discovery browser tests passed, including clearing the grant on a
later paid observation in Incremental Discovery.

Historical read-only Inventory verification on 2026-11-23 confirmed quota 66,
paid 2 and unknown 0. Inventory/Policy Unit and Qt-offscreen model validation
passed (74 tests in total); no real-site or Catalog write was performed for
this display change.

On 2026-11-24, read-only CDP observation of the sole registered HERO Work,
`0f023839d7bca` (神無き世界のカミサマ活動), confirmed eight exact rental rows
on range 3: seven displayed `14日+23時間` and one `2日+23時間`. Their hidden
public counterparts retained quota icons. Corrected Discovery validated all
87 rows (19 free / 66 quota / 2 paid / 0 unknown). A standard Full Discovery
for `kannaki-sekaino-kamisama-katsudou-herosweb` refreshed the normal Catalog
with zero new Sources; read-only Batch Plan then selected exactly eight
`quota -> direct` candidates and zero consuming candidates. Item/Source IDs,
display positions, acquisition flags, quota-start timestamps, all Item statuses
and notes, and Run/Artifact counts matched the pre-refresh snapshot (19
completed / 68 pending). No download or new ticket use was performed.
An isolated identity-bound direct entry for episode `b1c81842dc890` reached
CONTENT with 24 body slots and exactly one episode navigation, no Work listing
navigation and no write/navigation violation. This verifies current entry,
not a full live END/ZIP acquisition of a rented episode. Synthetic coverage
checks rental Batch through END/ZIP/Catalog. Local evidence is under
`.tmp/hero-grant/` (`catalog-audit.json`, `rental-entry-proof.json`, CLI logs).

Earlier rental-change validation ran Hero Discovery/Policy Unit, Inventory
and both Hero browser Integration files together (197 passed, 1 failed,
0 skipped). The mocked 302 in
`test_herosweb_discovery_aborts_real_redirect_before_followup_request` failed
its final Page URL assertion then, including with the unchanged Discovery
code. That test passed in the 2026-12-03 Discovery browser run.
The production transport's separate real-local-HTTP redirect guard tests
passed. Batch/Discovery boundary Unit files added 109 passing cases, with no
skips. `ruff check src tests` passes. Full suite and Research/Probe were not
run because shared production/capture contracts were unchanged. The first
combined run was interrupted during investigation of buffered test output;
the reported 198-case run completed. No full live rental END/ZIP run was
performed; live verification stops at usable first-body entry and normal
Catalog/Planner eligibility.

Identity-bound Batch `direct` entry stays on the canonical Catalog episode
URL. It verifies the current episode/Work header, rejects visible charge/login
gates and nested viewer frames, and requires the existing strict Viewer/body
readiness and capture proof. It does not traverse any Work/range listing or
reload the episode before capture. The diagnostic `free_proof.source` is
`catalog_direct_episode_entry`; this records direct entry evidence, not a fresh
listing classification. Batch output title/order come from the existing Catalog
metadata override; missing adapter title/order remain unset. Manual entry
without Catalog identity retains the fresh same-Work listing preflight.
Synthetic browser tests cover single episode navigation through END/ZIP with
native WebP and PNG fallback, current gate rejection, Work mismatch, and manual
entry preservation. On 2026-11-23, an isolated identity-bound `direct` Runner
verification of Work `dca88b215773f` / episode `4fe9831c6f540` captured all ten
1440x2048 WebPs through END. All ten manifest pages record exactly one guarded
document interception, the target episode URL, and no navigation violation;
all ten images passed Pillow verification. Catalog was not modified. This is
direct Runner verification; normal Batch orchestration/ZIP is covered by the
synthetic browser test. Evidence:
`output/herosweb-direct-live-c382b471/verification.json`.
Current layout/entry validation passes all 103 native-capture Unit and
adapter-browser cases, with no skips (`output/ho-all` temporary root).
This includes odd/even body counts through END/ZIP, loading-shell hydration,
native WebP/PNG fallback, resumed entry, inconsistent seek rejection and access
guards. Policy/Discovery were unchanged by the odd-body correction; the earlier
direct-entry validation also covered those contracts. Short temporary paths
avoid the Windows path length failures seen in the earlier validation run.
Changed-file Ruff and whitespace checks pass; repository-wide Ruff still
reports 13 unrelated existing findings. Full suite and Research/Probe tests
were not run for this site-local entry change.

The adapter output metadata supplies genre `漫画` without replacing explicit
request metadata. Synthetic coverage exercises a full Planner → Executor →
Runner → Packager → Catalog success, no-END failure, retry, and completed-item
idempotency. Existing generic AccessGuard/Batch coverage proves a fatal access
stop prevents later candidates.

One isolated standard CLI Batch sample selected only Work A episode
`4fe9831c6f540`: the Watchlist label was `サヴマ`, with all other 20 Work A
sources excluded by its explicit scope. CLI exit was 0; the Item completed, a
succeeded direct Run and one present ZIP Artifact were recorded, and the ZIP
contains ten valid 934×1329 PNG members. The Source stayed available/free and
its quota/grant timestamps remained unset. Audit:
`output/herosweb_experiment/phase04-live-A-20261122/standard-batch-audit.json`.
The isolated Catalog retained its earlier seed Work title
`HEROS WEB supplied work A`, which appears in the archive path; no production
Catalog title was rewritten.

The CLI currently emits metrics under the default `output/metrics` even when
the other paths are explicit. The exact run-owned file was relocated beneath
the isolated experiment diagnostics. For later isolated CLI runs, use the
experiment root as the process working directory and pass absolute paths for
all other files. Independent Phase 04 review passed with BLOCKING 0. Phase 05
Tester E2E passed for standard CLI A/B: 10/38 rendered-PNG pages, actual END,
completed Items, succeeded Runs and two independently audited ZIP Artifacts.
The final audit is
`output/herosweb_experiment/phase05-independent/proofs/20261123/phase05-final-independent-audit.json`;
the final independent Reviewer/Lead gate passed with BLOCKING 0. Watchlist add,
Full/Incremental and the 108-source Catalog remain stable at 84 free / 20
quota / 4 paid with resource fields unchanged. The two earlier HTTP 429 Runs
1 and 2 are preserved without Artifacts. The final freeze comparison matched
230 Python files plus runtime config and modules resolved to this worktree;
the Phase 05 browser lease is released. A separate bounded A-episode
diagnostic and source-native implementation followed Phase 05. **Historical
A06 checkpoint (superseded by A10/B13 below):** the base implementation review
passed and its 63-test synthetic suite passed, but episode-wide native
verification was incomplete. A04 persisted the first-body
native WebP. A05 stopped before any manifest page, END, or ZIP; its audit
proved that the only changing signature field was root token `mode-nav-open`.
The approved correction masks only that token for a fully verified native
capture group. Global signatures, readiness/END, PNG fallback and all other
fields remain strict. The affected native unit + adapter-browser suite passes
(67 tests, no skips), and independent source re-review passed. A06 standard A
Batch then completed with END, a 10-page ZIP and Catalog completion, but
native coverage acceptance failed: only slot 1 was VP8L at 1440×2048; slots
2–10 were rendered PNG at 934×1329. Packaging removed manifest/progress
before durable per-page identity/END evidence could be copied, so the
independent audit is incomplete. No B was run. Original response bytes remain unproven.
No ticket or paid action was performed; the earlier Phase 03 ZIPs used the
fallback genre folder `小説` and
remain valid capture evidence. See the Phase 06 checkpoint in
`runbooks/herosweb-free/PROGRESS.md`.

## Source-native pixel capture follow-up (Phase 06)

This is a site-local optimization, not original-byte recovery. Current production
can capture a source-canvas snapshot only when it is bound to the exact viewer
Work/episode, frozen layout, body wrapper and canvas. It supports two bounded
observed profiles: a 1440 x 2048 HTMLCanvasElement source with a complete
16-tile 4 x 4 history of 360 x 512 `HTMLImageElement` operations, and an
844 x 1200 HTMLCanvasElement source with 16 `HTMLImageElement` operations on a
4 x 4 grid of 211 x 300 tiles. Both require sRGB/unorm8 contexts, exact source
replay, and RGBA identity with the rendered body canvas. No raw JPEG response or
signed URL is saved or claimed as original bytes.

Draw-time eligibility now uses the unique observed viewer tree, exact body
wrapper role, current public seek and logical spread. It does not require the
offscreen target to meet the final visibility or loaded/rendered checks at the
draw instant. It snapshots the source pixels, source history, root/pages/
wrapper/canvas/seek identities, target epoch/generation, and wrapper/target
rectangles around the draw. At most two candidates for the current logical
spread are retained. A seek change clears them; every write or reset invalidates
the previous target candidate, including a later non-eligible write.

Materialization remains strict: the final frozen layout and seek must match,
the body wrapper must be loaded/rendered and at least 98% visible, and target
node, dimensions, epoch, generation and pixels must remain stable. The draw and
final target/wrapper rectangles must preserve their dimensions and show the
same common translation, with a 0.001 CSS-pixel rounding epsilon. The one
observed pending-`mode-has-pr` exception applies only to a draw at the initial
seek maximum with pair start 0; the final frozen layout still requires that
mode, and later spreads require it at draw time. All other root modes,
roles and identities remain strict.

Both source and target contexts must explicitly report sRGB and `unorm8`
before pixel readback. The adapter replays the captured source through the
observed draw arguments/context and compares exact RGBA. It checks the current
identity, seek, slot, node, epoch, generation, geometry and target pixels again
after asynchronous PNG conversion. Identity/access/target drift is fatal. A
missing or unsafe source proof, incomplete spread, unsupported context format,
or bounded native materialization error uses the independent rendered-canvas
PNG fallback. Only VP8L WebP whose decoded RGBA equals the captured source is
retained; a verified native PNG is kept if WebP validation fails. Only one
native materializer may be in flight per document. Metadata reports native
pixels, not original bytes.

The A03/A04/A05 history remains: A03 materialized a first-body PNG and VP8L
but stopped before a manifest page; A04 persisted a first-body WebP; A05
stopped before manifest/END/ZIP. The A05 trace showed only `mode-nav-open`
disappearing. The reviewed exception masks exactly that root token only for a
fully verified native group; global/readiness/END signatures, PNG fallback and
every other field remain strict.

The A10/B10 paragraph below is a historical checkpoint, superseded by the B14 audit. A10 passed with 10/10 pages saved as lossless VP8L WebP at 1440x2048; decoded RGBA matched each draw-time native source PNG, complete history/replay/stability proof was present, RTL order and actual END were confirmed, and ZIP/Catalog evidence matched the pre-package proof. B10 completed 38 rendered-PNG pages at 934x1329 with actual END and ZIP/Catalog audit passing. B13 later observed B's 844x1200 source-canvas history for slots 2/3: 16 HTMLImageElement draws cover an exact 4x4 grid of 211x300 tiles. B14 subsequently verified full native output for all 38 B pages. Do not infer wire format or original bytes. A10/B10 proofs are in output/herosweb_experiment/native-independent/live-20261123-02/proofs/.

B11 is a separate historical bounded diagnostic on an isolated clone: it captured three rendered PNGs with max_pages=3 and stopped before END, ZIP and Artifact creation. Twelve viewer draws were observed; the first body used an immediate 844x1200 HTMLCanvasElement source and a 934x1329 target. Its upstream history was not logged, so B11 alone cannot establish a tile mapping. B13 subsequently captured the missing source-history evidence for the exact observed 844x1200 profile on slots 2/3; see the current profile contract and B13 checkpoint below. B11 audit: output/herosweb_experiment/native-independent/live-20261123-03/proofs/B11-first3-diagnostic-audit.json; raw metadata: output/herosweb_experiment/native-independent/proofs/live20261123B11first3/. The clone preserved 108 source/resource rows and five existing Artifacts, added no Artifact, and left Item 103 pending after public reset. Original JPEG bytes remain unproven.

A06 was the earlier successful full live run: it reached END and produced a 10-page ZIP
and Catalog completion, but only slot 1 was native VP8L and slots 2-10 were
rendered PNG. Durable per-page identity/END audit was incomplete after
packaging cleanup. A07 diagnostic evidence at
`output/herosweb_experiment/native-independent/proofs/live20261123A07diag01/`
showed actual draws for slots 2/3 at seek 15 while both wrappers were offscreen
with zero viewport intersection. The earlier 98% draw-time gate therefore
rejected valid candidates. This A07 production fix has synthetic coverage.
Post-fix A08 stopped before encoder/capture with an observed-layout error, but
its exact failing parser input was not saved. A09 retained the failing input at
`output/herosweb_experiment/native-independent/proofs/live20261123A09full01/herosweb-dca88b215773f/parse-layout-audit.json`.
That snapshot proves the only missing required root mode was `mode-has-pr` at
seek 13/17, with the active body pair and next body slot loading and no canvases.
At the A09 checkpoint, A06 was the latest successful full run; A10 and B10 have since superseded that checkpoint.

The bounded initialization wait recognizes the observed resumed shape rather than
fixed wrapper-count/seek tuples. A09 (17 wrappers/seek 13) and B12 (45 wrappers/seek 41)
first showed the current body pair and next body pending, all other bodies empty,
and no canvases, with only `mode-has-pr` missing. The eight 2026-12-10 snapshots
confirmed that same relationship at other counts and restored seeks; see the
current PR initialization section above. A shallow provisional snapshot passes
the strict structural parser and the actual active pair must match the seek,
but the provisional layout is never accepted or frozen. URL/header/access guards
remain active until the actual PR mode appears, then normal strict freeze and
rewind proceed. This is initialization-only: draw-time pending-PR proof remains
restricted to initial max seek/pair start 0.

The synthetic browser tests cover pre-slide pair acquisition, the initial
pending-PR shell, later-pair missing-PR rejection, wrong seek/owner, subpixel
and larger geometry changes, reset invalidation, asynchronous target drift,
PNG fallback and the existing `mode-nav-open` boundary. The final affected
suite passed (81 tests, no skips, 5 existing asyncio warnings) before removal
of a redundant episode-ID check; the final targeted resumed cases then passed
(4 tests, no skips). A07 and A09 source reviews passed. **At this B12-era
checkpoint**, A10/B10 live outcomes and the B11/B13 diagnostics were current;
B13 had established an observed 844x1200 source-tile profile and synthetic
support, while full B native output was then unverified. B14 later passed that
full B audit as summarized above. The B12 synthetic regression extends only
the bounded initial wait to the observed 45/38/45/41 profile; independent
source review passed with BLOCKING 0. See
`runbooks/herosweb-free/PROGRESS.md` for command, duration and history.
Original response bytes remain unproven;
the bounded JPEG reconstruction helper accepted no candidate, which does not
prove restoration impossible. A future evidence-driven original-byte task must
remain separate from the current rendered and source-native paths.

## B13 observed source-grid profile - historical diagnostic, superseded by B14

B13's bounded max-pages-3 diagnostic observed slots 2/3 at public seek 43 on
Work B. Each 844x1200 source canvas received 16 upstream `HTMLImageElement`
draws covering an exact 4x4 grid of 211x300 source/destination rectangles.
The source canvas was reused across slots; the browser regression checks
distinct point-in-time pixel snapshots by matching saved decoded RGBA to each
slot's source proof. Context evidence was sRGB/unorm8, identity transform,
alpha 1 and source-over. This establishes the observed canvas/tile profile,
not a JPEG wire format or original-byte claim.

The native validator accepts only the observed A profile (1440x2048 with
360x512 `HTMLImageElement` tiles) and this B profile (844x1200 with 211x300
`HTMLImageElement` tiles). Both require exact integer 1:1 full-grid coverage
and exact source replay/decoded RGBA checks. B does not claim MCU alignment.
A10 was the only full native episode audit at this checkpoint; B14 later
verified all 38 B pages. B13 evidence: `output/herosweb_experiment/native-independent/live-20261123-03/proofs/B13-live-first3-audit.json` and
`output/herosweb_experiment/native-independent/proofs/live20261123B13first3/herosweb-0f023839d7bca/capture-signature-audit.json`.

The affected verification command
`.venv\Scripts\python.exe -m pytest tests/unit/test_herosweb_native_capture.py tests/integration/test_herosweb_adapter_browser.py --basetemp "$env:TEMP\hweb-profile-affected" -q --tb=short`
passed with 96 tests, 0 skips and 5 existing pytest-asyncio deprecation
warnings (260.95 s). The focused A/B profile gate passed 34 tests, 0 skips.
Changed-path Ruff, `py_compile` and `git diff --check` passed. No new live
browser request was made for this implementation.

## B14 full B source-native capture - current Phase 06 result

Tester and independent Reviewer passed the standard-CLI B14 audit. All 38
ordered ZIP members are lossless VP8L WebP at 844x1200. Every decoded RGBA
image matches its retained exact source-PNG proof; full 16-tile history,
replay, pixel stability and free-entry identity were confirmed. After all 38
bodies were captured, actual END was confirmed at public seek 1 with Last
wrapper index 44. ZIP order/CRC and pre-package manifest/progress digests
matched. The independent contact sheet was upright and contained page content
without UI.

- Audit: `output/herosweb_experiment/native-independent/live-20261123-03/proofs/B14-full-independent-audit.json`.
- Run 19 succeeded at END with 38 pages; Artifact 6 is 17,021,762 bytes with SHA-256 `70b6c574e7cce30654ee2cb22e1da44fdb071848d1e63abad396c6cc2b084d95`. Item 103 completed. All 108 Source rows and the resource rows are unchanged; prior Run/Artifact history is preserved. The final replan has no eligible/direct/quota candidates and skips the completed item.
- 719 requests returned HTTP 200; no 403/429/5xx, challenge, CAPTCHA or retry was observed. The source/config freeze was unchanged (230 Python files plus runtime configuration and the four native code/test hashes recorded in `PROGRESS.md`). A diagnostic recorder still emitted stale 1440-only profile warnings; the retained proof and independent full audit confirmed all 38 images use the 844x1200 profile successfully.
- B10 (rendered PNG), B11 (first-body bounded diagnostic), B12 (resumed loading), and B13 (three-page source-grid diagnostic) are historical checkpoints superseded for current full-run status. Their individual observations and limitations remain recorded above. Original JPEG bytes remain unproven, not impossible.
