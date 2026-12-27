# Design Decisions

## WatchlistのON/OFFをincremental専用にする（2026-12-27）

`enabled`は日常巡回のincrementalだけに適用する。完結済み作品の担当site変更や手動grant後の
過去話再確認には、OFFのままfullを実行できる。YAMLのfield名と既存値は維持する。
fullは作品/key単位を基本とし、site単位・複数作品の手動実行は対象範囲を既定Noで確認する。
CLIの非対話実行は`--yes`、定期Fullは保存済み`allow_full_discovery`承認を必要とする。
旧定期Fullや旧queued Fullが確認なく対象を拡大しないよう、承認・要求の再作成を必要とする。
scope・除外・Archived・Batch取得条件とsource-native captureの契約は維持する。

## Magapokeの明示的な購入済みアイコンをownedへ分類する（2026-12-27）

あせとせっけんの最終話315965で、対象話の `c-episode-item__ico--purchased` と
画像alt「購入済み」を確認した。既存の判定表に購入済みクラスがなくunknownになっていたため、
明示クラスをownedへ対応付け、Policyもチケットを消費しないdirect候補とする。
読書履歴だけでは所有を推定せず、他の既知accessクラスとの競合は停止する。
購入操作、チケット、grant期限、Coreの共通契約は変更しない。

## 確認済みの別冊を独立した1冊として統合する（2026-12-27）

利用者の依頼により、がっこうぐらし！の別冊『おたより』を検出後に除外必須とする動作を変更する。
公開参照で名称と閉じた区間が確認でき、同一サイト・作品の全話IDが一意なready入力へ連続して
対応するときだけ、名前付き別冊として統合する。続巻番号は作らず本編へ混ぜない。
別冊に属するSource全件を保存し、生成・終了確定でも範囲とページ順を検証する。
部分的な取得や除外、順序の矛盾では停止し、別冊全体の明示除外は維持する。
本編の通常巻数と巻頭補完は番号付き巻に限定する。別サイトの番号再始動からは推定しない。
旧巻設定は別冊設定なしで読み込み、再照合によって新しい候補を作る。通常のCatalogや元ZIPは変更しない。

## BookWalkerの公開無料版を非消費directで取得する（2026-12-25）

利用者指定のseries 216977で、無料版の商品自身に`read_free`・「無料で読む」・同一UUIDの
正規`?sample=2`入口を確認した。文字列の「無料」や巻番号から権利を推測せず、
商品/ボタン/リンクの一致を使ってDiscoveryの`free`とPolicyの非消費`direct`へ接続する。
無料版は独立した商品UUIDのItemとして扱い、同巻の通常版や別キャンペーン版とmergeしない。
既存の範囲選択/個別除外で対象版を選ぶ。directの候補は購入済みと検証済み無料版を合わせて
安定した一意のcontrolとし、無料リンクのclick前再検証と同一CID・実確認した単一cty=1の
viewerを要求する。既知の試し読みcty=2やmode欠落/重複は許可しない。
無料版の完了を通常版全体の取得完了とは解釈しない。公開終了日時は未確認の書式から推測せず、
entry時の現在の無料入口をauthorityとする。新しいaccess strategy、共通Core分岐、schemaは不要。

## 巻照合で漢数字・大字の話番号と分割番号を分離する（2026-12-21）

地獄楽はピッコマの全13巻区間を取得できていたが、取得済みの「第壱話」等を数字として
読めず全巻未解決になった。さらに作品内の書式推定で「第壱話 (1)〜(4)」の分割番号を
話番号へ誤認していた。利用者の修正依頼により、SPECの漢数字一律手動確認を変更する。
明示的な話/回の見出しだけ、桁表記または十/百/千の降順表記と大字を比較用の数字へ変換する。
元ラベル・ID・参照digestは変更せず、分割番号を保持して一意性・連続性・近隣話・副題を検証する。
分割番号を無視すると途中の分割を巻開始にする危険があるため、無視する案は採用しない。
不正・未対応の漢数字は分割番号へのfallbackも拒否する。任意の副題や巻番号の数値化はしない。
保存済み参照と実ローカル158入力による読み取り検証で13境界・未解決0・生成プランreadyを確認した。
これは本文収録の独立検証ではなく、巻設定保存や完成品生成も行っていない。

## 巻照合の話番号を作品内の見出し書式で確認する（2026-12-15）

利用者指示により、独自の話番号語彙を作品ごとに追加する方法から、一般的な見出し構文と
作品内の書式確認を組み合わせる方法へ拡張した。登録済みepisodeラベル57,515件を読み取り調査し、
MISSION、Scene、作戦、第N曲、N冊目、Nページ、括弧、先頭ゼロ等を確認した。
独自の語彙はprefix/数字/suffix/区切りの書式として扱い、同一作品の単調な列に3つ以上の
異なる連続番号がある場合だけ採用する。任意の数字抽出、作品名の個別判定、取得位置への置換はしない。
同じ書式でも番号の再始動・順序の逆転や証拠不足は手動確認とする。標準見出しも含めて
重複番号・分割欠落・近隣話・副題の検証を通さなければ自動の巻開始にはしない。
巻/版/期間の番号、日付、番外編・休載・イラスト、複合話と小数は通常の話番号にしない。
副題の数式・固有名・日付を別話として誤認しないよう、登録ラベルの旧結果と比較した。
今回の調査で読めたラベル数は照合精度や巻収録の独立証明を意味しない。

## 巻照合で著者区切りの表記差と「拷問N」の話番号を読む（2026-12-15）

「姫様“拷問”の時間です」は公開19巻の区間を取得できていたが、著者の「/」と
空白の区切り差によって作品一致で拒否され、その先でも「拷問N」を話番号に変換できなかった。
巻参照内の著者比較を共通化し、NFKC・空白正規化と「/」の区切り置換だけを許容する。
名前の順序・人数に相当する文字列を保持し、空の区切り、名前の欠落・連結・入れ替えは一致にしない。
保存参照・登録URL・作品検索・開始話照合で同じ比較を使い、Catalogの著者は変更しない。
「拷問N」は明示的な話番号prefixとして追加し、数字抽出による任意ラベルの推測は行わない。
複数の話番号を含むラベル、番外編・小数・日付と分割の不整合を拒否する。

## ピッコマの話一覧で確認できた先頭の巻を部分照合する（2026-12-15）

利用者指示により、巻商品が8巻ある一方で話一覧の閉じた巻区間が7組の作品でも、
確認できた1〜7巻を照合する。巻一覧の1から連続する番号、全話一覧の先頭から末尾までの
閉じた連続区間、表紙の欠落・重複・矛盾確認を維持する。番号なし別冊や未標識の末尾を
部分照合へ取り込まない。残りの巻は「話区間未確認」と案内し、未配信という原因は推定しない。
取得済み入力が参照より先へ続く場合、別サイトの最終収録話は参照末尾の話を既存の
話番号・分割・近隣話・副題検証で特定し、不明なら手動指定を要求する。
確認した末尾より後の入力は自動除外しない。公開全巻数を使う名前の生成巻数一致と
手動境界・手動末尾の優先を保持する。保存済み参照は元の話・巻情報とdigestから再検証する。

## フォルダー名の巻数から確認済み通常版の無料重複を除く（2026-12-13）

公開26商品のうち通常25巻と期間限定無料版1商品が併存すると、自動判定が巻番号重複となり、
手動対応でも全26商品を要求してフォルダー名を取得できなかった。
同じ最新公開一覧・全実巻の確定対応を維持し、未選択の`【期間限定無料】`商品についてだけ、
その表記を除いたタイトルが確定済み通常版1商品に空白正規化後で完全一致すれば巻数の重複として除外する。
別版の表示は除去せず、通常商品・小数巻等の未対応は停止する。表示順や最大巻番号には依存しない。
無料版をCatalogでmergeしたり、Discoveryのspecial/access分類を変更したりはしない。

## 巻頭照合は3枚それぞれの最良候補と連続性で決める（2026-12-13）

