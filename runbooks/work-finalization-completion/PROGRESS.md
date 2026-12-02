# Work終了処理 — Completion Progress

## 2026-12-01 — 計画登録

- 起点 main 7451615447e517c870e82bab871b6628a9715d7f。先行巻コンパイルのコード、生成manifest構造、先行PROGRESSを確認。
- ユーザー決定: prepare_recrawl相当の選択・退避・pending変更まで。再取得は通常Batchで行い、後で再検査。Batch直接連携不要。独立機能、renumber、archivedの意味拡張、終了確定・元ZIP整理は採用。
- 計画のみ。production code・テスト・実データ変更なし。

| Phase | Status | Evidence / Review |
| --- | --- | --- |
| 0 | COMPLETE | 独立レビュー BLOCKING-0。ベースラインの既存失敗1件を記録 |
| 1 | COMPLETE | 独立再レビュー BLOCKING-0。隔離の代表回帰39件成功 |
| 2 | COMPLETE | 独立再レビュー BLOCKING-0。独立再実行112件成功 |
| 3 | COMPLETE | 独立再レビュー BLOCKING-0。品質検査115件成功 |
| 4 | COMPLETE | 独立実行監査 BLOCKING-0。品質・復旧120件成功 |
| 5 | COMPLETE | 独立再レビュー BLOCKING-0。終了確定関連160件成功 |
| 6 | COMPLETE | 独立再レビュー BLOCKING-0。関連80件と修正後6件成功 |
| 7 | COMPLETE | 独立レビュー BLOCKING-0。隔離E2Eと全体11,621件を再実行込みで確認。skipなし |

各checkpointにbranch/commit、確認事実・設計判断、変更ファイル、docs/note同期、テストcommand/pass/fail/skip、独立review/BLOCKING解消、隔離証拠、未実施カテゴリ・理由、次Phase前提を記録。PARTIAL/BLOCKEDをCOMPLETEとしない。

## Phase 0 — 既存接続・契約確認

- 作業branchは `feat/work-finalization-completion`。起点は `main` の `faad4c7a29c6d88b1ca2a0dc6bbbffc3979c4a83`。親Runbookの `74516154` に残り機能の計画文書を加えたコミット。切替前のworktreeはclean。
- `WorkFinalizationDialog` のQRunnableと進捗・停止境界を引き継ぐ。`read_inventory` はWork、取得担当Source、scope proof、archive position、現役成功Run/Artifact、全Catalogのlocator alias、入力サイズ・SHAを照合する。入力一覧・採番には `InputInventory`、`audit_existing_archives`、`build_archive_renumber_plan` / `apply_archive_renumber_plan` を利用する。採番実行は計画の再計算・ZIP/status移動・DB CAS・rollbackを備える。
- `apply_export` の既存v1 manifestはWork/Catalog、出力とdirectory identity、operation、mapping、plan digest、入力ID・SHA・旧path・位置、除外、巻ごとのページ順と入力Source/member・SHA・CRC、巻ZIPの実測SHAを保持する。入力のArtifact SHAは生成前後のinventoryで実測照合される。終了確定時は現在の入力と完成品の再計測が必要。現manifestのページ対応を再構築できればv1を使用可能。対応が証明できないものは再生成を要求する。純改名の許容はidentity・順序・巻境界・除外と実測内容の同一性で判断する。
- `prepare_recrawl.py` の既存policyはBookWalkerのJPEG優先と末尾PNG 5枚例外、Comic DAYS・マガポケのJPEG優先、ebookjapan・Manga ONE・花とゆめ＋・ヤングアニマル・ヤンマガのWebP優先。対象外siteはUNKNOWNとして構造検査を行う。既存CLIのtitle/site/item絞り込み・force・ignore-missingを保持し、exact work_keyとWatchlistを追加する。現行scanの全completed対象・曖昧titleと、移動→個別Artifact更新→pendingの部分失敗を修正する。旧statusは構造化出力identity・成功Run、または同一locatorの旧履歴で通常Batchが再利用できる。移動後にその証明が失われる場合は所有を証明したsidecarだけを一緒に退避する。resumeは既存のSource/Run bindingを維持する。

