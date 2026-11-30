# Phase 5 — 終了確定
開始: Phase 1–4と既存巻コンパイル。Implementerが独立検証/receipt、Reviewerが誤終了・競合を検証。

- 終了確定タブは現在のWorkを再検査し、取得範囲内の未取得/除外は明示了承済み、全採用ZIPは健全かつ品質採用済み、未解決の再取得準備/復旧待ちなし、採番/収録順に不整合なし、既存生成manifestが現在の入力と対応し全出力検証成功、競合jobなしを示す。未取得を意図的に断念する場合は対象と理由を記録し、再取得待ちの解消と区別する。保留/曖昧/壊れた採用ZIPはブロック。確認操作の順序やタブ訪問履歴は条件にしない。
- 既存export_pending/recover_exportを尊重。生成manifestのWork/Catalog namespace/operation/plan/mapping/inputs/omissions/volumesを読み、実測入力hashと採用ID/収録順/巻構成、出力全ZIPのhash/存在・所有を照合。verified=trueだけで信頼しない。既存manifestに証拠が足りなければ互換拡張または再生成。renumberだけの変化は同一実測内容・ID・順序/収録を証明できる場合のみ許容。省略承認は現在の範囲と一致。古い完成品を終了させない。
- preview→明示「終了確定・アーカイブ」→排他下fresh検証→終了receiptとWatchlist CAS反映。生成manifest自体は保存し、別のversioned receipt/journalで参照（Work identity、operation/manifest digest、判断/除外digest、時刻、結果）。Watchlistとreceiptの二資源commitはjournalで復旧可能に。途中失敗/クラッシュで成功扱いしない。繰返しは同一確定ならno-op。手動archive/解除との競合を防ぐ。
- 以前からarchivedの作品は自動的に終了確定済みとしない。既存archiveは除外状態を維持。必要なら解除して独立機能を使用し改めて終了確定。解除後の旧receiptは履歴のみ。終了確定後の完成品移動/削除は通常運用では追跡しない。
受入/テスト: 正常、未取得了承、保留/未解決pending、旧生成/入力再取得/純renumber、scope/順序変更、manifest欠落/改変、output破損/移動、export pending、archive CAS競合/queued開始/中断復旧、旧archive、解除再archive、同名別Work、独立機能利用。BLOCKING-0でPhase 6へ。
