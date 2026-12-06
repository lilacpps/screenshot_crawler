# Progress — Work終了処理・巻頭補完

Status: IMPLEMENTED / VERIFIED WITH SYNTHETIC FIXTURES (2026-12-06)

| Stage | Status | Checkpoint / evidence |
|---|---|---|
| 00 | APPROVED | 現行契約、素材の利用条件、人工画像の比較を確認。独立レビュー BLOCKING-0 |
| 01 | APPROVED | 許諾済みローカル経路と公開一覧の巻紐付け。独立レビュー BLOCKING-0 |
| 02 | APPROVED | 本編照合・画像レビュー・永続化。独立再レビュー BLOCKING-0 |
| 03 | APPROVED | 巻ZIP統合・終了確定との互換性・回帰検証。独立レビュー BLOCKING-0 |

## Stage 00 — 現行契約と利用条件

- 開始HEAD `38ecd94`（最新 `origin/main`）、ブランチ `feat/work-finalization-frontmatter`。Leadが調査と進捗を担当。production変更なし。
- `inventory.read_inventory()` がWork・取得担当・成功Run・Artifactと通し順・ZIPのSHAを検証し、`planner.build_plan()` の `PlannedVolume.number/mode/rows` が実巻と収録順を決める。既存の巻ZIPはそのままコピーし、巻頭ページの挿入は話統合巻に適用する。`inventory` の `checked_path` と `storage` のWork identity、atomic JSON と管理ルートを再利用する。管理領域はGUIの管理DBと同じ親（標準 `output/management`）。追加候補は `volume_builder/` の素材・照合サービス、GUI、既存CLIのWork配下、export/packagingと終了確定の検証に限定する。
- `export._locked()` の順序は削除admission/gate → Catalog job → Watchlist edit → 出力ルート。巻頭管理の排他は後段に置き、素材単独操作から逆順取得しない。プレビューとapplyの間に入力と承認を照合。素材は順序付き画像検証後にgenerationを公開し、`limit_reached` / `source_exhausted` を区別する。失敗・キャンセル時は旧generationを保持。照合候補と手動承認を独立して記録する。
- `packaging.page_members()` でZIPの件数・順序・容量を検証する。既存出力置換は所有とhashを確認し明示承認を必須とする。既存ステージング・journal・退避を使う。補完OFFの既存plan digestの形を保持し、ONでは確定素材の証拠を含める。`work_finalize` の入力ページ照合には追加分を反映し、終了確定receiptは新しい生成操作に対応させる。`finalization_cleanup` は従来どおり入力Artifactのみを対象にし、完成品検証は保存済み証拠と出力から成立させる。
- `BookWalkerDiscoveryAdapter.preview_complete_listing()` の読み取り専用一覧は canonical URL、公開行、商品IDを検証する。`display_position` は掲載順であり実巻番号の証明には使えない。作品名・番号・版を検証し、利用者の明示確定を取る。曖昧な候補は保留する。BrowserSessionとAccessGuardを公開一覧の読み取りに再利用する。通常 `CrawlerRunner.max_pages` は超過エラー、`END` / `NEXT_CONTENT` は通常crawlの終了理由。素材上限を通常crawlで実装しない。
- 2026-12-06 に [BOOK☆WALKER利用規約](https://bookwalker.jp/info/eula/) を確認。第14条3項の通常試し読みは閲覧の条件。第15条の利用範囲および第35条1項1号の複写・保管に事前同意が必要な条件を確認した。本プロジェクトに対する普通の試し読み画像の保存と巻ZIP再利用の明示同意は確認できない。**reader由来素材の自動準備はBLOCKED**。許諾根拠を明示したローカル画像の取り込みで進む。購入・会員特典・まる読み・DRMや保存制限に関わる操作は実施していない。
- Pillowで生成した人工画像に対する既存256-bit DCT hashのハミング距離（全体／外周トリム／中央）は、同一 `0/0/0`、白余白追加 `82/0/90`、同余白と欄外文字 `84/76/90`、解像度変更＋JPEG `2/2/6`、似たレイアウトの別画像 `132/126/132`。白紙の標準偏差は `0`。余白除去と低情報量除外が必要で、欄外文字の比較は不確実となり得る。単独hash距離だけの自動判定は採用しない。Stage 02で先頭＋後続アンカー、次点差、箱外/中央、白紙を人工fixtureで校正する。
- 追加の人工コマ割り50組では、全体・外周トリムの小さい方の距離が余白追加 `0`、欄外文字 `4–18`、JPEG縮尺変更 `0–4`、同じ枠の別画像 `102–142`。全体と外周比較の候補閾値24を検討する。素材由来の画質差や版違いに対する保証は得られていない。
- 検証は隔離Catalog / Watchlist / ZIP、人工画像とQt offscreenを使用する。公開一覧は既存BookWalkerのブラウザーfixtureを再利用する。実素材に対する精度は未検証。
- ベースライン `pytest -q --basetemp=.tmp/frontmatter-stage00 tests/unit/test_volume_builder.py tests/unit/test_bookwalker_reader_controls.py`、Qt offscreen。90 passed、skip 0。既定の一時領域で初回実行がfixture準備エラーになったため、作業ツリー配下の隔離先で全対象を再実行した。
- 人工Chromiumの `test_bookwalker_listing_preview_browser.py` は28 passed、skip 0。公開一覧の完全性、canonical URL、重複、取得先制限の既存契約を確認した。
- 変更前のCLI / Core / packaging / Batch / BookWalker / readable viewerの8ファイルは518 passed。残る3件は深い一時パスとWindowsのパス長制限により失敗し、短い一時パスで同じ3件を再実行して全件通過した。以降は明示した短い隔離先を使用する。
- 独立レビュー BLOCKING-0。既存巻ZIPコピーと挿入適用範囲の表現を修正。Stage 01は公開メタデータと許諾済みローカル画像で開始する。

## Stage 01 — 巻紐付けと素材準備

- 開始HEAD `38ecd94`。Implementerが素材管理を作成し、Leadにwriterを引き継いで公開一覧、CLI、修正と検証を追加。
- `frontmatter.py` は実巻の明示開始、Work identity、順序付きの単ページローカル画像と利用許諾根拠を扱う。バイト列・画像形式・フレーム数・サイズ・SHAを検証し、世代を確定してからWork単位のJSONをCAS公開する。既存世代は保持。10枚からの追加準備は先頭画像を照合する。素材の自己参照、巻コピー、根拠なしの入力、既存素材の暗黙置換を拒否する。
- `frontmatter_reference.py` とBookWalker Discovery Adapterの公開一覧・選択商品の静的著者取得を使用。登録済みシリーズを再利用し、別作品のタイトル・著者、明示番号が異なる商品を拒否する。選択には商品IDと明示確認が必要。公開一覧を証明できない場合、許諾済み素材を実巻へ直接紐付けられる。
- `work frontmatter` に `map`、`prepare --manifest`、`status`、`cleanup` を追加。複数Workの素材準備はJSONの明示した画像順で行う。素材フォルダの削除は世代を選択して適用し、現行世代は追加の無効化指定が必要。
- `test_frontmatter.py`、`test_bookwalker_listing_preview_browser.py`、`test_cli.py` を短い隔離先で実行。209 passed、skip 0。対象Ruffと `git diff --check` は通過。公開一覧と商品書誌の検証は人工fixture。試し読み画像の自動保存は引き続きBLOCKED。
- 独立レビューで巻開始・版の変更を識別する証拠と、巻番号なしの商品の扱いを指摘。Workのタイトル・著者と先頭Item/Sourceの作成時刻、外部IDを巻ごとに結び付けた。公開商品の著者一致を必須とし、明示巻番号または既存の第1巻証拠だけを候補にする。CLIの公開情報確認後に巻設定を再読込する。修正後の入力未取得CLIと素材・候補テストは7 passed、skip 0。再レビュー BLOCKING-0。

## Stage 02 — 画像照合と巻別確認

- 開始HEAD `38ecd94`（Stage 01を含む作業差分）、Leadが単一writer。`frontmatter_matching.py`、`frontmatter_review.py`、`gui/frontmatter.py`、巻統合GUIの起動ボタン、CLI `detect` を追加。
- `phash256-v1` は全体／外周トリムの最小距離24、中央のみ22、次点差12。中央だけ、候補競合、単発、後続不足は高確信度にしない。低情報量を除外し、開始話ZIPの通し順で最大3枚を読む。高確信度でも利用者の明示確定を必要とする。
- 照合候補と確定枚数を分けて永続化。先頭Item/Source/Artifactと比較画像SHA、紐付け、素材generationと順序、直前の未収録状態の変化で承認が失効する。途中話の変更とアルゴリズム更新だけでは承認を破棄しない。GUIで全巻、絞込み、遅延サムネイル、拡大比較、終端・0・一括の明示確定を提供する。
- 人工コマ割り50巻相当（0/4/6/8/10枚、白余白、欄外文字、縮尺JPEG）を評価。通常35件は高確信度で正答35/35、重複候補5件は要確認で候補枚数正答5/5、先頭が白紙の5件は途中一致・候補なし、素材不足の5件は判定不能・候補なし。過剰・不足の自動確定0件。要確認と判定不能は計15件。素材枚数は3〜16枚。50件4.44秒、100件10.91秒（人工画像生成と照合、アーカイブI/OとGUIを除く）。実素材の精度・修正率・全工程の性能は未検証。
- 初回対象は85 passed、GUI fixtureの準備に失敗した1件。fixtureの親ディレクトリとキーワード引数を修正し、当該GUIテストの再実行で1 passed、skip 0。個別・一括・0・再照合・再起動・素材変更を人工Qtで確認した。
- 最終対象の絞り込みは14 passed、skip 0（78 deselected）。先頭話ZIP欠損、キャンセル後の確定保持も追加検証した。全体Ruffに変更範囲外の12件（SIM102 1件、RUF100 11件）。
- 独立レビューで縮小・拡大画像の同期デコード、未検証正数の確定、永続値の検証を指摘。Pillow処理をWorkerへ移し、可視行だけをキャッシュする。正数確定には実画像と明確な開始が必要。永続化した枚数、候補、入力証拠を読込時に検証する。
- 通常CLI・Core・packaging・Batch・BookWalker・ローカルブラウザーの選択11ファイルは574 passed、skip 0。mainのRuffでも同じ12件を再現した。
- Workerのキャンセル・終了時の待機を確認。最終対象14 passed、skip 0（78 deselected）。独立再レビュー BLOCKING-0。

## Stage 03 — 完成品生成と回帰確認

- 開始HEAD `38ecd94`（Stage 01–02を含む作業差分）。Leadが単一writer。`planner.py`、`export.py`、`packaging.py`、`work_finalize.py`、`gui/work_finalization.py`、承認の読み取りを変更。仕様、設計、判断、GUI操作、`note/00_core.md` と `note/01_bookwalker.md` を同期。
- 明示ONで、話統合巻すべてに現在有効な確定枚数が必要。0は明示的な追加なし。プレビューでは管理記録を書き込まない。applyで既存のロックに続いて巻頭ロックを取得し、巻設定・承認・素材とSHAを照合する。公開直前にも再照合する。既存巻ZIPは全バイトをコピーする。
- 既存ステージング、復旧journal、明示承認による旧版の退避を使用。管理manifestは巻頭素材の世代・許諾根拠・順序・追加枚数・承認と、追加したページのSHA/CRCを保持。OFFの生成記録とdigestは従来互換。素材削除後も、記録と完成品から終了確定できる。元ZIP整理は入力Artifactに限り、現行の終了確定と生成操作の一致を確認する。
- `test_frontmatter.py`、`test_frontmatter_matching.py`、`test_volume_builder.py` は94 passed、skip 0。人工Qtで照合・確定・ON生成。OFF、新旧出力置換、生成失敗時の旧版復元、公開直前の素材改変、0/null/stale、混在巻コピー、再実行、素材削除後の終了確定と元ZIP整理を検証。試験で未確定挿入・二重挿入・元ZIP破損は各0件。
- CLI、通常crawl、通常packaging、Batch、BookWalker各契約、既存の公開巻情報ブラウザーIntegrationを含む選択13ファイルは580 passed、skip 0。変更対象のRuffと `git diff --check` は通過。全体Ruffはmain再現済みの12件。初期のmainベースライン全件確認は11,944件規模で途中終了し、変更後は依存範囲を選択して実行した。
- 独立レビュー BLOCKING-0。Researchと実サイト読書は未実行。公開一覧の接続と著者読取は人工Chromiumで検証した。BOOK☆WALKER試し読み画像の保存・再利用の明示許諾および実素材に対する照合精度は未確認。自動素材取得はBLOCKEDのまま。利用手順は [GUI操作](../../docs/GUI_README.md#巻頭ページを追加する)。