先頭1枚の距離閾値で候補を絞る旧方式から、本編先頭3枚それぞれの最良候補を素材全体から探す方式へ変更する。
全体・余白除去・中央の最小pHash距離を使い、各距離72以下・次点差12以上・同じ開始位置からの連続を必須にする。
途中だけの一致、3枚不足、白紙や曖昧な候補では追加枚数を出さない。手動指定と明示承認は維持する。
利用者は24の少なくとも倍への緩和を指定した。ローカル「2.5次元の誘惑」25巻では48でも21巻が上限超過となる一方、
3枚の最良位置は全巻で連続し、最大距離68・最小次点差38を確認したため、上限72を採用した。
この1作品の候補確認を全作品の判定精度保証とは扱わない。GUIは一致・参考・追加範囲を分け、
保存ZIPの1枚目に対応する素材を指定して境界を計算する。拡大画面は比較対象と取り込み範囲を別々に操作する。

## 巻頭素材の公式試し読み転送はHTTP連鎖で結び付ける（2026-12-13）

BOOK☆WALKERの通常版1巻の正規試し読みが、公式の2段302で期間限定無料版のCIDへ転送されることを確認した。
巻頭素材では同一UUIDの`trial_reading`・正規`?sample=1`入口、既知APIの元商品`backUrl`、
主frame GETの302/Location連鎖、最終ビューアーのCID・`cty=2`・200をすべて確認した場合だけ受け入れる。
タイトルや巻数の類似では商品を対応付けない。選択商品を保持し、実CIDと転送証拠を素材の出所に残す。
以後のnative captureと巻き戻しは実CIDへ固定する。通常crawlの完全一致と未知転送の停止は保持する。

## 公開無料へ変わったquota候補は作品を再Discoveryして別候補を選ぶ（2026-12-09）

ユーザー指定により、Adapterがresource操作前の既存アクセスを肯定確認した場合は、
元話を再操作せず登録済みの同じkeyだけをFull Discoveryする。完全な同期で元Sourceの
公開無料化を確認したら、同じ作品・resourceの別quota候補に元のスキップ枠を使う。
自動Fullは同じsiteの1 Batch run全体で最大3回、同じWorkは最大1回とし、resource pass間で
予算を共有する。失敗・中止で予算を返却しない。公開無料化が確認できなければ以後そのsiteの
自動Discoveryを打ち切る。timeoutや未知状態を理由にこの復旧を開始しない。

## 本文を閲覧中のUNKNOWN後は通常Batchを続行できる（2026-11-28）

非消費direct取得で `UnknownPageStateError` が発生した場合、Adapterが同じPageで現在話と本文、
アクセスゲート不在を確認できれば、当該話を失敗として保存してPageを閉じ、再試行せず後続へ進む。
次話・ページ送り・ENDの証明とは独立させる。通常Batchに登録された全サイトで読み取りを確認する。

## ページ送りclick timeoutは同じPageを読み取って照合する（2026-11-23）

Magapoke / Comic DAYS / Jump+の次ページclick上限を1秒から3秒へ変更する。
固定sleepではなくPlaywright actionability待機で、条件成立時は即進行する。
click timeout後は既知本文位置がある場合だけ、既存page-change予算内で同じPageを
読み取り照合する。直後の連続本文位置・Adapterの描画安定が確認できた場合だけ継続し、
再clickや広告送り、END推定を行わない。Magapokeの通常navigation retryもこの経路では
使用しない。未解消時は元timeoutを保持し、既存の通常Batch single retryへ委ねる。
本文欠落・位置逆行/飛び・route変化・権利不明は成功にしない。control構造と結果を
非機密metadataへ記録する。source-native capture、アクセス・ログイン・quota規則と
共有Runnerの変更は不要。詳細はnote/00_core.mdの同日sectionを参照する。

## ガチャ結果を取得の必須条件にしない（2026-11-23）

Hanayume / Younganimalのガチャは任意の無料残数補充であり、取得権利の証拠ではない。
ユーザー指定により結果API/表示の照合と35秒の結果待ちを削除する。一度クリック後は
5秒待ち、新しい残チケット数で候補を選ぶ。操作失敗は再抽選せずログに残し、
read-onlyのhome/auth再確認とfresh stockで続行する。残数・権利不明、拒否、中止は停止を維持する。
紹介の×は既知dialog内の旧closeCpPop/現popCloseを両方認識し、homeとgacha各1回まで閉じる。
未知の紹介を推測で閉じず、Hanayumeは覆っている要素と親・controlの構造を記録する。

## 通常Batchの取得timeoutは同じ話を1回だけ再試行する（2026-11-22）

手動再実行で復旧する一時的な失敗の操作負担を減らすため、初回＋1回の計2回を上限とする。
同じエラーかどうかは比較しない。2回目も対象timeoutで失敗し、両Pageの終了と失敗履歴の保存を確認できた場合は後続へ進む。当該Itemはpendingとし、同じBatch内では選出せず、調査用の診断を残す。
対象は取得中の明示timeoutに限定し、UNKNOWN、guard、権利不明、拒否、Catalog/出力の異常は
再試行しない。最初のPageを閉じ、現在の同一target/Policyを再検証して追加消費のないdirectで
やり直す。チケット消費確認済みの失敗はgrantを保持してdirectへ明示的に組み直す。
BookWalker quota/resumeと、GETで初回無料権利を開始し得るYanmagaは再試行禁止を維持する。
全体再実行・新規quota・自動refund・grant-only replay・同一失敗fingerprint管理は導入しない。

## ComicFUZの公開無料取得はログイン状態で制限しない（2026-11-22）

Discoveryと公開無料話のcaptureから匿名状態の必須チェックを除く。
初期実装の未ログイン限定条件がshared Chromeの既存loginと衝突していた。
ヘッダーのログインリンクはhydration後にマイページへ変わるため、話のアクセス可否の証拠にはしない。
対象作品・話の一致、native一覧とDOMの完全な対応、行内の明確な`無料`表示を引き続き必須とする。
ログイン済みという理由でowned/grant/quotaをfreeに変換せず、ticket/charge/medal/purchase操作も追加しない。
この変更はComicFUZ Adapter内に限定し、Core・Policy・Catalog・browser sessionの契約は変更しない。

ComicFUZのnative `chapterMainName`はDiscoveryの行ラベルと同じ`split/join`で空白を正規化して照合する。
全角空白・連続空白の差だけを吸収し、作品ID・話ID・文字や記号の不一致は引き続き停止する。
work 3140 / chapter 82123で確認した最終本文+extraから残りextraペアへの過渡的重なりは、
検証済みthree-extra manifest・本文全保存・直前group・次の正確なindex/roleを条件にwait内だけ許可する。
重なりのcapture、任意のextra列、タイムアウト後の追加送りは許可しない。
ログイン時に追加される同classの案内欄は、既存の終端おすすめ欄と区別する。
終端は既存の正確なactionラベル、見出しに一致する一意なおすすめ欄、話タイトル、本文完了の証拠を必要とする。

chapter 81871（本文1枚）で確認したthree-extraの別配置にも対応する。
本文だけの最終group後は`(linked extra, unlinked extra)`、次に最後の`(linked extra)`を
それぞれADとして一度だけ送る。従来の本文+最初のextra後に残りextraペアを送る経路も維持する。
全本文保存・同じnative manifest・正確なindex/role・直前groupを必要とし、
送り済みgroupの履歴は最大2つの既知遷移に限定する。付録をcaptureせず、順序飛ばし・
繰り返し・終端未確認を成功扱いにしない。話IDやタイトルによる分岐は追加しない。

chapter 80350の最終本文見開きへの遷移で、次の本文2枚に最初のextraまで加える予測バグを修正する。
next body groupが2枚ならその2枚だけを期待し、最後の本文が1枚のときだけ最初のextraを添える。
単ページ開始・見開き開始のどちらでも同じ枚数規則を使う。過渡的な3/4枚をcaptureせず、
既存のindex/role/寸法/ready画像の安全性チェックと有界wait、ENDの肯定証拠は維持する。

chapter 73083の初期化失敗に対応し、一度読めたmanifestが先頭ページの安定待ちや巻き戻し中に
再び読めなくなっても、初期化の既存期限内だけ再取得を待つ。最初に束縛したmanifestは捨てず、
復帰後は全descriptor・開始mode・話IDの一致を必須とする。欠落中は画像判定やcaptureへ進めない。
復帰しない場合はtimeout、復帰後の構成変更やmetadata不一致は即停止する。
初期化完了後の検出・captureでのmanifest消失は従来どおりfail-closedとし、一般のcache fallbackは追加しない。

## Piccomaのgrant-only allは作品ごとに両種別を確認する（2026-11-21）

