# Stage 02 — 実行要求共通化・Dispatcher・排他

開始: Stage01のmigration/予約テスト合格とreviewをPROGRESSで確認。
目的: 手動・定期・即時プリセットが単一の実行開始経路を通り、予約とJobが安全に結びつく。
Lead/Implementer/独立Reviewer（利用可能なら）。重点: 二重消費、誤環境/誤key、排他、未知結果。

## 実装契約
1. main_window._show_execution_previewのrequest buildをQt非依存の共通factoryに抽出。
   手動選択、サイト展開を分離。既存registry/snapshot/serviceで最新Watchlistを読取り、
   正確な管理keyのみを渡す。対象サイト動的展開、0候補の明示no-op、unsupported resourceの停止。
   snapshot path/revision/context、現在のSite Policy、Discovery capability、limit、inputs-v1/v2、
   Piccoma consent等を既存契約で生成。新たな権利消費許可やpaid購入/アクセス制御回避を導入しない。
   登録承認時点のaction/Resourceを越える実行要求は作らない。
2. 共通Dispatcherの受付/開始条件を定義。現sessionの通常手動queued Jobとschedule_runsのwaitingを
   一つの順序に統合（永続受付時刻＋決定的tie-breaker、同時刻は予約時のsort_order）。
   新規手動Job直start、成功時だけのqueue advance、JobsPageの直接startを整理。
   手動、Retry as new、Watchlist保存後Full、JobsPage明示開始、今すぐ実行を共通admissionへ接続。
   明示開始は既存の履歴再開操作として区別し、通常FIFOを意図せず追い越さない。
   idleかつguard解放時にperiodic dispatchする（Job終了イベントだけに依存しない）。
   passive monitorの例外が監視・dispatchを妨げない。preparing/inflightフラグで再入防止。
3. schedule_runを最新環境で解決→Job作成→run.job_id関連付けを同一SQLite transactionで行う。
   JobStoreの既存create_jobのlock/register/task作成を再利用し、必要なinternal transaction APIのみ追加。
   unique run/job associationでcrash後再登録を防止。FS log directory作成はDB transactionと別資源なので
   crash時の孤立dirを安全に扱い、DB commit不明時は再取得・再送せず照合する。
   worker launchはcommit後。作成済み未開始Jobの取消/held処理、JobStore request_cancelとの整合を確認。
   同じ予約から2つのJobを作らない。既存request/event fingerprintにscheduler metadataを不用意に混ぜない。
4. 共通start guardをMainWindowの既存guardを基礎に整理。loading/stale/path mismatch、
   Watchlist/Work editor dirty/busy、URL登録、Catalog修復・migration・history分離、
   archive/deletion/finalization（modal nested event loop含む）、終了処理、controller ownership、
   worker identity/supervision_errorを調査し網羅。必要なmaintenance dialogが開いている間は保守的に待機。
   逆方向（Job実行中にmaintenanceを開始する）も既存guardを保持。
   外部CLIとのCatalog job_lock、work_deletion_admission_lock、gate、start gateを保持。
   外部lockが確実に一時競合と判明する場合は待機、Worker開始失敗ならfail-stop。
   lockを削除・強制解除しない。別Catalogで同一管理DBの誤実行禁止。
5. Workerの異常中断・終了未確認、準備・開始・監視・DBのエラーで永続pause。
   監視下で終了したJobのfailed/partial/cancelledと候補の消費結果不明は履歴に残し、後続予約を継続する。
   安全停止は現在のWorkerへの協調停止要求。終了を確認したら後続予約の開始を継続する。
   controller.reconcileを起動時に実行。旧session queuedは明示確認なしで開始しない。
   自動実行保留の解除は明示操作のみ。解除時に旧予約、理由を提示し、未開始分の取消選択を許す。
   確認済みの単発手動操作は既存の再計画・安全guardの範囲で可、pauseは解除しない。
   稼働中に全体OFF/個別OFF/編集/削除されてもactive workerは止めない。
6. 既存Batch/Grant/Discovery、CLI、内部ブラウザ並列、Planner/adapterに機能変更を入れない。
   Jobの履歴とログは既存authority。実チケット消費確認の成功推定や自動retry禁止。

## テスト/exit
fake worker / temp paths: manual→定期→manualのFIFO、同時刻一覧順、busy中に到来、
先行完了後に編集guardが残り後で解除、idle時初回、空選択、Watchlist追加/削除/アーカイブ/
scope変更、disabled discoveryとacquisitionの区別、全サイト対応追加/unsupported resource、
誤環境拒否、既存fingerprint/consent parity。admit前後のcrash、DB commit不明、重複tick、
Job作成済み未開始のOFF/編集、異常終了の各状態、安全停止と正常完了の競合、restart old queue、
orphan worker、外部lock、maintenance modal、監視例外でも二重startなし。
JobController/JobStore/ExecutionWorker/CLI既存テストの影響範囲を実行し、reviewでBLOCKING 0。
