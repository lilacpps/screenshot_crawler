# Windows 作品管理GUI（P2・選択実行 / P3・ジョブ管理 / Watchlist編集）

Python 3.12以上とPySide6を使うローカルアプリです。Catalog v7とWatchlistを表示し、
チェックしたWatchlist keyだけを実行対象に
Discover / Batch Run / Grant-onlyできます。通常の実行は詳細確認画面を出さずジョブへ登録します。
Grant-onlyでは操作欄に権利・チケット・Quotaを消費する可能性を明示します。
通常BatchではPiccomaを含む対象の無料チケットを自動で使う場合があります。
Runボタンのtooltipにその可能性を表示し、ボタン押下後は追加確認dialogなしでjobを登録します。
Piccoma専用checkboxや追加opt-in確認は表示しません。
Grant-onlyではPiccomaのResourceを選択します。`work_ticket`は待てば¥0・¥0+、`binge_ticket`は爆読みです。`all`は順に実行します。

## インストール・起動

リポジトリのルートで実行します。既存CLIだけを利用する場合、gui extraは不要です。

```powershell
python -m pip install -e ".[gui,dev]"
screenshot-crawler-gui --catalog catalog.sqlite --watchlist watchlist.yaml --runtime crawler.yaml
```

同じ実行管理DBを使うGUIでジョブを実行できるのは1つだけです。Batch Run等で
「別の作品管理GUIが同じ実行管理DBを使用」と表示された場合は、先に開いていたGUIで
実行中ジョブの終了を確認してそのGUIを閉じ、残したGUIで同じ選択のまま操作し直します。
ロックファイルの削除や管理DBの変更は不要です。ジョブID付きで「登録済み」と表示された場合は、
再度登録せずジョブ一覧で状態を確認してください。失敗時に成功メッセージは表示しません。

## Work完全削除（Stage 04）

終了済みジョブの一部成功（partial）や過去のエラーログは、作品削除の停止理由になりません。
worker PID・識別token・開始日時が全て未登録のqueued予約は、古いものを含めて削除の停止理由に
しません。予約行はそのまま残ります。起動情報がある待機・準備・実行中ジョブは停止理由に
件数と次の操作を表示します。中断扱いのjobは、
実workerの終了を確認できれば履歴として扱い、動作中または終了確認不能なら停止します。
管理DBや過去ログを削除して回避する必要はありません。

履歴ZIP（既定`output/Books-history`）も検証して退避します。退避先の操作ID配下では
`Books/…`と`Books-history/…`に分け、履歴ZIPの元の相対配置を維持します。
履歴分離時に残された古いstatus JSONは推測して移動しません。
中断jobの起動側PIDは作成識別情報も照合し、別processに再利用された番号だけで停止しません。
同じCatalogの実行中job、実workerの生存、識別情報が確認不能な場合は引き続き停止します。
コード更新を反映するには、実行中jobの終了後にGUIを起動し直してください。

status JSONは全件を読みません。`Books/<相対path>.zip`に対する
`crawl-status/<同じ相対path>.json`だけを直接確認します。候補がなければ従来どおりZIPのみを
退避でき、候補があれば本文のarchive_path・hash・所有とfile identityを検証して一緒に退避します。
壊れた候補・権限不足・不正なpath等は停止します。別名・別配置の古いJSONは探索せず残します。
管理ジョブログも退避対象外です。ジョブ一覧には最新100件の表示制限があるため、管理DB全体の
未開始予約数と画面の表示数は一致保証しません。この変更は一覧や履歴を削除する処理ではありません。

プレビューはCatalog照合、library/status候補の列挙、status JSON読取、ZIP/status確認の
段階・件数・経過時間を表示します。経過時間は重いファイル読取中も更新します。
プレビュー中の「Cancel」は読み取り処理を協調的に中止し、削除可能な結果を破棄します。
Esc／閉じる操作は中止完了後に画面を閉じます。削除実行中のCancel／Esc／閉じる操作は
拒否し、既存のmanifestによる復旧手順を維持します。起動済みのGUIには変更が自動反映
されないため、更新後はGUIを起動し直してください。

作品ビューのWork行を右クリックし、「作品を削除…」を選びます。別ダイアログで、
正確な`work_key`/Work ID、全site/key、Item/Run/Artifact数、ZIP件数と容量、
固定されたLibrary/status/trash root、blockerを確認します。プレビュー中はCatalog、
Watchlist、ZIP/status、管理DBを書き換えません。確認チェックを付けるまで削除ボタンは
無効です。処理はQt workerで実行され、画面を閉じてもmanifestを成功扱いにせず、完了後は
Inventoryを再読込します。

作品ツリーで登録済みのkey行を右クリックして「このkeyを削除…」を選ぶと、選択したkeyの
登録、取得履歴、ZIPを対象にプレビューします。Workと同じ作品の他のkeyは残ります。
ItemやZIPを別keyと共有している場合は停止します。

CLIでも同じServiceを使用します（CDP、ネットワーク、Quota消費はありません）。既定rootは
既存packagingと同じ`output/Books`・`output/crawl-status`、履歴ZIPは `output/Books-history`、再取得バックアップは `output/reimport-backup` です。
退避先は `output/trash/work-deletion/<operation-id>/` です。記録先にない再取得バックアップは
警告に件数が表示されます。CLIで別の再取得バックアップを指定する場合は `--reimport-backup-root` を使います。

```powershell
python -m screenshot_crawler.cli work delete --work-key KEY --dry-run --json
python -m screenshot_crawler.cli work delete --work-key KEY --apply --json
python -m screenshot_crawler.cli work delete --key WATCHLIST_KEY --dry-run --json
python -m screenshot_crawler.cli work delete --key WATCHLIST_KEY --apply --json
python -m screenshot_crawler.cli work delete recover --operation-id ID --dry-run --json
python -m screenshot_crawler.cli work delete bind --catalog catalog.sqlite --management output/management/management.sqlite
```

`BLOCKED`は未変更、`RECOVERY_REQUIRED`はmanifestを保持した復旧待ち、`DONE`だけが
削除完了です。管理DBの初回登録は`bind`で全既知storeを明示してsealします。GUI/CLIは
実Catalogへの試験削除を行わず、障害試験は隔離fixtureのみで実施します。

プレビュー中はCatalog照合、管理ジョブ照合、library/status索引、ZIP/status確認の段階と、
処理単位・経過秒を表示します。Cancel/Esc/閉じる操作はプレビューだけを協調キャンセルし、
workerの終了を待ってから変更なしで画面を閉じます。Apply開始後はキャンセルや閉じる操作を
受け付けず、manifestを根拠に完了または復旧待ちを確認します。

復旧は同じCatalog identityを明示し、まずdry-runで診断してから、確認済みの
`--operation-id`だけを `recover --apply` に渡します。custom Catalog/Watchlist/trashは
`--catalog`・`--watchlist`・`--trash-root`、全既知管理DBは`--management`の複数指定で
明示します。管理DBが未作成・未sealedの場合、previewは暗黙初期化せずBLOCKEDになるため、
隔離環境でschemaを作成し `work delete bind --catalog ... --management ...` を実行してから
再previewしてください。WAL/sidecar、同一volumeでない退避先、Windowsのno-clobber
renameを満たさない環境、manifest不在・改変状態は自動復旧せず`RECOVERY_REQUIRED`として
manifestを保全し、手動確認を要求します。Apply中にGUIを閉じる操作は拒否（busyのまま
待機）し、強制終了時は成功と推定せず、再起動後にCLI dry-run recoveryでmanifestを診断します。

## 花とゆめ＋のCatalog修復（Stage 01・読み取り専用）

修復適用後の通常一覧では、現行keyとは別に「履歴保管（旧話）」と「移行済み旧ID（参照用）」を表示します。
前者は現行構成から外した旧話、後者は現行Itemに引き継いだ後の旧episode ID参照です。
どちらも実行選択・Discovery切替はできず、進捗は「対象外」、詳細にSource数と元Itemの取得状態を表示します。
履歴があるだけでは親作品を「未管理」「要確認」「暫定進捗」にしません。真正の所属不明は従来どおり別表示します。
内部keyの接頭辞だけでは判断せず、修復監査marker・保存binding・Work/site・担当OFF/非公開状態を照合します。
既に起動している古いGUIにはコード変更が反映されないため、更新版GUIを起動し直してください。
作品ビューのスクロールでは表示行一覧を再利用し、検索/絞り込み/並べ替え/再読込時に更新します。
この性能修正もGUIの起動し直しで反映されます。

ツールバーの「Catalog修復」で開き、作品を選んで「作品を解析（ローカル）」を押します。
Full済みの作品、無効key、アーカイブ作品、Catalogだけに残る作品も対象です。
左はunavailable、右はavailable。これは刷新世代の確定ではありません。
話名、Source/Item ID、key/位置、status、ZIP記録/Run件数、担当flags、external_id、URLを
左右表と横スクロールで確認します。行の選択で全履歴・note・設定・候補根拠を下部に表示します。
ZIP記録は全Artifactの記録で、実ファイルの存在・ハッシュ・本文は未検証です。