作品チケット系で全作品を巡回してから一気読み系で再巡回していた処理を、
作品ごとの一覧・作品ページの確認と、その作品内の明示的な種別passへ変更する。
同じ作品の初回確認では一覧navigation一回と作品home GET一回で両poolを選ぶ。
先行passで入口を試行した場合はCatalogを再planし、次の種別の当該作品poolだけ
再確認する。使用直前・直後の権利と残数の証明は維持する。
共通残数の配分は従来の全作品横断の種別優先から作品優先へ変わり得る。
Policyのdefault-false hookによる選択とし、他サイトの順序は変えない。
通常Batchと単一種別grant-onlyでも初回事前確認の一覧再GETを除くが、
各話の入口Page共有は導入せず既存のfresh entry・guard・消費確認を保つ。

## BookWalkerの同一ページ再描画では旧artifactを破棄して一度だけnativeを取り直す（2026-11-21更新）

retained final joinでraw current anchorが同一CID/counter/canvas/世代/安全flagを保ち、
geometry/contentの両versionだけが進むsingle-partまたはexact-two-partのraceに限り、新しいdraw/source/target
snapshotを選び直せる。旧JPEG/PNGの承認条件は緩めない。fresh current ROIのpinとfinal atomic
joinを全て通過したnative pixelsだけを返し、JPEG解析を繰り返さない。source/layout変更、
証拠欠落、pixel-only mismatch、2回目のraceはUNKNOWN。11月20日のSource1916で見開きの
同一ページ再描画を観測したため、従来のsingle-part限定回復を見開きへ拡張する。
両partの旧画像を破棄し、各partのfresh draw/snapshotと共通frameの両ROIを全て検証する。
片側だけの再描画や既存retry使用済みでは停止する。旧画像のproof、quota/nav/resumeの
表示条件一致規則は変更しない。
詳細authorityは`CAPTURE_STRATEGY.md`、実サイト確認範囲と未確認事項は`note/01_bookwalker.md`。

## 未操作のquota入口失敗では仮の再閲覧grantを取り消す（2026-11-17）

Manga ONEでlogin切れのままquota入口探索に失敗しても、開始時に保存した24時間grantが
残って次回をdirectへ誤誘導していた。既存の「失敗時もquota stateを保持する」原則には、
Adapterが入口操作未試行を明示できる場合だけgrant期限を元へ戻す狭い例外を設ける。
共通Batchはsite名やselectorを解釈せず`AccessEntryNotAttemptedError`だけを扱う。
quota timestampは保持し、click開始後・消費不明の失敗・後続のgrant更新は保持する。
Manga ONE以外のAdapterはこの例外を導入しない限り従来どおりである。

## Work削除の管理ジョブ確認は「将来の書込み競合」に限定（2026-11-15）

終了済みpartialを未知状態と誤判定し、過去の中断/監督エラーだけで永久に削除を止める挙動を
修正する。通常終了状態はmanagement.jobsの定義を共用し、過去summary/logは読まず、Planを
無効化しない。interruptedは無条件許可せず、identity/token/PID/OS start identityで終了を
証明する。証明不能・live workerと起動情報があるqueued/planning/runningは排他契約で止める。
worker_pid/worker_start_token/started_atが全て未登録のqueuedは、ageに関係なく未開始予約として
除外する。workerのadmission/start gateとCatalog lockを維持し、claim raceでも削除中に書込めない
ことを検証する。管理DB/logの削除、実processへのsignal、ジョブ履歴の書換えは不要。

ユーザー指示により、status全走査も廃止する。packagingがZIPと同じ相対pathへstatusを保存する
規則を使い、その候補だけを検証・退避する。別配置・別名の歴史的JSONは残し、その全alias検出は
保証しない。対象ZIPの全Artifact所有とroot/hash/identity、commit/復旧は引き続き検証する。

## D-001 Pythonを採用

### 決定
Python 3.12+ + Playwright Pythonを使用する。

### 理由
必要なPlaywright機能を満たし、利用者の習熟度を優先する。

---

## D-002 万能自動判定をv1で目指さない

### 決定
新規サイトはprobeしてSite Adapterを追加する。

### 理由
終了挙動・広告・次コンテンツ遷移がサイトごとに異なり、完全自動化は誤取得リスクが高い。

---

## D-003 CoreとSite Adapterを分離

### 決定
サイト固有ルールをCoreに入れない。

### 理由
サイト追加・修正ごとの回帰を抑える。

---

## D-004 設定ファイルだけで全挙動を表現しない

### 決定
設定ファイルは必要な単純データに限定し、複雑なロジックはPython Adapterに置く。未使用configをauthority扱いしない。

### 理由
独自DSL化と二重authorityを避ける。

---

## D-005 UNKNOWNでは停止

### 決定
不明状態で自動継続しない。

### 理由
別コンテンツ・広告・意図しない画面を大量保存するリスクを抑える。

---

## D-006 Locator / content bufferを優先

### 決定
固定screen cropより本文Locatorを優先する。Canvasでraw PNGを取得できる場合はcontent bufferを利用する。

### 理由
viewer UI混入と画面環境依存を減らす。

---

## D-007 Patternは補助部品

### 決定
Patternを重い継承frameworkにしない。

### 理由
例外が多い領域で抽象化を先行させない。

---

## D-008 Real-site automationはCDP接続を標準とする

### 決定
Real-siteの `crawl` / `login` は、外部で起動した通常ChromeへPlaywright `connect_over_cdp()` で接続する方式を標準とする。

Crawlerが実サイトごとにChromiumをlaunchして認証状態を個別管理する方式は標準にしない。

### 理由
通常Chromeのlogin/session、Cookie、localStorage等を維持しやすく、viewer固有の通常browser挙動を保ちやすい。またCrawler終了時にChrome process自体を終了せず、Crawlerが利用したPageだけを閉じられる。

---

## D-009 一般resumeは未対応、BookWalker quota Batchは限定対応

2026-11-19実装拡張: [BookWalker quota resume runbook](../runbooks/bookwalker-resume/README.md)
は通常quota Batchに限り再開参照の自動解決を許可する。新規runの非空出力拒否は維持し、
既存取得ID・Catalog/Source binding・manifest・画像整合性を確認した継続を区別する。
参照削除時は新規取得、破損時は停止とし、旧出力やquota履歴を暗黙に消さない。
購入済みreaderだけで実機検証し、実quota E2Eの成功とは区別する。

### 決定
一般の非空run directoryは拒否し、既存manifest/progressを暗黙上書きしない。
上記の限定経路だけ、Catalog bindingと取得ID・画像整合性を検証して同じ取得へ追記する。

### 理由
不完全なresumeより既存成果物保護を優先する。

---

## D-010 Save dedupe uses capture fingerprint as authority (SUPERSEDED)

### Decision

SUPERSEDED by the existing implementation adopted in commit `17e9115908582ad7627beef3742ea5c97e705a5b`. The current capture-part duplicate key is:

```text
(ContentIdentity(page_id, page_number, source_id, identity.fingerprint),
 part_count, part_index, capture_bytes_SHA-256)
```

The prior fingerprint-only rule remains here as history only. When every identity field is unavailable, the all-`None` fallback remains. Repeated full keys still use the existing `max_same_content` guard. Adapters must prove frame identity because an incorrect changed identity could admit stale bytes as a new page.

### Rationale

The earlier decision preserved then-verified BookWalker/MANGA ONE navigation behavior. The later generic Core change distinguishes logical pages and spread parts that share encoded bytes without changing end detection, page limits, or the repeated-content guard.

---

## D-011 Manifestをpackaging authorityとする

### 決定
ZIP対象はdirectory globではなくmanifest `pages[].file` とする。新規runは非空directoryを拒否し、無関係ファイルを含むsource directoryは丸ごとcleanupしない。

### 理由
古いPNG混入とuser file削除を防ぐ。

---

## D-012 Site固有の終端ヒューリスティックを許容する

### 決定
END判定に全サイト共通の「明示END DOM必須」ルールを置かない。実観測が安定している場合はboundedなsite-specific heuristicをAdapterに置く。

### 理由
Manga ONEでは最終advance後のpage image消失が実動作上の終端signalであり、未確認generic selectorへの置換の方が回帰リスクが高い。

---

## D-013 `note/` を現行実装スナップショットとして同期する

### 決定
仕様・実装・テスト・運用方法を変更した場合、同じ変更の中で対応する `note/` を更新する。

- Core共通変更は `note/00_core.md`
- Site固有変更は対応するsite note
- 共通変更がsite挙動へ影響する場合は両方

