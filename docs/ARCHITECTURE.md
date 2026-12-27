# Architecture

Batch's `QuotaDiscoveryRefresh` queues only adapter opt-in, pre-action positive
access observations. CLI drains the queue after original candidate Pages and
borrowed resolver guards close. A guarded, bounded Full Discovery of the original
Watchlist key must confirm the same Source is now public free before the planner
can replace that skipped slot with a different same-Work/key/resource quota target.
Existing resource resolvers, deferred prepared entry, consumption persistence and
normal post-grant capture remain authoritative. One invocation shares a maximum
of three automatic Full scans per site and one per Work across all resource passes;
an unchanged/non-free target disables further automatic scans for that site.
No Core Runner/Catalog dependency or site-name branch is added.
Discovery itself runs in the existing Catalog-lock owner Task; only access/cancel
monitoring uses background Tasks. The task-owned Catalog exclusion is preserved.

`patterns/forward_click.py` supplies a small bounded click/observation helper to
Magapoke, Comic DAYS and Jump+. Adapters own selectors and body/progress evidence;
the helper owns the 3s actionability cap, read-only timeout deadline and structural
diagnostics. It performs no click replay, terminal inference or browser lifecycle
operation. Core Runner, access policy and normal Batch retry remain unchanged.

## Normal Batch single retry (2026-11-22)

CLI/GUI common orchestration owns the two-attempt budget and fresh Page lifecycle.
BatchExecutor marks only acquisition timeouts eligible, keeps failure histories and
confirmed consumption, and prepares a retry for the same target using current
Catalog/Policy and existing identity/output guards. Core Runner has no Catalog or
site-name retry branch; it preserves late AccessGuard stops through failure cleanup.
SitePolicy.allows_automatic_candidate_retry() lets integrations prohibit entry replay;
Yanmaga opts out. The retry forwards an earlier confirmed resource-pass stop.
A final eligible timeout after confirmed Page cleanup and failure recording
excludes that Item from the remaining phases of the current Batch or GUI job.
The planner applies the exclusion before resource allocation. Metrics and job
events retain both attempts and the failed candidate result while later sites run.
After a direct acquisition `UnknownPageStateError`, BatchExecutor runs a bounded
read-only adapter check of the current episode, body, and access surface. This
uses no capture or navigation proof for the failed episode. The CLI/GUI loop
closes the Page and uses the same run-local exclusion, pacing, and failed result
as an exhausted timeout, without scheduling another attempt.

## Resource-specific grant expiry (2026-11-21)

`SitePolicy.access_grant_until_for_resource(started_at, resource)` supplies the
fallback/cap for both pre-run reservations and observed-consumption commits.
Its default delegates to the existing `access_grant_until`; other sites retain
their previous behavior. Hanayume Premium returns None and requires the adapter's
exact native 15-day rental expiry, while Work Ticket retains its 72-hour cap.
No site/resource names enter Executor or Core. Stock selection, daily-gacha UI
preparation and exact two-step ticket controls remain in the Hanayume adapter.
Younganimal reuses these existing hooks with its own policy/adapter module,
positive auth and aggregate-conflict/route guards. Its existing no-cap expiry
policy already preserves the exact native Premium expiry. No shared production
change or cross-site UI abstraction is introduced for this extension.

## Empty stock result and additional passes (2026-11-21)

The site-neutral `AccessResourceResolution` can signal positive exhaustion of an
empty pool through `stop_resource_pass`. CLI stops the current explicit pass
after resolver cleanup, with no entry attempt. Both initial and additional
normal resource phases honor `resolve_batch_quota_per_work(resource=None)`;
None selects the default pass. Explicit grant-only passes likewise query
`resolve_grant_only_per_work(resource)` for each resource. Comic DAYS opts in
only for Premium; Work Ticket keeps its Catalog cooldown/direct entry path,
without a stock snapshot or pacing for local-only skips. Comic DAYS uses
these existing guarded stock/entry boundaries for Premium, keeping homepage,
balance parsing, native series membership and all ticket controls site-local.

## Work-first explicit grant resources (2026-11-21)

SitePolicy's default-false `grant_only_all_per_work()` lets an integration
select Work-first grant-only `all`. CLI groups preflight pools by Work, obtains
all resource selections through `BatchExecutor.resolve_access_resource_pools`,
and executes explicit policy-ordered passes within that Work. The Executor
validates all Catalog/selection bindings before calling the optional site-owned
combined resolver under its existing bounded AccessGuard lifecycle. Every
resource result must cover exactly its own pool. Piccoma shares one initial
listing/home read, then replans and refreshes the remaining current-Work pool
after earlier entry attempts. Entry still uses its existing fresh Page/Adapter;
no stock or browser document is persisted. Normal Batch keeps its candidate
order and removes only a redundant preselection listing GET. Other policies
keep the existing resource-first paths. No Catalog schema or Core Runner change.

## Work deletion (current implementation, Stage 04, 2026-11-14)

Management gate refinement (2026-11-15): management/jobs.pyのterminal stateをauthorityとし、
interruptedを除く終了履歴と旧completed/abortedをSQLで除外する。過去summary/監督エラー等の
logは読まず、fingerprintにも含めない。queuedでworker_pid/worker_start_token/started_atが
全て存在してNULLなら、未開始予約として同様に除外する（取消やDB更新はしない）。
起動情報があるqueuedとplanning/runningはCatalog binding確認後に書込み競合としてblock。
worker冒頭のadmission/start gate、Catalog lock後のgate、Applyの排他とfresh previewを維持し、
未開始予約のclaimがfresh previewと競合しても実writerが削除中に入らないことをテストする。
interruptedだけはworker.identityとDBのtoken/child・launcher PIDを
確認し、終了またはPID再利用の証明ができれば除外する。実worker生存・identity欠落・読取不能・
生存PIDのOS start identity不明はblockし、signal送信や履歴の状態変更は行わない。
別Catalogのjobは除外し、sealed binding/admission/Catalog lock/Apply fresh previewは維持する。

Previewは全Catalog snapshotとfingerprintを維持したまま、ID辞書でWork/Item/Source/Target/Runを
照合する。library列挙は呼出ごとに一回、status JSONはZIPのlibrary相対pathに対応する候補だけ
読み、全件列挙しない。規定外の歴史的JSONや別名aliasは探索・変更しない。同じZIP/statusのhashを
同一呼出内だけで共有する。各Artifactの宣言・所有検査は省略せず、読取前後および再利用時の
file identity/size/mtimeと、status解析に使ったbytesのSHAを照合する。Applyは新しい呼出で
再検証し、previewのhash cacheを引き継がない。Qt非依存のprogress callback/cancel tokenを
GUIのqueued signalへ接続し、中止したpreviewはPlan/tokenを公開しない。

Work単位の完全削除はRunbook `runbooks/work-deletion/` に従う共通Serviceとして実装済みである。`WorkDeletionPreviewService` はCatalog v7の全依存、Watchlist、Artifact/status/ZIP、全bound management store、active markerをread-onlyで検証し、CLIとWindows GUIは同じcanonical Plan/tokenをApplyへ渡す。CLIは `work delete --work-key KEY --dry-run|--apply --json` と明示的な `recover` / `bind` を提供し、GUIはWork行または登録済みkey行のコンテキストメニューから確認ダイアログを開く。通常のDiscovery、Batch、Capture、Watchlist編集、archive orderingの意味は変更しない。
Watchlist key行とCLI `work delete --key KEY` は同じServiceに選択keyを渡す。Planは選択keyとCatalogの
削除前・削除後fingerprintを保持し、Applyは同じ排他・復旧手順で対象行だけを削除する。
復旧時はCatalogバックアップから選択keyの削除後状態を再計算し、いずれの状態かを照合する。
`reimport-backup` は別のZIP rootとして、通常の所有・path・hash・ファイルID検査を通ったZIPを退避する。

実装時はcanonical Catalog pathのSHA-256で分離したCatalog固有namespace内のdurable deletion marker、sealed management-store binding registry、短時間admission lockをqueue/start/Discovery/registrationの共通gateとして扱い、任意trash rootだけに未完了状態を置かない。標準management DBだけではcustom storeを証明できないため、registry欠落・未sealed・未知path・読取不能はfail-closedとする。初回導入は全既知storeを明示bindしてからsealedにするbootstrap/migration操作を必要とする。admission lockは通常workerのCatalogJobLockと分離し、既存の実行中queue登録を拒否しない。Delete Applyだけがadmission lockを保持し、その内側でCatalog lock取得後にWatchlist edit lockを同じ順序で保持する。冗長FK（CrawlRunのitem/source/target、Artifactのitem/run）のWork整合性を検証する。詳細な削除順、path alias/reparse/hardlinkのfail-closed条件、failure matrixは [work-deletion Stage 00](../runbooks/work-deletion/00-contract/README.md) に記録する。

Preview performance refinement (2026-11-14): the read-only snapshot remains
the authority and its fingerprint is unchanged, while ownership joins use
call-local ID dictionaries instead of nested scans. The Library ZIP tree is
indexed once; status JSON is read only at packaging-derived paths (2026-11-15).
Duplicate locators reuse stable size/SHA/device/
inode/mtime facts. Index candidates and SHA chunks honor a Qt-free cooperative
cancel token. The GUI receives throttled queued progress with explicit stage,
file-count, and elapsed-time labels; only preview is cancellable, while Apply
close/cancel remains guarded. These optimizations do not change Discovery,
Batch, Capture, or site-adapter semantics.