「API対応解析」は共有Crawler ChromeへCDP接続し、本文やviewerを開かずmetadataだけを読みます。
旧ID上限、API GET上限、総時間、GET開始間隔、開始offsetを設定可能です。
既定は旧100件/GET200回/180秒/2秒間隔。途中停止もでき、部分結果と次offsetを表示します。
API上のID対応、推測候補、手動指定は別表示。APIの一致も本文同一性を証明しません。
話数ラベル（①/②等のpartを含む）と話数番号が一致し、旧新の両側で対応が一意なら、
「ラベル一致で1対1推測」として最初に分けます。番号だけが同じ別partとの辺で3対3に
まとめません。同ラベルが重複する場合や完全ラベルが合わない分割・統合候補は複数対応を残します。
この推測はAPI証拠や本文同一性の確定とは区別し、completedの引き継ぎには使いません。
403/429等では停止し、再試行しません。通常Discoveryの16件上限は変更しません。

左右の複数行をCtrl/Shiftで選択し、対応指定・保留・再取得メモを作れます。補足メモは任意です。
選択した左右の行全体で1グループとなり、下のリストへ反映後にその行を自動選択・スクロールします。
不明な旧側だけの保留、新側だけの再取得指定も可能です。候補グループの選択で左右を選択し、
「選択グループを解除」で対応を外せます。複数候補を分割/統合確定とみなさないでください。
同作品・同native work・同key・正しい側のID/URLを検証し、他作品/別keyは拒否します。
本文の意味上の誤対応はStage 01では検出できず、すべての指定は適用効果のない確認用メモです。

「確認結果を新規JSONに保存」は上書きせず全根拠・設定・snapshot tokenを保存します。
保存JSONはStage 02の画面から読み込めます。Stage 01の直接再読込ボタンはありません。
作品の再解析や終了で未保存メモ/API結果は失われるため先に保存してください。
Catalog/Watchlist/ZIP/チケット状態は変更しません。ZIP画像プレビュー、移行apply、
採番修復、ZIP削除はこのStage 01では行いません。移行applyは下記の別画面です。
主画面から開く際は実行中Job/未保存編集等を既存guardで拒否し、
modal表示中は他のGUI操作と実ブラウザ操作を重ねられません。

修復画面だけを起動する場合:

```powershell
.venv/Scripts/python.exe -m screenshot_crawler.gui --catalog-repair --repair-work ng-life
```

外部CLI等の実サイト操作はこの画面と同時実行しないでください。Catalogはsnapshot表示で、
読み込み後の外部更新は自動追従しません。WAL形式や旧schemaは書き換えず読込を拒否します。
詳細・Stage 02/03の設計は [修復Runbook](../runbooks/hanayume-catalog-repair/README.md) を参照。

## 保存報告からの移行プレビュー・適用（Stage 02）

修復画面上部の「Stage 02 移行プレビュー」で開き、保存した報告JSONを読み込みます。
直接起動も可能です。

```powershell
.venv/Scripts/python.exe -m screenshot_crawler.gui --repair-migration output/hanayume-repair.json
```

1. 報告のWork/全Source/Item/Target/取得履歴と現在Catalogを照合します。その作品が変化していたら
   再解析・報告保存をやり直してください。無関係な作品だけの更新は読み込みを妨げません。
2. 対応を人間の判断として採用するcheckboxを確認し、各グループを「自動方針／旧取得を利用／
   新側を利用／新側を再取得／保留／対応無し・履歴保管」から選びます。方針変更はプレビューを無効化します。
   「すべて新側を採用」も選べます。保留・未対応の旧側は適用できません。
3. 対応自体が違う場合は「対応関係をGUIで編集」で左右を修正し、新しいJSONに保存して読み直します。
   Stage 01の「旧側は対応無し・履歴保管」で旧だけの対応無しを記録できます。
4. 「移行プレビューを作成・再検証」でZIPの最新Artifact・成功Run・存在/サイズ/SHA-256/ZIP形式を確認し、
   適用前の旧/新状態と、適用後の現行Item/Source ID・取得状態、残す/物理削除するDB行、fallback理由を表示します。
   行を選ぶと「適用後・DB行の説明」に正確なItem/Source/Target ID、新URL、旧ID保管alias、採用ZIPを表示します。
   全体の適用後状態・物理削除件数も集計し、新規JSONには `outcomes` / `after_summary` を含めます。
   方針変更時は古い結果を消し、再プレビューを要求します。
5. 内容とbackup先を確認して「バックアップして適用」を押すと、確認ダイアログの後にapplyします。
   新規backupを検証し、Catalog/Watchlist lock、事前条件再検証、単一DB transactionで適用します。
   失敗時は全DB変更をrollbackし、backupを残します。同じplanの再適用はno-opです。

自動方針は、旧全件completed＋検証できる旧ZIP＋新全件pendingなら旧利用、両側取得済みなら新を採用、
その他は新側を維持して未取得分を通常Batchへ残します。pristineでないdonorは自動統合せず新側へ回します。
明示旧利用や分割/統合では、旧Artifact参照を新Item noteへ記録してexternal扱いにできます。
新しいCrawlRun/Artifactや偽のcompletedは作りません。旧の一部しか取得済みでなければ旧利用は拒否します。
同Itemに変更群外のSourceがある取得状態変更、旧IDがscope/segment anchorの計画もblockします。

旧DB行は一律削除しません。1対1の旧取得継承では旧Item/Source IDを現行に残し、新側の履歴/編集のない
空Item/Source/Targetだけを物理削除し、旧episode IDの保管aliasを新設します。
新側採用/複雑ケースでは旧Sourceを取得担当OFF・非現行の履歴bindingへ移し、旧Itemと全履歴を残します。
新旧pendingで新側を採用する場合は、履歴・利用権利・手動編集・別Source・個別Target設定のない
旧Item/Source/Targetを物理削除し、新側pendingだけを残します。保護対象がある旧pendingは
理由を表示して保管します。表・右側の説明・JSONに削除する旧IDと残る新ID、全体の旧/新削除件数を表示します。
次のFull/Scope Syncで履歴Sourceを再有効化しません。

### 履歴専用ZIPの分離（Stage 03A）

Stage 02の「履歴ZIPの分離（Stage 03A）」から、現在のpathと履歴先を比較できます。
Stage 02未適用では移行planに基づく**投影予定のみ**で、分離applyはできません。
Catalog移行後に開き直すか「移行後の実Catalogから再検証」で実際の移動planを作成してください。
既定の履歴先は `output/Books-history/hanayume/<work_key>/artifact-<id>/<元ファイル名>` です。
現役libraryと履歴先は別々のフォルダを指定します。新規JSONへのpreview保存も可能です。

旧completedを新IDで再利用しているZIPと、現行external Itemが参照する旧Artifactは現役として残します。
他Item/Workと同じpathを共有するZIPも移動せず、理由を表示します。
移動する場合は全Artifact参照を新pathへ更新し、ZIP内容・名前、Item/Source/Run/チケット履歴を保持します。

「バックアップして履歴ZIPを分離」はCatalog移行とは別の明示操作です。backupとmanifest/journalを作り、
同一filesystemでhardlinkできる保存先に移動します。移動先が既存なら上書きせず停止します。
通常の例外ではDB rollbackとZIPの復元を確認します。`RECOVERY_REQUIRED` の場合は自動再試行せず、
表示されたjournal/backup/manifestを確認してください。process強制終了・電源断時も明示復旧が必要です。
過去のstatus/manifest snapshotは変更しません。採番とstatus衝突の整理・不要ZIP削除は別Stageです。
旧Item・取得履歴・ZIPは保持します（noteへ監査追記）。identity移行で空く旧IDも履歴aliasで予約します。
履歴IDがサイト上で再登場したら所有権guardで停止するため、その場合は再度対応を確認します。
external coverageのZIPは旧Artifactのままなので、新ItemのZIP件数は0でもnote/移行planから出典を確認できます。

Watchlist・ZIP・チケット状態は変更せず、Batch/Grant-onlyも起動しません。再取得対象が既存ZIPと衝突する
場合は既存の出力guardが停止します。採番/不要ZIP整理はStage 03の独立した確認後に行います。

## 作品の終了処理を開く

作品表示で対象作品を右クリックし「作品の終了処理」を開きます。
通常は左端の「取得状況」から始まり、タブは「取得状況」→「品質確認・再取得準備」→
「採番整理」→「巻統合・完成品生成」→「終了確定」→「元ZIP整理」の順です。
各タブは必要に応じて使えます。複数keyの順序は `archive_order` または
`archive_segments` でそろえます。

### 取得状況

「取得状況」は全取得担当keyのItem、Catalogの閲覧条件、ZIPの状態、一覧観測日時を表示します。
上部の「すべて／要確認のみ」で絞り込めます。要確認は、未取得・入力不正・入力種別や巻番号が
未確定で、有効な未収録了承がない行です。担当外は除きます。全体の警告と一覧観測日時は常に表示します。
初期表示は「すべて」で、件数欄には表示件数・全件数・要確認件数を表示します。
収録したい話がそろい、一覧に範囲やZIPの問題がなければ、確認して次のタブへ進みます。
未収録にする行を選び理由を保存できます。登録範囲や了承対象のZIPが変わったら再確認してください。
巻に収録する範囲は既存の巻設定で指定します。

### 品質確認と再取得準備

