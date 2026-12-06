# Stage 03 — 巻コンパイル統合・総合評価

開始点: Stage 02の確定済み素材・reviewデータ、既存のvolume_builder/exportとcompletion契約。Lead/単一Implementer/独立Reviewer。必要時に独立Tester（隔離出力のみ）。

## 統合
- 既存VolumePlanへの最小のoptional extensionとして、work/巻ごとの確定済み素材generation、順序付き画像hash、追加枚数、承認・入力identityを含める。補完OFFなら既存の経路・命名・manifest読み取り互換を維持。対象外の巻コピーはバイト列を完全維持。
- 補完ONの未確定・stale・判定不能・素材不足は明示し、巻別確定/補完なし/対象外を区別。素材なしは明示的なskipを許すが暗黙0は禁止。人手確定済みの1..kページだけを、最初の話より前へ順に追加。本編削除/置換なし。原画像バイトを維持し、既存の巻内連番とファイル形式に従う。
- プレビューはread-only、applyは既存lock/admission/deletion gateを取得し入力snapshot/plan digest/素材hash/承認の有効性を再検証。renumber/再取得/削除/cleanup/別プロセス競合を防ぐ。元ZIP/Watchlist/Catalogを変更しない。
- 既存の作品単位一時フォルダ・全巻検証・公開/退避/復旧journalをそのまま使い、直接完成品へ書かない。再生成は元話ZIPから、既存出力の置換は明示承認。旧完成品へ再度prependしない。ページ順・枚数・member hash/CRC・出力hashを検証し、manifest/plan digestに補完素材の出所と追加枚数を記録。
- 既存finalization manifest schema、旧manifestの読み込み、終了確定receipt、元ZIP整理/再検証との整合性を確認。巻頭素材のhashは入力話ZIPと区別し、元ZIP整理対象にしない。完成品の検証は記録済み出力hash/収録対応で成立し、後の素材削除だけで既存の正しい完成品を破損扱いしない。新しい承認/構成で再出力した場合は旧receiptを現行出力の証明に使わない。終了確定済み/元ZIP整理済みの作品は既存の明示操作・再検証契約を守り、元入力が不足する場合は無理に再生成しない。
- 既存の通常Discovery/Batch/Grant-only/renumber/終了確定は変更しない（必要なmanifest互換対応を除く）。スケジュール統合は対象外。

## 評価・テスト
- 約10作品50巻の許諾済み素材、または人工fixtureで評価。実素材を利用できない場合はその範囲を未検証と記録。画像をGitに登録しない。4/6/8/10P構成、余白・欄外文字、先頭欠落、巻コピー混在を含める。人手の正解と照合し、完全一致率、過剰/不足、要確認、判定不能、低確信度の正答、素材数、修正率を報告。暫定目標: 完全一致90%、高確信度98%、修正10%以下、100巻照合60秒程度（素材準備除外）。少数標本で一般化しない。必須安全条件は未確定挿入0、二重挿入0、入力破損0。精度不足は判定不能/手動経路で利用可能、無理に閾値緩和しない。
- isolated E2E: mapping→素材準備→detect→Qt review→export、OFFの旧経路、巻コピー混在、0/null/stale、10→15、途中で変更、別work衝突、出力失敗/キャンセル/再実行/旧品復元・既存journal回復、旧manifestの終了確定と元ZIP整理、新manifestの終了確定と元ZIP整理、素材cleanup後の完成品検証。入力と他Workのbyte/hashおよびDB/Watchlist不変を検証。実運用データの変更禁止。
- AGENTS.md/TEST_STRATEGYのtargeted→affected→必要なintegration/full/live、ruffを実施。通常BookWalkerのtrial/manual/strict direct/quotaの既存テストを回帰確認し、課金/権利消費・保存制限回避は行わない。実サイトをCIの常時依存にしない。
- docs/SPEC.md、ARCHITECTURE.md、DECISIONS.md、GUI_README.md、関連noteを変更内容に合わせ同期。上位authorityを黙って緩和しない。

## Exit
全必須条件、独立review BLOCKING-0、PROGRESSに変更ファイル・各テスト結果/skip/未実行理由・性能/精度・制約・操作方法を記録。許諾未確認の素材取得経路を「実装済み」と報告しない。ユーザー本番データは無変更。
