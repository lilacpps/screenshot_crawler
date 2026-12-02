# チャンピオンクロス — Free-only Site Adapter Runbook

**Status: IMPLEMENTED / SYNTHETIC E2E VERIFIED (2026-12-02)**. Live verification limits are recorded in [PROGRESS.md](PROGRESS.md).
Site key: `championcross`  
Implementation branch: `feat/championcross-free` (着手時の最新 `main` から作成。自動マージしない)  
Progress / evidence: [PROGRESS.md](PROGRESS.md)

## 1. 目的・スコープ

既存の screenshot_crawler にチャンピオンクロス用の独立した Site Adapter を追加し、次の標準経路を一通り完成させる。

```text
Watchlist / GUI URL登録・プレビュー
  → Full / Incremental Discovery
  → Catalog
  → Batch Plan / Batch Run (free / direct)
  → Viewer / Runner
  → Manifest / ZIP / Catalog status
```

- 今回の実行対象は、権利消費や購入なしで直接閲覧可能な無料話のみ。コンテンツの自動取得・保存は権利者・サービスの許諾範囲内に限る。
- Discovery は無料話に絞らず、公開されている作品の全話一覧と、根拠のある free / quota / paid / unknown を扱う。
- 「待つと無料」「すぐ無料チケット」「コイン」等は状態の識別のみ。チケット消費、チャージ、回復管理、レンタル・購入・ログイン操作、既存レンタル利用、grant-only は今回実装しない。
- 既存 Catalog schema、Core/Runner/Batch の契約を維持。Comici 系の大規模共通化、他サイトの動作変更は行わない。
- 許諾範囲が不明な場合、合成/自作テスト素材とローカル fixture で機能検証する。実サイトでの自動保存は実施せず、live E2E を NOT VERIFIED / BLOCKED として記録する。無料閲覧と保存の許諾は別であり、DRM・アクセス制御の回避は禁止。

## 2. 権威文書・参照実装

着手時に `AGENTS.md` の authority order と Browser Session policy を確認し、以下を読む。runbook は上位仕様を上書きしない。

- `docs/SPEC.md`, `docs/ARCHITECTURE.md`, `docs/DISCOVERY_AND_BATCH.md`, `docs/ACCESS_CONTROL_AND_PACING.md`, `docs/DECISIONS.md`
- `docs/CAPTURE_STRATEGY.md`, `docs/SITE_ADAPTER_GUIDE.md`, `docs/TEST_STRATEGY.md`
- `docs/CODEX_IMPLEMENTATION_GUIDE.md`, `docs/MULTI_AGENT_SITE_ADAPTER_WORKFLOW.md`

最新 main の以下を主に参照する（古い research branch ではなく実コード・テストを優先）。

| 領域 | 主な参照先 |
| --- | --- |
| 全体構成・無料話対応の進め方 | [herosweb-free](../herosweb-free/README.md), [PROGRESS](../herosweb-free/PROGRESS.md) |
| 作品・話の識別、一覧、登録 | `site_adapters/herosweb/discovery.py`, `site_adapters/younganimal/discovery.py`, `site_adapters/hanayume/discovery.py` |
| Viewer / 状態遷移 / 本文判定 | 上記3サイトの `adapter.py`, `access.py`, site README |
| 許可された画像の品質・ページ順 | 既存 capture 方針、Hanayume / Younganimal / HERO'S WEB のテスト |
| Batch | `site_policies/herosweb.py` と初期 free-only runbook、Hanayume / Younganimal の direct entry |
| CLI / GUI | `src/screenshot_crawler/cli.py`, `registration/resolver.py`, `registration/draft.py`, 関連 GUI/registry テスト、`crawler.yaml` |
| 現行サイト知識 | `note/10_hanayume.md`, `note/11_younganimal.md`, `note/16_herosweb.md` |

表中 site_adapters / site_policies / registration は `src/screenshot_crawler/` 配下。

**重要:** 現行 HERO'S WEB の policy は既に有効期限内の quota rental を direct 対象に含める。今回の Championcross は初期 free-only 契約を採用するため、その条件や resource/pass 実装をコピーしない。Comici 系の DOM、寸法、アクセスラベル、ページ順、ホストをそのまま移植してよいとは限らない。

