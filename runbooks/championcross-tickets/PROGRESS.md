# チャンピオンクロス Ticket対応 — Progress

Initialized: 2026-12-18 JST。
Status: **PLANNED / NOT YET IMPLEMENTED — RUNBOOK CREATED**。
Branch: `feat/championcross-tickets`。
Baseline: `main` / `e2562e481f204473d7afc6f4906fbcc5122641d7`。
契約: [README](README.md)、[PHASES](PHASES.md)。

## 現在地

- ユーザーは同一システム・同一方式を前提にした実装案を採用し、branch/runbook作成を依頼。
- branchを作成し、Work→Premium、DB話URL直行、optional gacha、同一Page取得、
  grant-only、失敗時消費保持と段階検証の実行契約を作成。
- Production・tests・通常Catalog・Watchlist・browser/accountは変更していない。
- 現行Championcrossの自動チケット利用・grant-onlyは引き続き未対応。
- P0の実サイト接続確認も未着手。本文保存・チケット・ガチャ操作は0。

## Phase checkpoints

| Phase | 状態 | 証拠 / 次の作業 |
| --- | --- | --- |
| P0 移植差分・非消費確認 | NOT STARTED | 現行移植元とChampioncrossの接続表、隔離環境、unknown整理 |
| P1 Work Ticket | NOT STARTED | policy/entry/guard/consumption、normal/grant-only fixtures |
| P2 Premium / gacha | NOT STARTED | stock resolver、二段階UI、resource pass、gacha fixtures |
| P3 Discovery / Batch | NOT STARTED | active grant更新・direct回帰・authority同期 |
| P4 Live / 最終gate | NOT STARTED | 有界消費、同一Page END/ZIP、Catalog/ledger監査 |

## 既知事実と未確認

| 区分 | 内容 |
| --- | --- |
| USER PREMISE | チケット・ガチャ・Work有無確認はHanayume/Younganimalと同じ |
| CODE OBSERVED | Championcrossはfree/active quota grantのdirect、resource未対応、非GET原則拒否 |
| REFERENCE | YounganimalのWorkは23h cooldown・native expiry、Premiumはfresh stockと15日期限確認 |
| UNKNOWN | Championcrossの正確なcheckout条件、回復値の形、消費前後のnative応答、live E2E |

## 実操作ledger

この作業での実操作はなし。実行時の対象・上限は未設定。
次の実行担当はセッション内の有効な許可を確認し、その範囲をここへ記録する。

| Resource / 操作 | 許可された対象・上限 | 確認済み使用 | 結果不明の操作 |
| --- | --- | --- | --- |
| work_ticket | 未設定 / 今回は非実行 | 0 | 0 |
| premium_ticket | 未設定 / 今回は非実行 | 0 | 0 |
| gacha spin | 未設定 / 今回は非実行 | 0 | 0 |

実行時は各操作にWork/Episode、requested resource、試行時刻、dispatch有無、
消費確認、native期限、stock/coin変化、失敗段階、隔離証拠pathを記録する。
account ID・credentials・raw payload・署名付きURLは残さない。

## Baselineのユーザー変更

- tracked: `crawler.yaml`、`watchlist.yaml`。
- untracked: `.pytest-tmp-c1diag-slots-affected-20261109/`、
  `.tmp-work-reregister-8801edeb20544b25bdaf0f39e310a824/`、
  `.tmp-work-same-identity-erm5xnaw/`。
- 今回は保持。通常設定・通常データを検証先へ暗黙使用しない。

## 検証記録

文書検査: 4ファイルのUTF-8読込、ローカル参照リンク24件、runbookの未実装表示・
末尾空白・code fence整合を確認してPASS。変更対象の `git diff --check` もPASS。
専用検証先 `.tmp/championcross-tickets/` はGit ignore対象であることを確認。
Production test / Integration / Research / Live / full suite / Ruffは、
Markdownのみの変更でproduction/test契約を変更していないため未実行。test skipは該当なし。
実装時は各Phaseの実際のcommand・pass/fail/skip件数・理由・review結果を記録し、
過去の他サイトの件数や観測を本機能の結果へ転記しない。
