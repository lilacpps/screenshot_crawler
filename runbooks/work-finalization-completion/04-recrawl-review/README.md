# Phase 4 — 品質確認GUI・再取得準備・取り消し
開始: Phase 3共通Service。Implementerが安全apply/GUI/記録、独立Reviewer/Testerが復旧と通常Batch互換を監査。

- Work単位scan、問題の絞り込み・一括/個別判断、形式別枚数/理由/現在の閲覧条件（Catalog時点）を表示。正常は採用、fallback/想定外/UNKNOWNは現状採用・再取得・保留。UNKNOWNは未検査部分を明示。破損/欠損は現状採用不可。曖昧なArtifactは先に解消。保留は終了確定不可。
- 判断をWork identity/Item/Source/Run/Artifactと実測ZIP SHA-256、policy revisionにbindし保存。毎回scan、同一内容・identity・policyなら承認維持。純改名は維持、再取得/入力変更/範囲・policy変更は再判断。pendingは再取得待ち、未取得の明示断念は別契約。
- 再取得を選んだ行のみpreview→apply。現役ZIPを既存再取得バックアップroot（現行CLI既定output/reimport-backup）へ一意に退避、Artifact locator/state更新、Item pending変更。欠損の場合は存在しないZIPを移動せず、所有証明済みArtifactをmissingにしてpending。Artifactなし/所有不明は個別に解消。兄弟Sourceや他Workへ波及させない。Itemが複数Sourceを持ちstatus変更が他採用物に影響する場合は停止・明示解決。共有path/衝突/危険pathを拒否。
- DB更新は関連行を一transactionで行う。ファイル移動とDBを物理的に同一transactionとはみなさず、操作ID付きjournal、before-state、実測hash、退避先、段階を記録し、失敗時rollbackまたはRECOVERY_REQUIRED。各行または明示バッチの整合境界を固定し、部分成功を隠さない。status JSON/resumeの既存ガードを尊重し、必要な変更は所有を証明し退避/復旧対象に含める。古いpreview、archive、競合job、再取得成功後の旧準備再実行は禁止。
- **準備完了で処理終了。** 通常Batchをユーザーが別途実行。新しいBatch起動/対象指定連携/ジョブ監視/スケジュール/チケット制御は作らない。既存Batchにpendingが認識され、既存条件で取得可能であることを隔離fakeで検証。再検査はユーザー操作。数日経過/部分取得/pending継続を通常状態として扱う。
- 明示取り消し: まだ新規成功取得がない対象だけ、退避ZIPのhash/所有・空き戻し先・before-stateを確認しlocator/status/completed時刻等を復元。新しいZIP/成功Run/Artifactがある、欠損で退避元なし、競合時は停止。取得履歴を消さない。自動復元/新旧自動比較は対象外。準備途中失敗の復旧は別途必須。
受入/テスト: 選択3件だけ、欠損、複数Source、他Work、旧status/resume、部分失敗注入/プロセス中断/復旧、取り消し成功・拒否、古いplan、archive、同時job、通常fake Batch→再scan→部分成功/待ち/判断維持、CLI apply回帰。docs/note同期、独立review後Phase 5へ。
