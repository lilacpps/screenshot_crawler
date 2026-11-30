# Phase 0 — 既存接続・仕様監査
開始: 親Runbook。Leadが契約、Explorerがread-only調査、Reviewerが確認。production変更前に次を記録する。

- 現行branch/commit、work_finalization.pyの画面/Worker、volume_builderのinventory/plan/export/storage/recover、生成manifestの実際の入力・出力hash/収録対応/omissions/directory ownership。Artifact.sha256だけで実測を証明できるか確認。情報が不足する場合の最小限互換拡張を決める。
- prepare_recrawlの現行site policies、例外（BookWalker等）、最新site保存仕様、分類、旧CLI契約、現役Artifact選択（履歴・external coverage）、status JSON/resumeが通常Batch再取得を阻害しない条件を監査。再取得の実行連携は追加しない。
- archive除外が必要なCLI/GUI/Discovery service/Batch planner/executor/grant-only/resource/deferred resolver/replan/resume/worker admission/maintenanceを一覧化。Watchlistなしの明示Catalog経路、直接URL取得等の通常Work選択との境界、保存後のqueued job、範囲指定・明示指定を確認。読み取り専用・明示削除・復旧の例外を記録。
- CatalogJobLock、work deletion gate、Watchlist CAS、管理job startup/claim、archive save、export pending、出力root lockの取得順・競合・namespaceを確認。協調しない旧CLI経路は必要最小限修正する。曖昧な状態で書き込まない。
- 新規終了receiptは既存生成manifestと別。準備/commit/cleanupの復旧記録、出力所有とWork identityを決める。DB変更なしを検証。必要なら理由と代替をLeadへ報告。
受入: 接続API、全経路表、状態/ファイル契約、テスト対象と既知の未確認をPROGRESSに記録。親Runbookとの相違を説明し、独立review後Phase 1へ。