## Hanayume repair analysis (Stage 01)

`gui/catalog_repair.py` is a separate optional Qt dialog, opened from Inventory
or `--catalog-repair`. Workers read Catalog/Watchlist, generate candidates and
perform bounded API research; GUI-thread callbacks render immutable results.
`maintenance/hanayume_repair.py` owns the read-only analysis and annotations,
not identity apply. `CatalogInventoryReader.read(include_history=True)` reads
all runs and artifacts in the same read-only transaction; the default latest
projection is unchanged. The site-local `hanayume/repair_probe.py` owns exact
metadata endpoints/parsing/network allowlisting; the GUI orchestrates shared
CDP BrowserSession lifecycle and closes only its owned Page. It never opens
the viewer or calls DiscoveryService/Batch/Grant-only. Catalog schema stays v7.
Manual annotations are review data, not body-equivalence or acquisition state.

Stage 02 is a separate `gui/repair_migration.py` dialog backed by
`maintenance/hanayume_migration.py`. It validates saved review bindings, verifies
current ZIP facts and constructs a token-bound migration preview. Only explicit
apply takes Catalog/Watchlist locks, makes a standalone backup and commits one
Catalog transaction. `SourceIdentityMaintenance._apply_connection` shares the
existing per-identity validation inside that caller-owned transaction; its public
apply contract remains unchanged. Site-local maintenance moves inactive Sources
to historical bindings registered in existing scope configuration history, so
ordinary Discovery, Scope Sync, Batch and archive ordering need no site branch.
Unchanged historical identities are retained; vacated IDs get inactive aliases
without copied quota timestamps. Complex reuse records old Artifact references
as manual external coverage; no Run or Artifact is merged or manufactured.
Schema remains v7; Watchlist and ZIP bytes are never changed by Stage 02.
When adopting pending current rows, maintenance may delete obsolete pending
Items/Sources/Targets only if they have no runs, artifacts, usage/grants,
manual title/note, sibling Sources or custom Targets. Exact old IDs are bound
to the preview and revalidated before backed-up transactional deletion. Audit
receipts are written to surviving current Items. Protected pending rows keep
their historical binding. This introduces no ordinary Discovery/Batch branch.

`maintenance/hanayume_history.py` and `gui/repair_history.py` implement separate
Stage 03A history-only ZIP relocation. Source/Item ownership, coverage-note
references and every Artifact locator are checked before moving a file. Stage 02
plans can project future ownership for preview only. Real apply takes a Catalog
job lock, verifies a fresh snapshot inside BEGIN IMMEDIATE, creates a standalone
backup and recovery journal, moves ZIPs with exclusive same-filesystem hardlinks
and updates every matching Artifact locator. Exceptions verify DB rollback and
restore files; ambiguous commit/recovery leaves a journal and blocks reapply.
No shared renumber or ordinary Discovery/Batch contract is changed.
Inventory uses the read-only site-local repair helper `inventory_history_kinds`
to recognize maintained history/old-ID references from saved bindings and
receipts. Generic Inventory/Qt project these as unselectable neutral states;
no Watchlist target or executable identity is synthesized. Invalid/unproven
ownership still follows the existing unmanaged projection.
Inventory tree nodes cache visible child lists per projection/filter state,
invalidated on search/filter/snapshot/sort changes. Qt row lookups reuse those
lists during painting rather than walking every Work sibling. The site-local
history projection indexes only candidate historical Items and bindings.

## Optional inventory, execution, and job-management GUI (P1-P3)

`gui/` contains the PySide6 application and Qt models; `management/` contains
Qt-independent immutable inventory projections and a dedicated SQLite read-only
snapshot reader. Existing Watchlist parsing, Site Policies, ScopeReconciler
(through in-memory read-only facades) and archive-order planning are reused.
P1 inventory reads remain strictly read-only. The main screen's separate Discovery-switch worker
writes only a key's Watchlist `enabled` field through the existing locked/CAS
service. This field gates Incremental only; Full includes OFF keys across CLI,
Service, request preparation and worker execution. The model preserves which
selected keys originated from a top-level site checkbox so even a single-Work
site selection triggers Full confirmation. Input and legacy Full fingerprints
include the incremental-only switch contract; pre-change Full jobs must be
recreated. InventorySnapshot carries the Watchlist revision computed from the same
read as its parsed targets. Work archiving additionally uses a Watchlist-only
CAS save worker and the top-level `archived_work_keys` list. `read_document()`
returns frozen targets, Work archive state and revision from one file read;
the legacy `read_snapshot()` target/revision API remains compatible.
InventorySnapshot carries the archived Work-key set without removing domain
rows, changing numbering or writing Catalog. The Qt model keeps archived
history visible in Archived/All and excludes those Works from execution.
CLI, planner, executor, and queued worker enforce the archive gate. Archive
saves and browser operations share Catalog job exclusion. Qt model/delegate emit intent; the main window owns
save serialization, editor rebasing and GUI job-start exclusion. Saved values
are committed before Inventory refresh; refresh failure never reports a failed
save or rolls back the file. Selected execution uses a lightweight
configuration-bound request without a candidate preview; P3 queues each request in a separate,
versioned `management.sqlite` and runs it in one serial worker subprocess. The
worker writes structured JSONL events while the GUI imports them idempotently;
Catalog job locks, shared CLI Scope/Quota/ZIP checks, and fail-closed configuration
drift checks remain authoritative. New requests do not hash Catalog contents or
rebuild Inventory at launch: the shared CLI plans from the latest Catalog under
the lock. Previously persisted plan-bound requests retain their legacy validation.
The worker passes the request's limit independently to each site; candidate events
never reduce the next site's capacity. The GUI resolves its common Grant-only
Resource and expandable site overrides into the existing exact per-site request
mapping before fingerprinting with the existing Site Policy registry.
Cooperative stop, force interruption with unknown consumption,
heartbeat/OS-start identity checks, and explicit post-restart Resume are distinct
operations. See [GUI contract](GUI_INVENTORY.md),
[Windows launch instructions](GUI_README.md), and
[P2/P3 progress](../runbooks/gui-execution-p2-p3/PROGRESS.md).

### GUI scheduler and reservation admission

`ScheduleStore` adds bound settings, revisioned presets and reservation
history to management schema v2. The controller lease precedes migration
and worker identity checks. SQLite backup precedes the additive transaction.
Existing history and log paths remain in place. Work deletion's read-only
job-layout checks support both management versions.

`Scheduler` converts today's fixed JST slot to UTC and inserts it once per
preset. A reservation keeps its configuration, revision and acceptance
order. `JobDispatcher` merges it with queued manual jobs, checks GUI state
and Catalog availability, and uses the shared request factory. Qt prepares
preset requests from the current Watchlist in a background runnable. Full
requires `allow_full_discovery` approved in the preset editor. Missing flags in
old JSON decode as false and reject preparation without browser access.
Incremental filters OFF keys, Full includes them, and both retain the archived-Work
gate. Before admission it rechecks the bound environment and the selected reservation.
JobStore commits the job, tasks and reservation association in one SQLite
transaction. The worker starts behind the existing controller start gate.

The GUI's 5-second occurrence timer and 500-ms supervisor poll have separate
responsibilities. A durable dispatch pointer and pause reason protect
the interval between a launch and verified completion. The dispatcher releases
the pointer after normal worker completion, including failed, partial and
cancelled jobs. Candidate consumption events remain part of the job record.
Later reservations pass through the existing planning and resource checks.
The GUI's cooperative stop writes a per-job cancellation request. Other
reservations wait for worker completion and remain eligible for dispatch.
Interruption and dispatch infrastructure failures retain the pause. Earlier
session reservations move to held, and an explicit single start leaves an
existing pause in place. Cancelled and skipped reservations are visible even
without a Job. A Job's actual start time comes from its imported `job_started`
event.

## Phase 4A status

The Manga ONE Discovery adapter is implemented in
`site_adapters/mangaone/discovery.py` and registered separately from the
viewer `AdapterRegistry`. It reads `#chapterList` newest-first, uses the
chapter id from a card href or the observed `/chapter/<id>.webp` image URL,
and follows bounded `次へ` pagination. Uncertain traversal is incomplete;
only normal exhaustion allows full reconciliation. The adapter does not own
BrowserSession lifecycle or Catalog access. BookWalker Discovery, Batch
Runner, Site Policy, and quota consumption remain unimplemented for Phase 4A.

The Phase 5A read-only Batch Planner and Manga ONE Site Policy are now
implemented. They select Catalog sources and create plan candidates only;
Phase 5B adds sequential Manga ONE candidate execution, quota persistence,
packaging, and completed-item updates. BookWalker Batch execution remains
unsupported.

2026-09-20にCatalog Schema v3 target architectureを採用し、runtimeも
`works / items / sources / source_targets / crawl_runs / artifacts` の6テーブルを使用する。
既存v2 DBはschema-neutralなSQLite backup後に破棄し、full discoveryから新規v3 DBを再構築する。
v2からの自動migrationは行わない。v3以降は明示的な`catalog migrate`とmigration前backupを使う。

