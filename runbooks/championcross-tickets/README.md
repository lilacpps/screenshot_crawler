# チャンピオンクロス Work / Premium Ticket 対応 Runbook

作成日: 2026-12-18 JST。**PLANNED / NOT YET IMPLEMENTED**。
実装ブランチ: `feat/championcross-tickets`。
起点: `main` / `e2562e481f204473d7afc6f4906fbcc5122641d7`。
各段階の実行契約は [PHASES.md](PHASES.md)、実施状況・証拠・消費記録は
[PROGRESS.md](PROGRESS.md) に残す。今回の作業はbranchとrunbookの作成まで。

## 1. 採用方針とauthority

ユーザーの「はなゆめ・ヤングアニマルと全く同じシステム・同じ利用方式」
という前提を採用する。既存のYounganimalチケット処理を主な移植元として、
Championcrossの既存Viewerへ接続する。新方式の設計や3サイトの共通化は行わない。
実装時はChampioncrossの対象DOM・APIとの接続を有界に照合し、他サイトの観測を
Championcrossの実測として記録しない。差異があれば該当箇所だけを調査・修正する。

本runbookは既存Adapterの機能拡張計画であり、上位authorityを上書きしない。
着手時に `AGENTS.md` と次を読む。

1. [SPEC](../../docs/SPEC.md)、[ARCHITECTURE](../../docs/ARCHITECTURE.md)
2. [DISCOVERY_AND_BATCH](../../docs/DISCOVERY_AND_BATCH.md)
3. [ACCESS_CONTROL_AND_PACING](../../docs/ACCESS_CONTROL_AND_PACING.md)、
   [実装Phase・受け入れ](../../docs/ACCESS_CONTROL_AND_PACING_PLAN.md)
4. [DECISIONS](../../docs/DECISIONS.md)、[TEST_STRATEGY](../../docs/TEST_STRATEGY.md)、
   [CODEX_IMPLEMENTATION_GUIDE](../../docs/CODEX_IMPLEMENTATION_GUIDE.md)
5. [Championcross現行note](../../note/17_championcross.md)、
   [Younganimal現行note](../../note/11_younganimal.md)、
   [Hanayume現行note](../../note/10_hanayume.md)、各site READMEと現行code/tests

現行上位仕様はChampioncrossの自動チケット利用・grant-onlyを未対応としている。
今回はその記述を実装済みに変更しない。各実装Phaseで新しいsupported contractと
現行仕様との差分を明示し、対応docs・README・noteを同じ変更で同期する。
過去の [free-only runbook](../championcross-free/README.md) の制約を黙って書き換えず、
チケット拡張は本runbookで管理する。

## 2. 現行baselineと移植元

現行Championcrossは次に対応済み。

- Discovery: 正規のWork一覧を走査し、free / quota / paid / unknownを分類。
  quotaと認証済みレンタル表示が一致すれば保守的な期限を保存する。
- Batch: available/free、または有効な期限付きquotaを `direct` 取得。
  新規quota利用、resource pass、grant-onlyは未対応。
- Viewer: canonical話URL・Work/Episode identity・現在のaccess gateを検証し、
  既存のCanvas capture、source-native proof / rendered fallback、END、ZIPへ進む。
- `_ChampioncrossNavigationGuard` はsiteの非GETを原則拒否する。
  既知のmissions/read/readCompletedも送信前abortであり、checkoutを許可しない。

主な移植元は `site_adapters/younganimal/live_access.py`、`premium_access.py`、
`adapter.py` のticket entryと `site_policies/younganimal.py`。
Hanayumeのガチャ・popup・Premium契約も参照する。古いrunbookの完了時点の
ソースを固定コピーせず、着手HEADの現行code/tests/noteを照合する。
Younganimal / Hanayumeのホスト・識別子・guardを直接流用するimportは作らない。

## 3. 実装契約

