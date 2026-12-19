# Phase実行契約

**PLANNED / NOT YET IMPLEMENTED**。共通契約は [README](README.md)。
各Phaseに入る前に、目的・既知事実/未知・allowed paths・制約・受け入れ条件・
テスト選択・checkpointを [PROGRESS](PROGRESS.md) へ具体化する。
以下の対象を機械的に全再調査せず、既存証拠を使い、差異だけを有界に確認する。

## P0 — 移植差分と非消費の接続確認

**目的:** 同一システム前提の移植範囲を確定し、チケット操作前の条件を固定する。

既知: Championcrossのfree/directと既存レンタル、Younganimal/Hanayumeの
Work/Premium/gacha経路は実装済み。Championcrossの自動消費は未実装。
未知: このサイトでの正確なAPI payload、回復状態、消費後native shapeの証拠範囲。

作業:

- baseline HEAD・dirty files・移植元の現行処理とauthority差分を記録する。
- 専用Catalog/Watchlist/outputを用意し、対象Work/Episode identityを固定する。
- 非消費の有界観測で、auth/current episode/series-access/userPoint/gachaの
  応答形式と `wfRead` / `ifRead` / `rentConf`、cost/term、回復状態を照合する。
- positive auth、`waitAndFree`、`isDisableBonus`、`waitAndFreeRecoveryTime`、
  `bonusValue` / `paidCoin` が何を証明するかを区別する。
  Younganimalの「回復値省略=Work-ready」を根拠なしで他の欠落へ広げない。
- Workの正常payloadとpost-consumption shapeの根拠を記録する。
  既存grantや配信中clientコードで確認できなければ、実消費時の有界確認事項に残す。
  その場合は後続のlive gateを通るまでChampioncrossの消費確認済みとは書かない。

Allowed: 隔離probe/証拠、runbook、対応noteの未実装状態の整理。
Productionのticket有効化・spin・checkout・本文保存はこのPhaseでは行わない。
Probeではmutating requestsを送信前拒否し、pending read tasksも有界cleanupする。

受け入れ: 接続表に各項目を `OBSERVED / USER PREMISE / REFERENCE / UNKNOWN` で記録。
site固有の差異、正確なguard許可条件、未確認post-stateを列挙。
Tests: probe helperを作成した場合のみ必要なResearch/Probe test。
Productionを変更しない場合はpytest不要。次Phaseのtargeted selectionを決める。

## P1 — Work Ticketの入口と永続化

**目的:** Catalogの話URL直行から、1回のWork消費と同一PageのViewerへ接続する。

Allowed: Championcross policy、site内access observer/guard/adapter、対応tests/docs/note。
Premium、他site、generic Batch/Core、capture layout/provenanceの変更は含めない。

実装:

- `quota_resource=work_ticket` / `access_strategy=quota` とtarget identityを受け取り、
  初回goto前にobserver/guardを設置する。
- 1作品1候補、`quota_scope=work / quota_limit=1`、
  `quota_commit_mode=after_observed_consumption` と23h local cooldownを接続する。
- 正の認証、freshな対象話の権利、作品整合、正規「待つと無料で読む」の唯一性・
  可視性・非被覆・操作可能性を確認。直前に再照合し、one-shot latch後に1回操作。
- exact対象checkoutとfresh native grantを有界reconciliationし、
  `get_access_consumption()` へ期限と消費時刻を保持する。固定72hを補わない。
- 同一entry helperをnormal / `initialize_entry_only` から利用する。
  normalは同じPageで既存Viewer、grant-onlyはgate解消と閲覧可能状態を確認して終了。
- direct/free/既存レンタル、各capture前とEND前のaccess再確認を維持する。
  新規grantの証明を、古いDOM badgeやCatalog期限だけで代替しない。

受け入れ:

- normalで1消費→同一Page capture→END/ZIP。grant-onlyはpending・Artifact0。
- cooldown中はentry Pageを作らない。期限切れ後はlive stateを再確認する。
- 既存grantは追加消費0。消費確認後のViewer/保存/packaging失敗でも記録を保持。
- auth欠落、ID不一致、covered/duplicate CTA、wrong/duplicate checkout、
  stale/conflicting native response、403/429、中止、click timeoutを拒否・照合する。
  不明消費で再クリックしない。別話探索やPremium fallbackを行わない。

Tests: 既存 `test_championcross_policy.py` / `test_championcross_adapter.py` と
`test_championcross_viewer_browser.py` を優先拡張し、独立契約が必要なら
site-localなlive-access Unit / ticket browser fileを追加する。
対応Planner/Executor境界で消費・期限・失敗永続化を検証する。
Checkpoint: 実装/人工検証済みとlive消費未確認を分けて記録。material diffをreviewする。

## P2 — Premium / ガチャ / 明示resource pass

**目的:** 最新残数で候補を制限し、正規二段階UIでPremiumを利用する。

Allowed: site内 `premium_access.py`、policy/adapter接続、対応tests/docs/note。
P1のWork消費proofをPremium用に緩めない。

実装:

- supported/ordered resourcesとgrant-only `all` をWork→Premiumにする。
  Premiumだけが既存のper-Work stock resolver hooksへopt-inする。
- optional gacha準備を独立した許可区間に置き、成功/失敗ともspinをreplayせず
  fresh stockで選定する。最初の解決予算は移植元の65秒を基準に明示する。
  各応答・click・reconciliation・cleanupもそれぞれ有界とする。
- 残数NならCatalog順の最大N候補。0は `stop_resource_pass=True`、
  Work-readyやそのWork固有の不適格はそのWorkだけskip。不明残数は停止。