| 経路 | 既存の境界と採用方針 |
| --- | --- |
| CLI Work Discovery（key / site / all、Full / incremental） | 同一Watchlist snapshotで選択。Catalog lock下でブラウザー接続前とDiscoveryService入口を検証。 |
| GUI選択・ExecutionPlan・queued worker | 履歴・表示フィルタを保持し、管理対象選択で除外。claim/startは削除admission、子プロセスはCatalog job lockとfresh Watchlistで再検証。GUI busyのみでは排他できない。 |
| CLI Batch plan/run・Grant-only・resource/deferred/replan/resume | PlannerはCatalog Workで候補除外。Executorは現行候補のidentityを解決する共通入口で再確認。CLI/workerの実行はCatalog lock保持中。既存quota履歴は保持。 |
| Catalog直経路・単発URL | Catalog-only Workにも同じarchive setを適用。管理コマンドがWatchlistを読めない時は停止。Catalog/Watchlistを扱わない直接URLのcrawl・probe・公開listingは独立操作。 |
| 通常監査・再取得・採番・巻生成 | `check_archives` / `archive_audit`、旧prepare CLI、renumber、巻入力/公開の全入口で除外。明示read-only監査のみinclude-archivedを許容。履歴、Work削除、終了後整理・復旧は明示例外。 |
| 手動archive・解除、scope編集・Work削除 | archive変更をCatalog lockへ参加させて実行開始の競合窓を閉じる。WatchlistはCAS/atomic replace。既存削除admissionとjob lockを利用する。 |

- 書込の順序は削除admission → Catalog job lock → Watchlist edit lock → 管理/出力root。ロックはfail-fast。終了確定receipt・再取得と元ZIP整理のjournalは既存生成manifestと別のWork別JSON。Catalog schema変更なし。DBは関連行を単一transactionでCASし、移動はjournalで回復する。receipt/journalで終了確定時のarchive操作を証明し、解除後は履歴として扱う。
- 隔離検証はWorktree内のpytest一時ディレクトリ、人工ZIP、明示SQLite/YAML、Qt offscreen。テスト用Pythonはリポジトリルートの既存venvから読み込み、`PYTHONPATH` でこのWorktreeのソースを優先する。実サイトと本番データは検証対象外。Phase 1でCLI/GUI/worker・race、Phase 2–6で隔離transaction・fault/recovery・offscreen、Phase 7で関連Integrationとfull suiteを確認する。
- 仕様差は従来「表示のみ」のarchiveを通常管理除外へ変更する一点。巻参照・生成方式と通常Batchの取得責務は維持する。production変更なし。実装と同時に上位docsとnoteを同期する。
- baseline: `pytest -qx --basetemp .pytest-finalization-base tests/unit/test_volume_builder.py tests/unit/test_archive_audit.py tests/unit/test_archive_renumber.py tests/integration/test_gui_work_archive.py` は 110 passed、1 failed（既存 `test_work_delete_context_preview_cancel_isolated_and_apply_reloads[None]` で削除後GUI行が残る）、skipなし。fail-fastのため残りは未実行。初回の既定tempは書込制限で失敗したため、隔離root指定に切り替えた。
- 独立Explorerは再取得policy・sidecar・Catalog APIを調査。Reviewerはadmission未参加のrenumber/旧prepare、queueの再検証、生成manifestのsize/件数不足、解除後receipt失効を指摘。修正はそれぞれ Phase 1・3–4・5–6 に割り当てた。manifest v1では実測入力・ページ対応・全出力を再照合し、不足時は確定できないようにする。
- Phase 0 の独立レビュー結果は BLOCKING-0。実測結果とreceiptの保管方針を追記済み。Research・Live・full suiteは起点監査の対象外。GUIベースライン以外のIntegrationはPhase 7で実施する。

## Phase 1 — 通常管理からのarchive除外