noteは履歴ログではなく「現在どう動くか」を詳しく説明する場所とする。履歴はGitと `docs/DECISIONS.md` に残す。

noteはauthority orderではcode/testsより下に置き、上位authorityと競合した場合はnoteを修正する。

### 理由
実装詳細をチャットや過去コミットだけに依存せず、次回作業時に現在の前提・既知の実サイト挙動・運用方法を素早く復元できるようにするため。

---

## D-014 共通Crawler Chrome / profileを標準とする

### 決定
Real-site automationでは、原則として1つの専用Crawler Chromeと1つの共通profileを利用する。

目標profile:

```text
.chrome-crawler/
```

BookWalker、Manga ONE、将来追加するサイトの認証状態は、Chrome自身がこのprofile内のCookie / localStorage / IndexedDB等としてサイトごとに保持する。

Crawler側では `bookwalker-auth.json` のようなsite別storage-state fileを標準の認証authorityにしない。

### 理由
普通のChromeで複数サイトへログインするのと同じモデルに寄せることで、認証状態管理をCrawlerから切り離し、site追加時のbrowser/session実装を減らすため。

---

## D-015 接続はCDP、操作はPlaywrightを標準とする

### 決定
CDPはBrowser Sessionへの接続手段として使い、通常のサイト操作はPlaywrightの高水準APIで行う。

標準:

- `connect_over_cdp()`
- `Page`
- `Locator`
- `goto()`
- `click()`
- `wait_for_*()`
- `evaluate()`
- `screenshot()` / canvas capture

Raw CDP Protocol (`new_cdp_session()` / `session.send()` 等) は、Playwright APIでは実現困難なChrome固有機能が必要な場合だけ使う。

### 理由
Locator、auto-wait、frame/popup処理、timeout、screenshot等をPlaywrightへ任せた方が実装が単純で安定する。CDPを低レベル操作APIとして各Adapterへ広げると保守性が下がる。

---

## D-016 Site AdapterはBrowser接続方式を知らない

### 決定
Site AdapterはPlaywright `Page` / `Locator` を受け取り、サイト固有DOMとviewer挙動だけを扱う。

Adapterから以下を行わない。

- Chrome process launch
- profile directory選択
- CDP endpoint解決
- `connect_over_cdp()`
- BrowserContext lifecycle管理

これらはCLI / Browser Session Layerの責務とする。

### 理由
Browser session管理とsite-specific automationを分離し、新規site追加をAdapter実装だけに近づけるため。

---

## D-017 共通CDP endpointをdefaultとしsite-specific overrideを許可する

### 決定
目標のendpoint解決順は次とする。

1. 明示CLI `--cdp-endpoint`
2. site-specific `<SITE>_CDP_ENDPOINT`
3. global `CRAWLER_CDP_ENDPOINT`
4. default `http://127.0.0.1:9222`

通常はglobal endpointと共通Crawler Chromeを使う。siteごとに別profile / Chrome instanceが必要になった場合だけsite-specific endpointでoverrideする。

### 理由
通常運用を単純化しつつ、複数account、extension差、site固有設定、session分離などの例外を将来許容するため。

---

## D-018 Browser Session共通化は仕様先行で移行する

### 決定
まずdocsを上記モデルへ更新し、その後に実装を移行する。

移行期間中はsite-specific launcher/profileを一時的なrollback経路として扱っていたが、これは完了後の標準構成ではない。

### 理由
BookWalker/Manga ONEの実サイトで動作しているAdapter挙動を壊さず、browser/session層だけを段階的に差し替えるため。

---

## D-019 共通Crawler Chrome launcherを標準運用にする

### 決定
Phase 2以降のreal-site運用では、`scripts/start_crawler_chrome.ps1` がrepository root基準で `.chrome-crawler/` をprofileに使い、port `9222` でChromeを起動する。既存listenerがある場合はprocess command lineでportとshared profileを確認し、一致する場合だけ二重起動せず既存Chromeを利用する。確認できない場合はerrorで停止する。

BookWalker/Manga ONEのloginは共通Chromeの専用new Pageで実行し、login後はPageだけ閉じる。認証sessionはshared profileへ保存し、remote Chrome processは閉じない。

shared-profileでのBookWalker/Manga ONE login・crawl・session共存と既存viewer behaviorを確認できたため、site-specific launcherは削除し、共通launcherを唯一の標準real-site入口とする。

### 理由
siteごとのprofile競合を避け、BookWalkerとManga ONEのsessionを同じChromeで保持できるようにする。既存viewer behaviorを変更せず、運用入口だけを共通化するため。

---

## D-020 Discovery対象は明示Watchlistに限定する

### 決定
Discoveryは `watchlist.yaml` に利用者が明示登録したtargetだけを探索する。

Schema v3では各targetはstableな一意 `key`、stableな `work_key`、`site`、Discovery起点 `url`、`enabled`、必須 `label` を持つ。`key` はDiscovery scope、`work_key` はWork identityを表す。Watchlistからtargetをremove/disableしてもCatalogを自動削除しない。

### 理由
site全体の無制限探索を避け、個人利用で管理可能な対象範囲に限定するため。またstable keyをsourceのDiscovery scopeに残すことで、full sync時のmissing判定を安全に限定できる。

---

## D-021 WatchlistはYAML、CatalogはSQLite 2テーブルとする（D-032でsuperseded）

### 決定
人間が管理するDiscovery targetは `watchlist.yaml` に保存する。

program-managed stateはSQLite `catalog.sqlite` の:

```text
items
sources
```

2テーブルを基本とする。

`works`、`crawl_jobs`、汎用history table等は初期実装では追加しない。

このCatalog構造に関する決定はD-032でsupersedeされる。Watchlistをhuman-managed YAMLとして分離する方針は維持する。

### 理由
設定と状態を分離しつつ、個人利用に対して過剰な正規化やDB構造を避けるため。

---

## D-022 Discovery AdapterはCatalogを知らない

### 決定
Discovery Adapterはsite固有のlisting/navigation/access-state観測を担当し、SQLiteへ直接read/writeしない。

Discovery ServiceがAdapter結果を受け取り、Catalog Serviceへupsertする。

### 理由
site固有Web操作と永続化を分離し、Adapter追加時にDB実装を持ち込まないため。既存Site AdapterとBrowser Sessionの責務分離と同じ原則を維持する。

---

## D-023 Discoveryはfull / incremental syncを持つ

### 決定
Discovery modeを次の2種類とする。

- `full`: target内の現在列挙可能な全sourceを同期する
- `incremental`: latest側から走査し、defaultではknown sourceが5件連続したら停止する

2026-12-26に、現行Service/testの5件と本文に残っていた2件の不一致を確認した。
ユーザーが「新着をすべて取り込み、既知5件が連続したら終了」を明示したため、
共有停止数は5件を維持し、仕様記述を同期した。Championcrossのscopeなしincrementalも
この境界で古いrange取得を停止する。旧話を含む全体refreshにはFullを使う。

site固有のaccess状態遷移によりknown-source streakが安全な境界にならない場合は、
Discovery frameworkに小さいsite-specific incremental stop policyを許容する。
default ruleは維持し、例外をCoreのsite名分岐にはしない。

full結果は `complete` を持ち、`complete=true` のときだけ同じ `discovery_key` scope内で今回未観測のsourceを `available=false` にできる。

incrementalでは未観測の過去sourceをunavailableにしない。

### 理由
初回/定期reconciliationでは過去access状態の変化も反映しつつ、通常更新では全件走査コストを避けるため。途中失敗したfull syncで既存sourceを誤って消失扱いすることも防ぐ。また、siteによって「既知であること」と「今後変化しない安定領域」が一致しないため、停止境界だけはsite固有policyで安全側へ調整できるようにする。

---

## D-024 Discoveryはexternal stateだけを同期する

### 決定
DiscoveryはURL、access mode、free期限、availability、last seen等のsite側stateを同期する。

`items.status`、`artifacts`、`completed_at` 等のlocal artifact stateをDiscoveryで変更しない。

### 理由
site表示の変化によって、既に取得済みのlocal成果物状態が壊れることを防ぐため。

---

## D-025 別siteの同一作品は自動mergeしない

### 決定
異なるsiteのitem/sourceをtitleやISBN等で自動mergeしない。

Discovery時にnormalized title、kind、order等から別siteの重複候補を検出できる場合はwarningを出すが、warning onlyとする。

