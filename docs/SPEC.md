# Screenshot Crawler 仕様書 v1.4

## quota候補の公開無料化による再計画（2026-12-09）

Adapterがresource操作前に対象話の既存アクセスを肯定確認した場合、通常Batch/grant-onlyは
明示的な復旧要求を受け取ってよい。元のPageとguardを終了した後、登録済みの同じWatchlist keyを
Full Discoveryし、同じSourceの公開無料化を確認できた場合だけ、同じ作品・key・resourceの
別quota候補を再計画する。timeout、UNKNOWN、identity不一致、消費不明、access拒否を
復旧要求へ推測変換しない。Core RunnerはDiscovery/Catalogに依存しない。

自動Full Discoveryは1 Batch run・siteにつき最大3回、同じ作品は最大1回。
失敗・中止も回数を消費する。完全なDiscovery後も対象話のfree化が確認できなければ、
そのrunでは同じsiteの追加自動Discoveryを止める。復旧で行うquota操作は元のスキップ枠に
対して最大1候補、resource切替や元話の再入場は行わない。詳細は
`docs/DISCOVERY_AND_BATCH.md` と `docs/ACCESS_CONTROL_AND_PACING.md`。

## Normal Batch retry (2026-11-22)

Normal Batch may retry an eligible acquisition timeout once, on a fresh Page,
against the same validated target with non-consuming direct access. If the retry
also ends in an eligible acquisition timeout, both Pages close and both failures
are saved, leave the Item pending and continue with later candidates. Explicit
access rejection and safety/rights uncertainty stop immediately. Grant-only and
BookWalker quota/resume retain their no-auto-retry rules. Yanmaga entry replay
remains prohibited by its Site Policy.
During non-consuming direct acquisition, `UnknownPageStateError` also leaves
the Item pending and permits later candidates after Page cleanup and failure
recording, provided a read-only check confirms the exact episode, visible body,
and absence of access gates. The failed episode receives no further attempt.
Candidate counts and --limit count the logical target once; CrawlRuns retain both
attempts. The complete contract is in docs/DISCOVERY_AND_BATCH.md, "Normal Batch
single retry". This does not change Adapter navigation algorithms or capture proof.

## Hanayume Catalog修復 Stage 01 / 02（2026-11-11）

作品管理GUIの「Catalog修復」はhanayume専用の読み取り専用解析・確認画面。
全Run/Artifact履歴、旧unavailable/現行availableのpending/completedを比較し、
API identity証拠とmetadataによる候補、人間の対応メモを区別する。
通常Discoveryのmissing-ID最大16件は維持し、修復API解析は独立した件数/GET数/
offset/総時間/間隔の上限と停止操作を持つ。API identityでも本文改訂はあり得る。
Stage 01は新規JSONへの確認結果保存だけでCatalog/Watchlist/ZIP/チケット状態を変更しない。
Stage 02は保存報告の現Work graphを検証し、人間が採用した対応・方針のdry-runと
backup付き明示applyを提供する。本文同一性の技術的証明と人間の既存取得利用判断は区別する。
pristineな1対1は旧completed Item/Sourceを既存identity maintenanceで保持する。
複雑な旧取得利用は新Itemをexternalとし、旧Artifact参照をnoteへ記録する。偽のcompletedや
新しいCrawlRun/Artifactは作らない。新側採用・再取得・保留・対応無しの履歴保管も指定できる。
旧Sourceは取得担当OFF・非現行履歴bindingへ移し、元identityと取得履歴を保持する。
例外として、新旧ともpendingで新側を採用するとき、旧ItemにCrawlRun/Artifact/利用履歴/権利・
手動title/note・別Source・個別Target設定がなければ旧Item/Source/Targetを削除し新側だけを残す。
pendingでも保護対象があれば理由を表示して履歴保管する。削除IDはdry-run/tokenへ含め、
適用前とtransaction内で再検証する。旧取得済みの履歴・ZIPはこの削除対象に含めない。
履歴bindingは既存scope configuration historyへ明示登録し、通常Full/Scope Syncで再有効化しない。
identity変更時に空く旧IDは、quota timestampを複製しない履歴aliasで予約する。
通常GUIは検証できる保管Sourceを「履歴保管（旧話）」、現行Itemを指す旧IDを
「移行済み旧ID（参照用）」として表示し、未管理/所属不明とは区別する。
実行対象外・親進捗に二重計上しない表示であり、Catalog/Batchの状態や取得規則は変更しない。
Catalog/Watchlist lock、事前条件token再検証、verified backup、単一DB transaction、
監査noteの操作IDによる再実行no-opを必須とする。Watchlist/ZIP/チケット状態は書き込まない。
Stage 03採番/ZIP削除は未実装。運用Catalogへのapplyはプレビュー確認後の別の明示操作とする。
追加のStage 03Aは履歴専用ZIPの別フォルダ分離を独立したpreview/applyとして提供する。
既定の `output/Books-history/hanayume/<work_key>/artifact-<id>/<元名>` へZIPを移動し、全参照Artifactの
locatorを更新する。現行Sourceと同じItemのZIP、現行external coverage参照、他Item/Work共有pathは維持する。
Stage 02未適用でも投影previewを表示できるがapplyは禁止。移行後の実Catalogから再検証して適用する。
backup・復旧journal・hash/path境界/全参照検証を必須とし、移動先を上書きしない。
通常失敗時はDB/ファイルを復元し、不明/復元失敗時はRECOVERY_REQUIREDで停止する。
ZIP内容/名前・Item/Source/Run/quota履歴・Watchlistは維持する。採番・削除とは別機能とする。
詳細契約は `runbooks/hanayume-catalog-repair/README.md` を参照。

## Phase 4A status

The Manga ONE Discovery adapter and minimal `discover` command are implemented.
A target may use any Manga ONE chapter URL; the adapter enumerates newest-first
`#chapterList` cards and identifies sources by chapter id. This does not
change the viewer crawl path, Catalog schema, Batch/Site Policy, quota
consumption, or the existing one-URL-to-one-crawl responsibility.

## Phase 5A status

The read-only Batch Planner, Site Policy registry, and Manga ONE local quota
policy are implemented. `batch plan` selects pending Catalog sources and
produces site-neutral candidates with `direct` or `quota` intent. It does not
run the Crawler, record quota consumption, package output, or update Catalog
local state. Actual crawl integration remains Phase 5B.

## Phase 5B status

`batch run` now executes Manga ONE Batch candidates sequentially through the
existing CrawlerRunner and manifest-based packaging. A quota candidate records
its local quota start and Policy-provided grant expiry immediately before the
crawl. If an Adapter explicitly proves that access entry was never attempted
(`AccessEntryNotAttemptedError`), Batch restores only the pre-run grant expiry
while retaining the local quota reservation. Later grant evidence is preserved.
Unknown failures and failures after an entry attempt retain both fields.
Only successful crawl and packaging update the item to `completed`.
The plan command remains read-only; BookWalker Batch execution remains
unsupported.

## 1. 目的

特定のWebビューアにアクセスし、現在コンテンツを1ページずつ進めながら本文だけを画像artifactとして保存する。

サイトごとに本文描画、ページ送り、広告、最終ページ後の挙動、次コンテンツ遷移が異なるため、完全自動判定は目的にしない。共通エンジンとSite Adapterを分離する。

## 2. 技術

- Python 3.12+
- Playwright Python
- Chrome / Chromium
- Chrome DevTools Protocol (CDP)
- asyncio
- PNG/JPEG/WebP出力
- Windowsを主対象

## Watchlist Work editing extension (2026-10-27)

The GUI supports new registrations, post-registration scopes and explicit
cross-site replacements before Full Discovery. Save writes only Watchlist;
the user can approve Full once afterward. The operator selects both native
intervals; Items/Source ownership/history are never merged or transferred.
Optional per-target archive_segments orders site-native intervals within a Work,
mutually exclusive with legacy archive_order. Segment layouts require exactly
one placement per enabled Source and fail closed on unresolved anchors. Existing
ZIPs remain untouched. See DISCOVERY_AND_BATCH.md for schema and save semantics.

