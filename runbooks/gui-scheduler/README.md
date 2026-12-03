# Windows GUI — スケジュール実行・実行プリセット

Status: IMPLEMENTED. See [PROGRESS.md](PROGRESS.md) for verification status.
Baseline main: `d1e239b8cda47e54b3d7f3b2bff43420c0280ceb`。実装開始時に最新HEADとの差分を確認する。
本書は実装契約。進捗・検証証拠は [PROGRESS.md](PROGRESS.md) に記録する。

## 1. 目的と範囲

既存のWindows/PySide6 GUIにサイト単位の実行プリセットを登録し、指定した時刻・曜日に自動実行する。
複数の登録を編集・複製・削除し、全体と個別の有効/無効を切替できる。「今すぐ実行」は必須であり、
定期実行をOFFにした場合も同じ設定を手動プリセットとして利用できる。
既存Worker/Planner/Adapter/Batch内部並列処理は再実装しない。手動実行と同じ管理基盤を通る。
GUIが稼働中のみ動作。GUI終了中のdaemon、OSタスク登録、PC起動、cron、依存DAG、作品単位設定、
複数Job同時実行、失敗の自動retryは対象外。

## 2. Authority・既存実装の確認

AGENTS.mdのauthority orderに従う。docs/SPEC.md、ARCHITECTURE.md、DISCOVERY_AND_BATCH.md、
ACCESS_CONTROL_AND_PACING.md、DECISIONS.md、TEST_STRATEGY.md、CODEX_IMPLEMENTATION_GUIDE.md、
GUI_README.md、GUI_INVENTORY.md、note/00_core.md、gui-execution-p2-p3/gui-live-monitorのRunbookを読む。
本書は上位仕様を上書きしない。実装に伴う変更は該当docs/noteと同一変更で同期する。

Baselineで確認した事実:
- management/jobs.py: SCHEMA_VERSION=1、initializeは異なるversionを拒否。jobs/job_tasks/job_events。
  queued_jobsはrequested_at, job_id順。create_jobはwork-deletion admission lock下で管理store登録。
- management/job_controller.py: queue/start_job/start_next/poll/reconcile。controller所有権lease、単一worker、
  未確認live workerによる停止、worker identity、start gateを既に備える。
- gui/main_window.py: _show_execution_previewがJobExecutionRequestとfingerprintを生成。
  _start_executionは登録直後にidleなら直接開始、_poll_jobsは成功後のみ_session_job_idsから開始。
  _ensure_jobsは遅延初期化、既存pollは500ms。_emergency_stopは_session_job_idsをclear。
- gui/jobs_page.py: _resume_selectedがcontroller.start_jobを直接呼ぶ。
- _discovery_busy/_discovery_block_reasonは既存編集guardの基礎だが全maintenance画面を網羅するとは限らない。
  URL登録、Watchlist/Work編集、Catalog修復・移行・履歴分離、作品終了処理、削除、アーカイブ等の全entryを調査。
- management/execution.py: JobExecutionRequestとinputs-v1/v2 fingerprint、allow_quota_access。
  現在の手動操作のResource、Piccoma consent、scope、所有権、readiness等の契約を維持。

## 3. GUIの要求

メイン画面のtoolbarに「スケジュール」。既存レイアウト・実行モニターを維持。
管理画面は非modalで、全体ON/OFF、稼働/停止/安全停止/待機理由、次回の予定日時、未開始件数、
実行中の概要を表示。各行は有効checkbox、名前、時刻(HH:mm)、曜日、action、対象サイト概要、
次回予定、前回の実行時刻・結果、待機状態。行選択で詳細・関連Job/履歴へ遷移。
新規/編集（double click含む）/複製/削除/今すぐ実行/上下移動を提供。
編集は既存IDを維持し、複製は新IDで初期OFF、削除は履歴を保持する（soft delete等）。
設定保存失敗時は保存済みと表示しない。ON/OFFも永続化成功後に反映する。