### 理由
site横断identity resolutionは誤mergeの影響が大きく、個人利用では自動統合より利用者への気付きの提供だけで十分だからである。

---

## D-026 Access stateとSite Policyを分離する

### 決定
sourceの現在状態は:

```text
owned / free / quota / paid / unknown
```

で表す。期間限定無料は `free + free_until` とする。

1日N回、作品単位quota、再閲覧猶予等のruleはBatch側のsite-specific Policyへ置き、汎用rule DSLを作らない。

quotaは基本的にcrawl開始時に消費記録し、site上で追加quotaなしに再閲覧可能な猶予がある場合は `access_granted_until` を保存して扱えるようにする。

### 理由
「そのsourceの現状」と「site全体/作品単位の利用rule」は別概念であり、同じDB fieldや複雑なconfigへ押し込むと保守性が下がるため。

---

## D-027 Batch RunnerはCatalogを知り、CrawlerRunnerは知らない

### 決定
Batch RunnerがCatalogからsourceを選択し、既存Crawlerへ実行入力を渡す。

CrawlerRunnerの1 URL -> 1 run責務を維持し、Catalog read/writeを持たせない。

基本source優先順位は:

```text
期限が近いfree
通常free
owned
quota
paid / unknownは対象外
```

crawl + packaging成功時だけitemをcompletedへ更新し、`item_id / source_id / archive path` を対応付ける。

### 理由
既存Crawlerの単純で検証済みの責務を壊さず、Discovery/Batchを上位orchestrationとして追加するため。

---

## D-028 Source access stateとCrawler access strategyを分離する

### 決定
Catalogの `source.access_mode` と、今回のcrawlでCrawlerへ渡す `access_strategy` を別概念にする。

Catalog source state:

```text
owned / free / quota / paid / unknown
```

Crawler execution intent:

```text
auto
  手動crawlのdefault。Adapterがsite状態を観測して入口を選ぶ。

direct
  新規quotaを消費しない前提でreaderへ入る。

quota
  今回はquotaを利用してaccessを開始する。
```

Batch Runner / Site Policyがquota残数、scope、`access_granted_until` 等を評価して `direct` または `quota` を解決する。

例えばquota sourceでもgrant期間内なら `direct` とし、新規quota消費が必要な場合だけ `quota` とする。

Crawlerへdaily limit、reset rule、quota scope等のPolicy自体は渡さない。Site Adapterは受け取ったsite-neutralな実行意図をsite固有button/entry操作へ反映する。

### 理由
「sourceがquota対象である」ことと「今回新たにquotaを消費する」ことは同じではない。再閲覧猶予中のretry等を二重消費扱いせず、同時にCoreへsite固有quota ruleを持ち込まないため。

---

## D-029 Output metadataは明示入力を優先し不足分をAdapterで補完する

### 決定
Crawlerはpackaging用の `title / author / order / genre` をoptional inputとして受け取れるようにする。

metadata解決はfield単位で:

```text
1. Crawl Requestの明示non-empty値
2. Site Adapterが取得した値
3. packaging側の既存fallback
```

の順とする。

Catalog/Discoveryですでに分かっているmetadataはBatchがCrawlerへ渡してよい。一部fieldだけ指定し、残りをAdapterから取得することを許可する。

手動crawlではmetadata未指定をdefaultとし、現在のsite自動取得を維持する。

metadata overrideはsource URLやmanifestの実URLを置換しない。

### 理由
Batch経由ではDiscovery済みの確定情報を再利用でき、手動crawlでは従来の簡単なURL-only操作を維持できる。CrawlerへCatalog依存を追加せず、サイトDOMのtitle/author取得失敗にも強くするため。


---

## D-030 BookWalker Discoveryは手動登録series listをscope authorityとする

### 決定
BookWalker Discoveryは初期実装で、Watchlistへ明示登録された:

```text
https://bookwalker.jp/series/<series-id>/list/
```

だけを探索する。BookWalker全体や「まる読み10分」全対象の自動探索は行わない。

同じseries listに列挙された商品は、商品titleの文字列推定ではなく同一Discovery
group / packaging seriesとして扱う。stable source identityは商品UUID
`/de<uuid>/` とし、series scopeはWatchlist `discovery_key` で保持する。

Discoveryは各商品詳細ページのaccess controlを観測するがreaderは開かない。
access modeは強いsignalから `owned / quota / paid / unknown` を分類し、
`subscription_reading` actionだけを「まる読み10分」と解釈しない。

BookWalkerのincrementalは、既存 `paid / unknown` を再確認し、
run開始前から `quota / owned` だったsourceをstable boundaryとして停止する。
generic known-source 2件停止はBookWalkerには使わない。

BookWalker公式では、その日の「まる読み10分」終了後に対象作品でも通常の
「試し読み」が表示されるため、既知 `quota / owned` をtrial/unknown観測だけで
downgradeしない。

同じBookWalker external IDが別のnon-null discovery scopeに既存の場合、
scopeを黙って移動せずincompleteとして停止する。

### 理由
全作品探索は対象量が大きく個人利用の目的に合わない。series listを利用者が
明示選択することでscopeを小さく保てる。また同一series listはBookWalker自身の
groupingなので、title parsingよりseries identityとして信頼できる。

さらに「まる読み10分」終了後のtrial表示をそのままexternal state downgradeとして
保存すると、実際にはquota対象の既存作品を誤ってpaidへ戻すため、安全側に
stable-state preservationを採用する。

---

## D-031 BookWalker quota Batchの初回枠・残時間・strict entry

### 決定
BookWalker公式の「まる読み10分」は1日合計10分、AM5:00 JST resetだが、
初期Batchでは残り秒数を最適化せず、Crawler側のlocal safety policyを:

```text
05:00 JST ～ 翌05:00 JST
BookWalker site-wide
quota start = 最大1冊
```

とする。

2026-12-04更新。通常Batchの初回は上記の空き枠を要求する。途中巻の自動再開が実装済みになったため、
同じBatchが確認した正常完了に限り、専用readerの実測滞在時間を合計590秒から引いて次の巻を処理する。
タイマーと続行可否はBatchのメモリ内だけに保持する。Catalogの予約履歴とサイト側の利用条件を使い、
通常の試し読みをquotaとして取り込まない。

quota attemptはreaderを開く前に `quota_started_at` を記録し、crawl / packagingが
失敗しても同window内ではrefundや自動再試行をしない。

BookWalkerではManga ONEのようなsource単位の再閲覧grantを仮定せず、
`access_granted_until` をdirect判定へ使わない。

BookWalker Site AdapterのBatch entryはstrictにする。

- `quota`: 「まる読み10分」の強い固有controlだけをclickし、trial / owned /
  読み放題等へfallbackしない
- `direct`: 初期実装では購入済みfull reader「読む」だけをclickし、trial /
  maruyomi / 読み放題等へfallbackしない
- `auto`: 既存manual crawl互換のcandidate scoring/fallbackを維持する

requested strategyに合うcontrolが安全に一意決定できなければclick前に失敗する。

### 理由
初期Batchでresume未実装だった時点で10分を複数冊へ最大利用すると、途中でquotaが切れた巻を
安全に継続する仕組みが必要になり実装範囲が大きくなる。1日1冊なら既存の
1 URL -> 1 runモデルを維持できる。

また、trial readerは途中までしか読めなくても正常ENDし得るため、quota requestが
trialへfallbackするとpartial contentをcompleted扱いする危険がある。Batchでは
効率より誤completed防止を優先する。

---

## D-032 Catalog Schema v3は6テーブルを基本とする

### 決定
Schema v3のCatalogは次を基本構造とする。

```text
works
  └─ items
       └─ sources
            └─ source_targets

items
  ├─ crawl_runs
  └─ artifacts
```

画像・ZIP等のbinary本体はDBへ格納しない。SQLiteはidentity、external/local state、crawl履歴、
artifact metadataの正本とする。

### 理由
GUI、複数site、将来Android backend、実行履歴、成果物の移動・削除を、ItemやSourceの意味を
混ぜずに扱うため。DB容量はmetadata中心で小さく、binaryを分離することでbackupとstorage運用も分けられる。

---

## D-033 Workは管理上の刊行・配信系列とし、variantを先回りして正規化しない

### 決定
Workはユーザーが1作品として管理したい刊行・配信系列とする。Watchlistはstable `work_key` でWorkを参照し、
`label` は必須の人間向け表示名兼、新規Workの初期titleとする。

