# マンガPark — Free-only Site Adapter Runbook

**Status: IMPLEMENTED / SYNTHETIC E2E VERIFIED (2026-12-06 JST)**

Site key: `mangapark`  
Implementation branch: `feat/mangapark-free` (着手時の最新 `main` から作成。既存同名branchを上書きしない。mainへ自動mergeしない)  
Progress / evidence: [PROGRESS.md](PROGRESS.md)

## 1. 目的・スコープ

既存 screenshot_crawler に独立したマンガPark Site Adapterを追加する。

```text
Watchlist / GUI URL登録・プレビュー
  → Full / Incremental Discovery
  → Catalog
  → Batch Plan / Batch Run (free / direct)
  → Viewer / Runner
  → Manifest / ZIP / Catalog status
```

- Discovery は無料話に限定せず、公開一覧の全話（free / quota / paid / unknown）を認識・登録する。実行は現在の無条件無料かつ available の話のみ。
- ユーザー指定の初期サンプル: https://manga-park.com/title/31705
- **ユーザーの実操作ではWeb版でもチケット利用が可能。** 以前の計画で参照した公式FAQのFREEコインに関するアプリ限定の説明を、Web版のあらゆるチケットが利用不能という根拠にしない。FREEコインとWeb上のチケットが同じ仕組みかどうか、条件、残量、回復、消費、閲覧期限、アカウント差は未調査。Web quota対応の可能性を明確に残す。
- 今回は quota の分類のみ。チケットの利用、残量確認を目的とするReader入場、消費・回復管理、既存レンタル・購入済み権利の利用、grant-only、resource pass、ログイン操作、購入等は対象外。将来のチケット対応を別runbookで行う。チケットの仕様未確定を今回のblockerにしない。
- 既存 Core / Catalog / DiscoveryService / Batch / Runner / Packager / GUIの契約を維持。共通スキーマ変更や他サイト改造・過剰な共通化は行わない。
- 自動保存は権利者・サービスの許諾範囲内のみ。無料閲覧と保存許諾は別である。許諾が不明な場合は合成・自作素材で実装とE2Eを確認し、live captureはNOT VERIFIED/BLOCKEDとする。アクセス制御・DRM・利用制限を回避しない。

## 2. Authority・参照実装・作業体制

着手時に `AGENTS.md` とそのauthority order、Browser Session policyを確認し、以下を読む。runbookは上位仕様を上書きしない。

- `docs/SPEC.md`, `docs/ARCHITECTURE.md`, `docs/DISCOVERY_AND_BATCH.md`, `docs/ACCESS_CONTROL_AND_PACING.md`, `docs/DECISIONS.md`
- `docs/CAPTURE_STRATEGY.md`, `docs/SITE_ADAPTER_GUIDE.md`, `docs/TEST_STRATEGY.md`, `docs/CODEX_IMPLEMENTATION_GUIDE.md`, `docs/MULTI_AGENT_SITE_ADAPTER_WORKFLOW.md`

最新mainの以下を参照する。サイト間のシステム同一性は前提にしない。

| 領域 | 主な参照先 |
| --- | --- |
| 全体構成・phase・登録/E2E | [championcross-free](../championcross-free/README.md)、[herosweb-free](../herosweb-free/README.md) |
| 数字の作品/話ID・Discovery | `site_adapters/comicfuz/discovery.py`、`site_adapters/yanmaga/discovery.py` |
| 行単位access分類・fresh preflight | `site_adapters/yanmaga/`、`site_adapters/comicfuz/` と各free-only runbook |
| 全件性・順序・登録 | `site_adapters/herosweb/`、`site_adapters/younganimal/`、Championcrossの現行実装（存在する場合） |
| Viewer・終端・保存品質 | Hanayume / Younganimal / ComicFUZのadapterと現行テスト、capture方針 |
| Site Policy | 各サイトの初期free-only契約（現行quota対応部分を移植しない）、`site_policies/base.py` |
| CLI / GUI | `cli.py`、`registration/resolver.py`、`registration/draft.py`、関連registry・GUIテスト、`crawler.yaml` |

