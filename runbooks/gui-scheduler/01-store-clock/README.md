# Stage 01 — 設定永続化・時刻判定・予約

開始: root READMEの契約、baselineコード、上位authorityを確認し、PROGRESSに実装開始HEADを記録。
目的: Qt非依存で設定を編集し、予定を決定し、重複しない永続予約を作れる状態。
Leadが設計・migration compatibilityを決定、Implementerが変更、Reviewerはデータ消失・重複を重点確認。

## 実装契約
- 既存management.sqliteをv1→v2へmigration。新規DBもv2。既存jobs/tasks/events/logsを保持し、
  migration前にSQLite backup APIで一意のバックアップを作り、所有権lease取得・実行中workerなしを確認。
  migrationは単一transaction、version更新は最後。再実行可能、失敗rollback、未知version拒否。
  work deletion等の管理DB reader、schema-version参照箇所、readonly tools、旧DB検査を横断調査し、
  v1/v2互換readが必要な箇所を更新する。旧GUIとの混在運用不可を文書化。DB破損時は自動初期化禁止。
- scheduler_settings: context binding、全体enabled（新規既定OFF）、安全停止latch/reason、
  更新日時等。正規化済Catalog/Watchlist/runtime/env/output/library/metrics等の実行環境を明示的にbind。
  runtime/CDP秘密値を保存しない。path切替/不一致/未ロード状態で自動実行しない。
  別環境へ設定を暗黙適用しない。再bindが必要なら明示確認と未開始取消。1管理DBにつき1設定環境で十分。
- schedules: UUID、name、enabled、HH:mm、weekday集合(0=月)、action、site_selection、site IDs、
  resources_by_site/default_resource、limit、sort_order、revision、consent契約、created/updated/deleted。
  soft delete等で履歴を保持。JSON fieldはstrict validation。UIとStoreで共通validator。
- schedule_runs: UUID、schedule_id、trigger_type(scheduled/manual)、scheduled_at(定期のみ必須)、
  requested_at、session identity、immutable config snapshot、sort order/受付順、job_id、予約state/reason。
  予定identityのUTC正規化、partial unique index(schedule_id,scheduled_at) where scheduled。
  job_id unique（NULL可）。消費・取得結果は関連Jobを参照。予約stateはwaiting/admitted/cancelled/
  skipped/heldなど必要最小限。実行開始・終了時刻は関連Jobから得る。
- 同一予定のclaim、未開始重複抑止の記録、設定更新/取消はtransaction。予定時刻が同じでも
  手動は別ID。二重clickや複数timerの再入も防止。
- clock serviceはJSTの予定をUTCへ変換、next_dueとdue_betweenを算出。前回判定/有効化/編集/
  起動時刻の境界を定義（start exclusive, end inclusive等）。時計後退でcursorを不正に進めず、
  既処理identityはDBで拒否。停止・OFF期間の遡及禁止。当日分限定catch-up。
- 保存・編集・取消・reorder・duplicate・soft delete、履歴検索をQt非依存で提供。
  全体OFF/個別OFF/編集/削除は未開始定期分のみ取消（admitted未開始JobもStage02で同じtransactionに統合）。

## テスト/exit
temp v1 DBに既存Job/task/event/ログ参照を作り migration後一致、backup復元可能、v2再open、新規v2、
未知version、失敗注入rollback、並行初期化/lease、削除gate reader互換。
CRUD、revision、複製OFF、取消のmanual/定期区別、削除履歴、unique constraint、DB失敗時のatomicity。
fake clockで同一分複数tick、曜日/日付、同日未来への変更、過去への変更、全体/個別OFF→ON、
起動、同日sleep、日跨ぎsleep、時計後退/前進、同時刻、同schedule待機抑止、次回表示を確認。
Qt不要のunit testsで完了し、reviewと結果をPROGRESSへ。次Stageはこの証拠から開始。