通常版、カラー版、合本版等はv3では別Workで扱ってよい。厳密な関連が必要になった時点で
`work_relations` / `item_relations` を追加する。

同じWorkで話ごとにsiteが違ってよい。同一Itemへのcross-site Source統合は自動で行わない。

### 理由
将来ケースを予測してEdition/Bundle等の階層を固定すると、未確認のsite要件にDBが引っ張られるため。
Work→Item→Sourceの境界を保てば、variant relationは追加tableで後から表現できる。

---

## D-034 CrawlRunとArtifactを分離し、DBを履歴の正本とする

### 決定
1回の取得試行は `crawl_runs` に成功・失敗とも記録する。実行時のItem/Source/Target参照に加え、
site/external_id/backend/target_key/locator等をsnapshotとして残す。

ZIP等の物理成果物は `artifacts` に分離し、SHA-256、byte size、storage backend、locator、
`present / missing / deleted / unknown` stateを保持する。Artifactは手動importを許容するため
`crawl_run_id=NULL` を許す。

Itemの `completed` は過去に正常取得済みという運用状態であり、Artifactの移動・missing・削除では
自動的にpendingへ戻さない。

### 理由
成果物は容量都合で移動・削除され得るが、「いつ何を取得し成功/失敗したか」は失いたくないため。
pathをidentityにせず、DBとpayload lifecycleを分離する。

---

## D-035 SourceTargetはbackendとtarget_keyで複数経路を表す

### 決定
SourceTarget identityは:

```text
UNIQUE(source_id, backend, target_key)
```

とする。通常Web Discoveryは `backend=web,target_key=default` をupsertする。
`backend` と `target_key` はCatalogではopaque stringとして扱い、enum固定しない。

同一SourceへWeb/Android等の複数targetを持てる。WebとAndroidでsite identityを共通化できない場合は、
同一Item配下の別Sourceとして保持してよい。

現行ExecutorはWebだけを実行し、Android対応時は上位dispatcherからWeb Runner / Android Runnerへ分岐する。
CrawlerRunnerやPlaywright PageをAndroid向け共通抽象へ無理に一般化しない。

### 理由
取得経路とcontent identityを分離し、将来backendや同backend内の複数routeが増えてもSource/Item schemaを
壊さないため。

---

## D-036 Schema v3は新規再構築し、v3以降はmigration + backupを標準とする

### 決定
v2→v3はmigrationを作らない。既存v2 DBをbackupした後に新規v3 DBを作り、Watchlistからfull discoveryで
再構築する。

v3以降のschema変更は `PRAGMA user_version` に基づく順次migrationを用意する。migration前にはSQLiteの
consistent backupを作成し、成功後にschema/integrityを検証する。

### 理由
現段階ではv2 local stateを移行する価値が低く、新規構築の方が実装と検証が単純である。一方v3では
CrawlRun/Artifact等の長期履歴を正本として持つため、それ以降はDB破棄を通常運用にできない。

---

## D-037 Watchlist discovery scope also defines acquisition ownership

### 決定

既存Watchlistの `discovery_scope` をDiscovery範囲と取得担当範囲の両方の正本とし、
Catalogの `sources.acquisition_enabled` は成功したDiscoveryがkeyごとに自動反映する
派生状態とする。Batchは現在のflagを使い、未同期・古いfingerprint・他keyのDiscovery失敗
だけでは停止しない。`scope-sync` はDiscoveryを伴わない厳密なwork単位の保守操作として残す。

`archive_order` は同一 `work_key` の全keyへ指定するか、全keyで省略する。指定作品のZIP
番号はarchive_order順、次に各keyのsite `display_position` 順で連結する。取得担当flagが
有効なら、paid/free、取得状態、Item status、availabilityにかかわらず位置を予約する。
担当外Sourceは番号から除く。未指定作品は従来命名を維持する。

Scope縮小はSourceを削除せず `acquisition_enabled=0` にし、ID・Item status・run・Artifact・
quota履歴を保持する。v6→v7 migrationは既存Sourceを有効のまま初期化し、migrationだけで
Scope同期や既存ZIPの変更を起こさない。同一siteのSourceを別keyへ移す機能は追加しない。

### 理由 / 仕様調整

2026-10-23: ユーザーの運用方針に合わせ、全keyの証拠が揃うまでBatchを停止する設計を変更。
一時的な担当外取得と番号ずれを許容し、取得を続けて後から保守する。成功Fullは自keyの
inventory分類（unboundedは全自key Source）を反映し、incrementalは観測Sourceを有効化。
失敗keyの既存flagと他keyのflagは保持する。新規Sourceは従来どおり有効をdefaultとする。
Batchのordered numberingは未確定positionをSource IDで安定整列する暫定値を許容する。
`display_position`や既存ファイルは推測で書き換えない。明示scope-sync自体の範囲証拠検証は
維持する。audit/renumberは現在のflagsと順序を使い、同期済みstampや完全一覧証拠を
前提にしない。アクセス権・resource消費・identity・保存先衝突の検査は維持する。

2026-10-24 simplification: normal GUI/Batch/audit/renumber use existing flags,
per-key order and archive_order directly. Intermediate numbers may be temporary;
one final explicit renumber aligns existing ZIPs. Sync stamps/full listing proof
are not execution or renumber prerequisites. DB stays v7, with no new tables,
JSON fields or per-key sync/digest state. Explicit scope-sync remains for known
deletions and offline repair; identity/file/hash/sidecar/CAS/rollback checks stay.

2026-10-23 user-requested refinement: separating archive numbering from access rights reserves
numbers for future in-scope paid sources and excludes out-of-scope sources. Batch and renumber
still share the same pure work-wide plan. Historical ZIP naming drift, old status mismatches,
and ambiguous old Artifacts are inspected only by the explicit read-only
`scripts/check_archives.py` maintenance command. Batch does not traverse old ZIP/status
files at planning, candidate entry or replanning, avoiding repeated filesystem I/O.
The audit supports explicit work/site/all selection; site selection includes whole Works
across sites. Current provisional numbering and Catalog acquisition flags remain in Batch. A
candidate ZIP collision or unproven candidate status sidecar, stale candidate naming/identity, access-policy failures,
and other safety errors remain blocking conditions. The candidate ZIP must be absent. A completed
status sidecar is reusable only when its exact `archive_path`, valid page count, and same-Source
Catalog run/Artifact history are proven. Structured proof needs a matching output identity and at
least one successful timestamp-matched run with a same-Item ZIP Artifact; unrelated aliases and
additional same-Source runs do not invalidate it. Tokenless legacy proof instead requires
unambiguous same-Item/Source filesystem references at that path; non-filesystem references are
not used as local proof and do not invalidate otherwise complete filesystem evidence. Malformed,
foreign, unreadable, or ambiguous status stays blocking. The
sidecar is refreshed as part of successful packaging, while crawl/pre-package failure preserves it.
Grant-only/resolver passes skip output occupancy because they create no files; capture replans
restore the check. Candidate paths are checked again immediately before packaging; a
collision detected there fails without overwriting that file. If packaging has generated the new
ZIP/status pair and hashing or Catalog finalization then fails, keep that pair for inspection rather
than restoring the old sidecar over it. Explicit strict renumber remains a
separate operator-controlled maintenance operation.

---

## D-039 Work editing and explicit archive segments

Accepted 2026-10-27. Work-level registration and scope editing can be saved
before the first Full Discovery. Complete site-native listing proof validates
selection; absence of Catalog identities or final ZIP names alone does not block
Watchlist save. Existing unknown ownership and proof checks remain fail-closed.

Use optional per-target archive_segments (order, oldest-first start/end external
IDs) to interleave one site's intervals around another site's replacement.
Do not split existing keys or reparent Sources. Segments are all-or-none within
a Work and cannot mix with archive_order. The shared numbering plan requires
exactly-once placement of enabled Sources and fails closed on unresolved anchors.
Ordering fields extend existing configuration JSON without a DB schema migration;
they do not change site scope fingerprints. Legacy ordering remains compatible.

Replacement selects both intervals manually, permits unequal counts and never
propagates completion. Existing history and files remain. Save is Watchlist-only;
the user can approve Full once after save to register/reflect changes using the
existing job/fingerprint/lock path. Neither automatic scope apply nor archive
deletion/rename is coupled to this flow.

## D-038 Watchlist exclusions use a bounded safety overlay

### Decision