| 項目 | 採用する動作 |
| --- | --- |
| 起点 | Catalog内のcanonical `https://championcross.jp/episodes/<id>` に直接移動 |
| Identity | Catalogの `<work-id>:<episode-id>`、URL、header、native応答を同じ対象に束縛 |
| Resource順 | 通常Batch / grant-only allとも `work_ticket` → `premium_ticket` |
| Work | 1作品1候補・1枚。正規の「待つと無料で読む」/ `wfRead` を最大1回操作 |
| Workの状態 | 正の認証、対象話の権利、作品の回復状態、唯一で操作可能なボタンを照合 |
| Work cooldown | 確認済み消費から作品単位23時間をローカルnegative gateに使用。より長い設定を尊重 |
| Work期限 | native countdownと観測request startから保守的に算出。固定72h fallbackは追加しない |
| Premium | account-wide stock。作品単位resolverで最新残数Nにより候補を先頭N件へ制限 |
| Premium入口 | `ifRead` → 1枚 / 15日間の確認 → `rentConf`。異なる2操作を各最大1回 |
| Premium確定 | 対象checkout HTTP200、同一account、残数1減、coin不変、fresh native grant/expiry |
| Premium期限 | native `purchased/hasAccess=true` と正の15日以内timerから算出。Work用capで短縮しない |
| Priority | Workが利用可能ならPremiumを使わず、そのWorkのPremium候補をskip |
| 既存grant | 追加消費せず `direct`。grant-onlyで新規消費を作らない |
| Normal | 消費後の同じPageで既存capture → END → ZIP → Catalog completion |
| Grant-only | 共通のentry処理で権利だけ取得。画像・ZIP・Artifactを作らずItemはpending |
| 永続化 | 既存 `AccessConsumption` / Executor契約。確認済み消費と期限は後続失敗時も保持 |
| Premium状態 | Work cooldownを更新しない。永続残数・ガチャ台帳を追加しない |

`source.access_mode=quota` は候補であり利用可能の証明ではない。未grantのpaid /
unknownをチケット対象へ広げない。native `purchased` はPremiumレンタルを含むため、
無期限ownedとは解釈しない。Discoveryの更新後にpaid表現となる既存レンタルを扱う
必要がある場合も、正の有限expiryを証明した `direct` だけに限定する。

作品ページ・話一覧・別話のlive巡回をBatchのチケット探索に追加しない。
Workは候補episode直行、Premiumは既存方式のhome/gacha/stock準備とそのWorkの
先頭候補の確認のみ。resolver Pageは候補entry前に閉じ、entryは新しい専用Pageで
再確認する。全Workの事前live走査、作品内の別話への総当たりを行わない。
各resourceのattempt内に別resourceへのfallbackを設けない。

### ガチャ

- optionalな無料残数補充として既存Premium resolverに接続する。
- 正の認証とnative `canRollGacha=true / gachaTimes=0` を確認した場合のみ1回spin。
  同一実行でdispatchした可能性があれば、以後のWork/resolverでも再spinしない。
- spin後は5秒待ってfresh stockを読む。結果APIの値・当選表示を必須にしない。
- 可能性のあるdispatch後に再クリックしない。optional準備失敗はログに残し、
  read-onlyのhome/auth確認とfresh stockが成功した場合だけ続行する。
- absent / usedならspinせず続行。stock不明・認証矛盾・AccessGuard・中止は停止。
- 既知popup内のcloseだけを有界に扱う。旧/現close markerは実DOMと照合する。
  未知dialogを推測で閉じない。公開シェア・有料抽選は行わない。

### Guard / 失敗処理

observerとroute guardを初回navigation前に設置する。通常entryとresolverの
home/gacha準備では許可する経路・期間を分ける。siteのPOSTを一括許可しない。
checkoutは選択resource・対象話・操作段階・payloadが一致する1件だけを許可する。
Premiumは厳密な `articleIds=[対象話], amount=0, ticketCount=1` とし、Work用payloadは
現行移植元とChampioncrossの証拠で別途固定する。直接POSTしてUIを代替しない。
既存のtelemetry abort、他話/他Workへの遷移拒否、403/429/challenge/CAPTCHA停止を維持する。