## GUI execution startup (2026-10-29)

Discover / Batch Run / Grant-only enqueue explicitly selected keys without a
detailed candidate-confirmation screen. Configuration revisions and execution
options remain bound to the queued request; the worker checks them under the
Catalog job lock. Candidate planning uses the latest Catalog through the common
CLI implementation, without GUI-only Inventory reloads or whole-Catalog hashes.
Scope, quota, numbering, output safety and cancellation checks remain in force.
The GUI execution limit applies independently to each selected site, using the
same value for each site's normal crawl slots or grant-only attempts. Grant-only
shows a common Resource by default; expandable per-site overrides take precedence.
Resource settings do not affect normal Batch Run.
Watchlist-save Full Discovery retains one compact target/warning Yes/No prompt.
Ordinary Full Discovery runs per selected Work; selecting a top-level site or
multiple Works requires one Yes/No confirmation before queue admission (default No).
It shows sites, Work/key counts and inclusion of Incremental OFF keys.
Legacy persisted plan-bound jobs retain their previous verification.
The main window and job history offer `安全停止` for the active job. The worker
receives a cooperative stop request and exits at an existing cancellation
checkpoint. Reservations continue through the serial supervisor once it verifies
completion. Shared Chrome remains open. If the worker has already completed
successfully, the verified result stays successful. Unverified worker survival
blocks new execution.

## GUI schedule execution (2026-12-03)

The running Windows GUI can save time-and-weekday presets for Batch Run,
Grant-only and both Discovery modes. Scheduled times use fixed JST. A saved
preset is bound to one management DB execution environment and the approved
site selection, action, resources and per-site limit. Both scheduled and
operator-triggered preset runs use the same serial supervisor as manual jobs.
At admission a preset resolves exact managed keys from the latest Watchlist.
Full presets require persisted `allow_full_discovery=true`, approved while saving
the site scope including Incremental OFF and future registered Works. Older presets
remain readable but cannot dispatch Full until edited and approved.
The worker retains its input fingerprint, Catalog job lock and existing
readiness, Scope, ownership, resource and cancellation checks.

Schedule switches and edits cancel unstarted automatic reservations only.
Started work continues and operator-triggered presets remain usable while
automatic scheduling is OFF. The GUI starts checking future slots on startup.
A same-session interruption in polling can catch up today's JST slots. Old
reservations require review. When the worker has finished under supervision,
job results such as failed, partial and cancelled, and an unknown consumption
outcome recorded for a candidate, stay in job history. Later reservations still
use the usual planning and resource checks. The failed job itself is never
automatically retried. Worker interruption or unverified exit, and preparation,
start, supervision or storage errors still pause automatic
dispatch. Explicitly starting one job leaves a stored pause in place. Failure
and skip evidence come from the management DB and Worker events.

## Watchlist Discovery switches (2026-10-31)

The main Inventory screen exposes an immediately saved ON/OFF switch per
Watchlist key in an `Incremental対象` column. Existing execution checkboxes remain
independent. Parent rows show read-only enabled/total counts, including hidden
descendants; unmanaged Catalog rows cannot be edited. `enabled` controls
Incremental Discovery only, never Full, Batch acquisition or Source assignment.
Full includes OFF keys while retaining registered scopes, exclusions and archived-Work gates. Switching does
not start Discovery or display a Full confirmation. Saves reuse Watchlist
revision CAS/atomic replace and never write Catalog or archives. Active or
unverified workers, stale/loading Inventory, dirty or busy editors and pending
saves block switching. Saving also blocks GUI job starts. Queued configuration
fingerprints remain unchanged and configuration drift stops them as before.

## Work archiving (2026-11-06)

Watchlist's optional top-level `archived_work_keys` is a duplicate-free list of
non-empty, trimmed Work keys (omitted means empty). Archiving applies to every
site/key and retained Catalog-only row with the same `work_key`. Normal
Discovery, Batch (including Grant-only and resume), archive inspection,
renumber and re-crawl preparation exclude archived Works. Archiving preserves
the Catalog history, Item status, Watchlist `enabled`, Source acquisition flags,
numbering and files. Restoring resumes normal eligibility and preserves history.

The main GUI starts in Normal view; a separate Normal / Archived / All selector
combines with existing search/status filters. A Work-row context menu archives
or restores the whole Work without confirmation. Saves use Watchlist lock/CAS
and atomic replace; only committed saves change displayed state. Newly archived
Works lose execution selection in every view; changing visibility removes
selection outside that view. Parent execution checks include text/status-hidden
descendants only within the selected visibility view. Archived and All views
show Work history while execution selection stays disabled for archived Works.
Queued jobs revalidate archive state before accessing the site. Work deletion
and explicit read-only archive audit remain available.
No Catalog schema migration is required.

## 作品の終了処理と完成品の生成

取得状況は全入力と「要確認のみ」を切り替えて表示できる。要確認は、取得担当のうち有効な
未収録了承がなく、未取得・入力不正・入力種別や巻番号未確定の行とする。初期表示は全入力。
表示の絞り込みは取得範囲や巻設定を変えず、一覧全体の警告・観測証拠を保持する。
品質確認は初期状態で `PREFERRED_ONLY` 以外を表示し、全件と個別判定にも切り替えられる。
形式ポリシーは各実装の出力方針に対応して明示登録し、未登録サイトは `UNKNOWN` とする。
ピッコマ・チャンピオンクロス・マンガParkはWebPを優先形式、PNGを既知の代替形式とする。
形式の分類だけでは画質・source-native provenanceを断定せず、破損・欠損・Catalog不一致の検査を維持する。

作品行から正確な `work_key` を選び、取得担当の話ZIPを実巻番号ごとの
連続区間に統合する。巻ZIPはファイル全体をコピーする。巻統合・完成品生成は
Catalog、Watchlist、入力ライブラリを読み取り専用で使用する。取得順は archive_order /
archive_segments または単一keyの表示位置と現役ZIPの採番から確認する。

品質確認で現役ZIPのサイズ・SHA-256とCatalogに差がある場合、取得担当と所有を
一意に確認でき、ZIPの安全な構造・CRC・通しページ順・成功Runのページ数を
検証できたものを明示的に採用できる。利用者は現物と変更前後の記録を確認し、
選択したZIPの採用を承認する。適用時は対象と実測値を再検証し、取得履歴を保持して
CatalogのArtifactの指紋・検証日時を更新する。元の記録と採用判断を保存する。
未承認の不一致は従来どおり完成品の入力を止める。

品質確認では、PNG入りの現役ZIPを「ロスレスWebP化して採用」できる。
既存の現状採用とは別の明示操作とし、PNGだけを変換して寸法・全画素RGBAの一致と
lossless VP8Lを検証する。画像単体とZIP全体の容量が減る場合だけ置き換え、
非対応のPNGや削減できないPNGは理由を表示して元のまま採用する。
対象枚数、変換前後の容量、元ZIPの退避先を確認してから適用する。
元ZIPは同一ボリュームの専用退避先へ保持し、CatalogのArtifact指紋と明示採用を更新する。
Itemの取得状態、成功Run、Watchlist、ページ順とPNG以外の画像バイト列は保持する。
取得時PNGの履歴と変換証拠を保存し、形式変換による画質・解像度の改善とは扱わない。
取得時のサイト別形式ポリシーは変更しない。既存完成品への反映には入力再読込と再生成が必要。
途中停止時はjournalとCatalogのcommit状態で全選択の巻き戻し／採用完了を判断し、
復旧が完了するまで通常のCatalog書き込みを止める。この変換は品質確認の保守操作であり、
巻統合・完成品生成側の読み取り専用入力契約は保持する。

