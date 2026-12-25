# Incremental Discoveryの取得・停止範囲（2026-12-26）

登録済み16siteの現行コードを確認した。表は今回のChampioncross修正後の状態。
対象は通常のscopeなしincrementalであり、全siteの実サイト動作を今回再検証したものではない。

変更ファイル: `src/screenshot_crawler/discovery/models.py` / `service.py`、
`src/screenshot_crawler/site_adapters/championcross/discovery.py` / `README.md`、
`tests/integration/test_championcross_discovery_browser.py`、`docs/SPEC.md` /
`DECISIONS.md` / `DISCOVERY_AND_BATCH.md`、`note/00_core.md` / `17_championcross.md` /
本note。既存のoperator設定・Watchlistの未commit変更は今回の編集対象ではない。

## 共通契約

- 最新側から新着を取り込み、異なる既知sourceが5件連続したら停止する。
  「最新5件だけ」という上限ではない。新着でstreakをresetし、途中の重複knownはstreakを進めない。
- Serviceの同期停止とAdapterの取得停止は別である。全件先読みするAdapterでは、
  Serviceが5件で止まっても、ブラウザ・API・parserの全件処理は既に終わっている。
- `incremental_stop_decision()`の`CONTINUE`は共通streak停止を無効にする。
  旧話の権利更新を目的とするsiteがこの例外を使っている。
- 初回、または既知境界が存在しないrunは全件が必要になる。未観測sourceはunavailableにしない。
- 明示的な範囲・除外・archive order等の設定で、完全一覧やnative inventoryの検証が
  必要になる場合がある。この表はそれらを省く契約ではない。
- 共有定数は`discovery/models.py`の`INCREMENTAL_KNOWN_STREAK_LIMIT = 5`。
  既存コード・テストは5件だったが、SPEC / DECISIONS / DISCOVERY_AND_BATCH / Core noteの
  一部に2件の古い記述が残っていた。今回の「新着＋既知5件」という明示指示に合わせて同期した。

## site別の現在の動作

「先読み」はAdapterがServiceへ最初のrecordを渡す前の処理を指す。
ブラウザが自然に取得する画像・広告・analytics等まで5件に制限する意味ではない。

| site | Catalogの同期停止 | Adapterの読み取り | 根拠（site-local discovery.py） |
| --- | --- | --- | --- |
| Championcross | 既知5件 | 今回修正。最新rangeから必要な分だけ取得。各range最大30行は検証する | `iter_records` / `_read_listing` |
| Manga ONE | 既知5件 | 現在の一覧ページから逐次yield。停止後は次ページへ進まない | `iter_records` |
| Jump+ | 既知5件 | 最新rangeを展開・検証してyield。停止後は古いrangeへ進まない | `iter_records`のunbounded incremental分岐 |
| Magapoke | 既知5件 | 最新の連続prefixから逐次yield。停止後は古い一覧を展開しない | `_iter_incremental_records` |
| Comic DAYS | 既知5件 | 全Atom一覧・free feed・件数・全readable-product/accessを先読み | `_load_complete_records` |
| ComicFUZ | 既知5件 | 作品文書の全一覧を安定化・末尾scroll検証して先読み | `iter_records` |
| Kadocomi | 既知5件 | 全一覧展開、またはnativeの全inventoryを先読み | `_discover_listing` / `_discover_native_listing` |
| Yanmaga | 既知5件 | 全一覧を展開・access/history検証して先読み | `iter_records` |
| Zeblack | 既知5件 | 全DOMと全chapter protobufの集合・順序を検証して先読み | `_load_listing` / `_build_records` |
| Hanayume | 全件同期（`CONTINUE`） | 全numeric rangeを先読み | `iter_records` / `incremental_stop_decision` |
| Younganimal | 全件同期（`CONTINUE`） | 全numeric rangeを先読み | `iter_records` / `incremental_stop_decision` |
| HERO'S WEB | 全件同期（`CONTINUE`） | 全declared rangeを先読み | `_read_all_records` / `incremental_stop_decision` |
| Piccoma | 全件同期（`CONTINUE`） | productの全episode一覧を先読み | `iter_records` / `incremental_stop_decision` |
| Manga Park | 全件同期（`CONTINUE`） | Work文書内の全一覧を先読み | `_read_all_records` / `incremental_stop_decision` |
| BookWalker | run-startでowned/quotaだったsourceで停止 | seriesの商品リンク全件を先読み。その後の商品詳細はstable boundaryまで読む | `_collect_series_products` / `incremental_stop_decision` |
| ebookjapan | incremental非対応 | capability検証でブラウザ接続前に拒否 | `supports_incremental_discovery = False` |