表中のsource pathは `src/screenshot_crawler/` 配下。実際のファイル/registry名は着手時確認する。最新のComicFUZ、Yanmaga、HERO'S WEB等は既にquota・既存grant対応を含むので、コピーで今回のfree-only境界を破らない。

`docs/MULTI_AGENT_SITE_ADAPTER_WORKFLOW.md` に従い、Lead/root、Explorer（read-only）、Implementer（唯一のproduction writer）、Reviewer（独立read-only）、Tester（必要な独立E2E）を使用する。実際のmodel/role設定の利用可否を確認し、silent substitutionはしない。Leadが各phaseの証拠・変更範囲・テスト・受け入れ条件・checkpointを示し、material diffはReviewerのBLOCKING 0を経て次へ。共有Chromeのoperatorは同時に一人。調査だけで止まらず、外部blockerのない範囲は最終phaseまで実施する。

## 3. マンガPark固有のDiscovery契約

### 3.1 アクセス区分（ユーザー指定）

完全に読み込まれ、対象話のidentityが確認できた正規の一覧rowについて、次の順序で判定する。

| Freeバッジ | 対象rowの日付 | access_mode | 今回のBatch |
| --- | --- | --- | --- |
| あり | あり | free | direct候補 |
| あり | なし | free | direct候補 |
| なし | あり | quota | skip |
| なし | なし | paid | skip |
| 不明、未読込、競合、構造変更 | 任意 | unknown / 不完全一覧ならDiscovery失敗 | skip |

- **Freeを日付より優先する。** 完全な正規rowにFree表記がなく、日付がある場合はquota、両方ない場合はpaidというマンガPark固有ルールを採用する。quota=Web利用不能とは解釈しない。
- Freeは画像・alt・DOM等の可能性がある。正確な現行バッジ構造と対象rowへの帰属をPhase 01で確認する。単なるページ内文字列、別row/作品バッジ、部分一致、画像読み込み失敗、ログイン済み個別権利をFreeの根拠にしない。
- 日付は対象話の一覧上の日付フィールドだけを使う。作品全体の更新日やバナー、隣接row、任意の日付文字列は無関係。日付がないことと日付取得不能を区別する。掲載日を `free_until`、`access_granted_until`、回復時刻に流用しない。
- Freeが現時点で新規の権利消費不要の直接閲覧を意味することを通常の閲覧手段で確認する。明確なアクセス制限と競合する場合はunknown/skip。日付有無で分類してもチケットの種類や利用条件を推測しない。
- 正規rowで未知のバッジ・状態・競合が観測されたらunknown。rowが不完全、一覧全件性が不明なら完全Discoveryを失敗させる。unknownで既存の既知権利を利用可能と推定しない。
- free / quota / paid / unknown と available は別概念。quota/paidは掲載中でも実行対象外。新着・無料キャンペーンの変更を再Discoveryで反映し、取得済みステータス・Artifactを維持する。明示的な期限が確認できない限り期限を捏造しない。

### 3.2 Identity・全件性・順序