GUIで開始話、最終収録話、分類未確定の入力、意図的な除外を確認する。
巻の参照は公開一覧で確認できる実巻番号と区間標識に基づく。対応する取得元の
公開巻情報を優先し、該当を確認できない場合はピッコマ、ゼブラックの順で作品名を
検索する。取得元としてピッコマ、ゼブラック、ヤングアニマルWeb、COMIC FUZ、
花とゆめ＋に対応する。別サイトとの照合は確実な巻開始だけを採用し、不明な
開始話は手動で確定する。作品名の比較と検索語の再試行ではNFKC・空白正規化に加えて
`〖〗` と `【】` の表記差を許容する。括弧・作品名・版の注記は削除せず、保存済みの作品名も
変更しない。著者比較ではNFKC・空白正規化に加えて「/」と空白の区切り差を
許容するが、名前の削除・連結・並べ替えは行わず、実際の著者差は拒否する。
話番号はNFKC、先頭ゼロ、明示された見出し括弧、一般的な「第N話」「N話」「第N回」、
`#`・`♭`や英語の話番号見出しに対応する。作品固有の数え方は単語を個別登録せず、
同じ作品の同じ見出し書式で番号が単調に並び、少なくとも3つの異なる連続番号を確認した場合に
その書式の番号として読む。「拷問N」「第N曲」「N冊目」などはこの作品内の書式確認で扱う。
この確認だけで巻境界を確定せず、番号の一意性、分割の連続性、近隣話と副題の整合を維持する。
書式の確認は照合呼出ごとに行い、別作品への推定の持ち越しや取得順序の番号への転用を行わない。
巻・版・期間・日付、番外編、最終話の分割番号、小数、複数話をまとめたラベルは通常話番号へ
寄せない。明示的な「第N話」「N話」「第N回」「N回」のNは漢数字と大字も比較用の数字へ
変換する。一〜九・〇/零の桁表記（6桁まで）と十/百/千の降順表記、壱/弐/参等の大字に
対応し、元ラベルは保持する。分割番号は話番号と分離して保持し、分割の欠落・重複を引き続き
拒否する。単位順の不正、万以上の単位、廿/卅、単位表記中の零、算用数字との混在、ローマ数字、
根拠の不足する書式や曖昧な末尾数字は手動確認を維持する。
ピッコマで全話一覧の先頭から末尾まで開始・終了標識の
そろった連続区間があり、番号付き巻一覧が1から連続している場合、話区間の数が
巻数より少なくても確認できた先頭の巻だけを自動照合できる。残りの巻は話区間未確認と
表示し、未配信とは断定せず、巻開始や収録話を推測しない。途中の欠落・未閉鎖区間・
標識のない末尾・表紙の矛盾・番号なし別冊がある場合は、この部分照合を行わない。
部分照合の別サイト最終収録話は、参照末尾の話番号・分割・近隣話と副題の整合を
確認できた場合だけ初期選択し、不明なら手動指定とする。公開全巻数を使うフォルダー名の
生成巻数一致条件は緩和しない。部分照合以外で別サイトの開始話照合で開始位置を提案できた場合、
最終収録話が未指定なら、明示除外を除いた入力一覧の末尾が取得済み話ZIPであるときに
その話を初期選択する。手動指定は保持し、未取得・種別不明・巻ZIPの末尾を飛ばして選ばない。
参照一覧に巻番号のない別冊区間がある場合は、この末尾の初期選択を行わない。
同じ取得元の商品IDに基づく最終話の自動照合は従来どおり参照区間に基づく。
最終収録話はプレビューで確認し、必要に応じて手動変更する。
区間内の番外編は手前の巻へ入れる。

公開巻参照が名称と開始・終了を確認済みの別冊区間を持つ場合、同じサイト・作品の
全話IDが一意に対応し、取得済み話ZIPが取得順で連続してそろえば、別冊も独立した1冊へ統合する。
本編の最終巻へ混ぜず、公開巻番号のない別冊へ本編の続巻番号を付けない。
別冊の名称と全Sourceを巻設定へ保存し、GUIプレビューと完成ZIP名・生成記録で別冊を示す。
欠落・重複・順序不一致・未取得・一部だけの除外・本編の巻開始との重複は生成を止める。
別サイトの同じ話番号や、単に番号のない未確認区間から別冊を推定しない。
別冊全体は従来どおり明示除外できる。BOOK☆WALKERの通常巻数付きフォルダー名の検証と
巻頭補完は番号付き本編巻を対象とし、別冊は通常巻数に加算せず、巻頭素材を自動対応付けしない。

既定の出力先は `output/Books-finalized/<genre>/<title>/`。検証済みの全巻を
作品フォルダとして公開し、独立した管理JSONに出力証跡と復旧状態を保存する。
作品フォルダー名はBOOK☆WALKERの公開作品名・著者・通常巻の全巻数を取得し、
`作品名_作者名_全04巻(完結)`の形式で保存できる。「完結」は利用者のチェックで付加／省略し、
公開巻数から完結を自動推定しない。通常巻の番号が一意かつ1から連続した公開一覧を自動採用する。
上下巻など番号が不明・欠番・重複の場合は、同じ最新の公開一覧に対して保存済みの手動商品対応が
通常商品全件を重複なく1から連続する実巻へ対応付けている場合だけ、その全巻数を使える。
未選択の商品に明示的な`【期間限定無料】`があり、その表記だけを除いたタイトルが
確定済み通常版1商品と空白正規化後に完全一致する場合、その無料版は巻数の重複として除外できる。
通常版自体の対応・最新一覧のURL/digest・全実巻の確認は必須とし、未対応の通常商品や7.5巻等を
無視しない。商品数や最大の巻番号だけで全巻数を決めず、商品・Catalogの同一性は変更しない。
開始話binding・シリーズURL・一覧digestを確認し、著者読取後も対応を再検証する。
生成巻が全巻と一致することを確認する。名前の設定と書誌出所は巻設定に保存し、ZIP名は従来どおり。
GUIは名前が未設定の場合、有効な保存済み商品対応またはWatchlistのシリーズを一意に特定できれば
自動取得・保存する。全巻対応の確認で取得済みの一覧・先頭巻の書誌は再利用する。
既存の名前設定は維持し、取得元不明・複数候補・取得失敗では設定を上書きせず案内する。
ボタンは取得元の指定・再取得に使う。書誌のないWorkは従来名を利用できる。
GUIの生成前には画面の巻設定をCAS付きで保存し、名前だけの未保存変更を外部変更と誤判定しない。
完成品をバックアップ先へ移動した後も、前回の生成記録を履歴に保持した上で明示確認後に再生成できる。
移動先の探索・変更は行わない。記録先に旧完成品がある場合は所有・ファイル一覧・SHAを確認し、
新しい生成の公開時に退避する。フォルダー名変更でも旧フォルダーを保護し、中断時は旧名称へ復旧する。
新しい出力先に所有不明のフォルダーがある場合や、旧完成品の内容が記録と異なる場合は停止する。