## 3. 初期サンプル・既知と未知

ユーザー指定の作品:
https://championcross.jp/series/e1aa05ff39ede

Comici 系のシステムであることを作業仮説とし、既存サイトとの差分を確認する。

| 項目 | 初期情報 / 仮説 | Phase 01 で確認すること |
| --- | --- | --- |
| 作品URL | 指定の /series/e1aa05ff39ede | canonical URL、work ID、作品タイトル |
| 話URL | /episodes/<id> の可能性 | 実際のリンク形式と work への対応 |
| 一覧 | range / loader の可能性 | 初期件数、全件数、追加範囲、順序、終端 |
| access | 無料 / 待つと無料 / すぐ無料 / コイン等 | row 単位の正確な意味、混在、状態変更 |
| Viewer | Comici 系の可能性 | 正常閲覧時の本文・空白・見開き・広告・終了、利用許諾範囲 |
| 保存 | 未確認 | 許可された素材と方式のみ |

現時点では Playwright/CDP による実サイトの最新 DOM、一覧の完全性、Viewer の詳細、保存許諾は未確認。URL 形式・selector・ID の文字数・アクセスラベルの対応は実測前に production 契約へ固定しない。必要に応じ第二作品を少数選び、未観測の状態を成功扱いしない。

## 4. 共通契約

### 4.1 Access

| access_mode | 判定根拠 | Batch |
| --- | --- | --- |
| free | 対象の exact row と現在の正当な直接閲覧権限が一致し、新たな権利消費・購入が不要 | available の場合のみ direct |
| quota | 待つと無料、チケット等の限定権利であることが確認できる | skip |
| paid | 購入・コインのみで閲覧できることが確認できる | skip |
| unknown | 根拠欠落、相反、未観測のラベル、状態不明 | skip |

- 「今なら無料」等はラベルだけで決めず、直接非消費の意味が確認できたときのみ free とする。部分一致で「待つと無料」を free にしない。
- レンタル中・購入済み・既存 grant による閲覧可能状態は free に昇格させない。既存の access_mode と既存契約に沿う authoritative metadata を維持し、不明なら unknown。期限の推測、resource の取得/更新、権利操作はしない。
- free の判定は Discovery と実際の Viewer entry の双方で対象 identity と現在の閲覧可否を確認する。Catalog の過去判定だけで権利を保証しない。
- 現在のアクセスが不明、異なる話への遷移、権利消費の確認、login、pay gate 等に遭遇したら fail closed。暗黙の ticket fallback は禁止。
- 無料話が0件の作品でも、完全な一覧であれば Discovery 成功、Batch candidate 0 が正常。

### 4.2 Discovery integrity

- canonical HTTPS host/path と work/episode identity を確認。許可されない host/port、credentials、redirect、異なる作品は拒否。クエリや末尾 slash の扱いは観測と既存 URL 契約に従う。
- 作品タイトル・話タイトル・外部 ID・元の表示順/position を保持する。同名話、分割話、特別編をタイトルだけで dedupe/merge しない。
- 実測に基づく全件一覧方式を選び、範囲の重複/欠落、件数不一致、繰返し、作品違い、終端不明を検出する。Full/Incremental とも一覧を検証してから records を返す。不完全な一覧を完全な inventory として扱わない。
- 途中失敗では既存 Source を unavailable に誤変更しない。Catalog write は DiscoveryService に委ねる。既存 scope、incremental、完全一覧 preview/exclusion replay、手動タイトル保護の契約を維持。
- unavailable と quota/paid は別概念。サイト横断 Item の自動 merge や Hanayume 固有の ID 移行推測を追加しない。

### 4.3 Viewer / Capture