- Work URL候補: `https://manga-park.com/title/<numeric-id>`。指定URLのwork ID候補は31705。canonical host/path、末尾slash、query、redirect、必要な正規化をPhase 01で確認し、既存登録ルールに従う。未確認の別host/path、credentials/port、異なる作品への遷移は拒否する。
- Episodeのnative ID、canonical reader URLまたは既存SourceTargetで表せる安定locatorを調査する。 `<work-id>:<episode-id>` をexternal_idの第一候補とするが、実測と既存契約に従い確定する。タイトルや配列indexを永続identityにしない。作品違い・話違いを検出する。
- 作品タイトル、話タイトル、native ID、一覧の元順序、正確な全体positionを保持。ローマ数字、分割話、前後編、番外編、エピローグ、同名話を数字抽出で並べ替えたり統合したりしない。画面の方向と既存Catalogのposition契約を確認し、古い順の全体positionに整合させる。
- 最初の一覧、ページング/追加読込、重複/欠落、終端、宣言件数（存在する場合）、DOMの表示/非表示の重複、同一workを検証する。全件性を立証してからrecordsを返す。full/incremental双方で既存契約どおり更新。範囲取得はglobal positionが証明できる場合のみ。不完全な一覧から既存Sourceのunavailableを誤更新しない。
- Catalogへのwriteは既存DiscoveryServiceのみ。手動タイトル、scope/exclusion、既存Item・Source・Artifact履歴、work_keyを維持する。別サイトItemを自動mergeしない。

## 4. Viewer / Capture・Batch契約

### 4.1 Viewer

- 既存shared Crawler ChromeへCDPで接続し、Playwright Page/Locatorを使用。AdapterからChrome起動、profile選択、CDP接続を行わない。
- Phase 01で正規の無料閲覧入口、話単独URLの有無、現在の作品/話のidentity、通常のページ移動、描画方式、先頭への移動、見開き/縦横、本文・広告・空白、END/NEXT_CONTENTを確認する。他サイトと同一Viewerと仮定しない。
- 保存が許諾された素材のみ、既存capture品質方針（正当に提供されたsource-native formatを維持、許可された描画画素をlossless WebP/PNG、必要なら許可された本文範囲のscreenshot）を適用する。証明できないoriginal/native品質を主張しない。保護機能の解除、暗号/スクランブル等の保護回避、非公開取得経路の探索・利用は行わない。自作/合成素材を標準テストに使う。
- ページ順・完全性・本文範囲・描画安定・正確なENDを検証する。途中失敗、同一ページの繰返し、未確認END、異なる話への遷移、不完全spreadを成功にしない。次話を自動で開かない。既存max_pages/same-content guard/有限retry/AccessGuard/pacingを維持する。

### 4.2 Free-only Site Policy / Batch

- `MangaparkSitePolicy`、`site = "mangapark"`。既存catalog orderingを使い、available=trueかつaccess_mode=free、既存期限条件を満たすものだけdirect候補とする。quota / paid / unknown / owned / active rental / grant / unavailable / 未知modeは対象外。resource候補、grant-only、cooldownを新設しない。
- Discovery時点のfreeは古くなりうる。対象の正規identityと現在の無条件freeをReader entry前に再確認する。直接入場が非消費と実証される場合のみdirect URLを利用し、証明不足なら安全な一覧の読取専用preflightを用いる。非free/不明な対象を試しに開かない。manual crawlも同じfree-only境界を維持する。
- 自動チケット消費の疑いがあるentryは実行しない。チケット、コイン、購入、レンタル等のボタンを押さない。意図しない権利消費や課金を起こさないことをphase gateにする。通常のアクセス拒否、403/429、CAPTCHA/WAF、login gate、消費不明などは既存stop契約に従いfail closed。retryを許容するのは既存仕様と非消費の根拠が揃う場合だけ。別話/別resourceへの暗黙fallbackは禁止。
- Planner/Executor/Runner/Packager/進捗/停止・再実行/Manifest/ZIP/Catalog statusは共通経路を使う。成功したpack/finalizeのみcompleted/Artifact更新。失敗は既存pending契約に従い、既存成果物を破壊しない。再実行で完了済みを除外。fatal stop以降の後続候補を開始しない。

## 5. 想定変更範囲

```text
src/screenshot_crawler/
  site_adapters/mangapark/
    __init__.py
    discovery.py
    adapter.py
    access.py
    README.md
  site_policies/mangapark.py
tests/
  unit/test_mangapark_*.py
  integration/test_mangapark_*_browser.py
note/<nn>_mangapark.md
```