巻統合・完成品生成では、話ZIPを統合する巻に任意で巻頭ページを追加できる。
実巻番号と版を明示確認し、ローカル単ページ画像を
準備する。BOOK☆WALKERの公開シリーズ・商品書誌は紐付けに使用する。
終了処理の「BOOK☆WALKERから巻頭素材を準備…」では、確認済みの商品に限り、
既存BookWalkerの画像取得と先頭への巻き戻しを再利用して、通常試し読みの先頭を
既定13枚、最大20枚まで独立して準備できる。全巻準備画面の初期値は、前回の要求が13枚未満でも
13枚とし、13枚以上の要求は保持する。画面内での明示編集は1〜20枚で保持する。
購入済み・まる読み・読み放題へは切り替えない。
巻頭素材に限り、選択商品の`trial_reading`・同一UUID・正規`?sample=1`入口から、
公式サーバーが2段の302で別CIDの試し読みビューアーへ転送する既知経路に対応する。
中間URLの`backUrl`が選択商品へ正確に戻り、遷移全体のGET・host・path・CID・応答が一致する場合だけ
実ビューアーCIDへ取得を結び付ける。選択商品は保持し、転送経路と実CIDを素材の出所に保存する。
証拠のないCID変更、JavaScriptだけの別商品移動や未知の転送は停止する。通常crawlのCID照合は維持する。
巻頭素材は既存のJPEG取得・可逆再構成JPEGを最優先にし、成立しない場合は検証済みnative画素の
ロスレスWebPを使用する。native取得不能時に描画Canvas・画面スクリーンショットへ切り替えない。
codec検証に失敗した場合は元のnative PNGを保持できる。旧素材の形式変換は自動では行わない。
指定枚数への到達と実際の提供終了を区別し、失敗・キャンセル・紐付け変更時は
旧素材を保持する。通常crawlのmax_pages、END判定、Catalogの取得状態は変更しない。
GUIは全話統合巻の対応表を提供し、公開商品の明示巻番号が一意に一致する候補を推定する。
全巻準備画面でシリーズURLを空欄にして公開巻取得を実行すると、有効な保存済み巻対応の
シリーズ、登録済みシリーズの順に一意なURLを使用し、どちらもなければWorkの作品名で
BOOK☆WALKERの公開検索を行う。「作品名から探す」では保存済みURLによらず再検索できる。
検索は先頭ページ・最大24候補に限定する。完全な検索結果内で作品名（カードで確認した
レーベル接尾辞のみ除外）・著者・種類が一意に一致したときだけシリーズを自動選択する。
著者・種類不明、競合する候補、版違い、結果の一部しか読めない場合は候補の明示選択へ戻す。
候補商品のcanonicalとパンくずの正規シリーズURL、最新シリーズ一覧への商品所属を検証する。
0件は公開サイトのHTTP 404と0件表示を確認し、通信失敗や未知のDOMとは区別する。
見つからない場合や読取失敗時もURLを手動入力できる。検索・選択だけでは巻対応の確定、
素材取得、Catalog/Watchlistへの登録は行わない。既存の保存済み巻対応は自動で書き換えない。
曖昧な版・欠番・番号不明は未確定に残し、公開一覧の掲載位置から対応を推定しない。
利用者は同じ公開シリーズの全商品から、別巻番号・版を含めて商品を選び直せる。
単巻GUIと全巻表の両方で上下巻など数値番号のない商品も選択できる。全巻表で商品を変更した行は
保存対象へチェックを入れる。掲載位置や上下巻の文字列を数値へ自動変換しない。
作品・著者の確認と明示承認後に対応を保存する。この対応付けの作品名・著者は
BOOK☆WALKERの公開書誌を優先し、Work側の未登録・不一致は保存を妨げる条件にしない。
GUIは保存確認で双方の値と差分警告を表示する。公開著者が未取得の場合も警告とし、
取得できた公開書誌と利用者の確認を記録する。Catalog/WatchlistのWork metadataは
この操作では変更しない。著者は確認前の一回の取得で先頭巻を代表として確認し、保存時に再取得しない。
代表著者には確認元の商品URLと代表確認であることを記録し、全巻の著者を確認済みとは扱わない。
商品・版・実巻の対応は各巻で確認し、保存時の入力・対応のCAS検証を維持する。重複商品は拒否し、複数巻の商品入れ替えは
一つのCASで確定する。候補だけでは素材を取得しない。確定した選択巻を巻別の指定枚数で
直列に一括準備できる。準備済みは再利用し、巻固有エラーは結果を残して次へ進む。
アクセス拒否・入力や未処理巻の対応変更・キャンセル・広域異常では後続を未実行として止める。
巻間は既存のsite runtime pacingを使い、完了済みの素材は保持する。
本編先頭3枚それぞれについて素材全体の最良pHash候補を独立に求め、距離72以下、
各候補と次点の差12以上、対応位置が1枚ずつ連続する場合だけ追加枚数を提案する。
全体・余白除去・中央のうち最小の距離を使用する。3枚不足・白紙・候補競合・非連続・
上限超過は照合NGとし、途中だけの一致から追加枚数を推定しない。
GUIは3枚連続一致を青、照合NGの参考位置を橙の点線、追加範囲を緑と文字で区別する。
利用者は保存ZIPの1枚目と同じ素材を指定し、その直前までを追加範囲とする。
拡大比較画面は素材と保存ZIPの順序、各画像の対応、追加境界と完成品の順序を表示する。
比較対象の切替は追加範囲を変えない。保存ZIPの途中ページを表示中は先頭位置の指定を無効にする。
手動で追加する最後の素材を選ぶ操作と0枚指定も提供し、最終承認は引き続き明示操作とする。
GUIは補完画面を開いたときに全巻を自動照合する。候補を確認し、ずれた巻だけ手動修正した後、
「全巻を一括確定」で全話統合巻を一度に承認・保存できる。手動指定（0枚を含む）、有効な保存済み枚数、
自動候補の順に使用し、フィルタで非表示の巻も対象とする。候補なしの巻は手動指定を求め、黙って除外しない。
照合NGの巻も手動確認した枚数で承認できる。比較画像は原寸データから拡大・縮小・全体表示・
ドラッグ移動、同期スクロールと簡易重ね合わせで確認できる。
0は追加なし、未確定と失効は補完ONの生成を停止する。補完ONでは確定した画像の
バイト列を先頭へ追加し、続けて従来の本編全ページを収録する。既存巻ZIPはそのままコピーする。
生成記録には追加素材と承認の証拠を含め、素材の後日の削除後も完成品を検証できる。

「終了確定」は、現在の取得範囲、未収録了承、品質判断、収録順、完成品と実測SHAを
再検証して、別の終了記録を保存しWorkをアーカイブする。生成と終了確定は個別に実行できる。
手動アーカイブは終了確定の記録を作らない。「通常に戻す」で有効な終了確定を解除し、記録は履歴に残す。
終了確定後の元ZIPは既定で保持する。明示的な整理では、完成品と収録対応を再検証した
元ZIP・所有を証明できたstatusを退避できる。復元や退避済みファイルの永久削除は別操作。
GUIの「元ZIPを退避」から完成品と対象を検証し、移動先付きの一度の確認後に既定の履歴フォルダへ退避する。
フォルダ指定は完成品を元の保存場所から移動した場合だけ必要とする。
整理中も完成品、取得済みItemと取得履歴を保持する。

## 3. Browser Session Model

Real-site automationの標準は、**1つの専用Crawler ChromeへCDP接続し、そのChromeをPlaywrightで操作する方式**とする。

目標構成:

```text
Crawler Chrome
└─ shared profile: .chrome-crawler/
      ├─ BookWalker session
      ├─ Manga ONE session
      └─ other site sessions
          ↑
          │ CDP
          ↓
Playwright Browser / Context / Page
          ↓
Core Runner
          ↓
Site Adapter
```

CDPは接続transportであり、通常のnavigation / DOM / click / wait / captureはPlaywright APIを使う。

Raw CDP ProtocolはPlaywrightで実現困難なChrome固有機能に限る。

### 3.1 Chrome profile

標準profileは:

```text
.chrome-crawler/
```

とする。

BookWalkerやManga ONEのlogin sessionは、Chrome自身がCookie / localStorage / IndexedDB等としてsiteごとに保持する。

Crawlerはsite別storage-state JSONを標準の認証authorityにしない。

### 3.2 CDP endpoint

目標の解決順:

1. `--cdp-endpoint`
2. `<SITE>_CDP_ENDPOINT`
3. `CRAWLER_CDP_ENDPOINT`
4. `http://127.0.0.1:9222`

通常はglobal endpointを使う。

site-specific endpoint/profileは例外として許可する。用途例:

- 複数account
- extension / browser setting差
- session分離
- 共通profileでは正常動作しないsite

### 3.3 Browser lifecycle