- 既存の Browser Session/CDP・Playwright Page/Locator・Runner 契約を使用し、Adapter 内から browser launch、connect、profile/endpoint 選択をしない。
- 既存の公開された通常操作で閲覧可能な本文を対象に、先頭への移動、単ページ/見開き、読書順、本文の安定、広告/先頭空白/終端除外、END/NEXT_CONTENT を観測とテストで確認する。
- 取得・保存が明示的に許される素材については `docs/CAPTURE_STRATEGY.md` の品質方針を守る。正当に提供された元画像の形式を維持できる場合はそのまま、許可された元解像度画素は lossless WebP または PNG、対応する正当な描画内容は PNG、最後に許可された本文範囲の screenshot を候補とする。
- 既存方式で必要品質を満たせるなら追加の画像形式研究は不要。アクセス制御やコンテンツ保護を解除する処理、スクランブル/暗号化の回避、非公開取得経路の探索・利用を追加しない。
- ページ順、本文ページ数、安定した描画、解像度、UI/広告混入なしを検証。source-native と rendered の provenance を正確に記録し、証明できない元解像度/原画像は主張しない。
- 終端不明、同一ページの繰返し、不完全 spread、別 episode への遷移、max_pages 超過などを成功として pack しない。既存の終了・重複・再試行ガードを維持。

### 4.4 Site Policy / Batch

`ChampioncrossSitePolicy` は `site = "championcross"`。既存 catalog ordering を用いる。

- available=true かつ access_mode=free のみ既存 `PolicyDecision(True, "direct", "free")` 相当。
- quota / paid / unknown / owned / rental / grant / unavailable / 未知 mode は不適格。active grant でも free-only 対象にはしない。
- resource inventory/consume/cooldown/strategy/pass/grant-only を新設しない。既存 API の診断情報は契約に従う。
- Catalog-selected Batch は、サイトの非消費 direct entry が実証された場合に限り、canonical episode URL への直接入場を基本とする。fresh identity/access proof を満たせない場合のみ site-local の読取専用 preflight を採用。手動 crawl は fresh preflight を行う。
- Planner / Executor / Runner / Packager / progress / resume / manifest / ZIP / Catalog status は既存共通経路を利用する。
- 成功時のみ既存契約に従って completed / Artifact 更新。失敗・中断は pending 等の既存状態に従い、再実行で完了済みは除外されることを確認。fatal access stop 後に後続 candidate を開かない。

## 5. 実装範囲

想定する新規ファイル（Phase 01 の証拠に応じ最小限に調整）:

```text
src/screenshot_crawler/
  site_adapters/championcross/
    __init__.py
    discovery.py
    adapter.py
    access.py
    native_capture.py  # 許可された取得方法で必要な場合のみ
    README.md
  site_policies/championcross.py
tests/
  unit/test_championcross_*.py
  integration/test_championcross_*_browser.py
note/<nn>_championcross.md
```

- 既存 `cli.py` の manual Viewer / Batch Viewer / Discovery / Batch Policy registry（着手時の実際の registry 名を確認）、必要な `__init__.py`、`crawler.yaml` の site-local runtime settings を更新。
- GUI URL 自動判定、site selection、watchlist URL リスト追加、complete-list preview、exclusion scope、save の既存 extension points を利用。対応を確認してから preview 対応サイトに加える。未実装機能を GUI に表示しない。
- 通常の watchlist.yaml、catalog.sqlite、library、Chrome 設定・他サイト固有コードは変更しない。
- Core/Runner/Batch へ site 名の if 分岐を追加しない。共有 schema、shared access policy、browser profile の変更が本当に必要なら、根拠と最小案を Lead が明示しレビューする。今回の依頼範囲を無断で拡張しない。
- 既にある小さな共通 helper は利用可能。新規 Comici 共通 base や抽象化、複数既存 adapter の refactor を前提にしない。

## 6. Phase 契約

各 Phase で目的、証拠、変更範囲、テスト結果、残件を PROGRESS に記録する。material diff は独立 Reviewer による BLOCKING 0 を通過してから進む。未知が残った場合は安全な範囲を進め、不明な機能は追加調査または未対応として記録する。

### Phase 01 — Site Probe / 契約確定