`catalog backup`はSQLite online backup APIでWALを含むCatalogをstandalone SQLiteへ保存し、
`PRAGMA quick_check`で検証する。Catalog schema v7はdomain/scope tables、required columns、
foreign keyおよびstatus/position/acquisition flag constraintsをruntime validationする。
明示migration registryはv3→v4→v5→v6→v7を提供し、pre-migration backup、single-transaction
rollback、`quick_check`、final schema validationを行う。通常のCatalog初期化は旧schemaを暗黙移行しない。

## 1. 設計原則

依存方向を単純に保つ。

現行Crawlerの目標architecture:

```text
Dedicated Crawler Chrome
    └─ shared profile (.chrome-crawler/)
            ↑
            │ CDP
            ↓
Browser Session Layer
    └─ Playwright Browser / BrowserContext / Page
            ↓
Core Runner / packaging
            ↓
Site Adapter
    └─ Playwright Page / Locator
```

Discovery / Batchを含む上位architecture:

```text
watchlist.yaml
      ↓
Discovery Service
      ↓
Discovery Adapter
      ↓
Catalog Service -> catalog.sqlite (works / items / sources / source_targets / crawl_runs / artifacts)
      ↓
Batch Runner -> Site Policy
      ↓
Crawl Request
  site / URL / access_strategy / optional metadata
      ↓
Core Runner / packaging
      ↓
Site Adapter
```

重要な分離:

- **CDP**: Chrome sessionへ接続するためのtransport
- **Playwright**: navigation / DOM / click / wait / capture等の標準操作API
- **Site Adapter**: site固有viewer logic
- **Discovery Adapter**: site固有listing/discovery logic
- **Catalog Service**: SQLite read/write
- **Batch Runner**: Catalogからcrawl対象sourceを選ぶorchestration
- **Site Policy**: site固有quota/eligibility ruleを解決する
- **Crawl Request**: Batch/CLIから既存Crawlerへ渡すsite-neutralな実行入力

Raw CDP Protocolを通常のsite操作APIにはしない。

CrawlerRunnerとDiscovery AdapterはCatalogを直接知らない。

## 2. ディレクトリ責務

### `core/`

サイト非依存ロジック。

- `models.py`: 共通データ構造
- `state.py`: PageState
- `browser.py`: Playwright lifecycle / CDP接続 / Browser Session補助
- `runner.py`: 状態ループ
- `capture.py`: capture / PNG保存
- `fingerprint.py`: SHA-256
- `progress.py`: manifest / progressと新規run安全確認
- `resume.py`: 呼出側が明示した取得の検証・継続とentry通知からのmonotonic期限（Catalog非依存）
- `diagnostics.py`: 異常時情報
- `packaging.py`: manifest基準のZIP/library出力
- `errors.py`: 独自例外

Crawl Requestは既存`RunConfig`を最小限拡張して保持する。Catalog objectをCoreへ流さず、site-neutralなrun inputだけを渡す。

### `site_adapters/`

サイト固有の**1 content viewer**差分。

- `base.py`: Adapter contract
- `registry.py`: site名→Adapter
- `<site>/adapter.py`: サイト固有実装
- `<site>/login.py`: 必要な場合のsite固有login DOM操作
- `<site>/README.md`: 実観測、終了挙動、制約、確認記録
- `<site>/config.yaml`: 実装が明示的に読み込む場合のみ設定として有効

現行real adaptersでは、複雑なselector/state/timeoutはPython Adapter実装がauthorityである。未使用YAMLとPythonを二重authorityにしない。

Site Adapterは、必要なsiteではCrawl Requestの `access_strategy` を参照し、quota用入口かdirect入口か等のsite固有操作を選択できる。quota上限やreset rule自体は知らない。

### Initial navigationとcanonical target

`RunConfig.source_url`は常にCatalog / Crawl Requestのcanonical crawl targetであり、
ProgressStore、CrawlRun、BatchCandidate、SourceTargetのidentityとして保持する。
ブラウザの最初の入口がtargetと異なるsiteでは、`SiteAdapter.resolve_initial_navigation_url(source_url)`
を使ってsite-localな初期遷移先だけを選択する。Base Adapterのdefaultは`source_url`そのものを返し、
CrawlerRunnerは`configure_run`と`configure_quota_resource`の後、最初の`page.goto()`にだけこのhookの結果を使う。
RunnerやGeneric Batch Coreにsite名・selector・URL分岐を追加しない。

明示grant-onlyと通常Batchのdeferred grantフェーズのprepared entryでは、Batch Executorの有界context managerが
resolverとentryに同一Page・Adapter・AccessGuardを渡し、context内で一度だけ利用できる。
Runnerは`entry_only`と借用Guardを要求し、設定・target検証後にAdapterの
`adopt_prepared_access_entry()`で既存document/snapshotを検証して初期gotoを省略する。
未対応Adapter、変更されたtarget/document、期限外context、再使用は停止する。
Runnerは借用Guardを再start/closeせず、所有contextが有界cleanupを行うため、
監視の空白やmetricsの二重計上を作らない。通常runのgoto/Guard所有権は従来どおり。

The optional site-neutral `configure_access_resource_resolution()` hook supplies
runtime content pacing and explicit Watchlist exclusions and returns a bounded
total resolver budget. Observation budgets remain separate. Zeblack's conditional
predecessor reread runs under the existing Page/AccessGuard, with no prerequisite
rights acquisition or content persistence, and replaces the prepared observation
only with a final fresh list document. Site selectors and recovery rules stay in
the Zeblack integration; see `DISCOVERY_AND_BATCH.md` for this bounded exception
to the ordinary single-list-load path. Other adapters keep their prior budget.

Zeblackの明示的な`quota + work_ticket`はcanonical viewer URLをtargetとして保持したまま、
最初のブラウザ入口を`/title/{title_id}/chapter/list`へ切り替える。Adapterはlive protobufで対象章の
statusと`mainName`を再確認し、`TICKET_AVAILABLE`のときだけchapter/listの対象行、確認modal、
exact ticket controlを順に扱う。FREE / RENTALはlive確認後にtarget viewerへ遷移し、POINT等は
target viewerへ遷移せずresource-unavailableとして終了する。

### `discovery/`（framework実装済み、site adapterはplanned）

Normal GUI/Batch/renumber use saved acquisition flags, per-key order and
archive_order. Sync stamps and full-listing proof are not execution/numbering
gates. Intermediate ordinals are provisional; one final renumber aligns archives.
DB stays v7. Optional archive_segments extends the existing saved configuration
JSON for manually interleaved ranges; segment-managed Works validate exact
placement through the shared archive_order module. Legacy configuration remains
compatible. Explicit scope-sync remains for deletion
and repair; identity and file safety checks remain in force.

Watchlist targetからitem/source候補を列挙する。

実装済みの責務:

- Discovery Service
- Discovery Adapter contract / registry
- site-specific discovery Adapterを受け入れるcontract
- full / incremental traversal orchestration
- successful Discoveryごとの取得担当flagの自動反映（key単位）。Batchは現在のCatalog flagsを使い、work全体のscope-sync完了を必須にしない。厳密な全体同期は任意の保守操作として提供する。
- default known-streak incremental stop
- site固有のstable boundaryが必要な場合に小さいincremental stop policyを受け入れる拡張点（BookWalkerが利用）
- duplicate candidate warningのためのCatalog query coordination

Discovery Adapter自身はSQLiteを直接read/writeしない。

共通framework、Manga ONEのreal-site listing Adapter、BookWalkerのseries-scoped real-site
listing Adapterを実装している。BookWalkerはWatchlistへ手動登録した `/series/<id>/list/` を
scope authorityとしてDiscoveryする。

### `catalog/`（Schema v3 target adopted）

SQLite Catalogを扱う。Schema v3のtargetは:

- `works`: 管理上の作品・刊行系列
- `items`: 巻・話・章・特典等の取得単位
- `sources`: site上のcontent identity / access / quota state
- `source_targets`: backend固有のopaqueな取得経路
- `crawl_runs`: 成功・失敗を含む実行履歴
- `artifacts`: ZIP等の成果物metadata / current physical state

DBはidentity、状態、履歴の正本とするが、画像・ZIP binary自体は保持しない。
Item completedとArtifact present/missing/deletedを分離し、成果物の移動・削除で過去のcrawl成功履歴を
失わない。

`source_targets` は `backend + target_key + locator` を持ち、backendはopaque stringとする。
同一SourceにWeb/Androidの複数targetを保持できる。現行runtimeはWebだけを実行可能とし、
Androidは将来の上位Dispatcher / Android Runnerへ分離する。

現在の実装はSchema v3の `works / items / sources / source_targets / crawl_runs / artifacts` である。
詳細schemaとtransition policyは `docs/DISCOVERY_AND_BATCH.md` をauthorityとする。

### `batch/`（implemented）

Catalogから対象sourceのenabled web targetを選び、既存Crawlerを呼ぶ。

- eligible source selection
- source priority
- quota記録
- Site Policy呼び出し
- `access_strategy` 解決
- Crawl Request作成
- known metadataのoptional override入力
- crawl success後のCatalog update

CrawlerRunnerへこの責務を移さない。

### `patterns/`

再利用可能な表示方式の補助部品。必須frameworkではない。

