# Phase 1 — archived_work_keys の通常管理除外
開始: Phase 0の経路表/ロック契約。Implementerが選択・実行ゲート、Reviewerが漏れと回帰を監査。

- Watchlist.read_documentの同一snapshotからarchiveを解決。全site/keyの同一work_key（Catalog-only含む）を除外。enabled/acquisition_enabled/Item status/Artifact/ZIPは変更しない。既存archive一覧にも即時適用。共通の軽量な除外判定を再利用し、site固有分岐にしない。
- GUI通常/Archived/Allの履歴閲覧は保持。ただしArchived/Allでも通常取得・変更は禁止。明示Work/key指定は理由付き拒否/skip、混合集合では対象外を明示して他Workは従来通り。Full/incremental Discovery、Batch plan/run、grant-only、deferred/resource pass/replan/resume、worker実行直前まで適用し、quota・サイトアクセスより前に停止。
- prepare_recrawl、check_archives/archive_audit、renumber等は通常除外。明示read-only監査のinclude-archivedは可、applyでは解除必須。欠損判定/pending化は一切行わない。archive情報を解決できない変更経路（特に古いprepare_recrawl CLI）は安全側停止。テスト専用の明示設定と本番の暗黙fallbackを混同しない。
- 手動archiveは既存CAS/atomic replaceを利用。対象の実行/開始競合時は停止。queued jobは実行直前にfresh状態を確認し、archive後に開始できないこと。archiveとジョブ開始の競合窓を排他で閉じる。別Workの実行は可能な範囲で維持。
- 解除は明示操作。元ZIP欠損の可能性を表示し、自動再取得/pending変更しない。終了receiptは履歴として保持するが現行終了済みとみなさない。再archiveだけで古いreceiptを再有効化しない。履歴閲覧・明示Work deletion・安全な終了後整理/復旧は例外。
受入/テスト: 既存archive、複数site/key、Catalog-only、pending、missing、明示指定・all/site、無archive、Watchlist不明/破損、GUI/CLI/worker/replan/Grant-only、queued→archive→開始、claim race、解除、他Work不変。docs/SPEC.mdの旧表示限定仕様と関連docs/noteを同期。独立review後Phase 2へ。