**作業:** 指定作品について、許可された通常の公開情報・閲覧手段から canonical identity、全話一覧構造、ラベルと access の意味、無料閲覧の入口/Viewer 状態を確認。第二作品が適切に利用できる場合は最小限比較する。許諾の範囲を確認し、不明ならローカル fixture に切り替える。HTML/画像など実コンテンツ、Cookie、署名付き URL、トークンはコミットしない。

**成果物:** PROGRESS に OBSERVED / INFERRED / UNKNOWN、URL family、listing completeness の根拠、分類表、Viewer の supported states、許諾/検証範囲を記録。

**Gate:** 推測の selector / access semantics が production に入らない。証拠不足の区分は unknown、保存許諾未確認の live capture は行わない。レビュー後、確定部分から Phase 02 以降へ進む。

### Phase 02 — Discovery / Catalog

**作業:** strict URL parse と作品解決、全件列挙、access 分類、title/position/external ID、full/incremental、既存 DiscoveryService 連携を実装。完全一覧 proof を既存 preview/scope interface へ供給する。

**テスト:** valid/invalid URL、cross-work/host、複数範囲、欠落/重複、件数不一致、タイムアウト/429/challenge、同名・分割話、label conflict、各 access mode、free 0件、full/incremental の整合。synthetic Catalog で失敗時に既存 Source を unavailable にしないこと、手動タイトル等を壊さないことを確認。

**Gate:** ローカル fixture で完全な一覧・順序・分類・Catalog 反映、失敗時安全性が確認できる。許可された live metadata 確認が可能なら表示総数/位置/ID を照合し、未実施なら明記。

### Phase 03 — Viewer / Capture

**作業:** 正当な free entry、現在の対象 episode/work identity、通常のページ移動、描画安定、body/非body、読書順、END と NEXT_CONTENT を扱う。保存可能な素材に限定し品質優先方針と既存 Manifest metadata を実装する。

**テスト:** 合成/自作 fixture で単ページ、見開き、先頭空白、広告、最終本文と END、初回以外の読書位置、遅い描画、ページ重複、別話遷移、不完全な本文、access gate を再現。許可された画像でページ順・サイズ・pixel equality（可逆方式の場合）・保存形式を確認。保護機能や利用規約の制限を回避しない。

**Gate:** 支持する layout が明示され、全本文を正しい順序で扱えること、誤った END/成功が発生しないこと。証拠のない layout は fail closed。許諾不足で live の取得検証ができない場合は synthetic PASS と live NOT VERIFIED を分ける。

### Phase 04 — Free-only Batch

**作業:** `ChampioncrossSitePolicy`、CLI 各 registry と runtime config、既存 Batch entry を接続。非 free を実行対象にせず、通常の direct / retry / packager / Catalog 更新を利用。

**テスト:** 各 access_mode、active/expired grant、available=false、free 0件、plan → executor → runner → packager → Catalog の合成 E2E。access 変化、END 未確認、途中中断、成功再試行、completed 除外、fatal stop 後の後続実行禁止、resource 不使用を確認。

**Gate:** available/free だけが candidate となり、既存経路で成果物が整合する。チケット・コイン・grant-only の利用がない。共有機能を変更した場合は影響範囲テストを追加する。

### Phase 05 — URL登録 / GUI

**作業:** canonical 作品 URL の自動判定・登録解決、URL リスト追加、全話 preview、exclusion scope、watchlist 保存、手動 site selection を既存 GUI と CLI に接続。episode URL は Phase 01 で正確な work 解決が確認できた場合のみ対応し、未対応なら明示エラーとする。

**テスト:** URL の正規化・誤 host・別作品拒否、site 推定、手動 work_key、同一 URL/既存 key の既存ルール、完全一覧 preview と選択除外の再現、preview の失敗・キャンセル、保存前の watchlist/catalog 非変更、実際の登録後の Discovery・Batch plan。

**Gate:** 既存 GUI worker / model / registration 経路を使用し、対応機能が操作可能。ユーザーの通常の Watchlist/Catalog を汚染しない。

### Phase 06 — E2E / 独立最終レビュー