CLIの読み取り専用品質確認は `python scripts/prepare_recrawl.py --catalog catalog.sqlite
--watchlist watchlist.yaml --work-key <work_key> --show-all` です。結果には形式別枚数と
実測SHAを表示します。品質ポリシーのないサイトは `UNKNOWN` と表示されます。

「品質確認・再取得準備」では「ZIPを検査」から、選択行の現状採用・保留・再取得準備を行えます。
初期表示の「PREFERRED_ONLY 以外」で、優先形式の条件を満たさなかった検査結果をまとめて確認できます。
従来の個別判定も選択できます。件数欄の「要確認」は検査全件のうち、まだ採用できる状態にない件数です。
ジャンプ＋では全ページがJPEG（.jpg / .jpeg）なら `PREFERRED_ONLY` です。
JPEGとPNGの混在やPNGのみのZIPは `FALLBACK_INCLUDED` になります。
実測値とCatalogの照合も行います。
ピッコマ・チャンピオンクロス・マンガParkはWebPのみなら `PREFERRED_ONLY`、PNGを含めば
`FALLBACK_INCLUDED` です。形式分類は画質やsource-nativeの証明ではありません。
現状採用はWork/Item/Source・実測ZIP・ポリシーが同じ間に引き継がれます。破損と欠損は採用できません。
準備を適用すると、選択した旧ZIPを `output/reimport-backup/` へ退避してItemをpendingに戻します。
取得は通常のBatch画面から実行し、取得後は再検査してください。準備前のZIPは、新しい成功取得や
出力がない間に退避一覧から戻せます。復旧待ちの場合は「中断した準備を復旧」を実行してください。

サイズまたはSHA-256がCatalogと異なるZIPを使う場合は、「ZIPを検査」の結果で
対象行を選び「不一致のZIPを確認して採用…」を押します。確認画面でZIPの場所、
変更前後のSHA-256・サイズ、CRCとページ数の検査結果を確認できます。「ZIPのフォルダを開く」で
現物を確認し、表示された話・巻のZIPであると判断したら「このZIPを使う」で承認します。
複数選択時は「選択したZIPをすべて使う」で選択分を承認します。
承認後はCatalogの記録が更新され、再検査結果に「現状採用」と表示されます。
「巻統合・完成品生成」で「入力を再読込」し、巻の範囲を確認してください。

破損、取得時と異なるページ数、曖昧な所有、確認後に変わったZIPは採用できません。

### 採番整理

「採番プレビュー」を押すと、話・巻ごとの通し順、現在のZIP名、予定のZIP名と判定が並びます。
「改名予定」「要確認」で一覧を絞り込めます。行を選ぶとフルパスと理由を確認できます。
「改名対象はありません」と表示された場合は、採番の適用は不要です。
改名予定と適用条件を確認したら「採番を適用…」を押します。適用は作品全体の改名予定が対象です。
取得記録JSONが欠けていても、他の照合を通ればZIP名とCatalogの保存先を更新できます。
取得記録JSONがある場合は、対応するZIPを確認できたものを一緒に更新します。
ZIPとCatalogが不一致の場合は「品質確認・再取得準備」で確認します。適用後は巻の入力を再確認します。
カドコミで掲載順が空欄のときは、対象keyを有効にして「Discover Full」を実行します。
カドコミの全話一覧を検証できた場合、`archive_order` の指定がなくてもCatalogへ掲載順を保存します。

## 作品の巻を統合して完成品を作る

1. 話ZIPがあるときは「作品を自動探索」で取得元の巻情報を優先し、該当がなければピッコマ、ゼブラックの順に作品名で検索する。候補が表示されたら作品・著者・版を確認して選び、「巻情報を取得」を押す。対応サイトの作品URLを直接入力することもできる。「開始話を照合」を押すと取得済み一覧に開始位置を提案する。手動の場合は実巻番号を入力して「開始話に指定」、最後の話には「最終収録話に指定」を押す。
2. 取得順と巻のプレビューを確認する。別サイトとの開始話照合では、最終収録話が未指定なら一覧末尾の取得済み話ZIPを初期選択する（未取得・種別不明・巻ZIPが末尾の場合や、参照に別冊区間がある場合を除く）。必要なら「最終収録話に指定」で変更する。照合で開始話を確定できない場合でも、同じ話番号などの候補があれば取得順と話名が表示される。開始話・実巻番号を手動で指定する。一覧内の未取得や未収録部分を意図的に外すときは、該当行を選択して「除外／解除」で承認する。既存巻は「コピー」と表示される。
3. 「巻設定を保存」で再開できる。入力ZIPやWorkの取得順が変わった場合は、入力を再読込して境界を再確認する。
4. フォルダー名が未設定で、保存済みの商品対応または登録済みBOOK☆WALKERシリーズが一意なら、公開作品名・著者・全巻数から `作品名_作者名_全04巻(完結)` を自動設定・保存する。全巻対応画面を閉じたときも未設定なら自動設定する。既存の名前は維持する。「BOOK☆WALKERからフォルダー名を取得…」は取得元の指定や再取得に使う。「フォルダー名に『完結』を付ける」で末尾のON/OFFを選べる。生成時には未保存の設定も保存するので、名前の取得後に保存ボタンを押し忘れても生成できる。上下巻など番号不明・重複・欠番で止まる場合は、先に「BOOK☆WALKERから巻頭素材を準備…」の全巻表で「実巻1→上」「実巻2→下」のように通常商品全件を手動指定して対応を保存する。素材の取得は不要。保存済み対応が同じ最新一覧を重複なくカバーする場合に限って使える。公開全巻数と生成巻が一致している必要がある。取得元不明や取得失敗では案内を表示し、未設定なら従来の作品名だけを使う。ZIP名は変わらない。
5. 出力ルートと範囲を確認して「完成品を生成」を押す。既定は `output/Books-finalized/` で、画面またはGUI起動時の `--finalized-output PATH` で変更できる。

著者の「/」と空白の区切り差だけなら同じ著者表記として照合する。実際の名前や順序の違いは
手動確認を維持する。話番号は括弧・先頭ゼロ・英語見出しにも対応し、作品独自の
「拷問N」「第N曲」「N冊目」等は、同じ作品で同じ書式の連続番号を3つ以上確認して照合する。
「第壱話」「第百二十七話」など、明示的な話/回の漢数字・大字は数字へ変換して照合する。
「第壱話 (2)」は1話の分割2として扱い、分割の欠落・重複も確認する。
番号の再始動や曖昧な書式、不正な漢数字、万以上の単位や廿/卅等は手動確認となる。
番外編・日付・巻番号は通常話へ寄せない。
既存の保存参照は再読込時に再検証するため、GUI再起動後に「開始話を照合」を実行できる。

ピッコマの巻一覧より話一覧の巻区間が少ない場合も、全話一覧の先頭から末尾まで
区切りがそろっていれば確認できた先頭の巻だけを照合する。残りの巻は参照欄と照合結果に
「話一覧で巻区間を確認できないため、自動照合の対象外」と表示する。
この部分照合では、別サイト入力の最終収録話は参照末尾と対応する話を特定できる場合だけ
初期選択する。参照より後の話・番外編は取り込まず、生成する場合は除外または手動指定が必要。
全巻数付きフォルダー名は引き続き生成巻数との一致が必要。GUI再起動後に「巻情報を取得」→
「開始話を照合」で最新の参照表示と境界を確認する。

既存完成品の再生成は確認ダイアログで承認し、旧フォルダは同じジャンル
フォルダ内の`.previous-<操作ID>`へ退避される。新しい作品フォルダー名への変更も同じ手順で行う。
Books-finalizedの完成品をバックアップへ移動済みの場合は、確認に「移動済みまたは不在」と表示される。
承認すると元の出力ルートへ新しく生成し、バックアップ先には触れない。旧生成記録は
管理領域の`finalization_history/<Work digest>/<旧操作ID>.json`に残る。
終了確定や元ZIP整理の検証には引き続き完成品の現物が必要で、移動後はその場所を指定する。
処理停止後に「公開を復旧」が有効になった場合は、
元の出力ルートを指定して復旧する。出力manifestとjournalは管理DBと同じ
親ディレクトリの `finalization/`、巻設定と参照情報は `volume_mapping/` にある。
生成より前の段階では「処理を取り消す」で中止できる。

作品URLはピッコマ、ゼブラック、ヤングアニマルWeb、COMIC FUZ、花とゆめ＋に
対応する。ヤングアニマルWebと花とゆめ＋には `/series/…` の作品URLを指定する。
参照欄にはサイト名と巻ごとの最初・最後の話が表示される。他サイトの分割差は
先頭partと順序を照合する。版・分割・範囲が曖昧な箇所は手動で設定する。
別サイトで取得したシリーズの最終収録話はGUIで明示する。

『がっこうぐらし！』は本編1〜12巻と別冊『おたより』の範囲を個別に
表示する。「開始話を照合」をやり直すと、別冊区間の全入力が取得済みで同一商品ID・取得順を
確認できる場合、別冊も独立した1冊の統合対象になる。プレビューには「別冊 <名称>　統合」と表示する。
確認後に巻設定を保存して生成すると、別冊名付きZIPを出力する。本編の第13巻にはしない。
未取得・欠落・順序不一致は停止する。本編だけを書き出す場合は「別冊」の入力を全件選び、
「除外／解除」で明示除外する。一部だけの除外では生成しない。
通常巻数付き作品フォルダー名と巻頭補完は本編だけを対象とする。
以前の巻情報はそのまま再照合に使え、更新する場合は「巻情報を取得」を使う。