編集dialogは新規と共通:
- 名前（必須）、24h HH:mm、曜日（毎日shortcut、少なくとも1曜日）、個別ON/OFF。
- Batch Run / Grant-only / Incremental Discovery / Full Discovery。
- 明示的な複数サイト選択または全サイト。対応サイトとResourceはRegistry/Policyから取得、hardcode禁止。
- Grant-onlyはサイト別Resource、全サイト時の既定Resourceは明示的なall（対応Policyに限る）を選択可能。
  全サイト設定では将来の対応サイトを含むこと、Resourceの意味・無料チケット等消費の可能性を明示し同意を保存。
  明示選択サイトのResource廃止・未対応は設定エラー、別Resourceへ暗黙fallbackしない。
  全サイトの非対応サイトは理由を記録して除外。全サイトでも未知の権利・有料購入は許可しない。
- Batch最大取得数/Grant最大試行数はサイトごと、空欄は制限なし。Discoveryには適用しない。
- 対象サイト0、曜日0、不正時刻/limit、未対応action/resourceを拒否。明示選択のサイトに作品が現在ない場合は
  その旨を表示し、後でWatchlist追加されれば対象になる。実行時に候補0ならno-opとして記録。
- 既存Batchの無料チケット使用可能性、Grantの権利消費を保存前・今すぐ実行前に明示する。
  定期実行では保存済みの明示承認範囲のみ。自動発火時に確認dialogを出さない。

## 4. 動作契約

### 設定・予約・Jobを分離

scheduleは時刻付きプリセットであり、shell commandやselected_keysの固定一覧ではない。
時刻到来時は設定snapshot/revision付きのschedule_run予約を作成する。Job開始可能になった時点で
最新Watchlistから対象keyを解決し、既存JobExecutionRequestを生成。予約後の定義変更で実行内容を
勝手に置換しない。定期予約は編集時に取消。今すぐ実行の手動予約は押下時の設定snapshotを維持。
一度生成したJobのrequestはimmutable。Workerによる開始前の最新計画とfingerprint検証は維持する。
明示的な選択サイトだけを対象にし、空集合は決して全サイト/全key扱いしない。
Watchlist.enabledはDiscoveryのみの意味（取得担当acquisition_enabledと混同しない）。
archive、scope、ownership、readiness等は既存の手動実行/Planner/Policyの判定を再利用し、緩和しない。
DiscoveryによるScope Sync、Batchとの連続実行は暗黙に行わない。

### 時刻と順序

日本時間を初期/固定運用timezoneとする（Asia/Tokyo、画面にJST表示、UTCで予定のidentityを永続化）。
OS timezoneが変わっても意図せず時刻を変更しない。Windowsのtimezone実装に必要な依存を確認し、
JSTの固定offsetで足りる場合は標準libraryを使用。時刻の注入可能なClock、純粋な予定計算を使う。
QTimerで約5秒ごとに前回判定から現在までの予定を検出（起動直後・ON・編集時に過去へ遡らない）。
GUIがONかつ稼働中にスリープした場合は復帰当日の未処理分のみ補完、前日以前は実行しない。
前進/後退する時計、同じ分の複数tick、日付/曜日変更を扱う。clock rollbackで既処理の予定を再登録しない。
同一schedule/date-timeの定期予約はDB一意制約。予約時点のsort_orderを保存する。
同時刻は一覧順、その他は受付順（復帰時一括登録は予定時刻順）、手動も同じFIFO。
既に同じscheduleの定期予約が未開始なら新たな定期予約は作らず、抑止した予定も記録。
既に実行中の同scheduleが次の予定を迎えた場合は最大1件の未開始予約を許す。
「今すぐ実行」は全体/個別OFFでも可能、次の定期予定には影響しない。既に同scheduleの予約/Jobが
待機/実行中の場合は明示確認して別manual予約を登録。定期予約の一意制約とは別ID。
定期の重複抑止はmanual予約を定期予約に変換しない。通常の手動選択の状態を変更しない。