- Batch Plannerは同じWatchlist文書から選択とarchiveを解決し、CatalogのWork identityで除外する。quota計算の既存履歴は維持。Executorとresource resolverの候補入口も再確認する。Discovery CLIは選択時と接続前、workerはCatalog lock内で再検証する。GUIはすべての表示モードで実行チェックを止め、履歴と明示削除を表示する。
- archive保存、renumber apply、旧prepare applyを共有admission/Catalog/Watchlist lockへ参加させた。通常監査はCatalog-onlyを含めて除外し、`check_archives --include-archived` が明示監査を提供する。解除時はZIPの保管場所を確認する表示とし、statusやファイルは変更しない。
- 変更先はWatchlist、CLI、Discovery、Batch、管理worker、GUI、audit/renumber/旧prepare、巻入力、対応テスト。仕様は `docs/SPEC.md`、`ARCHITECTURE.md`、`DISCOVERY_AND_BATCH.md`、`GUI_README.md`、`DECISIONS.md`、`note/00_core.md` に同期。
- 修正後の代表検証は `pytest -q --disable-warnings --tb=short --basetemp .pytest_cache/p1c tests/unit/test_cli.py tests/unit/test_batch_executor.py tests/unit/test_batch_selected_keys.py tests/unit/test_execution_inputs.py tests/unit/test_archive_audit.py tests/unit/test_archive_renumber.py tests/unit/test_prepare_recrawl.py tests/integration/test_gui_work_archive.py -k "discover or archived or archive_work or archive_menu or legacy_preview or scope_managed_renumber or two_stage_rename or prepare_recrawl_moved or archive_cannot"`。39 passed、509 deselected、skipなし。適用先を隔離する旧CLIテストのWatchlist fixtureを明示した。先行の広域実行で発生した旧アーカイブ期待値とfixture不足を修正している。
- 独立レビューでadmissionの競合窓、ネスト、Watchlist解決不可、候補除外とtitle指定を指摘。共通 `catalog_work_lock` を各実行入口に適用し、同じownerのネストはadmission済みロックを継承。未知Watchlistは停止。全archive時はquota availability評価を省略し、通常Workが残る場合は消費済みのサイトquota履歴を維持。再レビュー BLOCKING-0。
- 広域実行は559 passed、1 failed、skipなし。失敗は旧CLIの未対応siteメッセージを二重のWatchlist確認が先取りしたケースで、重複確認を削除した。ruffはproduction/scriptsが成功し、全体では既存 `test_comicfuz_policy.py` のDTZ001が2件。Research、Live、full suiteはこのPhaseの主検証に含めず、全体回帰はPhase 7で実施する。
- 上記修正の再検証は `pytest -q --basetemp .pytest_cache/p1f tests/unit/test_catalog_job_lock.py tests/unit/test_cli.py tests/unit/test_prepare_recrawl.py tests/unit/test_gui_model.py -k "archived or catalog_work_start or unsupported_explicit_site or archive_filter"` で8 passed、303 deselected、skipなし。

## Phase 2 — 取得状況と採番整理