### 巻頭ページを追加する

1. 「巻統合・完成品生成」で実巻番号と開始話、最終収録話を設定し、巻設定を保存します。
2. 共通Crawler Chromeを起動し、「BOOK☆WALKERから巻頭素材を準備…」を開きます。全話統合巻と開始話が対応表に表示されます。既存巻ZIPのコピーは対象外です。起動ボタンが無効な場合はマウスを置くと理由が表示されます。
3. URL空欄で「1. 公開巻を取得・対応推定」を押すと、保存済みの有効な巻対応、登録済みシリーズの順にURLを確認し、なければ作品名で自動検索します。「作品名から探す」で再検索もできます。完全な検索結果で作品名・著者・種類が一意に一致すればURLと公開巻を読み込みます。著者や種類が不明、版違い・複数候補の場合は候補欄から選び「この候補の公開巻を取得」を押してください。検索は先頭24候補までで、一部の結果から自動選択しません。0件や読取失敗時はシリーズ一覧URLを手動入力できます。検索しただけでは対応の保存・素材取得は行いません。公開巻の明示巻番号が一意なら候補が入り、複数候補や欠番は手動選択になります。公開一覧の掲載順は巻番号に使いません。保存済みの有効な手動対応は維持します。
4. 各行の「BOOK☆WALKERの商品」で商品・版を確認し、必要なら選び直します。公開一覧の全商品から選べるため、「実巻3 → BOOK☆WALKER第4巻」のような別巻番号への対応も指定できます。同一商品の複数巻への重複指定はできません。対象にチェックを付けて「2. 選択巻の対応を確定・保存…」を押します。先頭巻の著者を代表として一度取得し、WorkとBOOK☆WALKERの作品名・著者・全巻対応をまとめて表示します。確認して保存するときに公開書誌を再取得しません。上下巻などで先頭巻を特定できない場合は実巻1の商品を指定してください。この対応付けではBOOK☆WALKERの公開書誌を優先します。Work側の未登録や不一致、公開著者の未取得は警告表示になり、保存できます。代表著者の確認元は記録し、全巻の著者を確認済みとは扱いません。保存後の「書誌差分あり」にマウスを置くと警告を確認できます。CatalogのWork metadataはこの操作では変更しません。複数巻の商品を入れ替える場合は、入れ替える全巻を対象にして一緒に保存してください。「未指定」で保存すると、その巻の対応を解除します。
5. 各巻の最大枚数（既定13枚、1〜20枚）を指定し、「全巻を選択」または「未準備巻を選択」で取得対象を選びます。初期表示は前回の要求が10枚や12枚でも13枚になり、13枚以上の前回要求と画面内の手動編集は保持します。「3. 選択巻を一括準備…」で対象と枚数を確認すると、確定済みの巻を順番に準備します。推定のままの巻は取得できません。同じ商品・要求枚数の正常素材は再利用します。「準備済みも再取得」を選ぶと先頭画像の変更も承認して再準備します。巻間は設定済みの待機を入れ、アクセス拒否・キャンセル・入力変更等では後続を未実行として止めます。巻固有の失敗は結果を残して次へ進みます。完了済み・旧正常素材は保持され、再起動後も対応と素材を再利用できます。
6. 準備画面を閉じ、「巻頭ページ補完…」を開くと全巻を自動照合します。本編1〜3枚目それぞれの最良候補が素材内で連続し、距離72以下・次点との差12以上なら追加候補を表示します。青枠は3枚連続一致、橙の点線は照合NGの参考位置、緑は追加範囲です。途中だけの一致は追加候補になりません。ずれた巻は保存ZIPの1枚目と同じ素材をクリックします。その直前までが追加範囲です。「画像を拡大・比較…」では素材と保存ZIPの順序、対応する枚目、取り込み境界、完成品の接続順を確認できます。画像クリックは表示の切替で、追加範囲は変わりません。保存ZIPの1枚目と同じ素材を表示して「この素材を保存ZIPの1枚目として指定」を押し、「この追加範囲を使う」で親画面へ戻します。途中ページを表示中はこの先頭指定を使えません。「手動：この素材まで追加」や0枚指定も利用できます。拡大・縮小・原寸・全体表示、同期移動と重ね合わせで比較できます。最後に「全巻を一括確定…」で手動修正・保存済みの枚数・自動候補をまとめて保存します。表示フィルタにかかわらず全話統合巻が対象です。候補のない巻は手動で追加範囲または0枚を指定してください。保存済みの枚数は自動候補で上書きしません。
7. 巻統合画面で「確定した巻頭ページを追加」を選び、生成確認で巻別の枚数を確認します。未準備巻を追加なしで収録する場合も、該当巻で0枚を確定します。既存の巻ZIPはコピーします。

フォルダー名の取得では、期間限定無料版が混在する場合、通常版の全巻対応を保存してから取得します。
未選択の`【期間限定無料】`商品の表記を除いたタイトルが、確定済み通常版1商品と完全一致する場合だけ、
その無料版を巻数の重複から除きます。未対応の通常巻・別版・7.5巻などは自動で無視しません。

既存の「巻頭ページ補完…」からも「全巻の対応・一括準備…」を開けます。
上下巻などで推定が「未指定」のままでも、各実巻の商品欄から上巻・下巻を選べます。
商品を変更した行には対象チェックが入るので、商品・版と対応を確認して「2. 選択巻の対応を確定・保存…」を押してください。
補完画面の「公開巻を選択…」でも全公開商品から数値番号のない商品を手動指定できます。選択だけでは保存せず、確認理由の入力が必要です。
単巻の「公開巻を選択…」「BOOK☆WALKERから準備…」も利用できます。
ローカル素材は「ローカル素材を紐付け…」「ローカル画像から準備…」で順序と利用根拠を指定します。
素材取得は通常試し読みだけを使い、購入済み・まる読み・読み放題へは切り替えません。
一括処理の結果は巻別に準備完了・再利用・失敗・停止・取り消し・未実行として表示します。

許諾済み素材は `work frontmatter` の `map`、`prepare`、`detect`、`status`、`cleanup` でも扱えます。共通オプションは `work frontmatter` と操作名の間に指定します。`prepare --manifest` のJSONは各行に `work_key`、`volume`、`directory`、`files`（先頭からのファイル名一覧）、`authorization` を持つ配列です。`directory` はJSONの場所を基準にし、`count` の既定は13枚です。現行素材の削除には `cleanup --apply` と `--invalidate-current` が必要です。

## 終了確定と元ZIP整理

完成品ができたら「終了確定」タブの「現在の終了条件を確認」を実行します。確認が通ったWorkは
「終了確定・アーカイブ」で保存できます。作品の状態や入力ZIPが変化すると再確認を求めます。
中断時は同じタブから復旧してください。手動アーカイブと終了確定済みの区別もこのタブで確認できます。
解除後の旧記録は履歴として保持されます。

元ZIPは初期状態では保持します。「元ZIP整理」は、終了確定済みのWorkで、完成品の全巻を
再検証できるときだけ、収録済みの元ZIPと対応するstatusを退避できます。
「元ZIPを退避…」を押すと、自動で完成品と元ZIPを検証し、対象と移動先の一度の確認で退避できます。
通常はフォルダ指定不要です。上の入力欄は、完成品を移動していた場合に現在の完成品フォルダを指定する欄です。
プレビューには件数、容量、
退避先、対象外の理由が表示されます。退避先は `output/Books-history/finalization/` です。
元ZIPを戻す場合はアーカイブ解除の前に「退避履歴を確認」からファイルを選びます。

永久削除は退避済みのファイルを選び、完成品の再確認後に「削除」と入力して実行します。
永久削除したファイルは復元できません。中断した場合はこのタブの「中断した整理を復旧」を使います。
物理電断後の永続性はストレージとファイルシステムに依存します。

## 取り込みを終えた作品をアーカイブする

作品名の行を右クリックし「作品をアーカイブする（全サイト共通）」を選びます。
確認ダイアログはなく、Watchlistへの保存後に通常一覧から隠れます。
同じ `work_key` の全サイト・全keyが対象です。別の `work_key` は同名作品でも別扱いです。

ツールバーの「表示」は「通常／アーカイブ済み／すべて」を選べます。
起動時は「通常」です。検索と取得状態フィルターは選んだ表示の中で適用されます。
「アーカイブ済み」または「すべて」で作品を右クリックし「通常に戻す（全サイト共通）」を
選ぶと復帰します。「すべて」では作品名に「アーカイブ済み」を表示します。

アーカイブ時にはその作品の実行チェックを解除します。通常表示でサイト等の親行を
チェックしてもアーカイブ作品は含めません。表示を切り替えて隠れた作品の選択も解除します。
アーカイブ済み／すべて表示では取得履歴の閲覧と明示的な作品削除ができます。
通常処理を再開する場合は、先に「通常に戻す」を選び、元ZIPの保管場所を確認してください。