### `probe/`

新規サイト調査用。

## 3. Browser Session Layer

Browser Session Layerは、site固有logicの外側で以下を担当する。

- CDP endpoint解決
- 既存Crawler Chromeへ `connect_over_cdp()`
- BrowserContext取得
- Crawler用Page作成
- Crawlerが作成したPageだけclose
- remote Chrome processをCrawler終了時にcloseしない

Site Adapterはこのlayerを知らない。

Adapterへ渡る時点では単なるPlaywright `Page` であり、そのPageがlaunch済みbrowser由来かCDP由来かをAdapterは判断しない。

Discovery実装もreal-site browserを必要とする場合は同じBrowser Session Layerを再利用してよいが、browser lifecycleをDiscovery Adapterへ持ち込まない。

## 4. 共通Crawler Chrome / profile

Real-site automationの標準は1つのCrawler Chromeと共通profile。

目標:

```text
.chrome-crawler/
├─ bookwalker.jp のCookie / storage
├─ manga-one.com のCookie / storage
└─ その他siteのCookie / storage
```

これは論理的な説明であり、実際のChrome profile filesystem構造をCrawlerが直接管理するという意味ではない。

認証状態のauthorityはChrome profile。CrawlerはCookieやstorage stateをsite別JSONへ複製して標準管理しない。

profile directoryはrepositoryへcommitしない。

## 5. Endpoint resolution

目標のCDP endpoint優先順位:

```text
--cdp-endpoint
    ↓
<SITE>_CDP_ENDPOINT
    ↓
CRAWLER_CDP_ENDPOINT
    ↓
http://127.0.0.1:9222
```

通常は `CRAWLER_CDP_ENDPOINT` またはdefaultだけで全siteを扱う。

site-specific endpointは例外用:

- 別accountが必要
- extension / browser settingが違う
- sessionを分離したい
- 共通profileではsiteが正常動作しない

例外を標準設計へ昇格させない。

## 6. Playwrightを標準操作APIとする

CDPで接続した後も通常操作はPlaywrightで行う。

```python
page.goto(...)
page.locator(...)
locator.click()
page.wait_for_function(...)
locator.screenshot(...)
page.evaluate(...)
```

Raw CDP ProtocolはPlaywrightに適切なAPIがない場合のみBrowser Session/Coreの小さいhelperへ隔離する。

Site AdapterやDiscovery Adapterへ低レベルCDP session操作を広げない。

## 7. Authentication

login CLIはBrowser Session Layerから既存Crawler Chromeへlogin用Pageを新規作成し、site固有login functionがPlaywrightでDOM操作する。既存タブは再利用しない。

```text
Crawler Chrome/profile
    ↓ CDP
new login Page
    ↓
login_bookwalker / login_mangaone / future login handler
```

認証情報のinputは `.env` 等から取得してよいが、login後sessionの保存はChrome profileへ任せる。

Crawler独自のsite別auth-state fileは標準経路にしない。

CAPTCHA / MFA / validation errorは自動突破しない。

## 8. Runnerの概念フロー

```text
receive site-neutral Crawl Request
ensure output directory is new/empty
Browser SessionからPageを取得
prepare page
adapter receives run access intent
open URL
adapter.initialize
initial context
create manifest/progress

loop:
    state = adapter.detect_state

    END/NEXT_CONTENT:
        stop normally

    UNKNOWN:
        diagnostics + error

    AD:
        go_next + bounded wait

    CONTENT:
        enforce max_pages before additional capture
        validate context
        get identity
        optional adapter direct capture
        if unavailable, get one or more capture targets
        capture
        full capture-key duplicate guard
        save image artifact + manifest/progress
        go_next + bounded wait

normal terminal:
    crawler Pageをclose
    resolve packaging metadata
    package output
    Crawler Chrome自体は残す
```

`max_pages`到達後も、次stateがEND/NEXT_CONTENTなら正常終了できる。

Batch Runnerはこのflowの外側にあり、CatalogとSite PolicyからCrawl Requestを作る。

## 9. Access strategy boundary

`source.access_mode` と `Crawl Request.access_strategy` は別概念とする。

```text
Catalog source state:
  owned / free / quota / paid / unknown

Crawl execution intent:
  auto / direct / quota
```

Batch Runner / Site Policyがsource stateとgrant状態を評価し、今回のaccess strategyを決める。

例:

```text
quota source + active grant -> direct
quota source + no active grant + eligible -> quota
manual crawl -> auto
```

Coreはdaily limit、reset時刻、quota scope等を解釈しない。

Site Adapterが必要なsite固有button/entry操作だけを担当する。

Manga ONEのquota entryはCSR mount後に現れるため、Adapter内で最大2秒、100ms間隔のbounded waitを行う。候補数1件かつvisibleのbuttonだけをクリックし、曖昧な状態ではfirst要素を選択しない。

入口click前の候補未確認はAdapterが`AccessEntryNotAttemptedError`で報告する。
明示的な「ログインして読む」があればlogin必須をエラーに含める。
Batchはこの証拠がある場合だけ開始前に仮定したgrant期限を元へ戻し、
`quota_started_at`は保持する。開始前に保存した値から変化したgrantは上書きしない。
click開始後・消費不明・通常のtimeoutは従来どおりquota/grantを保持する。

## 10. Duplicate handling

The runner deduplicates each captured part using the complete key:

```text
(ContentIdentity(page_id, page_number, source_id, identity.fingerprint),
 part_count, part_index, capture_bytes_SHA-256)
```

Capture fingerprints are artifact evidence, not global logical-page identity.
Different logical identities with equal bytes and different parts of the same
spread are saved separately. When every identity field is unavailable, the
existing all-`None` identity fallback remains. A repeated full key remains
subject to the existing `max_same_content` guard. This behavior is implemented
in commit `17e9115908582ad7627beef3742ea5c97e705a5b`; adapters still need to
prove frame identity so stale bytes are not admitted as a different page.

Discovery側のcross-site duplicateは別問題として扱う。別siteの類似itemはwarningを出しても、自動mergeしない。

## 11. Output / packaging

Page artifacts are format metadata driven. Locator/canvas capture keeps the
default PNG behavior; Adapter direct capture may return original or
adapter-generated bytes with MIME type and extension. Runner and manifest
persistence follow that metadata, while packaging validates and includes only
manifest-declared safe PNG/JPEG/WebP artifacts. This remains site-neutral; source-byte selection belongs
inside the Site Adapter.

manifestのページ一覧を完成成果物のauthorityとする。packagingでdirectory globをauthorityにしない。

新規runは非空output directoryを拒否する。正常packaging後も、無関係ファイルが含まれるdirectoryは丸ごと削除しない。

packaging自体はCatalogを知らない。Schema v3では上位Batch Executorがpackaging成功後にarchiveのSHA-256/sizeを計算し、ArtifactとCrawlRunをCatalogへ記録する。

### 11.1 Output metadata resolution

packaging用metadataはfieldごとに:

```text
1. Crawl Request explicit metadata
2. Site Adapter metadata
3. packaging fallback
```

の順で解決する。

Crawl Requestでtitleだけ指定し、author/order/genreはAdapterへfallbackするような部分指定を許可する。

metadata overrideはmanifest/source URLのauthorityにはならない。

## 12. Site Adapterの最小契約

現行contractの概念:

```python
prepare_page(page)
prepare_entry_only_page(page)  # optional; defaults to prepare_page
configure_run(page, access_strategy)
initialize(page)
initialize_entry_only(page)  # optional; used when RunConfig.entry_only=True
detect_state(page)
get_capture_target(page)
get_capture_targets(page)
cleanup_capture_targets(page)
capture_page(page) -> tuple[CaptureResult, ...] | None
get_content_identity(page)
get_content_context(page)
go_next(page)
wait_for_change(page, previous_identity)
```

実際のdefault method / optional hookは `site_adapters/base.py` をauthorityとする。

`entry_only=True` は権利確認と消費確認のみを行う。RunnerはContent capture/save,
Manifest / Progress更新、packaging、Item completionを行わず、失敗diagnosticはmetadata/errorに
限定してscreenshotとHTML snapshotを省略する。Adapterがcapture専用の準備（例: pixel observer）を
避ける必要がある場合は`prepare_entry_only_page(page)`をoverrideできる。Base defaultは通常の
`prepare_page(page)`へ委譲する。Overrideはtarget validation、Page/AccessGuard ownershipおよびcleanupを
弱めない。通常capture pathの`prepare_page` behaviorは変更しない。

`capture_page()`は任意の直接capture hookである。非`None`の非空tupleを返した場合、Coreは
Locator captureを行わない。`None`、`CaptureUnavailableError`、bounded timeoutでは既存の
target captureへfallbackする。temporary resourceのcleanupは直接capture hook側が担当する。
このhookのsite-specificな実装はAdapter内に置き、CoreはBookWalker等のsite名を判定しない。
Coreは `get_capture_timeout_ms(default_ms)` の戻り値に既存のgraceを加えて
`capture_page()` を実行する。Baseは `RunConfig.page_change_timeout_ms` を返す。
Adapterによるoverrideの適用範囲は直接capture hookに限る。

