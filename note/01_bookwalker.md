## 公開無料版のDiscoveryと非消費Batch（2026-12-25）

`reader_controls.py`の`is_bookwalker_free_control()`は商品自身のmain action scopeから
`read_free`・表示「無料で読む」・正規UUIDの`data-uuid`・HTTPS bookwalker.jpの同一
`/de<UUID>/?sample=2`を要求する。追加query/fragment、別host/UUID、UUID欠落、通常試し読み、
タイトルやbadgeだけではfreeにしない。Discoveryの優先はowned > free > quota > paid > unknown。
既存owned/quotaの保存規則を保ち、free自体はincrementalのstable boundaryにしない。
既存freeのpaid/unknown化は観測で反映する。既知quota/ownedより古い商品の再確認にはFullを使う。

BookWalker Policyはfreeを非消費directとし、当日のlocal quotaが0でも複数冊を選べる。
明示的な`free_until`が現在時刻以下なら`free_expired`で除外する。実サイトの無料終了日時の
書式は未確認なのでDiscoveryでは日時を推測せずNULLとし、実行時の入口を再検証する。
directでは購入済みと検証済み無料版のcontrolを合わせ、既存の有界安定観測で一意性を要求する。
選択した無料controlはclick直前にも属性を再確認し、遷移先のHTTPS viewer.bookwalker.jp、
単一の同一CID、実確認した単一cty=1、sampleなし/単一sample=2を要求する。
既知の試し読みcty=2、sample=1、別CID、CID/cty欠落・重複は停止する。
無料入口が消えてtrial/quota/subscriptionだけになってもfallbackしない。

商品UUIDをSource/Item identityとして保つため、同巻の通常版や別キャンペーン版は別Itemとなる。
完了は選択した無料商品だけに適用し、通常版全体の取得済み判定に転用しない。既存のGUI範囲選択と
`discovery_scope.from_url/through_url/excluded_external_ids`を使い、選択後にFull Discovery→
`batch plan --site bookwalker --key <key>`でfree/direct/非消費を確認して`batch run`する。
新しい設定/CLI/schemaはない。出力は通常のmanifest・ZIP・Artifact・CrawlRunを使い、
max_pages、same-content、END、source-native proof、まる読み590秒予算は変更しない。
freeにはquota専用resumeを適用しない。

指定series 216977の完全一覧は27商品で、無料版1〜12巻と別IDの無料版1〜3巻、通常版12商品を確認した。
例えば最初の無料12巻`41a82b63-4957-428c-be51-42e8020c128e`から最初の無料1巻
`982fb520-71b2-406c-9947-1c6bb170390d`までを両端含めて選ぶと、観測時の最初の12無料商品を選べる。
並びと公開状態は変化し得るため、保存時は現在の完全一覧で選択を確認する。
重複する無料1〜3巻の版の差と、通常版全ページとの同一性は未確認であり自動推測しない。

実サイトでは無料1巻`982fb520-71b2-406c-9947-1c6bb170390d`のfree判定と、通常Adapterの
prepare/direct initialize→同一CIDの`cty=1` viewer→`1/194`・CONTENTを確認した。
初回はクリック後にURLが変わらず停止したが、追加の有界診断と同じ本番入口の再確認で成功した。
失敗時にtrial/quotaへ切り替えていない。作成Pageは閉じて共有Page数2→2を確認し、
通常Catalog/Watchlistとquota履歴は変更していない。

隔離Watchlist/CatalogのFull Discoveryは対象無料1冊だけを観測してcomplete/exhaustedとなり、
CLI Batch planはfree→direct 1件、quota 0件、local枠1→1だった。通常CLI Batchも同じ設定で
194ページを取得してENDへ到達し、ZIP/Artifact/CrawlRun成功とItem completedを確認した。
quota_started_at/access_granted_untilはともにNULLのまま。ZIPは194メンバー、CRC検証成功、
CatalogのSHA-256一致、60,498,036 bytes。Catalog/Watchlist/Books/diagnosticsは
`.tmp/bookwalker-free-live-20261225/`に隔離し、非秘密の検証結果を`live-report.json`へ保存した。
cty=1だけを許可する最終gateも同じ無料商品で再確認し、単一CID・cty=1・sampleなしで通過、
専用Pageを閉じて共有Page数2→2を確認した。この再確認ではcaptureを実行していない。
この1商品以外の無料readerでのEND、重複する別無料版の内容比較は未検証である。

unknown表示の報告後、通常Catalogの登録済み無料1〜12巻をread-onlyで確認し、全件free・
GUI Inventoryのdirect 12件/unknown 0件・CLI Batch計画のdirect 12件/quota 0件を確認した。
同じ保存済み範囲を通常Discovery Adapterで再観測しても12件すべてfreeとなった。
Catalogへの書込とreader操作は行っていない。範囲選択用の公開一覧previewは商品詳細の
権利を判定せずaccess=unknownを返すため、通常Discoveryの保存結果と区別する。

テストはreader control/Discovery/Policy/Batch Unit 111 passed、Adapter/Executor Unitと
Discovery/Adapter/巻頭素材Chromiumのaffected 406 passed。最後のcty=1 gate追加後に
free/strict direct/quota/trialの23件を再確認してPASS（試し読みcty=2・cty欠落/重複を含む）。
各実行のskipは0。変更箇所のRuffとdiff checkはPASS。全体Ruffは未変更の
`site_adapters/mangapark/discovery.py:170`と`tests/unit/test_mangapark_policy.py:122`の
既存DTZ001 2件で失敗する。BookWalker-local変更でshared Core/schema/captureは未変更のため
full pytestとResearch suiteは未実行。

## 終了処理の公開作品検索（2026-12-24）

全巻の巻頭素材準備画面ではURL空欄の公開巻取得から、現在有効な保存済み巻対応→登録済みシリーズ→
作品名検索の順でシリーズを探す。「作品名から探す」は保存済みURLを迂回する。起動時の自動通信はしない。
`site_adapters/bookwalker/work_search.py` が `/search/?word=...` の静的GET文書を読む。
`section.t-c-list-main .t-c-tile-card` のタイトル商品リンク、著者、種類、レーベルだけを候補に使う。
検索履歴・おすすめ・試し読みリンクは候補へ混ぜない。先頭ページ最大24候補で停止し、
表示件数・カード数・総件数を検証して全件性を判定する。HTTP 404でも0件カウンタと既知の無結果表示が
一致すれば0件とするが、通信異常・未知DOM・redirect・不整合は読取失敗として手動入力を案内する。
作品名はNFKC/空白/casefoldと、カードで確認した末尾レーベルだけを正規化する。版の文字列は除去しない。
自動選択には完全な検索結果、Workの著者と既知の種類、同名候補の書誌欠落がないこと、一意な一致を要求する。
未知の著者/種類・「他」で省略された著者・版違い・競合・部分結果は候補欄からの明示選択に戻す。
選択商品のcanonical、パンくず内の一意な正規シリーズ一覧URL、最新完全一覧への商品所属を確認する。
`frontmatter_mapping.find_mapping_reference()` が既存の共有CDP専用Page・静的文書制限・AccessGuard・
文書間pacing・Catalog/巻頭browser lockを使って直列化する。検索結果は対応表の候補としてだけ渡し、
巻対応の保存や素材取得を自動実行しない。新規CLI・設定・恒久検索cacheはなく、対応保存に既存series URLを使う。
単巻の手動指定・通常Discovery/Catalog/Watchlist/Batch・viewer captureは変更しない。

実サイトでは共有CDPで「隙間」を検索して全18候補・著者「高妍」・種類「マンガ」を確認し、
選択商品から `https://bookwalker.jp/series/509999/list/` を取得できた。存在しない検索語でHTTP 404の
0件表示を確認し、実装した `search_works()` も完全な0候補として返すことを確認した。
公開書誌を与えた `exact_candidate()` の自動選択から既存のシリーズ読取までを続けて実行し、
全4商品と選択商品の所属も確認した。「ようこそ実力至上主義の教室へ」は10候補で、
マンガ・ラノベ・本棚・画集の混在を確認した。この2作品以外の検索DOMは未確認である。
画像・Cookie・認証情報は調査出力へ保存していない。素材再取得・完成ZIP再生成はこの検索確認には含めない。
自動選択・手動候補・0件・通信失敗・入力変更・保存優先と、人工Chromiumで件数/URL/パンくずの
不整合・redirect・未知DOM・読取中のscript/reader非実行を回帰検証した。
検証は `test_frontmatter_mapping.py`・`test_frontmatter.py`・`test_frontmatter_matching.py`・
`test_volume_builder.py`・`test_finalized_output_lifecycle.py` のUnit/Qt、および
`test_bookwalker_work_search_browser.py`・`test_bookwalker_frontmatter_browser.py` のChromiumで
402 passed、skip 0。Windowsの長い保存先による14件は短い `.tmp/bw2` で同じ群を再実行して通過した。
変更PythonのRuff・diff checkはPASS。全体 `ruff check src tests` は今回未変更の
`site_adapters/mangapark/discovery.py:170` と `tests/unit/test_mangapark_policy.py:122` の
既存DTZ001 2件で失敗する。shared/Coreやcapture変更がないためfull suite/Researchは未実行。

## 再開照合前の描画安定待ち（2026-12-24）

表示寸法が変わった再開では、保存済み境界へ戻した後、native画像を照合する前に
完全なframe key（CID・位置・総数・canvas identity/version・内部/CSS寸法・connected・
signature）が100ms間隔で4回連続して変化しなくなるまで待つ。画素signatureだけの一致では
再描画の完了としない。待機は照合・一度だけの描き直しと同じ既存14秒期限内で行い、
位置や寸法の変化・不正frame・version増加やcanvas置換の根拠のない変化は照合前に停止する。
安定待ち中はキー操作やcaptureを追加しない。
照合中・照合後のframe一致、全partの保存画像との一致、最初の送り直前のframe確認、
再描画の再試行回数、590秒予算は従来どおり。CLI・設定・保存形式に追加はない。
`bookwalker_resume_boundary` に `settle_observations` / `settle_repaints` を残す。

12月24日06:12と06:30 JSTの通常Batchは、Source 1936（SAOプログレッシブ第1巻）の
32枚からの再開で停止した。06:30の診断は32/532、保存時layout=[1904,937,1904,937]、
今回=[2859,1479,1906,986]。両partのファイルSHA-256は保存画像と一致したが、
照合前後のcontent versionが47→62、描き直し後も77→92となり、後者で停止した。
他のframe項目の変化は診断されていない。06:12のエラーは送り直前の境界変化であり、
当時の診断が上書きされているため、変化したfieldは特定できない。
再描画が続いた理由まではログから断定しない。単なる画像一致でframe gateを通さず、
描画が落ち着いた時点から既存の厳密照合を開始する。

保存済み32画像・18表示単位を `read_session_manifest()` でread-only検証し、
画像、manifest、progress、再開参照が検証前後で不変であることを確認した。
実quotaを使う再実行は行っておらず、このSourceの実サイト再開成功は未確認。

検証はresume/adapter/Batch/PolicyのUnit 122件、BookWalker adapterのローカルChromium
Integration 104件、実capture経路の再開Integration 2件がPASS（計228件、skip 0）。
同一画素の再描画が止まってからの照合・次表示への送り、再描画継続時の期限停止、
位置・寸法・裏付けのないsignature変化・version逆行の照合前停止を検証した。
照合中の再描画が繰り返す場合や画素不一致等の既存停止テストも通過した。
変更したPythonのRuffとdiff検査はPASS。全体Ruffには既存MangaParkのDTZ001が2件残る。
site-local変更のためfull suite、Research helper未変更のためResearch suiteは未実行。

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
BookWalker quota and capture/resume sessions never enter this automatic retry.
Owned direct acquisition can use the common timeout retry after revalidation.
Adapter navigation/capture proof is unchanged. Local synthetic/browser coverage
is available; no new real-site retry verification was performed.

For a non-consuming direct `UnknownPageStateError`, normal Batch may skip the
episode for the current run after recording the failure and closing the Page.
The BookWalker viewer URL must identify the selected source UUID outside sample
mode. A visible reader canvas and no visible end overlay or access prompt allow
the skip.
This check is covered by a local browser fixture.

## Discovery target pacing (2026-11-13)

CLI/GUI Discover uses shared `discovery_inter_target_delay_ms` (3000 ms in
the root YAML) after this target closes, only before another target starts.
The first/single/final target adds no delay; site changes retain the previous
site setting. Existing listing-page waits remain independent. See
[shared runtime details](00_core.md#phase-1-runtime-settings--pacing).
Synthetic CLI/worker ordering is verified; live timing is unverified.

## Stage07 complete-list preview / exclusion replay (2026-11-03)

GUI Work detail now supports strict canonical series-list URLs for a complete
single page only. Two native count markers in the same list section must agree
on1..N/totalN and equal the visible card count (max5000); latest-release sort,
unique heading/canonical, no next-page control and a second stable product read
are required. One product GUID per visible card; repeated image/title links
within that card collapse, cross-card duplicates and unsafe/ambiguous links
block. Exact ?sample=1 trial and ?sample=2 free-reader controls are ignored,
never followed; each card must still supply a canonical product link. Unknown
sample values, additional query parameters and fragments remain blocked.
Scripts/resources/POSTs/redirects are denied. Preview fetches no products and
reports access unknown; latest-first DOM order supplies positionsN..1, never
title-number guesses. Multi-page/filter/unknown-sort forms remain unsupported.

Exclusion preflight binds immutable products/title/identity/digest to the exact
Page/full target with30s TTL and consumes the cache once without listing reread.
Only selected canonical product documents are then read under the same static
guard. The existing URL/account/control-settle/access parser still runs; all
selected metadata buffers before first yield/inventory. Unknown access or any
missing/redirected product fails closed. Normal unscoped/bounded Discovery keeps
its prior navigation, streaming, metadata and access semantics unchanged.
No reader, grants, purchase, Capture or data write occurs during GUI preview.

Live2026-11-03 series317089:11unique products11..1 and valid pure hole plan.
Two static product observations exercised paid and owned with existing parser;
no reader control was clicked. This does not prove all products/accounts/sorts.
Synthetic duplicate/count/sort/URL/cache/failure tests, normal Discovery and
registration/GUI regression plus independent review are in PROGRESS.md.

2026-12-13のseries218542の巻頭素材向け公開巻取得で、先頭の
「2.5次元の誘惑【期間限定無料】 1」の「無料で読む」が
`/de75b25218-bb13-4c74-a992-1e53f3e6665d/?sample=2`であることを確認した。
同じカードの表紙・タイトルにはqueryなしの正規商品URLがある。
旧処理はsample=1だけを除外していたため`BookWalker product link is not canonical`で停止した。
sample=2も商品列挙から除外し、通常の共有CDP・専用Page・静的文書ガードで再確認すると、
2回の安定読取と全件数の一致を通過し、26商品・title「2.5次元の誘惑」を取得できた。
通常25巻と無料版1商品の併存であり、通常1巻と無料版1巻を同じ商品へmergeしない。
第1巻が複数候補ならGUIで通常版を選ぶ。素材準備・対応保存・Catalog/Watchlist書込は未実施。
reader、試し読み、無料で読む、購入操作は行っていない。最初のsandbox内Probeは
静的GETの通信確認で失敗し、同じ処理を許可された環境で実行して上記挙動を確認した。
診断スクリプトは`.tmp/bw218542_probe.py`（公開リンクと書誌だけ、認証情報・画像なし）。
検証は`test_bookwalker_listing_preview_browser.py`が74 passed、既存の
`test_bookwalker_discovery.py`・`test_bookwalker_discovery_browser.py`・
`test_bookwalker_frontmatter_browser.py`・`test_frontmatter_mapping.py`が165 passed、合計239、skip 0。
sample=1/2で正規商品だけが列挙されること、readerを開かないこと、未知sample値・追加query・
fragmentは停止することを旧／現行一覧DOMで検証した。変更PythonのRuffとdiff checkはpass。
Full suiteとResearch/Probeのテスト群、素材captureのliveは未実行（公開一覧読取に限定し、
通常Discoveryと素材処理の関連Unit/Chromium/Qtを検証済み。viewer/captureの契約は変更なし）。

## Watchlist URL registration hook (Stage 06A, 2026-11-03)

Series-list entry; series identity.
Strict new-entry URL validation is supplied by registration/resolver.py and the
site-owned pure hook. Existing Discovery input, capture and access semantics
are unchanged. Title is unknown unless independently observed; no identity is
inferred from a label. Optional title observation reads only the exact series
document, requires its unique matching canonical and the observed unique
`h1` shape `『...』の電子書籍一覧`, and returns the enclosed title. Redirects,
subresources and POSTs are blocked. Product-to-series conversion is unsupported.
One-work shared-CDP live verification passed for series 317089 at 05:54 JST on
2026-11-03; no product/reader was opened and no data/resource action occurred.
Complete-list preview now follows the separate Stage07 contract above.
The registration Page is dedicated and its restrictive route remains through
caller cleanup until Page close, including error/delayed-script paths. It is
never reused for reading or Discovery; shared browser/context routing is untouched.
Final Page-lifetime guard live recheck on the same series317089 passed at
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

# 01. BookWalker 現行実装ノート

このファイルはBookWalker Adapterの**現在の実装詳細と実サイト観測**をまとめる。BookWalker固有の実装・運用を変更した場合は、このnoteも同じ変更で更新する。

共通Runner / Browser Session / output / packagingの詳細は `note/00_core.md` を参照。

最終同期: 2026-12-25

## 表示寸法が異なる場合の単ページ・見開き再開（2026-12-04）

Source 1906の保存境界は273/349。保存時のlayoutは `[1920,945,1920,945]` で、
native captureの描画領域は1つ、最後の確定groupは再構成JPEG 1枚だった。
2026-12-04 05:36の再開では同一CID・位置・総数で安定し、layoutは
`[2861,1415,1907,943]` だった。旧実装は境界に2枚を求めたため、再取得前に停止した。

Source 1911の最後の確定表示は362/370（再構成JPEG 2枚、各960x1280）。
保存時のlayoutは `[1904,985,1904,985]`。05:11の再開は同一CID・総数370、
363/370で安定したが `[1905,944,1905,944]` となり、以前の寸法完全一致で停止した。
保存済み362枚のうち、境界の各画像のSHA-256は互いに異なり、それぞれ1回だけ現れる。

表示寸法が保存時と違う場合、最後の確定groupがsource-nativeの1枚または2枚であり、各画像の
SHA-256が保存済みmanifest内で1回だけ現れるものに限り位置復元を試す。新しい寸法を
復元中に固定し、同一CID・総数と実際のページ操作で確定済み位置を描き直す。通常の
capture hookで表示全体を取得し、保存時と同じ枚数ならメモリ上で読み順のSHA-256を比較する。
ファイルが異なる場合は保存ファイルを再度hash照合し、同じ寸法と復号後の全RGBAを
読み順で比較する。Pillowで単一フレームJPEG/PNG/WebPをローカル復号し、最大16 MiB・
800万画素／part、通常の向きと色解釈に限る。高精度PNGは照合対象外。
RGBAに1画素でも差分がある場合や、同じRGBAの2枚で順序を区別できない場合は停止する。
全画像が一致し、取得前後で同じframe keyの場合のみ先へ進む。照合後に同一CID・総数・位置・
寸法でcanvas置換または描画version増加を観測した場合だけ、一致した旧結果を破棄し、
隣接表示との往復で新しい描画を得て一度だけ全画像を再照合する。往復は従来の最大8操作に
含め、初回照合からの14秒期限を共有する。最初の通常送りとその
入力再試行の直前も同じframeを照合する。Coreの保存済みidentity照合を通し、次が本文なら
同一CID・総数・新しい寸法でcounterが前進した表示から追記する。
比較用画像は保存済みファイルやmanifestへ書き込まない。既存の14秒の照合上限と
590秒の全体予算、quota・capture proof・保存単位を使う。CLI・設定・保存形式の追加はない。

保存時と再開時の取得枚数の相違、rendered fallback、重複・RGBA差分・順序逆転、位置・寸法の変化、根拠のない
描画変化、再照合での描画変化、期限切れは停止する。
表示寸法が一致する場合は既存の位置復元とframe joinを使う。
照合後の診断は `adapter_debug.bookwalker_resume_boundary` に位置・寸法・保存時と今回の枚数・返却経路・
結果に加え、比較方式 `file_sha256` / `decoded_rgba` と後者のpart別形式・一致結果を記録する。
描画変化時は変化した項目と描画versionを、再照合時は初回の結果も記録する。

単ページ対応では、ローカルChromiumで片側1枚のネイティブJPEGを描き直して表示寸法変更後も
一致すること、同じ画素の別codecでも照合できること、境界から次の表示に進むことを確認した。
Source 1906の273枚は読み取り専用のmanifest検証に通り、最後の1枚は照合対象になった。
関連Unit 466件、BookWalkerローカルChromium Integration 267件が通過し、skipは0件。
Source 1906の実サイト再入場は未実施。

06:12のSource 1911再開では362/370に戻り、再構成JPEG 2枚のSHA-256が保存2枚と
読み順で一致した。比較後のframe joinで停止した。失敗後HTMLも362/370、内部・CSSとも
1905x944だったが、当時は前後で異なったframe項目が記録されず、正確な変化は不明。
再描画対応の検証ではUnit 332件、関連browser Integration 28件が通過し、skipは0件。
1回の描き直しとcanvas置換では新しい2枚を照合して次の表示へ進むこと、再描画の反復、
再取得の片側差分、位置・寸法の変化、version増加の裏付けがないsignature差分では
停止することを確認した。実サイトの再試行は行わず、保存済みの362枚を保持した。

06:07のSource 1911再開では362/370のnative見開きを取得した。JPEG再構成の
`selected renderer draw mapping identity unavailable` で2枚ともロスレスWebPとなり、
当時のファイルSHA-256照合で停止した。両partは960x1280。照合用WebPは記録されておらず、
この試行の復号画素一致は未確認。保存済み再構成JPEG 2枚については、隔離したローカル
ChromiumとPillowの復号RGBAが全画素一致することを確認した。そのChromiumの復号結果から
同じ設定で作ったロスレスWebP 2枚も現行の照合を通過した。Source 1911の実サイト再試行は
行っていない。

復号比較を追加した最終実装では、関連Unit 332件と再開browser Integration 22件が通過し、
skipは0件。JPEG→WebPでの再開、1画素差、寸法違い、順序逆転、保存ファイル改変、
復号での同一画像2枚、向き情報と壊れた画像を検証した。

ファイルSHA-256照合を追加した実装では、関連Unit 328件、BookWalker browser Integration
250件が通過した。
最初の本文遷移の検証を追加した最終差分は関連browser 20件で再確認した。
人工Chromiumで見開きの復元・前方遷移、片側不一致、順序逆転、単ページ、
rendered経路、照合中／照合後の再描画、逆方向遷移、寸法の再変更を検証した。
別の生成fixtureでは両方のJPEGを実際に再構成し、CSS寸法を変えた後もSHA-256が
2枚とも一致して照合を通過することを確認した。各選択にskipはない。
変更ファイルのRuffとdiff検査は通過し、全体Ruffでは既存のComicFUZテストの
DTZ001が2件残る。site-local変更のためfull suiteと独立Research suiteは省略した。

実サイトの確認は購入済みとして記録された2冊をstrict directで試した。1冊は購入済み
入口を検出できず、もう1冊は初期化timeoutで、どちらも照合前に停止した。
隔離レポートは `output/bw-resume-layout-20261127-1f9f8505/report.json` と
`output/bw-resume-layout-20261127-43e90b75/report.json`。Source 1911のまる読みは
実行せず、途中データの362枚と再開試行履歴は保持されている。

## quota checkpointの同一表示再描画確認（2026-11-24）

`get_resume_checkpoint()` は描画待ち後の2回の観測を完全なframe join keyで照合する。
同じCID・current/total・内部/CSS寸法のまま再描画が挟まった場合だけ、100ms後に
描画待ちと新しい2回の観測をやり直す。初回込み最大3回、処理全体は既存の
`page_change_timeout_ms`（14秒）以内。各観測のconnected canvas identity/content version、
signature等を含む完全key一致を要求し、異なる2つのframeをそのまま承認しない。
CID/current/total/layoutの変化、欠落・不正frame、空白は即停止する。再確認中に
安定した別ページへ移った場合も初回に固定した境界との比較で拒否する。
再入場・キー操作・captureの取り直しは行わず、Runnerの保存直前identity照合、
既存のcapture proof、見開きall-or-none、quota記録・期限を利用する。
CLI/設定・manifest形式の追加はない。

失敗診断の`adapter_debug.bookwalker_checkpoint`に最終2観測のkey値、attempts、reason、
changed_fieldsを記録する。エラー文にもreason/attempts/changed_fieldsを含める
（期限終了はreason=deadline）。診断値はproofの代替にはしない。

2026-11-24 15:58:47 JSTのSource1913のquota Batchは、約70.8秒で
`ResumeError: BookWalker checkpoint frame is not stable`により停止した。
metricsの403/429/5xx/challengeは全て0件。manifestには37画像・21表示単位が確定し、
最終checkpointは37/342、layout=[1904,985,1904,985]。失敗時は39/342の見開きで、
native selectionは2-part、返却予定経路はreconstructed_jpegだったが未保存である。
先頭の`capture=new saved=0`は開始時の表示であり、停止時の保存数ではない。
`grant_unknown`等はこの失敗に続く通知で、quotaの再消費や画像破損の証拠ではない。
修正前は失敗した2観測の値を記録しておらず、liveで不一致になったfieldは特定不能。
同一ページの再描画で即停止する経路は人工browserで再現したが、実際の失敗fieldを
contentVersionと断定しない。

保存データは`read_session_manifest()`で全37画像のSHA-256、連番、21表示単位と
再開参照内bindingとの一致をread-only検証した。検証前後の再開参照・全取得ファイルの
SHA-256は不変。通常Catalogやquota履歴、既存画像・再開参照は変更していない。
実サイトreaderの再入場、追加quotaを使う再実行は行っておらず、実まる読みでの
再開成功は未確認。BookWalker固有checkpointのみの修正で、共通Coreの契約は変更しない。

回帰検証はresume Unitと人工Chromiumで、同一pixelsの再描画がcontentVersionだけを
変える場合の新しい完全frame join、一時的/継続的な不一致、CID/位置/総数/layout変更、
欠落frame・空白・期限終了を対象とする。adapter/original/native capture、native source、
purchased mapping、lossless JPEG、terminal、resumeと2つのBookWalker browser
Integration fileは613 passed、0 skipped（179.57秒）。その後に再確認の組間で別ページへ
移るUnitケースを追加し、最新のresume Unit全42件もPASS（8.81秒）、skip 0。
`ruff check src tests`と変更した5ファイルの`git diff --check`はPASS。
初回は既定の`pytest-of-kensu`一時directoryへの権限不足により68件のsetup errorが出たため、
workspace内の専用`--basetemp`で関連選択全体を再実行し上記のPASSを確認した。
既存のpytest-asyncio/Pillow等の非推奨warningは残る。full suiteはsite-local修正であるため、
Research suiteはhelper未変更のため未実行。liveの未確認範囲は上記の通り。

## Two-part retained redraw recovery / Source 1916 (2026-11-21)

現行のretained final-join再描画回復はsingle-partとexact-two-partを対象とする。
既存のraw atomic joinが全selected tupleと共通frameの安全性を証明し、
geometry/content両versionの増加だけを確認できた場合、100ms後に一度だけ
旧artifactを全て捨ててnativeを取り直す。左右を共に再選択し、各partの同一source/layout、
fresh draw/source/target version・新snapshot ID、および新しい共通frameの両ROIを
検証してから読書順で返す。JPEG解析は繰り返さず、既存のlossless WebPを使用する。
片側だけの再描画、source/layout/identity変更、pixel-only mismatch、証拠欠落、
2回目のrace、initial-selectionで既存retryを消費済みの場合はUNKNOWNで停止する。
待機だけでは旧artifactを承認しない。変更は既存のretry開始条件のpart数だけで、
raw atomic join、freshness、最終共通ROI proofとresource cleanupは既存処理を再利用する。

Source1916の2026-11-20 22:52:45 JST開始Batchは、診断
`output/diagnostics/bookwalker/run-ca9d6fe3c5ef433cb08a053cab50c26b.jsonl`
で`1/337`（original JPEG）と`2/337`（native lossless WebP）の成功を確認した。
次の`4/337`は2-part見開きで、最終join時に`geometryVersion`が5→7、
`targetContentVersion`が42→57へ変化した。同一CID/counter/canvas/reset epochのまま
左右それぞれに新しいdrawが記録され、`capture window common anchor changed`
（mismatch=`geometryVersion`）で停止した。診断の`returned_path=reconstructed_jpeg`
は選択経路であり、`failure_reason`があるこの見開きの保存成功を意味しない。
2枚保存後の停止だが、viewer counterの`2/337`自体は成功している。
metricsの停止理由は`UnknownPageStateError`で、403/429/challengeは0件。

翌2026-11-21 06:52のBatchは別の`ResumeError`で、再開初期化中の
CID/総数/layout比較で停止した。現行エラー文はどのfieldが違ったかを含まない。
利用者が復元した`catalog.sqlite.resume/bookwalker/data/8e293e225d5e42c5bfda029f8bf6fd63/`
のmanifestと06:52失敗時の保存HTML/metadataを照合し、layout不一致を特定した。
保存済みcheckpointは`current=2, total=337, layout=[1904,985,1904,985]`。
失敗時HTMLの同一CID/counter `4/337`ではcurrentScreen canvasの内部寸法が
`2859x1479`、inline CSS表示寸法が`1906x986`だった。内部/表示寸法比は1.5で、
保存時の1.0から変わっている。利用者から実行間のズーム変更の申告があった。
devicePixelRatio自体の値は保存証拠に無い。内部寸法だけでも既存の
厳密layout比較に確実に不一致となる。位置2→4はこのエラーの比較対象ではなく、
既存の有界位置復元に入る前にlayout比較が停止させている。

復元データはCoreの`read_session_manifest()`で検証済み。2画像ともSHA-256、decode、
960x1280寸法が正しく、Catalog/Work/Item/Source/Targetのbindingもread-only照合で一致した。
調査前後に再開参照・manifest・画像・diagnosticsのSHA-256が不変であることを確認した。
要約は`output/diagnostics/bw1916-resume-investigation-20261121/summary.json`。
この時点のresumeは内部解像度とCSS表示寸法の両方に保存時との一致を要求していた。
現行の不一致時の照合は上記「表示寸法が異なる場合の見開き再開」を参照する。
再開参照の削除後は新規取得となるが、
削除自体は上記capture修正の代替にならない。quota履歴は復元しない。
本調査は保存済みmetrics/Catalog（read-only）/capture診断/codeの照合だけで行い、
実サイトのreaderは開いていない。保存時の見開き停止は修正前の実サイト証拠であり、
修正後の実サイト回復成功を意味しない。
synthetic browserで同じmutable sourceを左右へ再利用し、旧JPEGを両方破棄して
fresh nativeを読書順で返すこと、片側再描画・source/layout/identity/window/reset変更・
fresh source snapshot欠落・再race・片側pixel mutation・retry使用済み・cancel時の
fail-closed/cleanupを検証する。
復元データ調査ではCID/total/layout不一致を移動前に拒否する既存Unitを再実行し、
3 passed、0 skipped（resume調査のみの時点）。

修正後の関連Unitとbrowser Integration（adapter/original/native capture、native source、
purchased mapping、lossless JPEG、terminal、resume、および2つのBookWalker browser
Integration file）は596 passed、0 skipped（183.61秒）。最後にcleanup検証を強化した
見開き13ケースを再実行し13 passed、0 skipped。`ruff check src tests`と変更fileの
`git diff --check`は成功。warningは既存のpytest-asyncio/Pillow等の非推奨警告。
BookWalker固有のretry開始条件だけの変更で共通Core/Batch/Browser変更は無いため、
full suiteと`note/00_core.md`更新は不要と判断した。Research/Probe helperは未変更で、
Research suiteも未実行。実サイトは保存診断を証拠として使用し、追加quotaを使うlive
再実行はしていない。修正後の実まる読みでの回復成功と全巻取得は未確認。

## Retained final-join redraw recovery mechanics (2026-11-17 / 2026-11-21)

Source1927の18:09 Batchは2画像保存後、counter `3/374` のcaptureで停止した。
保存diagnosticsはCID、counter、renderer canvas、trace/reset epoch、寸法が同じで、
`geometryVersion`が3→4、`targetContentVersion`が34→41、同一配置のrenderer drawが
operation4917→8576、source canvas4のcontent versionが4805→8408へ変化していた。
古いreconstructed JPEGの最終照合を拒否した停止であり、チケット入口・403・429の問題ではない。
別Workのarchive maintenance warningはこの停止原因ではなく、過去ZIP/statusを変更していない。

現在はsingle-partまたはexact-two-partのretained final joinで、完全なraw atomic anchorで両versionの増加と
全fixed field/安全flag/旧selected tupleの一致が確認できれば、失敗した画像を全て破棄して
100ms後に1回だけfresh native captureを試す。sanitized diagnostic JSONはretry authorityにしない。
新しい選択でも同一CID/counter/canvas object/window token/geometry generation/trace/reset epoch/
寸法/安全flagを維持し、source objectとsource/destination矩形が一致することが必須。
draw・source content・target content versionが進み、source/target snapshot IDも新しくなければ停止する。
retryは新しいROI baselineをpinし、fresh drawのretained flagがfalseでも完全なfinal atomic ROI joinを
必須にする。JPEG解析は繰り返さず新しいnative PNGを既存のlossless WebPへencodeして返す。
古いJPEG/PNGを再利用しない。pixel-only mismatch、source/layout/identity変更、証拠欠落、
2回目のrace、既存redraw retry使用済みはUNKNOWN。exact-twoも上記の全part取り直しを使い、
既存の共通frame/両ROIの証明条件は維持する。
cancelを含めnative ledger/snapshots/ROI handlesとretry用pinned renderer handleは終了時に解放する。
CLI/config/output naming、navigation、max_pages、same-content guard、quota ruleは変更しない。
diagnosticsの`retained_redraw_retry`にattempt数・first failure・output_verifiedを保存する。

live確認は18:09に開始済みの同一viewer URLだけをshared Chrome/CDPの専用Pageで開き、
新しいまる読み入口をclickせず、Catalog/ZIPへのwriteなしで最大6画像に限定した。
元のactual位置3/374を記録し、通常RunnerのHome rewind後に1/374、2/374、3/374、
見開き5/374、6/374で合計6画像を保存し、max_pages=6の通常guardで停止した。
3/374と6/374のretained final joinはexact。実サイトでは新retryは発生していないため、
live retry成功や全374ページ/ZIP完成とは扱わない。finallyで3/374へ戻して作成Pageだけをcloseした。
証拠は`output/diagnostics/bw1927-retained-redraw-20261117-live1/summary.json`。
実account残時間の増減は独立計測しておらず、quota予約は解除/復元していない。
実サイト本文をfixtureへ転用していない。合成browser testでは旧JPEGを捨てて新色のnative pixelsを返すこと、
fresh non-retained drawでも最終join必須、再race、source/layout/counter/window/reset変更、
settle中のidentity変更、cancel時のcleanupを確認する。

関連Unit/browser Integrationは545 passed、最終cleanupを含むtargeted確認は20 passed、ともに0 skipped。
ruff/diff checkも成功。
共通Core/Batch/Browserの変更はないため`note/00_core.md`更新とfull pytestは不要と判断した。
Research/Probe helperは変更しておらず個別Research suiteは未実行。
全巻の再取得・quota Batch再実行と、実サイトで新retryを発生させた検証は未実施。

## Current normal-crawl initial position guard (2026-10-31)

`BookWalkerAdapter.initialize()` now verifies the viewer's authorized `cid`,
the `1/N` counter, and a non-empty visible canvas before the first normal
capture. This applies to fresh `auto`, `direct`, and `quota` initialization after a
viewer is reached. If the restored counter is middle or final, the adapter
focuses the viewer and sends Playwright `Home` at most twice within the
existing `page_change_timeout_ms` budget. It accepts the rewind only when the
same content and total remain, the canvas has positive DOM/backing dimensions,
and a new 64x64 canvas signature is observed before the normal render-stability
wait. That pre-ready candidate may repaint while render readiness settles; the
post-ready stable and final observations must then share the same CID, `1/N`
counter, connected canvas identity, content version, dimensions, and non-empty
signature, with the final signature equal to the stable signature and different
from the pre-Home signature. Counter-first transitions with stale pixels, a
changed post-ready frame, or a second identity mutation fail closed as
`UnknownPageStateError`. Missing or changing identity, missing counter/canvas,
ignored Home, and unstable rendering stop before the first save. Already stable
`1/N` viewers do not receive Home; normal `go_next()` is unchanged. The
quota resume uses the saved-boundary redraw contract in section 20.6 instead of Home.
The entry-only/grant path keeps its existing reader position and only waits for
render readiness. Browser-backed synthetic coverage includes delayed viewer
mount, Home counter-before-paint behavior, and entry-only position retention.
The final affected W1/W2 selection is 442 passed, 0 skipped; Ruff and diff
checks pass. The renewed logged-in source-124 focused live check observed a
real End transition from `1/322` (signature `[2732494671,1489]`) to `322/322`
(signature `[3810581606,84]`), then invoked the production Home rewind on that
same page. Normal initialization and the subsequent forced End-to-Home check
completed; two focus attempts were recorded across the adapter lifecycle.
Cleanup restored
the created page to `1/322` with render readiness and closed it; the original
context returned to two pages. No W2 capture, live JPEG, or image artifact was
produced. The safe manifest is under
`.tmp/bw-owned-source124-w1-forced-home/20261030T211343129229Z/manifest.json`.

## Exact two-part executed-clear JPEG promotion (2026-10-31)

The existing one-part source-native and legacy paths remain unchanged. For an
ordinary body-page spread with exactly two integer, non-overlapping selected
renderer regions, the lossless shadow may use the executed-clear proof only
when both parts have complete native B tuples and one common renderer anchor.
The anchor joins the pre-selection `cid`/counter/canvas/geometry/trace stamp to
both selected calls, including each part's own source content version,
snapshot IDs, rectangle, and epoch. Historical per-part B versions are kept
separate from the current common renderer stamp.

After all asynchronous candidate matching, coefficient checks, and pixel
reconstruction finish, one synchronous browser task rechecks both current ROIs
against their immutable target snapshots and verifies the common stamp and
both call tuples before JPEG output. A missing or changed common proof is
unknown and stops the page. A stable JPEG-stage failure, such as one candidate
being unavailable, may fall back to both fresh native PNG parts only after the
final common-frame proof supplies exact current authority for both ROIs. A
final ROI mismatch or changed identity/geometry/snapshot/common-frame authority
is `UNKNOWN` and cannot reuse an old PNG. Output is all-or-none for the two
parts. Ambiguous/overlapping geometry and a second redraw race fail closed. The
bounded same-source redraw retry is limited to one fresh exact-two selection and
proof attempt. The normal single-part guard and source-PNG behavior are
retained.

Browser-backed synthetic coverage reuses one upstream/intermediate chain for
two distinct source JPEGs, draws the first part then redraws the shared chain
for the second, verifies two distinct JPEG outputs, and checks a final ROI
mutation fails the batch proof. This synthetic coverage is not live-site
verification. The bounded live checks verified the W1 Home path only; the
separate page-317 diagnostic observed four geometry boxes but no matching
destination and zero JPEG candidates, so the new exact-two live path remains
unexercised and has no live JPEG claim.

### Initial two-part redraw recovery (2026-11-02)

The observed pre-selection race now has one bounded recovery attempt. It is
eligible only when the existing raw failure recheck supplies a complete common
anchor and both selected tuples, both `geometryVersion` and
`targetContentVersion` increased, and every other common field is unchanged:
authorized book, exact counter, connected pinned canvas, dimensions, geometry
generation, trace/reset epochs and complete observer/safety flags. A changed
identity/generation, missing witness, selected-tuple mismatch, or a change to
only one version is not eligible. Diagnostic JSON is never retry authority.

After a 100 ms bounded settle, the adapter re-reads a pre-selection anchor on
the same pinned element, requires the same fixed fields and no version
regression, obtains page boxes and native draw calls anew, and selects both
parts again. Boxes and source IDs/canvases/rectangles/destinations must remain
the same, selected operation indices cannot regress, and the usual initial
batch proof must join this fresh selection. The old native buffers are not
materialized or reused. A second race, missing selection/snapshot, or read/
materialization failure becomes `UNKNOWN`, never an optional Core fallback.

Before any recovered output is returned (original JPEG, reconstructed JPEG,
or native PNG, including disabled original-JPEG capture), both current DOM
ROIs must exactly match private settled-renderer copies taken immediately
after the fresh initial anchor. Baseline creation and final comparison each
run in one synchronous browser task with the same complete before/after
common stamp and selected immutable draw tuples. Original target snapshots
must still exist with valid dimensions. The baseline itself is bound to the
same common stamp/tuples and is held via a per-capture Playwright JSHandle;
it is disposed on success and failure and never serialized into diagnostics.
This checks frame stability across capture, including already-rendered page
numbers/titles, rather than incorrectly requiring the complete renderer to
equal an earlier immediate post-image snapshot. No header recognition, pixel
exclusion, tolerance or output re-encoding is used. Output source identity,
mapping and JPEG coefficient checks retain their existing immutable source/
draw snapshots. Strict executed-clear reconstruction independently retains
its immediate-target/current-ROI exact provenance proof; this settled-frame
guard cannot replace or bypass it. Missing proof or any post-baseline differing
pixel stops the capture. This initial recovery consumes the existing one-redraw budget for
the capture, so a later reconstruction race cannot start a second retry.
There is no page navigation, global pacing/access change, new CLI/environment
setting, re-encoding rule, or change to the ordinary successful capture path.

`batch_initial_anchor_retry` records `attempt_count=1`, `output_verified`,
`settled_roi_baseline` availability/reason, and the final ROI proof when
reached, alongside the retained first failure. Final proof reason
`settled current DOM ROI batch exact` identifies the settled-frame comparison.
Recovered middle-page JPEGs are kept in the bounded JSONL instead of being
compacted as ordinary JPEG successes. The implementation is based on the
retained live failure trace below; local synthetic tests reproduce a fresh
two-part redraw, verify new native pixels and source-native JPEG recovery,
and cover the fail-closed boundaries. The first retained post-fix normal Batch
recurrence below passed fresh selection but failed the final ROI proof; full
recovered output remains unverified on the real viewer.
Validation including the settled-frame correction: 353 affected Unit/browser-Integration cases
passed, 0 skipped; Ruff for `src tests` and `git diff --check` passed. The
selection includes native/original capture and both adapter browser files.
Research/Probe and full repository suite were not run because this is a
BookWalker-local recovery without shared/Core changes. No real-site probe was
run during implementation: retained live evidence defines the race, while
synthetic fixtures verify the recovery contract. The subsequent user Batch
recurrence supplies the following real-viewer limitation.

The 2026-11-02 16:26 JST normal Batch (metrics run
`73c6faf3d5e84a94943b9c860a617c0f`, capture diagnostic run
`4c2e999e084b4b12baee9a974142effd`) stopped at `315/350` after 313 saved
images. Initial selection observed geometry/content versions 457/3432, while
the join observed 459/3447. The one fresh-selection retry succeeded, and both
legacy direct reconstruction parts passed mapping, raw JPEG and coefficient
checks. The final proof was available but not exact: right ROI `(952,0,739,983)`
had 141 differing pixels, and left ROI `(213,0,739,983)` had 1,648, each with
maximum channel difference 255. Before/after anchors were identical at
459/3447, with the same canvas, book, counter and selected tuples. Thus this
stop is a stable target-snapshot/current-renderer pixel mismatch, not another
anchor race. `returned_path=reconstructed_jpeg` and `output_used=true` describe
the prepared candidate; `output_verified=false` means the failing spread was
not returned or saved.

Offline inspection of the retained 1904x985 failure screenshot found exactly
141 non-white pixels in the right ROI's top 30 rows (page number `314`, global
bbox `[1648,13,1671,23)`) and 1,648 in the left ROI's top 30 rows (page number
`315` plus book title, bbox `[233,12,555,25)`). Both counts equal the respective
proof differences. Together with the independently observed historical
page-counter `fillText` case below, this strongly supports post-image renderer
header drawing as the cause. This run did not retain the expected target RGBA,
pixel-difference coordinates or an operation ledger, so exact localization and
operation attribution for every differing pixel remain unproven. The former
retry-wide final proof compared immediate post-image target snapshots with the
later complete renderer and rejected such overlays. The settled-frame baseline
above corrects that comparison for the recovery guard; the separate strict
executed-clear proof remains unchanged. The diagnosis used retained logs/
screenshot only, without live access. Browser-backed synthetic regressions
reproduce the former mismatch before baseline creation, then check source-native
PNG and legacy reconstructed JPEG recovery with later page-number/title drawing.
Output pixels remain equal to the source image without those headers. Later
pixel mutations (even when the synthetic stamp is unchanged), changed/missing
baseline identities/dimensions, missing target snapshots and anchor changes
during baseline creation still fail closed. A strict executed-clear spread with
the same overlay still rejects its separate provenance proof. No real-site
verification has been run for the settled-frame correction.

### Initial two-part anchor failure diagnostics (2026-11-02)

`BookWalker strict batch initial anchor changed` now retains bounded
`batch_initial_anchor_failure` metadata in `bookwalker_capture`. Its `checks`
contain at most the first rejected `initial_join` and the existing
`failure_recheck`, including the rejection/probe reasons, pre-selection and
observed common/per-part counter, authorized content identity, canvas IDs,
dimensions, connection/observer flags, trace/reset epochs, geometry/content
versions, expected/observed selected tuples, snapshot IDs, source versions,
rectangles, and exact changed-field names. The first rejected read survives
even when the recheck has become stable. Opaque geometry generation values are
not stored; a change is reported by the `geometryToken` field name only.
Records use an explicit field projection and the existing sanitizer, without
page bytes, signed URLs, cookies, or full raw trace payloads.

The same details appear in the bounded, sanitized
`output/diagnostics/bookwalker/run-<UUID>.jsonl` capture row (override:
`BOOKWALKER_DIAGNOSTICS_DIR`) and in a failed Batch run's
`output/batch/bookwalker/item-.../diagnostics/metadata.json` under
`adapter_debug.bookwalker_capture`. The capture row now also retains the
actual `UnknownPageStateError` message as `failure_reason`. No new setting or
additional ordinary-success browser read is required. Diagnostic collection
summarizes existing reads; the separately bounded recovery above controls
retries, while pacing, access, ZIP and Catalog behavior is unchanged.
Diagnostic construction/write failures cannot replace the capture
error, and per-capture metadata resets before the next capture.

The older source1874 failure occurred at `315/350` after 313 saved images,
without retained anchor differences. The 2026-11-02 15:35 JST recurrence
(`2e67c7b8ddbf4980807a3a2cc7dec039`, diagnostic run
`ec03c4ccc98348e6bfb47019c3426de9`) failed in the first candidate at `97/350`
after 95 saved images. Its pre-selection and first join share the same book,
counter, canvas ID `2`, trace epoch `105`, reset epoch `2`, dimensions, and
observer/safety flags. Only `geometryVersion` (148 -> 150) and
`targetContentVersion` (1079 -> 1094) changed, while retained native calls
increased from two to four. Both selected tuples match the observed tuples,
and both parts agree on the new common stamp. The existing failure recheck
still observes the same new stamp (150/1094), but rejects its mismatch against
the original pre-selection stamp (148/1079). This establishes additional
renderer drawing during the multi-read selection window as this failure's
immediate mechanism; it is not confined to the second book. It does not prove
before/after pixel equality or explain what caused the viewer's extra drawing.
The failure occurs before source materialization, JPEG matching or final ROI
proof. These retained observations motivate the implemented initial recovery
above; they are not post-fix live recovery evidence.
Local synthetic tests cover content/geometry generation changes, selected
source-version mismatch, a transient failed first join followed by a stable
recheck, inter-part common-stamp differences, sanitization/bounds, and log
write/construction failure isolation. The earlier diagnostics-only checkpoint
validated 240 distinct affected
Unit/browser-Integration cases passed, 0 skipped; Ruff and diff checks passed.
No live-site verification, Research/Probe or full suite was needed for this
adapter-local diagnostic-only change.

## Shared work-key scope inventory (2026-10-22)

BookWalker Discovery exposes a complete site-listing identity/position inventory
for successful Full runs. Core stores it only after iterator exhaustion and
Catalog finalization; a partial/error run does not create fresh proof. Scope
flags are automatically reflected per successful Discovery key. Incremental
enables observed Sources; failed runs preserve prior flags. `watch scope-sync`
is optional strict maintenance, and Batch uses current Catalog flags without
requiring its marker. Batch permits provisional ordinals and does not revisit
the site to re-evaluate a boundary. This shared Catalog feature did not change
BookWalker viewer/access behavior and was not live-verified as part of the
work-key change; see the runbook for the copy-first rollout.

Current shared simplification (2026-10-24): GUI/Batch/audit/renumber use current
acquisition flags and key order directly, with archive_order applied at ZIP naming.
No sync stamp or complete-listing proof gates ordinary operation or final renumber;
intermediate numbers may be provisional. Explicit scope-sync remains for deletions
and repair. DB stays v7 and no JSON fields are added. File/identity safeguards and
site-specific access/capture behavior are retained; no new live claim is made.

## 1. 目的と現在のscope

BookWalkerの商品ページまたはviewer URLから、現在コンテンツの本文だけを読書順で保存する。
優先順位はoriginal JPEG、検証済みlossless reconstructed JPEG、source/native pixelsのPNG、
rendered-canvas PNG fallbackである。PNG出力だけでは配信sourceがPNGだったとは判定しない。
lossless再構成の候補hostは購入済みの`bw-bv-epubs.bookwalker.jp`と、まる読み10分の
`viewer-epubs-ptrial.bookwalker.jp`を明示的に許可する。host一致は候補選択だけに使い、
選択drawとのmapping証明、raw JPEGの一意な全画素一致、MCU/DCT・量子化table・selector検証、
crop時の必須画素比較を通った場合だけJPEGを返す。

現在対応している主な挙動:

- 商品ページからreader候補を見つけてviewerへ移動
- Canvas本文取得
- 単ページ / 横長ページ / 見開き
- 見開きを右→左の読書順で個別artifact化
- loading待ちとbounded retry
- Terminal BookWalker notice/logo screens are excluded at their fixed N-1/N and N/N roles only after either the registered native artifact or the calibrated complete-canvas perceptual matcher, with pinned current canvas and stable counter/frame. Unknown, mixed, partial, or unstable screens remain content.
- NEXT_CONTENTをcaptureせず停止
- 商品情報からtitle / volume / author / genreを生成
- END / NEXT_CONTENT正常終了時にZIP化
- CDP接続した通常Chrome上でlogin/crawl

実サイト確認では、対象trial readerで59/59まで本文を保存し、その後のlogo screenを保存せず正常終了した実績がある。

BookWalkerのseries-scoped Discovery、Site Policy、Batch実行は実装済みである。Batchからのstrict `direct` / `quota` entryも実装済みである。Adapterを直接生成
した場合のstrategy defaultは`auto`で、`configure_run()`は`auto` / `direct` / `quota`を受け付け、
run stateへ保存する。

## Archive inspection and recrawl preparation (2026-10-22)

`scripts/prepare_recrawl.py --site bookwalker --catalog catalog.sqlite --show-all`
and the Work Finalization dialog use the shared Catalog-driven archive scanner.
The read-only scan resolves completed Items to matching Catalog ZIP Artifacts
and skips archived Works. Use `--work-key` for exact Work scope and
`--watchlist` to specify a separate Watchlist. The scanner checks archive
structure and ownership without opening a viewer or consuming access. See
[`00_core.md`](00_core.md) for the scan, preparation, and recovery contracts.

JPEG-only archives are `PREFERRED_ONLY`. As of 2026-11-04, PNGs only at the last
five saved-page numbers are accepted when at least one JPEG companion exists.
The first-ten and standalone-cover exceptions are disabled: opening PNGs
outside the tail are `FALLBACK_INCLUDED` and become recrawl candidates.
Archives containing only these allowed tail PNGs
and JPEGs are `PREFERRED_ONLY` and excluded from recrawl/apply by default.
Repeated `--item-id` filters individual Catalog Items, intersecting optional
site/work scope. With explicit IDs, `--force` also includes `PREFERRED_ONLY`
archives for a visually defective cover; classification and ambiguity/missing
safeguards remain unchanged. IDs are not ZIP prefixes: in the inspected Catalog,
ZIP 013 is Item 1880 and ZIP 019 is Item 1874. The verified read-only command is
`python scripts/prepare_recrawl.py --site bookwalker --work "ようこそ実力至上主義の教室へ" --item-id 1880 --item-id 1874 --force`.
It reports exactly two candidates; `--apply` is a separate opt-in to backup
those ZIPs and return those Items to pending. Other body PNGs,
PNG-only archives, ambiguous duplicate page numbers, nonstandard PNG naming
and unsupported formats remain problems. The tail range requires all JPEG/PNG
members to use unique canonical saved-page names, sorted numerically regardless
of ZIP order; they are not the viewer's original counter or the last five PNGs.
There is no separate `page-0001.png` exception for legacy names. Allowed tail
positions count toward `allowed_fallback_count` even when another body PNG
still requires recrawl. In a short archive, an opening page that is also in
the final five saved pages still receives the tail exception.
This is accepted positional PNG output, independent of terminal recognition.

The scanner does not inspect image provenance or prove that the named first
page is a cover. PNG classification is not a quality verdict: source-native
PNG remains correct when JPEG provenance is unavailable or the source is PNG.
The adapter's capture/proof/fallback behavior is unchanged, and a recrawl is
not guaranteed to produce JPEG. Review the dry-run before an explicit
`--apply`: the existing workflow backs up selected archives, updates Artifact
locators, and returns Items to pending while retaining source grants and run
history. Existing owned/quota/access policy still governs subsequent Batch
eligibility; preparation does not grant access.

The CLI shares `maintenance/recrawl.py` and `maintenance/recrawl_apply.py`
with the GUI. Command examples and recovery are in
[`docs/BOOKWALKER_RECRAWL.md`](../docs/BOOKWALKER_RECRAWL.md).
The 2026-11-15 verification used 100 synthetic preparation-script
Unit cases plus the existing Batch recrawl/sidecar boundary case: 101 passed,
0 failed/skipped, with existing pytest-asyncio deprecation warnings and a pytest
cache write-permission warning. Tests use workspace-local
`--basetemp .tmp/pytest-recrawl-head-20261115`. This includes
the pre-existing site policies and apply workflow.
Ruff (`scripts/prepare_recrawl.py src tests`) and diff checks passed.
No real ZIP/Catalog scan or operational apply was performed for this policy
change. The policy is script-local, so browser Integration/Research/full pytest
were not rerun. Synthetic tests cover opening PNG recrawl/apply, the tail
boundary, short archives, numbering, allowed/fallback counts and force.
The opening-page regression matrix explicitly covers each saved-page number 1
through 10 outside the last five, including synthetic Catalog scan/apply that
backs up the archive and returns the Item to pending without `--force`. A reversed
ZIP with PNGs at all ten opening positions counts all ten as fallback.
No real Catalog apply, browser/live recrawl, Research/Probe or full repository
suite is required for this script-policy integration; capture code is unchanged.
The previously recorded 330-image source121 inventory had PNGs at saved pages
1, 326 and 329. Under the current rule, that recorded layout would be
`FALLBACK_INCLUDED`: page 1 is fallback, while pages 326 and 329 count as two
allowed tail PNGs. This is a classification of the recorded layout, not a new
inspection of its current archive.
This policy does not classify notices by image contents or exempt end matter
outside those positions automatically. No Catalog apply or ZIP rewrite was
performed.

## 1.1 Historical Stage 01 source-native baseline (2026-10-05)

The current production priority remains unchanged:

```text
verified original JPEG
    -> verified lossless reconstructed JPEG
    -> verified native lossless WebP derived from native PNG
    -> verified source-native PNG
    -> rendered-canvas PNG fallback
```

The existing original-JPEG matcher uses a bounded deterministic 64x64 browser
signature for production selection. The Phase 1/2 diagnostics additionally used
bounded full-resolution comparisons; those stronger diagnostic results must not be
retroactively attributed to the ordinary matcher.

The representative manga baseline (`de038ee678-e389-4ceb-a13e-4f7f0154d79e`)
was observed with actual position `1/159`, verified anchor `1/159`, captures
through `23/159`, and restoration to `1/159`. The cover was an original JPEG at
844x1200, 306739 bytes, with candidate/output SHA-256
`0f1c65cd495b5bcc0cb6f7c44437706ff850d011ab3fca53b1cf608f330254b3`; its
selected ImageBitmap source was also checked by a full-resolution diagnostic.
Seven ordinary body spreads (`9/159` through `21/159`) returned native-PNG
fallback records with dimension/mapping rejection and no proven upstream exact
response attribution.

The representative light-novel baseline
(`dea0961d33-6ef8-4673-a455-0ec0ecd5de47`) used a verified `1/314` anchor,
captured actual positions through `15/314`, and restored to `1/314`. The cover
(`1/314`, 1443x2048) was original-JPEG A with a full-resolution exact comparison.
Positions `8/314`, `10/314`, `11/314`, `13/314`, and `15/314` used the existing
direct reconstructed-JPEG path at 960x1280 with strict completed mappings,
unique raw-JPEG/ImageBitmap matches, MCU alignment, and coefficient/DCT proof;
the adapter's coefficient gate includes quantization-table equality. Positions
`2/314` through `7/314` were leading illustrations/front matter and remained
PNG fallback D observations; no network-PNG claim was made.

The focused source diagnostic advanced and restored as `1/314 -> 2/314 ->
3/314 -> 1/314`. For `2/314`, bitmap 5 matched a JPEG at 1448x2048 by full
pixels, but the selected native draw was 1443x2048 while the retained source
canvas was 2048x1453, so visible-output attribution remains unusable and D.
For `3/314`, bitmap 8 at 2048x1456 had one exact JPEG candidate; crop/padding/
coded mapping and source-native output proof remain incomplete, so this remains
D and is only evidence for possible future B research. No confirmed B or C
case was observed. The PNG artifact is a correct fail-closed fallback candidate,
not proof of a network PNG.

Invalid earlier constructor-event/zero-or-None candidate probes are excluded
from source-format evidence. Mapping IDs and renderer operation identities are
window-local diagnostic facts; no global association is inferred from timing,
dimensions, path, order, or visual similarity. No second manga was used.

At the Stage 01 checkpoint, targeted capture unit tests (153 passed) and
BookWalker browser-backed integration tests (45 passed) passed. Ruff
(`.venv\\Scripts\\ruff.exe check src tests`) passed. No new fixture, production
implementation, or live-site rerun is included in this publishing synchronization.
Those test counts are the Stage 01 checkpoint, not fresh Stage 02 verification.
The earlier Stage 02 workflow did run an entry Critic gate; visible-output
attribution remained challenged. The workflow has since been simplified:
ordinary research is Lead + Worker only, Reviewer is change-driven, and Critic
is risk-driven. No production implementation has been approved from these
observations.

## 1.2 Stage 02 research status (2026-10-08, complete)

Stage 02 has completed its bounded live acceptance. The prior baseline
Reviewer passed the earlier implementation; the current cropped one-hop
production extension has now passed its final Reviewer recheck. The current
source-native priority is original JPEG,
verified lossless reconstructed JPEG, source/native PNG, then rendered fallback.
A small dimension difference alone is not a reason to require PNG.

| Case | Classification / current behavior |
| --- | --- |
| Manga `9/159`, `11/159` | B; each spread yields two 844x1200 JPEGs from 848x1200 coded JPEG sources |
| LN `3/314`, `4/314` | B; 2048x1456 coded source becomes 2048x1453 JPEG |
| LN `2/314` | B; automatic reconstructed JPEG capture passed the selected A/B/final ROI proof with zero differing pixels |
| LN text `8/314`, `10/314` | A; existing reconstructed JPEG path at 960x1280 remains correct |
| Current manga cover | D; adapter returns no native artifact; actual Core rendered-canvas PNG fallback at 1386x983 |
| Current LN cover | D; native PNG fallback at 722x1024 |

The historical cover A/original-JPEG observations in section 1.1 remain
historical controls; neither is claimed as a fresh original-JPEG success in
this run. Current fallback is not proof of a PNG source, so no C is established.
The original matcher and original-JPEG priority were not changed. Its existing
regression tests pass; current manga cover had zero match attempts/candidates.
Those unattempted matcher counters are not a raw-response inventory or proof
that no JPEG source exists; current cover provenance simply remains unproved.
A debug default `native_png` with zero returned captures is not PNG success:
the manga cover control actually invoked the existing Core canvas capture.

The unique exact upstream JPEG is the recovery input, but its tiles are
scrambled. Recorded source/destination rectangles, safe draw state and a full
coded MCU bijection establish reconstruction. Manga has 1,026 tiles per part;
LN3/4 have 2,944 tiles. The visible frame omits reconstructed manga columns
844–847 or LN rows 1453–1455. Their corresponding raw-source fragments are
scattered, so simply cropping or saving the raw JPEG is not the recovered page.
Reordering quantized DCT coefficients and setting visible frame dimensions
preserves all Y/Cb/Cr coefficients, quantization tables and table-selector IDs.
Every new cropped part also matches its selected draw-time native snapshot
with zero differing pixels, even while the older optional final-pixel flag is
off. No rotation is inferred from dimensions; no content/page-number rule is used.

The supported extension is direct-only for the cropped mapping itself:
explicit coded S and visible V, right/bottom crop smaller than eight pixels,
integer 8px-aligned geometry, complete coded source/destination coverage
including invisible edge blocks, and supported SOF0 three-component 4:4:4 JPEG
layout. A proven cropped mapping may feed exactly one origin-zero full-frame
canvas scale only when native width/height setter reset boundaries, generation,
clear target, tile draw target, and selected renderer identity are all retained.
The runtime replays and compares the immutable A snapshot, B snapshot, and
selected final ROI. Unsafe/ambiguous/missing proof, unknown mutation,
gaps/duplicates, work-bound excess, or any comparison failure falls back for
the whole spread. Existing equal-size/legacy one-hop behavior and the kill
switch remain unchanged; arbitrary third hops, rotation, or left/top crops are
unsupported.

The subsequent user-requested LN2 follow-up joins one exact 1448x2048 coded
JPEG, a complete 2,944-tile MCU mapping and immutable draw-time snapshots.
It recovers a 1443x2048 JPEG by coefficient reordering and right-edge clipping;
all coefficients/quantizers/selectors and decoded pixels match. Replaying the
recorded 722x1024 scale and final fractional source rectangle also gives zero
pixel differences in the displayed page destination region. This establishes
runtime B, including the retained mapping selection and automatic JPEG path.
See section 20.25.
The earlier visible-dimension candidate filter, default-zero unattempted
analysis fields and uncontrolled exploratory replays are excluded from negative
source evidence. No attribution heuristic or color tolerance was introduced.

Two manga body spreads, two changed LN openings, LN2 runtime acceptance,
two ordinary-text controls and actual cover fallbacks were sufficient for the
bounded direct production contract. The later focused LN2 verification is now
also complete; the recovered chain remains bounded to the observed supported
shape and has not been generalized to arbitrary multi-hop provenance.
LN5–7 were only traversed, not newly captured. Manga2 was unused because no specific cross-title
hypothesis required confirmation. Every independent probe checked actual
counters, explicitly restored its anchor and verified page 1 before closing
its dedicated Page. Shared Crawler Chrome and existing user tabs were preserved.
No credential submission occurred after the user's final manual login.

Validation is 195 targeted unit tests and 52 browser-backed Integration tests,
including real Canvas nonuniform/nonidentity 40x40-to-37x36 right/bottom crop.
Ruff and diff checks pass. Critic accepted the material partial-MCU contract;
the final Reviewer recheck passed with no remaining BLOCKING findings.
Stage 02 remains bounded by the D cases above; no additional broad research is
required.
No full pytest or full-book/END live run is required for this site-local change.

The existing branch contains fetched current `origin/main`
`96fd5fff84567a4e2c644978d2b4c297174fa2ca`; the continuation merge was already
up to date. This is not provenance evidence. `debug.log` remains untouched,
`.codex/config.toml` retains `max_concurrent_threads_per_session = 2`, and
unreviewed OBJECT-A/B/C diagnostics are not production/source-format authority.
The [Stage 02 checkpoint](../runbooks/bookwalker-source-native/02-provenance-resolution/CHECKPOINT.md)
records exact accepted positions, output/metadata hashes, excluded diagnostic
failures and the historical access issues. Artwork is not committed as fixtures.

## 1.3 まる読み10分のlossless JPEG再構成（2026-10-10）

`original_capture.is_reconstruction_jpeg_candidate()`は購入済みhostと
`viewer-epubs-ptrial.bookwalker.jp`の2hostだけを再構成候補として許可する。
`capture_page()`の起動条件と`_evaluate_lossless_reconstruction()`内部の候補filterは
同じpredicateを使用する。他のtrial/free hostは既存のoriginal-JPEG matchingと
PNG fallbackを維持し、未確認の再構成経路へ一般化しない。

元JPEGが一意にmatchすれば再構成を呼ばず、そのbytesを返す。matchしない場合に限り、
上記hostの候補へ既存のmapping identity、raw JPEG/ImageBitmap全画素一致、完全なMCU対応、
DCT係数・量子化table・component selector同一性の検証を適用する。
partial-MCU cropの必須画素比較、見開きall-or-none、bounded trace/cacheは従来どおり。
source PNGをJPEGへencodeする処理は追加していない。
`BOOKWALKER_LOSSLESS_JPEG_OUTPUT`（default on、`0`でJPEG出力停止）と
`BOOKWALKER_FINAL_PIXEL_VERIFY`（default off）の意味も維持する。
候補hostがない場合は`lossless_shadow.attempted=false`に加え、
`reason="no JPEG candidates from supported reconstruction hosts"`を残す。

発端の04:55開始Batchはitem/source 117、作品ID
`0f84d33a-1e6f-4f1b-a1ec-2d906e05c0e5`で、保存80枚中original JPEGが1枚、
native PNGが79枚だった。79枚とも再構成未実行・JPEG出力設定有効で、画像配信はptrial
hostのHTTP 200 JPEGだった。以前の購入済みhost限定filterが再構成を除外していた。
Ctrl+Cによる`interrupted`は終了理由であり、先行するPNG fallbackの原因ではない。

同作品のshared Crawler Chrome/CDPによるbounded確認を実施した。
診断窓は実位置`82/537 -> Home -> 1/537 -> 6/537 -> 1/537`。
2、3、6のcoded 1448x2048 -> visible 1443x2048と、4、5の
2048x1096 -> 2048x1090は既存のdirect cropped mappingで復元でき、
raw JPEG一意一致、係数/table/selector同一性、必須native比較の画素差0を確認した。

続く修正済みproduction code（候補predicateのmonkeypatchなし、optional final verify off）
では`1/537 -> 13/537 -> 1/537`で12 JPEG artifactsを取得した。
挿絵5枚に加えて本文8、10、12の各見開きと13の単ページは960x1280で再構成できた。
すべてraw JPEG一意一致、mapping/DCT証明に合格。等寸本文のoptional最終画素比較は
実行しておらず、`native_pixel_exact=null`のままである。
最初のcoverはadapterからnative artifactが返らず、debug defaultの`native_png`だけを
PNG保存成功とは扱わない。coverの実際の保存経路は次の通常Runnerで別途確認した。
production probeは`output/bookwalker-maruyomi-20261010-production/proof.json`
（SHA-256 `23637b7fcf9426fdc0b75503c0dbb08645576255a12c934172f2e7eeb25a1bd1`）。

通常CLI/Runnerでもstrict quota・同作品・専用output・`--max-pages 14`を使用した。
manifestには表紙original JPEG 1枚とreconstructed JPEG 12枚の計13枚を保存し、
次の2-part spreadを加えると上限を超えるため`MaxPagesExceededError`で有界終了した。
全artifactのSHA-256と寸法がmanifestに一致した。検証後に実位置`15/537`を確認し、
明示的に`1/537`へ戻した。通常Catalog、Watchlist、既存Batch outputへwriteしていない。
manifestは`output/bookwalker-maruyomi-20261010-runner/manifest.json`
（SHA-256 `cb0f436ce781e5c2c8030bf6633743482715cbe1d49d621150102d682beaece6`）、
検証metadataは`output/bookwalker-maruyomi-20261010-runner-proof.json`。
画像はignored local outputsにのみ置き、fixtureへ保存していない。

検証はcapture関連6fileのUnit 225 passed、BookWalker capture/adapterの
browser-backed Integration 53 passed、skip 0、`ruff check src tests`とdiff checkがPASS。
既存testを両hostへparameterizeし、original優先、出力switch、見開きall-or-none、
候補曖昧性、signature mismatch、crop画素gate失敗時のPNG維持を確認した。
人工画像のブラウザtestは40x40 -> 37x36の非一様tile並べ替えから、
実draw trace・candidate選択・`capture_page()`によるJPEG出力まで両hostで確認する。
site-localの候補選択変更なのでfull suite、独立Research/PoC test群、full-book/END、
購入済み作品の追加live runは実行していない。上記作品の序盤以外は新規live確認しておらず、
証拠不足や未対応mappingは従来のPNG fallbackを維持する。

## 2. Entry flow

入力は直接viewer URLだけでなく、BookWalker商品URLも受け付ける。

```text
https://bookwalker.jp/de<content-id>/
```

`initialize()` 時、viewer shellがまだ存在せず商品ページだと判断した場合、商品metadataを取得してreader入口を探す。

候補signal:

- `試し読み`
- `読む`
- `10分まる読み`
- viewer URL
- `data-action-label`
- 商品content IDと一致する `data-uuid`

DOM順だけには依存せず、reader URL / content ID / action / visible textをスコアリングする。

reader linkが `target=_blank` の場合は、同じCrawler tabで遷移させるためtarget属性を外してclickする。

### 2.1 Reader control classification

商品ページから取得する `text` / `action` / `href` / `uuid` のmetadataは、
`site_adapters/bookwalker/reader_controls.py` のpure classifierでも扱える。
現在の分類は `maruyomi`、`trial`、`owned`、`subscription`、
`generic_reader`、`unknown` である。`read_maruyomi` またはvisible textの
「10分」+「まる読み」をmaruyomiとし、`subscription_reading` 単独はsubscription
として扱う。viewer URLだけの場合はgeneric readerであり、ownedとは断定しない。

既存manual `auto` flowのselector、wait、navigation、trial fallback、scoreは変更していない。
adapterのcandidate判定だけが同値のpure helperへ委譲され、reader control metadataの分類を
Discovery / strict entryから再利用している。

strict entryはDiscoveryと同じ商品自身のmain action scope
(`#js-read-check-book-cover-main-button`、`#js-read-check`、`#js-subscription-check`)に限定し、
各scope内の`a` / `button` / `[role="button"]` / `[data-action-label]`だけを候補にする。
`text` / `action` / `href` / `uuid` metadataを`classify_reader_control()`へ渡し、
`data-uuid`がある場合は現在product UUIDと一致するcontrolだけを残す。selector重複で同じDOM
elementが複数回見える場合はDOM identityで1件にまとめるが、別elementはmergeしない。
strict direct / quotaではproduct URLがproduct pageの形でも、既存`content_id_from_url()`で
exact content UUIDを取得できない場合はcandidate探索前にfailする。これによりproduct identityが
不明なままcontrol UUID欠落だけを根拠にclickすることを防ぐ。control側`data-uuid`が無い場合は、
product UUIDが確定していてkind等の他のstrict条件を満たす限り許容する。UUID比較はcase-insensitive
で行う。

```text
auto   = legacy score / fallback / deferred trial
direct = ReaderControlKind.OWNED exact only
quota  = ReaderControlKind.MARUYOMI exact only
```

strictではtrial、subscription、generic viewer、wrong-kindへのfallbackはない。期待kindが
0件、または候補が安定しない場合はbounded wait後にfailする。候補が1件でも同じ候補を2回連続で
観測して一意性を確認するまでclickせず、候補が複数の間も最初の観測だけで即failしない。strict
errorにはstrategy、expected kind、observed kindsを含める。product page以外のalready-viewer
strict runも、entry条件を検証できないためfailする。
click後はURL changeだけでentry完了とせず、strict entryのdestinationをAdapter内でbounded pollingする。
viewer URLまたはviewer shellを確認できた場合は即座にviewerとして進み、visibleなemail/password
fieldのlogin formを確認できた場合はloginとして扱う。待機総量は既存の
`navigation_wait_timeout_ms`（default 5000ms）、poll intervalは`strict_entry_destination_poll_interval_ms`
（default 100ms）である。期限までにviewer/login formのどちらも明確にならない場合は、render-ready待ちへ
流さずstrict entry errorで停止する。viewer URLへの直接遷移に固定sleepは追加しない。
delayed controlは既存`read_link_wait_timeout_ms`（default 5000ms）のbounded waitで待つ。
quotaではtrial onlyやsubscription onlyの場合もtrialへfallbackせずfailする。

Batchのstrict `quota` entryでは、まる読みcontrolのclick後にvisibleなemail/password fieldを
login formの強いsignalとして確認する。login formへ遷移した場合だけ、Batch用にAdapterへ渡した
optional credentialで既存のBookWalker form submit処理を1回実行する。login成功後は商品ページへ
戻らず、同じ遷移先のviewer URLまたはviewer shellを確認して、そのまま既存のrender-ready待ちへ進む。
viewer以外のredirect、login formの残存、validation error、CAPTCHA、MFA等は推測操作や再loginを
行わずfail-safeで停止する。auto-loginは1 crawl runにつき最大1回であり、まる読みcontrolの再click
は行わない。通常のsessionで最初からviewerへ入れた場合はauto-login処理を呼ばない。

Batch開始時にBookWalker credentialは必須ではない。sessionが有効ならcredentialなしで従来どおり
viewerへ入れる。session切れでlogin formが出た時にcredentialが不足している場合だけ、
`BookWalker auto-login is required but BOOKWALKER_EMAIL / BOOKWALKER_PASSWORD are not configured`
として停止する。credentialは`RunConfig`、`CrawlerRunner`、Catalog、BatchCandidate、DBへ渡さず、
Batch CLIがBookWalker Adapterのoptional site-local設定として生成時に注入する。

auto-loginを含むBookWalker initializeには、通常のCore defaultを変更せずAdapter側のbounded
45秒timeoutを使う。通常のログイン済みrunへ固定sleepは追加していない。

Phase 4のunit testsではstrict quota/direct成功、wrong strategy、trial/subscription/generic only、
multiple candidate、scope overlapの同一DOM dedupe、delayed maruyomi、UUID mismatch、target blank、
already-viewerをsynthetic product pageで確認している。Browser-backed integrationではstrict entry後の
delayed login form mount、viewer即時判定、unknown destinationのentry fail-safeも確認している。
quotaを消費するlive clickは未実施である。

## 3. Viewer / capture target

BookWalker本文は主にCanvas renderer。

優先する現在画面:

```text
#renderer .currentScreen canvas:not(.dummy)
```

fallbackとして `#renderer canvas:not(.dummy)` も見る。

rendered-canvas fallbackではCore `capture.py` がraw PNG bufferを取得する。browser UIや周辺DOMを避ける。

## 4. drawImage geometry trace

`prepare_page()` でnavigation前に `CanvasRenderingContext2D.prototype.drawImage` をhookし、対象Canvasへのdraw callからdestination rectangleを記録する。

現在画面のpage rectangleが得られれば、その範囲を一時Canvasへコピーしてcapture targetとして返す。

対応する主ケース:

- 中央単ページ
- 表紙 / 挿絵
- 横長単ページ
- true spread
- viewer周辺余白を除いた本文

## 5. Spread fallback

drawImage geometryが取得できない場合のみbounded fallbackを使う。

Canvasが十分に横長 (`spread_ratio = 1.25`) なら中央で左右に分ける。

BookWalkerは右開きとして、capture targetを**右ページ → 左ページ**の順で返す。

manifestには複数target時に `part` / `parts` を記録する。

最初の番号付きページが見開きの場合は表紙見開きとして扱い、通常の本文
見開きのように `page-0001` / `page-0002` へ分割せず、draw geometryの
外接範囲を1つのcapture targetとしてrendered PNG fallbackで保存する。複数のdraw rectangleが
ある場合も外側のviewer余白だけを除いた1枚に結合する。draw geometry自体が
取れない場合は、表紙のrendered pixelから非白色領域を検出して切り出す。
geometryとpixel boundsのどちらも取れない場合だけ、表紙artworkを推測で
切らないためviewer canvas全体へfallbackする。2ページ目以降の見開きは
従来どおり右ページ→左ページの個別artifactとする。

### 表紙の現在フレームによるgeometry選択（2026-11-02）

既定のnative captureでは、`_page_draw_rectangles()` は冒頭ページだけ
描画履歴を現在のcanvas寸法・trace epoch・reset epochで絞る。さらに、
現在のrenderer active segmentが保持する実行済みfull-clear witness、または
observer付きcanvas dimension resetを境界として、operation indexが境界より
新しい矩形だけを採用する。full-clearは既存の実行前後のidentity transform、
既知の非clip状態、context lossなし、observer flush、引数・canvas寸法・
epoch・target identity等の検証に成功したwitnessだけを使う。未検証の
clear呼び出しや、単なる待機時間は境界の根拠にしない。古い描画履歴自体は
保持し、source-native/JPEG/direct-one-hopのprovenanceやgeometry ledgerを
消去・書き換えない。本文ページの矩形選択は従来どおり。

**現在の既知の制約:** この境界は最後に確認できたclear/resetであり、
同じepoch内の全描画が現在の表紙とは限らない。clear/resetを挟まない再描画
では古い本文矩形も境界より後に残り、`current cover frame` と記録されても
unionが広がる場合がある。下記の013再発で実際に観測済みであり、この経路を
解消済みとは扱わない。待機だけでは記録済みの古い矩形は消えない。

境界を観測していなくても、全recordが現在の寸法・epochに属し、矩形が
同一の1種類だけなら既存の単一矩形経路を維持する。異なる複数矩形があり
境界不明、または境界後のcurrent drawが見つからない場合は50ms後に1回だけ
同じcanvasを再確認する。再確認中のcounter変更、または未解決状態は
`UnknownPageStateError`。native captureのoptional fallback境界でも停止を
維持し、古いunionや非白色pixel cropへ暗黙fallbackしない。実際にgeometry
recordがない場合の既存pixel-bound fallbackと、明示的canvas modeの従来の
geometry fallbackは変更していない。同じ現在フレームに2つの表紙領域が
あれば、両方を保持して1つのunion targetにする。非白色画素でgeometryを
縮めないため、表紙自体の白い縁も保持する。

`bookwalker_capture.cover_geometry` は選択可否・理由・counter・境界の種別/
operation/epoch・元/採用record数・最大4つの採用矩形を記録する。既存の
capture diagnostic JSONLとfailed-run metadataにも残る。CLI・設定・出力形式の
優先順位・Home操作回数・アクセス/pacingは変更していない。

修正前は同じcanvas IDの履歴をまとめて採用し、重複・完全包含だけを
除去していたため、古い本文矩形と表紙矩形が部分的に重なると両方が残った。
Home後の画素安定確認だけでは、その古いgeometry履歴は除去されなかった。
以下の保存成果物が今回の修正の根拠である。

手元の `output/Books/ライトノベル/ようこそ実力至上主義の教室へ/` の
`020-...-第05巻-...zip`（source1873、349枚）と
`021-...-第06巻-...zip`（source1872、350枚）を調査した。双方の
`page-0001.png` は1086x983で、非白色bboxは `[0,0,695,983)`、右端391列は
完全な白色だった。絵の領域は同じ比率の縦長表紙であり、今回確認した問題は
右余白の混入。元画像との完全比較は行っておらず、全画素の欠落有無は未証明。
対応する診断run `947c74564faa42f581160787b0f01ada`（第05巻）と
`509ae77ea47d4012806db1131e6ea7a5`（第06巻）の最初の行は、それぞれ
`1/349`・`1/350`、`box_count=2`、`cover_spread_requires_union` を記録する。
この診断行はnative captureが表紙union fallbackへ渡す直前の記録であり、
`returned_path=native_png` をsource-native成功の証拠にはしない。両方とも
JPEG照合前にこの分岐へ進んでいる。

対応するmetrics run `1952fa9435a24099bb1a25f9da385955`（第05巻）と
`bb44b7a2ca234ae7a6cc80aac169c5e0`（第06巻）の最初の読書位置通知は、
それぞれ `readStartPage=44,pageNums=[44,45,1,2]` と
`readStartPage=76,pageNums=[76,77,1,2]`。途中位置から冒頭へ戻ったことと
2矩形union判定が、履歴混入の機序を強く支持する。ただし実runの最初の
2矩形の座標・描画操作自体は保存されておらず、その正確な帰属は未証明。

外部接続のない人工Chromiumページで、本文の描画、clear、表紙の描画を
同じcanvas上で行いproductionの `get_capture_targets()` を実行した。
旧矩形 `[952,0,739,983]` と新表紙 `[605,0,695,983]` の部分重なりが残り、
1086x983・非白色695x983・右余白391列が再現した（2ケース成功）。これは
実runの座標を復元したものではなく、同じ機序と出力寸法の人工再現である。
隔離結果は `.tmp/bw-youjitsu-cover-audit-20261102/synthetic-history-replay.json`。
既存ZIPは変更していない。実サイトへのアクセスも行っていない。
修正後は既存cover geometry testをparameterizeし、clear/reset後の旧本文領域
除外、695x983の新表紙、同一frameの2領域union、白縁保持、境界不明、clip/
transform付きclearの不採用、current draw/epoch欠落、遅延再描画、再確認中の
counter変更を確認する。native PNG選択が1領域になり、UNKNOWNがCoreの
fallbackへ流れないことも検証する。targeted cover browser testsは14 passed、
0 skipped。関連するadapter/native/originalのUnit・browser Integrationは
364 passed、0 skipped。最終の診断項目とnative停止境界の追加後もtargeted
14件を再確認し、Ruff `src tests` と `git diff --check` は成功した。
BookWalker内の修正でshared/Coreには変更がないためfull suiteおよび独立の
Research/Probe suiteは未実行。実サイトで今回の2冊を再取得した検証は未実施で、
人工browserの成功を実サイトでの修復成功とは扱わない。直近の初期batch retry
最終ROI検証修正とは別のcover geometry経路の修正である。

### 013・019の表紙再調査と現在の未解決条件（2026-11-02）

metrics `20261102T184435721270+0900-bookwalker-normal-6b3152cafd28454ab8e775abf2921721.jsonl`
の013（第11巻、Item/Source1880、CrawlRun19162）は19:47開始、19:56に
completedとなった。表紙は1086x983で非白色bbox `[0,0,695,983)`、右391列が
白色。最初の読書位置通知は `readStartPage=347,pageNums=[347,348,1,2]`。
capture diagnostic run `593e8933a5fc4e90b4669269db95c129` の冒頭 `1/355`
では、`cover_geometry` がreset境界operation4/trace1/reset2の後の4描画を
すべて採用していた。矩形は本文の `[952,0,739,983]` 1件と表紙の
`[605,0,695,983]` 3件で、2種類の矩形をunion fallbackへ渡した。この外接範囲
が1086x983になり、391列の余白を説明する。前回修正のepoch/boundary条件
だけでは、実際の画面置換後に残った古い描画を除外できないことが確定した。

019（実画像は2年生編4.5、保存名のorder labelは第05巻、Item/Source1874、
CrawlRun19150）のZIPは17:55作成の旧成果物。同じ1086x983・右391列の
余白があるが、今回のmetricsでは `completed` のためskippedで、再取得されて
いない。capture diagnostic run `a76f19146c024858a238a1ffb16c5ad5` も
cover union分岐を記録するが、`cover_geometry` はまだない。013の再発と
019の旧成果物残存は区別する。両ZIPは現在の形式検査では `PREFERRED_ONLY`
なので、個別の再取得準備には明示IDと`--force`が必要。

隔離した人工Chromiumで、同じcanvas上の旧本文→白背景置換→表紙3描画を
比較した。実行済み `clearRect` を挟む場合は695x983になり、白背景の
`fillRect` だけでは境界が初期resetのまま残り、実ログと同じ4矩形・1086x983を
再現した。結果は `.tmp/bw-cover-recurrence-20261102/frame-boundary-comparison.json`。
実runはrenderer操作ledgerやstyle/stateを保存していないため、実際の置換命令が
`fillRect`だったかは未確定。寸法や矩形一致だけでその命令を断定しない。
次の実装では同一epoch内の画面置換を証明できる条件が必要であり、単なる待機延長、
最新矩形1件の採用、非白色trim、PNG/JPEG変換では解決済み扱いにしない。
この再調査では取得判定を変更せず、個別recrawl準備スクリプトと、次回再発用の
下記renderer実行診断を実装した。保存ZIP/Catalogへのapplyや実サイトアクセスは
行わず、ログ/成果物確認と人工browser比較・synthetic testsで検証した。

### 表紙rendererの実行命令ログ（2026-11-02）

既定native modeの最初のcapture向けに、実際にDOMの`#renderer`配下へ接続
されたcanvasの命令を独立したdiagnostic ledgerへ記録する。offscreen sourceや
内部検証canvasは記録対象にしない。canvasは最大4個、各canvasの直近64命令を
保持し、event/canvasのeviction件数、recording failure件数、`truncated`を示す。
途中で履歴が欠けた場合は、記録がないことを「その命令がなかった」証拠にしない。

`bookwalker_capture.cover_geometry.renderer_operations.events` に、連番、
operation index/trace epoch/reset epoch、canvas ID・寸法、前後counter/content
version、命令/メソッド名、引数・矩形・source/destination・source ID/寸法を残す。
描画状態は前後transform、context safety/clip既知状態、context loss、alpha、
composite、filter、shadow、正規化された単色fill styleまたはgradient/patternの
種類を保持する。矩形の引数がprimitive finite numberだったかも記録する。
文字列の本文・画像内容・source URL・Cookie等は保存しない。counterは数字と
slashの形式のみ最大64文字、色は許容形式のみ最大96文字として既存sanitizerも通す。

`drawImage`、`clearRect`、`fillRect`、`putImageData`、transform/reset、
text/path/clip/save/restoreをattempt時に記録し、nativeメソッドが正常に戻った
場合だけ `native_returned=true` と実行後version/stateを記録する。戻りを観測
していない命令は実行成功の証拠にしない。canvas width/height resetも実行済みの
前後寸法・versionとして記録する。原処理が投げる例外や原キャプチャ結果を
diagnosticが変更しない。ログの値をnative association/JPEG proof/geometry選択の
authorityには一切使わない。

geometry選択時の記録を取り、native attempt終了時に同じcanvas IDの最新ledgerへ
更新する。source-native成功時の既存trace cleanup、またはCoreのrendered fallback
保存後のtarget cleanupで収集を止める。trace reset後もこのdiagnosticは保持され、
後続本文ページの命令を収集し続けない。rendered fallback後は
`collection_phase=rendered_fallback_complete` の最終capture行も追記するので、
最初のnative拒否行だけを見ず、同じdiagnostic runの最新の表紙行も確認する。

出力は既存の `output/diagnostics/bookwalker/run-<UUID>.jsonl`（overrideは既存の
`BOOKWALKER_DIAGNOSTICS_DIR`）と、失敗時metadataのadapter debug。JSONLには
authorized `book_identity` も残す。他のJPEG debugで行が128KiB上限を超える場合、
cover evidenceだけを `kind=cover_renderer_operations` 行として保存する。
既存の1行128KiB・1run256行/4MiB上限は維持する。ログ読み出し・生成・保存失敗は
best effortで、元の成功/UNKNOWNや例外を置換しない。新しいCLI/設定は不要。

ローカルbrowser testsは白fillRectとclearRectの区別、白色/矩形/epoch/counter/
実行後version、transform/alpha/composite/filter、native例外の未成功扱い、
event/canvas上限、記録/読み出し失敗の非干渉、収集停止、rendered fallback後の
JSONL実保存を検証する。大きい行からcover-only evidenceを保存し、秘密値を
redactするUnit caseも既存testへ追加した。recrawl 68件を含むaffected groupは
439 passed、0 skipped。追加state/failure caseを含む最終diagnostic/cover groupは
30 passed、0 skipped。Ruffとdiff checkは成功。BookWalker-local診断と独立の
maintenance script変更のためfull suite/独立Research suiteは未実行で、実サイトで
再発してこのログを採れた検証もまだない。013の根本原因の操作帰属や恒久対策は
未確定のままとし、次回の実行命令列から判定する。

## 6. Browser Session / CDP

### 採用済みの目標仕様

BookWalker専用Chromeを標準とせず、共通Crawler Chrome/profileを使う。

```text
.chrome-crawler/
    └─ BookWalker sessionもChrome自身が保持
```

接続はCDP、通常操作はPlaywright。

BookWalker Adapterは:

- Chrome launch
- profile選択
- endpoint解決
- `connect_over_cdp()`

を行わない。

### Browser Session launcher

共通launcherが標準運用である:

```powershell
.\scripts\start_crawler_chrome.ps1
```

profileは `.chrome-crawler` で、Manga ONEとlogin sessionを共存できる。site-specific launcherは現行運用に含めない。

## 7. Navigation

次ページは右開きreaderの左側操作。

優先:

1. viewerへ `ArrowLeft` を送信
2. page identityが変わらない場合のみ `#viewport1` の左端clickへfallback

`go_next()` は操作前に `#pageSliderCounter` が最終 `N/N` か確認し、`_final_navigation_pending` を記録する。

## 8. Render ready

`_wait_for_render_ready()` は固定sleepだけに依存しない。

確認signal:

- `#loaderStatusDialog` がvisibleでない
- 有効なvisible canvas
- Canvas簡易signature
- non-white pixels
- signatureの連続安定

通常は従来の64×64縮小signatureを使う。縮小sampleのnon-whiteが0の場合だけ、
同じ同期観測内で元canvasを256行ずつ読み取り、non-white画素の位置とRGBAも
checksumへ含める。初期Home前後のatomic observationと通常のrender-ready待ちは
同一のBookWalker内helperを使用する。文字の少ないページの移動・色変化も安定判定に
反映し、本当に白一色のcanvasは引き続きreadyにしない。capture provenance、END、
navigation retry回数、CLI/config/output、Coreのtimeout guardは変更しない。

`render_stable_checks = 4`。

`page_change_timeout_ms = 14_000` 内に安定しなければ `PageChangeTimeoutError`。

### Source 1941 sparse-page timeout（2026-11-23）

11:19および11:25 JST開始のowned/direct Batchは両方とも297画像保存後に停止した。
保存HTMLのcounterは`298/303`、loaderは非表示、診断画像には本文末尾の文字があり、
metricsの403/429/5xx/challengeは0件。counterは進んでいるため、送り操作の失敗ではない。
2859×1479の保存screenshotをローカルChromium canvasへ描画すると、旧64×64判定は
`nonWhite=0`、元解像度判定は5957画素（初回）だった。縮小で文字を拾えず
`_wait_for_render_ready()`が待機を続け、最終的にCore guardの
`Adapter operation timed out: wait_for_change`になった。

修正後は同じ2枚の保存診断画像でnon-whiteを検出し、描画安定待ちが約0.8～1秒で
終了した。結果は`.tmp/bw1941-sparse-replay.json`。これは保存画像のローカル再生であり、
実サイトでの取得成功ではない。人工canvasの白紙・1画素の文字相当・同画素数の位置移動・
色変化で通常wait/初期atomic観測の一致とfail-closedを検証する。
実サイト再取得・全巻完走・ZIP完成は未確認。既存output/Catalogは変更していない。

検証はadapter/original/native capture、native source、purchased mapping、lossless JPEG、
terminal、capture resumeの関連Unitと2つのBookWalker browser Integrationで
600 passed、0 skipped（153.10秒）。追加の人工canvas 4ケースは単独実行でも通過した。
`ruff check src tests`と変更4ファイルの`git diff --check`は成功。
BookWalker内の待機signalだけの変更なのでfull suite/Researchは未実行、
Coreの現行契約に変更が無いため`note/00_core.md`は更新不要。
Live再実行は行わず、上記の保存実サイト証拠とローカル再生を検証範囲とする。

## 9. Page identity

主signalは `#pageSliderCounter`。

content IDはURL query `cid` または商品URL `/de<uuid>/` から取得する。

概念:

```text
page_id: page counter text。取れない場合content_id fallback
page_number: parsed current page
source_id: content_id
```

**Core uses a capture-part full key for duplicate detection.** A part is duplicate only when `(all ContentIdentity fields, part_count, part_index, capture bytes SHA-256)` matches. The all-`None` identity fallback remains. The BookWalker Adapter must prove page/frame identity.

## 10. Content context

BookWalkerのcontent IDを `content_id` / `work_id` として保持する。

`#pagetitle` があればtitleもcontextへ入れる。

開始時と現在のcontent IDが明確に変わればNEXT_CONTENT扱い可能。

## 11. State detection

### NEXT_CONTENT

- current content IDがinitial content IDから変化
- `#eobNext` がvisible
- Coreのstrong context change

### END

- `#endOfBook` がvisible
- 最終 `N/N` からnext操作済みでcounterがまだ最終
- renderer ready後、最終counter状態でgrace中に `#endOfBook` が出現

最終本文自体は先に保存済み。次操作後のBookWalker logo canvasを再captureしない。

実サイト確認では59/59後にlogoがCanvas内へ出て、同時に `#endOfBook` がvisibleになった。

### AD

```text
[data-ad]
.ad
#ad
#advertisement
```

の明示selectorのみ。

### LOADING

`#loaderStatusDialog` visible。

### CONTENT

terminal/ad/loadingでなくrenderer ready。

### UNKNOWN

どれにも安全に分類できない場合。

## Timeout layering

BookWalker keeps its adapter-local `page_change_timeout_ms = 14_000` deadline
for identity-based page-change detection and raises
`PageChangeTimeoutError` when the viewer does not advance. The Core runner
wrapper has a separate 2,000 ms grace period via
`RunConfig.adapter_timeout_grace_ms`, so the adapter's diagnostic exception is
normally delivered before the Core cancellation guard. The Core guard still
stops an adapter that hangs without returning. The adapter-local budget is used
for both `initialize()` and `wait_for_change()`, so BookWalker initialization
is not cancelled by the Core's shorter generic default. This change does not
alter the normal ArrowLeft/click-fallback navigation path.

## 12. wait_for_change / retry

- AD / END / NEXT_CONTENT → return
- CONTENTでidentity変化 → render ready後return
- CONTENTでidentity同一かつ最終counter → 最終ページ後の既知挙動としてreturn
- CONTENTでidentity同一 → bounded retry

冒頭cover等で最初のclickが消費されるケースに備え、最大6回追加retryする。2秒ごとにclickとArrowLeftを交互に実行する。

## 13. Duplicate / safety

共通仕様は `note/00_core.md`。

BookWalker capture follows Core's capture-part full key. Capture fingerprint alone does not make a different page or spread part a duplicate.

主guard:

- `max_pages = 1000` default
- `max_same_content = 3` default
- bounded page-change timeout
- bounded loading retry
- fingerprint duplicate guard
- content context change

## 14. Product metadata / naming

商品ページから可能なら:

- main title
- author
- series card title
- series count
- category

を取得する。

タイトルから除去するのは既知の明示ラベル `【電子特別版】`、`【期間限定】`、
`【期間限定無料】`、`【購入特典】`、`【特典】` に限定する。その他の `【...】` は
作品名として保持する。`【推しの子】` のように作品名全体が括弧に囲まれていても削除しない。

末尾数字はvolume候補。数字列の途中を作品名と巻番号に分割しない。数字だけの
`11` は巻番号不明のまま保持し、`【作品名】 11` は11巻として読む。

```text
作品名4【電子特別版】
→ 作品名 / 第04巻
```

series countが100以上なら3桁volumeを使う。

2026-12-27の巻対応修正では、旧処理が `【推しの子】 1` を巻番号不明、
`【推しの子】 11` を1巻、12巻を2巻と読むことをローカルで再現した。
上記のラベル制限と数字境界をDiscovery・終了処理・通常取得の共通title helperに適用する。
作品名を使わない人工データで1/2/10/11/12/16/101巻と、全巻対応の11/12巻混在を回帰検証する。
実サイトの公開シリーズ一覧は共有CDPの静的GET観測で通信確認に失敗し、今回の全商品読取・
reader/captureは未確認。保存済みの明示確定対応は従来どおり保持するため、誤った対応を
保存済みならGUIで商品を選び直して確定する。新規CLI・設定・保存形式はない。
関連Unit/QtとDiscovery Chromium Integrationの6ファイルは452 passed、skip 0。
Windowsの一時パス長で失敗した終了処理3件は短い `.tmp/bwv` で再実行し3 passed。
既知ラベル5種のparameterized testも5 passed。変更PythonのRuffとdiff checkはPASS。
全体Ruffは未変更のManga ParkのDTZ001 2件が残る。Full suite・Research/Probe・
reader/captureのLiveは未実行（BookWalkerのtitle/巻番号parserに限定した変更）。

命名詳細は `docs/BOOK_NAMING_RULES.md`。

## 15. Login

Login DOM操作はBookWalker固有だが、Browser Sessionは共通化する。

目標:

```text
shared Crawler Chrome/profile
→ CDP
→ Playwright Page
→ login_bookwalker()
```

credentials input例:

```env
BOOKWALKER_URL=https://bookwalker.jp/
BOOKWALKER_EMAIL=<email>
BOOKWALKER_PASSWORD=<password>
```

通常endpointは `CRAWLER_CDP_ENDPOINT` を使う。`BOOKWALKER_CDP_ENDPOINT` は例外overrideとして残せる。

loginは共通Browser Sessionが作成する専用new Pageで実行し、既存の別site tabは再利用しない。login後はPageを閉じるが、shared Chrome/profileは残す。

`login.py`はlogin formの安全な検出、現在表示中のformへのcredential入力・submit、従来の
standalone login CLI用のCTA入口へ分離している。Batch quotaのsession切れ経路はform操作部分だけを
再利用し、standalone login CLIの入口動作は維持する。

shared launcherは指定portの既存listenerを、Chrome process command lineのremote debugging portと
`--user-data-dir=.chrome-crawler` が一致する場合だけ再利用する。一致しない、または確認できない場合は
別profile Chromeを黙って再利用せずerrorで停止する。

CAPTCHA / MFA / validation errorを自動突破しない。

現行運用はshared launcher/profileのみである。site-specific endpoint/profileは例外overrideとして残し、sessionの最終authorityをsite別JSONへ移す方針ではない。

## 16. Crawl command

```powershell
.\.venv\Scripts\python.exe -m screenshot_crawler.cli crawl `
  --site bookwalker `
  --url "https://bookwalker.jp/de<content-id>/" `
  --output-dir output\crawl-bookwalker
```

endpoint優先順位:

1. `--cdp-endpoint`
2. `BOOKWALKER_CDP_ENDPOINT`
3. `CRAWLER_CDP_ENDPOINT`
4. default `http://127.0.0.1:9222`

`CRAWLER_CDP_ENDPOINT` fallbackは実装済み。

## 17. Output / packaging

正常 `END` / `NEXT_CONTENT` 後、Coreがmanifest記載artifactだけをZIP化する。
BookWalkerの現行出力はcapture proofに応じたJPEGまたはPNGである。

```text
output/Books/<genre>/<title>/<volume>-<author>.zip
```

上記のfilenameは正規化・サニタイズ後のtitleが50文字未満の場合の形式である。
50文字以上の場合はtitleをfilenameから省略し、`<volume>-<author>.zip`とする。
titleはどちらの場合もlibrary directoryに残り、completion status JSONは同じstemを使う。

completion statusは `output/crawl-status/<genre>/<title>/` 配下で、ZIPと同じstemを使う。
Work間で同じstemになる場合もstatus JSONは衝突しない。

中間crawl directoryは、内容がmanifest / progress / manifest記載artifactだけの場合に限り削除する。

## 18. 実サイト確認済み事項

- 商品ページからtrial readerへ遷移
- Canvasから本文領域取得
- centered single page
- spread
- 右→左のsplit order
- left-side navigation
- page counter / loading / canvas stabilityによるchange wait
- 59/59本文まで保存
- 最終本文後のBookWalker logoを非保存
- `#endOfBook` を含むEND遷移
- ZIP化
- CDP Chrome workflow
- BookWalker login form操作

2026-09-17にshared `.chrome-crawler/`でBookWalker login/crawlに成功し、Manga ONE sessionとの共存を確認した。
loginは既存tabを再利用せず専用new Pageで実行し、終了後はPageだけをcloseしてremote Chromeを維持した。
capture・navigation・page counter・END / NEXT_CONTENT・metadata behaviorに回帰はなかった。

### 18.1 Viewer resolution diagnostic (2026-09-19)

`origin/main` の HEAD `ef8930e9197b4cfd470df47c390b8033aaf08864` を基準に、指定された
trial viewer URLを同じ初期ページ（`2/33`）で、別profile・別CDP portのheaded Chromeから測定した。
Chromeは `152.0.7977.83`、screenはCSS `2560x1440` / available `2560x1392`、
`devicePixelRatio=1.5` だった。4K指定時はこの表示領域のためouter heightが2160まで広がらず、
実測値は次の通りだった。

| 条件 | outer / inner | Canvas CSS | Canvas backing = PNG | PNG bytes | SHA-256 |
| --- | --- | --- | --- | ---: | --- |
| FHD `--window-size=1920,1080` | `1920x1080` / `1906x986` | `1906x986` | `2859x1479` | 1,804,531 | `912fa93489c48e03323c16f3e71248ca0754225e9db07147b127267319260518` |
| 4K `--window-size=3840,2160` | `3840x1461` / `3826x1367` | `3826x1367` | `5739x2051` | 3,208,380 | `81b1458c08050bf3291983575917600ce156cfd96f15550774d048f91f49a308` |
| 4K monitor最大化 `--start-maximized` | `2560x1392` / `2560x1305` | `2560x1305` | `3840x1958` | 2,875,423 | `32036d79e493c4d46bcbf7ab1873433ef569b64a1ffee0c97b6acb5f863649b5` |

Canvas `toDataURL('image/png')` のPNG寸法は、3条件ともCanvas backing寸法と一致した。
FHDに対する4K指定の倍率はwidth `2.007345x`、height `1.386748x`、総pixel `2.783682x`。
最大化はそれぞれ `1.343127x`、`1.323867x`、`1.778122x` だった。

diagnostic-onlyの `drawImage` traceでは、3条件とも本文ページのsourceが
`ImageBitmap 960x1280`で一致した。destination rectangleだけがFHDの概ね
`1110x1479`から4K指定の概ね`1539x2051`へ拡大しており、4Kでsource画像自身が高解像度化した証拠は得られなかった。
したがって、この1ページの実測に基づく判定は「Canvas/PNG pixel数は増えるが、sourceは同じで単なるupscaleの可能性が高い」
であり、現行CrawlerのFHD設定を維持する。4K変更は保存PNGのpixel数・bytesを増やすが、実情報量向上の根拠がないため採用しない。
この測定ではproductionコードとshared `.chrome-crawler/`設定を変更していない。

### 18.2 別trial viewer URLの解像度確認 (2026-09-19)

別のtrial viewer URLでも同じFHD / 4K指定 / 4K最大化の比較を行った。対象は初期ページ
`1/11`で、前項のURLとは異なり、本文sourceは3条件すべてで`ImageBitmap 1303x2048`だった。

| 条件 | outer / inner | Canvas backing | drawImage destination | capture PNG | PNG bytes |
| --- | --- | --- | --- | ---: | ---: |
| FHD `--window-size=1920,1080` | `1920x1080` / `1906x986` | `2859x1479` | `941x1479` | `941x1479` | 2,091,499 |
| 4K `--window-size=3840,2160` | `3840x1461` / `3826x1367` | `5739x2051` | `1305x2051` | `1305x2051` | 3,667,037 |
| 4K monitor最大化 `--start-maximized` | `2560x1392` / `2560x1305` | `3840x1958` | `1246x1958` | `1246x1958` | 3,404,443 |

全条件で`devicePixelRatio=1.5`、sourceは同一だった。FHDはsourceに対して縮小、4K指定はほぼ1:1、
最大化は軽い縮小であり、viewerがwindowサイズに応じてCanvas上のdestinationを変えることを確認した。
このURLではsourceが`960x1280`ではないため、前項の`960x1280`基準をそのまま適用しない。
この追加確認でもshared `.chrome-crawler/`、launcher、RunConfig、Adapter、capture.pyは変更していない。

### 18.3 別trial viewer URLで3回左送り後の確認 (2026-09-19)

18.2と同じtrial viewerで、BookWalker Adapterの左端クリックとbounded change waitを3回実行してから測定した。
viewerのページカウンタは`1/11`から`7/11`へ進み、各左送りが見開き単位で進んだ。最終状態では左右2ページの
capture targetが得られ、sourceは全条件で`ImageBitmap 1303x2048`だった。

| 条件 | Canvas backing | destination | capture targets | PNG bytes（左右） |
| --- | --- | --- | --- | ---: |
| FHD `1920x1080` | `2859x1479` | `941x1479` | `941x1479` × 2 | 1,182,036 / 1,131,786 |
| 4K `3840x2160` | `5739x2051` | `1305x2051` | `1305x2051` × 2 | 2,177,191 / 2,088,126 |
| 4K monitor最大化 | `3840x1958` | `1246x1958` | `1246x1958` × 2 | 1,993,944 / 1,907,827 |

3条件とも`devicePixelRatio=1.5`で、sourceの解像度は変わらなかった。今回もproductionコードとshared
`.chrome-crawler/`設定は変更していない。

### 18.4 3つ目のtrial viewer URLで0 / 3 / 17回左送り後の確認 (2026-09-19)

別のtrial viewerで、FHD / 4K指定 / 4K最大化の各条件について、初期ページ、3回左送り後、
17回左送り後をfresh profileで測定した。ページカウンタはそれぞれ`1/53`、`4/53`、`29/53`となった。

| 左送り | FHD source → capture | 4K source → capture | 最大化 source → capture |
| ---: | --- | --- | --- |
| 0回 | `1443x2048` → `1043x1479` (2,766,512 bytes) | `1443x2048` → `1446x2051` (4,764,465 bytes) | `1443x2048` → `1380x1958` (4,428,270 bytes) |
| 3回 | `2048x1090` → `2779x1479` (4,272,052 bytes) | `2048x1090` → `3854x2051` (7,027,187 bytes) | `2048x1090` → `3679x1958` (6,551,351 bytes) |
| 17回 | `960x1280` → `1110x1479` × 2 (693,070 / 694,622 bytes) | `960x1280` → `1539x2051` × 2 (1,211,058 / 1,237,419 bytes) | `960x1280` → `1469x1958` × 2 (1,129,657 / 1,128,289 bytes) |

全条件で`devicePixelRatio=1.5`だった。17回左送り後のページだけはsourceが`960x1280`で、FHDでも拡大描画、
4K指定ではさらに大きく拡大描画されることを確認した。診断traceは各navigation前にリセットし、最終ページの
drawImage geometryだけを評価している。この確認でもproductionコードとshared `.chrome-crawler/`設定は変更していない。

今回の3サンプルの目視分類では、0回（1回目）は他社のライトノベルの表紙、3回左送り後（2回目）は漫画、
17回左送り後（3回目）はKADOKAWA系のライトノベルの表紙・挿絵・通常本文が混在するページだった。

### 18.5 source-native PNG feasibility diagnostic (2026-09-19)

最新`main`のHEAD `a118b5cd643a4b3bddc7e4abce0061b7ed406ef4`を基準に、既存のtrial viewer URLを
fresh profile・専用CDP portで再利用し、`drawImage()`のsourceを呼び出し時に一時Canvasへ即時copyした。
productionの`BookWalkerAdapter`、Core capture、CrawlerRunner、launcher、RunConfigは変更していない。

source-native PNGは、source全体を`source.width`×`source.height`のtemporary canvasへ描画したPNGと、
`source rectangle`だけを同じnative寸法で描画したPNGの両方を保存した。current PNGは既存の
`get_capture_targets()`経由で取得し、native cropをcurrent target寸法へ一時resizeした補助比較も行った。
補助比較の差分値は小さいほど視覚内容が近いことを示す。Pillowを使ったdiagnostic-onlyの比較であり、
productionでresizeする処理ではない。

| sample / viewer state | source / draw | source rectangle | destination | current PNG → native PNG | 補助比較 (mean / RMS) |
| --- | --- | --- | --- | --- | ---: |
| A: `3e1a3eff...&cty=0`, `2/33` | `ImageBitmap 960x1280`, 9引数 | full `0,0,960,1280` | 2 target: `1110x1479` | `1110x1479` → `960x1280` × 2; native `1,240,180 / 102,707` bytes | `1.0979 / 3.6257`; `0.3337 / 5.8903` |
| B: `afea11c1...&cty=0`, `1/53` | `ImageBitmap 1443x2048`, 9引数 | full `0,0,1443,2048` | `1043x1479` | `1043x1479` → `1443x2048`; native `4,624,465` bytes | `1.1041 / 2.6574` |
| C: 同URL、3回左送り後 `4/53` | `ImageBitmap 2048x1090`, 9引数 | full `0,0,2048,1090` | `2779x1479` | `2779x1479` → `2048x1090`; native `2,576,173` bytes | `0.7008 / 2.4888` |
| D: `0d110c3b...&cty=1`, 3回左送り後 `7/11` | `ImageBitmap 1303x2048` × 2, 9引数 | 各sourceともfull | 右 `941x1479` / 左 `941x1479` | 各`941x1479` → `1303x2048`; native `2,174,727 / 2,092,990` bytes | `3.1219 / 6.1734`; `2.8404 / 5.7048` |

全sampleで`devicePixelRatio=1.5`、Canvas transformはidentity (`a=1,b=0,c=0,d=1,e=0,f=0`)、
`globalCompositeOperation=source-over`、filterは`none`だった。source rectangleは全sampleでsource全体と一致し、
atlasの一部cropや複数sourceの合成は今回観測されなかった。current/nativeを目視比較した結果、表紙・本文・
漫画のページ内容、上下左右の余白、回転、反転に明らかな差はなく、spread Dも右ページ→左ページのreading orderを
維持して個別PNG化できた。

ImageBitmapのreferenceを長時間保持せず、`drawImage` interception中にnative copyを完了させる方式で、4種類とも
PNG生成に成功した。sourceを保存したreferenceの寿命問題は避けられる一方、diagnosticでは該当drawごとにPNG化する
ため、同じ方式をproductionへ入れる場合はcapture latencyとmemoryを別途測定する必要がある。各viewer navigationは
既存Adapterのrender-ready / page-counter change waitを通過し、今回の範囲ではnavigation failureは発生しなかった。

この調査範囲ではsource-native captureの feasibility は高い。ただし未観測の複数draw、transform、atlas、transition中の
一時sourceを安全に分類できることまでは証明していないため、実装は「source-native優先 + 失敗時は既存Canvas
cropへfallback」とする。上記のdiagnostic結果を基に、今回の実装でBookWalker Adapterへこのcapture pathを組み込んだ。

再現用scriptは`poc/bookwalker/diagnose_bookwalker_native_source.py`、生成したdiagnostic PNG/JSONは
`output/diagnostics/bookwalker-source-native/`配下に保存した。実サイトの画像はfixtureやcommitには含めない。

### 18.6 source-native production capture (2026-09-19)

BookWalkerの`capture_page()`は、初回navigation前と`go_next()`クリック前にnative traceをarmし、
`drawImage()` interception中にsource rectangleをtemporary canvasへ即時copyする。`ImageBitmap`等の
source referenceは保持しない。production native採用対象のsource typeは当面`ImageBitmap`だけに限定し、
HTMLImageElement、OffscreenCanvas、HTMLVideoElement、unknownはfallbackする。
購入ビューアーで使われるHTMLCanvasElementは、eager source cropが各draw callに保存されている
場合に限り、同じ安全条件でnative capture対象とする。
CONTENT capture時にvisible canvasのgeometry traceとnative traceを対応付け、
source rectangle cropのPNGがsource rectangle寸法と一致し、transformがidentity、compositeが
`source-over`、filterが`none`の場合だけnative resultを返す。

source trace欠落、PNG生成/検証失敗、寸法不一致、複数sourceによる同一rectangleの合成、atlas rectangleの
変化、transform / composite / filter、またはspread片側の失敗ではページ全体をnative採用せず、Coreの既存
Canvas crop経路へfallbackする。native成功時はnative traceとgeometry traceの両方をclearし、次ページへ
進む前に前ページgeometryを持ち越さない。native失敗時はnative traceだけをclearしてgeometry traceを
残し、fallbackの`get_capture_targets()`が使った後に`cleanup_capture_targets()`でgeometry traceをclearする。
spreadは右ページ→左ページ順を維持する。native hookの成否はCoreの
fingerprint、manifest sequence、`part` / `parts` metadata、page dimensions処理を変更しない。

Coreにはsite-specificな判定を追加せず、base `SiteAdapter.capture_page()`は`None`を返す。native hookが
`None`または`CaptureUnavailableError`を返した場合、Coreは`get_capture_targets()` / `capture_locator()`へ
戻る。direct hookのtemporary stateはhook自身がclearし、fallback時もtraceをdisable・clearする。

Unit testではdirect resultのLocator bypass、unavailable fallbackとcleanup、PNG寸法、transform /
composite / filter、複数source / atlas reject、spread right-to-leftを固定した。先行live diagnosticの
4 sampleではnative copy成功とnavigation failureなしを確認済みであり、実画像はfixture/commitへ保存しない。

### 18.7 Original source bytes feasibility diagnostic (2026-09-19)

GitHub `main` HEAD `727d051db3e847090f46c72f52d5a67a572d27f3`をauthorityとし、過去のlive確認で
使用したtrial viewerを再利用した。対象は`3e1a3eff...&cty=0`（`2/33`）、`0d110c3b...&cty=1`
（`1/11`）、`f5b3ae37...&cty=0`（`1/60`）である。queryの`Policy`、`Signature`、`Key-Pair-Id`、
`pfCd`、`cid`等の値はartifact metadataではredactし、本文画像はcommitしない。

診断script `poc/bookwalker/diagnose_bookwalker_original_source.py` は、Playwright response監視に加えて、
本文epub hostだけを限定したroute fetchでresponse bodyを即時取得した。CDP `Network` metadataも
併記し、URL、method、status、Content-Type、Content-Length、body bytes、magic bytes、拡張子、
resource typeを記録した。page init scriptでは`Blob`相当、`URL.createObjectURL`、`fetch`、XHR、
`Response.arrayBuffer` / `Response.blob`、`createImageBitmap`、`drawImage`を限定的にhookした。
一般のBlobはJavaScript/Cookie用で観測され、本文JPEGはmain-worldの`Response.blob`や
`createImageBitmap`入力としては直接観測されなかった。一方、本文は次のnetwork responseとして
直接観測できた。

```text
viewer-epubs-trial.bookwalker.jp/.../0.jpeg または 0.jpegbvCoverImage?...
HTTP 200 / Content-Type: image/jpeg / resource type: xhr
magic: ff d8 ff e0 ... (JPEG)
```

同一pixel sourceとの対応は、ImageBitmapのsource寸法と、route fetchで保存したJPEGをbrowser decoderで
比較して確認した。全sampleで差分はmean / RMSとも`0 / 0`だった。

| sample | ImageBitmap | current native PNG | original JPEG | ratio original/native | 判定 |
| --- | ---: | ---: | ---: | ---: | --- |
| `3e1a3eff...&cty=0`, target 1 | `960x1280` | `1,240,180` | `224,798` | `0.181262` | Case 1 |
| 同URL、target 2 | `960x1280` | `102,707` | `39,706` | `0.386595` | Case 1 |
| `0d110c3b...&cty=1` | `1303x2048` | `3,647,962` | `563,803` | `0.154553` | Case 1 |
| `f5b3ae37...&cty=0` | `1443x2048` | `5,806,803` | `917,642` | `0.158029` | Case 1 |

従って今回のsampleでは、配信response自体が標準JPEG bytesであり、復号後に独自の標準画像bytesを
生成している経路ではない。分類は全て**Case 1: 配信された画像bytesをそのまま取得できる**である。
PNG再エンコードに対して容量は約`61.3%`〜`84.5%`削減された。ただし通常のPlaywright
`response.body()` / CDP `getResponseBody`だけでは、XHR画像が遷移・cache扱いになった場合にbodyを
取得できないsampleがあり、diagnosticでは本文host限定のroute fetchで補った。token付きsigned URLを
再生成する必要はないが、response interceptionとsource↔draw対応、body取得失敗時のfallbackが必要になる。

production採用価値は**小規模変更で可能だが、現在のnative PNGを直ちに置き換えるほど単純ではない**。
容量削減は大きく、PNG encode負荷も減る可能性がある一方、route/CDP body bufferingはmemoryを増やし得る。
viewerのXHR/cache挙動、signed URL、先読み複数JPEG、ImageBitmapとの対応づけに依存し、response body取得失敗時
には現在の`ImageBitmap -> PNG`をfallbackにする必要がある。将来候補にはできるが、現時点ではproduction
capture behaviorを維持し、source-native PNGを安全な基準経路として残す判断とする。

diagnostic JSON、redact済みnetwork log、比較用の一時画像は
`output/diagnostics/bookwalker-original-source/`配下に保存した。今回の変更では
`BookWalkerAdapter.capture_page()`、Core、Runner、packaging、launcher、shared profileを変更していない。

### 18.8 original JPEG capture (implemented, enabled by default)

The original-JPEG path remains implemented and
`BookWalkerAdapter.enable_original_jpeg_capture` is currently `True`.
Production runs install the bounded JPEG response listener/route and perform
conservative JPEG candidate matching after deferred source-native capture.
The earlier JPEG-disabled default was introduced after a long-run trial smoke
saved only one JPEG and then stopped in `wait_for_change` after 140 pages; the
failure itself was a page-change timeout rather than a JPEG body error.  The
deferred path and navigation retry budget have since been corrected and
reverified in 18.16.

When explicitly enabled in code, the response listener is limited to
`viewer-epubs*.bookwalker.jp` for trial/free viewers and
`bw-bv-epubs.bookwalker.jp` for the purchased full viewer; signed URLs are
observed as-is and are never reconstructed. JPEG bodies are held in a
deduplicating bounded cache of at most 32 entries and 64 MiB, with an
individual response body limit of 16 MiB.
Body-read failures are ignored so the PNG fallback remains available.

The draw hook records lightweight source metadata and retains the source
objects without PNG-encoding every `drawImage()` call.  After the final draw
calls are selected by geometry, only the selected source rectangles are
materialized as PNG.  When explicitly enabled, JPEG candidates use the same
browser decode, resize, RGBA hashing path.  A JPEG is selected only when magic
bytes, dimensions, exact signature, and candidate uniqueness all pass.
Matching is attempted at most three times with a 150 ms bounded wait between
attempts.
Spread capture is all-or-nothing: if any part is not uniquely matched, every
part returns source-native PNG and no JPEG/PNG mixture is emitted.

The final Core fallback remains unchanged: if source-native capture itself is
unavailable, `capture_page()` returns `None` and Core uses the existing Canvas
crop PNG path.  The ordinary original-JPEG match uses the existing browser
signature; the Phase P1 purchased shadow additionally performs a full-
resolution comparison against the retained ImageBitmap and native PNG.  The
current native PNG is intentionally retained as the conservative comparison
basis.  `.jpg` is now accepted by manifest/package/ZIP validation alongside
`.png` and `.webp`.

No token values or real-site page images are stored in the repository.  Earlier
bounded live smoke on the existing trial viewers produced `.jpg` artifacts for
the 960x1280, 1303x2048, and 1443x2048 source-size samples, but the full
multi-page/END behavior was not established for the JPEG path.  Current unit
coverage includes the enabled production default, JPEG validation, browser
signatures, cache bounds, retries, spread fallback, response filtering, and
`.jpg` packaging.

### 18.9 ArrowLeft navigation fix (2026-09-19)

The BookWalker production navigation now sends `ArrowLeft` directly after
arming the native capture trace.  The previous `#viewport1` left-edge click
could be accepted by Playwright without being handled as a page-turn by the
viewer; `wait_for_change()` then retried the same ineffective click until its
bounded timeout.  A process-local live smoke using the existing trial product
URL, with JPEG capture and packaging otherwise unchanged, completed at END
with 59 `.jpg` artifacts and a ZIP archive.  The change is limited to
`BookWalkerAdapter.go_next()`; capture priority, network interception,
fallbacks, Core, and packaging behavior are unchanged.

### 18.10 Identity-based navigation fallback (2026-09-20)

Navigation keeps `ArrowLeft` as the primary action.  `wait_for_change()` now
uses the page identity as the success condition and sends the legacy
`#viewport1` left-edge click only when the identity remains unchanged after a
bounded retry interval.  This avoids treating a Playwright-successful but
viewer-ignored input as a successful page turn, while also avoiding an
unconditional double action when `ArrowLeft` is merely delayed.  The fallback
remains bounded by the existing page-change timeout and retry count.

### 18.11 Stable strict reader-control detection (2026-09-20)

BookWalker product pages can transiently expose two matching strict reader
controls while the access action scope is replaced. Strict `direct` / `quota`
entry now waits within the existing 5-second bound, applies a short initial
settle of up to 250 ms, and polls at 100 ms intervals. A matching control is
accepted only after the same in-browser candidate identity is observed twice
consecutively. Zero candidates and transient multiple candidates invalidate
the previous sample and are rechecked instead of failing immediately.

Persistent ambiguity still fails before click with the existing fail-safe
behavior. The change is limited to BookWalker product-page entry detection;
quota accounting, reader navigation, Core behavior, and capture behavior are
unchanged.

### 18.12 PNG-only live verification (2026-09-20)

For the trial viewer URL with content ID
`f5b3ae37-360c-45e2-adcf-f2ddfac1251f`, an earlier JPEG-disabled verification
bypassed the original-JPEG response listener, route interception, and JPEG
matching. The run used source-native PNG capture and completed all 60 pages at `end`,
including pages 3 and later.  The resulting archive contained 60 PNG files
and no JPEG files.  This is a live verification that the same URL's earlier
page-3 stop does not reproduce when the JPEG path is disabled; it does not by
itself prove that source-native PNG is the only cause of the earlier stop.

### 18.13 Deferred source-native PNG materialization (2026-09-20)

The source-native PNG path no longer calls `toDataURL("image/png")` inside
every `drawImage()` hook invocation.  The hook records geometry, sourceId,
source rectangle, transform, and composition metadata.  `ImageBitmap` keeps
the existing deferred source-reference path; mutable `HTMLCanvasElement`
sources are copied into bounded snapshot canvases during the draw hook.  Once
the final visible draw calls are selected, only those one or two sources are
encoded as PNG.  Cleanup clears draw calls, retained source objects, and
snapshot canvases.

This is intended to keep the source-native dimensions and lossless PNG
artifact while reducing initial/preload work.  The pre-fix live verification
with the same 60-page trial viewer completed at `end` with 60 PNG pages, but
the deferred error-field defect described in 18.15 meant that run could use
the Core canvas fallback.  Observed page-processing
intervals were about 2.5--3.0 seconds for the first large spread pages and
about 1.0--1.3 seconds for later regular pages; these intervals include page
capture as well as navigation wait, so they are operational timings rather
than an isolated viewer-animation measurement.

### 18.14 JPEG comparison and fallback verification before the fix (2026-09-20)

The same 60-page trial URL was run in three process-local live variants:

| variant | source-native PNG timing | JPEG capture | result |
| --- | ---: | --- | --- |
| pre-optimization equivalent (eager crop on every draw) | 41.0 s | disabled | 60 PNG, `end` |
| pre-optimization equivalent (eager crop on every draw) | 55.0 s | enabled | 60 JPEG, `end` |
| current deferred crop | 44.7 s | disabled | 60 PNG, `end` |
| current deferred crop | 44.7 s | enabled | 60 PNG, 0 JPEG, `end` |

These wall-clock totals are single live runs and include the viewer's network
and navigation timing, so they are directional rather than a benchmark.  They
show that the old eager-plus-JPEG combination can complete but pays the largest
cost, while deferred-plus-JPEG produced no JPEG artifact for this URL.  In that
deferred live run, the PNG files were produced by the Core canvas fallback, not
by a successfully accepted source-native capture; the cause is recorded below.

JPEG is an optimization after source-native PNG capture, not a required path.
The adapter first creates the source-native PNG, then uses browser-image
signatures to accept JPEG only when every visible part has exactly one matching
candidate.  If any part is missing, ambiguous, or fails validation, the
complete visible capture falls back to the source-native PNG.  If source-native
capture itself is unavailable, `capture_page()` returns `None` and the Core
capture fallback may produce a canvas PNG instead.  Production now enables
deferred source-native plus JPEG matching; failed matching still falls back to
source-native PNG.

### 18.15 Deferred materialization error-handling defect and fix (2026-09-20)

The live comparison identified why the deferred-plus-JPEG variant produced
zero JPEG files.  The browser-side materialization wrapper returned a valid
`dataUrl` but converted a normal `copySourceCrop()` result of `error: null`
into the string `"native source crop unavailable"` by using a truthiness
fallback.  The Python safety check then rejected the call because
`sourceCropPngError` was non-empty.  `capture_page()` returned `None` before
JPEG signature matching, so Core captured the visible canvas as PNG.

The eager path does not pass through this error-field conversion and therefore
reached JPEG matching, yielding 60 JPEG files in the same live run.  This
defect was corrected by preserving a normal `null` error value.  Production
now enables deferred source-native plus JPEG matching; failed matching still
falls back to source-native PNG.

### 18.16 Deferred source-native plus JPEG live verification (2026-09-20)

After the error-field fix and retry change, the same 60-page trial viewer
completed at `end` in 54.837 seconds with 60 JPEG artifacts and no timeout.
The run used deferred source-native capture and JPEG matching. One fallback
click occurred, with the remaining navigation actions using ArrowLeft.

The navigation retry behavior is intentionally bounded. `go_next()` sends one
`ArrowLeft`; if identity remains unchanged while the page is still CONTENT,
`wait_for_change()` performs up to six additional actions at 2, 4, 6, 8, 10,
and 12 seconds: `click`, `ArrowLeft`, `click`, `ArrowLeft`, `click`,
`ArrowLeft`. The adapter stops at 14 seconds. AD, END, NEXT_CONTENT, an
identity change, and the final `N/N` counter return without retrying. The Core
runner uses the adapter's page-change budget plus its 2,000 ms grace and does
not independently retry navigation.

### 18.17 Purchased full-reader entry and JPEG host (2026-09-20)

The purchased product-page control uses `data-action-label="read_purchased"`
while its visible label remains `読む`. The strict `direct` entry classifier
now treats this action as `owned`, so it follows the purchased cooperation
link and does not fall back to trial, maruyomi, or subscription controls.

The purchased viewer uses `viewer.bookwalker.jp` as its shell and fetches page
JPEGs through `bw-bv-epubs.bookwalker.jp` as XHR responses. The original-JPEG
capture route and host filter now include that exact host. Trial/free
`viewer-epubs*.bookwalker.jp` capture remains unchanged. JPEG acceptance still
requires valid bytes, matching dimensions, an exact browser-side signature,
and a unique candidate for every visible spread part; otherwise the complete
page remains PNG. The purchased viewer decodes its JPEG tiles into an
`HTMLCanvasElement` before drawing; this source type is accepted only with the
same identity-transform/source-over geometry checks used for `ImageBitmap`.
Because that source canvas is mutable during a spread render, the draw hook
keeps a bounded pixel snapshot, and materialization encodes that snapshot
rather than rereading the mutable source. Repeated source IDs are accepted
for a spread only when each draw call retained its own snapshot. If the raw
tile JPEG does not uniquely match, the verified source-native PNG is returned
as-is; no PNG-to-JPEG re-encoding is performed. A spread still falls back as a
complete unit when its native capture is unavailable.

### 18.18 Purchased viewer live verification (2026-09-20)

An earlier shared-profile CDP live verification used the purchased product URL
`de5a10a196-9a63-4157-974e-e60359518638` with strict `direct` entry. The
product control was `read_purchased`, the resulting viewer was
`viewer.bookwalker.jp`, and a bounded run saved four JPEG artifacts for two
spread transitions (`page-0001.jpg` through `page-0004.jpg`). Each artifact
was 960x1280 and the two parts of each spread had different fingerprints; no
duplicate-source spread was emitted. The bounded run intentionally reached
the `max_pages` guard after collecting those four pages. Those JPEGs depended on
the rendered PNG-to-JPEG fallback that has since been removed; the current
implementation keeps JPEG only when an original response matches exactly and
otherwise preserves the source-native PNG.

### 18.19 Purchased capture safety correction (2026-09-20)

`ImageBitmap` uses bounded deferred source-crop materialization.
`HTMLCanvasElement` uses a bounded draw-time pixel snapshot and is encoded only
after native draw-call selection. Native output priority is verified original
JPEG, verified source-native PNG, then the existing Core canvas PNG fallback.
The old quality-0.92 rendered JPEG fallback is not used, so failed original
matching cannot inflate PNG artifacts or introduce a JPEG/PNG mixture in a
spread.

The runner also applies the adapter-specific page-change timeout to the
duplicate-fingerprint wait branch, matching the normal navigation branch.

### 18.20 Cover geometry correction (2026-09-20)

Shared-profile CDP comparison of a purchased viewer and a trial viewer showed
that both render the actual page into a centered destination rectangle inside a
larger white canvas. The previous first-page special case deliberately kept
that full canvas, which explains the cover-only outer margins. The adapter now
uses the normal draw-geometry crop for a single cover rectangle, combines
multiple cover rectangles into one union crop, and uses a rendered non-white
pixel-bound crop if the first frame arrives before geometry tracing records a
draw. This preserves one cover artifact even in the initial-frame race observed
in `bookwalker-rerun-130`. This is unrelated to PNG/JPEG conversion; native
PNG/JPEG selection remains unchanged.

### 18.21 Capture-mode A/B switch (2026-09-21)

BookWalker capture mode is selected inside the adapter by
`BOOKWALKER_CAPTURE_MODE`; the default is `native`, and the only accepted
values are `native` and `canvas`. `native` enables source-native capture,
original-JPEG matching, and the Core canvas fallback. `canvas` does not arm
native capture, does not retain source objects or draw-time snapshots, does
not observe original JPEG responses, and returns `None` from `capture_page()`
so the existing rendered-canvas path is used.

The mode assignment and draw-trace installation are registered as one init
script, so `canvas` cannot be changed to `native` by init-script execution
order.

For an A/B live run, use the same shared Crawler Chrome/profile, source URL,
and bounded page count in separate empty output directories:

```powershell
$env:BOOKWALKER_CAPTURE_MODE = "native"
.\.venv\Scripts\python.exe -m screenshot_crawler.cli crawl --site bookwalker --url "https://bookwalker.jp/de<uuid>/" --output-dir output\bookwalker-native --max-pages 10

$env:BOOKWALKER_CAPTURE_MODE = "canvas"
.\.venv\Scripts\python.exe -m screenshot_crawler.cli crawl --site bookwalker --url "https://bookwalker.jp/de<uuid>/" --output-dir output\bookwalker-canvas --max-pages 10
```

Compare completion state, timeout count, saved page count, skipped pages,
duplicate fingerprints, and observed transition speed. This note records the
mode behavior and test procedure; a live result is added only after that exact
run has been executed.

The requested product URL was live-tested on 2026-09-21 with the shared
Crawler Chrome/profile. A `native` run saved five artifacts (`1/349` through
`5/349`) before the intentional `max_pages=5` guard stopped the run; the first
artifact was original JPEG and the remaining four were PNG. A `canvas` run
from the viewer's remembered position first started at `5/349`, so that run
was retained only as a state-persistence observation. After bounded
ArrowRight navigation returned the viewer to `1/349`, a second `canvas` run
saved five PNG artifacts (`2/349` through `6/349`) before the same guard. Both
runs had no navigation timeout; their process exit was the expected
`MaxPagesExceededError`. Because the canvas fallback advanced past the initial
cover frame during this short run, these outputs are not a page-for-page visual
equivalence result; they do confirm the mode switch and the absence of native
JPEG artifacts in `canvas` mode.

## 19. Known limitations / maintenance

- BookWalker DOM / Canvas renderer変更時は再調査が必要。
- drawImage geometryが取れない未知作品ではfallbackになる可能性がある。
- 直接viewer URLから開始すると商品metadataが不足する可能性がある。
- 同名完成ZIPは上書きしない。
- Capture hash alone is not global page identity: pixel-identical pages with
  distinct complete `ContentIdentity` values or spread-part indices are saved
  separately. When every identity field is unavailable, Core keeps the
  existing all-`None` fallback. Only a repeated full key
  `(ContentIdentity, part_count, part_index, artifact SHA-256)` is guarded by
  `max_same_content`. The Adapter must prove page/frame identity because a
  wrong identity can admit stale bytes under a different key.
- `config.yaml` はruntime authorityではない。
- diagnosticsのAdapter固有metadata統合は未実装。
- BookWalker Site Policyは05:00 JST window / site-wide capacity 1として実装済み。
- BookWalker Adapterのstrict `direct` / `quota` entryとBatch Executor連携は実装済み。
- BookWalker quotaの実サイトlive clickは未確認。synthetic/local Catalogでのpolicy・planner・executor検証までを完了範囲とする。
- Phase 6 automated cross-site regression is green, including BookWalker
  navigation retry, native capture/fallback, quota policy, packaging, and
  shared pacing/AccessGuard behavior. A new normal live Batch was not run
  because the verification Catalog exposed only a quota candidate; see
  `docs/PHASE6_VERIFICATION.md`.
- 2026-09-18にseries 317089をshared Crawler Chromeでlive確認済み（`ul.m-tile-list` / `li.m-tile` 11件 / full Discovery成功）。別構造のpagination variantは未確認。
- 現行reader candidate scoringはmanual `auto` 互換経路として維持する。

## 20. 採用済み次期仕様と現行Discovery境界

authorityは `docs/DISCOVERY_AND_BATCH.md`。ここではBookWalker固有の要点だけを
現行実装との境界が分かる形で記録する。

### 20.1 Watchlist / series scope

BookWalker Discovery targetは初期実装で:

```text
https://bookwalker.jp/series/<series-id>/list/
```

だけを扱う。site全体や「まる読み10分」全対象を探索しない。

同じseries listに列挙された商品は、商品titleの文字列推定にかかわらず同じ
Discovery group / packaging seriesとして扱う。series listには通常巻以外に
購入特典、DJCD、番外編等が混在し得るため、それらを通常巻と推測しない。

identity / metadata:

- `discovery_key` = Watchlist key
- `external_id` = 商品URL `/de<uuid>/` のUUID
- `canonical_title` = non-empty Watchlist label、なければseries pageのseries名
- 通常巻だけ安全に `order_key` を数値化。`#16`、`第16巻`、`16巻`、既存の末尾数字形式を扱う
- series cardのstructured special marker（実DOM未確認）を優先し、特典商品は`order_key`を付けず識別できる`order_label`を保持
- title fallbackは先頭の`【購入特典】` / `【特典】` / `〖購入特典〗` / `〖特典〗`だけをspecialとする。途中の「特典」は対象外
- authorは商品ページの`著者`役割だけを保持し、`イラスト`、`原作`、`作画`、`漫画`、`訳`、`監修`以降の役割は除外する
- series由来titleをBatch explicit metadataとしてCrawlerへ渡し、同一series folderへ揃える

same `external_id` が別non-null `discovery_key` に既存の場合、scopeを黙って
移動せずDiscovery incompleteとする。

現行の `BookWalkerDiscoveryAdapter` はこのscopeを検証し、series list内のproduct cardから
`/de<uuid>/` product linkを重複排除して列挙する。旧fixture/旧DOM互換として
`#js-series-list` + `article`と`ul.m-tile-list` + `li.m-tile`を保持し、
現行のserver-rendered listでは`section.t-c-list-main:has(> #js-list-main-content)`内の
`article.t-c-tile-card`を使用する。header/footerを含むsectionをscopeとし、
一覧外の推薦商品を含めない。paginationはboundedに進め、listingが
曖昧・空・loop・上限到達した場合はcomplete扱いにせずincompleteとする。商品ページの
reader control観測はreaderを開かずに行う。

2026-12-07にshared Crawler Chromeで`https://bookwalker.jp/series/509999/list/`
（隙間）をlive確認した。旧`ul.m-tile-list`は存在せず、新形式のsection内に
4商品が揃っていた。Discover FullをAdapterから読み取り実行し、巻番号4/3/2/1、
作品名「隙間」、著者「高妍」、各商品の`paid`を確認した。readerは開かず、
Catalog/Watchlistへは書き込んでいない。ページ分割は今回の対象にはなく、
新形式での実paginationは未検証。旧tile形式の実サイト確認は2026-09-18のseries 317089。

selectorの確認状態:

- live確認済みの現行series Discovery selector: `section.t-c-list-main:has(> #js-list-main-content)`、`article.t-c-tile-card`
- 旧tile形式（2026-09-18確認）: `ul.m-tile-list`、`ul.m-tile-list > li.m-tile`
- local/synthetic fixtureで確認した互換selector: `#js-series-list`、`#js-series-list article`
- local/synthetic fixtureで確認したspecial marker: `[data-badge]` の「購入特典」
- Discoveryが既存Adapterから再利用するreader control scope: `#js-read-check-book-cover-main-button`、`#js-read-check`、`#js-subscription-check`
- Discovery pagination候補（`rel=next`、`aria-label`、`data-testid`、表示テキスト）は実装済み。今回のlive対象ではpaginationなし

### 20.2 Discovery access classification

Phase 1では、この仕様で使うBookWalker reader-control metadataのpure分類helperを
実装済みであり、Phase 3のDiscovery Adapterが商品詳細ページ観測で再利用する。Catalog更新は
site-neutralなDiscoveryServiceが行う。

Discoveryはseries listから商品詳細ページを開いてcontrolを観測するが、
readerは開かない。まる読み10分timerをDiscoveryで開始しない。

Schema v3では、DiscoveryServiceが商品recordの`DiscoveredSource.url`をWeb取得経路として
`source_targets`へ`backend=web`、`locator=<最新の商品URL>`、`priority=100`、
`enabled=true`でupsertする。source identityは引き続き(site, external_id)であり、
URL再観測では同じWeb targetのlocatorだけが更新される。Batch Plannerはenabledな
Web targetをpriority、target ID順で選び、既存Web Executorがlocatorを
`RunConfig.source_url`へ渡す。別backendのtargetは保存されても現在のWeb flowでは変更・実行しない。

ログイン済みshared Crawler Chromeを前提とし、series pageと各product pageの
header/account領域にある明示的なvisible「ログイン」CTA、login form、password input、
authentication challengeだけを確認する。member.bookwalker.jpへのリンクや本文全体の
「ログイン」文字列はlogged-out根拠にしない。account状態を安全に確認できない場合は
recordをyieldする前にincompleteとする。product navigation後は最終URLの`/de<uuid>/`
が要求UUIDと一致することも確認し、login redirect・外部domain・別UUIDはincompleteとする。

product titleはreader-control ready signalにしない。title等のmetadata取得後も最大5秒間
商品自身のmain action scopeを100ms間隔でbounded waitし、最初の`試し読み`だけでは即確定しない。
`試し読み`観測後は最大500msのsettle期間を置き、その間に遅延表示された強いcontrolを優先する。
全体のcontrol待ちは最大5秒で、timeout後にproduct identity/titleが
正常でcontrolがない商品はunknownとしてyieldし、identity/titleが確認できない場合だけincompleteとする。
series list等の関連商品のcontrolはproduct access判定から除外する。購入特典も商品自身の
「読む」ならowned、強いまる読みsignalならquotaを優先する。商品自身のmain action scope内に
visibleな「コードを入力」・`data-action-label="enter_code"`があり、リンク先がHTTPSの
`member.bookwalker.jp/app/03/products/<同一UUID>/purchase/confirm`ならpaidとする。
別host・別UUID・非表示・関連商品のボタンは根拠にしない。コード入力もpaid判定後に
既存500msのsettleで遅いowned/quota表示を待つ。特典タイトルやbadgeだけ、または特典の
trialだけではpaidにせずunknownを維持する。コード入力はDiscovery専用の判定で、
reader control分類には追加せず、コード入力・購入の操作を行わない。

予約商品は、同じmain action scope内のvisibleな「予約する」と
`data-action-label="reserve"`、現在の商品に一致する`data-uuid`を確認した場合にpaidとする。
「シリーズ予約」、関連商品、非表示、別UUID、UUID欠落は対象にしない。
予約signalは特典識別に使わず、通常巻のorderを保持する。owned/quotaは予約より優先し、
予約にも既存paidの500ms settleを適用して遅い強いcontrolを待つ。予約はDiscovery専用であり、
reader controlには追加せずボタンを操作しない。日時の経過や配信予定日だけでは権限を変えず、
後続のFull/Incremental Discoveryで試し読みならpaid、強いまる読みならquota、
購入済み「読む」ならownedを観測・更新する。Incrementalの既知境界停止は維持する。

access mode:

```text
owned   = 購入済みfull reader「読む」
free    = 商品UUID・read_free・無料で読む・正規?sample=2の一致を確認した公開無料版
quota   = 「まる読み10分」の強い固有signal
paid    = 通常商品の「試し読み」、同一商品のコード入力要件、または同一UUIDの予約するを確認
unknown = reader入口なし、強い権限signalのない特殊商品、unsupported subscription、曖昧状態
```

一覧上の特典識別・商品titleの特典prefix・有効なコード入力signalをorder判定に使い、
特典は引き続き`order_key=None`とする。`iter_records()`の一律special→unknownは廃止した。
series listのFull Discoveryで既存unknownを再観測してpaid/ownedへ更新できる。
Itemのpending/completed等とcompleted_at、Source IDは保持し、通常のDiscoveryServiceでupsertする。
初回反映にIncrementalを使うと既知owned/quota境界より古い特典へ届かない場合がある。

2026-10-31のログイン済みshared-CDP観測ではseries 317089に11商品・特典2件を確認した。
第8巻特典`73d78f76-d2b1-411e-907c-7fd34fdba08b`は商品自身の`#js-read-check`内に
enter_codeと同一UUIDのmemberリンクがあり、第4巻特典`fbf0d177-bd99-4a9f-a2c4-617a727f535d`は
read_purchasedの「読む」があった。通常第4巻にも関連商品側のコード入力があり、商品scopeの
限定が必要である。本番Catalogは調査中read-onlyであり、reader/コード入力は開かず、
作成Pageを閉じて元の2 Pageへ復帰した。

修正後はCatalogのコピーで本番と同じDiscoveryServiceのFull Discoveryを実行し、
11件の既存Sourceを列挙してcomplete/exhaustedを確認した。その後、SQLiteバックアップを
`.tmp/bookwalker-bonus-implementation-20261031/catalog-before-apply.sqlite`へ作成してから
通常Catalogへ同じFull Discoveryを反映した。Source 118はunknown→paid、Source 123は
unknown→ownedとなり、GUI用InventoryService集計のunknownは2→0、diagnosticsは空になった。
Source/Item ID、Item status/completed_at、quota_started_atは対象11件すべてで不変だった。
通常Catalogの反映結果は同ディレクトリの`apply-result.json`へ記録した。両live runとも
reader・コード入力は開かず、作成Pageを閉じて元の2 Pageを保持した。
予約判定の修正後、series 56431（sword-art-online-progressive）もCatalogのコピーで
Full Discoveryを検証し、バックアップ後に通常Catalogへ同じFull Discoveryを反映した。
10件の既存Sourceを列挙してcomplete/exhaustedを確認し、予約中の第10巻
`caa7632c-602f-4a47-a561-cadb8acac7bf`（Source 37644）はunknown→paidとなった。
同商品の`#js-read-check`内にvisibleなreserve/予約すると同一UUIDを確認した。
巻番号10、対象10件のSource/Item ID・Item status/completed_at・quota_started_atは保持され、
GUI用集計のunknownは1→0、diagnosticsは空になった。予約・readerは操作せず、
作成Pageを閉じて元の6 Pageを保持した。検証・通常反映の記録と事前バックアップは
`.tmp/bookwalker-reservation-implementation-20261031/`に隔離した。
予約→試し読み→quota/ownedの観測更新はFull/Incremental双方のbrowser Integrationで検証した。
現行の検証はDiscovery Unit/browser Integration、reader control・Policy・Batch・
DiscoveryService・Inventory・GUI modelの影響範囲を合わせて243 passed、0 skipped。
`ruff check src tests`とdiff checkもPASS。site-local Discovery変更のためfull pytest、
source-native capture Research、全冊crawlは実行していない。

購入済み商品の実サイトcontrol `data-action-label="read_purchased"` も
`owned` として分類する。初回full Discoveryでは商品URLをWeb targetへ保存し、
BookWalker Policyはそのsourceを `direct` candidateとして選び、quotaを消費しない。

優先順位:

```text
owned > free > quota > paid > unknown
```

`subscription_reading` actionだけではquotaとしない。
`read_maruyomi` またはvisible textの「まる読み」+「10分」等を必要とする。

BOOK☆WALKER公式仕様では、まる読み10分は1日合計10分、AM5:00 JST resetで、
当日の10分終了後は対象作品でも通常の試し読み表示へ変わる。そのため:

- existing ownedはfree/quota/paid/unknown観測だけでdowngradeしない
- existing quotaはpaid/unknown観測だけでdowngradeしない
- paid/unknownからquotaへのupgradeは許可
- ownedへのupgradeは許可

### 20.3 BookWalker incremental

genericなknown-source 2件停止は使わない。

newest側から:

1. new sourceを確認して継続
2. existing free / paid / unknownを再確認して継続
3. run開始前からquota / ownedだった既知sourceを1件確認したらstable boundaryとして停止
4. 今回paid -> quotaへupgradeしたsource自身では停止しない
5. stable boundaryがなければseries末尾まで走査

fullはseries全体と各商品詳細を確認し、clean exhaustion時だけmissing sourceを
unavailableにできる。

### 20.4 BookWalker local quota policy

実site quotaは1日合計10分。通常のCLI/GUI Batch内では合計590秒を共有し、
最初の巻から正常完了した場合だけ残り時間で次の対象を実行する。

local safety policy:

```text
window   = 05:00 JST ～ 翌05:00 JST
initial capacity = 1 quota start
scope    = BookWalker site-wide
```

quota attemptはreader open前に `quota_started_at` を記録し、crawl失敗でも
同window内ではrefund / automatic retryしない。翌05:00以降に再試行する。

BookWalkerではManga ONEのようなsource単位grantを仮定せず、
`access_granted_until` をdirect判定へ使わない。初期仕様ではNULLのままとする。
Batch Executorはgrantなしquota policyを許容し、`quota_started_at`のみをreader entry前に保存する。

別ブラウザや端末の消費はCatalogから観測できない。各冊でstrictまる読み入口を確認する。
実測は押下直前から専用タブのcloseまでで、close後のZIP/Catalog処理と冊間待機は含めない。
正常完了後、現在のwindowの予約と当該Batchの成功記録が一致する間だけ、残時間で次の1件を再計画する。
選択・除外、途中巻の優先と`--limit`を適用する。残時間はメモリ内だけに保持し、新規設定は不要。
実行前の計画は初回候補を表示する。2冊目以降の候補は実行中に再計画する。
読み切れなかった巻は`quota_time_budget`で停止し、確定済み画像と再開ファイルを次回へ残す。
人工readerで3冊の時間引継ぎ、ZIP化の時間除外、件数・選択範囲・05:00境界、期限途中保存を検証した。
関連回帰はUnit 531件、ローカルChromium Integration 131件が通過した。追加の選択範囲ケースと
ブラウザのcloseイベントまでの計時も個別に通過し、各実行のskipは0件。
実サイトでの複数冊切替は未検証。

local quotaを手動で1枠戻すには作品管理GUIのCatalog欄で「BookWalker quota回復」を押し、
対象Catalogを確認する。結果はダイアログに表示され、成功時と空き枠ありの場合は一覧を再読込する。
実行中・終了未確認のGUIジョブや他プロセスのCatalog job lockがある場合は停止する。
GUIと同じ処理をCLIの `scripts/restore_bookwalker_quota.py` からも利用できる。
reader entry失敗後の再実行と、取得成功後に残時間で次の冊を実行する場合は、
どちらも同じ操作とする。current 05:00 JST windowの予約1件を自動選択し、
`quota_started_at` / `access_granted_until`をNULL化して次の1回を許可する。
CrawlRunの成功/失敗で制限せず、CrawlRun、Item status、access mode、Artifactは保持する。
空き枠があればno-opで、複数回の許可を貯めない。複数予約がある場合は停止する。

```powershell
python scripts/restore_bookwalker_quota.py
python scripts/restore_bookwalker_quota.py --apply
```

CLIの既定はdry-run。`--catalog`で対象DBを指定できる。存在しないDBは作らない。
適用時は自動backupを作らず、Catalog job lock内で既存のtimestamp
compare-and-set APIを使う。旧Source/CrawlRun指定・過去window解除・backup指定は廃止した。
これはlocal予約の解除であり、BookWalkerサーバー側の残時間を増やすものではない。
残時間による続行時は、次の冊のローカル予算をログ表示する。サーバー側残時間の取得は行わない。
通常のBatch Executorは引き続き同window内のautomatic refund/retryを行わない。
GUIの回復、キャンセル、空き枠表示、複数予約時の停止は合成Catalogを使ったQt Integrationで確認した。
GUIからの回復検証では実サイトへ接続せず、実運用のCatalogも更新していない。

BookWalker専用の診断・Probe・圧縮比較・timing分析12本は `poc/bookwalker/` に置く。
実行例と用途は `poc/bookwalker/README.md`、通常運用scriptの説明は
`scripts/README.md` を参照する。関連7 test fileとnative診断側の3 testは
`tests/research/` に置き、production native helperのtestは `tests/unit/` に残す。
移動のみでviewer/captureの実装・live挙動は変更していない。

この整理の検証は、utility・Policy・Batch・production native helper・移動した
Researchの選択86件がPASS、skipなし。13 scriptの `--help`、`ruff check src tests
scripts/restore_bookwalker_quota.py` とdiff checkもPASS。full suiteは385件PASS後に
変更範囲外のComicFUZ `test_comicfuz_runner_crawls_verified_spreads_to_positive_end` が
page-change timeoutで失敗した。同testは変更なしの単独再実行でPASSしたが、残りを
再開した実行もComicFUZの異常系Integration内で数分間進行しなくなり中断したため、
full suite全体の成功は確認していない。live quota操作・残時間確認は実施しておらず、
通常Catalogの枠は変更していない。

### 20.4.1 Series-list live smoke and first-volume inference

2026-09-18にshared Crawler Chromeで`https://bookwalker.jp/series/317089/list/`を実サイトで確認し、
`mode: full`、`observed: 11`、`new: 11`、`known: 0`、`complete: True`、
`stopped_reason: exhausted`まで成功した。現行DOMでは`ul.m-tile-list`と
`li.m-tile`が使われ、確認時点でpagination controlは表示されなかった。確認範囲は
このseriesの現行DOMと各product detailのmetadata/control取得であり、別のpagination
variantまでlive確認済みとは扱わない。

series listingのproduct titleとseries titleを正規化して比較し、同一タイトルの無印normal
productが一意で、listing内にexplicit order `>= 2` のnormal productが存在する場合だけ、
無印productを第1巻（`order_key="1"`）へ補正する。後続巻がない単巻series、special product、
複数の無印候補、listing title欠落時は補正しない。比較にはWatchlistの`target.label`を使わない。
series pageの表示見出しにある`『...』の電子書籍一覧` wrapperと、確認済みのBookWalker表示用suffix
`（電撃文庫）` / `(ライトノベル)`はseries title側だけから除去する。括弧を一律に除去せず、
商品title側の意味のある括弧を変更しない。
このseries-level evidenceはproduct detailを全件先読みせず、既存のlisting収集後・detail観測前
に計算する。full Discoveryの再実行時には既存itemのorder metadataもupsertで更新される。

### 20.5 strict reader entry

`auto` は現行のreader candidate score/fallbackを維持する。

strict `direct` / `quota` entryは実装済みである。strategyはrun stateに保存され、
product page上のmain action scopeだけをbounded waitで観測する。

Batch用:

```text
quota
  まる読み10分の強い固有controlだけclick
  trial / owned / 読み放題へfallback禁止

direct
  購入済みfull reader「読む」または同一商品UUIDの検証済みread_free入口だけclick
  trial / maruyomi / 読み放題へfallback禁止
```

strategyに一致するcontrolが0件、複数で曖昧、状態不明ならclick前にfailする。
trial readerへfallbackしてpartial contentを正常END / completed扱いする事故を
防ぐことを最優先とする。

`data-uuid`があるcontrolはcurrent product UUIDに一致するものだけを採用する。strictの
candidateが1件のときだけ、`target="_blank"`を除去して既存Pageからclickし、URL changeを
確認する。viewer URLから始まるstrict runはentry条件を確認できないためfailする。

quotaのlive clickによる実quota消費は未実施である。

BookWalkerのBatch quotaでは、session切れ後のlogin form検出とauto-login分岐を実装済みである。
login成功後に対象viewerへ直接遷移することを前提に、商品ページへ戻る再click処理は持たない。
synthetic browser testでlogin redirect → form submit → viewer、credential未設定、login form残存時の
fail-safeを確認する。実サイトでのquota消費を伴うauto-login live verificationは今回も実施していない。

### 20.6 quota resumeと現在の非対象（2026-11-20同期）

[quota resume runbook](../runbooks/bookwalker-resume/README.md) に従い、通常quota Batchで
途中巻優先・自動resumeと、Batch合計590秒の残時間を上限とした専用reader終了に対応している。
通常のdirect/auto、manual crawl、他site、grant-onlyには適用しない。
まる読みcontrolのstrict選択後、click直前にmonotonic期限を開始する。
再入場・読み込み・位置補正を含めて計測し、ZIP化／Catalog完了はPage close後に行う。
local quotaの初回枠・続行・reset・記録時点・自動refund禁止は20.4を参照。

再開参照は `<Catalogファイル名>.resume/bookwalker/<CID>.json`。
削除すれば旧出力を残して別の取得UUIDで最初から取り直し、quota履歴は戻さない。
破損・別identity・欠落画像はreader接触前に可能な検証を行って停止する。
正常終端済みのZIP／Catalog処理はreaderを開かず再試行でき、公開Item statusは増やさない。
ZIPの所有確認では、完了statusの `archive_path` と予定パスを解決して比較する。
Windowsのドライブ文字や `Books` の表記が異なっても同じパスへ解決すれば、取得ディレクトリ・
ページ数およびZIP内の全ファイル名・SHA-256の照合を続ける。別のパスを指すstatusは停止する。
各attemptは新規CrawlRunで履歴を残す。実データと共通の永続化契約はCore note §15を参照。
2026-12-05にItem 1906の既存349ページZIPを使用し、reader接続なしでCatalogの完了処理を確認した。
ZIPのSHA-256と更新日時は一致し、quotaの記録も変化しなかった。

再開時はHomeを省き、保存済みcheckpointのCID/総数/layoutと、実際のcounterを照合する。
layoutが異なる場合は上記のsource-native単ページ・見開き照合を使う。
最大8回のArrowRight/ArrowLeftで保存済み表示へ戻し、必要なら隣接表示との往復で描き直す。
counter変化だけでは通さず、操作後のcanvas identity/content versionとsignatureの変化、
通常render readiness、連続したframe joinを確認する。そこから通常のgo_nextで未保存表示へ進む。
checkpoint作成時は上記「quota checkpointの同一表示再描画確認」の有界再確認を使い、
異なるCID/位置/総数/layoutは再確認せず停止する。
保存画像を再取得で置換せず、capture/END/source-nativeの既存proofは変更しない。

利用者指定の購入済みCID `2532de3b-1769-4210-ab6e-2952e4ecbe08` でstrict direct entryを確認し、
3/291と4/291への再入場復元、前後操作、1/291への復元を実測した。
同じcounterでも再入場前後の全canvas hashやcapture分割／解像度／codecは一致しない場合があり、
同じlayoutでの復元ではcross-sessionの画像一致を継続条件にしない。
owned test-only driverは分類をownedのまま同じCaptureSession/Runner/Adapter部品へ条件を注入する。
canvasモードでは20秒の期限で10枚保存→再開後291枚で正常END→close後ZIP/Catalog完了を確認。
nativeでは20秒で5枚→30秒の再開で17枚→再度の期限終了を確認した。
最終コードでも20秒で4枚→再開して8枚を保存し、押下直前からcloseまで20.041秒／20.052秒だった。
両検証は既存tabを維持し、終了後に1/291へ戻した。隔離Catalogのquota_started_atもNULLのまま。

証拠は `.tmp/bookwalker-resume-position-20261119/`、
`.tmp/bw-resume-live-canvas-20261119/report.json`、
`.tmp/bw-resume-live-native-r2-20261119/report.json`、
`.tmp/bw-resume-live-native-r4-20261119/report.json`。
初回native試行は表紙の既存 `retained capture final renderer join failed` guardで停止した。
通常no-sessionのnative表紙対照はmax_pages=1まで取得でき、次のnative resume試行も上記の通り継続した。
guardを弱める変更はしておらず、native全巻E2Eの成功やこのraceの根本解決は主張しない。
実quotaのclick・実残時間・サーバー失効は未検証。本番590秒値は短縮時間／fake clockで検証する。
テスト結果と残課題はrunbookのPROGRESSを参照する。
resume契約32件、Core/BookWalker選択93件、local browser resume 6件はPASS。
分割full coverageは全9052件を網羅し9051 PASS／既存設定不一致1 FAIL／skip 0。
残る1件は既存BookWalker delay=0msと配布設定testの期待200msの差で、設定・testは維持した。
main `da5c74c` の既存same-page retained redraw retryも保持した。main取り込み後は
BookWalker/native/source/reader/terminal/browser 290件とCore/Batch/CLI等515件がPASS（skip 0）。
full suiteと実サイトprobeは再実行せず、検証時点をrunbookのmain取り込みcheckpointで区別する。

現在の非対象:

- 10分残量を秒単位で計測して複数冊を詰め込む最適化
- 過去のCrawlRun自体を再使用して失敗履歴を成功へ書き換えるresume
- 読み放題MAX等を自動crawl対象として扱うこと
- BookWalker全作品・全まる読み対象の自動探索

このnoteにはpassword、Cookie、storage state、session secretを記録しない。

### Phase 3 generic access-resource contract

### 20.7 JPEG delivery comparison probe (2026-09-30)

Diagnostic-only probe added at poc/bookwalker/probe_bookwalker_jpeg_delivery.py.
It reuses the existing BookWalker product-to-viewer entry, access strategy,
render wait, page advance and native draw trace. It does not call production
capture_page() and does not change production route patterns or response
filter. It records broad BookWalker response metadata, bounded body magic
inspection, JPEG metadata, native source constructors, and cumulative
JPEG/native matching. Query values are redacted and JPEG bodies are not saved.

Live run results with the shared Crawler Chrome and max-pages 8:

- trial / auto: 8 pages, 233 BookWalker responses, 72 JPEG bodies. 22 JPEGs
  came from viewer-epubs-trial.bookwalker.jp; all 22 matched current route
  patterns and current _is_original_response(). The other 50 were unrelated
  c.bookwalker.jp or rimg.bookwalker.jp assets. Native draw parts were all
  ImageBitmap (16 parts). All 8 pages classified
  JPEG_EXACT_MATCH_CURRENT_FILTER. Current-route JPEGs were image/jpeg,
  estimated quality 90, 4:2:0, non-progressive marker absent.

- purchased / direct: 8 pages, 305 BookWalker responses, 102 JPEG bodies
  (101 unique SHA-256). 24 JPEGs came from bw-bv-epubs.bookwalker.jp; all 24
  matched current route patterns and current _is_original_response(). The
  other 77 were unrelated c.bookwalker.jp or rimg.bookwalker.jp assets.
  Native draw parts were all HTMLCanvasElement (13 parts). No page had an
  exact current-filter match: 1 JPEG_DIMENSION_MISMATCH and 7
  JPEG_SIGNATURE_MISMATCH. Current-route JPEGs were image/jpeg,
  estimated quality 90, 4:4:4, non-progressive marker absent. Candidate
  dimensions included 960x1280 and 1448x2048; native dimensions included
  960x1280 and 1443x2048.

The result is inconsistent with A (purchased JPEG absent), B (purchased JPEG
outside current route patterns), and C (purchased JPEG rejected by current
response filter). It is consistent with D/E: purchased JPEGs are visible to
the current filter, but native source changes from ImageBitmap to
HTMLCanvasElement and the bounded JPEG/native comparison does not produce a
unique exact match. This is diagnostic evidence only; production fallback
and filter behavior were not changed.

### 20.8 Purchased JPEG transformation probe (2026-09-30)

The diagnostic-only transformation probe is
poc/bookwalker/probe_bookwalker_purchased_transform.py. It accepts a purchased
product URL, uses the existing adapter entry/navigation and native draw
selection, and does not call production capture_page() or change production
JPEG/PNG selection. It saves raw JPEG candidates, native source crop PNGs,
mutable source-canvas snapshots, ImageBitmap snapshots, diff images, bounded
canvas-operation traces, and redacted JPEG-marker metadata.

The final live check used the purchased URL with access_strategy=direct,
max-pages 1, and two reloads in the shared Crawler Chrome session. Both runs
observed page 23/314 and two spread parts.

- The selected raw JPEG candidates were each an exact decoded-pixel match to
  their corresponding ImageBitmap snapshot. This confirms the network JPEG
  is the ImageBitmap input for the observed parts.
- The purchased source canvas was an HTMLCanvasElement of 960x1280. It
  received two complete 32x32 tile permutations from ImageBitmap sources:
  1200 operations, 1200 unique source tiles, 1200 unique destination tiles,
  and 1199 moved tiles for each visible part.
- The source canvas was then drawn to the renderer canvas with
  source-over, identity transform, and filter none. No putImageData or
  getImageData operation was observed on the large source/renderer canvases.
  fillRect operations were limited to renderer/background or edge rectangles,
  not source-canvas image content.
- Direct raw/native decoded-pixel comparison was not equal. Part 1 had a
  30.6635 percent differing-pixel ratio, PSNR 11.4947 dB, and SSIM
  0.01685. Part 2 had a 28.0673 percent differing-pixel ratio, PSNR
  12.0109 dB, and SSIM 0.01699. Both diff bounding boxes covered the full
  960x1280 image, and exhaustive same-dimension crop offsets did not match.
- The raw JPEGs were quality 90, 4:4:4, and contained only a JFIF APP0
  marker among the inspected metadata markers. No EXIF, XMP, or COM marker
  was observed. Printable marker facts are stored only as boolean/count/hash
  metadata.
- Reload comparison was RAW_SAME_NATIVE_SAME for both spread parts. This
  supports deterministic behavior in the same account/session; it does not
  prove that no user-specific deterministic data exists.

Current classification for the observed purchased parts is
TILE_REARRANGEMENT. The evidence confirms a tile reconstruction step
between the network JPEG/ImageBitmap and the source HTMLCanvasElement. It
does not establish purchaser watermarking, randomized session modification,
or the server-side reason for the tile permutation. Generated artifacts are
local diagnostic output and are not repository fixtures.

### 20.9 Purchased part mapping and JPEG MCU readiness (2026-09-30)

The transformation probe now joins each visible part by object identity and
operation order rather than by part index or dimensions. For an
HTMLCanvasElement source, the init script records the underlying canvasId in
addition to the sourceId. The probe records the renderer canvas id, renderer
draw operation index, source canvas id, selected permutation group, ImageBitmap
source id/snapshot hash, exact raw-JPEG match count, canonical mapping hash,
and reload mapping comparison.

The final two-reload check for the purchased URL observed the following
part-local chains on page 23/314:

- Part 1: renderer canvas 3, draw operation 1203, source canvas 4,
  ImageBitmap source 2, tile operations 3-1202, and mapping hash
  7aefb09c0c62c4f155f38a2e8c5682f58dd200678a1e193f4c35baa625733902.
- Part 2: renderer canvas 3, draw operation 2410, source canvas 4,
  ImageBitmap source 5, tile operations 1210-2409, and mapping hash
  7eb3352ba679b398b0d8d1a5b3b28571f34f165a8b70545a58d89266aec6eecd.

Each selected group has 1200 operations, 1200 expected tiles, 1200 unique
source tiles, 1200 unique destination tiles, 1199 moved tiles, and a complete
bijection. A later ImageBitmap source 7 group is a partial prefetch/transition
group after the next clear boundary and is not assigned to either visible
part. A same-window multi-source case remains fail-safe and is reported as
MULTI_SOURCE_PERMUTATION / PART_MAPPING_AMBIGUOUS rather than being collapsed.

The selected raw JPEG is the unique exact decoded-pixel match for each
selected ImageBitmap. JPEG SOF sampling factors give an 8x8 MCU for the
observed 4:4:4 images; all source and destination tile rectangles are both
edge-aware and strictly MCU aligned. The part-local trace has identity
transform, source-over, filter none, no source-canvas content writes, and no
renderer writes classified as image-content modification. clearRect between
parts is recorded as source-canvas initialization; renderer fillRect calls are
classified as background or thin edge operations.

Both reloads report RAW_SAME_NATIVE_SAME and MAPPING_SAME for both parts.
The final readiness is LOSSLESS_JPEG_REARRANGEMENT_READY and the part
classification is TILE_REARRANGEMENT. The complete part mapping is written to
page-level part-mappings.json and the run-level aggregation to
part_mapping_summary.json. This remains diagnostic-only; no production
capture selection, JPEG/PNG output choice, or Core/DB/packaging behavior is
changed by the probe itself.

### 20.10 Lossless JPEG coefficient rearrangement PoC (2026-09-30)

The diagnostic-only PoC is
`poc/bookwalker/poc_bookwalker_lossless_jpeg_rearrange.py`. It consumes only the
local output of the transformation probe and requires the complete proven
part evidence, strict MCU alignment, equal source/destination dimensions,
and a uniform complete tile bijection. It uses the installed `jpeglib`
coefficient API (`read_dct` / `write_dct`) and never uses Pillow to write the
reconstructed JPEG. Every component DCT block is copied through a full
temporary coefficient-array copy; no coefficient, including DC values, is
re-quantized or recomputed.

The local PoC was run for both proven purchased parts from
`output/probe-bookwalker-transform-final-part-mapping/run-a/page-0001/`.
Both inputs are baseline SOF0, 3-component 4:4:4 JPEGs at 960x1280 with
8x8 MCUs and 32x32 tiles (1200 tiles / 19200 MCUs). Both parts produced
`LOSSLESS_JPEG_RECONSTRUCTION_PROVEN`:

- coefficient validation: 3,686,400 coefficient values checked per part,
  zero mismatched blocks and zero mismatched coefficient values;
- dimensions, component count, sampling factors, and quantization tables:
  exact;
- Pillow RGB comparison against the native PNG: exact, zero differing
  pixels, RMSE 0, SSIM 1;
- browser `createImageBitmap` plus 1:1 canvas `getImageData` comparison:
  exact RGBA, zero differing pixels, 960x1280.

The output JPEG byte stream is not expected to equal the scrambled input:
entropy coding and marker layout can differ, and `jpeglib/libjpeg` normalized
component IDs from 1/2/3 to 0/1/2 while preserving component order. The
quantized DCT coefficients and quantization tables are the relevant lossless
proof contract. The output also records marker type, length, printable-string
presence, and hashes only; marker string contents are not emitted.

Verified:

- a coefficient backend is available in the current `.venv`;
- identity, two-tile swap, and four-tile cycle synthetic cases reconstruct
  without in-place permutation corruption or coefficient changes;
- duplicate, gap, out-of-bounds, non-MCU, mixed/partial tile, dimension
  mismatch, and progressive JPEG inputs fail closed without output;
- actual local purchased part 1 and part 2 reconstruction is proven at both
  coefficient and browser pixel levels.

Unsupported / fail-closed:

- progressive or non-SOF0 JPEGs, non-3-component layouts, non-4:4:4
  sampling, partial edge MCU/tile layouts, incomplete mappings, and any
  unproven probe evidence;
- broader JPEG layouts and artifact selection remain unsupported; the Phase P1
  production integration below keeps the existing native PNG output and all
  Core/DB/packaging behavior unchanged;
- the PoC does not establish that every purchased BookWalker JPEG uses this
  layout or that a different account/session has the same mapping.

Broader JPEG layouts, normalized marker output, and artifact selection remain
separate future work. The generated reconstructed JPEGs and summaries are
local diagnostic output and are not repository fixtures.

BookWalker exposes no additional named access resource in the Phase 3 Policy
contract. Explicit resource planning therefore fails closed for unsupported
resource names; normal direct/quota planning remains unchanged.

### 20.11 Phase P1 production shadow integration

The current adapter keeps the existing original JPEG path first for trial,
maruyomi and purchased pages/covers. A unique dimension-and-64x64-signature
candidate is returned byte-for-byte, and the lossless helper is not called
after that path succeeds. When the original path fails, candidates from the
explicit purchased and maruyomi reconstruction hosts are evaluated under the
existing full-resolution provenance and lossless proof gates. Unsupported or
unproven results return native source PNG for the whole spread.

In `native` mode only, the production trace uses a monotonic absolute
operation counter and does not retain a global operations list. Each source
canvas has a bounded active segment beginning at a verified full-canvas
`clearRect`; the segment retains only tile metadata, source identity, geometry,
and bounded unsafe-operation counters. A renderer draw from an
`HTMLCanvasElement` freezes the current segment into a bounded completed
mapping record. The record retains its renderer identity, clear/tile operation
indexes, tile records, unsafe flags, and overflow state. Completed mappings are
bounded to 12 records and 20,000 retained tile records; active segments are
bounded to eight canvases and each segment to 16,384 tile records. Eviction is
not reconstructed later.

Post-render prefetch operations therefore do not invalidate an already frozen
mapping. Repeated passes on the same canvas are separated by their full-clear
boundaries. Partial clears, unsafe writes, non-ImageBitmap sources, non-identity
drawing, duplicate tiles, gaps, out-of-bounds rectangles, and segment overflow
fail closed. A pure renderer destination scale is allowed when the source
rectangle is the complete source canvas and renderer geometry remains within
the target bounds; source crops and partial-edge source/target dimensions
remain unsupported.

For eligible purchased/maruyomi responses, `site_adapters/bookwalker/purchased_mapping.py`
requires one proven renderer -> source `HTMLCanvasElement` -> one `ImageBitmap`
chain and a unique full-resolution browser pixel match between the raw JPEG
candidate and retained `ImageBitmap`. The synchronous
`site_adapters/bookwalker/lossless_jpeg.py` helper runs inside
`asyncio.to_thread()`, uses internal temporary files for the jpeglib DCT API,
and returns dimensions, tile/MCU geometry, mapping SHA-256, and coefficient
validation. It supports only baseline SOF0, three-component 4:4:4, equal
dimensions, complete uniform strict-MCU bijections, and no partial edge MCU.
Read-back must report zero coefficient mismatches and unchanged quantization
tables.

Purchased candidate matching is bounded in this order: exact
`mapping.source_dimensions`, the existing 64x64 browser signature, then
full-resolution `ImageBitmap` exact comparison. The retained ImageBitmap uses
the same deterministic hash algorithm as `image_signature()`; no new hash
contract is introduced. Zero signature matches are unavailable, one full-size
exact match is accepted, and multiple full-size exact matches remain
ambiguous. The per-part shadow metadata records
`candidate_count_total`, `candidate_count_dimension_match`,
`candidate_count_signature_match`, `candidate_count_full_exact`, and
`full_resolution_comparison_count`; candidate URLs, hashes, and full trace
contents are not emitted as generic debug metadata.

Phase P1 performs a second full-resolution browser pixel comparison against
the current native PNG. Debug metadata records per-part mapping proof, raw JPEG
exactness, JPEG support, strict MCU alignment, coefficient exactness, and
native-pixel exactness, with all-or-none spread readiness. The reconstructed
JPEG is not returned, written to the artifact directory, or added to the
generic Core/DB/packaging contract. Unsupported, ambiguous, segment-overflow,
backend, coefficient, and browser-comparison failures preserve native PNG
fallback. The current completed-segment authority is production-only; the old
operations-array shape remains a bounded unit/probe compatibility fallback.

Trace source objects and snapshot canvases are bounded and cleared at the end
of each capture window. `BOOKWALKER_CAPTURE_MODE=canvas` bypasses original,
native, and lossless shadow processing and preserves the rendered-canvas
fallback.

### 20.12 Phase P1 live shadow investigation (2026-09-30)

This investigation changed only
`poc/bookwalker/probe_bookwalker_purchased_transform.py` and its unit tests. Production
BookWalker capture, purchased matching, and the 5,000-operation production
trace limit were not changed.

The diagnostic trace now uses a probe-only rolling operation window of 10,000
records. Each retained operation has a monotonic absolute index; the trace
also records the first overflow index, observed count, retained index range,
dropped count, operation categories after overflow, and whether the selected
renderer/mapping window was fully retained. ImageBitmap snapshots are bounded
to eight snapshots and 8 MiB per data URL, HTMLCanvasElement pixel snapshots
are not retained, and source/canvas inventories have explicit caps. The
`--metadata-only` option keeps decoded comparisons in memory but writes no
JPEG/PNG artifacts. Tile groups are segmented at `clearRect` boundaries so a
second render pass is not incorrectly combined with the current mapping.

The shared-CDP live run for the requested purchased URL completed 20 pages in
transform-only (`BOOKWALKER_CAPTURE_MODE=canvas`) mode. The visible bitmap was
1904x944. Diagnostic operation counts ranged from 3,627 to 9,656 on content
pages; the pages corresponding to counters 5/314, 6/314, 8/314, 11/314, and
37/314 exceeded the unchanged production limit of 5,000. The 10,000-record
diagnostic trace did not overflow in this run. The largest observed page had
9,616 `drawImage`, 8 `clearRect`, and 32 `fillRect` operations. This is
evidence that the production 5,000 limit can be reached before the viewer
finishes a page, but it does not by itself establish that every mapping on an
overflowed page is invalid.

The same run showed two distinct mapping cases. On 960x1280 pages, a
clear-bounded group contains 1,200 32x32 tile draws and is a complete
bijection; the previous aggregate view counted two render passes together as
2,400 operations and therefore reported an incomplete mapping. On a large
spread, the observed groups contain 2,944 draws but are not strict lossless
permutations: one source/target pair is 1448x2048 to 1443x2048 with a partial
horizontal edge, and another is 2048x1456 to 2048x1453 with a partial vertical
edge. Those dimension/edge mismatches remain fail-closed and must not be
accepted by the current coefficient-level JPEG rearrangement helper.

The native metadata run reached p.1 and p.2 before the existing native
source-crop retention made the long run impractical. On p.1 the viewer bitmap
was 1904x944, the selected native source was 722x1024, and the bounded JPEG
pool contained an exact-route candidate at 1448x2048. There were 84 unique
JPEG candidates (7 in the current filter), but zero candidate dimension
matches and zero signature matches for the 722x1024 native part. The selected
renderer draw was at operation 2963 after the latest source-canvas clear at
2956; the source canvas was 722x1024. Its source rectangle was 721.5x1024 and
its destination was 666x942, with identity transform, alpha 1, `source-over`,
and `filter=none`. This is renderer scaling/cropping evidence, not a proof of
pixel-preserving equal-dimension drawing. The source canvas also received a
1443x2048 ImageBitmap, while the route JPEG candidate was 1448x2048.

Likely causes are therefore separate: (1) p.1's current original-JPEG
diagnostic evidence is a native-dimension mismatch, so the existing bounded
candidate matcher cannot prove the 1448x2048 JPEG from the 722x1024 native
part; (2) several pages exceed the production trace bound; (3) repeated tile
passes must be separated by the latest clear boundary; and (4) some large
spreads have genuine source/target dimension and partial-edge differences.
The probe intentionally does not call production `capture_page()`, so it does
not prove whether the production original-JPEG path was invoked or why p.1
changed from the earlier JPEG result. Production changes should first add the
same absolute-counter/segment evidence and verify the original-response
selection path, without relaxing dimension or partial-edge fail-closed rules.

Live output was metadata-only in a temporary directory; no repository image
fixtures, cookies, tokens, or credentials were saved. A full 20-page native
run remains unresolved because the existing native source-crop observation can
retain very large canvas snapshots; this is a probe resource limitation, not
a production behavior change.

### 20.13 Purchased p.1 original-JPEG A/B investigation (2026-09-30)

This investigation uses
`poc/bookwalker/diagnose_bookwalker_original_jpeg_ab.py`. The script calls the
production `BookWalkerAdapter` methods, wraps selection/materialization/matcher
calls read-only, and adds a bounded independent draw trace so older revisions
can be compared with the current trace fields. It resets the persisted viewer
position to p.1 before each observation. It writes only redacted metadata;
candidate query strings, cookies, credentials, and image bodies are not saved.
Production `adapter.py`, `original_capture.py`, and `native_capture.py` were
not changed by this investigation.

#### Reproduced facts

- The latest `main` authority for this run was `ae3f7df` (`Add BookWalker
  original JPEG A/B diagnostic`). Production CLI was run with the requested
  product URL, `direct`, `BOOKWALKER_CAPTURE_MODE=native`, the shared Crawler
  Chrome/CDP/profile, and `--max-pages 1`. The intentional stop raises the
  existing `MaxPagesExceededError` after saving p.1.
- Six fresh-page current-main CLI runs all saved PNG p.1 artifacts. Five
  returned `native_png` at `722x1024`, 1,383,320 bytes, SHA-256
  `b3a388bf46c2aee65291d7f568f4677033afdbd74cc8ebfcf74db3b3c5c5d3ef`.
  One run used the existing rendered-canvas fallback and saved `666x944` PNG;
  it was still p.1 (`1/314`). This is a separate initial-frame native-capture
  availability race, not a JPEG match.
- On successful native p.1 capture, the visible renderer canvas is
  `1904x944`. The selected native call is one renderer draw from an
  `HTMLCanvasElement` of `722x1024`; `sourceRect=721.5x1024`,
  `destination=666x942`, identity transform, alpha 1, `source-over`, and
  `filter=none`. The materialized native PNG is `722x1024`.
- The independent trace shows the same chain in every compared revision:
  `ImageBitmap 1443x2048 -> HTMLCanvasElement 722x1024 -> renderer`. The
  intermediate canvas receives the full ImageBitmap with destination
  `722x1024`; the renderer then crops/scales that canvas into `666x942`.
- The current production original matcher receives native dimensions
  `722x1024`. Its p.1 stages are: candidate pool `7`, dimension matches `0`,
  signature matches `0`, unique matches `0`, returned JPEG `none`. The
  purchased shadow has the same candidate pool and also stops at dimension
  matching.
- The redacted p.1 JPEG candidate pool was identical across all compared
  revisions: 7 candidates, all from `bw-bv-epubs.bookwalker.jp`, with matching
  paths, sequences, dimensions, byte sizes, and SHA-256 values. The relevant
  full-resolution candidates included `p-cover.xhtml` at `1443x2048`,
  567,074 bytes, SHA-256
  `4618b01fd0b726f88e1632d0c27f8888202fffcb26d68d45971b90ad662ba918`, and
  `p-fmatter-001.xhtml` at `1448x2048`, 656,033 bytes, SHA-256
  `4dbc98638f1d8b5fcbbc2f59a4e7761a5b9af48142efc83e675b87c7229e061f`.

#### Revision comparison

| revision | production p.1 result in current viewer state | native source | matcher split |
| --- | --- | --- | --- |
| `c118464` | PNG in the new run | `HTMLCanvasElement 722x1024` | `0` dimension / `0` signature |
| `8c84b5a` | PNG | `HTMLCanvasElement 722x1024` | `0` dimension / `0` signature |
| `a1bd5d9` | PNG | `HTMLCanvasElement 722x1024` | `0` dimension / `0` signature |
| `6331eed` | PNG | `HTMLCanvasElement 722x1024` | `0` dimension / `0` signature |
| latest `main` (`ae3f7df`) | PNG | `HTMLCanvasElement 722x1024` | `0` dimension / `0` signature |

The selected native call list, renderer geometry, candidate bytes, and
matcher decision were stable across three diagnostic p.1 observations for
each revision. The current CLI repeat additionally exposed one native-capture
fallback among six runs; the successful native observations remained the same.

Static diff from `8c84b5a` to latest `main` found no change in
`native_capture.py`. The original matcher in `adapter.py` remains the same
dimension-plus-64x64-signature authority. `a1bd5d9` adds purchased shadow
diagnostics after the ordinary matcher fails, and `6331eed` bounds that shadow
matching; neither changes a successful ordinary JPEG return or native source
selection. `3f4a564` adds the separate transform probe only.

#### Root cause

This is not a Phase P1 code regression from `8c84b5a` to latest `main`:
`8c84b5a` itself produces PNG for p.1 under the current viewer state, and the
same intermediate-canvas chain is present there. The current production path
selects the final visible native draw source, not the upstream full-resolution
ImageBitmap. The existing matcher therefore correctly fails closed at the
dimension stage (`722x1024` versus the full-resolution JPEG candidates such as
`1443x2048`/`1448x2048`). No unconditional dimension relaxation is justified.

The earlier live note for `c118464` reported an original-JPEG first artifact
at `1/349`. Re-running that same code against the current target now observes
`1/314`, the intermediate-canvas chain, and PNG. The historical note does not
retain the exact URL or JPEG body, so the old byte-level JPEG result cannot be
replayed or compared directly. The evidence supports a viewer/content
delivery change between the historical run and the current run, rather than a
production source-selection change in the Phase P1 commits.

#### Regression classification

Primary classification: **VIEWER_BEHAVIOR_CHANGE**. The same pre-P1 code
(`c118464`) is PNG under the current viewer response/render chain, while the
historical live note recorded a JPEG first artifact. Secondary operational
finding: **INITIAL_FRAME_RACE** is present for native availability only (one
of six current CLI attempts used the rendered-canvas PNG fallback); it does
not explain the successful native `722x1024` versus JPEG-candidate mismatch.

This is not `CONFIRMED_PHASE_P1_REGRESSION`: `8c84b5a` is PNG in the current
environment. It is also not evidence that the current JPEG candidate bytes
changed; those bytes were identical across the revision A/B runs.

#### Unresolved points

- The exact historical `c118464` live-run URL, response set, and original JPEG
  body were not stored, so the historical `1/349` artifact cannot be matched
  byte-for-byte against today’s `1/314` response set.
- The server/viewer reason for the change from the historical full-resolution
  JPEG-matching state to the current intermediate-canvas state is not exposed
  by the repository or the redacted browser observations.
- The one current native-capture fallback should be investigated separately if
  native-path stability becomes a requirement; it is not a reason to loosen
  original-JPEG matching.

#### Historical recommended minimal fix (superseded)

This proposal predates the current native lossless-WebP fallback described
above; its PNG-only priority is retained only as historical context.

Keep the capture priority unchanged:

```text
verified original JPEG
    -> verified lossless reconstruction
    -> native PNG
    -> rendered canvas
```

If a future production fix is needed, add a purchased-viewer-specific
original-JPEG authority that can move from the selected intermediate canvas
to its upstream `ImageBitmap` only after proving, for the exact visible page,
candidate identity, pixel equality, source-to-canvas transformation, and
page geometry. A full-resolution candidate must not be returned merely because
its dimensions are related to `722x1024`; otherwise the current fail-closed
PNG path remains correct. The new proof must run after the existing ordinary
original-JPEG path, so verified trial pages, trial covers, and purchased
direct-original covers keep their existing JPEG path unchanged. Unsupported,
ambiguous, or geometry-mismatched cases must continue to native PNG; no
lossless reconstruction should be used as a substitute for an unverified
original JPEG.

### 20.14 Phase P1 completed-segment production trace (2026-10-01)

Production now uses the clear-bounded completed-segment trace described in
20.11. The previous global 5,000-operation list and global overflow rejection
are no longer production authorities. A monotonic `nextOperationIndex` is
assigned to observed operations; each source canvas keeps a bounded active
segment after its latest exact full-canvas `clearRect`, and an
`HTMLCanvasElement` renderer draw freezes that segment into a completed
mapping. The selected native draw carries `mappingId`,
`traceOperationIndex`, and `sourceCanvasId`, so Python selects the exact frozen
record rather than inferring a mapping from dimensions or a later prefetch.

The active-segment bound is eight canvases and 16,384 tile records per segment.
Completed mappings are bounded to 12 records and 20,000 retained tile records;
evicted records are unavailable and are never reconstructed. Unsafe writes
(`putImageData`, partial clear, content-changing fill, non-ImageBitmap draw,
transform changes, alpha/composite/filter changes) are summarized in counters
and types, then rejected. A pure renderer destination scale is accepted only
for a full source rectangle, identity/source-over/alpha-1/filter-none, positive
destination dimensions, and an in-bounds renderer target. Crop geometry,
partial-edge source/target dimensions, and unsupported p.1 intermediate-canvas
geometry remain native-PNG fallback cases.

The Phase P1 order is unchanged: the existing byte-preserving original JPEG
matcher runs first; only when it fails does the purchased evaluation run. Phase
P1 live verification succeeded for ordinary 960x1280 pages: 1200/1200 tiles,
completed mapping proven, one exact raw JPEG candidate, coefficient mismatch
0, equal quantization tables, browser full-resolution pixel exactness, and
successful two-part spread validation. p.1 and large/partial-edge geometry
continue to fail closed to PNG.

Phase P2 adds opt-in reconstructed JPEG output through the BookWalker-local
`BOOKWALKER_LOSSLESS_JPEG_OUTPUT` switch. The default is OFF, preserving the
P1 shadow-only behavior. When ON, the priority is:

```text
verified original JPEG
    -> verified lossless reconstructed JPEG
    -> verified native lossless WebP derived from native PNG
    -> native PNG
    -> rendered canvas PNG
```

The reconstructed bytes are returned directly from `reconstruct_lossless_jpeg`
as `.jpg`; they are not called original JPEG and are not re-encoded in Pillow.
The output gate requires the completed-segment proof, no overflow/eviction,
unique full-resolution raw match, strict supported JPEG layout, exact
coefficients and quantization tables, browser pixel exactness, and matching
native dimensions. Spread output is all-or-none: if one part is not ready, no
reconstructed JPEG is returned; the later native fallback is either all WebP
or the original all-PNG tuple.
Trial original JPEG, trial cover, and purchased direct-original JPEG remain
first-priority byte-preserving paths and do not invoke reconstruction. p.1,
crop, partial-edge, overflow, unavailable mapping, and other unsupported
geometry remain PNG fallback cases. `BOOKWALKER_CAPTURE_MODE=canvas` bypasses
the entire native/original/lossless path and continues to use rendered-canvas
fallback.

P2 debug metadata keeps the compatibility key `lossless_shadow` and adds
`output_enabled` and `output_used`. The native fallback now performs one
site-local, all-or-none lossless WebP conversion after every JPEG path fails:
`bookwalker_capture.returned_path` can be `native_lossless_webp` when the
Pillow lossless/exact WebP round-trip has matching dimensions and RGBA bytes;
otherwise the original native PNG tuple is retained as `native_png`.
The PNG bytes remain the proof input. `native_webp` records only bounded
numeric/enum metadata (reason, timing, PNG/WebP sizes and ratio); no image
bytes are stored. JPEG routes, rendered-canvas mode, strict UNKNOWN behavior,
and spread all-or-none semantics remain unchanged. High-precision PNG modes
such as `I;16` are retained as PNG rather than reduced to RGBA8.
Reconstructed bytes, base64, and raw candidates are never stored in debug or
manifest metadata.

### Current native PNG lossless-WebP fallback (2026-11-11)

After all original/direct/reconstructed JPEG paths fail, the existing verified
native PNG tuple is retained as the proof input. `capture_page()` performs no
additional browser read, candidate match, or retry. After the existing final
proof and geometry cleanup, a small adapter-local Pillow helper attempts an
all-or-none conversion using `lossless=True`, `exact=True`, `method=4`, and
`quality=80`. It reopens the WebP and requires identical dimensions and exact
decoded RGBA bytes. Any codec, decode, high-precision PNG (IHDR bit depth > 8),
or pixel-verification failure returns the original PNG tuple unchanged. JPEG
returns, rendered-canvas mode, strict UNKNOWN, and mixed JPEG/PNG tuples are
not converted.

The helper records only fixed reasons plus bounded timing and size/ratio
metrics under `native_webp`; successful output uses
`returned_path=native_lossless_webp`, while failure remains
`returned_path=native_png`. The actual helper was measured with Pillow 12.3.0
and libwebp 1.6.0 over three existing 960x1280 PNGs (read-only):
1,493,296 -> 918,000 bytes / 507.85 ms,
960,161 -> 527,020 bytes / 340.58 ms, and
1,190,108 -> 688,742 bytes / 358.92 ms. All decoded RGBA comparisons were
zero-difference; ratios were 0.614748, 0.548887, and 0.578722. Timings include
encode, decode, and verification, with the first sample including cold-start
cost. This is a local codec measurement, not live-site evidence; no experiment
image or archive is stored.

`scripts/prepare_recrawl.py` treats `.webp` as a known BookWalker fallback.
The existing five-page tail exception remains PNG-only. Core runner,
manifest, and ZIP packaging already accept `.webp`; no schema or CLI setting
was added.

### Final native WebP validation (2026-11-11)

The final affected validation used the absolute root virtual environment and
absolute worktree `PYTHONPATH`, with the short OS temporary directory
`C:/Users/kensu/AppData/Local/Temp/bww-adaaf1` as `--basetemp`. The 12-file
command was run from
`C:/Users/kensu/projects/screenshot_crawler_starter/.worktrees/bookwalker-jpeg-fallback-20261110`:

```text
$env:PYTHONPATH='C:/Users/kensu/projects/screenshot_crawler_starter/.worktrees/bookwalker-jpeg-fallback-20261110/src'
C:/Users/kensu/projects/screenshot_crawler_starter/.venv/Scripts/python.exe -m pytest -q
tests/unit/test_bookwalker_adapter.py
tests/unit/test_bookwalker_original_capture.py
tests/unit/test_bookwalker_native_capture.py
tests/unit/test_bookwalker_native_source.py
tests/unit/test_bookwalker_purchased_mapping.py
tests/unit/test_bookwalker_lossless_jpeg.py
tests/unit/test_bookwalker_terminal_match.py
tests/integration/test_bookwalker_adapter_browser.py
tests/integration/test_bookwalker_original_capture_browser.py
tests/unit/test_core_features.py
tests/unit/test_packaging.py
tests/unit/test_prepare_recrawl.py
--basetemp C:/Users/kensu/AppData/Local/Temp/bww-adaaf1
```

It passed with `686 passed, 0 skipped, 1554 warnings` in 131.58 seconds.
The warnings are pytest-asyncio and Pillow deprecations (including the new
high-precision PNG fixture's I-mode save warning), plus a benign pytest-cache
`WinError 183`; they are not all pre-existing warnings.
The raw PowerShell-encoded log is `.tmp/final-lead-webp-20261111.log`; the
readable transcript is `.tmp/final-lead-webp-20261111.utf8.log`. The earlier
long-title packaging error is not treated as a known product failure: all
packaging tests passed with the short OS temporary path, so it was a test
environment/path-length constraint. The independent durable
BookWalker-helper-to-Runner-to-manifest-to-ZIP test
`tests/unit/test_core_features.py::test_bookwalker_native_webp_flows_through_manifest_and_zip`
passed separately with `1 passed, 11 warnings` in 0.63 seconds; its raw log is
`.tmp/final-lead-webp-e2e-20261111.log`.

The final collection contained 687 unique tests with zero skips; collection
output is `.tmp/final-lead-webp-collection-20261111.log`. The validated
adapter source SHA-256 is
`bfc35ad56db5be33b701e0b491a6ea0a2ac23b1656e8e9392f66addbb6961404`.
Ruff, compile checks, diff checks, and ZIP integrity checks passed in the
final validation. Full-repository/Research suites were not run because this
is a site-local output-format change with no Core production change; no new
live/CDP run was needed. The same branch can be rolled back as one change to
baseline `60296d7`.

The actual helper measurement remains limited to three existing 960x1280 PNGs
with Pillow 12.3.0/libwebp 1.6.0: encoded sizes were 61.475%, 54.889%, and
57.872% of PNG (39--45% reduction), with total encode/decode/RGBA-verification
times of 507.85, 340.58, and 358.92 ms. This is local codec evidence only;
PNG inputs with IHDR bit depth over 8 remain PNG.

### 20.15 Phase P2 live verification (2026-10-01)

Using the shared Crawler Chrome/CDP session, the target purchased work was
crawled with `BOOKWALKER_CAPTURE_MODE=native`,
`BOOKWALKER_LOSSLESS_JPEG_OUTPUT=1`, `direct`, and `--max-pages 20` into a
new output directory. All 20 saved artifacts were `.jpg` with
`returned_path=reconstructed_jpeg`, `spread_ready=true`,
`output_enabled=true`, and `output_used=true`. The ordinary 960x1280 parts
reported 1200/1200 tiles, completed-segment mapping provenance, one exact raw
JPEG match, coefficient mismatch 0, equal quantization tables, and browser
pixel comparison `differing_pixel_count=0`, `max_channel_difference=0`.

A separate switch-OFF run produced native PNG artifacts. Two page/part
identities overlapped between the runs and were compared after browser decode:

| page/part | reconstructed JPEG | native PNG | byte reduction | pixel diff |
| --- | ---: | ---: | ---: | ---: |
| `41/314` part 1 | 254,718 bytes | 596,941 bytes | 57.33% | 0 pixels |
| `41/314` part 2 | 282,138 bytes | 644,745 bytes | 56.24% | 0 pixels |

Both compared artifacts were 960x1280 and had maximum channel difference 0.
The CLI intentionally raised the existing `MaxPagesExceededError` after the
requested page limit; artifacts and manifests were saved before that terminal
guard. The switch-OFF run retained the P1 native PNG behavior. No repository
image fixture, cookie, token, credential, JPEG byte stream, or base64 payload
was added.

### 20.16 Phase P3 default output and performance instrumentation (2026-10-01)

Phase P3 promotes verified lossless reconstructed JPEG output to the production
default. The BookWalker-local switch is now enabled when
`BOOKWALKER_LOSSLESS_JPEG_OUTPUT` is unset. Explicit `1`, `true`, `yes`, and
`on` also enable output; explicit `0`, `false`, `no`, and `off` are the kill
switch and restore native PNG for purchased reconstruction. Invalid explicit
values fail fast in the adapter. The existing original-JPEG matcher remains
first priority, including trial pages, trial covers, and purchased
direct-original covers; those paths return the original candidate bytes without
calling reconstruction.

The P2 proof gate is unchanged: completed-segment mapping must be proven and
complete, with no overflow or eviction, one unique exact raw JPEG candidate,
supported strict-MCU JPEG structure, exact coefficients and quantization
tables, matching native dimensions, and browser full-resolution pixel exactness.
Spread output remains all-or-none. p.1 geometry, crop, partial MCU edges,
unsupported JPEG layouts, incomplete mappings, and other unsafe cases remain
native PNG fallback. Canvas mode bypasses purchased reconstruction and keeps
the rendered-canvas fallback.

P3 adds observability-only timing metadata at capture, part, evaluation, and
lossless reconstruction levels. It records mapping analysis, ImageBitmap and
candidate signatures, raw and final browser comparisons, native materialization,
coefficient array copy/rearrangement, DCT reads/writes/readback, coefficient
verification, and total elapsed time. Timing does not affect proof, retry,
timeout, navigation, or output selection. JPEG bytes are not stored in debug or
manifest metadata; only the reconstructed size and SHA-256 fingerprint remain
available for diagnosis.

The P3 live benchmark used the shared Chrome/CDP session with the target URL,
default environment (no `BOOKWALKER_LOSSLESS_JPEG_OUTPUT` override), native
capture, direct access, a fresh output directory, and `--max-pages 20`. The
existing terminal `MaxPagesExceededError` was raised after the 20 artifacts and
manifest had been saved. All 20 artifacts were 960x1280 reconstructed JPEGs,
with `returned_path=reconstructed_jpeg`, `output_enabled=true`,
`output_used=true`, and browser pixel differences of zero. Every saved page was
a two-part spread, so this run has no single-part comparison.

Timing summary for the 20 successful pages / 40 successful parts follows. The
values are milliseconds; p90 uses the nearest observed sample.

| measurement | count | median | p90 | max |
| --- | ---: | ---: | ---: | ---: |
| evaluation total | 20 | 2472.13 | 4641.69 | 4835.17 |
| native materialization | 20 | 115.62 | 134.57 | 199.81 |
| mapping analysis | 40 | 52.36 | 62.05 | 86.30 |
| signatures (ImageBitmap + candidates) | 40 | 3.63 | 4.93 | 61.51 |
| raw full-resolution comparison | 40 | 60.28 | 68.70 | 98.96 |
| lossless reconstruction | 40 | 134.50 | 241.84 | 313.63 |
| source DCT read | 40 | 15.12 | 27.37 | 27.72 |
| coefficient array copy | 40 | 21.04 | 35.41 | 47.86 |
| coefficient rearrange | 40 | 4.82 | 7.34 | 10.76 |
| JPEG DCT write | 40 | 27.29 | 30.67 | 61.28 |
| output DCT readback | 40 | 13.46 | 17.31 | 25.32 |
| coefficient readback compare | 40 | 27.01 | 31.86 | 57.87 |
| final browser pixel comparison | 40 | 136.94 | 174.35 | 290.47 |

The two-part capture total was median 3329.85 ms, p90 5614.69 ms, and max
5721.48 ms. The coefficient rearrangement median was 3.81% of the per-part
lossless reconstruction `total_ms` (median of per-part ratios), so the image
reordering loop is not the main measured cost. By median, the requested cost
ranking is final browser pixel comparison (136.94 ms), raw full-resolution
candidate comparison (60.28 ms), combined source-DCT read plus JPEG write and
output-DCT readback (approximately 55.87 ms from the component medians), then
coefficient readback comparison (27.01 ms). These are observations only;
removing or weakening any proof step is deferred to P4.

P4 optimization candidates are therefore the repeated browser full-resolution
comparisons and DCT/file-I/O path, subject to preserving the raw match proof,
coefficient readback validation, and final browser pixel exactness. No such
optimization is included in P3.

The P3 timing table above used artifact rows directly. Because the Runner
copies the same spread-level capture metadata onto both part artifacts, its
`20 successful pages / 40 successful parts` labels were artifact-level counts,
not logical capture counts. The corrected P4-1 analysis below deduplicates by
logical page identity, part count, and identical capture timing metadata.

### 20.17 Phase P4-1 performance accounting (2026-10-01)

P4-1 adds observability only. It does not change the output priority, default
JPEG behavior, proof gate, full-resolution comparisons, coefficient readback,
retry, timeout, or reconstruction algorithm. The trace fetch is timed around
the existing `page.evaluate(() => window.__bookwalkerTransformTrace || null)`;
this wall-clock value includes browser-side object serialization and the
Playwright/CDP transfer into Python. Small bounded trace counts are recorded,
but the trace representation itself is unchanged.

The fresh default-ON live run used the shared Crawler Chrome/CDP session,
native capture, direct access, the target purchased URL, and `--max-pages 20`.
The existing `MaxPagesExceededError` occurred after artifacts and manifest
were saved. Corrected counts are:

```text
20 artifacts
10 logical captures
20 logical parts
10 two-part spreads
```

All 20 artifacts were reconstructed JPEGs for the ordinary 960x1280 pages,
with `returned_path=reconstructed_jpeg`, `output_enabled=true`,
`output_used=true`, and native browser pixel difference zero. The corrected
capture/part timing summary is below; values are milliseconds and p90 is the
nearest observed sample.

| measurement | count | median | p90 | max |
| --- | ---: | ---: | ---: | ---: |
| capture total | 10 | 3747.36 | 5934.02 | 7233.31 |
| lossless evaluation total | 10 | 2863.34 | 4356.70 | 5108.71 |
| trace fetch | 10 | 1757.11 | 3276.00 | 4171.84 |
| measured component total | 10 | 2860.39 | 4353.31 | 5106.08 |
| evaluation unaccounted | 10 | 3.61 | 4.85 | 5.18 |
| capture unaccounted | 10 | 70.40 | 82.60 | 166.17 |
| native materialization | 10 | 114.79 | 136.84 | 138.94 |
| original JPEG matching | 10 | 625.50 | 999.12 | 2600.13 |
| mapping analysis | 20 | 88.34 | 123.73 | 147.47 |
| signatures | 20 | 3.83 | 5.04 | 55.63 |
| raw full-resolution comparison | 20 | 65.76 | 106.56 | 174.85 |
| lossless reconstruction | 20 | 175.88 | 329.62 | 411.24 |
| final browser pixel comparison | 20 | 157.70 | 213.56 | 261.19 |

The reconstruction/file timing breakdown was:

| measurement | median | p90 | max |
| --- | ---: | ---: | ---: |
| source tempfile write | 1.21 | 1.67 | 2.32 |
| source DCT read | 18.45 | 26.46 | 70.42 |
| coefficient array copy | 24.32 | 31.55 | 38.68 |
| coefficient rearrange | 7.97 | 11.05 | 13.65 |
| JPEG DCT write | 35.98 | 49.68 | 74.95 |
| output JPEG file read | 9.04 | 35.12 | 78.26 |
| readback tempfile write | 0.95 | 1.12 | 1.45 |
| output DCT readback | 16.52 | 27.51 | 45.61 |
| coefficient readback compare | 34.80 | 45.64 | 64.37 |

The trace payload was typically three completed mappings and 3,600 completed
tile records. The observed rows were:

| completed mappings | completed tile records | captures | trace fetch range |
| ---: | ---: | ---: | ---: |
| 3 | 3,600 | 8 | 1552.44–1940.31 ms |
| 5 | 6,000 | 1 | 3276.00 ms |
| 7 | 8,400 | 1 | 4171.84 ms |

This small sample shows a clear directional relationship between retained
trace size and fetch time: the 3,600-tile rows were around 1.6–1.9 seconds,
while 6,000 and 8,400 tiles took 3.3 and 4.2 seconds. The evaluation gap is
now only 3.61 ms median after accounting for trace fetch; therefore trace
fetch is the explanation for the P3 unmeasured evaluation time and is the
dominant evaluation cost. It is also much heavier than final browser pixel
comparison (1757.11 ms versus 157.70 ms median). Coefficient rearrangement
remains small: 7.97 ms median and 4.91% median of per-part reconstruction
`total_ms`.

The largest measured stage medians were trace fetch (1757.11 ms), original
JPEG matching at capture level (625.50 ms), lossless reconstruction (175.88
ms), final browser pixel comparison (157.70 ms), and native materialization
(114.79 ms). Original matching is outside evaluation and is reported
separately; within evaluation, trace fetch is followed by lossless
reconstruction, final browser comparison, mapping analysis (88.34 ms), and
raw full-resolution comparison (65.76 ms).

P4-2 candidates, not implemented here:

- Return only the completed mapping record(s) referenced by the selected draw
  call from browser JavaScript, instead of transferring the entire transform
  trace. Preserve the same mapping provenance, overflow/eviction state, and
  fail-closed behavior.
- If that remains necessary, use compact numeric tile arrays for the selected
  mapping and reconstruct the existing mapping contract in Python; compare
  payload size and validation cost before adopting it.
- Keep full pixel exactness while investigating browser-side decode/hash or
  cached comparison strategies; a 64x64 signature cannot replace either full
  resolution proof.
- Keep output DCT reread, coefficient mismatch validation, and quantization
  table equality until a separate proof of equivalent writer guarantees is
  completed.

### 20.18 Phase P4-2 selected completed mapping transfer (2026-10-01)

P4-2 changes only the production transform-trace fetch. The browser still
retains the same bounded `activeSegments` and `completedMappings` stores with
the same active-segment and completed-mapping limits, eviction counters,
overflow metadata, unsafe-operation metadata, and `mappingId` assignment.
The adapter now passes the deduplicated exact `mappingId` values from the
selected native renderer draws to a BookWalker-local browser helper. The
helper filters `completedMappings` with `filter()` and returns every matching
record, never only the first match. It returns the selected records plus
integer summaries for retained completed/active trace size, dropped counts,
requested IDs, returned mappings/tiles, and missing IDs. The full trace is no
longer returned to Python on the production reconstruction path.

When a selected draw has no `mappingId`, the adapter does not fetch the full
trace or guess from dimensions, canvas size, tile count, or source geometry.
It fails closed and the existing all-or-none native-PNG spread fallback is
used. A missing or evicted requested ID is passed as an empty selected
mapping set to the existing Python validator, which keeps
`completed_mapping_evicted=true` and cannot reconstruct. Duplicate completed
records are all returned so the existing `len(matches) != 1` validator check
continues to reject ambiguity. Python remains responsible for renderer
geometry, unsafe metadata, tile bounds/coverage, bijection, operation order,
mapping hash, JPEG coefficient/quantization validation, and final full-size
pixel equality.

The selected-only path is reported as
`trace_fetch_mode=selected_completed_mappings`. The P4-1 compatibility keys
`trace_completed_mapping_count`, `trace_completed_tile_record_count`,
`trace_active_segment_count`, `trace_active_tile_record_count`,
`trace_dropped_completed_mapping_count`, and
`trace_dropped_active_segment_count` continue to describe the retained
browser trace, not the selected return payload. Additional keys are
`trace_requested_mapping_count`, `trace_returned_mapping_count`,
`trace_returned_tile_record_count`, and `trace_missing_mapping_count`.
`trace_fetch_ms` still measures the complete selected browser evaluate,
serialization, Playwright/CDP transfer, and Python materialization wall
clock, so it remains comparable with P4-1.

The parity unit test compares the full-trace and selected-record analyzer
results for the same completed mapping, including status/reason, provenance,
mapping ID/hash, source/destination/tile dimensions, ImageBitmap identity,
segment metadata, and unsafe metadata. Browser-backed fixtures cover
unrelated-record exclusion, two-part `mapping-A`/`mapping-B` selection,
duplicate exposure, missing IDs, and the existing large post-render prefetch
completed-segment freeze.

The fresh default-ON live run used the shared Crawler Chrome/CDP session,
native capture, direct access, the P4-1 target URL, and a new
`output/bookwalker-p4-2-selected-trace` directory. As in P4-1, the CLI raised
the existing `MaxPagesExceededError` after saving the requested 20 artifacts
and the manifest. Corrected counts are:

```text
20 artifacts
10 logical captures
20 logical parts
10 two-part spreads
```

All 20 artifacts were reconstructed `.jpg` files. Across all 20 logical
parts (the spread shadow is copied to both artifact rows, so the artifact
metadata check visits 40 part rows), `output_enabled=true`, `output_used=true`, `mapping_proven=true`,
`raw_jpeg_exact=true`, `coefficient_exact=true`,
`quantization_tables_equal=true`, `native_pixel_exact=true`, and
`differing_pixel_count=0`. All rows reported
`trace_fetch_mode=selected_completed_mappings`, two requested and two
returned mappings, 2,400 returned tile records, and zero missing mappings.
The retained trace was a median of 3 mappings/3,600 tiles, with a p90/max of
7 mappings/8,400 tiles; this is distinct from the selected returned payload.

| measurement | count | median | p90 | max |
| --- | ---: | ---: | ---: | ---: |
| capture total | 10 | 2396.72 | 2443.55 | 4122.33 |
| lossless evaluation total | 10 | 1641.07 | 1702.73 | 1920.20 |
| selected trace fetch | 10 | 846.05 | 929.63 | 933.12 |
| native materialization | 10 | 102.53 | 124.20 | 167.32 |
| original JPEG matching | 10 | 576.24 | 613.87 | 1961.46 |
| mapping analysis | 20 | 49.61 | 55.64 | 120.78 |
| raw full-resolution comparison | 20 | 57.27 | 67.35 | 75.96 |
| lossless reconstruction | 20 | 133.12 | 177.24 | 270.98 |
| final browser pixel comparison | 20 | 127.41 | 146.84 | 170.49 |

P4-1 to P4-2 median comparison:

| measurement | P4-1 | P4-2 | absolute reduction | reduction |
| --- | ---: | ---: | ---: | ---: |
| trace fetch | 1757.11 ms | 846.05 ms | 911.06 ms | 51.85% |
| lossless evaluation total | 2863.34 ms | 1641.07 ms | 1222.27 ms | 42.69% |
| capture total | 3747.36 ms | 2396.72 ms | 1350.64 ms | 36.04% |

The new measured cost ranking is selected trace fetch (846.05 ms), original
JPEG matching (576.24 ms), lossless reconstruction (133.12 ms), final
browser pixel comparison (127.41 ms), native materialization (102.53 ms),
raw full-resolution comparison (57.27 ms), and mapping analysis (49.61 ms).
Original matching remains outside lossless evaluation and its three attempts
with the 150 ms retry wait were not changed. Full-resolution comparisons,
coefficient readback, quantization equality, and all proof gates remain in
place.

P4-3 candidates, not implemented here, are original-JPEG matching, any
careful full-resolution comparison optimization, and bounded mapping-validator
cost reduction such as replacing repeated duplicate counting with `Counter`.
If selected mapping transfer remains material after more representative
measurements, compact numeric tile transport is a separate contract change;
it was intentionally not included in P4-2.

### 20.19 Phase P4-3 compact completed-mapping transport (2026-10-01)

P4-3 keeps the P4-2 exact `mappingId` selection and changes only the
browser-to-Python representation of the selected completed mappings. The
BookWalker browser helper now returns
`transportVersion=1` and `compactMappings`, never the rich tile objects. Each
mapping stores scalar proof metadata once, deduplicated source/target/
transform/composite/filter tables, and numeric-heavy 15-field tile rows.
Unknown strings and malformed values are not replaced with safe defaults; the
browser returns a transport error marker and the Python path falls back to
native PNG when strict decoding fails. Python
`decode_compact_completed_mappings()` accepts version 1 only, validates table
and array shape/indexes/types, rebuilds the existing rich
`completedMappings` contract, and then calls the unchanged proof authority
`analyze_purchased_mapping()`.

Retained browser trace storage is unchanged: active/completed bounds,
eviction, overflow, unsafe metadata, and `mappingId` semantics remain in
`_DRAW_TRACE_SCRIPT`. The retained summary compatibility keys still describe
the full bounded browser store. The selected-payload keys still describe
requested/returned/missing mappings and tile records. New compact table
summary keys report the selected source, target, transform, composite, and
filter table counts. The production mode is
`trace_fetch_mode=selected_completed_mappings_compact_v1`; `trace_fetch_ms`
still covers browser compact construction, serialization, transfer, and
Playwright/Python payload materialization, while `trace_decode_ms` covers
only strict Python reconstruction of the rich contract.

The completed-mapping validator now uses `Counter` for source and destination
position duplicate counts. The duplicate semantics are unchanged: no
duplicate is zero, one repeated position is one duplicate, and a position
appearing three times contributes two duplicates. Renderer geometry, unsafe
operation, clear-boundary, source/target identity, bijection, operation-order,
mapping-hash, coefficient, quantization-table, raw full-resolution, and final
browser pixel proof gates remain Python-side and unchanged.

The proof parity tests compare rich and compact-decoded records for status,
reason, debug provenance, mapping hash and dimensions, ImageBitmap/source and
renderer identities, segment metadata, unsafe metadata, and the complete
`PurchasedMapping` contract. Browser-backed tests cover unrelated mapping
exclusion, two-part `mapping-A`/`mapping-B` ordering and proof, duplicate
record exposure, missing IDs, compact payload shape, and the large
post-render prefetch completed-segment freeze. Strict decoder fixtures cover
unknown versions, malformed arrays/tables/indexes, and impossible types;
malformed/unsafe rich mapping cases retain identical rejection behavior after
compact decode.

The fresh default-ON live run used the shared Crawler Chrome/CDP session,
native capture, direct access, the P4 URL, and a new
`output/bookwalker-p4-3-compact-trace` directory. The CLI raised the existing
`MaxPagesExceededError` after saving the requested 20 artifacts and manifest.
Corrected counts are:

```text
20 artifacts
10 logical captures
20 logical parts
10 two-part spreads
```

The first two artifact rows (one logical spread) had no selected renderer
`mappingId` and correctly used native PNG fallback. The other 18 ordinary
960x1280 parts returned reconstructed JPEGs. For those successful parts,
`output_enabled=true`, `output_used=true`, `mapping_proven=true`,
`raw_jpeg_exact=true`, `coefficient_exact=true`,
`quantization_tables_equal=true`, `native_pixel_exact=true`, and
`differing_pixel_count=0`. No compact decode failure occurred on the selected
reconstruction path. Evaluation `unaccounted_ms` was 1.71 ms median.

The P4-3 timing summary is below; values are milliseconds. Mapping analysis
has 18 successful lossless parts because the initial mapping-ID-unavailable
spread fails closed before analysis.

| measurement | count | median | p90 | max |
| --- | ---: | ---: | ---: | ---: |
| capture total | 10 | 1674.60 | 2085.74 | 2329.53 |
| lossless evaluation total | 10 | 890.38 | 991.80 | 1374.25 |
| compact trace fetch | 10 | 150.91 | 213.14 | 224.29 |
| trace decode | 10 | 10.33 | 28.63 | 84.06 |
| mapping analysis | 18 | 15.71 | 31.28 | 33.32 |

P4-2 to P4-3 median comparison:

| measurement | P4-2 | P4-3 | absolute reduction | reduction |
| --- | ---: | ---: | ---: | ---: |
| selected trace fetch | 846.05 ms | 150.91 ms | 695.14 ms | 82.16% |
| lossless evaluation total | 1641.07 ms | 890.38 ms | 750.69 ms | 45.74% |
| capture total | 2396.72 ms | 1674.60 ms | 722.12 ms | 30.12% |
| mapping analysis | 49.61 ms | 15.71 ms | 33.90 ms | 68.33% |

The selected compact payload was normally two mappings and 2,400 tile rows,
while the retained browser summary was a median three mappings/3,600 tiles
(p90 and max seven mappings/8,400 tiles). The selected compact tables were
two source, target, transform, composite, and filter entries per ordinary
two-part spread. No rich 2,400-tile payload is returned by the browser.

The new median cost ranking is original JPEG matching (581.46 ms), compact
trace fetch (150.91 ms), final browser pixel comparison (139.62 ms), lossless
reconstruction (134.51 ms), native materialization (111.35 ms), raw
full-resolution comparison (59.58 ms), mapping analysis (15.71 ms), and
strict compact decode (10.33 ms). Original matching still uses the existing
bounded attempts and 150 ms retry interval. P4-4 candidates are original JPEG
matching first, then final browser pixel comparison/native materialization,
raw full-resolution comparison, and further mapping-analysis investigation;
compact numeric transport is now implemented and is not a reason to change
the proof contract further.

### 20.20 Phase P4-4 original matcher event-driven retry (2026-10-02)

P4-4 changes only the BookWalker original-JPEG matcher scheduling and its
observability. The original-JPEG priority, native dimensions, browser 64x64
signature, unique candidate requirement, all-part spread requirement, and
byte-preserving return remain unchanged. The old negative path could perform
three scans separated by two blind 150 ms waits. The new path scans the
current candidate snapshot once, retries immediately if the candidate
generation changes during the scan, and otherwise waits only when an eligible
original-response task is still pending. The wait is bounded by the existing
150 ms budget and wakes on a new valid candidate or pending-task completion.
Task completion only removes that task from the wait condition; the matcher
continues waiting while another task from the initial pending set remains.
It returns negative after all initially observed tasks complete without a new
candidate, at timeout, or immediately when no pending work exists.

`_original_candidate_generation` is incremented only when a validated,
non-duplicate candidate is admitted to the bounded cache. An
`asyncio.Event` is used only as a wake-up optimization; the generation counter
is authoritative and is rechecked around event clearing to avoid a lost wake.
Negative decisions store the generation at which they were proven negative.
When a later response admits a candidate, the stale negative is discarded and
the same native decision key is evaluated again. Positive decisions still
resolve the recorded candidate hashes and fail closed if those candidates
were evicted.

The matcher now reports native-signature, candidate-signature, scan, retry
wait, and total timing, together with attempt/wait counts, pending work at
entry, candidate counts, and candidate generations. These values are
diagnostic only and do not select JPEG versus PNG or alter proof behavior.

The targeted unit coverage includes exact-match first priority, positive
decision reuse, mismatch and empty-cache immediate negatives, a later
candidate arriving after an earlier pending task completes without a
candidate, all-pending completion without a candidate, bounded timeout without
cancellation, generation changes during signature scanning, generation-safe
negative-cache invalidation, duplicate-generation suppression, and the
`fetch -> body store -> fulfill` route ordering. The existing purchased
mapping/lossless proof and browser-backed BookWalker integration tests remain
unchanged and pass.

The fresh purchased live run used the P4-3 URL, the shared Crawler Chrome/CDP
session, native capture, direct access, and a new
`output/bookwalker-p4-4-original-match-retry` directory. The first identical
attempt stopped before capture because the strict reader control did not
navigate to a viewer; the fresh retry reached the requested limit and saved
the manifest. The CLI raised the existing `MaxPagesExceededError` after 20
artifacts, as expected. Corrected counts are:

```text
20 artifacts
10 logical captures
20 logical parts
10 two-part spreads
```

All 20 artifacts returned `reconstructed_jpeg`. All 20 logical parts had
`mapping_proven=true`, `raw_jpeg_exact=true`, `coefficient_exact=true`,
`quantization_tables_equal=true`, `native_pixel_exact=true`, and
`differing_pixel_count=0`; output was enabled and used. The compact P4-3
mapping path, full-resolution comparisons, DCT reread, coefficient proof,
quantization-table proof, and all-or-none spread behavior therefore remain
intact.

The P4-4 purchased timing summary is below; values are milliseconds. Capture
and evaluation rows are deduplicated logical captures; original matcher
internal rows are also capture-level.

| measurement | count | median | p90 | max |
| --- | ---: | ---: | ---: | ---: |
| original JPEG matching | 10 | 308.27 | 387.72 | 2035.20 |
| original native signature | 10 | 205.17 | 285.79 | 294.29 |
| original candidate signature | 10 | 96.14 | 117.13 | 1749.22 |
| original match scan | 10 | 0.02 | 0.04 | 0.07 |
| original retry wait | 10 | 0.00 | 0.00 | 0.00 |
| lossless evaluation total | 10 | 898.70 | 1075.20 | 1426.87 |
| capture total | 10 | 1370.08 | 1577.07 | 3649.83 |

P4-3 to P4-4 median comparison:

| measurement | P4-3 | P4-4 | absolute reduction | reduction |
| --- | ---: | ---: | ---: | ---: |
| original JPEG matching | 581.46 ms | 308.27 ms | 273.19 ms | 46.98% |
| capture total | 1674.60 ms | 1370.08 ms | 304.52 ms | 18.18% |
| lossless evaluation total | 890.38 ms | 898.70 ms | -8.32 ms | -0.93% |

The live attempt distribution was `attempt_count=1: 9`, `2: 0`, `3: 1`;
`retry_wait_count=0: 10`, `1: 0`, `2: 0`. Pending response tasks at matcher
entry were zero for every deduplicated purchased capture. Candidate counts
were 23 median (30 p90, 32 max) at both start and end, and the corresponding
generation values were also 23 median (30 p90, 32 max). The one three-attempt
row admitted additional candidates while signature work was in progress and
was retried without sleeping; it did not use a blind timeout.

The retained-vs-selected P4-3 compact trace statistics remained unchanged in
this run: retained completed mappings were 3 median / 5 p90 / 7 max and
retained tiles were 3,600 median / 6,000 p90 / 8,400 max. Selected payloads
were two mappings and 2,400 tiles for every ordinary spread, with two source,
target, transform, composite, and filter table entries. The trace fetch was
145.48 ms median (232.66 p90, 260.86 max) and compact decode was 9.55 ms
median (11.36 p90, 13.79 max); evaluation unaccounted time was 2.04 ms
median. The resulting median cost ranking is original JPEG matching
(308.27 ms), final browser pixel comparison (149.03 ms), compact trace fetch
(145.48 ms), lossless reconstruction (130.82 ms), native materialization
(110.76 ms), raw full-resolution comparison (60.95 ms), mapping analysis
(16.48 ms), and compact decode (9.55 ms). The matcher internals show that
native and candidate signature generation, rather than retry sleep, now
dominate original matching.

The existing recorded trial viewer URL was also reused with automatic access
for an original-path regression. It produced one logical two-part spread and
two artifact rows at 960x1280. Both rows reported `returned_path=original_jpeg`,
`output_used=false`, `original_attempt_count=1`, and
`original_retry_wait_count=0`; no lossless shadow was attempted. The emitted
file SHA-256 matched its manifest fingerprint, preserving the candidate bytes
through the output path. The direct-access form of this viewer URL is not a
strict product entry, so the regression used the recorded viewer URL with
the adapter's existing automatic-entry behavior.

P4-5 candidates are the final browser full-resolution comparison and native
PNG materialization, followed by raw full-resolution comparison and possible
bulk native/candidate signature work. No timing threshold was added to CI;
behavior, counts, generation safety, byte preservation, and proof results are
the authorities.

### Phase 1 runtime pacing

BookWalkerのmanual crawlおよびBatch crawlはroot `crawler.yaml`のresolved `page_turn_delay_ms`を
CONTENT保存後、initial `go_next()`直前に1回だけ使う。Batch candidate間はPage close後に
`inter_candidate_delay_ms`を1回だけ使う。BookWalkerのexisting navigation retry、END判定、timeout budgetは
変更していない。Phase 2ではBookWalker adapterがshared AccessGuardへ接続され、
`bookwalker.jp`、`viewer.bookwalker.jp`、`viewer-epubs*.bookwalker.jp`、
`bw-bv-epubs.bookwalker.jp`等のrelevant hostだけの403/429をfatal stopとする。
explicit challengeとvisible CAPTCHAも共通stop reason/Batch JSONL metricsへ記録する。
site-specific signalのlive verificationは未実施で、grant-onlyは未実装である。

### 20.21 Phase P4-5 final reconstructed-JPEG pixel gate removal (2026-10-02)

P4-5 completes the current BookWalker reconstructed-JPEG performance
optimization series. The per-page full-resolution browser comparison between
the reconstructed JPEG and native PNG is no longer part of the default
production gate. The comparison remains available as a BookWalker-local
diagnostic with `BOOKWALKER_FINAL_PIXEL_VERIFY`; unset, `0`, `false`, `no`, and
`off` mean disabled, while `1`, `true`, `yes`, and `on` mean enabled. An invalid
value fails fast in `BookWalkerAdapter`.

The default production authority is now the verified source JPEG, the complete
MCU-aligned mapping, exact raw-JPEG/ImageBitmap attribution, coefficient-exact
DCT reconstruction, equal quantization tables, matching dimensions, and
supported source/output JPEG structure. Output reread now also requires three
components, 4:4:4 sampling, one scan, and non-progressive mode on the output
DCT object, matching the supported source layout. Mapping proof, overflow and
eviction guards, unsafe geometry checks, strict MCU alignment, raw full-
resolution attribution, coefficient readback, and qtable equality were not
weakened. The original JPEG matcher remains first priority and is not passed
through reconstruction or final-pixel verification.

Each lossless part records `final_pixel_verify_enabled`,
`final_pixel_compare_performed`, and `native_pixel_exact`. With verification
off, the last two remain `false` and `null` respectively; the adapter does not
emit `native_pixel_comparison`, and `final_browser_pixel_compare_ms` remains
`0.0`. With verification enabled, the browser helper returns the available,
exact, dimension, differing-pixel, and maximum-channel fields; exactness is an
additional spread gate and mismatch falls back to native PNG. Thus the default
production path no longer claims runtime browser-decoded full-pixel equality
for every reconstructed page; that equality is optional diagnostic evidence.

The production unit coverage includes the default-off no-call guard (the
`_browser_pixel_exact` helper is made to fail if invoked), enabled exact and
mismatch behavior, strict environment parsing, all-or-none fallback, and
fail-closed proof cases. Lossless-JPEG unit coverage also checks output DCT
component count, sampling factors, progressive mode, and scan count. The
browser integration regression decodes a reconstructed JPEG and its expected
native PNG in Chromium and observed `differing_pixel_count=0` and
`max_channel_difference=0`.

The requested live URL was run with a fresh output directory and default
verification unset. The first 20-artifact attempt began at the shared viewer's
remembered `149/314`; after resetting the shared viewer to page 1, a second
bounded run saved 19 artifacts from 10 logical captures (`11/314` onward; the
first logical capture was a one-part cover). All parts in these live runs
failed before raw matching at the existing mapping proof with
`completed segment has no tile draws` / `trace_returned_tile_record_count=0`.
Consequently, this session produced zero reconstructed-JPEG artifacts and is
not a valid performance comparison against P4-4's successful proof path. It
does verify the default metadata contract on the fallback path:
`final_pixel_verify_enabled=false`,
`final_pixel_compare_performed=false`, `native_pixel_exact=null`, and final
browser comparison timing zero. The reset-run timing snapshot, in
milliseconds, was:

| measurement | count | median | p90 | max |
| --- | ---: | ---: | ---: | ---: |
| capture total | 10 | 138.30 | 158.56 | 161.93 |
| lossless evaluation total | 10 | 3.75 | 4.89 | 5.67 |
| final browser pixel comparison | 19 | 0.00 | 0.00 | 0.00 |
| original JPEG matching | 10 | 56.98 | 62.40 | 65.67 |
| compact trace fetch | 10 | 3.52 | 4.67 | 5.24 |
| lossless reconstruction | 19 | 0.00 | 0.00 | 0.00 |
| native materialization | 10 | 29.27 | 31.62 | 34.37 |
| raw full-resolution comparison | 19 | 0.00 | 0.00 | 0.00 |
| mapping analysis | 19 | 0.04 | 0.08 | 0.20 |
| compact decode | 10 | 0.06 | 0.08 | 0.13 |

P4-4's successful purchased baseline remains capture total `1370.08 ms`,
lossless evaluation total `898.70 ms`, and final browser comparison
`149.03 ms/part`. Absolute and percentage P4-4-to-P4-5 reductions are not
claimed from the failed live proof path: subtracting a run that stopped before
raw matching, DCT reconstruction, and native-pixel comparison would be
misleading. The expected final-comparison production cost is nevertheless
`~149.03 ms/part -> 0.0 ms`, and the unit/integration contracts prove that the
comparison is only paid when explicitly enabled.

A separate diagnostic live run with `BOOKWALKER_FINAL_PIXEL_VERIFY=1` covered
five logical captures / ten artifacts. Verification was enabled in all ten
manifest rows, but zero comparisons ran because the same pre-comparison
mapping proof failed; therefore no live `native_pixel_exact=true` claim is
made. The existing original-JPEG A/B diagnostic was also run after resetting
to page 1 (`37/314 -> 1/314`); it observed no unique original match and fell
back to native PNG, so it did not replace the previously recorded P4-4 trial
original-path regression. Existing unit and browser regression tests continue
to prove that a unique original match returns `original_jpeg` without lossless
evaluation.

The remaining measured costs are understood, but no further optimization is
planned in this series for raw source full-resolution attribution, native PNG
materialization, signatures, or coefficient readback. Their correctness and
complexity balance is preferred at this phase boundary. Native materialization
lazy evaluation, signature redesign, original matcher changes, compact
transport v2, and Core/YAML/DB/packaging changes remain out of scope.

### 20.22 P4-5 mapping provenance regression investigation (2026-10-02)

The P4-5 fallback regression was investigated with bounded provenance
instrumentation before changing any mapping authority. The BookWalker draw
trace now retains at most four `nonImageBitmapDraws` per active segment and
the selected compact transport carries those records plus small summaries of
the bounded retained completed mappings. The summary includes canvas identity,
operation ordering, clear/tile boundaries, tile count, ImageBitmap source IDs,
and source/target dimensions. It does not transfer the full retained trace or
tile payload for unselected mappings.

The fresh default run used the shared Crawler Chrome/CDP session, the requested
purchased URL, `BOOKWALKER_FINAL_PIXEL_VERIFY` unset, and
`output/bookwalker-p4-6-provenance-r4`. It saved four artifacts from two
logical captures (`29/314` and `31/314`); all four returned `native_png`.
Every selected renderer mapping had an exact mapping ID, zero direct tile
draws, one `non_image_bitmap_draw`, and no trace overflow. The selected chains
were:

```text
renderer canvas 3, selected source/segment target canvas 5,
copy source canvas 4 -> target canvas 5,
copy op 6041/7250 on 29/314 and 3620/4829 on 31/314,
copy source 960x1280 -> target 480x640,
sourceRect=(0,0,960,1280), destination=(0,0,480,640),
identity transform, alpha=1, source-over, filter=none.
```

The retained summaries proved that the tile-rich mapping is the immediately
preceding canvas-4-to-canvas-5 mapping, not an unrelated same-size or nearby
mapping. For example, on `29/314`, mapping `mapping-6041` has source canvas 4,
target canvas 5, renderer operation 6041, clear 4835, tile operations
4841-6040, 1,200 tiles, ImageBitmap source 2, and 960x1280 -> 480x640
dimensions; the selected downstream mapping is `mapping-6042` and its copy
operation is 6041 before renderer operation 6042. The corresponding `31/314`
chain is `mapping-3620` -> `mapping-3621` and `mapping-4829` ->
`mapping-4830`, with the same identities and dimensions. Retained traces had
6-10 completed mappings and 3,600-6,000 tile records, while the selected
compact payload returned two mappings and zero tile records.

This is a real one-hop HTMLCanvasElement copy, but it is not hypothesis A's
strict safe full-canvas identity copy: both source and destination rectangles
are full, yet the source canvas is 960x1280 and the target canvas is 480x640,
so the operation is a 0.5x resize. The live root-cause classification is C
(partial/canvas resize path), not a trace reset, wrong active segment, or
dimension/time-proximity selection error. The existing exact renderer
`mappingId` authority therefore remains unchanged.

No production `canvas_copy_1hop` proof was adopted. In particular, the
strict conditions requiring equal source/target dimensions, full-size identity
geometry, one safe non-ImageBitmap copy, no other unsafe operation, exact
canvas identity, and complete upstream mapping proof were not weakened to
accept this scaled copy. The bounded diagnostic fields are the only adopted
change; direct completed ImageBitmap-tile mappings retain
`mapping_provenance=direct`.

Because the live case was not A at the time of this investigation, that section
did not claim reconstructed-JPEG success or infer JPEG/DCT equivalence from the
resize. The follow-up implementation is recorded below; this paragraph remains
the historical investigation snapshot.

### 20.23 Strict one-hop scaled-source provenance recovery (2026-10-02)

The purchased-viewer live shape is now supported with source-native semantics.
The observed ordinary page is:

```text
ImageBitmap tiles -> canvas A 960x1280
canvas A -> canvas B 480x640 (one full-frame draw)
canvas B -> selected renderer
```

The production artifact for this path is the proven source-native reconstructed
JPEG at 960x1280. It is not a JPEG encoding of the 480x640 displayed pixels;
`PurchasedMapping.source_dimensions`, raw JPEG matching, DCT reconstruction,
and `CaptureResult` dimensions remain 960x1280. The native 480x640 PNG is the
displayed comparison/fallback artifact only.

The Python-only resolver accepts exactly one hop and fails closed unless all of
the following are exact: selected mapping ID; zero downstream tile draws;
non-overflow, non-evicted completed segment; exactly one unsafe operation of
type `non_image_bitmap_draw`; HTMLCanvasElement source identity; distinct source
and target canvas IDs; full-frame source and destination rectangles; identity
transform; alpha 1; source-over; filter none; positive aspect-preserving
dimensions; and downstream/upstream operation ordering. The retained summary
must have exactly one match on renderer operation index, source/target canvas
IDs, source/target dimensions, and a positive tile count. No dimension
proximity, operation proximity, nearest mapping, recursion, or two-hop graph is
used. The resolved upstream ID is compact-fetched once for the whole spread,
then the existing `analyze_purchased_mapping()` validator is applied unchanged
and cross-checked against the copy operation.

Direct completed tile mappings remain `mapping_provenance=direct` and do not
perform an upstream fetch. Scaled mappings use
`mapping_provenance=scaled_canvas_source_1hop`; spread output remains all-or-none.
Common readiness still requires exact raw JPEG attribution, unique candidate,
supported JPEG, strict MCU alignment, coefficient and qtable equality, and
`reconstructed_source_dimensions_match`. Historical
`reconstructed_dimensions_match` may be false only for this scaled path.

`BOOKWALKER_FINAL_PIXEL_VERIFY` remains default off: no final browser compare is
performed and `native_pixel_exact` is `null`. When enabled, direct mappings use
the intrinsic comparison helper. Scaled mappings use a diagnostic-only browser
draw of the reconstructed source-native JPEG at the proven 480x640 destination,
with the traced `imageSmoothingEnabled` and `imageSmoothingQuality` applied;
missing smoothing metadata fails closed. A mismatch returns native PNG and is
not used as production provenance authority.

Debug metadata records only the selected/upstream mapping IDs, copy operation,
canvas identities, source/target dimensions, scale factors, provenance, and
stage timing (`selected_trace_fetch_ms`, `upstream_trace_fetch_ms`, and their
decode counterparts); full retained tile traces are never transferred for
resolution. The compact transport version remains 1.

Live validation completed on the requested URL with the shared Chrome/CDP
session. With `BOOKWALKER_FINAL_PIXEL_VERIFY` unset,
`output/bookwalker-onehop-default-20261002` saved 10 JPEG artifacts from five
logical two-part captures. Every part returned `reconstructed_jpeg` at
960x1280 with `mapping_proven=true`, `mapping_provenance=scaled_canvas_source_1hop`,
an upstream mapping ID, unique raw-JPEG attribution, exact coefficient/qtable
proof, and `reconstructed_source_dimensions_match=true`. Final browser pixel
comparison was disabled, so `final_pixel_compare_performed=false`,
`native_pixel_exact=null`, and the final comparison timing was 0 ms.

With `BOOKWALKER_FINAL_PIXEL_VERIFY=1`,
`output/bookwalker-onehop-diagnostic-20261002-r2` saved four JPEG artifacts.
All four used `scaled_source_to_native` diagnostic comparison and reported
`native_pixel_exact=true`, `differing_pixel_count=0`, and
`max_channel_difference=0`. The diagnostic now restores the reconstructed
JPEG into a source-size HTML canvas before applying the proven scale, matching
the traced HTMLCanvasElement source identity. This remains diagnostic evidence
and is not production proof.

The successful default run was summarized with
`poc/bookwalker/analyze_bookwalker_capture_timing.py`; values are milliseconds,
median / p90 / max. Capture-level values use five logical captures; part-level
values use ten spread parts:

| measurement | median | p90 | max |
| --- | ---: | ---: | ---: |
| capture total | 932.01 | 2233.39 | 2233.39 |
| evaluation total | 808.84 | 2005.95 | 2005.95 |
| selected trace fetch | 6.58 | 9.12 | 9.12 |
| upstream trace fetch | 167.08 | 200.30 | 200.30 |
| total trace fetch | 171.18 | 208.88 | 208.88 |
| selected trace decode | 0.16 | 0.20 | 0.20 |
| upstream trace decode | 8.96 | 9.60 | 9.60 |
| original JPEG matching | 52.25 | 69.21 | 69.21 |
| raw full-resolution compare | 52.38 | 56.63 | 112.18 |
| lossless reconstruction | 125.72 | 293.60 | 305.22 |
| native materialization | 28.61 | 44.59 | 44.59 |
| final browser pixel compare | 0.00 | 0.00 | 0.00 |

Against the successful P4-4 reference (capture 1370.08 ms, lossless
evaluation 898.70 ms, final browser comparison 149.03 ms/part), this run was
438.07 ms lower in median capture total and 89.86 ms lower in median lossless
evaluation. The final comparison cost is now 0 ms by default. The runs are
bounded live samples rather than a controlled benchmark suite, so these
differences are directional only.

### 20.24 Direct partial-MCU reconstructed JPEG path (Stage 02 implementation)

The current BookWalker source-native priority is:

```text
verified original JPEG
    -> verified lossless reconstructed JPEG
    -> source/native PNG
    -> rendered-canvas PNG fallback
```

The direct completed-mapping path keeps coded source dimensions `S` separate
from visible intermediate dimensions `V`. It accepts baseline SOF0, three-component
4:4:4 JPEGs with a unique full-resolution candidate, exact quantized-DCT
reconstruction, unchanged quantization tables and component table-selector IDs.
A cropped frame may differ from `V` by fewer than eight pixels only on the final
right or bottom MCU; all geometry is integer and 8-pixel aligned, and recorded
source/destination rectangles must form a complete non-overlapping MCU bijection.
Unsafe state, hidden edge gaps, duplicates, out-of-bounds records, overflow,
eviction, or ambiguous candidates fail closed.

For this direct cropped path, browser comparison against the selected native
snapshot is mandatory even when `BOOKWALKER_FINAL_PIXEL_VERIFY` is disabled.
The comparison must be available, dimension-equal and zero-difference; an
exception or mismatch returns source/native PNG for the whole spread. Older
equal-size and one-hop paths retain their optional final-pixel diagnostic
behavior. `BOOKWALKER_LOSSLESS_JPEG_OUTPUT` remains the BookWalker kill switch,
and the all-parts-or-PNG spread rule remains unchanged.
The final replay retains the actual renderer backing-canvas dimensions and
destination offset, then compares only the recorded destination ROI; it does
not move the draw to a new origin or introduce a color tolerance.

Stage 02 live verification selected manga `9/159` and `11/159` as two direct
parts after the explicit predecessor-to-target geometry-clear/native-arm
boundary. Both spreads proved `S=848x1200` and `V=844x1200`, 1,026 tiles,
complete coded MCU coverage, coefficient/qtable/selector equality, one exact
JPEG candidate per part, and native snapshot pixel equality with zero differing
pixels. Bounded LN acceptance likewise proved the direct reconstructed-JPEG
path on `3/314`, `4/314`, `8/314`, and `10/314`: the first two used
`S=2048x1456` and `V=2048x1453` with 2,944 tiles, while the latter two used
equal `S=V=960x1280` with 1,200 tiles. Each had one exact JPEG candidate and
coefficient/qtable/selector equality; the cropped pages also passed mandatory
native comparison with zero differing pixels. `2/314` remained source/native
PNG fallback because usable upstream mapping proof for the selected renderer
was unavailable; the mapping ID alone is insufficient.
The stable current manga cover probe entered at `5/159`, explicitly restored
`1/159`, and returned no native capture parts. Core then materialized one
rendered-canvas PNG fallback at `1386x983`; its original-JPEG matcher had zero
attempts and zero candidates in the unattempted matcher diagnostics; those
counters are not a raw-response inventory. This current observation is separate from
the historical cover A/original-JPEG evidence. The stable current `2/314`
LN record reported a completed-segment mapping ID but left its analysis fields
at zero tiles and absent coded/visible dimensions/source identity, and was
rejected as not reconstruction-ready. These default analysis fields do not
establish an empty raw trace. That acceptance window was D; the later recovery
PoC in section 20.25 supersedes the research result without changing runtime
support.
The production unit path and site-local documentation are synchronized. The
implementation was checked by 195 targeted unit tests and 52 browser-backed
integration tests, including a real-canvas nonuniform permutation with
`S=40x40` and `V=37x36`, same-value reset and unknown-attribute boundaries, and
three-stage pixel-gate failure cases. The site-local MCU work bound rejects
invalid or oversized mappings before expansion and allocation. The final production Reviewer recheck passed after the B1-B4 contract fixes with no remaining BLOCKING findings. Stage 02 retains the documented D limits. Automatic capture now uses the bounded cropped one-hop contract only
when runtime reset/identity and all three intrinsic pixel gates pass; otherwise
the complete spread retains the native-PNG fallback.

### 20.25 LN2 joined source-native recovery and runtime acceptance (2026-10-08)

The user requested actual verification of the unique JPEG, tile map and final
display chain. Lead and Worker performed one bounded window at actual positions
`2/314 -> 1/314 -> 2/314 -> 1/314`; the resulting production path was then
checked without a pixel tolerance.

Three coded 1448x2048 candidates were compared with the actual retained bitmap
source `2`. Exactly one was full-pixel exact, SHA-256
`4dbc98638f1d8b5fcbbc2f59a4e7761a5b9af48142efc83e675b87c7229e061f`.
The first complete source/destination 8x8 MCU bijection comprises 2,944 tiles;
later repeated rows were excluded. The helper checks stable recorded row metadata,
not per-row ImageBitmap object IDs. Its complete reconstructed image is separately
checked against the actual immutable selected-canvas snapshot.

The chain is coded 1448x2048 -> canvas `4` at 1443x2048 -> canvas `5` at
722x1024 -> renderer `3`. The coded-to-visible step clips the rightmost five
columns. The final draw uses source `(0,0,721.5,1024)` and destination
`(605,0,695,983)`, with identity transform, alpha 1, `source-over`, no filter,
smoothing enabled/`low`, and actual `willReadFrequently=false`. The canvas-5
target and subsequent renderer source have both the same object ID and PNG hash
`25ded8f423cc2797108c33c6164a355c10cfeabc85d6cbf64fd3104b28afa4b1`.

The recovered 1443x2048 JPEG preserves all 8,896,512 coefficient values,
quantization tables and component selectors `[0,1,1]`. It matches the eager
canvas-4 snapshot at every pixel, including in the browser. The recorded scale
to canvas `5` and draw into the final 695x983 opaque page destination likewise
have zero differing pixels and zero maximum channel difference. The final
comparison covers the page destination region, not UI/background pixels outside
it; no compositor screenshot equivalence is claimed. Color tolerance was not
needed for this sample.

The JPEG is 629,786 bytes, SHA-256
`8e16bc0541fd95970ab25486e1d5894db97510d9a7d6d8f936f337d9ab21d21f`, at
`output/stage02-ln2-freeze-20261008/reconstructed-1443x2048.jpg`.
Proof metadata is `output/stage02-ln2-freeze-proof-20261008.json`; its directory
contains the full selected map, eager PNGs, coefficient readback and browser
replay metrics. These remain ignored local research artifacts, never artwork
fixtures. The Stage 02 checkpoint records the full acceptance and limitations.

LN2 is **B**. Production now requires the bounded reset/identity chain and
eager A/B/renderer snapshots before selecting the reconstructed JPEG. The
optional empty downstream segment is transport-valid when its draw target is
null; the retained upstream mapping must still prove every tile and identity.
The final production capture used `reconstructed_jpeg`, with `spread_ready`,
native pixel exactness, and all three browser comparisons true. Earlier
unmapped captures produced a 722x1024 PNG fallback and remain historical
fail-closed observations.

An empty-canvas comparison and a later uncontrolled 300,842-pixel-difference
replay were discarded. Multiple diagnostic variables changed, so no isolated
cause is asserted for that earlier difference. It does not establish a need to
relax equality. The accepted comparison preserves recorded geometry and state
and passes exactly. Existing production gates remain unchanged.

Verification added immutable live capture, full coded MCU coverage, coefficient
readback and browser stage replay. The production update also uses the actual
renderer backing-canvas dimensions and destination offset for the final replay;
the focused browser integration covers that non-zero ROI placement. The current
implementation and its targeted unit / browser-backed Integration passes are
recorded in section 20.24. Production Reviewer confirmation remains the merge
gate for this change.

The final B1-B4 recheck window is immutable and separate from earlier files: LN2 `output/stage03-ln2-final-reviewfix-b1b4-20261008.json` (SHA-256 `E1ECA5D9C8EA224157E9DCB0519C18799480833ACFC8D2C414A3F10EC8CE9906`), LN3 `output/stage03-ln3-final-b1b4-20261008.json` (`6F6C968F1481364B0FB5B34E01B5BF8ED41A4B4A035310985968475AD8C42157`), and manga9 `output/stage03-manga9-final-b1b4-20261008.json` (`8B1297D7150D42F9B5EDEF7FA994A46541685CE5E3783D3B79C612B80DADD059`). Each restored its page-1 anchor; LN2 and the manga one-hop path passed three intrinsic comparisons with zero differences, while LN3 direct cropped capture passed native comparison with zero differences.

### 20.26 V3 current BookWalker bounded probe (2026-10-29)

The historical V3 ZIP PNG discrepancy remains unresolved. The current bounded
probes used a diagnostic `800x1200` viewport, which may differ from the normal
runner viewport. A window reached UI counters `29/269`, `30/269`, and `31/269`,
but all three control pages returned no capture; the same result therefore does
not reproduce an illustration-only PNG case. Counter equality alone does not
identify the saved page-30 content.

The adapter's `capture_page()` catches `CaptureUnavailableError` internally and
returns `None`. The diagnostic trace observed the internal reason
`BookWalker native capture requires draw geometry`; the public result was `None`.
The debug default `returned_path=native_png` is not evidence that a PNG was
returned. Viewer-epubs `image/jpeg` response traffic was observed, but the
candidate cache remained zero; no source-body attribution or JPEG-to-visible-page
mapping was established. The current probe saved no response bodies and made no
production changes.

The existing ignored ZIP inventory confirms only these historical observations:
V2 saved PNG pages `7,69,70`; V3 `6,30,46,85,115,174,223,255`; and V4 `1`.
No live V2 or V4 comparison was performed in this probe. The final reason probe
closed at `11:56:45` with `page.is_closed=true`, `own_page_remaining=false`,
`remaining_pages_in_context=5`, and a disconnected CDP session. The result remains
D/fail-closed; the historical cause requires a probe with successful native
geometry and candidate capture.

### 20.27 Owned volume 124 PNG recheck (2026-10-29)

The current owned-volume recheck targeted item/source124,
`external442371b8-0d9e-47e8-80b3-5868e7aa3fa3`, product run16031. The prior
ZIP saved PNG artifacts at saved positions 1, 316, and 320. Saved sequence
numbers are not viewer counters: root's immutable decoded-RGB comparison of
the isolated ZIP and the new captures established the following content
mapping:

| live viewer counter | old ZIP content | current result |
| --- | --- | --- |
| `317/322` | old `page-0316.png` (next-volume notice) | `native_png`, 722x1024 |
| `321/322` | old `page-0320.png` (rights notice) | `native_png`, 960x1280 |
| `320/322` | old `page-0319.jpg` (JPEG control) | `reconstructed_jpeg`, 960x1280 |

The retained evidence is under the ignored
`output/bookwalker-owned-png-20261029/tail-lead-101939737033/` directory.
The helper's `result.json` contains per-page `returned_path`, candidate
counts, lossless-shadow reasons, native source-crop snapshots, and close
state. The temporary page closed successfully and the shared context count
was 3 before the page, 3 after page close, and 3 after disconnect. The user
ZIP and Catalog were not modified.

For old page 316 (viewer counter `317/322`), the live debug retained 13
candidates, one full exact JPEG candidate, exact raw-JPEG and coefficient
checks, and source dimensions `1448x2048` versus visible dimensions
`1443x2048` before the native `722x1024` display. The selected mapping was
marked proven at the direct stage, but the scaled-canvas provenance
cross-check failed (`scaled canvas upstream mapping failed provenance
cross-check`); the crop chain proof was unavailable, so the capture remained
native PNG. This is a recoverable research candidate, not a reason to relax
the gate, and it does not establish that the source itself was PNG.

For old page 320 (viewer counter `321/322`), 13 candidates were present but
the selected renderer draw mapping identity was unavailable. The capture
therefore remained native PNG. The nearby old page 319 control reconstructed
to JPEG in the same bounded run with a direct completed-segment bijection,
showing that the reconstruction path and candidate delivery were working.

The full isolated `runner-r3` window, `tail-r1`, and the retained helper all
kept the two requested contents as PNG; no simple-redo improvement was
observed. The earlier `runner-r2` run also showed output-window variation:
old JPEG pages 65--68 were decoded-RGB identical to current PNG artifacts
3--6. This demonstrates capture-window format variation, not source-format
proof. The known cover-1 PNG was confirmed offline only; it was not live
revalidated in this phase.

Initial sandbox diagnostics recorded `route.fetch` `connect EACCES` failures
and a separate Playwright navigated-away response-body error. The
network-permitted normal Runner then produced successful JPEG controls and
the target debug above. These are environment and delivery-path confounds;
the earlier 20.26 conclusion is not changed into a source attribution.

No production behavior, diagnostic contract, or proof gate was changed. The
timestamped helper is ignored research support and was not promoted to
durable production code. The helper and current modules passed compile
checks; pytest/full-suite were not run because production behavior was
unchanged. Reviewer/Critic review was not required for this note-only
research synchronization.

### 20.28 Diagnostic lineage PoCs for owned volume 124 (2026-10-29)

A bounded diagnostic-only PoC tested whether the old saved page 316 content can
be recovered as JPEG when the scaled source canvas is preceded by a real full
`clearRect` boundary. The corrected run is
`output/bookwalker-owned-lineage-20261029/lineage-121912193662/`. It matched
viewer `317/322` to old `page-0316.png` by RGB identity and returned a
`1443x2048` reconstructed JPEG. The alternate
`observed_clear_output_equivalence_v1` contract accepted one same-window clear
boundary only when its arm nonce, canvas, operation, visible dimensions, epoch,
unique full JPEG candidate, MCU bijection, raw/DCT/quantization checks, and
immutable A/B/renderer-ROI chain were all exact. Every chain and current ROI
comparison had zero differing pixels. The selected `722x1024` source crop was
RGB-identical to the old saved PNG. This proves a state-dependent recoverable
clearRect case; it does not prove that all PNG pages should become JPEG or that
production should relabel the native source.

A separate diagnostic wrapper tested carrying only a safe empty active segment
across reset/arm boundaries for old saved page 320. Its immutable output is
`output/bookwalker-owned-lineage-20261029/q320-witness-122637165128/`. The
wrapper preserved only native-success full-clear witnesses with empty tiles and
source IDs, `unknownMutation=false`, stable WeakMap canvas identity, hook
lifetime, epoch/dimensions, and content version; all new clears or unsafe
mutation remained invalidating. The target viewer `321/322` produced a
`960x1280` reconstructed JPEG whose decoded RGB was identical to old
`page-0320.png`, and the analyzer reported one exact candidate, complete 1,200
MCU-aligned tiles, raw/DCT exactness, and no unsafe operations. The mapping was
nevertheless a fresh direct segment (with its own clear/epoch), so the run does
not prove that the carried blank witness caused the output. Current renderer
ROI comparison remained a hard failure: 140 differing pixels, maximum channel
difference 255, bbox `x=666,y=12,width=23,height=10`; no tolerance was used.
The result is therefore recovery evidence only, not accepted production proof.

The first Q316 PoC was invalidated because it joined clear events without a
capture-window nonce and conflated coded (`1448x2048`) and visible
(`1443x2048`) dimensions. The corrected helper keeps those fields separate.
The Q320 helper now requires same-epoch witness joining and marks diagnostic ROI
canvases as internal; its retained run is not retroactively reclassified. Both
helpers are ignored research support, production validators and guards remain
unchanged, and the user ZIP/Catalog were not modified. Page/context closure was
verified for each live run (`3 -> 3 -> 3` tabs). Compile/ruff/git-diff checks
passed; pytest/full suite and production live verification were not run because
this phase made no production behavior change.

The final focused Q320 observation is `q320-witness-122858846882/`. It retained actual and expected renderer ROI PNGs for viewer `321/322` plus a sanitized target-renderer operation ledger. The ROI remained dimensions-equal but differed at 140 pixels (`max=255`, bbox `x=666,y=12,w=23,h=10`; inclusive pixel extent `x=666..688,y=12..21`); every differing expected pixel was opaque white, whereas the actual ROI contains the counter `321`; no tolerance was applied. The boundary-witness join records `selectedDraw.canvasId='1'`, selected op 65819, and `nativeSuccess=true`; the selected 960x1280 renderer draw targets `(952,0,708,942)`. The same-canvas ledger records `fillText` op 65820 immediately after selected op 65819 with numeric arguments `[321,1641,18]`, and the visible actual ROI contains the page counter `321` at the matching right-aligned placement ending at x=689. This supports identifying the mismatch as a renderer page-counter overlay. Subsequent renderer calls included two `drawImage` calls from a `400x1` source to `(752,942,400,2)` at ops 65823 and 65829, plus UI `fillRect`/`fillText` operations. Independent font/state/input replay and full current-RGBA equality remain unimplemented, so overlay replay remains a hard-D condition; no production gate was relaxed.


### 20.29 Owned volume 124 cover direct-JPEG production path (2026-10-29)

The BookWalker adapter now has a narrow cover-only direct-JPEG path for the
observed single-page shape ImageBitmap -> HTMLCanvasElement -> renderer. It
runs only in native mode with enable_original_jpeg_capture, on the first
page after the normal native geometry selection succeeds with exactly one
selected draw. Geometry-missing, selected-none, union/spread, and ambiguous
selection branches keep the existing native PNG or rendered-canvas fallback.
The direct path never infers page completeness from filename, dimensions, or
visual similarity.

The selected native draw is joined to the direct ledger by trace operation
index, actual target canvas identity, actual source identity, source rectangle,
and destination geometry. A monotonic page-relevant geometry version is captured
at selection and must remain equal at materialization and final atomic state; a
new large page draw during any await invalidates the candidate. The ledger
retains actual object references and bounded immutable A/B/renderer snapshots. A later renderer draw may replace an
older invalidated chain only when the new chain independently passes the same
proof; old invalidation is retained. Related chains are evicted together under
the snapshot budget, so an orphan renderer record cannot be accepted.
The direct attempt captures the hook token and page-relevant geometry version
before geometry selection and requires the same stamp at materialization and
the final atomic current-state check. If the bounded geometry ledger evicts a
page-relevant entry, a sticky incomplete-history flag forces native PNG
fallback for the page lifetime; a surviving draw cannot be treated as a
complete cover proof.

A unique raw JPEG candidate is returned only after full RGBA equality for
candidate-to-A, A-to-B replay, B-to-renderer replay on the recorded backing
canvas and destination (including the observed fractional right/bottom crop),
renderer target ROI, and capture-time current ROI. The final token, page counter,
current DOM canvas, operation, object identity, and content-version checks are
revalidated after comparison. Known non-intersecting pixel writes remain
eligible only when that exact current ROI proof holds; intersecting or unknown
draws, clip/reset/resize/context loss, stale identity, missing snapshots, and
comparison failures remain fail-closed. Comparison uses the viewer's ordinary
2D context and adds no pixel tolerance. Internal comparison canvases are marked
so validation does not enter the production draw ledger.

The path is independent of BOOKWALKER_LOSSLESS_JPEG_OUTPUT; the legacy tiled
reconstruction and native PNG paths are unchanged. It is not generalized to
body pages, spreads, or a global canvas graph.

While direct original capture is enabled for the first-page window, the
existing page-geometry ledger is bounded at 8192 entries; disabled/body
tracing retains its 500-entry bound. Eviction of a direct-enabled entry sets a
sticky incomplete-history flag and forces PNG fallback. The limit is a bounded
retention adjustment, not a proof relaxation.

An earlier network-permitted normal production run used owned item 124 at
persisted counter 1/322, retained the existing viewer, and created one fresh
production page. It observed eight candidates and one unique exact candidate,
returned one direct JPEG at
output/bookwalker-jpeg-implementation-20261029/final-helper-142004257527/artifact-1.jpg
(1443x2048, 596872 bytes, SHA-256
4e75ab053da70c6019e3bc08a860e7977322ab137b1eaa5e48b46793a11f657a). Source,
intermediate, source-B, target, and current comparisons all had diff count 0.
The verified copy at
output/bookwalker-cover-20261029/cover-original-verified.jpg has the same
SHA-256. The research page closed and shared context remained 3 -> 3; the
existing viewer, ZIP, Catalog, and Core runtime were unchanged.

That run recorded selection token `1`, geometry version `2 -> 2`,
geometry history limit `8192`, ledger length `2950`, and zero history
evictions. Synthetic browser-backed coverage includes patterned fractional downscale,
known non-intersecting sprite writes, ROI mutation rejection, renderer
replacement re-selection, initial geometry-stamp transition rejection,
validation-time pixel-write rejection, direct-capture distinct-byte ambiguity
fallback, cover-union fail-closed behavior, and both the 8192 direct-window and 500
legacy ledger bounds. The current BookWalker browser-backed suite passes 68 tests and the adapter/native/prepare unit selection passes 157 tests;
Ruff, py_compile, and git diff --check pass.
## Current BookWalker terminal diagnostics and recrawl behavior (2026-10-30)

The R2 terminal matcher was calibrated from retained native notice/logo artifacts and checked against Root's 990-image original corpus: four registered positives passed, with positive Hamming distances 0, 0, 0, and 6; the 1905x944 padded transformations measured 40 for notice and 2 for logo. All 990 nonterminal negatives remained outside the provisional distance-64 bound (minimum 100 for notice and 102 for logo). The matcher uses no source/JPEG attribution and does not change cover/source capture; the complete-canvas check runs before geometry splitting and may recognize only the registered terminal roles. If it fails, the existing native terminal path is attempted; terminal output may be smaller or PNG.

As of 2026-11-02, complete-canvas terminal inspection accepts at most
8,388,608 backing pixels and 4096 pixels per axis. The browser checks these
bounds before PNG encoding; Python applies the same pixel budget before
decoding/converting pixels. This covers the observed 2859x1481 canvas and
3840x2160 canvases while retaining a bounded memory/work budget. Counter-role,
authorized CID, pinned canvas, unchanged-frame checks, pHash/aspect/density
thresholds and native fallback rules are unchanged. There is no new CLI or
environment setting, hash registration, source attribution, or output format.

The source-121 volume-6 batch retained its 329/330 notice because its
2859x1481 backing canvas (4,234,179 pixels) exceeded the former 4,000,000-pixel
browser guard and its 960x1280 native notice hash was unregistered. The 330/330
logo was recognized and omitted. An offline browser replay of that retained
notice at the recorded destination (1429,0,1111,1479), on a white canvas of the
recorded size, now passes the production complete-canvas path with pHash
distance 42. This is an offline replay, not a live post-fix tail verification.
Synthetic browser regressions cover both roles at the observed size and 4K,
reject nonterminal counter positions, and enforce pixel/axis limits before
encoding. Python tests enforce the same bounds before pixel decoding. The
existing ZIP and Catalog are not rewritten. Live tail verification remains
deferred because of the maruyomi time limit; cover capture is unchanged.
Validation for this change: 176 affected unit/browser-integration cases passed,
0 skipped (172 in the affected run, plus four diagnostic cases rerun with a
workspace-local temporary directory after the default pytest temp directory
denied access). Ruff for `src tests` and `git diff --check` passed. Research
and full-suite runs were not needed for this terminal-local bounds change.


BookWalker capture now writes bounded, sanitized adapter-local JSONL diagnostics under output/diagnostics/bookwalker (or BOOKWALKER_DIAGNOSTICS_DIR) with a fresh run UUID. Before geometry splitting, the adapter reads the complete current visible canvas and may recognize only the N-1/N notice or N/N logo using a white-flattened foreground union, aspect-preserving 32x32 normalization, calibrated 256-bit perceptual hash, pinned actual canvas identity, known initial viewer cid, and an unchanged counter/frame. If that check fails, the existing native terminal path is attempted and remains fail-closed on missing selected operation/source/target identity, full source bounds, actual connected DOM canvas identity, actual viewer cid, stable counter, source and target content versions, geometry token/version, snapshot IDs, or mismatched initial/before/after anchors. A trace ID is optional. This layout classifier does not attribute a source or JPEG and does not save a cropped subregion. Unknown, mixed, unstable, or mismatched terminal images remain content.

A terminal AD transition records its source identity so a native trace reset that temporarily demotes the same page to CONTENT cannot save it as body content; retry remains bounded and END/final navigation still wins. Ordinary body JPEG successes are compacted out of the bounded sidecar after the cover/tail slots, while cover, fallback, terminal and failure records remain. `prepare_recrawl.py` accepts only last-five-saved-page PNGs when a JPEG companion exists under the naming rules above. Opening and other body PNGs outside that tail remain fallback candidates; this positional acceptance does not depend on recognizing terminal images.

A bounded historical owned item124 live check returned cover original JPEG 1443x2048 from eight candidates, matched the then-recorded notice/logo native hashes, reached END, and restored the shared context from two pages to two after closing the created page; it is not a guarantee for the later batch lifecycle.

A bounded historical post-fix live check used the production path with no diagnostic hook or monkeypatch; it is historical evidence rather than a current batch-run guarantee: `output/bookwalker-tail-implementation-20261030/live-230245039196/result.json`. It returned the cover JPEG from eight candidates, classified the native notice at 321/322 and logo at 322/322, reached confirmed END, and restored the created-page context from 2 pages to 2 after close. The final diagnostics rows include the actual viewer cid, matching canvas/trace/selected identities, source and target content versions, geometry token/version, and stable anchors; no ZIP, Catalog, quota, or existing viewer tab was changed.

The synthetic browser regression now covers non-consuming terminal AD navigation, unknown and real one-pixel mismatches, trace-reset demotion with bounded retry, hash-time counter/canvas mutation, and post-unknown normal capture quality. The two affected browser files pass 68 tests; the adapter/native/prepare unit selection passes 157 tests. Diagnostic record/byte bounds and write-failure isolation are covered. Ruff, py_compile, and git diff --check pass.

### 20.32 Batch-like CrawlerRunner regression probe (2026-10-30)

A single normal `CrawlerRunner` run for owned item124 matched the batch `access_strategy=direct` and `page_turn_delay_ms=200` settings, with `max_pages=2` used only as the isolated probe bound with the shared CDP browser at 1905x944/DPR1. It used a fresh page and isolated output/diagnostics; no packaging, ZIP, Catalog, or production source change occurred. The expected `MaxPagesExceededError` ended the bound and the created page closed with context 2 -> 2. Sanitized evidence is `output/bookwalker-regression-20261030/crawlrunner-024038686396/crawlrunner-summary.json`.

On page 1/322, the selected native call was op2982 from source canvas4 (722x1024) to target canvas2 with sourceRect 721.5x1024 and destination `(620,0,666,942)`. The next renderer operation was an HTMLImageElement 400x1 sprite at op2985, destination `(752.5,942,400,2)`. Eight candidates were observed and the original attempt ran, but the direct record was invalidated after selection; the exact candidate count was 0 and capture returned native PNG 722x1024. This confirms the fractional renderer invalidation under the normal Runner lifecycle. The latest batch reason `native source calls did not match page geometry` did not reproduce, so its remaining subcause is D. Page 2/322 returned native PNG 722x1024 and did not enter the cover-only direct path.

The separate full-ledger diagnostic run retained exactly 100 native calls while the visible renderer canvas had zero retained native calls; its 2,950-entry page-geometry ledger remained complete under the 8,192 limit. A local browser-backed sequence with one current-page draw plus 99 offscreen large-canvas writes retained the current call, while 100 writes evicted it and made the unchanged native selector return no match. This confirms a bounded global-native-ledger eviction mechanism. It does not prove that this mechanism caused the original batch cover failures: the historical selector inputs were not durable, and a fresh no-pre-capture standard Runner control retained the current call and selected op8871. The diagnostic full-ledger read itself can change prefetch timing, so the original batch attribution remains D. Evidence is isolated in `output/bookwalker-geometry-probe-20261030/live-024836504342-summary.json`, `live-selector-wrap-025153351582-summary.json`, and `native-cap-synthetic.json`.

The interrupted pre-J2 page-2 run selected renderer edge `mapping-5905` with `resetKind=canvas_dimension_reset`, source canvas 4 (722x1024) to the current renderer canvas. Its lossless shadow separately analyzed upstream `mapping-5904`, source canvas 5 (1443x2048) to canvas 4 (722x1024), whose segment reset/mutation observer flags were false; `scaled_canvas_source_provenance=false` therefore rejected that upstream proof. The trace builder initializes those reset/mutation/take-record witness fields as false for a new segment, and the native width/height setter repopulates them; a `clearRect` boundary creates a fresh segment without repopulating the fields. This was the pre-J2 reason for PNG fallback. The J2 path now accepts this shape only when an actual executed-clear witness and the full immutable/current ROI chain are present; changing an enum or boolean alone remains unsafe. The terminal logo rule also remains fail-closed for the observed fractional sourceRect 721.5 versus full source width 722. In the three batch archives, page 2 remained PNG 722x1024 despite unique raw JPEG/full coefficient evidence in the retained lossless-shadow analysis; the terminal members were vol2 JPEG 1443x2048 and vol3/vol4 PNG 722x1024, with native logo AD matching unestablished. The earlier direct-JPEG success is a shape- and timing-specific proof, not a universal cover or logo result.

The current J2 implementation selectively restores the previously proven
single-part executed-full-clear scaled-source path. It restores the strict
clear witness, mapping epoch/version joins, A-to-B-to-renderer immutable
snapshots, current DOM ROI/identity validation, and one bounded same-source
renderer re-selection. Missing witnesses, ambiguous selections, changed
identity, stale anchors, or failed exact comparison remain fail-closed. A
larger global cap would only move the eviction threshold and needs separate
memory/retention validation; accepting a missing clearRect witness remains
unsafe.

### 20.33 Historical source-native repair plan (SUPERSEDED, 2026-10-30)

The broader P1-P4 source-native repair plan formerly recorded after this
checkpoint remains historical context and is not the current implementation
contract. The current source/test baseline is the restored ordinary capture
path plus the narrow J2 strict executed-clear subset described above, with the
R2 complete-canvas terminal matcher applied as the explicit terminal policy.
The restored implementation also includes the bounded P1/P1b native and page-geometry candidate retention filter, the P2 safe-axis non-intersection predicate, the P3 exact native crop registry/helper fallback, and the P4 strict clear/current-anchor and two-attempt rules. These remain bounded proof paths; they do not provide a universal cover JPEG or full-resolution PNG guarantee.

Current behavior is the restored ordinary original-JPEG/native-PNG/renderer-PNG
priority with the R2 terminal policy evaluated first on the complete pinned
visible canvas. For a single selected scaled-source part, the J2 strict path
may return the verified reconstructed JPEG only after the executed-clear and
current ROI proof chain passes; other shapes remain on their existing fallback
path. The R2 matcher uses the calibrated 256-bit pHash descriptor and role
positions; it is source-independent and never converts a PNG to JPEG or
attributes a JPEG by visual similarity. The retained calibration has 990
nonterminal negatives with zero false matches and four independent positives;
positive Hamming distances were 0, 0, 0, and 6, with a distance-64 bound.
The transformed 0.8-scale notice failed its density check and was retained as
CONTENT; this is not a universal arbitrary-scale acceptance rule.

The cover path has no additional full-resolution PNG route. Existing direct
JPEG recovery remains intermittent and the existing PNG fallbacks remain
authoritative; PNG dimensions may be 722x1024 or 666x944 depending on the
observed path, while a 1443x2048 source candidate is not a guarantee of output
size. No upscaling, JPEG re-encoding, or candidate guessing was added.

The current recrawl policy accepts only last-five-saved-page PNGs with at
least one JPEG companion; other body PNGs remain fallback candidates. The
three historical isolated recrawl-check dry-run results under the former
cover-only rule were: source125 preferred-only with one allowed
cover candidate, and sources124/126 fallback-included for extra PNGs. No
Catalog or ZIP write was made by the dry run.

The final bounded source126 entry probes did not establish a normal reader
state: four attempts stopped before capture (direct product-to-viewer entry,
observed viewer URL under strict direct, auto viewer loading timeout, and a
read-only product-page diagnostic with no unambiguous owned read control).
Therefore there is no new JPEG/tail success claim. The original shared tabs
remained at two and all created pages were closed. The normal Catalog changed
later through concurrent Manga ONE and Jump work. The target-record and
three-original-ZIP comparison belongs to that earlier scoped check; it is not a
claim that the whole Catalog stayed unchanged during later concurrent work.

A post-restoration normal Runner check for source124 used the ordinary
production adapter with direct access, max_pages=2, and the positioning-only
Home protocol. Both captured pages were PNG 722x1024. Page 1 had one actual
direct record (copy op12, renderer op13, source dimensions 1443x2048) but its
row reason was `no JPEG candidate with source dimensions`; the top-level
`no direct one-hop record` text was stale. Page 2 selected one native draw and
had zero JPEG candidates, so it also returned PNG. The sanitized evidence is
`output/bookwalker-j2-production-source124-first2/20261030T140657071556Z/sanitized-live-summary.json`.
This is a current normal-production result, not a claim that the earlier
proven JPEG artifact is reproducible in every lifecycle.

One separate document-start observer run recorded one `createImageBitmap`
input of type `image/png` and no JPEG Blob. Its only successful native-object
join was the selected 722x1024 canvas; no JPEG bytes were read because no
selected source object joined to a JPEG Blob. The first page also lacked page
geometry under the observer, so its candidate count is not interpretable.
Worker inputs, cache contents, and viewer source format therefore remain
unobserved; this diagnostic does not prove source PNG or JPEG absence. Evidence
is `output/bookwalker-j2-candidate-input-20261030/20261030T141706327771Z/sanitized-candidate-input-summary.json`.

The 411-passed source/test selection above is the historical J2 checkpoint,
not the current W1/W2 result. The current W1/W2 related selection is 442
passed, 0 skipped; Ruff and diff checks pass. The latest logged-in source-124
focused live check observed a real End transition from `1/322`
(signature `[2732494671,1489]`) to `322/322` (signature `[3810581606,84]`),
then completed the production Home rewind in two bounded attempts. Cleanup
restored `1/322`, closed the created page, and preserved the two-page original
context. No live JPEG or image artifact was produced, and W2 capture was not
reached. The restored P1/P1b/P2/P3/P4
bounded proof paths and R2 approximate terminal policy remain current; they do
not guarantee universal cover JPEG recovery or full-resolution PNG output.
Earlier planning paragraphs are retained only as dated historical context.
## Capture auxiliary PNG deferral and browser-local one-hop comparison (2026-11-03)

Native capture still fixes the source crop and all proof snapshots at draw time.
`sourceCropPng` is encoded and transferred immediately because native output and
original-JPEG matching consume it. `fullSourcePng` and `targetCropPng` are no
longer encoded or transferred during ordinary selected materialization. Their
fixed Canvas objects are pinned as capture-local JSHandles in the same browser
task that encodes `sourceCropPng`; terminal inspection explicitly does not pin
auxiliary handles. Handles are disposed on success, PNG fallback, exception,
retry, and capture cleanup. Missing or failed pinning remains unavailable and
does not reread a mutable Canvas or reuse an older page.
Selected calls share one capture-local result handle plus an index, and the
already-transferred source data URL is removed from that browser-side result
object; no per-item handle or unbounded cache is retained.

For the cropped one-hop proof, Python sends the reconstructed JPEG, IDs/geometry,
and capture-local handles to Chromium. The pinned source/intermediate/target
snapshots retain the existing PNG `toDataURL` -> fetch/blob ->
`createImageBitmap` comparison inside Chromium; Python receives only the
existing comparison metrics. The
three exact pixel stages, smoothing settings, current-frame ROI proof, output
priority, and fail-closed conditions are unchanged. Synthetic Chromium tests
cover right/bottom and fractional crops, non-zero geometry, RGB and
transparent/alpha pixels, each stage's one-pixel mismatch, unavailable and
dimension failures, snapshot eviction after pinning, mutable source changes,
and handle cleanup. No real-site verification was run for this optimization;
no approved isolated LN target was supplied.

The production-fixture benchmark used the same fixed 960x1280 ordinary JPEG
inputs (text and colour) and the same cropped one-hop inputs from encoded
1448x2048 sources to 1443x2048 artifacts, with
one warmup and three measured captures per case on Windows 11 / Chromium
151.0.7922.34 (working adapter source SHA-256 was recorded in the benchmark
summary). Median capture totals were ordinary text 197.942 ms -> 163.400 ms
and colour 379.951 ms -> 295.860 ms; cropped text 856.481 ms -> 732.591 ms
and colour 2312.684 ms -> 1842.906 ms (old -> new). Native materialization
phase medians for those four cases were respectively 56.224 -> 22.557 ms,
107.031 -> 37.166 ms, 52.282 -> 17.156 ms, and 309.907 -> 77.855 ms.
The cropped comparison phase was 217.624 -> 173.932 ms (text) and
683.629 -> 448.221 ms (colour); the old source-PNG fetch phase measured
32.591/59.361 ms and is absent from the new path because the fixed source
handle is pinned directly (source pinning itself remains part of the new
capture). Ordinary auxiliary PNG encoding changed from 2 -> 0 and Python
transfer from 1,202,480 -> 0 characters (text), and 2,421,928 -> 0 (colour).
Cropped auxiliary PNG encoding
remained 3 -> 3 and browser PNG decoding 3 -> 3, deliberately preserving the
proof; Python transfer changed from 2,253,682 -> 0 (text) and 7,841,518 -> 0
(colour), while the old browser return/re-send amount was the same as its
Python transfer. All old/new artifacts and decoded pixel hashes matched;
cropped source/intermediate/final stages were available, dimensions equal,
exact, with zero differing pixels and zero maximum channel difference. Both
paths closed all 7/7 capture-created bitmaps in cropped runs and the final
capture-local handle count returned to zero.

The final validation selection was 255 Unit tests plus 182 tests from the two
BookWalker browser integration files: 437 passed, 0 skipped. Independent
review completed with no BLOCKING findings; Ruff, compilation, and diff checks
passed. Research/Probe and the full repository suite were not run because this
was site-local and did not change PoC or shared Core; no approved isolated live
target was identified, so live verification was not run.

## Regular edge-tile expected-count correction (2026-11-10)

The native trace still computes its first eligible `segmentExpectedTileCount`
using the first matching tile.  At mapping freeze, a bounded producer-side
check now corrects that value only when the existing value is non-null, coded
source and tile target dimensions are equal, and every source rectangle and
destination is an integer cell of one regular grid with right/bottom edge
cells.  The corrected count is `ceil(width/base_width) *
ceil(height/base_height)`.  Cropped source/target pairs, null expectations,
non-regular geometry, fractional or out-of-bounds rectangles retain the prior
value.  The Python complete-MCU bijection, provenance, pixel comparison,
JPEG-candidate matching, retry/generation/negative-cache logic, and PNG
fallback are unchanged; this is not a proof relaxation.

The synthetic 40x40 equal-source/target case with 16px regular tiles and 8px
right/bottom edges previously produced 9 tiles with expected=25 when the edge
tile was first.  The corrected trace produces expected=9 for both edge-first
and ordinary-first order, and the raw frozen mapping remains proven by
`analyze_purchased_mapping`.  A deliberately non-grid destination retains
expected=25 and is rejected by the analyzer.  Existing purchased-mapping
tests continue to cover missing, duplicate, out-of-bounds, interior-split,
cropped, null, and homogeneous fail-closed behavior.

The user's operational observation is that the 2026-11-03 capture-local
auxiliary PNG handle optimization reduced PNG fallback counts in practice;
that observation is separate from the synthetic timing/transfer benchmark
recorded in the 2026-11-03 section above and is not treated as proof that all
remaining fallback causes are timing-related.

A bounded live check on owned item 1890 (UUID omitted here) used an isolated
output and a created CDP page.  The product page had no pre-initialize
counter; the actual viewer anchor before the initial Home was 5/336.  The
driver rewound to 1/336 for capture, ended at 5/336, verified the same
counter/CID after a settle delay, and restored the created-tab count from four
to four after close.  The postfix run captured one JPEG (1451x2048) and two
PNGs (2048x1464).  The 2048x1464 mapping had 2944 tiles (2880 of 32x32 and
64 of 32x24); the vertical-column proof corrected expected=3904 to 2944 and
the complete mapping analyzer returned proven.  The two PNG artifacts and the
normal second-page JPEG were byte-identical to the baseline, so no JPEG-vs-PNG
Chromium RGBA comparison was triggered.  The bounded live output is isolated
under the worktree `.tmp` directory; no Catalog, ZIP, or existing browser tab
was changed.  Earlier CLI baseline runs did not record their pre-initialize
viewer counter and must not be interpreted as original-position restoration
evidence.

The same postfix mapping was still not reconstruction-ready because the
existing non-crop lossless path requires uniform tile dimensions; its
32x32/32x24 variants therefore remained PNG.  This gate is intentionally not
removed or weakened.  Any future equivalent-subtile refinement would need a
separate strict design and mandatory Chromium native-PNG RGBA comparison;
the narrowly bounded design below is the only subsequent implementation.

The subsequent narrow vertical-remainder extension accepts only the observed
single-axis shape where width divides by the base tile width and height has a
remainder.  Source and destination rectangles are checked independently per
x-column: starts must be unique and cursor-walked intervals must join exactly
from zero to H, with the independently calculated normal-height count plus one
remainder-height tile per column.  Missing, duplicate, gap, overlap, and
interior-width-split variants retain the historical expected count and are
still rejected by the complete mapping analyzer.  The accepted synthetic
vertical case produces six tiles from a 32x40 frame with 16x16 base tiles and
an internal 8px row; no actual tile count is substituted into the proof.

## Uniform codec refinement for proven equal-frame mappings (2026-11-10)

The live 1890 shape is now eligible for a separate codec-only refinement, but
only after the direct completed mapping is already proven and coded, visible,
source, destination, and native dimensions are all equal. A non-uniform tile
set is split into exact source/destination subtiles using the positive 8px-
aligned gcd of the observed widths and heights. The original mapping,
provenance, operations, and parent hash remain unchanged; the lossless codec
receives an immutable child mapping with its own hash and uniform tile shape.
The child count is bounded by the existing 16,384 tile-record limit and the
existing MCU-work limit before allocation. Cropped, scaled one-hop,
homogeneous, and other non-eligible mappings continue through their previous
path unchanged. The producer expected-count correction leaves a null expected
value unchanged; the refinement itself is selected only after the existing
analyzer has proven a direct, equal-frame, non-uniform mapping and does not
reinterpret an observed tile count as producer evidence.

An earlier post-refinement CLI invocation used the root editable installation
instead of this worktree and is excluded from evidence. The corrected driver
prepends the absolute worktree `src` path, asserts the imported adapter is
inside that worktree, and records the adapter and draw-trace SHA-256 values.
With that driver, the bounded 1890 run at anchor 5/336 (viewport 1920x1001,
DPR 1, tabs 4 -> 5 -> 4) proved the 2944-tile 2048x1464 mapping with
expected=2944. It produced JPEG for pages 2, 3, and 4; page 3/4 were the
previous PNG fallback cases. The original anchor/CID was restored exactly to
5/336 before closing the created page.

For pages 3 and 4, the baseline r4 native PNG and the r6 reconstructed JPEG
were decoded in the same Chromium `createImageBitmap`/Canvas RGBA path. Both
were 2048x1464 with zero differing channels and maximum channel difference
zero. The normal page-2 JPEG SHA-256 remained unchanged. The r6 output is
isolated under the worktree `.tmp`; no Catalog, ZIP, or existing browser tab
was modified.

The refined path requires coefficient selector equality and a mandatory
Chromium native-pixel comparison even when the ordinary final-pixel flag is
off. Unavailable comparison, any differing pixel, selector mismatch, bound
failure, or mixed-spread failure remains PNG/fail-closed. `lossless_jpeg.py`
was not changed and its complete-MCU, uniqueness, bounds, and provenance
checks remain authoritative. Synthetic tests cover exact 8px partition and
source-to-destination offset preservation, parent/child hash separation,
unsafe offsets/bounds/allocation, selector mismatch, unavailable/one-pixel
native comparison, and final-flag-off mandatory comparison. The corrected live
run verified the JPEG path; its same-Chromium RGBA result is recorded in
`.tmp/bookwalker-live-refinement-1890-20261110-r7/rgba-comparison.json`.

The final r7 timing keeps refinement, codec, native-pixel proof, and total
capture separate. Page 3 was 4918.791 ms total, including 81.14 ms refinement,
325.13 ms codec reconstruction, and 1489.81 ms native-pixel comparison; page 4
was 5523.189 ms total, including 26.25 ms refinement, 360.37 ms codec, and
1966.11 ms pixel comparison. These are proof-cost observations, not a speedup
claim; the pre-refinement PNG captures were approximately 2.85/2.80 seconds.

The bounded 1896 observation was not captured: strict direct entry observed
only maruyomi/unknown/subscription controls and no owned-reader control, so it
failed closed before viewer initialization. No viewer entry/page navigation or
capture occurred; no Catalog/ZIP writes occurred, the created page was closed,
and existing tabs were untouched.

The earlier bounded 1940 manual probe used the worktree adapter and captured
pages 2/300, 3/300, and 4/300 at viewport 1920x1001, DPR 1. Its recorded
anchor was 2/300 and it restored exactly to 2/300 with the same CID; all three
captures remained source-native PNG (960x1280). Existing debug reported
`selected renderer draw mapping identity unavailable` with no mapping ID or
proven mapping. This manual run is retained as a baseline observation only;
it is not evidence that a later mapping could safely be reused. Sanitized
results are in `.tmp/bookwalker-live-manual-1940-20261110-r2/summary.json`.

## Mapping-identity diagnostic history (2026-11-10)

To distinguish missing renderer history from a source-format or timing issue,
the adapter now keeps an observation-only, bounded history independent of the
transform trace: at most 16 canvas summaries and 128 significant events.
It records trace reset reasons, segment creation and clear-witness results,
active-segment eviction, aggregate ImageBitmap tile draws made without an
active segment, and bounded freeze success/null reasons. It retains only
metadata (canvas/source IDs, dimensions, content/reset versions, counters and
first/last operation positions); it does not retain image bodies, URLs, or
per-tile arrays. Diagnostic exceptions and truncation cannot affect native
selection, proof, JPEG choice, or PNG fallback. The readout is taken after
capture selection completes and is persisted as bounded sidecar metadata.

The synthetic browser test verifies reset-spanning history, `source_not_canvas`
and `no_active_segment` classification, active-summary eviction, and that
diagnostic failures do not change drawing. The `131 passed, 55 warnings` count
here is the historical diagnostic-only checkpoint, not the latest affected
suite result.

The one subsequent normal-Runner probe for owned 1940 used adapter SHA
`7abbb4a5e14497b561e8432af21b69dbde0d69cf04d03b1fc0e43830575e7140` and draw
trace SHA `a135af1d31ebb1f8d564e7fc456cae9f44fb49e2fe7d988ce9f2371fa7c48853d`.
The actual pre-Home anchor was 5/300 (not the product-page observation), and
the same counter/CID was observed after capture and after settling; tabs were
4 -> 5 -> 4. Pages 1/300 and 2/300 were JPEG; pages 3/300 and 4/300 remained
PNG. The isolated summary is
`.tmp/bookwalker-live-diagnostic-1940-20261110-r3/summary.json`.

For the target renderer source canvas 4, the history shows the same bounded
sequence on the PNG pages: an `orphan_tile_draws` aggregate begins after the
arm/reset epoch, approximately 1,200 ImageBitmap draws occur while no active
segment is present, `freeze_null` is recorded with reason `no_active_segment`,
and a following `clearRect` creates a segment and records a successful clear
witness. Later 1,200-tile active mappings are independently frozen and proven.
Across pages 2, 3, and 4 the aggregate orphan counts grew 1,200, 2,400, and
3,600; event and summary drops were zero for the relevant page-2 history.
Active-segment eviction was observed (five bounded eviction events), so the
diagnostic establishes a lifecycle/ownership race candidate, not proof that a
previous mapping belongs to the current renderer page. At the time of this
historical observation, no cross-reset mapping carryover, wait-only retry,
proof relaxation, or forced JPEG behavior was implemented; the observed
`no_active_segment` path was fail-closed PNG. The later approved fix is
described in the current-state section below and does not reuse old mappings.

The final bounded diagnostic complement used adapter SHA
`0aa75a260dc8f0c9f2d9c54946cc828f212a39b303f8833c7f01c587a291063f` and draw
trace SHA `31a7bb30de5cd397d9c09da06cc91eb969d2c476edbd2d2ca4824ca3e551f7d4`.
It began and ended at 5/300 with the same CID, viewport 1920x1001, DPR 1, and
tabs 4 -> 5 -> 4. Its four outputs were JPEG, PNG, PNG, JPEG. The isolated
summary is `.tmp/bookwalker-live-diagnostic-1940-20261110-r4/summary.json`.

For source canvas 4, immediately before `geometry_cleanup` (trace epoch 1,
operation 2512), the actual canvas was 960x1280, reset epoch 2, content
version 2404, with an empty active segment and the preceding full-clear
witness ending at content version 2404. Immediately before
`native_capture_arm` (epoch 2), the same canvas remained 960x1280/reset epoch
2/content version 2404 with no active segment. In epoch 3, the first orphan
tile operation was 15 and the last was 1214: 1,200 ImageBitmap draw attempts,
all 1,200 returned successfully, target canvas 4/reset epoch 2, target content
version 2404 -> 3604. The first observed Bitmap source ID was 17. At operation
1215, freeze reported `no_active_segment` for actual source canvas 4
(HTMLCanvasElement, 960x1280, reset epoch 2, content version 3604) while the
current renderer was canvas 3/reset epoch 2 at counter 2/300 and the same CID.
Operation 1216 then created the segment and recorded a full-clear witness at
content version 3605. The next target epoch repeated the same shape with
Bitmap source ID 28 and content version 3605 -> 4805; the following epoch used
Bitmap source ID 35 and 4806 -> 6006. These are lifecycle observations only;
they do not authorize joining the orphan draws to a later renderer mapping.

The diagnostic browser test now additionally exercises normal-vs-diagnostic
failure pixel equality, native mapping ID retention, Python analyzer proof,
event-ring overflow beyond 128 events, the 16-canvas summary cap, and the
32-key freeze-null counter cap. The test passes with the worktree source
explicitly selected (`1 passed, 130 deselected, 5 warnings`).

## Final independent validation (2026-11-10)

The lead independently reran the affected BookWalker selection with an
absolute worktree `src` path and the isolated r4 temporary base directory:

```text
cwd=C:/Users/kensu/projects/screenshot_crawler_starter/.worktrees/bookwalker-jpeg-fallback-20261110; $env:PYTHONPATH='C:/Users/kensu/projects/screenshot_crawler_starter/.worktrees/bookwalker-jpeg-fallback-20261110/src'; & C:/Users/kensu/projects/screenshot_crawler_starter/.venv/Scripts/python.exe -m pytest -q tests/unit/test_bookwalker_adapter.py tests/unit/test_bookwalker_original_capture.py tests/unit/test_bookwalker_native_capture.py tests/unit/test_bookwalker_native_source.py tests/unit/test_bookwalker_purchased_mapping.py tests/unit/test_bookwalker_lossless_jpeg.py tests/unit/test_bookwalker_terminal_match.py tests/integration/test_bookwalker_adapter_browser.py tests/integration/test_bookwalker_original_capture_browser.py --basetemp .tmp/pytest-lead-empty-boundary-20261110-r4
```

Result: 525 passed, 0 skipped, 1202 warnings in 87.65 seconds. The warning
set consists of the existing pytest-asyncio/Pillow deprecations plus one
pytest temporary-cache `WinError 183` warning; no test failed. The raw output is
retained at `.tmp/final-lead-empty-boundary-20261110-r4.log`. Full repository pytest,
Research/PoC suites, and an unrestricted live crawl were not run: this was a
site-local adapter change with no shared Core/PoC changes, and live checks were
limited to the approved bounded owned windows. The first CLI run without a
recorded original counter and the r5 wrong-import run remain invalid evidence;
r8/r9 are pre-final-classification, b359-source bounded observations only.
The final retained-flag classification was verified synthetically and was not
re-run live. Final adapter SHA is
`763ea4060630677deec31f9bbd160a0063694c061e0278fe6fdfe95de33eba10`; the
original-capture SHA independently confirmed by root/Reviewer is
`22677d2764e5c210f5f6711e7273d770b8042fce4f1bbc7d4a26651b7956d289`.
The three original ZIP SHA-256 values and sizes were independently unchanged.
The rollback boundary
for this change is the complete worktree change set back to baseline `f537930`;
no commit ID is recorded here.

## Empty-only capture-window retention (2026-11-10)

The approved behavior fix for the 1940 `mappingId=None` lifecycle is narrowly
scoped to an empty full-clear boundary. Normal geometry cleanup starts a new
capture window and may retain at most eight empty segments for one bounded
hop; native-capture arm may carry them through the second hop only after
revalidating the same canvas object, dimensions, reset generation, content
version, observer flush, context safety, and absence of unknown or unsafe
mutations. A retained segment is admitted only on the first fresh ImageBitmap
draw. Old nonempty active/completed mappings, native/source ledgers, and
snapshots are still purged. Explicit `__bookwalkerResetTransformTrace` remains
a complete reset with a new epoch.

The retained boundary keeps the original clear kind and witness; it does not
pretend that the boundary itself is a new draw. A fresh segment receives a
current creation order so historical clear operation numbers cannot make it
the first eviction candidate. A first fresh draw that throws, an object or
generation change, unknown/unsafe mutation, an extra hop, or a token mismatch
invalidates the retained path. A zero-tile retained segment cannot freeze a
mapping. Dimension-reset segments continue through the existing independent
legacy path.

All draw calls may carry a capture-window token for diagnostics, but the new
strict current-identity and mandatory native-pixel gate is enabled only when a
selected renderer call actually uses a retained empty boundary. That path
requires a current page/CID join and same-Chromium full RGBA equality; the
existing JPEG candidate uniqueness, raw response equality, MCU/provenance,
selector, mapping, native-source, and PNG fail-closed gates are unchanged.
Diagnostic history remains observation-only and bounded (16 canvas summaries,
128 events, bounded epoch counters); event/readout metadata includes the
capture-window token but is never proof authority.

Browser synthetic coverage includes the positive empty-boundary path and
no-clear, nonempty, mutation, two-hop, different-object, explicit-reset, and
zero-tile near misses. The positive mapping is proven by the existing Python
analyzer; near misses remain unproven or use the independent legacy
dimension-reset path. The affected BookWalker selection (including the
browser-backed capture file) passed 512 tests with zero skips in an
intermediate worktree run; later 516-test counts were also intermediate
snapshots. The final affected result is recorded in Final independent
validation below. The bounded live runs are evidence for their observed
windows only and are not a general success-rate estimate.

The retained path also performs one final common join in `finish()` for every
output route, including an exact original JPEG, reconstructed JPEG, and native
PNG. It rechecks the unique current capture-window token, current page/CID and
counter against the selected native calls, the same connected renderer canvas,
the selected source tuple, and an exact current-ROI atomic proof. A stale,
missing, one-pixel-different, or otherwise unavailable final join rejects the
old result. The single-part or exact-two-part same-page redraw exception above permits only one
fresh native attempt with new snapshots and complete final proof; other cases
raise UNKNOWN rather than returning an older native PNG. This final renderer proof is
separate from the JPEG-vs-native-PNG RGBA comparison; the latter remains a
codec/output gate and is not renderer identity evidence.

The current retained final-join tests exercise the real `capture_page` native
PNG route, a post-pin one-pixel mutation that must raise UNKNOWN, and an exact
original-JPEG return that still passes through the same final join. The ROI
baseline is pinned before native source materialization; both its parent and
the returned child JS handles are owned by the capture cleanup list. Selection
anchor continuity and the authorized initial content identity are required
before pinning. The synthetic copy-flood case also creates a nonempty old A
and an empty retained A before cleanup, creates a fresh B mapping with both
native snapshots, then performs 13 small renderer copies from each A; it
asserts no A mapping is created and the B mapping/snapshots remain retained.

## Post-review bounded 1940 live verification (2026-11-10)

The approved normal-Runner run used the worktree adapter SHA
`eda0185056a80ef9a47f0f70b743c48b02f2a44d0de0cec772b8b2aef3ce7557` and draw
trace SHA `3ef29be248cc06cc804e38d068a40cffe5979ba488c76ca1d1d6a01a816eec71`.
It began at the actual viewer anchor 4/300 with the same authorized CID,
viewport 1920x1001 and DPR 1, created one isolated page, and ended at 4/300
with the same CID after settling; tabs were 4 -> 5 -> 4. The isolated output
is `.tmp/bookwalker-live-diagnostic-1940-20261110-r5/summary.json`; no
Catalog/ZIP writes or existing-tab changes were made.

Pages 1/300 and 2/300 were JPEG (page 2 reconstructed JPEG); pages 3/300 and
4/300 remained source-native PNG. Thus the run produced 2/4 JPEG, unchanged
from the earlier r4 rate. On pages 3 and 4, the selected renderer draw still
had no mapping ID and the diagnostic history accumulated orphan ImageBitmap
draws (1,200 per page; cumulative 2,400 and 3,600) with `no_active_segment`
freeze-null observations. This confirms the approved empty-boundary path was
not evidenced as selected by this normal Runner sequence. It does not justify
wait-only retry, cross-reset nonempty mapping carryover, cap expansion, or
proof relaxation; the remaining ordering/ownership cause is unresolved and
must be investigated with a bounded lifecycle observation before another
behavior change.

The r5 component timings are intentionally separated: page 2 reconstructed
JPEG capture was 1,238.723 ms including 818.68 ms lossless evaluation, while
PNG pages were 375.752 ms and 368.402 ms. These are path timings, not a claim
that PNG is generally faster or that the proof path should be removed.

## Capture-window observability and compatibility hardening (2026-11-10)

The bounded capture-canvas WeakRef registry and its existing eight-entry cap
remain unchanged; the r5/r6 evidence did not prove a WeakRef-loss cause, so no
reference-retention change was promoted. If the capture-window hook is absent (for
example, an older injected script remains), geometry cleanup and native arm
fall back to the previous complete transform-trace reset; direct-one-hop
diagnostic reset failures cannot prevent either reset. The hook-absence browser
regression passes.

Diagnostic sidecars expose the current capture window through the sanitized
alias `capture_window_id` and include bounded `capture_window_begin` events;
the secret sanitizer still removes opaque token fields. The final retained
join is now included in the normal capture diagnostic metadata. These fields
are observation-only and never proof authority.

The follow-up r6 run started at 5/300 rather than the matched r5 4/300 anchor
and therefore is not a like-for-like success-rate comparison. It observed a
geometry-cleanup `hop=0` with no retained boundary after the canvas4 empty
segment was evicted by the active-segment cap before cleanup, then a native-arm
`hop=0` and `no_active_segment` orphan sequence. It also aborted later on the
existing strict-clear proof-part guard after two saved captures. This is a
bounded lifecycle observation, not evidence to weaken the strict proof or to
claim a regression; a matched-baseline decision is still required.

The retained final-join browser fixture separates `positive_codec` and
`positive_png`. The codec case uses a 1280x800 Python JPEG candidate, decodes
that same candidate in Chromium, swaps its two 640x800 tiles into a fresh
retained target, and verifies reconstructed-JPEG `spread_ready` plus the
retained final join. The PNG, mutation, and missing-selection-anchor cases
remain fail-closed as before.

The original-JPEG signature helper now marks its temporary 64x64 canvas as an
internal canvas, matching the existing ImageBitmap/full-resolution helpers.
Nine repeated browser signature calls leave the renderer transform-trace
active-segment and draw counters unchanged, preventing signature scratch work
from consuming the bounded active-segment ledger. Signature bytes and candidate
matching are unchanged.

## Latest bounded 1940 live verification (2026-11-10)

After the retained/J2 flag separation, the normal Runner was executed once
with worktree adapter SHA
`50f192b113dcfb92556ba9a85cd25e569e207ecd1272d152319286e0c2582f2a` and the
same draw-trace SHA
`3ef29be248cc06cc804e38d068a40cffe5979ba488c76ca1d1d6a01a816eec71`.
The actual starting viewer position was 4/300 with the authorized CID,
viewport 1920x1001 and DPR 1; the created page was closed and tabs were
restored 4 -> 5 -> 4. The isolated result is
`.tmp/bookwalker-live-diagnostic-1940-20261110-r7/summary.json`.

Pages 1/300 and 2/300 were JPEG (page 2 reconstructed JPEG). The run then
stopped fail-closed with `UnknownPageStateError: BookWalker retained capture
final renderer join failed` while processing the next page; pages 3/4 were not
saved in this run. Page 2's retained mapping was proven (1,200 32x32 tiles,
expected 1,200), and its capture-window history shows the retained empty
boundary and fresh segment. This is not a 4-page success-rate result and does
not justify relaxing the final join or any proof gate. The output is retained
for review; no Catalog/ZIP writes or existing-tab changes occurred.

## Retained final-join drift diagnostics (2026-11-10)

The retained final-join check now returns bounded failure diagnostics in the
same browser task as the atomic check: expected/actual geometry and content
versions, window/epoch/reset, renderer identity, CID/counter, and at most the
16 most recent renderer/native draws after the selected operation. The
diagnostic history read is performed only after the final join, so it cannot
insert an await before that proof. These fields are diagnostic-only and do not
relax the geometry, ROI, native-pixel, mapping, provenance, or JPEG gates.
The synthetic geometry-version drift case records the expected/actual version
and remains UNKNOWN.

## r8 bounded 1940 live verification (2026-11-10)

After the bounded final-join diagnostics were reviewed, one normal Runner
prefix run was performed with adapter SHA
`b359433054ba8a20fac2c7bac57e9b581a5b0bcad7db81fd8082cbba36883a7d` and draw
trace SHA
`3ef29be248cc06cc804e38d068a40cffe5979ba488c76ca1d1d6a01a816eec71`.
The actual starting position was 3/300 with the authorized CID, viewport
1920x1001 and DPR 1; restore returned exactly to 3/300 and tabs remained
4 -> 5 -> 4. The isolated result is
`.tmp/bookwalker-live-diagnostic-1940-20261110-r8/summary.json`.

All four saved pages were JPEG: page 1 original JPEG, pages 2--4
reconstructed JPEG. The reconstructed pages had proven 1,200-tile mappings
with 32x32 source and destination tiles, and each retained final join was
`exact=true` in the output manifest. Capture elapsed times were 1,977.943 ms
(page 1), 1,368.497 ms (page 2), 949.083 ms (page 3), and 1,093.997 ms
(page 4). Reconstruction evaluation totals for pages 2--4 were 868.17 ms,
536.31 ms, and 644.63 ms respectively; these are path measurements, not a
general speed claim.

Using Chromium 151.0.7922.34, the root-authoritative r8 comparison used the
saved source-native PNGs page 2 from r4, page 3 from r4, and page 4 from r5;
all were 960x1280 with zero differing pixels and zero maximum channel
difference. A supplemental worker comparison used page 3 from r5 as well and
also produced zero differences. The raw authoritative result is
`.tmp/final-lead-ax25-r8-rgba.json`. The page-1 control JPEG SHA matched the
earlier r4 control. This is a bounded success for the observed 3/300 start
window only; it is not a general rate estimate and no retry or proof
relaxation was added.

## r9 bounded reproducibility check (2026-11-10)

One final normal-Runner prefix was repeated from the same observed 3/300
anchor. It used the same adapter SHA
`b359433054ba8a20fac2c7bac57e9b581a5b0bcad7db81fd8082cbba36883a7d` and draw
trace SHA as r8, restored exactly to 3/300 with the same CID, and preserved
tabs 4 -> 5 -> 4. The isolated result is
`.tmp/bookwalker-live-diagnostic-1940-20261110-r9/summary.json`.

This run completed its bounded prefix with page 1 and pages 3--4 as JPEG, but
page 2 returned source-native PNG. Its lossless evaluation recorded
`selected renderer draw mapping identity unavailable`; the diagnostic history
recorded 2,400 orphan ImageBitmap draws and no active segment at native arm.
Pages 3--4 had proven 1,200-tile mappings and `capture_window_final_join`
`exact=true`; their JPEG hashes matched r8. This is consistent with a
timing/lifecycle-sensitive candidate/mapping availability case, not evidence
to weaken proof or to treat the r8 4/4 result as a general success rate. The
PNG result remains the intended fail-closed fallback, and no retry or further
live run was added.

## Capture-window retained flag classification (2026-11-10)

`captureWindowRetained` is now derived from the actual segment's
`retainedEmptyBoundary`, not from a canvas ID that merely appeared earlier in
the same window. The native-call flag prefers the completed mapping's explicit
classification; when mapping completion is unavailable it conservatively uses
the current retained segment, then the same-window carry history. Thus an
ordinary later full-clear segment is not promoted to the retained strict path,
while ambiguous missing-mapping cases remain conservatively guarded. Synthetic
coverage verifies retained=true, subsequent ordinary mapping/native-call=false,
and missing mapping with either a current segment or carry history retains the
strict guard. No proof or JPEG gate is weakened.

## 作品終了処理の巻頭紐付け・素材準備（2026-12-07）

第1巻の試し読みが期間限定無料版へ公式転送される場合に対応する。
`frontmatter.py`の`trial_redirect_content_id()`は、選択商品の正規URL・同一UUIDの
`trial_reading`・`?sample=1`入口から始まる主frame GETの3文書だけを認める。
302→`https://viewer.bookwalker.jp/browserWebApi/03/view?cid=<CID>&backUrl=<元商品URL>`→302→
`https://viewer.bookwalker.jp/03/30/viewer.html?cid=<同一CID>&cty=2`→200を厳密に照合する。
Location連続性・同じRequestのredirected_from・最終応答を要求し、Service Worker、POST、
別frame、query/fragment追加、別host、JSだけの遷移、証拠欠落は停止する。
通常Adapterの入口CID判定は完全一致のまま。巻頭Adapterだけが上記証拠で
初回入口を受け入れ、`_initial_content_id`を実ビューアーCIDへ固定する。
以後のnative描画/元画像・ページ変化・Home巻き戻しのCID証明はその実CIDに対して行う。
選択済みの商品URL/IDは変えず、`entry-provenance.json`を再検証して素材の
`source.trial_redirect`へ保存する。再利用時も証拠の形式・商品bindingを再検証する。
購入済み・まる読み・読み放題・`sample=2`操作へのfallbackは行わない。

2026-12-13「2.5次元の誘惑 1」の通常商品`1f89a4f6-8007-48e8-bbae-bff4ec52e939`で、
実際の試し読みが無料版CID`75b25218-bb13-4c74-a992-1e53f3e6665d`へ上記経路で転送された。
旧処理の`viewer content id does not match product content id`・0枚を再現した。
修正後の隔離出力`.tmp/bw-volume1-20261213/capture-085319/`では先頭13枚をすべて
844×1200のoriginal JPEGとして取得し、各ページのnative全画素一致・実CID一致を確認した。
元の通常版に対する試し読みを使用しており、無料版の商品入口から全文を取得したものではない。
診断scriptは`.tmp/bw_volume1_{entry,capture}_probe.py`、結果は同じ隔離rootの`result.json`。
続いて通常の`prepare_bookwalker_volumes()`を実運用管理rootへ第1巻だけ実行し、
`prepared / 13枚 / limit_reached`を確認した。世代は`34e9fa9753f54977848359471a9728ef`。
元の通常版への商品対応は保持し、`source.trial_redirect`の出所を保存できた。
第2〜25巻の24素材世代と全商品対応は処理前後で完全一致した。Catalog/Watchlistと完成品は変更しない。
実行scriptは`.tmp/bw_volume1_prepare_verify.py`、結果は隔離rootの`prepare-result.json`。
Unit/Qt/Chromiumの`test_bookwalker_adapter.py`・`test_bookwalker_reader_controls.py`・
`test_frontmatter.py`・`test_frontmatter_mapping.py`・`test_frontmatter_matching.py`・
`test_volume_builder.py`・`test_bookwalker_frontmatter_browser.py`で289 passed、通常Adapterの
browser-backed入口/初期化/商品/CID関連で27 passed（他71ケースは選択対象外）。
path parameter拒否の追加後にUnit/入口32件を再実行し、重複除外317ケースでpass、skip 0。
変更PythonのRuffとdiff checkもpass。Full suiteと既存Research/Probeテスト群は未実行
（BookWalkerの入口と素材サービスに限定。native captureの実装・共通Runnerは変更していない）。
合成302をroute.fulfillで返す初期browser試験はsandboxのネットワーク制限で失敗したため、
HTTP証拠の収集はbounded fake RequestのUnit、DOM選択と入口CID照合はChromiumで分けて検証した。
実HTTP302のRequest連鎖とnative画像取得は上記共有CDPのlive検証で確認している。

巻頭補完は既存Discoveryの正規シリーズ一覧を再利用する。全巻対応の著者は、
実巻1の選択商品（対象外なら有効な保存済み実巻1対応、なければ公開第1巻の一意な候補）の
静的な正規商品ページから一度だけ取得する。上下巻の2巻目だけの保存でも確定済みの先頭巻を使える。
先頭巻を特定できない場合は実巻1の商品指定を求める。対応付けの作品名・著者はBOOK☆WALKERをauthorityとし、
Work側の著者未登録・不一致や作品名の相違で保存を拒否しない。公開著者未取得も警告とする。
保存前にGUIへ双方の値と警告を表示し、明示確認後に公開書誌と差分を対応記録へ保存する。
Catalog/WatchlistのWork metadataをこの操作では変更しない。
掲載位置を実巻番号に使わず、明示巻番号または既存の第1巻判定、利用者による商品・版の確認が必要。
公開一覧の現行形式では上記section内の`.js-filter-sort-select`が`release`であること、
上下2件の`.t-c-list-main-total`が同一の全件範囲で、実商品数とも一致することを確認する。
旧sort/count形式も維持する。未確認の分割一覧は引き続き拒否する。
見出しの既知カテゴリ`(マンガ（漫画）)`と、一覧カードの`.t-c-tile-card__info.--label`で
一意に確認できた末尾レーベルを除いて作品名の差分を表示する。未確認・競合するレーベルや
作品名自身の括弧は残す。通常Discover Fullのシリーズ名抽出も同じ処理を使う。
登録済みシリーズURLが一つなら再利用できる。完全性を証明できない一覧と曖昧な版は
要確認となり、許諾済みローカル素材の実巻への紐付けを利用できる。

公開書誌の読み取りは専用の静的取得を維持する。利用者の明示続行指示に基づき、
GUIから確認済み商品の通常試し読みを先頭から取得する独立経路を追加した。
GUIの準備ボタンは、未紐付けの話統合巻でも公開巻選択から開始できる。
商品・版確認と紐付け保存が成功した場合に限り、選んだ実巻の準備へ続ける。
選択の取り消しでは取得せず、処理中・既存巻ZIPのコピー行等の無効理由はtooltipで示す。
終了処理の素材準備起動は全巻対応表を開く。公開一覧を一度取得し、各実巻の明示巻番号候補を推定する。
特装版等は自動推定から外すが、手動では全公開商品から別巻番号・版も選択できる。
単巻GUIの「公開巻を選択…」も全公開商品から選べる。上下巻など数値番号がない商品も、
実巻と選択商品を表示した確認理由の入力後に`allow_volume_override=True`で保存する。
全巻表での商品変更は行の対象チェックも入れ、未推定の行に手動選択を案内する。
保存済みの有効な手動対応は維持し、番号不明・複数候補は自動確定しない。
手動の別巻対応は同じシリーズの商品と代表著者の確認後に明示承認して保存し、元の公開巻番号を記録する。
`read_mapping_authors()`は先頭巻の代表著者を確認画面用に一度取得するだけで対応を書き込まない。
確認画面は作品名・代表著者と確認元商品・全巻の商品対応をまとめて表示する。
`confirm_mappings(expected_authors=...)`は確認済みの代表商品ID・入力/CASを検証し、
保存時に公開ページを再取得しない。確認前取得のないサービス呼出しも代表商品の一回だけ取得する。書誌は
`public_series_title/public_author/metadata_authority=bookwalker_public/metadata_warnings`として保存する。
代表著者には`public_author_scope=representative_first_volume`と`public_author_source_url`を記録し、
全巻の著者を確認済みとは扱わない。旧記録は変更せず、未変更の確定対応もそのまま維持する。
著者未登録・不一致、作品名差分、公開著者未取得での保存と、承認取消時の無書込を
人工Catalog・Qt offscreenで検証する。保存後の警告は表の状態tooltipで再表示できる。
2026-12-07に実Work「隙間」（著者未登録）の保存済み4巻設定と実公開書誌を使い、
通常Catalog/Watchlist/管理設定を書き換えない隔離管理rootへ全4巻の対応保存を確認した。
全巻の`public_author=高妍`、`public_series_title=隙間`と未登録警告を保存できた。
記録は`.tmp/bw-metadata-verify-fee948ff8fce4b9e8bbbba5ad3b0b40d/result.json`。
関連Unit/Qt 47件と公開書誌のChromium Integration 2件がpass、skip 0。
`select_product()` の通常CLI/単巻経路は従来の同番号候補を維持し、全巻表の保存経路だけで任意対応を許可する。
一括取得は確定対応と巻別枚数を受け取り、単巻の試し読み専用サービスを同時に一つだけ実行する。
全処理中はCatalog job lockと素材準備ロックを保持し、巻間は既存のsite runtime設定で待機する。
準備済みは画像SHA検証後に再利用し、アクセス拒否・入力や未処理巻の対応変更・cancelでは後続を止める。
巻固有の画像/入口エラーは失敗として次巻へ進み、予期しない接続等のエラーは全体を停止する。
完了済み世代は保持する。全巻表の推定・手動修正・atomic swap・重複拒否・巻別枚数・再起動後の
対応復元・正常素材の再利用・途中失敗/停止/cancelは人工Catalog/画像とQt offscreenで検証する。
`site_adapters/bookwalker/frontmatter.py` は既存Adapterのstrict entryをTRIALに限定し、
商品自身のaction scope内で一意・安定した試し読みcontrolだけを選択する。
遷移前に紐付けた商品IDを固定し、別商品またはviewerへの商品ページredirectも拒否する。
購入済み、まる読み、subscription、汎用readerへはfallbackしない。商品IDの照合、
初期巻き戻し、native JPEG/PNG/WebPのcapture proofとfail-closedは既存実装をそのまま使う。
素材経路はnativeモードを固定し、元JPEG・検証済み可逆再構成JPEGを従来どおり最優先にする。
それらが成立しない場合は既存のRGBA完全一致検証付きロスレスWebPを使う。
codec検証に失敗したnative PNGは保持できるが、描画Canvas/Locator screenshotへは切り替えない。
`capture_page()`がNoneならUNKNOWNとし、Coreの例外処理から`get_capture_targets()`を要求されても
UNKNOWNで止める。通常のBookWalker crawlのfallbackは変更していない。
素材出所は`capture_policy=source-native-full-pixel-v2`とし、旧policy素材の黙示再利用を防ぐ。
旧方式は準備表に表示し、「未準備巻を選択」に含める。画像や要求枚数の変更は既存の再承認契約を使う。
取得枚数の既定13枚は`DEFAULT_MATERIAL_PAGES`から共用する。全巻準備表は前回要求と13枚の
大きい方を初期値とし、以前の10枚/12枚には戻さない。画面内の明示編集は1〜20枚で保持する。
既存素材は表示だけでは書き換えず、再準備の承認時に指定枚数で新世代を作成する。
13枚の初期値修正とQt回帰（121 passed、skip 0）、保存先構造の詳細は`00_core.md`に記録する。
この初期値修正では新たな実サイト取得はしていない。
作品フォルダー名用の公開書誌取得は`maintenance/volume_builder/output_naming.py`に置く。
通常巻の一意な連続番号から全巻数、先頭通常巻の商品ページから公開著者を読み、公開作品名と
出所URL/digestを巻設定へ保存する。特殊版は巻数に含めず、著者未取得は拒否する。
番号不明・欠番・重複の場合は、同じ最新のシリーズURL/digestに対する保存済みの手動商品対応が
通常商品全件（下記の確認済み無料重複を除く）を重複なく1から連続する実巻へ対応付けている場合だけ使える。開始話bindingを確認し、
公開著者読取後も同じ対応かを再検証する。素材取得は不要で、商品順から番号や巻数を補わない。
未選択の無料商品に実確認済みの`【期間限定無料】`が一つだけある場合、その表記だけを除いて
空白正規化したタイトルが、同じ最新一覧に対する確定済み通常版1商品と完全一致すれば、
フォルダー名の巻数から重複として除外できる。全実巻の有効な対応と残り全商品の網羅を要求する。
別の版表記は保持し、通常版が未確認・複数対応・別タイトル・別版・未対応の7.5巻等は除外しない。
`bookwalker_temporary_free_counterpart_title()`はこの巻数確認にだけ使用し、Discoveryの
special/accessや商品の同一性、素材の紐付けは変更しない。
2026-12-13のseries218542は通常25巻＋無料版1商品で、旧処理は手動対応でも全26商品を要求して停止した。
修正後の通常`read_output_naming()`で公開一覧・代表巻の著者を確認し、保存済み通常25巻の対応から
`2.5次元の誘惑_橋本悠_全25巻(完結)`を取得した。証拠は`.tmp/free-edition-folder-name.json`。
reader・素材取得、巻設定の保存、完成品の再生成は行っていない。
関連Unit/Qtは282 passed、skip 0。無料重複の例外と、別版・小数巻・対応不足・旧一覧・読取中変更の
拒否を確認し、変更PythonのRuff/diffもpassした。公開DOMとreaderは変更していないため、
追加のChromium Integration・Research/Probe・full suiteは未実行。詳細な変更範囲は`00_core.md`を参照。
GUIはフォルダー名未設定で、有効な保存済み商品対応またはWatchlistのシリーズが一意なら
初回読込・設定保存・商品対応画面終了時に自動取得し、CAS付きで保存する。
全巻対応画面の取得済み一覧と先頭巻の著者を使える場合は再取得しない。
既存の名前は自動更新せず、取得元不明・複数候補・書誌取得失敗でも設定を上書きしない。
取得元指定・再取得用のボタンは残す。未保存の名前や完結チェックはGUIの生成前に
巻設定ごとCASで保存し、巻頭付き生成の保存済み設定比較による誤停止を防ぐ。
本当に設定が異なる場合は停止し、「入力を再読込」で開始話・最終収録話・フォルダー名を確認する案内を表示する。
2026-12-09の検証は`00_core.md`を参照。公開DOM・reader・captureは変更せず、実サイトの再取得は未実施。
2026-12-08にseries 356531の通常公開Pageで『緑の歌 - 収集群風 -』の「下」「上」2商品を確認した。
一覧先頭は下巻であり、並び順を採番に使わない。記録は`.tmp/green-wind-public-products.json`（商品書誌のみ）。
静的GETを使う通常の`preview_frontmatter_series()`の初回通信エラーはsandboxの`connect EACCES`だった。
制限外で同じ通常処理を使い、上下巻2商品と公開著者「高妍」を確認した。
公開書誌と一覧digestは`.tmp/green-wind-public-verified.json`に保存した（画像・認証情報なし）。
同じ実公開書誌を用い、隔離Catalogの合成話ZIPに対する通常の`confirm_mappings()`で
実巻1→上／実巻2→下を保存し、`read_output_naming()`で全2巻と著者を取得した。
巻設定の保存・再読込後、`output_names()`で
`緑の歌 - 収集群風 -_高妍_全02巻(完結)`のプレビューを確認した。
結果は`.tmp/green-wind-manual-live-result.json`。通常Catalog/Watchlistの書込、reader操作、
素材取得、完成ZIPの生成は行っていない。Qtの画面操作は人工書誌の回帰で確認し、実書誌のサービス検証と区別する。
上下巻の自動候補を作らず、手動選択・取消・保存復元・一括準備への受渡し、フォルダー全巻数反映、
不完全・旧一覧・別シリーズ・著者読取中の対応変更拒否を人工CatalogとQtで確認した。
関連166 passed、skip 0、変更ファイルRuff/diff pass。詳細と変更ファイルは`00_core.md`を参照。
完結は利用者のチェックであり公開巻数から推定しない。2026-12-08にseries 509999で
「隙間」「高妍」「全4巻」を確認し、利用者指定の`隙間_高妍_全04巻(完結)`を保存した。
readerは開かず、試し読み素材やCatalog/Watchlistの作品書誌は変更していない。
出力・バックアップ移動後の再生成・検証記録は`00_core.md`を参照する。

2026-12-07の旧ログでは`sourceRect.width=720.5`に対し、JS materializerは721px、Pythonの
`round()`は720pxとなりnative画像が不一致扱いになっていた。通常nativeと再描画の検証3箇所を
`math.floor(value + 0.5)`へそろえ、.5を含む幅・高さの回帰テストでnative WebP取得を確認した。
描画・元画像のprovenance条件やJPEGの証明は緩和していない。
2026-12-08のseries 509999の再調査では、試し読みの表紙・本文は1441×2048のImageBitmapを
rendererへ直接描画していた。元JPEG応答も取得でき、中間canvasを必要としなかった。
停止要因は二つあった。一つは見開きの初期anchor照合がcanvas source用のID/version/snapshotを
全drawに必須としていたこと。直接ImageBitmapでcanvas ID/versionがない場合だけ、それらと
snapshotの明示nullを認める。key欠落、source ID/op/epoch/矩形/renderer stampの不一致は拒否し、
canvas sourceの証拠不足は従来どおり拒否する。診断のmismatch判定も同じ基準にそろえる。
もう一つは、途中の保存読書位置からHomeで戻った後も以前のdraw履歴が残り、表紙を複数矩形と
誤判定すること。巻頭専用AdapterのHome操作直前で既存のgeometry cleanup/native armを行い、
表紙用direct証拠収集を有効にする。通常のCID/カウンター/描画変化/安定フレーム検証と
Home上限・deadlineは維持する。任意のfillRectをfull-clear証拠に昇格させてはいない。
通常crawlのHome操作は同じキーボード操作のまま。portrait化やunionガードの解除はしていない。

巻頭専用の元JPEG選択では既存64×64 signatureを前処理として残し、選択した全候補とnative
source PNGをブラウザで原寸decodeし、全RGBA画素の差が0であることを追加で必須にする。
cache hitでも再比較する。1画素差、比較不能では元JPEGとして返さず、検証済みnative経路へ進む。
`original_match.full_pixel_comparisons`に寸法・差分数・最大差と成否を残す。
通常Adapterの従来のsignature-only元JPEG判定はこの変更では置き換えていない。
直接ImageBitmapのnullはその描画方式の証拠形であり、canvas lineageの欠落を許す一般例外ではない。

実サイトでは共有CDPの専用Pageと通常viewportで各巻先頭12枚を直列取得し、全4巻計48枚が
1441×2048の`original_jpeg`、全画素完全一致、`limit_reached`で成立した。
最後の見開きによる余分な1枚は一時manifestにあっても公開対象の12枚には含めない。
記録は1巻`.tmp/bw-trial-prefix-control-97505db352ed42ce9d2cb1cc75f689c5/result.json`と
2〜4巻`.tmp/bw-trial-volumes-b0883570627d4837b31b2b43fa7525e3/result.json`、各capture manifest。
初期の描画方式観測は`.tmp/bw-trial-cover-probe-aa262d4759454726a48f356cd2843eb7/observations.json`。
Catalog/Watchlist/既存素材/巻ZIPは変更せず、取得出力は隔離した。読書位置は通常viewerが保存する。
他作品・別viewer構造・購入済み表紙への一般化や、実素材での本文照合精度の保証はしない。
再取得はGUI「BOOK☆WALKER 全巻の対応・巻頭素材準備」で「全巻を選択」し、
「準備済みも再取得（先頭画像の変更を承認）」をONにして「3. 選択巻を一括準備…」を実行する。
紐付けが保存済みなら再設定は不要。旧policyは「未準備巻を選択」でも対象になる。
2026-12-08の変更ファイルは`site_adapters/bookwalker/{adapter,frontmatter,original_capture}.py`、
`maintenance/volume_builder/frontmatter_bookwalker.py`（いずれも`src/screenshot_crawler/`配下）、
`tests/unit/test_bookwalker_native_capture.py`、`tests/unit/test_volume_builder.py`、
`tests/integration/test_bookwalker_frontmatter_browser.py`。対応READMEと`note/00_core.md`・本noteも更新した。
関連Unit/Qt/Chromiumは637 passed、skip 0。実行対象は上記3テストと
`test_bookwalker_adapter.py`・`test_bookwalker_native_source.py`・`test_bookwalker_original_capture.py`
（Unit）、`test_bookwalker_original_capture_browser.py`・`test_bookwalker_adapter_browser.py`
（Integration）。ログは`.tmp/bw-trial-affected-final.log`。変更PythonファイルのRuffとdiff checkもpass。
人工fixtureではHome巻き戻しの同一canvas再利用、直接ImageBitmapの単ページ/見開き・arm後の取得、
明示nullと欠落の区別、元JPEG全画素比較の1画素差・比較不能・cache hit後の差分拒否を検証した。
Live集計と保存JPEGのmagic/寸法/SHA再検証は`.tmp/bw-trial-validation.json`（4巻48枚）。
今回のfull suite/Research/他作品や購入済みreaderのliveは未実行。BookWalker内の限定修正につき、
既存の厳密なcanvas proof・retained redraw・native/JPEG・初期巻き戻しを含む上記の影響範囲を選んだ。
実素材と取得済み本文の照合、完成ZIPの再生成はこの取得検証には含めない。
2026-12-07の関連Unit/Qt/Chromiumは375 passed、skip 0（BookWalker native/JPEG/元画像、素材専用経路、
終了処理全体を含む）。Full suiteは対象外サイトのブラウザ検証の長時間実行のため途中停止した。
Windowsの長いテスト保存先で発生した7件は短いbasetempで再通過した。
接続と専用Pageは素材サービスが共有BrowserSessionで所有し、既存Chromeや他タブは閉じない。
既定13枚（1〜20枚）の保存後に次ページへ進む前に停止し、`limit_reached` と実ENDによる
`source_exhausted` を区別する。manifestは商品ID/URL、利用者の実行指示、画像SHA/形式/順序を持つ。
公式の保存・再利用許諾を独立確認したとの扱いにはしない。
人工Chromium fixtureで公開一覧と選択商品のGET、reader遷移や先読みの抑止を確認した。
追加経路は人工trial/owned/maruyomi control、指定枚数と見開き、短い提供終了、UNKNOWN、
同一内容停止、商品redirect拒否、協調cancelとHTTP 429での停止、専用Pageのみのcloseを検証。
2026-12-07にseries 509999の実サイトで`read_series()`から全4巻を取得し、
各巻の候補が一意に対応すること、選択商品の公開著者「高妍」を確認した。
同じ対象でDiscover Fullの全4商品の読み取りも確認した。隔離結果は
`.tmp/bw-frontmatter-listing-result.json`（公開商品ID/巻番号/著者のみ、画像なし）。
新旧一覧の完全性・不正URL・重複拒否、作品名の未確認括弧の保持を人工Chromiumで検証した。
strict native経路での素材取得成功は上記4巻で確認済み。実素材と取得済み本文の照合精度は未検証。
通常crawl、取得権限、Batch、quotaの既存経路は従来どおり。
