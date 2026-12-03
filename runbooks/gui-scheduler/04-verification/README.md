# Stage 04 — 統合検証・運用文書

開始: Stage01–03の受け入れ条件・reviewをすべて確認。
目的: 既存運用を維持したまま一連の定期/手動操作が成立し、障害時に安全停止する。
Leadが最終契約照合、Implementerが修正・docs/note同期、独立Reviewerは全体diffと安全性を確認。

## E2E（隔離環境）
- v1管理DB→v2移行、既存履歴参照。プリセットを複数登録し、時間変更、複製、個別/全体OFF、
  今すぐ実行、同時刻順序、手動中の待機、待機中のWatchlist変更、編集guard解除後のdispatch。
- 全体OFFで未開始定期取消、手動維持、active継続。個別OFF/編集/削除で対象分だけ取消。
  GUI再起動後のON/OFF保持・過去予定の遡及なし・旧queued自動再開なし。
- スリープ復帰相当、時計変更、日付/曜日、同一slot重複、crash前後、DB不可、
  未確認worker、停止/再開、前Job異常終了、実行履歴の根拠を確認。
- 外部CLI/maintenanceとの排他、catalog identity、全サイト/明示サイト/Resource、
  既存手動選択、Scope/ownership/consent、Batch内部並列処理に回帰がない。
- 実行は全てsynthetic worker、temp Catalog/Watchlist/管理DB/出力。実サイトアクセス、
  実チケット/購入/権利消費、実データの変更は禁止。

## 品質ゲート
docs/TEST_STRATEGY.mdに従いtargeted→affected→Qt integration→shared/large changeとしてfull suiteを
実行（環境上不可能なら範囲・理由・残リスク記録）。ruff check src tests、git diff --check。
Windows GUI実機の操作とタイマー確認が可能なら実施、不可ならoffscreenとの差を明示。
データ消失・二重実行・誤環境・誤対象・消費不明からの自動再開はBLOCKING。
レビューで指摘されたBLOCKINGは解消/再レビューしてから完了。

## Docs・成果
docs/GUI_README.md: 起動中のみ、操作方法、時間JST、スリープ/再起動、ON/OFF、即時、編集、
待機/取消、安全停止/再開、管理DB migrationとbackup、旧版GUI非互換、実行環境binding。
docs/GUI_INVENTORY.md、ARCHITECTURE.md、必要な上位仕様、note/00_core.mdのPLANNED記載を
実装済みの実態へ同期。既存運用契約を暗黙変更しない。PROGRESSに実装HEAD・変更ファイル・
test command/results・skips・未実行理由・review・スクリーンショット・制約・残課題を記録。
このStageで終了し、daemon/OS連携や新規adapter実装へ進まない。