- 各entryでaccount/stock/current identity/accessを再確認する。
  `ifRead` → 1枚/15日間dialog → `rentConf` を各1回、選択話1件・coin0のcheckoutだけ許可。
- fresh同一account、1枚減・coin不変、`purchased` grantと正のnative expiryで確定。
  最後の1枚は当該候補を完了してからpassを終了する。
  Premium用native期限をWork用fallback/capに通さず、Work resource stateは作らない。

受け入れ/Tests:

- 大量候補でもstock上限を超えてentryしない。stock0ではentry Pageを作らない。
- Work-readyでPremiumを使わない。pass間で消費・grantを反映して再計画する。
- gacha absent/used、popup即時/遅延、結果0/正/不明を必須にしない経路、
  spin失敗後read-only回復、fresh stock不明、guard/cancel、同一実行の再spin防止を人工検証。
- cost/term/ID/account変化、stock矛盾、coin変更、duplicate checkout、
  post-debit Viewer失敗、last ticketを人工検証。実在庫を使い切って試さない。
- site固有Premium browser testsを追加し、既存
  `test_younganimal_premium_browser.py` / `test_hanayume_premium_browser.py` /
  `test_optional_daily_gacha_browser.py` から必要な回帰を選ぶ。
  未作成fileを実行済みとして報告しない。

Checkpoint: P1回帰・P2 targeted/Integrationとmaterial diff review。
本番で未確認のspin/消費後shapeはP4へ明示的に引き継ぐ。

## P3 — Discovery / active grant / Batch整合

**目的:** 取得した権利を再Discovery後も正しく扱い、通常Batchとgrant-onlyを整合させる。

Allowed: 必要最小限のsite discovery/access/rental/policy、境界tests、docs/note。
登録・preview・position・Watchlist scope・Catalog schemaは変えない。

作業/受け入れ:

- Full/IncrementalでWork/Premiumの期限付き権利を対象話へ結び付け、
  public/history/nativeの矛盾はfail-closedとする。native `purchased` をownedにしない。
- 現行のdisplay countdownによる保守的な期限証明を維持し、native証拠を追加する
  場合はexact identity、freshness、有界timer、expiryの更新/clear/preserve条件をtestする。
  不明データで期限を伸ばしたり、新しい正確なgrantを理由なく消したりしない。
- 有効なgrantはdirect、新規ticket消費0。正に失効確認した場合はPolicyへ戻す。
- paid表現のactive Premium rentalに対応する必要がある場合、期限付きdirectだけを
  最小追加する。paid/unknownの新規消費を許可しない。
- DiscoveryからCatalogへ直接writeしない。手動使用の検出だけでWork cooldownを推定しない。
- normal/explicit grant-only各resource/all、既存の公開無料化による再Discovery/再計画、
  cooldown/limit/skip/pass exhaustionの伝播を既存orchestrationで検証する。

Tests: Championcross Discovery Unit + browser、Viewerのfree/rental/direct回帰、
policy、関連Batch/Executor/CLIの境界を選択。GUI/登録を変えなければ既存registration
browserを最終affected確認に含めるだけで、新GUI操作やフラグを追加しない。
Checkpoint: authorityの「自動利用非対応」を新しい実装範囲に合わせて同期しreviewする。
site-local内容だけなら `note/00_core.md` の更新は不要。共通契約を変えた場合は同期する。

## P4 — 有界live E2E / 成果物監査 / 最終gate

**目的:** 人工検証と区別して、実サイトの消費・同一Page取得・再閲覧を確認する。

実行前にPROGRESSへ有効な実行許可の範囲、対象Work/Episode、消費上限、
spin上限、実使用数、exclusive live operator、専用保存先を記録する。
未定義の消費枠を他サイトのrunbookから補わない。

順序:

1. P0〜P3の必要テスト・reviewが完了していることを確認。
2. 専用DB/Watchlistで対象を限定し、`batch plan` と消費前identity/stockを監査。
3. 必要最少の新規Work/Premiumを、normalとgrant-onlyへ割り当てて検証する。
   消費後shapeが未確認なら最初の1操作を証拠gateとし、違えば停止して該当Phaseへ戻す。
   許可不足や既に使用済みのガチャは未検証として残し、追加操作で埋めない。
4. Normalは同じPageでcapture→END→ZIP。全画像decode、manifest順/件数、
   body coverage、ZIP CRC/構成/hash、Source/Item/Artifactとの対応を監査。
   先頭/中間/最終本文を確認し、未証明のoriginal response-byte provenanceを主張しない。
5. Grant-onlyはSource expiryとresource記録、pending、画像/Artifact0を確認。
   PremiumがWork cooldownを変えないこと、Workが作品単位で記録されることを確認。
6. Full/Incrementalで権利を再観測し、既存grantのdirect再取得で追加消費0を確認。
   failed取得を成功扱いせず、confirmed consumptionとcontent completionを分ける。

最終affected selectionは全Championcross Unit/browser、変更が伝播したBatch/CLI境界、
移植元の関連Work/Premium/gacha回帰。targeted→affected→Integrationの順で行う。
shared変更・cross-site refactor・影響不明が出た場合はfull suiteを実行する。
site-localに収まった場合はfull suite未実行理由を記録する。
`ruff check src tests` と変更対象 `git diff --check` を可能なら実行し、
既存dirty設定由来の失敗を修正対象に混ぜない。skip件数と理由を必ず集計する。

完了gate: 必要なレビューのBLOCKING 0、対応note/README/authority同期、
消費と不明操作のledger一致、確認できたE2Eの証拠。独立Testerを使う場合は
検証出力だけを書き、productionを変更しない。未実施・外部阻害は
`NOT VERIFIED / BLOCKED` とし、成功扱いにせず範囲と次の確認を最終報告する。