- 既存巻統合を維持し、別タブに取得状況と採番のプレビュー・適用を追加。巻の境界設定を読めない場合でも独立した確認を起動できる。取得状況は `InputInventory` とScope proofを利用し、Catalogにある範囲・最新観測と完全一覧の日時を表示する。
- 未収録了承は `finalization_omissions/` にWork作成identity、Catalog namespace、取得範囲のrevision、Item/Source・状態・理由を保存する。了承はCatalogのItem statusを書き換えない。範囲が変われば旧了承を引き継がない。
- 採番は既存renumberを再利用し、GUI経路では入力ZIPのLibrary内所属、他Artifactとの共有、実測サイズとSHA、statusファイル種別を追加確認する。適用中はCatalogとWatchlist lockを保持し、既存サービスにfresh plan照合を任せる。成功後に巻・取得一覧を再読込する。公開が復旧待ちの場合は管理操作を停止する。
- 変更ファイルは `maintenance/work_completion.py`、`maintenance/archive_renumber.py`、`maintenance/volume_builder/inventory.py`、`gui/work_finalization.py`、`tests/unit/test_volume_builder.py`、`docs/GUI_README.md`、`note/00_core.md`。
- 隔離DB・人工ZIP・Qt offscreenで `pytest -q --basetemp .pytest_cache/p2 tests/unit/test_volume_builder.py tests/unit/test_archive_audit.py tests/unit/test_archive_renumber.py` は112 passed、skipなし。既存の巻生成・参照照合、未収録了承の範囲変更、単独renumber、offscreenのタブ確認を含む。Research・Liveは対象外。full suiteはPhase 7。
- 巻設定と参照記録のGUI保存も同じactive Work lockに参加し、別プロセスからのアーカイブ後は停止する。該当GUIと独立操作の再検証 `pytest -q --basetemp .pytest_cache/p2g tests/unit/test_volume_builder.py -k "workflow or completion or work_row"` は5 passed、46 deselected、skipなし。production・当該テストのruffと差分空白チェックは成功。
- 独立レビューで、同じSourceのZIP差替えで未収録了承が残る問題を指摘。Run/Artifact IDと検証済みSHAを照合し、locatorだけの変更で了承を失効させない。再読込の開始時に旧一覧と選択を消去する。巻の除外指定は既存操作で明示し、終了確定で了承との一致を検証する。Reviewerの独立再実行は112 passed、skipなし。再レビュー BLOCKING-0。

## Phase 3 — 共通の品質検査

- `maintenance/recrawl.py` に検査を抽出し、`scripts/prepare_recrawl.py` をCLI入口に変更。読取専用Catalog snapshotで取得担当・成功Runと現役ZIPを確定し、別Artifact共有、外部参照、同一Itemの複数担当・兄弟履歴、Watchlistの所属や範囲不足を曖昧として止める。
- 現役ZIPのサイズ・実測SHA・CRC・メンバー名/種別・ページ数・形式枚数を照合。置換されたbytesは所有曖昧、構造不正はBROKEN、実体不在はMISSING、未対応ポリシーは構造検査後UNKNOWN。旧形式ルールは保持し、case違いを含む重複名は安全なZIPメンバーに含めない。BookWalkerの末尾PNG例外を維持。
- COMIC FUZはJPEG／PNG、カドコミはWebP単独、ヒーローズはWebP／PNG、ゼブラックはJPEGとWebP／PNG。有効根拠はそれぞれ `note/13_comicfuz.md`、`12_kadocomi.md`、`16_herosweb.md`、`06_zeblack.md` の実装・保存検証。判定対象はZIPの形式と整合性で、画質の断定には使用しない。UNKNOWNは旧CLI自動対象に含めない。
- `--site`、`--work`、`--work-key`、`--item-id`、`--force`、`--ignore-missing`、`--apply` を維持。Item範囲のエラーは「取得担当範囲内のcompleted」が伝わる表現に変更。旧applyの物理移動からDB更新までの実装はPhase 4のtransaction/journalに置換して同一リリースとする。
- 変更はrecrawlサービス、CLI、`test_prepare_recrawl.py`、GUI説明、`note/00_core.md`。隔離人工ZIP/SQLiteで `pytest -q --basetemp .pytest_cache/p3c tests/unit/test_prepare_recrawl.py tests/unit/test_batch_executor.py -k "test_prepare_recrawl or moved_archive_with_sidecar"` は115 passed、162 deselected、skipなし。当該ruffとdiff-checkは成功。ブラウザー・実サイト・Researchを含めず、広域回帰はPhase 7に行う。
- 読み取り専用の独立レビューは BLOCKING-0。Work/Source/Artifactの所属、archive除外、ZIPの安全と形式証拠、旧CLIを照合。旧applyの部分失敗は予定どおりPhase 4で置換する。
- 別の独立レビューでnoteの詳細節に旧CLI・サイト一覧が残る点を指摘。既存の詳細節を現行のWatchlist/範囲、UNKNOWN、所有/CRC/SHA、サイト形式に更新した。先行のサイト別記録は各site noteを参照する。
- 詳細節の再レビューは BLOCKING-0。

## Phase 4 — 品質判断と再取得準備

