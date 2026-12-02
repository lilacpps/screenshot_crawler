# Work終了処理 — 品質確認・再取得準備・終了確定 Runbook

> 対象は Windows / PySide6 の Work終了処理。Phaseごとの実装・受入結果は [PROGRESS.md](PROGRESS.md)。
> 操作手順は [GUI README](../../docs/GUI_README.md)、CLIの検査・準備・復旧は [再取得準備](../../docs/BOOKWALKER_RECRAWL.md)。
> このRunbookは [巻コンパイルRunbook](../work-finalization-volume-builder/README.md) の後続。

## 0. 目的と決定

既存のWork終了処理GUIに、取得状況確認、prepare_recrawl相当の品質確認・再取得準備、採番整理、終了確定、元ZIP整理を追加する。work_key単位で、全サイト/全取得担当keyを横断する。巻コンパイルは実装済み機能を利用する。

**再取得は終了処理で実行しない。** 不合格の取得物について現状採用/再取得/保留を選択し、再取得を選択した分のみZIP退避・Artifact更新・Item pending変更まで行う。ユーザーは通常のBatch Runに戻り、quota等の都合で何日かかってもよい。取得後、終了処理のprepare_recrawl相当の検査から再開する。Batchの自動起動、専用Batch、取得対象連携、監視・スケジュール・自動再試行、新旧取得物の自動比較/採用は対象外。既存Batchで再取得可能なことのみ回帰検証する。

**機能は独立**。強制ウィザード・全体状態機械は作らない。取得状況確認、品質確認、再取得準備、採番整理、巻コンパイルを単独利用可能にする。終了確定だけが現在の必要条件を総合検証する。元ZIP整理は終了確定済みで完成品を再検証できる場合のみ。手動アーカイブは別操作として維持する。

既存 archived_work_keys の意味をGUI非表示から通常のクローラー管理対象外に変更する（既存アーカイブ作品にも適用）。Catalogの取得履歴は保持し、元ZIPが手動移動・削除されても通常の検査/取得を起動しない。手動アーカイブと検証済み終了確定は区別する。Catalog schema変更は原則なし。既存enabled/acquisition_enabled/Item statusはアーカイブだけでは変更しない。

## 1. Authority / 実施ルール

AGENTS.md のauthority order、docs/SPEC.md、ARCHITECTURE.md、DISCOVERY_AND_BATCH.md、ACCESS_CONTROL_AND_PACING.md、DECISIONS.md、TEST_STRATEGY.md、CODEX_IMPLEMENTATION_GUIDE.md、GUI_README.md、BOOK_NAMING_RULES.md、note/00_core.md、関連site note、既存runbooks/work-key-archive-order、work-deletion、work-finalization-volume-builderを確認。現在のSPECにある「archiveは表示のみ」は今回の明示的な仕様変更。実装と同じ変更でdocs/noteを同期する。他の契約との差は記録し、無断で緩和しない。

feature branch（例 feat/work-finalization-completion）、単一production writer、独立reviewer。既存ユーザー未commit変更を保持。各Phaseのtargeted tests・BLOCKING-0 reviewを経て進む。ユーザーの本番Catalog/Watchlist/ZIP/完成品/権限/ジョブは変更しない。人工ZIP、隔離DB/YAML/output、offscreen Qtで検証する。通常Batchのテストは既存fake adapter/fixtureのみで十分。実サイト権限消費・購入/本文取得を行わない。現行巻コンパイルの参照元/境界判定/生成仕様を不必要に変えない。新しい大規模抽象化やDBを作らない。

## 2. 確認済みの起点 (main 7451615)

- gui/work_finalization.py と maintenance/volume_builder/ が既に存在。前工程PROGRESSにはPiccomaに加え取得元優先・COMIC FUZ/花とゆめ＋/ヤングアニマル/ゼブラックの参照対応も記録されている。今回それらは変更対象外。
- volume_builder/inventory.py: InputInventory (work, rows, blockers, revision, layout_revision)、InputArchive (item/source/run/artifact/path/position/status/page_count/file_state)。入力列挙の重複実装を避ける。
- volume_builder/planner.py: MappingDraft、VolumePlan、build_plan。除外、最終収録話、別冊等を尊重。
- volume_builder/export.py: apply_export、recover_export、export_pending。work_file(management, "finalization", work_key) にschema_version=1の生成manifest。work/output/operation/plan_digest/input_revision/verified_at/verified/directory_id/mapping/volumes/inputs/omissionsを持つ。inputsにはitem/source/run/artifact ID・locator・Artifactのsha256・position。生成manifestのsha256が実測と等しいか、欠落可否、各volumeの入力対応をPhase 0で確認する。既存pending journalを尊重。
- scripts/prepare_recrawl.py: scan_catalog、apply_scan_results、site policy、--work（title）、--item-id、--force、--ignore-missing。現行applyはファイル移動→個別DB更新で部分失敗を報告するが復旧は保証しない。共通Service化時に改善する。
- watchlist/service.py: read_document、set_work_archived、既存CAS/lock/atomic replace。現行archivedは表示管理のみ。Catalog artifacts.stateはpresent/missing/deleted/unknown。
- maintenance/archive_audit.py、archive_renumber.py、work_deletion.py / work_deletion_gate.py、catalog/job_lock.py の既存所有確認・排他・回復を利用する。全経路がロックを守るかPhase 0–1で実証する。