The Watchlist scope editor stores a checked complete listing as an inclusive
range plus sorted `excluded_external_ids`. Exclusion-bearing Discovery must
prove one complete, identity-bound listing and validate every exclusion before
creating a Work or upserting a Catalog Source. The validated observation is
replayed once by an adapter that explicitly supports the capability; unknown,
out-of-range, stale, or unsupported exclusions fail closed. Magapoke, Zeblack,
Jump+ and Comic DAYS support this capability. Zeblack/Jump+/Comic DAYS replay requires the live,
matching one-shot cache; expired or missing preflight proof is rejected.

Normal Batch continues to use the last reflected per-key Catalog flags. A
newly saved exact exclusion receives a narrow deny overlay before Policy,
quota allocation, adapter creation, resolver, reader, grant-only, replan, or
capture entry. An exclusion whose ownership or complete-inventory proof is
unknown blocks the affected key before Policy. Other keys and historical
Sources remain untouched. This does not restore a global scope-sync or
Watchlist-fingerprint execution gate; outer boundary edits remain visibly
pending until Full or explicit scope apply.

### Tradeoff

The overlay closes the immediate rights-consumption hole created by saving a
new exclusion without changing the established legacy behavior for temporary
outer-range edits. It accepts a short-lived Catalog/Watchlist mismatch until
Full or scope apply and adds adapter-bound proof/replay complexity. A global
sync gate would be simpler but would stop unrelated keys and contradict the
adopted current-flag Batch contract.

Preview remains read-only: it does not mutate Watchlist, Catalog, ZIPs, quota,
tickets, or access resources. Archive-number predictions require an immutable
source-joined Artifact/collision snapshot and the shared full-stem naming
primitive; missing or ambiguous facts are reported as UNKNOWN.

## GUI per-site limits and common Grant-only settings (2026-11-21)

Restore the operator-requested per-site maximum count. The 2026-11-19 Piccoma
ticket change introduced subtraction of candidate starts across sites; this
changed the earlier GUI semantics and was not required by site ticket behavior.
Pass the same requested limit independently to each site. Keep each site's
existing crawl-slot/grant-attempt meaning, resource-pass sharing and failure stop.

Reduce the default GUI controls to one common Grant-only Resource selector, with
expandable site overrides. Common choices are `all` and resources supported by
every selected site. Site overrides remain active when collapsed, with their
count visible, and take precedence over later common changes. Unsupported saved
choices remain visible and block their use; no fallback is introduced. Sign the
resolved mapping in the existing request format. Normal Batch and Discover do
not use these Resource controls.

## GUI direct execution with configuration-bound requests (2026-10-29)

The operator does not need the detailed candidate-confirmation screen. Normal
Discover, Batch Run and Grant-only therefore enqueue directly. The GUI stops
rebuilding Inventory and calculating candidate plans for confirmation; the new
worker path also removes the repeated preview plan and whole-Catalog file hash.
Grant-only retains a visible consumption warning. Watchlist-save Full retains
one compact confirmation showing target keys and warnings.

New requests carry an explicit versioned input-fingerprint kind, covering selected
keys and their sites, per-site Resources, mode, limit, paths, Watchlist/runtime/env
contents and effective endpoints. Only hashes of sensitive inputs participate
in the fingerprint; raw environment secrets are not written to job records.
The worker checks configuration drift and all key/site/Resource mappings while
holding the Catalog job lock. Unknown versions fail closed. Old persisted requests
retain their original plan-fingerprint checks without a management schema change.

Catalog contents deliberately do not belong to the new input fingerprint:
no candidate-count promise is being confirmed. A queued job uses the latest
Catalog and the existing common CLI Planner/Executor checks. Earlier jobs may
change Catalog without forcing the next job to stop as stale. Scope, ownership,
access, quota, numbering, output collision and cancellation protections remain
in their existing shared execution path. Site tasks continue sequentially, so a
later site's planning failure can follow an earlier successful site; job events
preserve those results. Configuration changes still stop a queued request and
are never silently accepted or retried.

This trades a frozen preview of candidate counts for shorter startup and useful
serial queues. It does not remove the actual Batch plan, make jobs parallel,
modify site pacing, or apply Watchlist scope changes to Catalog before Discovery.

## BookWalker local枠の手動復元と調査scriptの配置 (2026-11-01)

reader entry失敗後の再実行と、成功後の残時間による次冊取得は、同じ手動操作で
current windowのlocal枠を1枠戻すものとする。現行のsite-wide capacity=1では、
`quota_started_at`の解除で対応できるため、追加許可の台帳やschemaは追加しない。
CrawlRun・Item status・Artifactは保持する。枠は累積しない。

`restore_bookwalker_quota.py`はcurrent windowの予約1件だけを扱い、既定dry-run、
Catalog job lockとtimestamp compare-and-setを維持する。通常の小さなstate更新で
毎回DB全体をbackupせず、Source/CrawlRun指定と過去日の修復optionも廃止する。
複数予約は曖昧なまま処理せず停止する。自動refund/retry禁止とstrict entryは継続し、
サーバー側の残時間の増加・推定は行わない。分数管理と残時間表示は今回の対象外とする。

BookWalker専用の診断・Probe・圧縮比較・timing分析は再現手段として削除せず
`poc/bookwalker/`へ移動し、関連の調査testは`tests/research/`へ分離する。
`scripts/`は通常運用・保守用として整理する。

## Hanayume修復の人間による取得採用と非現行履歴binding（2026-11-11）

Stage 01の候補・API identity・本文同一性を区別したまま、Stage 02ではユーザーが確認した
報告と採用方針を明示承認できる。旧completed→新pendingは検証済み旧ZIPを利用でき、
新旧completedは新を優先する。分割/統合は旧取得範囲が揃えば参照によるexternal coverage、
不明・不足時は新側の再取得を許容する。候補生成だけではcompletedを伝播しない。

schemaを変更せず、旧Sourceは非現行履歴keyへ明示的に移して取得担当をOFFにする。
同じtransactionで保管用bindingをscope configuration historyへ登録し、既存のremoved-key
判定を再利用する。これはmaintenanceによるlocalな保管設定であり、過去のWatchlist掲載や
site listingの証拠とは主張しない。Watchlist、通常Discovery、Batchのsite分岐を増やさない。
次のFullで再有効化し得るflag-only退役や、履歴削除による見かけ上の整理は採用しない。
ユーザーの追加方針として、新旧pendingのうち取得/利用履歴・権利・手動編集・別Source・個別Targetが
ない旧DB行は保管せず削除する。消す履歴自体がないケースに限る。保護対象のあるpendingは履歴保管する。
削除予定IDをpreview/tokenへ含め、verified backupとtransaction内の再検証後だけ削除する。
監査markerは残す新Itemへ記録する。旧IDのaliasは作らず、旧IDがサイトへ再公開されたら通常Discoveryの
新規pending扱いとなる。新IDは維持するため、現行listingの再Discoveryで新pendingが重複しない。
identity移行で空く旧IDはquotaを持たない履歴aliasで予約し、再登場は所有権guardで停止する。
異常な再登場を自動復帰させる処理は持たない。

単純1対1だけ既存SourceIdentityMaintenanceの検証を一括transaction内で再利用する。
pristineでないdonorを無理にmergeしない。複数話のZIP切断/結合、Run/Artifact再帰属は行わない。
external coverageの出典はItem noteと移行planのArtifact ID/pathに残し、新Artifactを偽造しない。
監査markerも同transactionで書き、再applyはno-op。Watchlistを変更しないためDBとファイルの
跨transactionは不要。運用applyには具体的なプレビューとverified backupを先行させる。

追加の履歴ZIP分離（Stage 03A）はCatalog移行から分ける。履歴Source専用のItemのZIPだけを
Books-historyへ移動し、同pathの全Artifact locatorを更新する。現行Itemとの共有、external coverage、
他Item/Workとのpath共有は維持する。通常のDiscovery/Batch/採番処理には分岐を増やさない。
元のZIP名とbytes、Run/status/manifest snapshotは保持する。同一filesystemの排他的hardlink＋元path解除で
既存移動先を上書きしない。非対応filesystemではcopy/deleteへ暗黙fallbackしない。
DB/filesystemは一括atomicではないためverified backupとpersistent journalを先行し、通常例外を復元して検証する。
強制終了・commit状態不明・復元失敗はRECOVERY_REQUIREDとし、未解決journalがある間はapplyしない。
## Work単位完全削除の公開境界（2026-11-14）

