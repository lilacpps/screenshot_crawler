# Phase 6 — 元ZIP整理（任意、独立操作）
開始: Phase 5の検証済み終了receipt。Implementerが安全整理/復旧、独立Reviewer/Testerがデータ保全を監査。

- 初期は保持。終了確定済みで現在もarchive状態のWorkについて、整理previewを作る。完成品の現位置（移動済みなら明示指定）と全出力hashを再検証。receipt/生成manifestの入力収録対応と現役Artifact/実測hash/所有を照合。収録証明できない入力、過去再取得backup、担当外、別冊等の未収録、他Work共有、外部参照の曖昧性、未知ファイルは自動整理しない。作品フォルダglob削除禁止。既存の安全なstatus直接参照を利用し、対応が証明できたstatusのみ対象。完成品は決して変更/削除しない。
- GUIに対象件数・容量・ZIP/status・移動先・除外理由、保持/退避/削除を提示。まず退避を実装。output/trash/finalization/<operation-id> 等の一意なrootへ元相対配置を維持、Artifact locator更新・present、Item completed維持。退避先と入力のfilesystem差は安全な実装がないなら拒否。削除は別の強い明示確認、再検証、既知所有の退避済みファイルを対象とする方式を優先。Artifact.state=deleted、取得履歴を維持。無断でごみ箱やバックアップを掃除しない。
- preview→applyでarchive/receipt/現在の完成品/対象hash/identity/競合を再確認。既存deletionの安全設計/lock/admission/backup/journalを参照、Work削除serviceそのものは呼ばない。ファイル・DB更新の段階を記録しrollback/復旧可。永久削除済みのbytesは復元不能なので成功前の不可逆段階を明示、退避完了後の別操作とし、削除途中の状態を正確に記録して再開可能にする。元ZIPが手動で既にない場合は通常検査では無視、明示整理では「既にない」と表示して無断pending化しない。
- 退避復元は明示操作、hash/所有/空き戻し先/新規取得なしを確認。archive解除そのものでは戻さない。完成品を移動して検証できない場合は整理禁止。既存Work deletionとの相互作用を確認し、完成品を削除しない契約を維持。
受入/テスト: 保持default、退避/復元、明示永久削除、複数site、未収録/履歴/共有/同名別Work、status誤紐付け、元ZIP手動欠損、完成品移動/破損、古いreceipt、archive解除、衝突、symlink/reparse/path外、容量/permission、途中異常/再開/復旧、他Work・完成品・Watchlist・取得履歴不変。BLOCKING-0でPhase 7へ。