Crawlerは既存Chromeへ接続し、Crawler用Pageを作成する。

正常終了時はCrawlerが使用したPageを閉じるが、remote Chrome processは閉じない。

## 4. 入力

Crawler Core / `CrawlerRunner` 自体はURLを収集しない。1 runの中心入力は引き続き `site + URL` とする。

```bash
python -m screenshot_crawler.cli crawl --site <site> --url "https://..."
```

人手でURLを渡す経路は維持する。

Discovery subsystemは、利用者が明示登録したWatchlist targetだけを探索し、CatalogへWork/Item/Sourceとsource target locatorを保存する。そのlocatorをBatch Runnerが読み、実行条件を解決したうえで既存Crawlerへ渡す。CrawlerRunnerへCatalog依存を追加しない。

Discovery / Catalog / Batchの詳細仕様は `docs/DISCOVERY_AND_BATCH.md` をauthorityとする。

### 4.1 Crawl Request

現行Crawler入力は既存`RunConfig`を拡張し、次のsite-neutral情報を保持できる。

```text
site
url
access_strategy      # auto / direct / quota
output metadata      # optional
  title
  author
  order
  genre
```

`access_strategy` のdefaultは `auto` とする。手動crawlでは既存のURL-only運用を維持し、metadataも未指定でよい。

`item_id` / `source_id` 等のCatalog identityはBatch Runnerが保持し、CrawlerRunnerへ持ち込まない。

明示的なgrant-onlyと通常Batchのdeferred grantフェーズでは、Batchが同一Pageで取得した検証済みaccess snapshotを
entryへ引き継いでよい。prepared entryは`entry_only`と有効なresolver AccessGuardを必須とし、
Site Adapterの`adopt_prepared_access_entry()`が同一Page・document・targetの一致と
一度限りの利用を検証した場合だけ、Runnerの初期gotoを省略する。
拒否・状態不明時は再読み込みや別resourceへfallbackせず停止する。
snapshotから消費確認までAccessGuardは連続して有効とし、所有するBatch側が終了時にcloseする。
CoreへCatalog、site名分岐、ticket復活時間のruleを持ち込まない。

新規サイト調査:

```bash
python -m screenshot_crawler.cli probe --url "https://..."
```

Probeは通常launchとCDP接続の両方を利用できてよい。

## 5. Authentication

Real-site loginは共通Crawler ChromeへCDP接続し、login用に新規作成したPageをPlaywrightでsite固有login handlerが操作する。

既存Chromeタブは別siteの可能性があるため、loginの標準経路では再利用しない。login完了後はlogin用Pageだけを閉じ、Chrome processとprofileは残す。

認証情報は `.env` 等から入力してよい。

login後のsession保存先はChrome profileであり、Crawler独自のsite別storage stateを標準経路としない。

login handlerは:

- email/password等のform入力
- submit
- login結果確認

を行ってよい。

CAPTCHA / MFA / validation errorを自動突破しない。

## 6. PageState

- `CONTENT`: 保存対象本文
- `AD`: 保存対象外の中間画面
- `END`: 現在コンテンツの終了
- `NEXT_CONTENT`: 次話・次章・別コンテンツ
- `LOADING`: 描画途中
- `UNKNOWN`: 安全に判定できない

`UNKNOWN` は無理に突破せずdiagnosticsを残して停止する。

## 7. Coreの責務

- Browser Session / CDP接続補助
- BrowserContext / Page lifecycle
- URLアクセス
- Site Adapter呼び出し
- site-neutralなrun inputの保持
- 状態ループ
- 保存連番
- capture / PNG保存
- SHA-256 fingerprint
- 重複防止
- bounded retry / timeout
- manifest / progress
- diagnostics
- `max_pages` / same-content guard
- 正常終了後のpackaging

Coreはサイト固有DOM、next操作、広告、終了、次コンテンツ、quota ruleを推測しない。

CoreはWatchlist、Catalog、Discovery、Batchの状態を管理しない。

## 8. Site Adapterの責務

- `prepare_page`
- optional `prepare_entry_only_page` (default delegates to `prepare_page`)
- `initialize`
- `detect_state`
- optional `capture_page`
- `get_capture_target` / `get_capture_targets`
- `cleanup_capture_targets`
- `get_content_identity`
- `get_content_context`
- `go_next`
- `wait_for_change`
- 必要に応じたoutput metadata
- site-neutralな `access_strategy` を必要なsite固有entry logicへ反映する

詳細なAPI形状は実装時に最小変更で決めるが、Site Adapterが今回の `access_strategy` を参照できることを要件とする。

Site Adapterは以下を担当しない。

- Chrome launch
- profile選択
- CDP endpoint解決
- `connect_over_cdp()`
- BrowserContext lifecycle
- Discovery listing traversal
- Catalog read/write
- quota残数、reset時刻、daily limit等のBatch Policy判定

AdapterはPlaywright `Page` / `Locator` を操作する。

## 9. Access strategy

Crawlerへ渡す `access_strategy` は、Catalogの `access_mode` と分離する。

```text
auto
  手動crawlのdefault。Adapterが従来どおりsite状態を観測して適切な入口を選ぶ。

direct
  新規quotaを消費しない前提でreaderへ入る。
  free / owned / quota消費後のgrant期間中等。

quota
  今回はquotaを利用してaccessを開始する意図を示す。
```

Batch Runner / Site Policyが `access_mode`、quota残数、`access_granted_until` 等から今回の `access_strategy` を解決する。

Crawlerにはdaily limitやreset ruleそのものを渡さない。

Coreは `access_strategy` をsite固有ruleとして解釈しない。quota button選択等はSite Adapterに置く。

Manga ONEのquota入口はCSRで非同期にmountされるため、Adapterは入口DOMを最大2秒、100ms間隔でbounded waitする。`role=button` の候補がちょうど1件でvisibleになった場合だけ1回クリックし、0件・複数件・timeoutでは安全に停止する。

## 10. Playwright / Raw CDP policy

通常操作はPlaywrightを標準とする。

```text
navigation
DOM query
Locator
click / keyboard / mouse
wait
frame / popup handling
evaluate
screenshot / canvas capture
```

Raw CDP Protocolを使う場合は:

- Playwrightで代替できない理由を明記
- Browser Session/Core側の小さいhelperへ隔離
- site Adapterへ低レベルCDP操作を広げない

ことを原則とする。

## 11. Capture

Detailed capture-selection rules are defined in `docs/CAPTURE_STRATEGY.md` and that document is the authority for capture priority and renderer-safety policy.

The default priority is:

```text
original bytes
    -> source-native pixels
        -> rendered content canvas
            -> Locator / viewport screenshot
```

A higher level is used only when it can be attributed safely to the visible page and does not destabilize the viewer. File-format uniformity is not a reason to re-encode a correct original artifact. Expensive encoding or hashing must not be placed in the renderer's draw-time critical path; mutable sources may require a bounded draw-time pixel snapshot, but encoding should be deferred until after the selected draw call is known.

Capture output is artifact metadata driven. The default Locator/canvas path
continues to produce PNG, while an Adapter direct-capture hook may return
source-native or adapter-generated bytes with `mime_type` and `file_extension`
(currently `.jpg`, `.webp`, and `.png` are supported by packaging). Runner filenames, dimensions, and
manifest entries follow the returned artifact; Core does not branch on site
name.

通常はLocator単位でcaptureする。Adapterは必要な場合だけ`capture_page(page)`を実装し、
直接取得済みの`tuple[CaptureResult, ...]`を返してLocator captureを省略できる。
`None`は直接capture不能を表し、Coreは既存の`get_capture_targets()` → `capture_locator()`へ
fallbackする。空tupleは有効なcapture結果ではなく異常として扱う。
直接captureが作成したtemporary resourceのcleanupは、そのAdapterのhook自身が責任を持つ。

