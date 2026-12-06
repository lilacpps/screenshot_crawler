# Runbooks

This directory contains execution runbooks for bounded autonomous engineering work.

## Convention

Use one directory per workstream, then one ordered directory per substantial stage:

```text
runbooks/
  <workstream>/
    README.md
    01-<stage>/
      README.md
    02-<stage>/
      README.md
    03-<stage>/
      README.md
```

Rules:

- A runbook is an execution contract, not a general architecture document.
- Each stage should state starting evidence, objective, role assignment, constraints,
  acceptance criteria, tests/live verification, and exit conditions.
- Later runbooks may rely on earlier recorded evidence, but must identify the exact
  checkpoint they start from.
- Do not rewrite completed stage runbooks into current-state documentation. Current
  implementation truth belongs in `docs/` and `note/`.
- If a stage produces a durable specification or architecture decision, synchronize the
  relevant authority document separately.
- One workstream may end with "no production change required" when evidence does not
  justify implementation.

## Migration policy

Existing runbooks outside this directory do not need to move during an active work item.

Move them later in a dedicated documentation-only change after:

1. active branches depending on the old path are finished or updated;
2. all references in `AGENTS.md`, Codex prompts, and docs are known;
3. the move does not get mixed with production implementation.

This avoids noisy rename diffs and broken instructions during an in-progress investigation.

## Active workstreams

- [BookWalker quota 自動resume / 590秒停止](bookwalker-resume/README.md) —
  通常quota実行での途中巻優先・位置照合・再開ファイル削除による取り直し・reader終了後のZIP化。
  実装・購入済みreader／短縮timer検証済み。実quotaは消費せず、実quota失効は未検証。

- [Piccoma free-only Site Adapter](piccoma-free/README.md) — five-role autonomous
  discovery/capture/direct-batch/E2E implementation contract (planned).
- [花とゆめ＋「無料」「今なら無料」Site Adapter](hanayume-free/README.md) —
  five-phase Discovery → source-faithful Capture → direct Batch → independent E2E contract (planned).

- [Young Animal Web — 無料・待つと無料 Site Adapter](younganimal-adapter/README.md) —
  independent-first implementation runbook: Discovery, original/native capture, free direct Batch, waiting-free and E2E.

- [ComicFUZ anonymous free-only Site Adapter](comicfuz-free/README.md) —
  logged-out public-free Discovery → Catalog → direct Batch → verified ZIP/E2E;
  charge/ticket/medal research and consumption deliberately deferred to a later phase.

- [ComicFUZ 日次チャージ Work Ticket](comicfuz-work-ticket/README.md) —
  00:00 JST 日次リセット（23時間制ではない）、無料/無表示quota/コインpaid分類、
  work単位の安全な1枚消費、通常Batch/Grant-only、実サイトE2Eと独立監査（planned）。

- [花とゆめ＋ Work Ticket](hanayume-work-ticket/README.md) — 作品単位の23h回復、話単位の72h閲覧、direct episode entry、同一ページBatch、grant-only と安全な実サイト検証（planned）。

- [Work-key acquisition scope and cross-site archive ordering](work-key-archive-order/README.md) —
  既存discovery_scopeのCatalog取得担当フラグ同期、archive_orderによる複数key/サイト横断ZIP採番、
  grant-onlyを含むBatchフィルタ、安全な既存ZIP renumber（planned）。

- [Windows GUI — Inventory viewer P0/P1](gui-inventory-p1/README.md) —
  PySide6の閲覧専用Windows管理画面。サイト別/作品別ツリー、実Catalog v7の状態集計、
  話数/取得履歴の詳細、チェック選択。P1終了時にユーザーUIレビューで停止（planned）。

- [Windows GUI — P2 execution + P3 job management](gui-execution-p2-p3/README.md) —
  P1のチェック選択をDiscover/Batch/Grant-onlyへ安全に接続し、site別順次実行、
  事前確認、永続ジョブ履歴、進捗、協調停止・再実行を実装する計画。
  P2安全性レビューをゲートとし、P3完了後にユーザーUIレビューで停止（planned）。

- [Windows GUI — スケジュール実行・実行プリセット](gui-scheduler/README.md) —
  サイト別Batch/Grant-only/Discoveryの定期・即時実行、編集/ON/OFF、共通キュー、
  管理DB移行と安全停止・再起動の段階実装（planned）。

- [Windows GUI — 常設実行モニターとサマリ](gui-live-monitor/README.md) —
  既存GUI上部を維持しつつ、CUI同等のログ逐次表示、スクロール固定、
  Discover/Batch/Grant-onlyの共通サマリ、ジョブ履歴表示の改善を段階実装（planned）。

- [Windows GUI — Watchlist一覧・話数チェックでscope編集](gui-watchlist-scope-editor/README.md) —
  サイト別/作品別のWatchlist編集、完全話数一覧から連続範囲＋個別除外を指定、
  read-only事前プレビュー、Full DiscoveryとScope同期の段階適用（planned）。

- [Watchlist URL一括登録](watchlist-url-registration/README.md) — URL形式自動検証・安全変換、作品名とhuman-readable key/work_key生成、複数URLと同一Workのscope編集、一括保存の段階実装（planned）。

- [ヤンマガWeb 通常無料のみ Site Adapter](yanmaga-free/README.md) —
  初回無料・黄色の無料/チケット・ポイントを対象外にした、Discovery → direct Batch → Viewer → ZIP/E2E の実装契約（planned）。

- [ebookjapan 購入済み限定 Site Adapter](ebookjapan-owned/README.md) —
  作品URLから購入済みの巻のみFull Discovery、owned-only direct Batch、
  原画像A/B/Cの実測・不成立理由を必須とするsource-native Capture研究、
  2作品のE2Eと後工程の明示renumber（planned）。

- [Work単位の完全削除（退避付き）](work-deletion/README.md) —
  複数サイトにまたがる1作品のWatchlist/Catalog完全削除とZIP/status退避、
  read-only preview、強制中断復旧、GUI/CLI、同work_key再登録の段階実装（planned）。

- [Work終了処理 — 巻統合・完成品生成](work-finalization-volume-builder/README.md) —
  work_key単位のGUI、Piccoma巻境界の自動探索・手動補正、既存巻コピーと話ZIP統合、
  Books-finalizedへの検証済み出力（planned）。

- [Work終了処理 — 品質確認・再取得準備・終了確定](work-finalization-completion/README.md) —
  archiveの通常管理除外、独立GUI機能、prepare_recrawl相当の退避/pending変更（取得は通常Batch）、
  既存巻コンパイルとの終了確定・任意元ZIP整理（planned）。

- [Work終了処理 — 巻頭ページ補完](work-finalization-frontmatter/README.md) —
  BOOK☆WALKERの公開書誌による巻紐付け、許諾済みローカル素材、本編画像照合、全巻プレビュー、巻ZIP生成・終了確定との統合（人工fixtureで検証済み）。