Crawl Requestの実装では、既存`RunConfig`へsite-neutralなrun access intentとoptional output metadataを最小限保持し、Adapterへ`configure_run(page, access_strategy)`で渡す。既定hookは`auto`だけを受け付け、未対応の`direct`/`quota`は明示的に停止する。Manga ONE Adapterは`auto`/`direct`/`quota`を受け付け、site-specific entry操作を実行する。

Adapterは以下をしない。

```text
Chrome launch
profile選択
CDP endpoint解決
connect_over_cdp
BrowserContext lifecycle管理
Discovery listing traversal
Catalog read/write
Site Policyによるquota eligibility判定
```

## 13. Site固有の終了判定

終了方法は共通化しすぎない。

- BookWalkerはviewer DOM / page counter / known final transitionを使う
- Manga ONEはchapter URL changeと、最終advance後にviewport内へ表示される終端UI marker、またはpage imagesが一定時間消失する既知挙動を使う。終端markerの連続表示確認中は、一時的なpage imageのidentity変化より終端判定を優先する。DOM上に存在するだけのviewport外markerは終端扱いしない

「明示END DOMがなければENDにしない」のような一般ルールで、実サイト確認済み挙動を置換しない。

## 14. Safety

別コンテンツや無関係ファイルを誤処理するより停止を優先する。

[BookWalker quota resume](../runbooks/bookwalker-resume/README.md)
（2026-11-19）は通常quota Batchのみ再開参照を自動解決する例外である。
site integrationが対象・保存namespace・優先順を管理し、CoreはCatalogを知らずに
検証済みmanifestの継続と期限中断を扱う。正常終端の永続化→専用Page close→ZIP→Catalogの順とし、
途中停止を成功にしない。他の新規runは引き続き非空directoryを拒否する。
通常Batch内の閲覧予算はBookWalkerのSite Policyとcapture session managerに保持する。
Coreは単一readerの開始からcloseまでをmonotonic時計で計る。Batchは正常完了後に
休止中の残予算で再計画し、同じ選択範囲と件数上限で次の1件を実行する。
表示寸法が変わった再開の照合はBookWalker Adapterで行う。最後の確定済みsource-native表示と
同じ位置を描き直し、枚数と読み順を保ったうえで全画像のSHA-256または復号後の全RGBA画素が
一致した場合は、Coreの既存の境界identity照合と最初のページ送りに進む。
照合中に同じ境界で再描画が観測された場合、Adapterは一度だけ位置復元と新しい照合を行う。
前回の照合結果は破棄し、再取得した表示の全画像とフレームの安定を改めて確認する。

- UNKNOWNは停止
- retryはbounded
- 非空run dirは拒否
- 一般経路ではresumeを暗黙実行しない（上記BookWalker quota Batchのみ限定対応）
- packagingはmanifestをauthorityにする
- Coreへsite-specific ifを追加しない
- Adapterへbrowser/session管理を入れない
- Watchlist外を無制限Discoveryしない
- incomplete full syncでmissing sourceをunavailableにしない
- incrementalで未観測過去sourceをunavailableにしない
- default known-streakがsite固有access遷移に安全でない場合は、site-specific stable boundary policyを許容する
- cross-site duplicateを自動mergeしない
- 有償または現在の閲覧権限が未確認のsourceを自動crawlしない。COMIC FUZではCatalogが`unknown`でも、Site Policyが記録済みのチケット利用履歴をもとに非消費の事前確認を選べる。Adapterが対象話の現在の貸出と費用ゼロのviewer通信を確認した場合に限り取得へ進む。
- active quota grantを新規quotaとして二重消費扱いしない
- Site Policy ruleをCrawlerへ持ち込まない
- BookWalker Discoveryでreaderを開いてまる読みtimerを開始しない
- BookWalker `quota` strategyからtrial/owned/subscriptionへfallbackしない
- BookWalker `direct` strategyからtrial/maruyomi/subscriptionへfallbackしない
- BookWalkerの無料版はsite-local classifierで商品UUID・`read_free`・「無料で読む」・正規`?sample=2`リンクを検証し、Discoveryが`free`、Site Policyが非消費`direct`を返す。Adapterが同じ無料入口と同一CIDの非trial viewerを確認する。共通CoreやCatalog schemaに追加のsite分岐を置かず、通常版と無料版のSource/Itemはmergeしない
- `batch plan` はCatalogのstatus/local/quota stateを変更しない

BookWalkerの手動local quota復元は作品管理GUIと `scripts/restore_bookwalker_quota.py` が
`maintenance/bookwalker_quota.py` の同じ処理を呼び出す。既存Catalog APIを使って
current windowの予約1件を解除する。失敗後の再実行と
成功後の次冊取得を同じ操作で扱う。job lock内でtimestamp compare-and-setを行い、
履歴・Item status・Artifactは保持する。毎回のbackup、追加許可の保存用schema、
Core/Runnerへのsite固有分岐は追加しない。GUIは対象Catalogの確認後に適用し、一覧を再読込する。
CLIは既定dry-run。空き枠はno-op、複数予約は停止。

## 15. 移行状態

Browser Session architectureは採用済みで、共通launcherとshared-profile live verificationまで完了している。

標準launcherは `start_crawler_chrome.ps1`、profileは `.chrome-crawler`、global endpointは `CRAWLER_CDP_ENDPOINT` である。site別launcherは削除済みで、site-specific endpoint/profileは例外overrideとしてのみ扱う。BookWalker/Manga ONEのshared-profile login/crawlとsession共存はlive verification済みである。

BookWalker/Manga ONEのviewer/navigation/END判定は維持する。BookWalkerだけはAdapter内で
source-native captureを先に試し、必要時に既存Canvas cropへfallbackする。Browser Session Layerと
運用launcherはsite-neutralなままとする。

Watchlist loader、Catalog Service（`items` / `sources` / `source_targets`）、Crawl Requestの最小基盤、site-neutral Discovery framework、
Phase 5AのBatch Planner / Site Policy基盤、Manga ONE Policy、Phase 5BのManga ONE Batch Executor、
BookWalkerのseries-scoped Discovery / Policy / Batch integration / strict direct・quota entry、
およびsource-native captureを実装済みとする。

## 16. Discovery / Catalog / Batch dependency rules

上位subsystemの依存方向は次を守る。

```text
Watchlist loader
      ↓
Discovery Service ─────→ Catalog Service
      ↓                        ↑
Discovery Adapter              │
                               │
Batch Runner ───────→ Site Policy
      │
      ↓
Crawl Request
      │
      ↓
existing crawl orchestration
      ↓
CrawlerRunner -> Site Adapter
```

### Discovery Adapter

site固有の作品一覧・話一覧・access状態の観測だけを担当する。

- DB APIを呼ばない
- cross-site mergeしない
- Batch policyを知らない

### Discovery Service

- Watchlist targetを選ぶ
- `full / incremental` を実行する
- Adapter結果をCatalogへupsertする
- `full + complete` の場合だけscope内missing sourceをunavailable化する
- cross-site duplicate candidateをCatalogから照合しwarningする

### Catalog Service

- Schema v3では `works / items / sources / source_targets / crawl_runs / artifacts` をauthorityとしてread/writeする
- Watchlist `work_key` をstable Work identityへ、`key` をsource `discovery_key`へ対応させる
- external discovery state、Item completed、CrawlRun history、Artifact physical stateを混同しない
- Work / Itemのknown output metadataをNULL許容で保持できる
- Web Discoveryが`source_targets`の`backend=web,target_key=default` targetを最新locatorでupsertする
- backendはopaque stringとし、Android等のtargetをWeb実行可否とは独立して保存できる

### Batch Runner

- Phase 5Aではpending item/sourceをread-onlyでCatalogから読む
- free/owned/quota等の優先順位を適用する
- Site Policyでquota eligibilityを判定する
- active grantを評価し、`direct / quota` を解決する
- Catalog metadataをoptional overrideとしてplan candidateへ入れる
- quota仮予約はmemory内だけで行い、Catalogへ永続化しない
- `quota_available` は計画前のlocal枠、`quota_remaining` は仮予約後の残枠を表す
- Site Policyは必要な場合だけ、quota配分前に選定したcandidate sequenceを保持するopt-in hookを使える。既定の他サイト順序は変えない
- Phase 5Bではcandidateを順番に実行し、quota candidateはCrawler開始直前にlocal stateを保存する
- Schema v3では実行開始時にCrawlRun(running)を作り、成功/失敗を履歴として保持する
- crawl + packaging + Artifact persistence成功後だけItemをcompletedにする
- archive pathはItemへ置かずArtifact locatorへ保存する
- crawl、viewer、packaging、Catalog persistenceの失敗時はitemをcompletedにせず、quota stateは保持する
- 取得attemptごとに一意なrun directoryを使う。通常Batchの取得timeoutは安全なdirect再検証後に1回だけ再試行する。両試行とも対象timeoutで、Page終了と失敗履歴を確認できた場合はそのItemを除外して後続へ進む
- 非消費direct取得中の `UnknownPageStateError` は、現在話・表示本文・アクセスゲート不在を読み取り確認し、Page終了と失敗履歴を確認できた場合に後続へ進む
- 現行Web Executorは`backend=web` targetだけを実行し、`target_id / backend / target_key / locator`を保持する
- `locator`を既存`RunConfig.source_url`へ変換し、実行直前にtarget identity/stateを再検証する
- Adapterはbody/URLを含めないtyped access-attempt observationを、同期sinkへ消費可能操作前に報告できる。Executorは現在candidateのsite/source/resource identityを検証し、durable sinkが失敗したら操作前に停止する
- 将来Android対応は上位dispatcherでbackend別Runnerへ振り分け、CrawlerRunner/Pageを無理に共通化しない