- 「品質確認・再取得準備」はWorkの現役ZIPを再検査し、絞り込みと選択行への採用・保留・準備を提供する。判断はWork、scope、Item/Source、Run/Artifact、ZIP SHA、policy revisionに紐付ける。同じZIPの改名で維持し、差替えで無効にする。破損・欠損・所有曖昧は現状採用を拒否。
- GUIと旧CLIは `recrawl_apply.py` の同じpreview・applyを使う。1 Itemの旧ZIP/必要なstatusを退避してから、CatalogのArtifact locator/stateとItem pendingを1 transactionでCAS。変更前のSQLite行、各移動元/先・サイズ・SHAをjournalへ保存する。Catalog未反映の場合の復元と反映済みの場合の完了を、前後状態から判定する。復旧待ちをCatalog gateで通常処理から除外。
- 構造化statusを同じSourceの履歴で証明した場合は保持。tokenlessで所有を確認できたstatusはZIPと一緒に退避。未確認・外部・共有・衝突・最新Run変更は停止する。復元には元ZIPの空き、退避ファイルの実測値、同じ担当と新規成功Run/Artifact不在が必要。保持する本体の変更は準備完了まで。通常Batchは従来入口から別途実行する。
- 変更先は `maintenance/recrawl_apply.py`、共通scan、Catalogのtransaction、既存admission gate、CLI、Work終了処理GUI、関連テスト、`docs/BOOKWALKER_RECRAWL.md`、`docs/GUI_README.md`、`note/00_core.md`。Catalog schema変更なし。
- 隔離した人工ZIP・SQLite・YAMLで `pytest -q --basetemp .pytest_cache/p4f tests/unit/test_prepare_recrawl.py tests/unit/test_batch_executor.py tests/unit/test_volume_builder.py -k "test_prepare_recrawl or moved_archive_with_sidecar or offscreen"` は120 passed、212 deselected、skipなし。途中中断・復旧・undo、古いプラン、承認引継ぎ、通常fake BatchとQtの選択準備を検証した。当該ruffとdiff-checkは成功。
- 独立テスターは118件の単体テストと通常Batch sidecar 1件を再実行して成功、BLOCKING-0。管理ディレクトリとの重複を拒否するようにした。Research・実サイト検証は対象外。full suiteはPhase 7。
- admission・ジョブ・削除の関連隔離検証は `pytest -q --basetemp .pytest_cache/p4g tests/unit/test_catalog_job_lock.py tests/unit/test_management_jobs.py tests/integration/test_work_deletion_e2e.py` で33 passed、skipなし。
- Reviewerの独立コードレビューも BLOCKING-0。CAS、復旧、status所有、比較用previewとGUI無効化を確認した。

## Phase 5 — 検証済み終了確定

- 終了確定は現在の収録計画、取得範囲、品質判断、未収録了承、未解決の再取得準備、archive order、巻ZIPの存在・所有・実測SHAと収録ページを検証する。生成manifest v1を読み、生成当時と完全一致する従来記録も利用できる。現行出力はlayout revisionをplan digestに含める。純粋なlocatorの変更は、scope・位置・Work/Run/Artifact、実測内容・巻順/省略をすべて再照合できた場合に許容する。取得内容が同じでも新規Runは再生成条件。
- 生成manifestとは別の `finalization_receipts/` を保存し、Watchlistは `archived_work_receipts` に操作IDだけを保存する。別Workや通常のWatchlist編集では終了記録が有効。解除・手動再アーカイブでは関連IDが失効する。二資源の途中状態はCatalog namespaceのjournalで止めて、Watchlistの実際のcommit状態から復旧する。
- 変更は `work_finalize.py`、巻生成manifestとmapping parser、Watchlist、GUI、テスト、SPEC/Architecture/Discovery & Batch/GUI docs、`note/00_core.md`。既存の生成manifest形式を読める互換性を維持し、SQLite schemaを変更していない。
- `pytest -q --basetemp .pytest_cache/p5f tests/unit/test_volume_builder.py tests/unit/test_watchlist.py tests/integration/test_gui_work_archive.py` が160 passed、skipなし。独立テスターの `test_volume_builder.py` 全件は58 passed、skipなし。判定の再レビューで独立したlayout比較を追加し、同一bytesでも新しい成功Runは拒否する。途中中断、元の取得状態、他Work編集、手動解除/再archive、移動/出力改変、Qtタブ独立を検証。
- 独立再レビューは BLOCKING-0。旧manifestの完全一致と現行layout比較、位置・採用Run/Artifact・実測ZIP・収録ページ対応の確認を通った純改名の扱いを監査。
- 追加レビューで、終了journalの判断・除外証跡を復旧前に検証する要件を指摘。承認証跡digestとnonceから導出した操作IDをWatchlist CASに保存する。これによりjournal側でdigestを計算し直しても同じ操作にできない。復旧でWork、全path、manifestの操作ID、生成digest、全出力を再照合する。改変4種を含む12件成功、再レビュー BLOCKING-0。