設定はWatchlistのトップレベル `archived_work_keys` に保存され、次回起動後も保持します。
設定中はDiscovery・Batch・Grant-only・通常ZIP検査・再取得準備・採番の対象外になります。
取得履歴・ZIP・DiscoveryのON/OFF・Batchの取得条件は保持します。解除時もItem statusは保持します。
保存中・実行中・古い一覧・未保存の編集がある場合の操作制限はDiscoveryスイッチと共通です。
保存失敗時は行と選択を維持し、エラーを表示します。設定変更は待機中ジョブの既存の
Watchlist版チェックに影響するため、必要に応じ最新設定で再計画してください。

## トップ画面でIncremental対象のON/OFFを切り替える

一覧の「Incremental対象」列で、Watchlist項目のスイッチをクリックするか、セルを選んで
Spaceキーを押すと即保存します。確認画面や保存ボタンはありません。
ONにしてもDiscoveryは開始しません。「実行対象」のチェックと実行ボタンで開始します。
OFFはincrementalの巡回対象から外す設定です。fullはOFFでも実行できます。
既存のON/OFF値はそのまま引き継ぎます。登録済みの話のBatch取得は停止しません。
作品・サイト行の「有効N／全M件」は、検索で隠れた項目も含む集計で、一括変更はできません。

保存中は「保存中」と表示し、他のスイッチ・編集・入力パス変更・ジョブ開始・GUI終了を
一時的に止めます。実行中または終了未確認のジョブ、古い一覧、編集画面の未保存変更や
処理中操作がある場合も切り替えできません。未保存変更は先に保存または破棄してください。
保存後は一覧と開いている未編集の管理画面へ反映し、以前の変更プレビューは無効になります。
実行チェック、検索、並べ替え、フォーカス、展開状態、スクロール位置は保持します。

外部編集との競合や書き込み失敗は上書きせず、再読込を案内します。
「保存済み・表示更新失敗」と表示された場合、設定は保存されています。再読込してください。
待機中ジョブはWatchlist全体の版に結び付くため、この変更で実行が停止する場合があります。
ジョブ履歴から最新状態で再計画してください。Catalogや既存ZIPは変更しません。

## Watchlist管理・話数選択

### 新規登録・範囲・置換（作品単位）

ツールバーの「新規登録・範囲・置換」で作品編集画面を開きます。
上部の検索ボックスへ作品名またはwork_keyの一部を入力すると、一致する候補を表示します。
候補をクリック、または上下キーとEnterで選ぶと、その作品へ切り替わります。
英字の大文字・小文字は区別しません。入力するだけでは編集中の作品は変わりません。
「新しい作品」はwork_keyを入力し、「既存作品へサイト追加」は選択作品のwork_keyと
ラベルを引き継ぎます。未保存のまま複数サイトを追加できます。

1. 作品を選び、必要なサイトを追加して「作品内の全話一覧を取得」を押します。
2. 各サイトの古い順の一覧から「この話から」「この話まで」を指定します。
   「最古から」「新着も含める」で境界を開放できます。
3. 途中の置換は元一覧の行をShiftで連続選択し「別サイトの話に置換」を押します。
   置換先のkeyと開始・終了を指定します。「新規サイトを追加…」も選べます。
   サイト間の話名対応は自分で確認します。置換元と先の話数が違っても指定できます。
4. 「完成後の並び」でサイト別の区間を確認します。上／下への移動、区間の範囲変更・
   削除ができます。1話だけの置換や複数箇所の置換にも対応します。
5. 「変更プレビュー」で担当数・維持・担当外・未登録と予測順序を確認し、
   「Watchlistに保存」を押します。新規話の番号・ZIP名の最終確定はFull後です。
6. 保存後の「Full Discoveryを実行しますか？」でYesを選ぶと、そのまま既存ジョブへ
   登録します。Noなら設定だけ保存します。メイン画面の実行チェックは変更しません。
   Fullの進捗・サイト別の成功／失敗は、メイン画面の実行モニターまたは「ジョブ」で確認します。

マガポケ／Comic DAYS／ゼブラック／少年ジャンプ＋／ピッコマ／はなゆめ／
ヤングアニマル／BookWalkerの一覧と範囲・除外、カドコミの一覧と連続範囲に対応します。
BookWalkerは完全な1ページ・最新刊順のみ、カドコミは個別除外・全話除外が未対応です。
マガポケの従来のチェック式編集は下記の「Watchlist管理」でも利用できます。
新規登録にも既存の有効なCatalog v7を使用し、
保存前のDiscoveryやWork/Source仮登録は不要です。保存時点でCatalog・ZIPは変更しません。
Full失敗時も設定は保存済みのままで、自動再試行しません。無効keyは自動有効化しません。

Discoveryなどのジョブ実行中は編集できませんが、「×」またはEscで編集画面を閉じられます。
ジョブはそのまま継続し、未保存の変更がある場合は破棄確認を表示します。
この画面自身の一覧取得・プレビュー・保存処理中は、処理完了まで閉じられません。

Watchlist保存では、追加項目を対象keyの末尾、区切りの空行や次作品の見出しコメントより前へ
挿入します。既存の作品間の空行・コメント・改行形式を保持します。

範囲の外側の変更はFull成功まで以前のCatalog担当フラグが有効です。穴の除外は保存後
すぐ既存のBatch安全判定で拒否されます。既存の取得済み状態は別サイトへ引き継ぎません。
既存ZIPの削除・上書き・改名は行いません。番号変更後の整理は別のaudit/renumber操作です。

### プラネテスのPHASE24・25だけをComic DAYSへ置換する例

1. 作品検索で「プラネテス」を選び、「既存作品へサイト追加」を押します。
2. keyを`planetes-comicdays`、siteを`comicdays`、URLを
   `https://comic-days.com/episode/13932016480029865789`にします。
   work_key=`planetes`とラベルは引き継ぎ、有効にして追加します。
3. 「作品内の全話一覧を取得」を押します。追加したComic DAYS側は、そのまま置換操作へ進みます。
4. マガポケの最下部3行のうち、PHASE24「咆える犬」とPHASE25「光の速さで45分」を
   Shiftで連続選択し、「別サイトの話に置換」を押します。PHASE26は選びません。
5. 置換先をComic DAYS、開始をPHASE24、終了をPHASE25にして確定します。
6. 完成後の並びが「マガポケPHASE1〜23 → Comic DAYS PHASE24〜25 → マガポケPHASE26」
   であることを確認し、「変更プレビュー」→「Watchlistに保存」→Full確認でYesと進めます。

両サイトの一覧件数は異なるため、行番号ではなく話名で両側を選びます。
既存の取得状態・ZIPは移動せず、実際の取得はFull完了後にBatchから行います。

### 従来のkey単位編集

ツールバーの「Watchlist管理」から専用ウィンドウを開きます。既定は作品→サイト→keyのツリーで、
検索・状態フィルタ、key一覧、選択keyの編集フォームを使います。key一覧は参照用で、
編集はフォームから行います。label・enabledの変更と新規key登録はローカルで行えます。
編集中の話数チェックは、実行画面のkeyチェックとは別に保持します。
上の作品／keyペインと下の編集領域の境界を上下へドラッグすると、作品ペインの高さを変更できます。
上のkey一覧と下の話一覧は、選択した同一作品に属する全サイト／keyを表示します。
話一覧にsite・key・取得状態・話名の出典を併記し、編集中key以外は参照専用です。
未Discoveryのkeyも「未Discover / 一覧未取得」の行として残します。

「作品内の話名・全話一覧を一時取得（読取専用）」は共通Crawler Chromeへ接続し、Adapterの完全一覧
機能だけを呼び出します。対応サイトはMagapoke・Comic DAYS・ゼブラック・少年ジャンプ＋・Piccoma・はなゆめ・ヤングアニマル・BookWalker・カドコミです。BookWalkerは最新刊順で全巻が1ページに揃うシリーズだけが対象です。カドコミは連続範囲のみ対応し、個別除外・全話除外は保存できません。未対応サイトは接続前に停止し、
Catalogの参照一覧を表示します。URL・scope・archive_orderの変更保存には、対応する完全一覧と
Catalogに結び付いたプレビューが必要です。label・enabledだけの編集は一覧非対応でも可能です。
作品内のkeyを順番に読み取り、一時取得した話名をtitle列に表示します。取得した一覧はウィンドウ内だけで
保持し、WatchlistやCatalogへ保存しません。Catalog参照ではDiscoveryが保存する`order_label`を優先します。
positionはサイト上の並び順で、実際の「第何話」とは区別します。話名不明は未確認のままです。

カドコミで第108話以降を指定する場合は、作品編集画面で全話一覧を取得し、
「最古から」を外して開始を「第108話」にし、「新着も含める」をオンのまま
「担当範囲を設定」します。これにより108話のURLだけを`through_url`へ保存し、
今後の新しい話も対象にします。内部positionの121等と実際の話名を混同しないでください。
公開終了の話も順序確認のため表示しますが、取得可能と判定したものではありません。
URL一括登録の詳細画面では各keyの確認後に下書きを確定し、親画面で一括保存します。