## 3. Phase

| Phase | 実行契約 | 出口 |
| --- | --- | --- |
| 0 | [既存接続・契約確認](00-contract/README.md) | 実装API、manifest、全経路、ロックの監査 |
| 1 | [archive仕様変更](01-archive-policy/README.md) | 通常取得・検査・変更から除外 |
| 2 | [取得状況・採番GUI](02-inventory-renumber/README.md) | 単独で確認/renumber可能 |
| 3 | [prepare_recrawl Service](03-recrawl-service/README.md) | 共通read-only検査、CLI互換 |
| 4 | [品質GUI・再取得準備](04-recrawl-review/README.md) | 選択退避/pending、判断引継ぎ、復元 |
| 5 | [終了確定](05-finalize/README.md) | 現在の完成品検証・記録・archive |
| 6 | [元ZIP整理](06-cleanup/README.md) | 明示退避/削除・復旧 |
| 7 | [統合検証](07-e2e/README.md) | 独立利用と標準フロー、回帰、文書 |

## 4. 共通契約

- 対象は厳密な work_key→work_id→関連Item/Source/Run/Artifact。タイトルやディレクトリglobで所属推定しない。取得担当外、履歴、外部参照/共有パス/同名別Work、複数Artifactを区別する。
- 各操作はread-only previewと明示apply、fresh snapshotで再検証。既存job lock/admission/deletion gate/CASを守り、GUIのbusyだけに依存しない。取得、renumber、scope編集、削除、生成/再生成、終了確定/整理と競合させない。既存ロックの取得順を監査し、待ち合わせを有界にする。
- 長い検査/書込は既存Workerで実行。進捗、エラー、キャンセル、未変更/完了/復旧待ちを区別。復旧待ちの対象に通常の変更操作を許さない。別プロセスも考慮。ユーザーへの正常終了表示は永続状態を確認してから。
- 品質判断は実際のZIP内容とポリシーに紐付ける。現状採用を引き継ぐにはWork/Item/Source/採用Artifact identity、実測hash、policy revisionの一致が必要。renumberによるpath変更のみなら維持。内容変更・scope変更・ポリシー変更では再評価。毎回検査し、過去承認だけで検査を省略しない。
- 欠損/破損は現状採用不可。取得断念は未取得/未収録の明示承認として別に扱い、completedを偽造しない。曖昧な所有/内容不一致/復旧待ちを承認で隠さない。未対応サイトはUNKNOWNとして表示し、構造健全性を確認した上で人間が現状採用することは可。
- 既存巻コンパイルの利用を品質確認の完了に依存させない。再取得後の旧完成品を終了確定できないようにする。純粋なrenumberは収録内容/順序/版/除外が不変であることを実測で証明できる場合のみ再生成不要。証明不可なら再生成を要求。
- アーカイブは通常処理の除外フラグ。手動アーカイブだけで完成品生成/終了確定済みとはみなさない。既存archived作品の元ZIPは通常検査しない。読み取り専用の明示監査は許容し、通常の変更・取得は解除を要求。履歴表示/作品削除、終了済み元ZIP整理とその復旧は独立した明示操作として許可。解除しても自動pending変更/取得はしない。
- 終了確定後の完成品は通常の管理対象外。自由に移動できる。GUIから元ZIPを整理する時だけ、完成品の現位置と全出力hash・収録対応を再検証する。元ZIPが不要になったことの証拠がなければ整理不可。

## 5. GUI / 保存

既存gui/work_finalization.pyを拡張し、取得状況、品質確認、採番整理、巻コンパイル、終了確定、元ZIP整理をタブ等で独立利用可能にする。既存巻コンパイルのレイアウト/操作を可能な限り維持。処理はGUIから切り離したmaintenanceサービスで実行。独立CLI新設は必須でないがprepare_recrawl既存CLIを維持する。

管理ディレクトリ配下の `recrawl_review/` に品質判断と再取得準備の記録、`finalization/` に巻生成manifest、`finalization_receipts/` に終了確定receipt、`finalization_cleanup/` に元ZIP整理の記録を保存する。中断した変更にはCatalogに紐付くjournalを使う。Watchlistの `archived_work_receipts` に確定操作IDを保存し、元ZIP整理時に現在有効な確定記録を照合する。元ZIP退避先は既存の履歴ルート配下の `output/Books-history/finalization/<operation>/`。

## 6. 全体受入

全機能の独立利用、通常Batchへの戻り（数日経過/部分成功/pendingのまま）、再検査/判断引継ぎ、採番整理、既存巻コンパイル、終了確定、元ZIP整理まで成立。アーカイブ済み作品を全通常経路で除外し、履歴保持。他Work不変。故障注入/古いplan/並行操作/再実行/復旧/既存archive/解除を検証。TEST_STRATEGYに従い結果・未検証・skip・既存失敗を明記する。