**作業:** implementation revision を固定し、通常の CLI または GUI の登録 → Full Discovery → Batch Plan → Batch Run → ZIP/Manifest/Catalog → Incremental Discovery → replan を隔離環境で確認。許諾済み素材で異なる layout も確認し、利用許諾と対象が揃う場合に限ってユーザー指定作品と別作品の最小限の live E2E を実施する。

**検証:** 独立 Tester が選択 episode の identity、正しい本文ページ数/順序、END、ZIP 内ファイル/Manifest、Run・Item・Source・Artifact、再実行時の除外、失敗時の非完了、非 free の非実行と権利消費なしを監査。実サイトの権利を消費する負例テストは禁止し、fixture で代替。

**Gate:** targeted / affected / 必要な browser-backed Integration と lint が通る。共有変更・影響不明の場合は full suite。未実行や skip は理由を明記。実サイトの未検証を合成成功で隠さない。Reviewer の最終 BLOCKING 0 と site README / note / PROGRESS 同期を確認し、feature branch の commit を残す。main へ自動 merge しない。

## 7. 作業運用・安全・テスト隔離

- `AGENTS.md` / multi-agent workflow の Lead、Explorer (read-only)、Implementer (唯一の production writer)、Reviewer (独立 read-only)、Tester (必要時) を使用。実際の role 設定は着手時に確認し、silent substitution はしない。
- 最初に git status、main HEAD、作業 branch を記録し、未 commit 変更を保持する。既存の feature branch を勝手に上書きしない。
- 共有 Crawler Chrome は一度に一 operator。既存 CDP/Playwright 方式を維持し、実サイトの通常操作と権限を守る。アクセス拒否・429・CAPTCHA・WAF 等は回避せず停止。既存 AccessGuard、pacing、有限 timeout/retry、max_pages、same-content guard を弱めない。
- 合成 E2E と許可された live 検証には `output/championcross_experiment/<run-id>/` 等の隔離先を用い、Watchlist、Catalog、batch、library、diagnostics、metrics 等の実際の出力先を着手時に確認し、既存 CLI が許す全 path を明示する。指定不能な既定出力があれば記録し、通常運用と混在しない方法を選ぶ。
- 実サービスの公開/非公開コンテンツや個人情報、実ページの画像・認証情報・session・署名付き URL をテスト fixture、note、log としてコミットしない。fixture は合成/自作データ。
- テスト選択は `docs/TEST_STRATEGY.md` に従う。実サイトを恒常的な CI 依存にしない。 `ruff check src tests` と対象 pytest コマンド、件数、skip/failure を記録する。
- PROGRESS は Phase の開始/終了/再開点で更新し、actual revision と結果を記録。Phase 01 のみで打ち切らず、実装できる範囲を Phase 06 まで進める。本物の外部 blocker は明記して該当 gate を NOT VERIFIED/BLOCKED とする。

## 8. 最終受け入れ条件

- [ ] 指定の作品 URL を CLI/GUI の既存登録経路で扱える。
- [ ] Full / Incremental Discovery、全件性の検証、正確なアクセス分類と Catalog 更新が機能する。
- [ ] 不完全な Discovery は既存話の unavailable 誤更新を発生させない。
- [ ] Batch は available/free のみ選択。quota/paid/unknown/active rental などを実行しない。
- [ ] 許諾済みテスト素材で標準 Batch の最後まで実行でき、ページ欠落・重複・順序違い・UI 混入がない。END を確認し、Manifest/ZIP/Catalog が整合する。
- [ ] 途中失敗や access 変更を成功扱いせず、再実行時に完了済み話を除外できる。
- [ ] GUI preview/exclusion/save と既存運用の互換性を確認済み。
- [ ] 対象テスト、lint、影響範囲の回帰確認、独立レビューを完了。
- [ ] site README、新規 site note、PROGRESS に実際の仕様・証拠・未対応・未検証内容が記録されている。
- [ ] 実サイト検証について実施可否と許諾範囲を明記し、未検証を成功扱いしていない。

最終報告は変更ファイル、branch/commit、各 gate の PASS/FAIL/NOT VERIFIED、テスト数、許可された live 確認結果、既知の制約、残件を記載する。チケット関連は別の実装計画にする。