### Site Policy

site固有のquotaや再閲覧猶予を扱う。

汎用rule DSLは作らず、必要なsiteだけ小さいPython Policyとして実装する。

Phase 5Aでは `SitePolicyRegistry` にManga ONEだけを登録する。未登録siteは
明示エラーとして停止する。Manga ONE Policyはsite-wideのlocal quotaを4枠とし、
09:00/21:00 JSTのhalf-open windowで`quota_started_at`を数える。active grant
（`access_granted_until > now`）はdirect扱いでslotを消費しない。利用者の手動消費や
外部clientの残量はCatalogから観測できないため、これはlocal eligibility estimateである。

### Crawl Request

Batchまたは手動CLIからCrawlerへ渡すsite-neutralな実行入力。

- `site`
- `url`
- `access_strategy = auto | direct | quota`
- optional `title / author / order / genre`

Catalog identityやquota ruleそのものは含めない。
### Shared Batch identity and local resource gate

Batch may call the optional scalar
`SiteAdapter.configure_target_identity(external_id, work_key)` before Runner
navigation. This lets a site adapter bind Catalog identity to target-local live
checks without giving Core Catalog access or site-specific identity rules.
Work-scoped local resource cooldown checks run before opening a consuming
candidate page; local skips do not count as site attempts or pacing events.

### Confirmed access grant persistence

`ConfirmedAccessGrant` is an immutable site-neutral event containing the exact
site/external identity, an aware observation time, a finite aware expiry later
than that observation, and its evidence kind. `SiteAdapter` exposes optional
`set_confirmed_access_grant_observer(callback | None)` and
`configure_existing_access_grant(expiry | None)` hooks. The Batch Executor
binds the observer to the already validated Catalog source, validates the
immutable event, and synchronously calls the Catalog grant-only API before
capture continues. The Catalog update changes only that source grant expiry
and its update timestamp; quota state, resource state, Items, and Artifacts
remain untouched. The Executor disables and clears the observer on every run
exit. Runner remains independent of Catalog. Existing-grant context is reset
for each run, including a `None` expiry.

## Hanayume Source identity maintenance

Hanayume Full Discovery may observe a site native identity proof that an old
episode URL now resolves to a new episode ID. The site adapter is responsible
for the bounded API proof; Core never merges by title, position, content ID,
or neighboring rows. A proven change is applied through the common Catalog
maintenance transaction, which retains the existing Item/Source IDs and all
historical CrawlRun, Artifact, quota, and ZIP state while updating the current
external ID and web target locator. Existing Catalog schema/version contracts
are unchanged. When proof is unavailable, the maintenance CLI provides the
same dry-run/token/apply path for explicit human confirmation.


## GUI live monitor and history (Phase 04)

The lower execution monitor and JobsPage are passive views over the existing
JobController and JobStore. They share the bounded fixed-path LogTailReader and
Qt-free result Presenter; controller/DB state remains authoritative. View
initialization and refresh failures are isolated from queue advancement and
safety operations, while controller/database failures remain fail-closed.
GUI submission catches controller-ownership/queue/worker-start exceptions at
the Qt action boundary and reports them in-window. The controller exposes a
RuntimeError-compatible ownership exception; it keeps the existing OS lease.
Initialization publishes store/controller only after successful reconciliation
and releases the lease if reconciliation fails. Registered-but-unstarted jobs
are identified explicitly and never retried automatically.
Events use bounded latest/keyset reads and metrics use authorized incremental
JSONL reads. Raw stdout/stderr remain separate, and the upper inventory layout
and execution controls retain their existing order and meaning.
- Work-deletion preview safety update (2026-11-14): the read-only planner treats a sealed management binding as a complete set, checks catalog-specific recovery markers before any Work classification, and binds plan tokens to root identity/volume, management logical state, status facts and the gate fingerprint. Existing destination operation directories, ambiguous/untracked artifacts, unsafe status paths, duplicate locators and uncertain worker states block. SQLite WAL/SHM sidecars are fail-closed before read-only open so preview cannot change SQLite read marks or source file metadata.
- Duplicate locator refinement (2026-11-14): exact same-Work/path/size/SHA/owner historical duplicates remain represented by every Artifact ID, warn, and nominate one primary move; shared or mismatched ownership/content remains blocking. Supervision-error markers and raw status-path traversal are blocking before canonical resolution.
- Work-deletion Apply (2026-11-14): the service path revalidates a fresh plan under admission→Catalog→Watchlist locks, writes a durable fsync manifest and verified standalone backup, performs no-clobber same-volume file moves with per-file hash checks, then executes exact Catalog graph deletion and lossless Watchlist target/archive CAS. Pre-commit exceptions restore files; commit uncertainty is observed as `RECOVERY_REQUIRED`. The CLI and GUI surfaces now use this same path.
- Work-deletion Stage 02 safety refinement (2026-11-14): destructive Apply is bound to a canonical same-instance preview cache and path/namespace token, persists Watchlist originals plus per-file intent/verification, reserves `active.json`, and carries strong file identity through rename and rollback. Ambiguous filesystem/database/YAML state never chooses rollback; final target and non-target invariants are checked before releasing the reservation.
- Work-deletion Stage 02 cutover refinement (2026-11-14): the namespace reservation is written before the manifest, and a previously present Watchlist that disappears after replacement is treated as `RECOVERY_REQUIRED`, never as DONE. File and parent-directory fsync barriers are best-effort; Windows/filesystem and physical-power-loss durability limits are explicit, with process-kill recovery deferred to Stage 03.
- Work-deletion locator compatibility (2026-11-14): relative Catalog Artifact locators and status `archive_path` values resolve from the established process CWD, matching archive audit/renumber and Batch behavior. Deletion does not reinterpret them relative to a custom Catalog parent; traversal and reparse checks still run before canonical resolution.
- Work-deletion operation namespace refinement (2026-11-14): the trash operation directory is exclusively created before any snapshot/manifest write. If an external actor wins that name race, Apply stops without touching the existing directory, manifest, marker, or source data.
- Work-deletion recovery/gate (2026-11-14): recovery is an explicit dry-run/apply service and CLI path backed by durable operation history, admission→Catalog→Watchlist locking, exact Catalog/Watchlist before/after fingerprints, and per-file size/SHA/strong-identity observations. Discovery, registration, Batch, and effective-Catalog enqueue recheck the read-only deletion gate after acquiring the Catalog lock; active/pending, malformed, unknown, or manifestless reservations fail closed. Catalog rows marked missing/deleted are still blocked when their recorded ZIP or status locator exists physically, so stale state cannot hide a later Batch collision. Process-kill recovery is isolated-tested; physical power-loss durability is not claimed. Independent Stage 03 review is BLOCKING-0 approved.
- Work-deletion move portability boundary (2026-11-14): destructive no-clobber rename is enabled only on Windows in this initial implementation, where the tested native rename semantics reject an existing destination. Other platforms fail closed before moving; no POSIX check-then-rename guarantee is claimed.
- Work-deletion recovery safety (2026-11-14): recovery dry-run treats SQLite WAL/header/sidecars and hot journals as unknown without creating locks or SQLite files; explicit apply may use SQLite's native hot-journal rollback under the Catalog lock. Recovery manifests require canonical Catalog/Watchlist/namespace bindings and verified backup facts. Catalog deletion compares the full non-target logical fingerprint inside the same transaction before COMMIT, and unknown Catalog tables/columns fail closed. These boundaries are covered by the isolated Stage 03 review-approved suite.
- Work-deletion GUI gate follow-up (2026-11-14): standalone Watchlist editor saves always use an effective Catalog admission/gate identity (`catalog_path` or isolated `catalog.sqlite` default); optional Catalog binding semantics for scope previews remain unchanged. Page, Watchlist, runtime, and worker paths are canonicalized at construction, so delayed workers cannot re-resolve them under a changed CWD. A pending deletion reservation blocks the save, and normal save resumes only after verified gate release. Manifest `active_marker` values are checked against the canonical Catalog namespace. GUI/work-deletion isolated coverage is 95 passing tests; Stage 03 independent review is BLOCKING-0 approved.
- Work-deletion Stage 04 surface (2026-11-14, history support 2026-11-18): direct CLI preview/apply JSON and the archive Work context-menu dialog both invoke the common service. CLI output includes authoritative title/site keys, graph and ZIP/byte counts, operation/manifest identifiers, blockers and warnings; blocked and recovery-required results are nonzero. The Qt dialog previews on a QRunnable, requires explicit confirmation, and applies only the cached canonical Plan; all paths are absolute at owner construction. Defaults are `output/Books`, its sibling `output/Books-history`, `output/crawl-status`, and `output/trash/work-deletion`. History root is independently configurable through `--history-root`, bound into the canonical Plan and fresh Apply, and scanned once alongside Library. Root overlap and duplicate destination root names fail closed. Normal/history ZIPs retain separate root-relative destinations and the same file/ownership checks and recovery intents. Historical status snapshots remain outside the derived normal-sidecar rule. Stage 04's original affected isolated suite was 313 passed with 442 warnings; its full-suite attempt was incomplete because of a Windows async teardown timeout.
- Interrupted-job exit proof (2026-11-18): controller atomically persists `launcher.identity` with token/PID/OS creation identity before opening the start gate. Deletion requires proof for both child and launcher; a live numeric launcher PID with a different verified creation identity is reused, not a writer. Legacy jobs without that file may prove launcher reuse only when its observed numeric creation identity is strictly later than the recorded child's. Unknown identity and malformed/token-mismatched files remain blocked. Windows creation identity uses GetProcessTimes, with a bounded NtQuerySystemInformation fallback for denied process handles; the fallback validates buffer offsets and its internal layout against this process's independent GetProcessTimes identity in the same snapshot. No process name, age, history mutation or termination is used to bypass the gate.
## 作品の終了処理