直接capture hookの既定予算は `RunConfig.page_change_timeout_ms` とし、
Adapterは `get_capture_timeout_ms(default_ms)` でこのhook専用の有限予算を指定できる。
Coreはその予算に既存の `adapter_timeout_grace_ms` を加える。

直接capture hookの`CaptureUnavailableError`またはCoreのbounded timeoutはfallback扱いとし、
fallback後の通常capture失敗は通常どおりrun errorにする。BookWalkerはsource-native PNG/JPEGを
優先し、source rectangle、geometry、transform、composite、filterを安全に検証できない場合は
従来のCanvas cropへ戻る。Manga ONEなどhookをoverrideしないAdapterの挙動は変わらない。

Canvasではraw PNG bufferを利用できる。見開きなど1画面に複数ページがある場合、Adapterは複数capture
resultまたはcapture targetを読書順で返してよい。

保存連番とサイト上のページ番号は別物とする。

## 12. ContentIdentity / fingerprint

`ContentIdentity` stores the page ID, page number, and source ID available from the Adapter, and supports page-change detection and recording.

The runner deduplicates each captured part using the complete key:

```text
(ContentIdentity(page_id, page_number, source_id, identity.fingerprint),
 part_count, part_index, capture_bytes_SHA-256)
```

Capture fingerprints are artifact evidence, not global logical-page identity.
Different logical identities with equal bytes and different parts of the same
spread are saved separately. When every identity field is unavailable, the
existing all-`None` identity fallback remains. A repeated full key remains
subject to the existing `max_same_content` guard. This behavior is implemented
in commit `17e9115908582ad7627beef3742ea5c97e705a5b`; adapters still need to
prove frame identity so stale bytes are not admitted as a different page.

The fingerprint alone is not an end condition.

## 13. ContentContext

開始作品・話・章を識別する。

- content_id
- work_id
- episode_id
- chapter_id
- title

開始時と現在の同一strong fieldが明確に異なる場合、`NEXT_CONTENT` として正常終了できる。後からoptional fieldが追加されたことだけではcontext changeにしない。

## 14. 広告

`AD` は保存しない。広告表示自体は終了条件ではない。

```text
CONTENT → AD → CONTENT
CONTENT → AD → END
CONTENT → AD → NEXT_CONTENT
```

## 15. 終了条件

`END` / `NEXT_CONTENT` の判定ロジックはSite Adapterに置く。サイト固有の実観測挙動を優先する。

例:

- BookWalker: end DOM、next-content DOM、最終page counter後の既知遷移
- Manga ONE: chapter URL changeは `NEXT_CONTENT`。最終advance後は、viewport内に表示されたManga ONE固有の終端UI marker、またはviewer page imageの一定時間消失を `END` の実用的ヒューリスティックとして利用する。終端markerの連続表示を確認している間は、一時的に残る本文imageのidentity変化を通常のページ変更として処理しない。DOM上に存在するだけでviewport外のmarkerは終端扱いしない。

一般的な「明示END DOMが必須」という要件は置かない。

異常停止:

- `UNKNOWN`
- `max_pages`を超えてさらにCONTENTが続く
- same-content guard到達
- timeout
- Adapter前提崩壊

`保存済みページ数 == max_pages` の状態でも、次stateが `END` / `NEXT_CONTENT` なら正常終了を優先する。

## 16. Run output

新規runのoutput directoryは、存在しないか空でなければならない。非空directoryは拒否し、自動削除・暗黙上書きをしない。

```text
<output_dir>/
├─ page-0001.png
├─ page-0002.png
├─ manifest.json
├─ progress.json
└─ diagnostics/  # 異常時に作られる場合あり
```

## 17. Manifest / progress

manifestは保存ページのauthorityである。

最低限:

```json
{
  "source_url": "...",
  "site": "example",
  "content_context": {},
  "pages": [
    {
      "sequence": 1,
      "page_number": 1,
      "file": "page-0001.png",
      "width": 1400,
      "height": 2000,
      "fingerprint": "...",
      "identity": {},
      "metadata": {}
    }
  ]
}
```

`progress.json` は実行中のlast sequence / identity / fingerprint / contextを記録するが、現時点では自動resume機能ではない。

Grant-onlyの`entry_only`では権利確認と消費記録だけを行い、CONTENTページはcapture/saveしない。成功時も失敗時もpage Manifest / Progress stateを作らず、packageやItem completionへ進まない。失敗diagnosticにはmetadataとerrorのみを保存し、screenshot / HTML snapshotは含めない。Adapterはcapture専用の初期化を避ける必要がある場合だけ`prepare_entry_only_page`をoverrideできる。通常の`prepare_page`はdefault behaviorとして維持し、Page/Guard ownershipとcleanup contractを変えない。

JSONはtemporary file → replaceで更新する。

## 18. Packaging / output metadata

Packaging uses manifest `pages[].file` as the authority for page artifacts.
It accepts safe generated PNG/JPEG/WebP paths, rejects missing or unsafe entries,
and does not include unlisted files. A run may therefore contain mixed
source-native/adapter JPEG or WebP and screenshot PNG artifacts.

正常な `END` / `NEXT_CONTENT` 後、manifestの `pages[].file` をauthorityとしてZIPを作成する。

- manifestにない画像artifactをZIPへ入れない
- manifest記載画像artifactが欠落していれば失敗する
- path traversal等の危険なmanifest pathを拒否する
- 完成ZIPはlibrary treeへ配置する
- completion statusを別途保存する
- 中間crawl directoryは、内容がmanifest / progress / manifest記載画像artifactだけの場合に限り削除する
- 無関係ファイルや余分な画像artifactがあればdirectory全体を削除しない

### 18.1 Metadata override / fallback

Crawlerはpackaging用の次のmetadataを任意入力として受け取れるようにする。

```text
title
author
order
genre
```

解決は**field単位**で次の順とする。

```text
1. Crawl Requestで明示されたnon-empty値
2. Site Adapterが取得した値
3. packaging側の既存fallback
```

一部fieldだけ明示してよい。未指定fieldはAdapterから補完する。

metadataが一切渡されなければ従来どおりAdapterから取得する。

metadata overrideはsource URLやmanifestの実URLを置換しない。

## 19. Resume

一般の自動resumeは未対応。BookWalkerの通常quota Batchだけ、下記の限定resumeを使う。

既存の非空run directoryは新規runとして拒否する。`ProgressStore` は既存manifest/progressを暗黙上書きしない。

他の経路で将来resumeを実装する場合は、明示的な `--resume` 等で新規runと区別する。

### BookWalker quota限定のresume（2026-11-19、検証範囲はrunbook参照）

[実装runbook](../runbooks/bookwalker-resume/README.md) の限定例外を実装する。
通常BookWalker quota Batchで再開参照があれば検証して継続し、なければ新規取得する。
専用CLIやrun-id入力は追加しない。再開参照の削除は次回の新規取得を意味し、quota履歴を戻さない。
途中巻は選択／除外等を尊重してquota割当より前に優先する。
通常Batchのまる読み閲覧は合計590秒を上限とし、各冊の押下直前から専用readerのcloseまでを計る。
正常終端・close・ZIP化／Catalog完了が確認でき、時間が残れば同じBatchで次の対象を再計画する。
ZIP化／Catalog完了・冊間待機は閲覧時間に含めない。CLIとGUIは同じ実行契約を使う。
実サイト検証は購入済みreaderと短縮時間で同じ部品を用いる。通常のdirect/autoには適用しない。
現行実装との区別・Phase進捗・実quota未検証の限界はrunbookに記録する。
再開参照は `<Catalogファイル名>.resume/bookwalker/<CID>.json`、取得データはその配下の
`data/<取得UUID>/` に保存する。表示単位のmanifestと画像SHA-256を検証し、通常の
非空directory拒否を、検証済みの取得IDによる継続と区別する。各attemptのCrawlRunは新規作成する。
再開位置は最大8回の前後キー操作で保存済み境界へ戻し、描き直し・frame joinを確認してから
次へ進む。期限終了は正常ENDではなく `quota_time_budget`、Itemはpendingのままとする。
保存時から表示条件が変わった場合は、同じ本・総数・境界位置で安定した表示を
source-nativeで照合する。確定済みの単ページまたは見開きと取得枚数が一致し、読み順どおりに
ファイルのSHA-256が一致するか、寸法と復号後の全RGBA画素が一致した場合に限り再開する。
照合中に同じ本・総数・位置・表示寸法でフレームの描き直しを観測した場合は、
既存の操作上限と照合期限内で一度だけ境界へ戻り、表示全体を新しく取得して照合し直せる。
照合用の画像は保存せず、次の表示から通常どおり追記する。
終端確認済みのZIP/Catalog処理はreader接続なしで再試行する。