必要なら既存site-local capture hookを追加する。実際のファイル分割はPhase 01で決め、単純な処理を過剰分割しない。
既存CLI registry（manual Viewer、Batch Viewer、Discovery、Policy）、必要なpackage exports、`crawler.yaml`、GUIのsite選択・URL自動判定・URLリスト追加・preview・exclusion・save等を最小限更新する。実測済みの対応だけ公開する。episode URL入力は正確なwork解決が証明された場合のみサポートし、それ以外は明示エラー。
Coreにsite名のifを追加しない。Catalog schema、他サイト実装、通常運用のwatchlist.yaml/catalog/library、ブラウザ設定を改変しない。既存hookで解決不能ならLeadが具体的根拠と最小案を記録してレビューする。

## 6. 実行フェーズ・レビューゲート

各phaseの開始/完了/再開点でPROGRESSを更新し、観測/仮説/未知を区別する。未検証をPASSにしない。

### Phase 01 — Site Probe / 契約確定

- 指定作品の通常の公開一覧でcanonical work/episode ID、全件列挙・順序、Free画像等のrow単位の構造、日付ありquota/なしpaidを確認する。ユーザー報告のWebチケット利用可能性を記録するが、今回の調査で実際にチケットを使ったり非free話を開いたりしない。
- Freeの正当な非消費閲覧入口、Viewer identity、通常操作・layout・END、保存許諾を確認する。必要なら第二作品を少数比較し、未観測の状態は明記。ログイン済みprofileだけを無条件無料の根拠にしない。
- Gate: 分類表・URL family・全件性・safe entry・対応Viewer状態の根拠をPROGRESSに記録。未確認selector/意味は本番契約に固定しない。実サイト保存許諾不足ならfixtureで続行。

### Phase 02 — Discovery / Catalog

- URL parse・作品解決・全件列挙・access分類・position・external ID・既存DiscoveryService・full/incremental・完全一覧preview/exclusionに必要な情報を実装する。
- Tests: Free+日付 / Freeのみ / 日付のみ / 両方なしの正常row、画像Free、隣接rowの日付、未知バッジ、未読込・競合、別work/host、欠落/重複/件数不一致、終端不明、timeout/429、ローマ数字・分割話・同名・番外編、free 0件、既存Source/手動タイトル/取得済み状態保持、access変化。
- Gate: 全件性・順序・分類・Catalog更新がfixtureで正確。不完全一覧は既存Sourceを誤ってunavailableにしない。可能な許可済みlive metadata照合の結果を明記。

### Phase 03 — Viewer / Capture

- 正当な無料entry・identity確認・ページ移動・先頭復帰・描画安定・本文判定・終端・許可された素材の保存を実装する。
- Tests: 自作fixtureで単ページ/見開き/必要なlayout、空白・広告・途中位置、遅延描画、ページの欠落/重複/順序、別話遷移、最終本文→END/NEXT_CONTENT、権利ゲート、現在の無料性の喪失、保存形式/寸法/可逆方式のpixel equality。
- Gate: 支持するlayoutの全本文を正しい順序で処理し、誤完了なし。未知状態は停止。synthetic PASSとlive確認を区別する。

### Phase 04 — Free-only Batch / registry

- Policy、CLI/Batch/Discovery registry、runtime config、共通Batch entryを接続する。
- Tests: free/各非free/available=false/active grant/expired/free 0件、candidate順序、plan→executor→runner→packager→Catalog、アクセス変化、途中中断/timeout/END未確認、再実行・completed除外、fatal stop後の後続非実行、非freeのReader非入場、resource操作なし。
- Gate: 対象freeのみdirect実行。grant-only・resource passなし。既存の標準成果物/状態契約を維持し、必要な共有回帰テストが通る。

### Phase 05 — URL登録 / GUI

