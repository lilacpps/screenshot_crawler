# Work終了処理 — 巻頭ページ補完 Runbook

> 許諾済みローカル素材経路を実装し、人工fixtureで検証済み — 2026-12-06
> 対象: Windows/PySide6、既存work_key単位の巻コンパイル。進捗: [PROGRESS.md](PROGRESS.md)。
> 既存の [巻統合](../work-finalization-volume-builder/README.md) / [終了確定](../work-finalization-completion/README.md) の後続・独立拡張。

## 0. 目的と決定
話ZIPを巻単位に整理したアーカイブに、表紙・表紙裏・中表紙・人物紹介/あらすじ・目次・口絵等を先頭追加する。市販単行本の完全再現は目指さない。既存の本編/宣伝/扉絵はそのまま。巻頭素材の管理、紐付け、準備、画像照合、GUI確認、ZIP統合を今回の範囲とする。BOOK☆WALKERを初期の参照元とし、既存機能を再利用するが、試し読み閲覧と画像保存・再利用の許諾は別。許諾済み素材に限り準備する。許諾の確認をStage 00のgateとし、未確認の場合はローカルの許諾済み画像取り込み経路を使用する。権限制限/DRM/保存制限の回避や有料リソースの消費は行わない。

## 1. 運用フロー
1. 既存巻話対応を確定（Piccoma/はなゆめ/ゼブラック等、既存renumber含む）。実巻番号と収録順序がauthority。
2. BOOK☆WALKERシリーズURL（登録済みなら再利用、なければ手動）から公開巻情報を参照し、実巻番号/版/商品IDを紐付け。曖昧なら人手修正。
3. 各巻の巻頭素材を専用領域に準備（初期上限10論理ページ）。複数作品分の事前準備・巻別再準備・15/20等への増量。
4. 巻の最初の話ZIPの先頭1ページと素材を照合、後続2ページで補強。素材pページ目が本編1ページ目と一致なら1..p-1を候補とする。全巻同じ処理。
5. 全巻の画像プレビューで終端をクリック指定し、必要なら比較画像を拡大。個別/一括確定（0=補完なし、null=未確定）。
6. 既存巻コンパイルで確定済み素材をprepend。既存巻ZIPは無変更コピー。出力を検証して公開。

各処理は独立・永続化・再開可能。GUIは既存Work終了処理/巻コンパイル内で流れを見せるが強制wizardは不要。素材準備だけを複数作品に実施可能。補完OFFは従来どおり。通常のDiscovery/Batch/grant-only/quota/Watchlistの意味は変えない。終了処理からの再取得は起動しない。

## 2. 共通契約
- 単ページ保存を前提。見開き分割/結合は実装しない。左右/上下の余白、欄外の宣伝文、画像サイズ/圧縮の違いを照合時のみ正規化。元画像は加工しない。
- 想定構成は標準4/6ページ、特別ページ2/4枚追加で8/10ページ。素材の初期値は12枚。巻頭10Pの場合は本編11P、3枚連続一致には13枚必要。末尾一致や未検出は不足可能性を表示し、必要なら最大20枚まで明示的に追加準備する。自動増量しない。
- 本編照合が主方式。pHashから始め、全体/明確な余白除去/中央領域を検証。連続一致と候補差、白紙等を考慮し、高確信度でも明示確認必須。先頭話欠落、途中一致、版違い、競合、未検出を無理に確定しない。目次認識・第1巻の基準化・作品横断参照DBは不要。
- 素材は通常のlibrary/crawl outputと分離。候補と確定を分離し、source identity、素材順序/画像hash、比較本編identity/hash、algorithm_versionを持つ。入力変更を検知し古い承認を再利用しない。失敗は旧正常状態を保持。準備済みskip、再実行、明示cleanupを提供。
- 既存volume_builderの厳密なWork/Artifact所有、順序、欠損承認、出力の衝突防止、atomic公開・復旧、終了確定/元ZIP整理の検証契約を維持する。元ZIPを変更しない。完成品への二重追加禁止。
- 管理領域例: output/management/frontmatter/<safe-work-key>/mapping.json と volumeごとのmetadata/ordered images。実pathは既存設定・storage helperに従う。管理JSONは完成品フォルダに置かない。Catalog大規模変更/新DBは不要。機能サービスはmaintenance/volume_builder周辺、サイト固有部分は既存site adapter。CLIは既存慣習に従い、map/prepare/detect/status/cleanupの独立呼び出しを可能にする。

## 3. Authority / 作業方式
AGENTS.mdとdocs/SPEC.md、ARCHITECTURE.md、DISCOVERY_AND_BATCH.md、ACCESS_CONTROL_AND_PACING.md、DECISIONS.md、TEST_STRATEGY.md、CODEX_IMPLEMENTATION_GUIDE.md、GUI_README.md、BOOK_NAMING_RULES.md、note/00_core.md、note/01_bookwalker.md、関連runbook/現行code/testを確認。既存巻コンパイルrunbookの「表紙追加は対象外」は当時の範囲であり、今回のoptional機能として別途明示的に仕様同期する。既存の安全性を緩和しない。

feature branch例 feat/work-finalization-frontmatter。Lead、単一production writer、独立Reviewer。必要時Explorer/Tester。未commit変更を保護し、各Stageでtargeted testsとBLOCKING-0 reviewを完了して次へ。ユーザーの本番DB/ZIP/ジョブは変更しない。人工fixture/許諾済み素材と隔離出力で検証。実サイト利用条件、既存AccessGuardと共有CDP/排他/有界retryを守る。認証情報や実作品画像をGitに保存しない。

## 4. Stage
| Stage | 契約 | Exit |
|---|---|---|
| 00 | [現行契約・素材利用条件](00-contract/README.md) | 現行API、許諾、照合検証と未解決点 |
| 01 | [巻紐付け・素材管理](01-mapping-material/README.md) | 独立準備/再開、版/所有の検証 |
| 02 | [本編照合・GUI確認](02-matching-review/README.md) | 終端候補、全巻プレビュー、明示確定 |
| 03 | [巻ZIP統合・総合評価](03-export-evaluation/README.md) | 既存出力/終了確定との整合、回帰、評価、docs/note |

## 5. 最終受入
実巻の対応、許諾済み素材の準備/保存、10P不足時の拡張、本編照合、全巻プレビュー/終端指定/一括確定、検証済み巻出力を一連で実行できる。購入済み巻のコピー混在、先頭欠落、0/null/stale、入力変更、素材なし、再起動/再実行/失敗、既存出力・終了確定/cleanupの互換性を確認。素材準備が権利上未成立なら、その部分だけをBLOCKEDとし、ローカル経路の完成を全自動取得の成功と偽らない。精度/性能は実測前の仮説（90%正答・100巻60秒程度）として扱う。未確定挿入・二重挿入・元ZIP破損は0件。PROGRESSに各Stageのレビュー、実測、未検証を記録。

対象外: 見開き分割、OCR/LLM、目次類似度・他作品参照DB、GPU、巻末補完、広告削除、本文置換、他サイト素材対応、作品名からのBOOK☆WALKER自動検索、スケジュール連携、完全自動承認。