## Phase 6 — 元ZIP整理

- 元ZIPは既定で保持。明示previewは有効な終了記録と収録manifestを再照合し、完成品の全ZIP/SHA/ページ対応を確認する。移動した完成品は現在の作品フォルダを明示できる。収録済みで現在も同じ成功Run/Artifact、固有locator、実測ハッシュを確認できた元ZIPと、所有を確認できたstatusのみを選ぶ。
- 保管先は既存履歴ルート `output/Books-history/finalization/<operation>/`。元の相対配置を維持し、既存Work削除がCatalogの新locatorを履歴ZIPとして扱える。既にない元ZIPや共有/担当外/別冊等は理由を表示し、Itemはcompletedを維持する。
- 復元は空き戻し先、bytes、Catalogの同一性で検証する。永久削除は退避済み対象を選び、完成品を再確認し、GUIで「削除」の入力を要求する。Catalogは `deleted` を記録し取得履歴を保持。途中停止時は `finalization_cleanup/` とCatalog namespaceのjournalで前後を判定する。退避中断は復元、永久削除中断は残りを再開。物理電断によるファイルシステムの永続性には依存し、既に削除したbytesは復元できない。
- 変更は `finalization_cleanup.py`、Catalog gate、GUI、隔離テスト、SPEC/Architecture/GUI docs、`note/00_core.md`。独立テスターは `pytest -q tests/unit/test_volume_builder.py -k "cleanup or retired_archive"` が5 passed、62 deselected、skipなし。完成品移動、退避/復元/永久削除、復旧、共有・欠損・旧receipt、Work削除の履歴参照を検証。Research・実サイトは対象外。
- `pytest -q --basetemp .pytest_cache/p6f tests/unit/test_volume_builder.py tests/integration/test_work_deletion_e2e.py tests/integration/test_gui_work_archive.py` は80 passed、skipなし。独立レビューで、解除済みWorkでも新規復元を開始できた点を指摘。退避当時と同じ現行終了記録をpreviewとapplyで必須化し、GUIと運用説明も同期。修正後のcleanup・Work削除互換6件成功、62 deselected、skipなし。再レビュー BLOCKING-0。

## Phase 7 — 隔離E2Eと回帰