click timeout・cancel・guard停止でも、既に操作された可能性を消さない。
有界reconciliationで消費を確認し、確認済みならcapture開始前に保持する。
不明な消費は未消費扱いや自動refundにせず停止し、再クリックしない。
共通の取得timeout retryは既存条件のまま、確認済みgrantによる追加消費のない
`direct` 再試行だけを許す。grant-onlyや不明な操作をreplayしない。

## 4. 変更範囲

許可する中心範囲:

- `src/screenshot_crawler/site_adapters/championcross/adapter.py`、`access.py`、
  必要最小限の `discovery.py` / `rental.py`、site README。
- site内の `live_access.py` / `premium_access.py` を追加する想定。
- `src/screenshot_crawler/site_policies/championcross.py`。
- 対応Unit / synthetic browser Integration、必要な既存Batch/CLI境界testの拡張。
- 対応するauthority文書のsite固有記述、`note/17_championcross.md`、本runbook。

Core Runner、generic Batch/CLIのsite分岐、Catalog schema、新CLI、共通Chrome設計、
Hanayume/Younganimal production、capture provenance/layoutの仕様変更は対象外。
既存のgeneric hookで足りないと判明した場合は、証拠・最小diff・影響テストを示して
Phase契約を更新してから進める。site-localな拡張をshared refactorと一緒に行わない。

## 5. 実行管理・隔離

- ユーザーの `crawler.yaml` / `watchlist.yaml` の未commit変更と既存一時directoryを保持。
  自動stash、reset、clean、無関係な変更のcommitを行わない。mainへ自動mergeしない。
- 検証は `.tmp/championcross-tickets/` 配下の専用Catalog、Watchlist、output、library、
  metricsを明示指定する。準備失敗時に通常Catalogへfallbackしない。
- shared Crawler Chrome / `.chrome-crawler/` / global CDPを標準とし、操作はPlaywright。
  Git branchはbrowser/account状態を隔離しない。live operatorは同時に1人。
- 実チケット・ガチャ操作の対象と上限は、実行時点のユーザー指示とセッション内の
  有効な許可を [PROGRESS](PROGRESS.md) に記録する。他サイトの過去の使用許可を転用しない。
  今回の文書作成は実操作の開始・消費枠の設定ではない。非消費の準備を先に完了する。
- 実在庫を0や最後の1枚にする検証は行わず、人工fixtureで検証する。
  cookie/token/storage state、account ID、生payload、作品本文をtracked成果物に含めない。
  正規のUIで利用し、購入・coin消費・アクセス制御/DRM回避は行わない。

単独実行でもPhase契約・checkpointを守る。multi-agentで実行する場合は
[標準workflow](../../docs/MULTI_AGENT_SITE_ADAPTER_WORKFLOW.md) の役割を使用する。
Leadが契約・排他・進行を管理し、Explorerは差異だけをread-only調査、
Implementerは唯一のproduction writer、Reviewerはmaterial diffを独立read-only検証する。
BLOCKING修正後は再reviewし、必要なE2E/output監査にはTesterを使う。
既存 `site_adapter_worker` は新規Implementerに使わない。rootモデルは固定しない。

## 6. 完了条件

[PHASES](PHASES.md) のP0〜P4を実施し、各Phaseの必要なテスト・レビューと
実測の範囲を [PROGRESS](PROGRESS.md) に記録する。実サイト検証が未実施なら、
synthetic passとlive未確認を分け、全完了とはしない。
最終報告には変更ファイル、note、仕様判断、テスト件数/skip理由、未実行カテゴリ、
確認済み消費と不明操作、E2E/ZIP/Catalog監査、残る制約を含める。
