# Phase 7 — 統合検証・ドキュメント
開始: Phase 0–6 checkpoint。Leadが受入、Tester/Reviewerが独立検証。

- 隔離Catalog/Watchlist/人工ZIP、offscreen Qtで標準フロー: Work選択→取得状況→品質scan/一部現状採用・一部再取得選択→退避/pending→終了処理を閉じる→通常fake Batch（部分成功・quota待ちを模擬）→再度開きscan/判断維持→必要なrenumber→既存巻コンパイル→終了確定/archive→任意元ZIP退避/削除。専用Batch連携なしを確認。数日経過の模擬、取り消しと復旧も検証。
- 独立利用: 取得状況だけ、品質scanだけ、準備だけ、renumberだけ、巻コンパイルだけ、手動archiveだけ。過去タブの実行が不要。終了確定/整理の必要条件だけがゲート。既存巻コンパイルの参照provider/境界編集/出力生成とmanifest互換を回帰検証。
- アーカイブ全通常経路、明示指定、旧archive、Catalog-only、queued/claim race、missingの無視、解除後の通常検査/取得、read-only監査、明示Work deletion、完成品移動後の管理非依存を検証。他Work・ユーザー本番データを変更しない。
- 各操作の古いpreview、故障注入/中断、journal復旧、再実行、共有path、同名別Work、出力hash不一致を検証。永久削除の非可逆性、物理電断保証の限界を明記。
- TEST_STRATEGYに従いtargeted→affected（prepare_recrawl、Catalog、Watchlist、GUI/management/job、Discovery、Batch/Grant-only、archive/renumber、volume_builder、deletion）→必要integration→shared/影響範囲不明ならfull suite。実サイト取得/課金は不要。ruff check src tests、git diff --check。既存失敗を区別、未実行・skipを明示。
- docs/SPEC.md、ARCHITECTURE.md、DISCOVERY_AND_BATCH.md、GUI_README.md、DECISIONS.md、該当CLI docs、note/00_core.md・影響site noteを同期。新archive意味、操作手順、通常Batchへの戻り、判断引継ぎ、失敗復旧、完成品/元ZIP整理、旧archive移行、解除を説明。PROGRESSに独立レビュー・結果・未解決・運用制約を記録。
出口: 親Runbookの全受入・BLOCKING-0。部分実装/外部要因未検証を全完了と扱わない。実運用適用はユーザー判断。