### ON/OFF、編集、取消

全体OFFは未開始の定期予約を取消、個別OFFは該当scheduleの未開始定期予約を取消。
設定編集（名前/実行条件/時刻等）と削除も該当未開始定期予約を取消。
単なる一覧並べ替えは未開始の受付順を変更せず、次回同時刻分から適用。
OFF/編集/削除は既に開始したJob・manual予約・通常手動Jobを停止しない。
予約からJobが作成済みだが未開始のケースも同じ取消契約を適用し、既存JobStoreの取消処理と整合させる。
設定変更と予約取消は原子的に行う。ON/再編集後は次の未来時刻だけ発火（同日未来分は対象）。
削除済み定義の履歴を参照できること。未開始予約の個別取消は管理画面から可能。
緊急停止は別の操作であり既存の協調/強制停止を用いる。定期OFFを強制停止と混同しない。

### 異常終了・停止・再起動

既存のfail-stopを弱めない。failed/partial/interrupted/cancelled、supervision_error、未知の消費結果、
未確認worker、緊急停止などでは共通の自動dispatchをlatchで停止し、全体ON設定と区別して表示。
停止理由を保存し、ユーザーの明示「自動実行を再開」でのみ解除（安全条件が成立している場合）。
停止期間の新規定期発火は抑止/記録し、解除後に一括catch-upしない。停止前の未開始予約は保持し、
再開時に条件/経過を表示して確認。失敗Job自身を自動retryしない。手動開始は既存の明示確認・
排他・再計画を通す。停止中の単発手動実行成功でlatchを暗黙解除しない。
GUI通常終了は既存close契約を維持し、未開始定期予約は取消/期限切れとして記録。
GUI crash後、前sessionの未開始予約/Jobを無条件自動開始しない。履歴に「前回セッション/要確認」。
旧queued jobの明示開始は既存契約を保ちつつ共通guardを通す。未確認worker/recovery/unknown consumption
があれば新しい定期実行も停止。安全な通常再起動ではON設定を復元し未来の予定だけ実行。
障害でDBに状態を確定できないときはfail closed（timerから毎tick無条件retryしない）。

## 5. Architecture

management/scheduler.py（純粋な時刻計算、予約/dispatch coordination）、schedule_store.py（設定/履歴）、
execution.py（実行要求共通化）、job_controller.py/jobs.py（既存の受付と監視/DB）、
gui/schedules_page.py / schedule_dialog.py（管理/編集）、main_window.py / jobs_page.py（統合）。
命名は既存構成に合わせ調整可。外部schedulerライブラリ、別worker/daemon、別Jobエンジンは不要。
QTimerはGUI event loopで発火。DBや最新Watchlist読取が重い場合は既存Qt workerのパターンを用い、
UI threadをblockしない。非同期prepare中も二重dispatchしない。結果のrevision/contextを再検証。
共通Dispatcherを唯一の自動開始判断とし、既存Controllerを唯一のworker supervisorとする。
実行履歴/成功件数はJobStore/既存観測のauthorityに従い、scheduler側で推測・重複集計しない。

## 6. 実装フェーズ

- [01 — DB・設定・時刻・予約](01-store-clock/README.md)
- [02 — 実行要求・共通Dispatcher・安全性](02-dispatch/README.md)
- [03 — GUI・即時実行・履歴](03-gui/README.md)
- [04 — 統合検証・運用文書](04-verification/README.md)

Leadは実装前に契約/authority/影響を再確認し、各Stageの検証結果とreviewをPROGRESSに残す。
唯一のproduction writerで進め、独立reviewerをread-onlyで利用可能な場合は活用。
BLOCKING（誤対象、二重起動、権利消費、データ消失、排他破壊）が残れば次Stageに進まない。
実装はfeature branch、既存ユーザー変更を破棄しない。テストは隔離DB、fake Clock/Workerで行い、
実サイト・CDP・チケット消費・課金・本番Catalog/Watchlist/ZIP操作は行わない。
