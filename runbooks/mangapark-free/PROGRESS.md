# マンガPark Free-only Site Adapter — Progress

Initialized: 2026-12-05 JST  
Status: **PLANNED / NOT YET IMPLEMENTED**  
Site key: `mangapark`  
Planned implementation branch: `feat/mangapark-free`  
Authority: [README.md](README.md), subordinate to AGENTS.md and repository design documents.

## Confirmed scope / user evidence

- User sample: https://manga-park.com/title/31705
- USER-REPORTED: Free表記の話はfree。それ以外は対象話の日付あり=quota、日付なし=paid。完全な正規rowに対してFree優先。読み込み失敗/未知はunknownまたは不完全Discoveryとして扱う。
- USER-REPORTED (2026-12-05): Web版でも実際にチケットを利用できる。以前のFAQに基づくFREEコインのアプリ限定説明からWebチケット利用不能と結論しない。FREEコインとの関係、resourceの種類、回復/消費/期限等は未確認。
- Scope: 全公開一覧のDiscovery・Catalog、free-only direct Viewer/Batch、CLI/GUI URL登録とpreview/exclusion。quotaは分類のみ。チケット消費・残量/回復・grant-only・有料/既存レンタル利用は別実装。
- 現行DOM/話ID・全件性・Viewer・保存許諾は今回のrunbook作成では実測していない。合成/自作fixtureを標準とし、保存の許諾が確認できないlive captureは行わない。

## Checkpoints

| Phase | Status | Evidence / remaining work |
| --- | --- | --- |
| 01 Site Probe | NOT STARTED | Row identity、Free/日付の正確な構造、一覧完了、free entry、Viewer、許諾範囲 |
| 02 Discovery / Catalog | NOT STARTED | URL / access / ID / position / full・incremental / scope |
| 03 Viewer / Capture | NOT STARTED | 正規free entry、ページ順・本文・END、許可された保存 |
| 04 Free-only Batch | NOT STARTED | Policy・registry・標準Batch・非free除外 |
| 05 URL registration / GUI | NOT STARTED | URL登録、preview/exclusion/save |
| 06 E2E / review | NOT STARTED | 隔離E2E、独立audit、回帰、最終review |

## Baseline / handoff

- Planning reference: main `3380450d024762b76481736f555e6ab906f0c443` (2026-12-05に確認)。実装開始時は最新mainを取得し、実際のHEADを記録する。
- Reference: [Championcross free-only runbook](../championcross-free/README.md)、[ComicFUZ free-only runbook](../comicfuz-free/README.md)、[Yanmaga free-only runbook](../yanmaga-free/README.md)、[HERO'S WEB free-only runbook](../herosweb-free/README.md)。
- 初期runbookのみ作成。production code変更、実サイトprobe、テスト、チケット操作はいずれも未実施。
- Phase 01でOBSERVED / USER-REPORTED / INFERRED / UNKNOWNを分離し、各phaseでactual revision、変更範囲、テストコマンドと結果、Reviewer gate、再開点を追記する。
- Webチケットの実装は本runbookから分離。将来調査すべき事項（種類、利用条件、回復時刻、残量/消費確認、閲覧期限、アカウント差）を残す。今回のfree-only完了を妨げない。