話数は個別チェック、全選択／全解除、サイト上のpositionによる範囲選択で指定できます。
編集中keyの行を右クリックし「開始 from_url に設定」「終了 through_url に設定」で境界を入力できます。
別keyの行では「このkeyを編集」で切り替えられ、未保存変更があれば破棄確認します。URLコピーも利用できます。
非空の選択を連続範囲＋内側の`excluded_external_ids`へ変換します。「変更プレビュー」で
追加・維持・除外・未Catalog・不明、取得担当、Catalog反映前後、archive番号の差分と
既存ZIPの現在名／予測名・改名の必要性を確認します。詳細は下部テキストをスクロールして確認できます。
プレビューはWatchlist・Catalog・ZIP・管理DBを書き換えず、ticketやquotaを消費しません。

「保存」はWatchlistのlock・ハッシュCAS・atomic replaceで基本項目と範囲・作品内の順序を
まとめて保存します。空選択、重複担当、不完全／古い一覧、Catalogの変更、未確定の採番は停止します。
明示archive_orderの作品で未登録話の番号を予測できない場合も停止し、番号を捏造しません。
通常のブロック形式YAMLのコメント・未知キー・CRLFを保持し、安全に修正できない複雑な構文は停止します。

穴の除外は保存後すぐにBatch／Grant-onlyで拒否されます。除外IDの所属が証明できないkeyも停止します。
外側の境界変更は、Full／Scope適用まで以前のCatalog担当フラグが有効です。
「Full Discovery」はまず同一作品の話名を一時取得し、明示keyだけを既存の実行前確認へ送ります。
確認をキャンセルしても一時取得した話名はウィンドウ内に残ります。実行画面の選択は変更しません。
一時取得の非対応・失敗はCatalog参照へ戻し、停止理由を表示します。実行確認へは進めますが、
取得中のWatchlist変更や実行Job開始を検出した場合はFull確認も停止します。
新規keyも最新Inventoryを再読込して確認します。Full完了だけでwork全体のScope同期済みとは扱いません。
「Scope preview」「Scope apply」は別操作で、適用前に差分を確認し、Catalog job lockとrevisionを再検証します。
既存ZIPは保存・Full・Scope適用では改名しません。必要な改名は既存のmaintenance機能で別途行います。

未保存編集の切替・再読込・終了には破棄確認があります。非同期処理中、実行Job中、path切替時の
不安全な変更を止め、Catalog再読込で以前のプレビューを無効化します。
小さい画面では編集領域をスクロールできます。1,000行の合成一覧をWindows/DPR 1.5で描画し、
980×700と1400×1000の論理サイズを確認しています。実サイトの確認や権利消費は行っていません。

この作業環境の既存`.venv`にはインストール済みです。直接起動できます。

```powershell
.\.venv\Scripts\python.exe -m screenshot_crawler.gui --catalog catalog.sqlite --watchlist watchlist.yaml
```

管理DBの保存先を変える場合は`--management path\to\management.sqlite`を追加します。

pipのないuv環境では `uv pip install --python .venv/Scripts/python.exe -e ".[gui,dev]"`
を使えます。起動引数を省略するとルートのcatalog.sqlite/watchlist.yaml/crawler.yamlを
参照します。存在しないCatalogや旧スキーマを自動作成・移行しません。

## 合成データでレビュー

生成ツールだけが、明示指定した**新しいディレクトリ**にサンプルを作成します。
実行のたびに未使用の出力先を指定してください。GUIからは呼び出しません。

```powershell
.\.venv\Scripts\python.exe tools/gui_sample.py --output .tmp/gui-review
.\.venv\Scripts\python.exe -m screenshot_crawler.gui --catalog .tmp/gui-review/sample.sqlite --watchlist .tmp/gui-review/sample-watchlist.yaml --runtime .tmp/gui-review/sample-runtime.yaml
```

同じ作品に4サイト、取得済・外部取得・skipped・未取得、無効key、担当外Source、
未Discover、未管理、Scope未同期を含みます。実在する作品・認証情報・個人情報は
含みません。Artifactのパスは説明用で、対応するZIPは作成しません。

## 操作と値の読み方

- サイト別と作品別を切り替えます。チェックはWatchlist key単位で保持します。
  詳細表示用の行クリックとは独立しています。親チェックは検索で隠れたkeyも含みます。
- 検索・状態フィルタ・列ソート・階層の展開と折りたたみを利用できます。
  右ペインとの境界はドラッグで調整できます。
- サイト、作品、keyを選ぶと詳細が変わり、keyの話数行を選ぶとItemの直近CrawlRunと
  Artifact/保存先を確認できます。保存先の存在確認・ZIPの展開は行いません。
- 「取得済」はcompletedのみです。externalとskippedは別内訳です。
  対象総数は担当内Sourceを持つItem数、担当外はSource数です。
- 「直取候補」「Quota対象残」はCatalogと既存Site Policyによるローカル判定です。
  Quotaの対象話数とサイト共通の残枠は別です。実サイトの現在の取得可否を保証しません。
  取得機能が未対応でも、既知のチケット対象はQuota、有償話は有償未取得に集計します。
  例としてHERO'S WEBのquota/paidはこの分類に表示されますが、Batch取得対象には入りません。
- `—`は未確認・算定不能、`~`は未同期などの診断がある暫定集計です。
  未Discover・Scope未同期・未管理は正常な0件に置き換えません。
- 完全Inventory証拠の日時とアクセス観測日時は別です。再試行時刻は既存Policyと
  消費記録・設定に根拠がある場合だけ表示します。値は再読込時に更新されます。
- WatchlistのIncremental対象OFFとSourceの担当外は別概念です。OFFのkeyもチェックできます。

## 選択実行

keyを1つ以上チェックすると下部のDiscover、Batch Run、Grant-onlyが有効になります。
検索・表示モード・フォーカスを変えても選択集合はkey単位で保持されます。
通常はボタンを押すと選択したkeyでジョブを登録します。
fullは作品/key単位の実行を基本とし、OFFでも実行します。サイト行をチェックした場合や
複数作品を選んだ場合は、site名・作品数・key数・OFFも対象になることを確認してから登録します。
確認の初期選択はNoです。scope・個別除外・アーカイブの除外は維持します。
CLIの`discover --site SITE --mode full`と`--all --mode full`も実行前に確認します。
自動実行で確認を省略する場合は`--yes`を明示します。
候補数・Quota・スキップ理由の事前計算と表示は行いません。実行結果はモニターとジョブ履歴で確認します。
空選択はサイト全件として扱いません。Watchlist保存後も、対象keyと警告を示す
「Full Discoveryを実行しますか？」のYes/No確認を一度表示します。通常BatchではRunボタンの
tooltipにPiccomaの無料チケットを含む無料アクセスresourceを使う可能性を表示しますが、
実行時に確認dialogは出さずjobを登録します。Piccoma専用checkboxもありません。
下部の「最大件数/サイト」は各サイトへ独立に適用します。10なら各サイト最大10件で、
0は無制限です。通常Batchは取得スロット、Grant-onlyは試行数を制限します。
Grant-onlyのResourceは「Grant-only共通」で`all`または選択サイト共通の対応Resourceを選びます。
通常は共通設定だけを表示し、「サイト別」を展開するとサイト別に上書きできます。
各サイトの「共通設定」は共通欄を継承します。明示指定は共通欄を変更しても保持され、
折りたたみ後も有効です。ボタンの「N件指定」で上書きの存在を確認できます。
再読込でも選択値を保持します。以前のResourceが未対応になった場合は旧値を残し、
その値を使うGrant-onlyのジョブ登録を停止します。対応Resourceまたは共通設定を選び直してください。
展開先は横スクロール可能です。Resource設定は通常のBatch Run・Discoverには適用しません。

独立したJobとして管理DBへ登録し、専用workerプロセスが既存CLIの共通処理を呼びます。
起動時のInventory再構築、Catalog全体のハッシュ計算、GUI独自の候補計算は省略します。
複数サイトは順番に処理し、workerがCatalog job lock下で選択key・サイト・Resourceと、
Watchlist・runtime・環境設定・接続先・実行オプションのfingerprintを検証します。
待機中に設定が変わった場合は停止します。先行ジョブによるCatalogの更新だけでは停止せず、
最新Catalogを使って共通CLIが候補を計算します。範囲・権利・Quota・採番・保存先衝突の
安全検査は従来どおり実行時に行います。新方式導入前の待機ジョブは従来の厳密な計画検証を続けます。

CLIからは次のようにkeyを繰り返し指定できます。

```powershell
screenshot-crawler batch plan --site mangaone --key series-a --key series-b
screenshot-crawler batch run --site mangaone --key series-a --key series-b
screenshot-crawler batch run --site magapoke --key series-a --grant-only all
```

`--key`を省略した従来の`--site`全件動作は維持されます。

## ジョブキューと履歴（P3）

「ジョブ」を開くと、`output/management/management.sqlite` と
`output/management/logs/<job_id>/` の履歴を表示します。確認済みJobはキューへ入り、
サイトTaskは1つずつ実行されます。候補・skip・失敗・Resource消費状態はworkerの構造化
`events.jsonl`から取り込み、metrics writerが実際に作成したファイルパスとstdout/stderrログも
Task詳細から確認できます。履歴詳細には実行モード・最大件数・サイト別Resourceと、イベントごとの
site/key/item/source、Resource消費のyes/no/unknownも表示されます。候補0件のTaskは`no_candidates`として表示され、取得成功件数0と
サイト接続・消費成功を混同しません。
イベントの末尾が未完成でも次回pollで無視して再読込します。