- URL自動判定・正規化・手動site選択・work_key・単体/URLリスト登録・完全一覧preview・exclusion scope・watchlist保存を既存GUI/CLIに接続する。
- Tests: valid/invalid URL、同一work/既存key、別host・作品違い、preview件数・除外の再現、cancel/失敗時の非変更、保存前のwatchlist/catalog非変更、登録後のDiscovery・Batch plan。
- Gate: 既存worker/model/registry契約で操作可能。未対応機能をGUIに表示しない。

### Phase 06 — E2E / 独立最終レビュー

- 隔離環境で通常CLIまたはGUIの登録→Full Discovery→Batch Plan/Run→ZIP/Manifest/Catalog→Incremental Discovery→再plan/runを検証。利用許諾が揃う場合のみ最小限のlive E2Eを実施。第二作品・別layoutを確認できない場合は理由を明記する。
- Testerはidentity、本文ページ数と順序、画像の整合、END、ZIP/Manifest/CRC、Run/Item/Source/Artifact、失敗時の非完了、再実行時の除外、非freeの非実行・権利消費なしを独立監査する。
- Gate: targeted/affected/browser integrationとlint、必要に応じfull suite。Reviewer最終BLOCKING 0、site README/note/PROGRESS同期。live未検証はsynthetic成功で代替扱いしない。feature branchにcommitしmainへ自動mergeしない。

## 7. 作業隔離・検証・引継ぎ

- 開始時にgit status、最新main HEAD、branchを記録。ユーザーの変更を破棄せず、他のworktreeを妨げない。
- `output/mangapark_experiment/<run-id>/` 等の隔離したWatchlist/Catalog/batch/library/diagnostics/metricsを使用。実際のCLI optionsを確認し全pathを明示、通常運用へのfallbackを禁止。
- Cookie・認証情報・署名付きURL・漫画本文・生HTML等をGitにcommitしない。fixtureは自作/合成。アクセス負荷制限を遵守し、拒否を迂回しない。実サイトを恒常的なCI依存にしない。
- `docs/TEST_STRATEGY.md` に従い `ruff check src tests`、対象pytest、件数/skip/failureと影響範囲を記録。共有変更や影響不明の場合はfull suite。note/READMEは現行実装・未検証・制約を同期。
- Phase 01で未確定のチケット種別/回復/残量/消費/期限/既存レンタルは将来課題。安定IDとaccess_modeで引継ぎ可能にするが、今回のために架空のresourceや新規schemaを用意しない。

## 8. 最終受け入れ条件

- [x] 指定作品URLの正規登録・GUI preview・exclusion/saveが機能する。
- [x] 全話のFull/Incremental Discovery、正しい順序/ID/分類、Catalog更新が機能する。
- [x] Freeバッジ優先、非Free日付ありquota、非Free日付なしpaidのルールと未知状態のfail-closedをテストした。
- [x] 不完全一覧で既存Sourceを破壊せず、再Discoveryでaccess変化と既存Item/Artifact履歴を正しく扱う。
- [x] Batchは現在のavailable/freeだけを選択・実行し、quota/paid/unknown等の利用・消費はゼロ。Webチケット利用可能性を保持する。
- [x] 許諾済みテスト素材で標準Batchが完走し、本文順序・完全性・END・Manifest/ZIP/Catalogが整合する。
- [x] 失敗はcompletedにせず、再実行で完了済み話を除外する。既存サイトに回帰なし。
- [x] 対象テスト/lint/独立レビュー、site README/note/PROGRESSを完了し、liveの許諾・実施範囲・未検証を区別して記録する。

実サイトで確認した範囲は公開一覧、Discovery、Batch Plan、Free Viewerの通常閲覧操作と先頭識別。市販作品の自動保存とlive Batch Runは **NOT VERIFIED**。検証条件と証拠は [PROGRESS.md](PROGRESS.md) に記録した。

最終報告にbranch/commit、変更ファイル、phaseごとのPASS/FAIL/NOT VERIFIED、テスト数、実サイト確認範囲、制約、次回quota対応の引継ぎ事項を含める。