Stage04で、CLIとWindows GUIは同じ `WorkDeletionPreviewService` のPlan/tokenを
authorityとして使う。CLIはJSON dry-run/applyと明示的なrecover/bindを提供し、GUIは
Work行のコンテキストメニューから隔離QRunnableダイアログを開く。既存Discovery・
Batch・Captureの意味は変更せず、preview/applyはCatalog identity、Watchlist revision、
管理DB binding、全依存ID、Artifactの強いfile identity、manifestを再検証する。

既定の削除rootは `output/Books` / `output/Books-history` / `output/crawl-status` と、これらの
外側の `output/trash/work-deletion`。履歴ZIPは同じ所有・file検証を通し、退避先でも
`Books-history`を維持する（2026-11-18ユーザー承認）。履歴rootはLibrary名に`-history`を
付けた兄弟が既定で、明示override可能。履歴分離で残した旧statusを推測移動しない。
interruptedの起動側PIDもcreation identityで照合し、旧jobはchildより後に作られた
起動側PIDの再利用を証明できる場合だけ除外する。UNKNOWNは引き続き停止する。
実データへのfallbackは禁止し、テストでは全pathを
tmpへ固定する。previewは無書込、confirmationなしのApplyは禁止、未知状態や途中失敗は
BLOCKED/RECOVERY_REQUIREDとして非成功終了にする。実サイト・実Catalog・実Watchlist・
実ZIPの検証はこのStageの受入条件に含めない。

## URL登録・Work編集の時間による失効を廃止（2026-11-19）

複数作品の登録・範囲調整中に先頭の確認結果が300秒で失効し、再解析によって
詳細設定まで無効になるため、URL変換の証拠とWorkDraftの編集用完全一覧から
経過時間の上限を廃止する。5分はサイトの制約ではなくアプリ側の観測鮮度上限であり、
実サイトの最新性を保証する値でもない。編集用snapshotは明示的な更新・入力変更まで
保持する。通常の作品編集も同じ検証を使用する。

設定の保存と現在の閲覧権利は分ける。保存時もURL・作品/話identity、一覧完全性・digest、
範囲と完成順の一致、所有関係、確認済み編集版、Catalog/Watchlistの整合性を検証する。
不正・timezone不明・未来の観測日時は拒否する。URL修正・再解析や設定変更による
確認の無効化、保存時のlock/CASは維持し、実アクセスはDiscovery/reader preflightで確認する。
Discoveryのone-shot replay TTL、無料公開・レンタル等の権利期限は本変更の対象外。

## Archived Works and normal operations

Work archiving covers the whole `work_key` in both the Watchlist and Catalog.
Discovery, acquisition, quality checks, preparation for re-acquisition and
renumber use the current archive state. Archive saves share Catalog job
exclusion with managed execution. A restore preserves historical status and
requires an operator to review the location of the original ZIPs.

## 作品終了処理の巻頭ページ補完（2026-12-06、2026-12-07更新）

任意の巻頭補完は、許諾済みローカル画像の明示的な採用と、先頭話ZIPの画像照合で行う。
BOOK☆WALKERの公開書誌は商品紐付けの証拠に使う。利用者の明示的な続行指示に基づき、
確認した商品の通常試し読みから先頭素材を準備するGUI経路を追加する。
素材manifestには実行指示、商品IDとURL、取得形式、順序、終了理由を記録する。
公式な許諾を確認したとの主張には置き換えない。通常のauto入口では購入済み等が
優先されるため、素材経路だけで既存の厳密な入口選択をTRIALに限定して再利用する。
枚数停止は保存確定後・次ページ送り前に限定し、通常のmax_pages超過や未確認ENDを
素材準備成功へ変換しない。
全巻の巻対応は公開商品の明示巻番号による候補推定と、利用者の確認を分離する。
全商品から別巻番号・版への手動対応を許可し、公開シリーズ所属・公開書誌の確認は維持する。
2026-12-07の利用者指示により、この対応付けではBOOK☆WALKERの作品名・著者をauthorityとする。
Work著者の未登録・不一致、作品名の差分、公開著者未取得は警告として保存確認に表示し、
これらを自動拒否条件にはしない。公開書誌と差分を対応記録に保持する。
Catalog/WatchlistのWork metadataを変更する操作とは分離する。
同一商品の重複対応は拒否し、商品の入れ替えを中間状態なしで保存するため複数巻を
一つのCASで確定する。保存済みの有効な手動対応は再推定で上書きしない。
一括取得は独立した素材準備として既存単巻サービスを直列実行する。通常Batchの意味は変えず、
巻別の正常世代を確定してから次へ進み、アクセス停止とキャンセルでは後続を実行しない。
追加枚数は0を含む明示確定とし、出力計画の証拠に素材世代・順序・承認を含める。
補完画面の自動候補と手動修正を一つの確認で全巻保存できるようにし、高確信度だけの一括操作を置き換える。
既定の素材は13枚にする。比較は本編先頭を含む最大3枚なので、追加10枚と3枚連続一致には13枚必要。
全巻準備表は前回の10枚/12枚を初期値へ戻さず、13枚以上を初期表示する。画面内の手動編集は保持する。
JPEG優先とnativeロスレスWebPを維持し、素材経路ではCanvas/screenshot fallbackを禁止する。
元ZIP退避は保存済み完成品パスと既定履歴rootでpreviewから適用まで一つのボタンで進める。
出力の再検証は完成品と保存済み証拠で成立し、巻頭素材の保管期間と元話ZIP整理を独立させる。

## 完成品のバックアップ移動と作品フォルダー名（2026-12-08）

利用者はBooks-finalizedからバックアップへ完成品を移動する運用を行う。生成記録だけを残して
元の出力先がなくなった状態を再生成不能とせず、移動／不在を明示した生成確認を通して再生成する。
移動先を推測して変更せず、旧生成記録を独立した履歴へ保存する。既存品は内容と所有を検証し、
上書き削除ではなく退避する。名前変更時のrollback先は旧名称とする。
作品フォルダー名は利用者指定の`隙間_高妍_全04巻(完結)`形式を採用し、公開作品名・著者・巻数は
BOOK☆WALKERの公開情報による。完結は既定ONの手動チェックであり、巻数からは推論しない。
名前未設定かつ取得元を一意に特定できるGUIでは自動取得・保存する。既存の名前は維持する。
書誌を取得できない場合は従来名を維持する。巻数の重複・欠番・番号不明や生成巻不足は拒否する。

## BOOK☆WALKERの代表書誌とフォルダー名の自動設定（2026-12-09）

利用者指示により、全巻対応の著者確認は先頭巻を代表として一度行い、保存後の再取得を廃止する。
確認画面には代表商品の出所を表示し、各巻の著者を確認済みとは記録しない。
各巻の商品・版・巻番号と入力変更、重複、CASの検証は維持する。
名前の未保存変更を生成側が外部の巻設定変更と誤判定していたため、GUIは生成前に画面の設定を
CASで保存する。真の競合は保存段階で止める。未設定のフォルダー名は既知の一意なシリーズから
自動取得・保存し、全巻対応の確認済み書誌も再利用する。既存設定は自動上書きしない。

## ebookjapanの終端証拠と付随UIを分離する（2026-12-13）

利用者指示により、おすすめURLのqueryやカード数・wrapper・並び順、bannerやheaderの
生成状態をENDの必須条件から外す。これらは全ページの取得完了を証明せず、実サイトの
おすすめ変更で取得済みの巻が失敗する原因になっていた。

Adapter内の `ebookjapan-terminal-v2` は、同じpin済みReader/slot、全slotの正常capture、
最終captureに結びついた通常advance、本文の消失、既知の終端root/shellと固有の証拠を
要求する。dead-endは正確なnative notice、book-lastは既知のdirect next/CTA領域で
確認する。next/CTAの内部操作は完了条件とせず、一切followしない。
おすすめ/review/bannerは既知のinner直下領域としてのみ扱う。欠落・追加・内容変更を
許容するが、未知root、Reader変化、本文残留、modal/popover、既知領域外の操作は
ENDに変換しない。native終端領域の生成待ちは既存の有限予算内に収める。

購入済み入場、source/画素の証明、順序・max_pages・same-content、Core/Batchと
manifest基準packagingの契約は維持する。seekによる最終画面Probeを全slot取得済みと
解釈せず、既存の失敗Runの自動完成化・resume/promotion経路は作らない。
