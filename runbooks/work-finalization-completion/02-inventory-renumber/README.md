# Phase 2 — 取得状況・採番整理GUI
開始: Phase 0接続/Phase 1除外。Implementerが既存GUI/Inventory接続、Reviewerが独立性を確認。

- 既存終了処理ウィンドウに取得状況・採番整理の独立タブ/操作を追加。work_key固定。InputInventory/既存管理Inventoryを再利用。対象全サイトの取得担当内completed/pending、free/quota/paid/unknown/unavailable、skipped/external、欠損・所有曖昧・重複・担当外、最新Discovery日時と確認できる完全性を表示。未発見の話がないとは保証しない。自動Full/Batchはしない。
- 未取得の取得断念・未収録は明示的な対象選択と承認記録（Work/Source/理由/範囲snapshot）を設ける。単にcompletedへ変えない。新規話/scope変更で再確認。既存巻コンパイルのomissionsと整合させる。
- archive_audit、build_archive_renumber_plan、apply_archive_renumber_plan等の現行APIを確認して流用。改名前後/衝突/不整合のpreview→明示apply。新規採番ロジック、自動renumberは作らない。archive/復旧待ち/競合を尊重。
- 実行後にGUI/巻コンパイル入力を再読込し古いplanを失効。純粋な改名は同一実測hash/identityなら品質判断・境界維持。完成品の収録等が不変かはPhase 5で判定。
受入/テスト: offscreen Qt、複数site/同名別Work、欠損/未取得/外部参照/担当外、scope変化、独立取得確認、単独renumber、衝突/古いpreview/競合/キャンセル、巻コンパイル回帰、archive除外。BLOCKING-0でPhase 3へ。