Championcross以外のAdapterの停止・先読み挙動は今回変更していない。
「5件で同期停止する」だけではブラウザ負荷が小さいとは判断できない。
特に旧話の手動grant更新を全件へ反映するsiteは、先読み削減と同時にその更新契約を
見直す必要がある。既存のFullは全体の公開・無料化・権利更新の確認手段として残る。

## Championcrossの変更と検証

以前は全numeric rangeを古い側から読み、全件buffer後も`CONTINUE`で全件同期していた。
95件すべて既知の人工browser fixtureで、期待5件に対して95件同期することを修正前に再現した。

現在はrun-startの同一keyのsource snapshotを受け取り、range mapを検証してから最新rangeへ進む。
新着と連続既知数をrange間で引き継ぎ、共有の5件境界で古いrangeの取得を止める。
読み取るrangeのcanonical・Work identity・全range map・row数・重複・access・2回の安定性検証、
自然なnative grant観測、3秒のrange pacing、AccessGuard、navigation/row/pageの上限は維持する。
guardとnative observerを閉じてから、元のglobal display position付きの最新prefixだけをyieldする。
Full・preview・明示scope/除外は従来どおり完全一覧を検証し、scope付きincrementalのCatalog同期も
共通known-streakで停止する。旧話のgrantは未観測なら保存値を維持し、全体refreshにはFullを使う。

検証結果:

- targeted: 25 passed / 44 deselected。既知5件、rangeまたぎ、新着prefix、途中の新着による
  streak reset、全件未知の初回、5件未満の短い一覧、grant保存とServiceのincremental契約。
- affected: 101 passed / 25 deselected。上記と重複しない`not incremental`を選択し、
  共通Discovery、Championcross parser、Full・preview/replay・access-stop・不完全rangeを検証。
- 計126 unique passes、skip 0。既存pytest-asyncio deprecation warningsあり。
- 変更PythonのRuffと`git diff --check`はpass。全体Ruffには変更外のManga ParkのDTZ001が2件残る。
- 全pytestは未実行。共通停止数の値やschemaは変更せず、定数の共有とsite-local読み取りの変更であり、
  共通Discovery全体と当該AdapterのUnit/人工browser Integrationを選んだ。
- Research/helper testは変更対象外。下記の隔離diagnosticで実サイトを確認した。

共有CDPで`yowamushi-pedaru-championcross`の906件のsource snapshotをCatalogのread-only接続から読み、
production Adapterへ渡した。専用Pageだけを使い、最長90秒・最大3文書の診断用上限を追加した。
成功runではWork文書と`/series/6da7720d69fcc/31`の2文書だけを読み、
global positions `[906, 905, 904, 903, 902]`の既知5件を返した（新着0、11.989秒）。
complete-list inventoryは発行せず、Catalog同期・Viewer進入・resource選択/消費操作は行っていない。
既存の通常range pacingやguardを弱めた確認ではない。他Workや実新着のあるlive runは未確認。
最初のsandbox内runはWork文書読み込みでincompleteだったため成功扱いにせず、
同じ実装の制約外実行で上記の結果を確認した。
証拠はignored `.tmp/cc-incremental-live.json`、診断scriptは`.tmp/cc-incremental-live.py`。
request eventのmethod集計は自然なAPI/asset/analyticsとabortされた要求も含み、
サーバーへ届いたPOSTやresource消費回数の証拠ではない。