## 20. Retry / safety guard

Magapoke / Comic DAYS / Jump+の既存ページ送りclickはPlaywright actionability待機を
最大3000 msとし、成立時は即進行する。既知本文位置を伴うclick timeoutは、同じPageの
直後の連続本文位置と描画安定を既存page-change期限内で読み取り確認できた場合だけ
継続できる。この回復中は再click・非本文送り・END推定を行わない。不明状態は停止し、
未解消timeoutは既存Batch retryの適格性判定へ委ねる。設定/CLIとcapture proofは維持する。

一時的なloadingやクリックはbounded retryしてよい。

無理に突破しないもの:

- UNKNOWN
- context不整合
- 主要selector消失
- DOM大幅変更

`max_pages` とsame-content guardは無限進行防止として必須。

## 21. Diagnostics

失敗時は設定されたdiagnostics directoryへ、可能な範囲で以下を保存する。

Grant-only `entry_only` is the explicit exception to page snapshots: it keeps only metadata/error diagnostics and omits the screenshot/HTML described here. See the entry-only output contract in section 17.

- screenshot
- HTML
- metadata JSON
- error text

metadataは最低限URL / title / viewport / detected state / context / errorを対象とする。Adapter固有debug metadataの拡張は将来対応でよい。

diagnostics保存失敗で元例外を隠さない。

## 22. Probe

新規サイト調査用。Crawler本体とは分離する。

- screenshot / HTML
- URL / title
- img metadata
- canvas metadata
- button候補
- background-image候補

正しいnext selectorの完全自動探索は要求しない。

## 23. Patterns

Patternは必須frameworkではなく補助部品。2サイト以上で実際に共通化できる場合だけ利用し、1サイト固有処理はAdapterに置く。

## 24. 非対象

- OCR
- PDF化
- AI画像分類
- CAPTCHA回避
- 完全自動selector探索
- Crawler Core内のGUI（独立したoptional閲覧GUIのP0/P1契約は
  `runbooks/gui-inventory-p1/README.md` と `docs/GUI_INVENTORY.md` を参照）
- 複数サイト並列実行
- 独自DSL
- 複雑なPlugin Framework
- BookWalker通常quota Batch以外の自動resume
- 全site・全作品の無制限Discovery
- site横断automatic item merge

## 25. 受け入れ条件

### Browser Session

- 共通Crawler Chrome/profileをdefaultにできる
- CDP接続後の通常操作はPlaywrightで行う
- site-specific endpoint/profileを例外overrideできる
- Crawler終了時にremote Chromeを閉じない
- Site AdapterがCDP/profile管理を持たない

### Core

- Adapter差し替えで動作
- 画像artifact連番保存
- manifest / progress生成
- diagnostics生成
- manifest基準のpackaging
- 非空output directoryを安全に拒否
- `max_pages`境界でEND/NEXT_CONTENTを正常終了
- bounded retry / timeout
- Coreにサイト固有selector/URL/quota rule分岐を入れない
- Core / CrawlerRunnerがCatalogを知らない
- site-neutralな `access_strategy` をrun inputとして保持できる

### Site Adapter

対象サイトについて:

- 本文だけ保存
- ページ順が正しい
- 既知の重複を大量保存しない
- 最終本文を取りこぼさない
- 次コンテンツを本文として保存しない
- UNKNOWNでは停止
- 必要なsiteでは `auto / direct / quota` の実行意図をsite固有entry logicへ反映できる

### Crawl metadata

- title/author/order/genreをoptional inputとして受け取れる
- metadata未指定ならAdapter取得を利用できる
- 一部metadataのみ指定できる
- `explicit request > adapter > fallback` のfield単位優先順位になる
- metadata overrideでsource URL/manifest URLを置換しない

### Discovery / Catalog / Batch

詳細な受け入れ条件は `docs/DISCOVERY_AND_BATCH.md` をauthorityとする。

最低限:

- Watchlistに明示されたtargetだけをDiscoveryする
- full / incremental syncを分離する
- full syncはcomplete時だけmissing sourceをunavailable化する
- incrementalのdefaultはknown source 5件連続停止とし、site固有のstable boundaryが必要な場合は小さいstop policy overrideを許容する
- BookWalkerは手動登録した `/series/<id>/list/` をDiscovery scope authorityとし、既存paid/unknownを再確認して既知quota/owned境界でincremental停止する
- Schema v3 Catalogは `works / items / sources / source_targets / crawl_runs / artifacts` の6テーブルを基本とする
- 別siteの類似itemはwarningのみで自動mergeしない
- Batch Runnerはsite policyを使ってfree/owned/quotaを選択する
- quotaは基本的にcrawl開始時に記録する
- active grant中は新規quotaを消費せず `access_strategy=direct` を選べる
- 新規quota利用時は `access_strategy=quota` を選べる
- Site Policyのquota rule自体をCrawlerへ渡さない
- BookWalker Batchの最初のquota開始には05:00 JST区切りの空きlocal枠を要求し、通常Batch内で正常完了した場合は残り閲覧時間で継続できる。`quota`はまる読み10分、`direct`は購入済みreaderまたは商品UUIDと正規`?sample=2`リンクが一致する`read_free`/「無料で読む」へstrict entryする。無料版は`free`としてquotaを消費せず、通常版と商品IDで区別する
- Catalog metadataをCrawlerへoptional overrideとして渡せる
- Catalog管理runはCrawlRunへ成功/失敗履歴を残し、crawl + packaging + Artifact persistence成功時だけitemをcompletedへ更新する

## 26. 移行状態

Browser Session Modelは採用済みで、共通launcherとshared-profile live verificationまで完了している。

標準運用は以下である。

- `start_crawler_chrome.ps1`
- `.chrome-crawler/`
- `CRAWLER_CDP_ENDPOINT`
- site-specific endpointはoverride扱い

BookWalker/Manga ONEを含むreal-site運用は、`start_crawler_chrome.ps1` とshared `.chrome-crawler/`を標準とする。site-specific launcherは削除済みであり、site-specific endpoint/profileは例外overrideとしてのみ許可する。

移行後もBookWalker/Manga ONEのviewer/navigation/END挙動を維持する。BookWalkerのcaptureは
source-nativeを先に試し、安全性を確認できない場合は従来Canvas cropへfallbackする。

Watchlist + Catalog基盤、Crawl Requestの最小基盤、site-neutral Discovery framework、Phase 5Aのread-only Batch Planner、
Site Policy registry、Manga ONE Policy、Phase 5BのManga ONE Batch Executor、BookWalkerのseries-scoped
Discovery / Policy / Batch integration / strict direct・quota entry / source-native captureは実装済みである。
実装後も既存Crawlerの1 URL -> 1 run責務を維持する。

## 27. 完了確認

最低限:

- 開始直後
- 通常ページ遷移
- 見開き
- 広告前後（存在するサイト）
- 最終本文
- 最終本文後
- 次コンテンツ遷移
- ページ変更失敗
- UNKNOWN
- `max_pages`境界
- packagingで余分な画像artifactが混入しないこと
- 共通Crawler Chromeで複数site sessionを再利用できること
- site-specific endpoint overrideがdefaultを壊さないこと