`gui/work_finalization.py` がWork行から起動し、`maintenance/volume_builder/`
の読み取り専用入力一覧、境界プラン、ZIP検証と公開をWorkerで呼ぶ。
入力一覧は既存Catalog snapshot APIとarchive order plannerを使用する。
取得状況のGUIフィルターは全体のInputInventoryを保持し、未取得・不正・種別未確定かつ有効な
未収録了承のない行を別の表示行配列へ抽出する。選択操作も表示行配列のSourceへ対応付ける。
全体の警告・観測証拠は常に表示する。品質一覧の初期値は `PREFERRED_ONLY` 以外。
品質検査の `maintenance/recrawl.py` は本番全16サイトに明示的なArchivePolicyを持つ。
ピッコマ・チャンピオンクロス・マンガParkのWebP優先/PNG代替も含み、未登録サイトのUNKNOWNを維持する。
不一致ZIPの明示採用は `maintenance/recrawl_apply.py` が品質検査を再利用して
プレビューと再検証を行う。Catalog job lockとWatchlist edit lockの下で
`recrawl_review/` に承認と旧Artifactを保存し、選択したArtifactの指紋を
最新成功Run・旧ArtifactとのCASで一つのSQLiteトランザクションとして更新する。
採用判断は通常のZIP検査に合格し、Catalogの検証日時とWork/範囲・入力・
ポリシーが承認記録に一致したときに有効になる。
`maintenance/png_webp.py` は品質確認の独立したPNG→ロスレスWebP採用操作を提供する。
プレビューは一時ZIPで容量とページごとのRGBA完全一致を検証し、適用時は同じ入力と結果を
再検証する。8bit以下の単一フレームPNG（最大辺16383、1600万画素以下）のうち、色管理・
EXIF解釈を伴わず、単一VP8LとRGBA一致を確認でき、小さくなるものだけを変換する。
未対応・encoder検証失敗・容量増加はPNG保持として理由を表示する。不正PNGの読取失敗は停止する。
変更するZIPの全ステージを先に作り、`recrawl-pending.json` の `kind=png_webp` として
旧Artifact、Item/Source/Run、元ZIP・退避先・ステージ、新旧品質判断をdurableに保存する。
元ZIPをno-clobber退避し、全ZIPの配置後に既存 `adopt_archive_fingerprints()` のCAS付き
単一トランザクションで全選択を更新し、`recrawl_review/` に採用と変換証拠を保存する。
status sidecarは所有・内容を検証してstructured/tokenlessとも保持し、取得履歴を変更しない。
既存のCatalog gateと再取得準備の復旧入口を共有し、commit前は元ZIPへ戻し、commit後は
採用記録を完了する。ファイルや記録の外部変更ではgateを保持して停止する。
PNG以外の画像はデコードせずバイトを保持する。画像metadataの完全保存は保証せず、
ICC/gamma/sRGB/chromaticity/EXIFを持つPNGは安全側に保持する。ステージ作成中の強制終了は
元ZIPを変更しないが、journal作成前の隠し一時ZIPが残る場合がある（暗黙削除・再利用しない）。
公開話・巻一覧と作品名検索の読み取りは `site_adapters/` に置く。
`maintenance/volume_builder/reference_service.py` は取得元と検索の優先順位を
管理し、接続と専用Pageには既存のBrowserSession、AccessGuard、サイト設定を使う。
参照記録はサイト・作品ID・公開URL・巻区間・証拠digestで照合結果と関連付ける。
`volume_reference.work_title_key()` は公開作品の比較と検索語の再試行に限り、NFKC・空白と
`〖〗` / `【】` の表記差を正規化する。作品名・版の注記を保持し、Catalogや参照digestを書き換えない。
ゼブラックの `SearchResultViewV3` は漫画候補(field 1)と小説候補(field 2)を区別する。
小説の存在を検索未完了と扱わず、漫画だけを候補へ渡す。公開エラー(field 4)は停止し、
未知のトップレベルfieldがあれば自動採用を止める。
`matching.py` の別サイト照合は、話番号・連続した分割話・近隣話・副題の整合を確認する。
明示的な話/回の見出しでは漢数字・大字を比較用の話番号へ変換し、元ラベルと分割番号は保持する。
不正・未対応の漢数字を末尾の分割番号へ読み替えず、複合話は従来どおり自動開始から除外する。
公開参照の「第N話 (k)／第N+1話 (1)」は副題なし・k>=2の場合だけ二つの分割話に展開し、
それぞれの連続性確認に使う。複数話を含む入力ZIPや、複合参照行の途中を巻開始には採用しない。
副題内の「2.5次元」のような数値付き語は話番号の小数・日付とは区別する。
別サイト照合で開始位置を提案でき、手動の最終収録話がなく、参照に別冊区間がない場合、
除外後の末尾がreadyな話ZIPなら初期選択する。未取得や不明行の飛ばし読みは行わず、
既存の同一商品ID照合・未解決巻の生成blocker・明示除外の契約を維持する。

名称付き別冊の参照区間は、同じサイト・作品の全話IDと一意な連続したready入力で照合する。
`MappingDraft.supplements` は `Supplement(label, source_ids)` を保持し、`separate_sources` は
別冊入力の印と未確定区間の混入防止に引き続き使う。`planner.py` は範囲・順序・状態・
重複と部分除外を再検証し、別冊を `PlannedVolume(number=None, label=...)` として独立統合する。
番号なしの未確認末尾や別サイト話番号からの推定はしない。参照変更時は自動別冊設定を解除するが、
旧別冊入力の分離guardは再照合まで残し、手動の本編境界へ混入させない。
別冊の全Sourceを明示除外すると本編だけを生成できる。別冊は本編の最終収録話とは独立した
閉じた区間とし、その途中を最終収録話にした矛盾は停止する。
ZIP名は `別冊-<名称>` を順序情報に使い、生成記録には `volume=null` と `label` を保存する。
終了確定でも名称・全入力・全ページを検証する。空のsupplementsは生成digestから省き、旧生成記録を維持する。
通常巻数のフォルダー名検証と巻頭補完・補完証拠は番号付き本編だけを対象にする。

公開はCatalog job lock、削除admission、Watchlist edit lock、出力ルートと
管理記録の排他で調停する。出力先と同一ファイルシステムで全巻をステージし、
ハッシュ検証後に作品フォルダを公開する。処理途中の操作はjournalから検出・
復旧できる。完了manifestはWork、入力IDとハッシュ、計画、明示除外、出力ページ
順とハッシュ、旧完成品の退避先、検証日時を保持する。
`MappingDraft.output_naming`は公開作品名・著者・全巻数・完結チェック・書誌URL/digestを保持する。
`volume_builder/output_naming.py`は既存BOOK☆WALKER公開一覧／著者読取を再利用し、readerは開かない。
通常巻の数値番号が揃わない場合は、同じURL/digestの最新一覧を全件カバーする保存済みの手動商品対応を
`current_mapping()`で開始話bindingとともに検証して利用する。実巻は1から連続、商品は重複なしを必須とし、
著者読取後も再検証する。不足・旧一覧・別シリーズの対応から全巻数を推定しない。
公開一覧に期間限定無料版が混在する場合は自動集計せず、同じ最新一覧に対する確定済みの巻対応を使う。
BookWalkerの`bookwalker_temporary_free_counterpart_title()`は実確認済みの`【期間限定無料】`を
一つだけ除き、他の版表記を保持する。未選択の無料版と、確定済み通常版1商品のタイトルが
空白正規化後に完全一致した場合だけ、その無料版を巻数検証の重複から除外する。
残りの通常商品全件と全実巻の一意な対応・1からの連続・著者読取後の再照合は維持する。
フォルダー名は`作品名_作者名_全NN巻(完結)`、完結チェックOFFでは接尾辞を省略する。
GUIの初回読込・設定保存・商品対応画面の終了時は、名前未設定かつシリーズが一意なら
自動取得し、`save_draft()`のCASで保存する。全巻対応画面の取得済み一覧・代表著者も
`read_output_naming(reference=..., authors=...)`へ渡して再利用できる。
既存の名前は自動更新しない。生成前にも未保存の巻設定をCASで保存してから巻頭承認を読み直す。
旧巻設定の欠損fieldはNoneとして読み、旧生成計画digestも維持する。
再生成は元出力先の不在やフォルダー名変更を明示確認で許可し、旧manifestを
`finalization_history/<Work digest>/<旧operation>.json`へ保持する。旧出力が存在する場合は
ファイル一覧と全ZIPのSHAを再検証してから`.previous-<operation>`へ退避する。
手動復元でdirectory IDが変わっていても、同じ記録先・完全一致の現物と明示承認で再生成できる。
既存出力の変更、所有不明の新出力先、別Work/Catalog/出力ルート、確認後の世代変更は拒否する。
journalの`old_output`で旧名称と新名称を区別し、失敗時は旧名称へ戻す。旧journalはoutputを旧名称とする。

