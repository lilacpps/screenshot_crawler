# Stage 03 — スケジュールGUI・今すぐ実行・履歴

開始: Stage02の疑似Worker統合テストとreview済みcheckpoint。
目的: rootの全GUI機能を使える状態にし、既存実行モニターに統合。
LeadがUXと受け入れ確認、Implementerが変更、Reviewerは誤操作・停止・履歴の整合を確認。

- toolbarから非modal管理画面。全体ON/OFF、行checkbox、追加/編集/double click/複製/削除/
  上下移動/今すぐ実行/未開始予約取消、次回・前回・待機・停止理由。列sortと実行順の混同防止
  （実行順の変更は専用操作）。非表示中もSchedulerは動く。画面の閉じるとGUI終了を区別。
- editor dialogは同一validator使用。サイト/Resourceの対応状態を表示、既存共通/サイト別Resourceの
  選択ロジックを流用可能なら流用。保存するまで有効化しない。複製は初期OFF。権利消費の明示承認。
- 今すぐ実行は選択scheduleの保存済みsnapshotを使う。全体・個別OFFでも有効。
  未保存編集を暗黙採用しない。同schedule待機/実行中は重複確認、予定時刻を変更しない。
  手動選択・現在のcheckbox・Grant Resource/limitの通常操作設定を変更しない。
- QTimer約5秒で予定判定、既存500ms監視を活用。GUI起動時、ON時にlease取得・reconcile。
  定期時刻到来はdialogなし。全体OFFでも既存手動実行を阻害しない。
  スケジュール画面を開いたことだけで停止しない。終了時timerを停止、close取消時の復帰を確認。
- job history/monitorで起動元（通常手動・プリセット手動・定期）、schedule名/ID、予定日時、
  実開始/遅延、設定snapshotを参照できる。Job行がないskip/cancelもschedule履歴に表示。
  「前回結果」は関連Job状態をそのまま示し、no_candidates/skip/取消/unknownを成功件数と混同しない。
  削除済みscheduleも履歴を保持。過去の通常Jobには起動元不明/手動相当とし推測でscheduleを付与しない。
- 自動実行保留は全体ON/OFFと別表示。「自動実行を再開」、該当Job詳細、待機取消。controller ownership/
  DB不正/未確認worker等の解除不能理由は明示。保存・開始の失敗は成功表示しない。

## テスト/exit
Qt offscreen integration: toolbar導線、CRUD・全設定編集・複製OFF・順序、毎日/曜日・時刻validation、
サイト/Resource動的表示、再起動設定保持、ON/OFF時待機取消、即時実行OFF/重複confirm、
履歴snapshot、次回/前回/停止理由、maintenance modal中にtimer発火しても開始なし、
通常終了/close取消、UI表示例外に起因する二重起動なし。既存GUI操作/モニターの回帰を確認。
隔離データでスクリーンショット（管理画面・編集・実行待ち・安全停止・履歴）を作成。
Windows実機未検証なら明示する。PROGRESSにreview結果を記録。