Discovery / Catalog / Batch実装時は、`docs/DISCOVERY_AND_BATCH.md` と `docs/TEST_STRATEGY.md` の該当項目も確認する。

Crawl Request拡張時は、手動crawlのdefaultが既存挙動を維持し、`access_strategy` とmetadata overrideの有無で不要な回帰がないことを確認する。

## 28. Discovery / Catalog / Batchの概要

採用する上位フロー:

```text
watchlist.yaml
    ↓
Discovery Service / Discovery Adapter
    ↓
catalog.sqlite (works / items / sources / source_targets / crawl_runs / artifacts)
    ↓
Batch Runner / Site Policy
    ↓
Crawl Request
    ↓
existing Screenshot Crawler
```

方針:

- Watchlistは人間がadd/remove/enable/disableできる設定
- Watchlist targetは一意なstable `key`、stable `work_key`、必須 `label` を持つ
- Discovery結果sourceは `discovery_key` を保持し、full syncのscopeを限定する
- 初回・reconciliationはfull、通常更新はincrementalを利用できる
- incrementalはlatest側から走査し、defaultではknown source 5件連続で停止する。site固有のaccess遷移上それが安全でない場合はstable boundary overrideを許容する
- BookWalkerはWatchlist登録series listだけを探索し、paid/unknownを再確認してrun開始前からquota/ownedだった既知sourceをstable boundaryとする
- access stateは `owned / free / quota / paid / unknown`
- Magapokeの購入済みは対象話一覧の明示的な `c-episode-item__ico--purchased` を根拠に `owned` とし、Policyは非消費の `direct` を選ぶ。`is-read` / `is-last-read` の読書履歴だけでは購入済みと判定しない。
- 期間限定無料は `free + free_until` で表す
- quota制約はsite-specific Policyで扱い、基本的にcrawl開始時に消費記録する
- site上に再閲覧猶予がある場合は `access_granted_until` で扱える。BookWalkerはsource単位grantを仮定せず、このfieldをdirect判定へ使わない
- Batchは今回の実行意図を `access_strategy=auto|direct|quota` としてCrawlerへ渡す
- Phase 5Aの `batch plan` は `pending` itemだけを対象に、Catalogを変更せず候補を表示する
- Manga ONE Policyのlocal quota modelは4枠、09:00/21:00 JST reset、24時間grantである
- BookWalkerのlocal quotaは05:00 JST区切りのsite-wide枠で、同じ通常Batch内の正常完了に限り残り時間を引き継ぐ。失敗後の自動refund/retryと別Batchへの残秒数引継ぎは行わない。作品管理GUIの「BookWalker quota回復」または `restore_bookwalker_quota.py --apply` で、選択したCatalogの当日の予約が1件の場合に限り、その予約を明示的に解除できる
- BookWalkerのstrict `quota` はまる読み10分以外へfallbackせず、strict `direct` は購入済みまたは検証した無料版の入口だけを許可する。通常の試し読み・まる読み・読み放題へfallbackしない。無料版の完了はその商品だけに適用し、通常版全体の取得完了を意味しない
- title/author/order/genreは既知ならCrawlerへ渡し、なければAdapter取得へfallbackする
- 同じWorkで話ごとにsiteが異なることを許容し、cross-site Itemを自動mergeせずDiscovery時に重複候補warningだけを出す
- 詳細schema、sync semantics、failure handlingは `docs/DISCOVERY_AND_BATCH.md` に定める
# Work deletion safety boundary (2026-11-14)

管理ジョブの削除前確認は、同じCatalogの起動情報があるqueued、planning/runningと終了未確認workerが
対象である。queuedでworker_pid/worker_start_token/started_atの3フィールドが存在して全てNULLなら、
未開始予約として無視し、行の取消・削除は行わない。workerは既存admission/start gateとCatalog lockを
通るまで書き込めない。succeeded/partial/failed/cancelled等の終了履歴は、そのsummaryや過去ログを
停止理由・plan fingerprintに含めない。interruptedはworker identity/token/PIDとOSの生存・
creation identityで終了を証明できた場合だけ履歴扱いにし、不明・生存中は停止する。
起動側PIDも番号だけで生存扱いにせず、開始gateを開く前に保存した`launcher.identity`の
token/PID/creation identityとOS観測を照合する。旧jobで同fileがない場合は、起動側PIDの
現在の数値creation identityが記録済みchildのcreation identityより厳密に後である場合だけ
PID再利用として扱う。child自身の終了またはPID再利用証明も必須。取得不能・不正file・
token不一致は停止を維持し、job state/historyを変更しない。
queuedにはまだworker.identityがないのが正常で、欠落を追加エラーにしない。

削除対象のZIP rootはLibraryに加えて履歴rootも扱う。既定はLibraryの兄弟
`<library-root名>-history`（標準配置では`output/Books-history`）、CLIは`--history-root`で
明示overrideできる。全rootのcanonical identityをPlan/tokenへ含め、相互重複・同basename・
trashとの重複を拒否する。履歴ZIPにも全Artifact参照・所有・size/SHA・strong file identity・
alias検査を適用し、`trash/<operation-id>/<履歴root名>/<履歴root相対path>`へ退避する。
標準配置では`Books/…`と`Books-history/…`を区別してmanifestのsource/destinationに残す。
履歴分離は古いstatus/manifestを移動していないため、履歴locatorからstatus位置を推測せず、
旧snapshotは残す。通常ZIPのstatus候補規則とApply/rollback/recoveryの検証は維持する。

再取得準備のZIPはLibraryと同階層の `reimport-backup`（標準では
`output/reimport-backup`）も対象とし、CLIで `--reimport-backup-root` を指定できる。
Catalogに記録されたZIPを検証し、rootからの相対パスを保持して退避する。
実体の不在を確認できた再取得バックアップは警告を表示し、削除時にCatalogの記録を除去する。
通常・履歴ZIPの `present` 不一致や、再取得バックアップの読取不能・同一性不一致は停止する。
再取得バックアップの旧statusは推測しない。

Watchlistの登録済み `key` も削除単位として選べる。Work/site/keyの一致でSourceを特定し、
対象に専属するItem、そのSource/Target/Run/Artifact、当該keyのDiscovery evidenceとWatchlist登録を削除する。
複数keyが同じItemやファイルを参照する場合、選択siteでSourceのkeyが欠ける場合、所属が不一致の場合は停止する。
Work、アーカイブ設定、他key、work/siteのQuota履歴を保持し、既存のscope syncはstaleにする。

status JSONは、検証対象ZIPのlibrary-root相対pathをstatus-rootへ対応させ、拡張子を.jsonに
した候補だけを読む。status rootの全走査や、別配置・別名の歴史的JSON探索は行わない。
対応候補の本文/所有/hash/path/identity検査は維持し、候補外のJSONは残す。

PreviewはCatalog全Artifact/他Work参照の検査を維持し、規定status候補とID/ファイル索引・呼出内hash共有で効率化し、段階・件数・
経過時間と協調cancelを提供する。cancelされたpreviewは削除可能なPlan/tokenを公開しない。
Apply/recoveryのcommit境界・排他・再検証と復旧契約は維持する。

Work単位とkey単位の完全削除は `runbooks/work-deletion/` の共通Serviceを使用する。CLI/GUIは
read-only previewでCatalog v7の全依存、Watchlist、Artifact/status/ZIP、全bound管理DBを
確認し、同じcanonical Plan/tokenをApplyへ渡す。Applyは admission→Catalog→Watchlist の
lock順、verified backup、per-file intent/strong identity、Catalog transaction内の非対象
fingerprint、Watchlist CAS、durable manifestを要求する。不明・改変・途中失敗は
BLOCKED/RECOVERY_REQUIREDとし、実サイト・実Catalog・実Watchlist・実ZIPへの恒常的な
検証依存は作らない。Discovery/Batch/Captureの既存意味は変更しない。