巻頭補完の素材準備・照合・承認は `maintenance/volume_builder/frontmatter*.py` が担当する。
管理ルートの `frontmatter/` にWorkの紐付け、順序付き単ページ素材の世代、
照合候補と明示確定を置く。巻開始Item/Source、版、採用Artifactの先頭画像、素材の順序と
ハッシュで承認を識別する。既存のBookWalker Discoveryが公開一覧と書誌を読み、
通常crawl・Discovery・Batchとは独立して管理情報を保存する。
`gui/frontmatter.py`は表示時と素材準備後に自動照合し、手動指定・既存確定・候補の優先順で
全話統合巻を一括承認する。候補不明はUIで明示し、`confirm_reviews()`の一括再検証・一度の書込を使う。
`frontmatter_matching.py`の`phash255-nearest-sequence-v2`は、各本編画像について素材全件の
全体/トリム/中央距離の最小値で順位を付ける。距離上限72、次点差12、先頭3枚の一意な
最良位置が連続する場合だけ`high`と追加枚数を返す。各画像の最良位置・距離・次点・比較領域・
条件通過を`PageMatch`に保持し、`frontmatter_review.py`が候補とともに保存・再読込検証する。
旧algorithmの自動候補は再利用せず、明示承認は入力snapshotが同じなら保持する。
拡大比較は`gui/frontmatter_comparison.py`が所有し、Workerでサムネイルと表示中の原寸2枚を用意する。
選択変更時は最新の組だけを遅延読込し、古いWorker結果を表示・採用しない。閉じる際は協調cancelし、
Worker完了後に閉じる。`QGraphicsView`で同期拡大/移動・原寸・全体・簡易重ね合わせを提供する。
素材順と本編順を上下に表示し、追加境界と完成品の接続順を常時示す。表示画像の選択と挿入枚数の
指定を分け、確定した追加範囲を親画面へ戻して既存の一括CAS確認を通す。途中ページとの一致から
先頭を指定させず、手動終端・0枚の指定は保持する。
通常の行サムネイルは引き続き可視範囲だけを縮小する。素材の既定枚数は共通定数13枚。
全巻準備表は初期表示で前回要求と13枚の大きい方を使い、画面内の明示編集は保持する。
GUIの素材準備は `frontmatter_bookwalker.py` が共有CDP接続と専用Pageを所有し、
`site_adapters/bookwalker/frontmatter.py` の試し読み限定Adapterで既存の入口検証、
巻き戻し、native capture proofを再利用する。素材AdapterはnativeモードとJPEG優先を維持し、
native取得が返らない場合やCoreからfallback targetを要求された場合はUNKNOWNで止める。
素材出所に`capture_policy=source-native-full-pixel-v2`を記録し、旧policyの素材を再利用しない。
巻頭Adapterだけが公式試し読みの既知2段302転送を検証する。選択商品の
`trial_reading`・同一UUID・正規`?sample=1`リンク、同じ主frameのGET Request連鎖、
中間`viewer.bookwalker.jp/browserWebApi/03/view`の同一CIDと正確な商品`backUrl`、
最終`/03/30/viewer.html?cid=<同一CID>&cty=2`の200をすべて要求する。
Service Worker・未知query/fragment・host/path変更・連鎖欠落は認めない。
通常Adapterの`_entry_content_ids_match()`は従来の完全一致で、巻頭Adapterだけがこの証拠を
使って入口の2箇所の照合を通す。以後の`_initial_content_id`は実ビューアーCIDへ固定し、
native provenance・巻き戻し・ページ変化のCID条件は緩和しない。
取得完了時の`entry-provenance.json`を単巻サービスで再検証し、素材の
`source.trial_redirect`へ保存する。選択商品URL/IDは元のまま保持し、再利用でも転送証拠を検証する。
native画像の寸法検証ではJSの`Math.round()`と同じ正の半端切上げを使用する。
専用Runnerは既存の保存確定後・ページ送り前の
境界で指定枚数への到達を通知し、通常のENDやmax_pages例外を成功として扱わない。
最後の見開きで一時取得が1枚多くなる場合も、管理素材には指定枚数だけを採用する。
Catalog job lockと管理ルート単位の素材準備ロックを持ち、公開直前に巻設定と
紐付けCASを再検証する。画像形式・SHA・順序を既存素材サービスで検証して世代を公開し、
失敗時には一時取得のみを破棄する。
`gui/bookwalker_frontmatter.py` は全巻の対応表、全公開商品の選択、巻別枚数と一括結果を扱う。
URL空欄時の取得と「作品名から探す」は `frontmatter_mapping.find_mapping_reference()` が担当する。
有効な保存済み対応→登録済みシリーズ→作品名検索の順で候補を探す。検索と商品からの
シリーズ解決は `site_adapters/bookwalker/work_search.py` に置き、既存の静的GET観測を使う。
共有CDPの専用Page、AccessGuard、文書間pacing、Catalog/巻頭ブラウザlockを維持し、
先頭24候補までで自動選択の完全性と書誌一致を判定する。HTTP 404の0件は明示件数と
無結果表示で確認する。候補選択後もパンくず・canonical・最新一覧の所属を検証する。
GUIのWorker完了後は入力・Work metadataを再検証し、候補だけでは対応や素材を保存しない。
`frontmatter_mapping.py` は既存の明示巻番号候補を全巻に適用し、保存済みの有効な手動対応を
維持する。公開一覧は一度取得し、`read_mapping_authors()`は実巻1の明示選択商品、
未選択なら有効な保存済みの実巻1対応、なければ公開第1巻の一意な候補を代表として著者を一度取得する。先頭巻を特定できない場合は
実巻1の商品指定を求める。GUIはWorkとの書誌差分と全巻の商品対応を一つの確認で表示する。
`confirm_mappings(expected_authors=...)`は確認済みの代表商品IDと入力/CASを検証し、
公開ページを再取得しない。確認前取得のないサービス呼出しも代表商品の一回だけ取得する。
書誌のauthorityはBOOK☆WALKERとし、対応に`public_series_title`、`public_author`、
`metadata_authority`、`metadata_warnings`を記録する。
代表確認には`public_author_scope=representative_first_volume`と`public_author_source_url`を保存する。
各巻固有の著者を取得したとは解釈しない。ローカルWork metadataの差分は
ブロックせず、Catalog/WatchlistのWork metadataを自動変更しない。
単巻GUIも全公開商品を提示し、全巻表と同じ明示override経路で上下巻等を選択できる。
全巻表での商品変更は当該行を保存対象にする。別巻番号への対応は明示承認と公開巻番号を記録し、
番号不明は`public_volume=None`のまま保持する。既存の単巻CLIは同番号の
候補選択を維持する。`update_mappings()` が各巻の開始入力bindingと全商品の一意性を検証し、
全選択の対応を一つの管理JSON CASで保存する。素材世代・挿入承認は既存digestで失効する。
一括準備は `prepare_bookwalker_volumes()` がCatalog job lockと素材準備ロックの下で直列化する。
巻ごとに入力と未処理巻の確定対応を再検証し、既存単巻サービスで世代を公開する。正常素材の
再利用、失敗・停止・取り消し・未実行を区別し、再実行では正常な既存世代を再利用する。
巻間は設定済みの `inter_candidate_delay_ms` を適用し、待機中も協調cancelを確認する。
補完ONの出力は、既存の公開ロックと管理記録のロックに続いてWork単位の巻頭ロックを
取得し、計画に入った承認・素材を再照合する。既存のステージングと復旧journalで公開し、
巻頭のメンバー証跡を入力話ZIPの収録証跡と区別する。補完OFFでは従来の計画digestと
同じ計算を使う。終了確定は保存済みの巻頭証拠と完成品を検証する。

`maintenance/work_finalize.py` は入力・品質判断・未収録了承を再読込し、生成manifestの
巻構造、入力ID/ハッシュ、ページ順と現在の完成品を照合する。終了確定は生成manifestと
別のversioned receiptを保存し、Watchlistのアーカイブフラグと操作IDを同じCASで反映する。
Catalog側のjournalが二資源の確定状態を証明する。手動解除は操作IDの関連を削除する。

`maintenance/finalization_cleanup.py` は有効な終了記録と現在の完成品で収録済み元ZIPを特定する。
GUIの簡易退避ボタンは既存previewを作り、対象と移動先の確認からapplyまで連続実行する。
空欄時は保存済み完成品パスと既定履歴rootを使い、場所の入力は完成品を移動した場合のoverrideにする。
退避と復元はCatalog CASとファイル移動のjournalを使う。永久削除は退避履歴との照合後に
別の操作として開始し、途中中断時にはファイル不在とCatalog状態を照合して再開する。