- Qt offscreenで取得状況を確認し、現在の取得物1件を採用、2件を選んで準備した。ダイアログを閉じて通常のBatch Planner/Executorをfake Runnerで実行した。1件の再取得、1件のquota待ちを確認し、4日後のgrantを合成して通常Batchで残りを取得した。再検査の採用引継ぎ、個別採番、既存巻統合、終了確定・archive、明示的な全元ZIP退避・1件永久削除まで検証した。「削除」の入力を空にした試行では移動済みZIPを保持した。同名の別Workと完成品はバイト単位で保持した。
- 取得担当の全site/key横断を確認する別ケースはBookWalkerのJPEG巻とebookjapanのWebP巻を元bytesのまま生成し、同一Workで終了確定と退避を行った。
- `pytest -q --basetemp .pytest_cache/p7m tests/unit/test_volume_builder.py -k "work_completion_through or all_assigned_keys"` は2 passed、68 deselected、skipなし。独立テスターも標準フロー1件と既存作品削除のキャンセル7件を再実行して成功。Batch側は終了処理を呼び出さない。全体・影響範囲の回帰はworktree内の独立した作業ディレクトリと一時Catalog/YAML/ZIPで実行する。
- 独立Reviewerは標準E2Eと関連9件を再実行し BLOCKING-0。通常Batchとの独立、アーカイブ除外、同名別Work、元ZIP履歴と既存作品削除の互換、完成品の保護を確認した。
- 旧採番CLIテストに隔離Watchlistを明示し、Discovery pacingテストに隔離Catalog/Watchlistを与えた。未対応listingの分岐は専用の模擬Adapterで固定した。従来使っていたCOMIC FUZが対応済みのため、旧listingテストはmainでも失敗した。関連4ファイルを隔離cwdで再実行し105 passed、skipなし。
- fixtureと文書の追加分を独立レビューし BLOCKING-0。Reviewerによる関連97件はすべて成功。既存の作品削除GUIテストは長い一時パスで初期baselineと追加実行に失敗し、短い一時パスのPhase 6該当テストとPhase 7のキャンセル検証で成功した。
- 全体回帰の収集は11,621件。長い絶対パスを使った既存packagingテストの失敗はmainでも再現し、短い一時ディレクトリでmain・作業branchとも成功した。既存Comic DAYSブラウザーテストの初回失敗は個別再実行で両branchとも成功。花とゆめ＋の重複counterテストの時間閾値はmainでも失敗し、作業branchの個別再実行では成功した。
- 花とゆめ＋の旧Batchシナリオ4件は長い一時パスの実行で失敗し、短い一時パスで4件とも成功した。ヤンマガの隔離Catalogは親ディレクトリを遅延生成するため、合成Watchlist fixtureがその親を先に作るようにした。認証済み/匿名の2件をLeadとReviewerが再実行して成功。ピッコマの再試行失敗ケースはmainでも古い例外期待で失敗したため、通常Batchの継続結果、失敗Runと最終eventを確認するようにした。再試行成功・失敗の2件はLeadとReviewerの再実行で成功。両修正の独立レビューは BLOCKING-0。
- `python -m pytest --collect-only -q` のnode IDを基準に、隔離cwd、個別 `--basetemp`、`QT_QPA_PLATFORM=offscreen` で `pytest -v -ra --tb=short` を分割実行した。停止した初回の一括実行は分割で置換し、途中で再配分したブラウザー群も実行ログをnode IDで照合した。重複を除く11,621件の実行を確認した。配置内訳は `tests/unit` 6,909、`tests/integration` 4,541、`tests/research` 171。停止した先行の影響範囲実行の1,249件も全体のnode IDに含む。
- 変更PythonファイルのRuffと `git diff --check` は成功。全体の `ruff check src tests` は既存 `test_comicfuz_policy.py` のtzinfoなし入力を検証する2箇所でDTZ001を報告した。親Runbook、仕様、アーキテクチャ、Discovery / Batch、GUI、CLI、決定記録、Core・Catalog計画note、CLI再取得を記載しているBookWalker、花とゆめ＋、ヤングアニマル、ヤンマガ、ebookjapanのnoteを同期した。
- 全体の初回結果は11,609 passed、12 failed、0 skipped。失敗12件は上記のテスト修正または隔離再実行で全件成功。最後のヤングアニマル `test_younganimal_drains_offscreen_prefetch_before_selecting_capture[rendered]` は並列中に失敗し、個別実行でmain・作業branchとも成功した。最終結果は再実行込みで11,621件成功、0 skipped。一括全件の単一実行結果ではない。
- Phase 7受入は完了。新旧アーカイブの通常除外、独立操作、通常Batchでの再取得、復旧と完成品保護を隔離データで検証。実サイト、実権利消費と運用適用はRunbookの検証範囲外。本番Catalog、Watchlist、ZIP、完成品に対する操作は行っていない。既存のRuff指摘2件を記録した。