メイン画面右上とジョブ履歴の「安全停止」は、実行中のジョブに協調停止を要求します。
Workerは処理中の候補やResource操作を安全な区切りまで進めて終了します。共有Chromeは開いたままです。
定期実行と待機ジョブはWorkerの終了後に続きます。停止したジョブ自体の自動再試行はありません。
CLIのCtrl+Cは実行中の処理に割り込む場合があります。GUIはWorkerが停止要求を確認するまで待ちます。
GUI再起動時にqueued Jobは自動実行せず、前回workerの同一性を確認できない実行中Jobも再接続・再実行しません。
再起動後に残ったqueued Jobは自動開始せず、履歴画面の「選択ジョブを開始」で明示的に開始します。
workerはPID、token、OS開始identity、heartbeatを記録します。GUIの異常終了後に前のworkerが残っている場合や、
起動情報が不足して同じプロセスか確認できない場合は、新規実行を保留します。heartbeatの古さは履歴画面に表示します。
終了済みJobの「最新状態で再計画」は現在の選択と設定で新しいJobを作成します。
古い候補をそのまま再利用しません。

管理DBはschema v2です。v1のDBはJobControllerが排他所有権を取得し、旧workerの停止を確認した後で移行します。
旧ジョブのPIDが再利用された場合は、保存した起動情報と現在のOS開始identityを照合して判定します。
旧workerの終了を確認できない場合は、対象JobのIDを示して移行を停止します。
同じディレクトリの `management.sqlite.v1-<ID>.bak` に移行前のSQLiteバックアップを作成し、既存ジョブとログ参照を維持します。
旧版GUIはv2を開けません。未知のschemaや破損DBを自動移行・上書きしません。
バックアップはアプリとworkerの終了後に管理DBと同じ場所の`logs/`を保存してください。
標準配置では`output/management/`全体を保存します。プログラムからは既存ファイルを
上書きしない`JobStore.backup_to()`も利用できます。

## P2/P3の制約

実行要求の作成は設定を読み取るだけです。実行開始後は既存のCrawler、Chrome/CDP、Catalog job lock、
Site Policyに従ってworkerを動かします。management DBはCatalogとは別に管理されます。
Rename remains outside the P2/P3 execution contract. Watchlist編集
and Scope apply are provided by the separate Watchlist management section above.

直近履歴はItemごとの最大Run ID、ArtifactはItem/種別/形式/backendごとの最新記録です。
過去のrunning記録を現在実行中とは判断しません。物理ファイル検証はしません。
異サイト間の同じ内容の話数を自動統合しません。未同期時の派生archive位置は不明です。

WAL形式のCatalogはP1ではエラーにします。SQLiteはread-only接続でも`-shm`を
更新し得るため、完全な非変更を優先しています。運用側で明示的に作成した一貫した
通常journal形式のバックアップを選んでください。GUIはcheckpointやjournal変更を
行いません。通常のCatalogServiceはWAL設定を要求していません。

設計は[GUI_INVENTORY.md](GUI_INVENTORY.md)、P2/P3の測定・テスト・独立レビュー結果は
[P2/P3 PROGRESS](../runbooks/gui-execution-p2-p3/PROGRESS.md)を参照してください。

## スケジュール実行とプリセット

Full Discoveryは保存時に「Incremental対象OFF・今後追加する作品を含む」対象site全体の実行を
承認します。対象siteや処理を変えると承認が外れます。旧Full設定は編集して承認・保存するまで
実行できません。既存の未開始予約は取消し、保存後に作り直してください。
旧予約の準備失敗で自動実行保留になった場合は、予約を整理してから「自動実行を再開」します。
Incremental DiscoveryはONのkeyだけを巡回し、FullはOFFも対象にします。アーカイブは除外します。

1. ツールバーの **スケジュール** を開きます。初回は **実行環境を紐付け** で、現在のCatalog、Watchlist、runtime、環境ファイル、保存先、ライブラリ、metricsのパスを確認します。
2. **追加** から、名前、時刻（24時間表記のJST）、曜日、処理、対象サイトを選びます。処理はBatch Run、Grant-only、Incremental Discovery、Full Discoveryから選択します。Batch RunとGrant-onlyの上限はサイトごとに適用され、空欄は無制限です。
3. 定期実行する行を有効にし、**全体 ON** にします。初回は全体OFFです。管理画面を閉じても、本体GUIが起動している間は約5秒ごとに予定を確認します。

**今すぐ実行** は、全体OFF・個別OFFでも保存済みの設定で手動予約を追加します。同じ設定の予約または実行中のJobがある場合は、別予約として追加する前に確認します。通常手動、定期、プリセット手動は共通のWorkerで順番に動きます。同時刻の定期予約は一覧順です。編集はダブルクリックでも開けます。複製は個別OFFで追加し、削除後も履歴に実行時の設定が残ります。

対象keyは実行できる段階で最新Watchlistから解決します。全サイト設定には今後の対応サイトも含まれます。Grant-onlyのResourceはSite Policyに従い、保存済みの明示Resourceを使えない場合は停止します。対象が空なら履歴に記録します。Batch RunとGrant-onlyは無料チケットなどを消費する可能性があるため、設定保存時と今すぐ実行時に確認します。定期発火時は保存済みの承認を使います。

全体OFF、個別OFF、設定変更、削除は該当する未開始の定期予約を取り消します。実行中のJobと手動予約は継続します。**実行履歴** から未開始予約を個別に取り消し、関連Jobの開始時刻、結果、ログを確認できます。「前回セッション / 要確認」の予約は自動開始されません。

Workerの終了を確認できたジョブの失敗・一部成功・通常の停止要求による取消や、候補の消費結果不明は履歴に残ります。後続の定期実行は通常のアクセス判定を通って続きます。失敗したジョブ自体の自動再試行はありません。

Workerの異常中断・終了未確認、予約の準備や開始、監視、管理DBのエラーでは **自動実行保留** になります。「安全停止」ボタンは実行中のジョブだけに適用されます。保留理由と未開始予約を確認し、**自動実行を再開** を選ぶと保留を解除できます。Workerの終了を確認できない間は解除できません。保留中の単発実行が成功しても保留は続きます。保留中にスキップされた定期予定は再開時にまとめて実行されません。

同じGUIがONのままPCからスリープ復帰した場合は復帰当日の予定だけを補完します。GUI終了中は発火せず、起動し直した時点から将来の予定を確認します。GUIの通常終了では未開始の定期予約を取り消します。別の実行環境を開くと適用を停止し、**実行環境を変更** を確認した場合は旧環境の未開始プリセットを取り消して全体OFFで保存します。

移行時は既存の管理DBと同じディレクトリにv1バックアップを作成します。戻す場合はGUIとWorkerを終了し、必要なv2履歴も退避してから、v1バックアップと対応する `logs/` を旧版用の管理ディレクトリに配置してください。管理DB一つを旧版と新版で共用できません。

画面は[管理一覧](gui-screenshots/gui-scheduler-list.png)、[編集](gui-screenshots/gui-scheduler-editor.png)、[実行待ち](gui-screenshots/gui-scheduler-waiting.png)、[自動実行保留（旧表示）](gui-screenshots/gui-scheduler-paused.png)、[履歴](gui-screenshots/gui-scheduler-history.png)を参照してください。検証記録は [GUI Scheduler PROGRESS](../runbooks/gui-scheduler/PROGRESS.md) にあります。
10万SourceのWindows非同期読込の測定は[性能結果](gui-performance.json)にあります。
初期ロード約3.9秒、表示切替約53ms、検索約32msでした。ロード中には最大約0.58秒の
タイマー遅延があり、大量データの初期処理に短い待ちが生じます。

## レビュー画面

サンプルで生成した画面です。PNGは認証情報を含みません。

- [サイト別](gui-screenshots/site.png)
- [作品別](gui-screenshots/work.png)
- [作品詳細](gui-screenshots/work-detail.png)
- [話数詳細](gui-screenshots/item-detail.png)
- [P2 選択実行](gui-screenshots/p2-execution.png)
- [旧P2 実行前確認（現行の通常起動では省略）](gui-screenshots/p2-confirmation.png)
- [旧P2 Grant-only確認（現行は操作欄に注意表示）](gui-screenshots/p2-grant-confirmation.png)
- [P3 ジョブ履歴](gui-screenshots/p3-jobs.png)
- [P3 中断・要確認](gui-screenshots/p3-interrupted.png)

P2/P3画面のWindowsキャプチャは、認証情報・実サイト接続・worker起動を含まない
合成データ専用ツールで再生成できます。出力先は毎回新しいディレクトリを指定します。

```powershell
.\.venv\Scripts\python.exe tools/gui_execution_screenshots.py --sample-output .tmp/gui-execution-screenshots --screenshots docs/gui-screenshots
```

このツールはInventory、確認ダイアログ、Jobs画面をネイティブWindowsウィジェットとして
保存します。実際のworker実行確認は、別途隔離Catalogを使うテストで行います。

Windows上でGUIを起動し、一覧の列幅、情報量、詳細レイアウト、チェック操作をご確認ください。

## Live execution monitor and job history (Phase 04)

The lower execution monitor and the Jobs history page share the same
`JobStore`, `JobController`, bounded fixed-path `LogTailReader`, and immutable
`JobResultPresenter`. The existing upper path/toolbar/tree/detail/action/error
layout and control meanings remain unchanged. The upper content now lives in
a scrollable viewport, so the user can enlarge the lower monitor without
squeezing the existing form/table minimums. A real vertical splitter drag can
reserve at least 400px for the monitor at 1400x850; resize, polling, and
follow preserve the selected ratio, and collapse/expand restores the prior
expanded size. History list/detail selection and scroll state are independent
from monitor job/stream selection; unchanged rows are not rebuilt, and changed
summary/detail text preserves a manual scroll anchor. Latest-event SQL keeps
terminal context beyond the old first-500 window.

The monitor exposes bounded stdout/stderr logs, omission metadata, structured
Discover/Batch/Grant summaries, and structured problems. Child execution uses
UTF-8 only at the child boundary; parent CLI encoding is unchanged. View
initialization/refresh failures are isolated from queue and safety state
handling, while controller/database failures remain fail-closed.

Phase 04 evidence is synthetic/offscreen plus native Windows captures under
`gui-screenshots/phase4-live-monitor-*.png` and
`gui-screenshots/phase4-live-monitor.actual.json`. Earlier native captures
record the pre-follow-up 980x600 request as actual 980x628; the follow-up
targeted geometry tests validate the scrollable 980x600 viewport behavior.
The report also records actual 1400x850 and history 1150x850 captures, with
worker/browser startup disabled. Root's follow-up native helper records
Windows/DPR 1.5, actual 980x600, a 230px monitor, a 326px upper viewport,
bounded header widths, a collapsed tree, Japanese log text, and no startup
QSplitter warning. Stress fixtures cover 50,000 Events and
50,000 log lines over
5 MiB, timer responsiveness, bounded rendering, manual anchor/follow, history,
rerun, and input-hash preservation. No operational Catalog, Watchlist, Books,
quota, ticket, real site, or CDP access was used.

Reproduce the synthetic captures with:

```powershell
.\.venv\Scripts\python.exe tools/gui_live_monitor_phase4_screenshots.py `
  --sample-output .tmp/glm-phase4-content-inputs `
  --screenshots .tmp/glm-phase4-content-shots
```

## URLから一括登録

ツールバーの「URLから登録」で専用画面を開き、URLを改行で貼り付けて解析します。
1回100行、1URL 4096文字、全体256KiBまで。解析はbackgroundで順次実行し、
「安全なURL変換・作品名取得も試す」は初期状態でONです。OFFならブラウザを使わず解析します。
取得・変換は対応する安全な経路だけに限定します。CDPが使えなくても、正規URLが
確定していれば手動確認候補を残します。解析自体で登録・Discovery・Captureはしません。
行を選んで作品名、読み、work_key、key、所属Workを編集します。「読みからID候補」は
機械提案です。「作品名・所属・IDを確認」で現在の編集を明示確定してください。
元URLを修正した場合は再解析が必要です。不正URLを確認操作で通すことはできません。
所属コンボで他の下書きWorkや既存Workを選ぶときも、異サイト作品の同一性は利用者が
判断します。既存WorkのIDは編集できません。登録対象チェックはWork全体に反映され、
メイン画面の実行チェックとは独立しています。未選択の候補や行切替前の手入力も保持します。
「既存作品を検索」に作品名・work_key・登録keyを入力すると、所属コンボの既存作品を
部分一致で絞り込めます。空白区切りはすべての条件に一致する作品を表示します。
大文字小文字・全角半角は区別せず、Watchlistの各labelとCatalogの作品名も検索します。
検索だけでは所属を変更しません。現在選択中のWorkは検索に一致しなくても残します。
「理由・必要な操作」列と、下部の選択行詳細の先頭で、blockedや確認待ちの理由を確認できます。
選択行の再解析は他の候補を消しません。画面を閉じるときは破棄/取消を確認します。
「範囲・完成順の詳細編集」はこのWork専用の下書き画面です。全話一覧を取得し、
範囲・完成順を調整したあと各keyの「このkeyの範囲・担当を確認」を押してください。
編集・一覧再取得で確認は失効します。「変更プレビュー」で差分を確認し、
「このWorkの下書きを確定」で親画面へ戻します。この操作では保存されません。
キャンセルはその子画面の変更のみ破棄します。
完全一覧previewはmagapoke/jumpplus/zeblack/comicdays/piccoma/hanayume/younganimal/bookwalkerが対応し、他サイトを含む
複数keyの詳細設定は未対応の理由を表示します。

「保存前プレビュー」で選択したWork全体の追加・既存設定・範囲・完成順・残作業を確認し、
画面へ戻って「一括保存」を押します。プレビューの先頭に、watchlist.yamlへ追加する項目と、
更新する既存項目の変更前・変更後をYAMLで表示します。key・work_key・site・url・enabled・
label、および設定済みのdiscovery_scope・archive_order・archive_segmentsを、保存時と同じ
項目名・値・順序で確認できます。これは変更項目の抜粋です。既存コメント・空白・無関係な
項目は表示を省略し、保存時は従来どおり保持します。
保存直前にもWatchlist revision、Catalog、所有関係、
詳細証拠の鮮度を検証し、選択集合を一度の原子的置換で保存します。競合時は保存されません。
Catalog再読込では手入力を保持しますが、詳細の確認はやり直してください。
保存済みWorkは候補から除かれ、未選択Workの編集は残ります。「URLから登録」で再開できます。
保存後の読戻しが確認できない場合は再保存を停止し、結果を明示して再読込を求めます。

保存後は既存のFull Discovery確認を一度表示します。「いいえ」なら登録だけ成功し、
Full未実行・Catalog未同期と表示します。「はい」なら既存の独立したFull jobへ渡し、
失敗はそのjobの結果で確認します。scope-sync、ZIP再番号化、Batchは自動実行しません。
解析・候補編集・保存ではチケットやポイント、購入、Captureを実行しません。

現在認識する起点URL（公式HTTPSホストのみ。`id`は各サイトの既存parserに従います）:

| サイト | パス |
|---|---|
| BookWalker | `/series/id/list/` |
| Comic DAYS | `/episode/id` |
| COMIC FUZ | `/manga/id`（既存の`position=thumbnail`も可） |
| 花とゆめ | `/episodes/id`、`/episodes/id/ページ番号`はbase episodeへ変換 |
| Jump+ | `/episode/id` |
| カドコミ | `/detail/KC_…_S`、同じ作品prefixの`/episodes/KC_…_E`からdetailへ変換 |
| マガポケ | `/title/id/episode/id` |
| マンガワン | `/manga/id/chapter/id` |
| ピッコマ | `/web/viewer/product/episode`、`/web/product/id/episodes`（末尾の `?etype=E` も可。一覧では安全なURL変換を有効にしてください） |
| ヤングアニマル | `/series/id` |
| ヤンマガWeb | `/comics/作品名`（ブラウザからコピーした `%E3...` 形式も可。保存時は日本語の作品URLに統一） |
| ゼブラック | `/title/id/chapter/list`、数値`/title/id`やviewer URLは同作品のlistへ変換 |

各サイトの既存許可query以外の任意query、fragment、短縮URL、別形式の作品/書籍URL、
上記の許可範囲外のpercent escapeはブロックします。作品名の自動取得は現在11サイトに
対応しますが、取得できるのは確認済みのページ構造・metadata形式の場合です。
マガポケ・マンガワン・Comic DAYS・Jump+・花とゆめも、話URLから作品名を取得します。
話名・著者名・巻数は作品名へ混ぜず、カドコミは内部の正式作品名を優先します。
正式名に含まれる副題・数字・全角文字は残します。取得後のlabelは手動でも調整できます。
HTMLのscriptを実行せず、ゼブラックは固定された公開作品情報APIだけを読みます。
ピッコマは入力のviewerを開かず同作品の一覧を読みます。一覧URLの `?etype=E` は読み込み前に取り除き、
一覧から確認した最初の無条件無料話のURLを登録候補にします。作品名が取得できなくても、
安全な正規URLが確定していれば手入力して明示確認できます。
一方、作品ページから話URLへの変換はサイトごとに対応が異なり、全サイト共通ではありません。

ピッコマは `/web/product/id/episodes` も、安全なURL変換がONなら対応します。
作品一覧の件数・表示順・同じ作品の話かを確認し、無条件で無料の最初の話URLを保存先にします。
一覧と無料表示を確認できない場合はblockedのままで、手動確認では解除できません。
貼り付けた一覧URLは「入力URL」、watchlist.yamlへ追加する話URLは「保存URL」として
保存前プレビューに表示します。URL変換の確認結果と範囲・完成順の編集用一覧に有効期限はなく、
時間の経過だけで確認済み状態や詳細設定をリセットしません（通常の作品編集も同じです）。
URL・所属・設定の変更やCatalog・Watchlistとの不整合があれば再確認が必要です。
登録時の確認結果は現在の無料・閲覧権利を保証せず、Discovery・実行時に別途確認します。
viewerは開かず、チケットやポイントも使いません。
作品名だけ取得できなかった場合は手入力で確認できます。対応形式と未対応理由の一覧は
[Stage 06対応表](../runbooks/watchlist-url-registration/06-site-coverage/CAPABILITIES.md)を参照してください。
