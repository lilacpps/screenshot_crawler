# ebookjapan purchased-only Discovery - current implementation

## タイトル全体の空白・全半角正規化と区切りなし巻番号（2026-12-12）

『さらば、佳き日』7巻（Item 60831 / Source 61138、`A002794566`）は、一覧captionの
`さらば、佳き日（7）` と、同一商品の表紙alt/Readerの `さらば、佳き日7` の違いで
本文取得前に停止していた。失敗ReaderのHTMLと、既存sessionによる同一一覧のGETで、
その表記差および同じA-IDの静的購入済み証拠を確認した。旧cover resolverがbaseと巻番号の
間に空白を要求していたため、従来からある全文正規化の前段でaliasを作れなかった。

現在は明示的な `作品名(N)` のcaptionと同一商品coverから、既知のbare-number/kan-volume/
kan-volume＋特典形式を、全文のNFKC＋Unicode空白除去後に照合してaliasを作る。
作品名を個別ハードコードしない。数字で終わる作品名の区切りなし表記は境界が曖昧なため、
既存の明確な区切りによる証拠がないと受け入れない。別巻・ゼロ埋め巻・異なる作品や
未確認の特典・cover欠落は従来どおり拒否する。

タイトルの比較は位置を問わず半角/全角空白、Unicode空白、tab/改行を除去し、
全角英数字や半角カナ等をNFKCで正規化する。巻番号、括弧、特典の内容は勝手に削除しない。
一覧の安定化signature（rights tuple内のtitleを含む）とclick直前のcover alias比較に
残っていたraw比較も同じ正規化へ統一した。保存metadataは元の表記を保持する。
購入済みbadge、認証、商品path、Reader route、slot/画素/ENDの条件は変更していない。

旧コードのhelper/Chromium失敗5件を再現し、空白・全半角だけが変わる安定化/直前再確認も
追加で旧コードの失敗2件を再現した。検証は `.tmp/ebookjapan-saraba-20261212/`。
修正後の隔離Runnerでは同じ購入済み商品で `さらば、佳き日7` をpinして1ページを保存し、
`max_pages=1` で意図的に停止した。全巻のEND/ZIPは未検証。通常Catalog/Watchlist/既存ZIPは
変更せず、新規購入・basket操作も行っていない。
1ページは1440×2048 WebPで、Pillowデコードとmanifest SHA-256一致を独立確認した。
安定化/直前再確認を含む最終targeted 41件がpass、skip 0。
Adapter Unitと生成Reader browser Integrationの最終affected 382件もpass、skip 0。
変更箇所Ruffとdiff checkはpass。全体Ruffは未変更のマンガPark関連DTZ001が2件残る。
Full pytest/Research/他サイトIntegrationは未実施。Discovery/source-capture独立Integrationの
再実行も、変更が取得時のタイトル照合に限定され、Discovery/画素処理を変えていないため省略した。

## 特典付きの巻タイトルと同一カードの表紙証拠（2026-12-12）

『雑貨店とある』4巻（Item 60829 / Source 61136、`A002800126`）は、
購入済み一覧の `雑貨店とある（4）` と、同じ商品の表紙alt/Readerの
`雑貨店とある　４巻【特典付き】` の違いで、本文保存前に停止していた。
共有CDPの専用Pageで、静的購入済み証拠・認証・安定したカードと通常の読む操作を
通して同じエラーを再現し、Reader `1/167` を確認した。
表紙タイトルに含まれる特典表記に従来の巻タイトルparserが対応せず、cover aliasが
`None` になっていた。Catalogのタイトル変更や別商品の選択で回避する問題ではない。

現在は既存の同一カードcover resolverで、既知の ` N巻【特典付き】` を扱う。
exactな `【特典付き】` を巻番号の構文解析時だけ取り除き、作品名と巻番号が
短いcaptionに一致するときだけ、特典表記を残した完全な表紙altをaliasとして返す。
Reader照合時に特典表記は取り除かない。実タイトルはその完全なaliasと正規化後に
一致する必要があり、その後は実Readerタイトルをpinして全文一致を維持する。
別作品/別巻/ゼロ埋め巻/異なる特典/特典欠落/重複suffixや不一致coverは拒否する。
他の特典suffixへの一般化、商品固有タイトルのハードコード、購入・trial fallbackはない。
静的所有・認証・カード安定/直前再確認・商品/Reader route・本文/画素/ENDの検証条件は維持する。
CLI/config/output/metadata形式とDiscovery/Coreは変更していない。

人工Unit/Chromiumで旧コードの2件の失敗を再現し、修正後のtitle対象31件はpass、skip 0。
生成Readerでは購入済み入場、本文取得、END、ZIPに加え、別巻・別特典・特典欠落・
cover不一致で保存/完成しないことを検証した。実サイトの再現は0ページ保存で、
通常Catalog/Watchlist/既存ZIPは変更していない。証拠は `.tmp/ebookjapan-title-20261212/`。

修正後は同じ実サイトの購入済み商品を隔離した通常Runnerで実行し、完全な特典付きタイトルを
pinして最初の1ページ（1350×1920 WebP）を保存した。`max_pages=1` による意図的な停止であり、
全167ページのEND/ZIPは未検証。PillowのデコードとmanifestのfingerprintへのSHA-256一致を
独立確認した。必要な既存Readerのuser/購入済み確認/connect/open_book POSTだけを許可し、
新規購入・basket操作は行っていない。通常Catalog/Watchlist/既存ZIPへの書込みはない。
実サイトのbefore/afterと1ページ監査は同じ証拠rootに保存している。
ebookjapanの全Unit/生成Chromium Integrationは610件pass、skip 0。
変更箇所Ruffとdiff checkはpass。全体Ruffには既存のマンガPark関連DTZ001が2件残る。
Full pytest/Research/他サイトIntegrationはsite-localのタイトルhelper修正のため未実施。

## Author/new-arrival terminal without i2i (2026-12-10)

Both attempts of the 06:23 normal Batch for 『よぅ、アクアリスト』3巻
(Item 60670 / Source 60977, `A006180262`) saved all 203 pages and then timed
out in `wait_for_change`. Both manifests contain exact ordered ordinal coverage
202 through 0 with 203 C/WebP parts (`failed-coverage.json` in the verification
directory below). The earlier capture budget fix was active. Both
saved terminal diagnostics and a bounded shared-CDP reproduction show a
fully hydrated 12-action `.book-last-dead-end` with no i2i section. The old
classifier required i2i before partitioning any actions, leaving an empty
partition even after all three native header buttons appeared. Waiting
longer cannot make that unsupported structure pass.

The new `author-arrival-only-v1` variant accepts only the observed five
direct children in order: review, exact nested dead-end marker, coupon/lottery
group, new arrival, and author recommendations. Both recommendation sections
must use the sole classless DIV wrapper. Author heading/item URLs must match
the same-origin author-list/series routes; new arrival must use the exact
arrival-alert heading and one product item. The sole native header must be a
DIV directly inside the sole direct Reader UI DIV. All three header actions,
coupon/lottery/review actions, both arrival links and every author heading/item
link must be visible and exhaustively partitioned. Unknown/outside actions,
extra/duplicate/reordered modules, changed markers, malformed/hidden links,
modals and incomplete page-slot coverage cannot produce verified END.
Existing i2i-bearing profiles retain their i2i requirement. Header hydration
can wait only within the existing bounds; timeouts and acquisition settings
are unchanged. Safe diagnostics include the variant, structural proof,
direct-child count and expected author action count.

Before/after live probes reached the same final ordinals `[1,0]` through the
native seek control, then made one normal left-edge advance without captures
or Catalog/Watchlist writes. The former predicate returned UNKNOWN; the new
frame and Python END predicates passed with 12 classified actions and no
unknown actions. Evidence: `output/verification/ej-terminal-20261210/before.json`
and `after.json`.

The separate full-volume production Runner then saved all 203 pages as
1440 × 2048 C/WebP parts and reached verified END after 1,297 ms of terminal
hydration. The final sample has complete coverage, the five validated modules,
12 classified visible actions, three native header controls and no unknown
actions. Independent manifest inspection confirmed exact ordinal order 202
through 0. All 203 files passed decode/dimension, encoded SHA-256, decoded
RGBA and recorded source/output hash checks. Packaging produced a ZIP with
exactly the manifest's 203 images; every archived payload hash and ZIP CRC
passed. The full acquisition plus audit/packaging took 1,573.61 seconds.
Evidence, retained manifest/page proofs and ZIP are under
`output/verification/ej-terminal-20261210/`; `full-report.json` records the
terminal samples, per-file audit and archive path/hash. The archive SHA-256 is
`15183e1071e0f7d7b4196388f2090902c407c5ee62461be3e50c4f7e5651d9dc`.
The dedicated Page closed. Catalog/Watchlist and the original failed runs
remain unchanged. This is an isolated full-volume Runner/ZIP verification,
not a normal Catalog Batch completion or a new resume/promotion path.

Validation: all ebookjapan Unit and generated Chromium Integration tests passed
599 cases with zero skips (`output/verification/ej-terminal-20261210/pytest-affected.log`).
Coverage includes the new profile's Runner-to-END/ZIP flow, exact sequence
coverage, visible-canvas rejection, bounded partial-header hydration and
unknown/duplicate/reordered/outside/malformed-action rejection. Restoring the
old predicate fails the new generated terminal fixture (`test-before.log`);
after the fix its normal/delayed/opacity-hidden flows pass (`test-after.log`).
Targeted Ruff and whitespace checks pass. Whole-tree Ruff retains the two
pre-existing Manga Park DTZ001 findings. Full pytest and Research tests were
not run: this is a site-local terminal change with no research-helper or
shared production changes.

## Capture budget for native spreads (2026-12-10)

The 2026-12-10 05:47 normal Batch for 『よぅ、アクアリスト』3巻
(Item 60670 / Source 60977, `A006180262`) stopped before saving the cover
with `ebookjapan unverified D capture is disabled`. A bounded shared-CDP
Runner reproduction exposed the preceding `capture_page` timeout: the cover's
paired compositor/source/ROI/encoding work took 15.97 seconds against the
default 10-second capture budget plus 2-second Runner grace. Synchronous pixel
and encoding work can delay delivery of cancellation. Runner then requested
generic capture targets, which this adapter correctly rejects.

`get_capture_timeout_ms()` now returns at least 60,000 ms, preserving a larger
caller budget. This uses the existing site adapter hook and requires no CLI or
YAML change. The 15-second page-change wait, bounded frame/source-body waits,
pixel/ROI and repeated-D proof, atomic spread return, access guards and
generic capture-target rejection retain their existing contracts. Runner's
configured timeout grace still applies. Expiry can still stop acquisition;
the budget is not an unbounded wait or a new fallback/resume path.

After the fix, the same owned volume's normal Runner saved its cover and first
spread as three 1440 × 2048 C/WebP pages. Cover capture took 11.30 seconds and
spread capture 19.77 seconds, then `max_pages=3` stopped the run as requested.
The verification uses isolated output under
`output/verification/ej-capture-20261210/fixed/`, with timings in
`fixed-report.json` in its parent. The dedicated Page closed and no Catalog or
Watchlist data was written. That initial bounded check verified acquisition
only. The subsequent full-volume END/ZIP verification is documented above;
normal Catalog Batch completion was not performed by either isolated check.

The generated Chromium Runner-to-ZIP regression injects a 1.1-second capture
delay against a one-second page-change budget with zero grace. Restoring the
former inherited capture budget reproduces the same generic-target rejection;
the new budget passes the real paired-D/source/ROI capture and verified END/ZIP.
The three live outputs passed independent decode, dimension, file SHA-256 and
decoded RGBA hash checks against their recorded source/output proof
(`output/verification/ej-capture-20261210/audit.json`).

Validation: the affected ebookjapan Unit/local Chromium Integration selection
passed 568 cases; the added slow-capture Runner-to-ZIP case passed separately
(569 ebookjapan cases total). Three shared Runner timeout/fallback regression
cases also passed. No tests were skipped. Evidence logs are
`output/verification/ej-capture-20261210/pytest-affected.log` and
`pytest-slow.log`; the expected pre-fix failure is in `pytest-before-fix.log`.
Targeted Ruff and changed-file whitespace checks passed. Whole-tree
`ruff check src tests` still reports two pre-existing Manga Park DTZ001
findings. Full pytest and Research/Probe tests were not run for this narrow
site-local change; no shared production or research helper was changed.

## Wrapped book-last terminal sections (2026-12-09)

Normal direct Batch for 『あそびあそばせ』14巻 (Item 60668 / Source 60975,
`A003599552`) saved all 146 pages, then stopped at `unknown-terminal-marker`.
The saved diagnostics show complete ordered coverage, unchanged Reader identity,
zero visible body canvases and the scoped `.book-last` shell. The failure was
an unsupported terminal layout: eight sections instead of seven, recommendation
heading/list wrappers, and a native header inside `.comic-viewer__ui`.
The exception's generic "changed identity" wording did not indicate an actual
product or document mismatch in this case.

The classifier retains the existing seven-module profile and adds
`wrapped-recommendations-v1`. This variant requires the observed sole classless
`DIV` around each i2i, author and for-you recommendation heading/list. Author
headings must target the same-origin `/lists/authors/<id>/` route; each list item
must target `/books/<series>/`. An optional eighth new-arrival section uses the
same wrapped layout, the exact `/mypage/arrival-alerts/all/` heading and one
`/books/<series>/<product>/` item. No other direct inner child is accepted.
The native header is a `DIV` directly inside the sole direct
`.comic-viewer__ui` `DIV`; its bar/menu ancestry and all three visible native
controls remain required. Missing/partial header or required controls wait only
within the existing 20-second bound. Unknown/outside actions, duplicate or
malformed sections, modal state and incomplete coverage cannot produce END.

Recommendation sections can be below the viewport on the tall terminal page.
For this structurally validated variant, the exhaustive visible action partition
must match each section's actual visible count, including zero. It no longer
requires a visible author, for-you or new-arrival link when that section is
outside the viewport. No scrolling, recommendation/next-volume clicks or
inferred native page numbers are introduced. Safe terminal diagnostics include
the fixed variant and per-section visible counts. Existing CLI/YAML and capture,
source/pixel, access and coverage contracts are unchanged.

A bounded shared-CDP check reproduced the original failure, then entered the
same owned product at 1/146, used the native seek control for the final single
ordinal 0, and made one normal left-edge advance. The updated frame predicate
and Python END verifier passed with 15 fully classified visible actions, three
native header controls and zero unknown actions. Author, for-you and new-arrival
actions were below the viewport and correctly counted as zero. Evidence:
`output/verification/ej-terminal-20261209/live.json`. The dedicated Pages closed;
the probe made no capture calls or Catalog/Watchlist writes. This verifies the
terminal predicate, not a new full-volume Batch or ZIP. Existing failed-run files
are retained; there is no new resume or automatic failure-to-completion path.

Validation: all ebookjapan Unit and local Chromium Integration tests passed
564 cases with zero skips. This includes wrapped terminal Runner-to-ZIP flows,
off-viewport recommendations, optional arrivals, incomplete coverage, bounded
partial-header waits and malformed/duplicate/outside-action rejection. Log:
`output/verification/ej-terminal-20261209/pytest-affected.log`. Targeted Ruff and
changed-file whitespace checks passed. Whole-tree `ruff check src tests`
reported two pre-existing DTZ001 findings in Manga Park discovery/policy tests.
Full pytest and Research/Probe tests were not run for this site-local change;
no research helper was changed. Full-volume live reacquisition remains untested.

## Native 1440 × 2048 Reader pages (2026-12-06)

Batch diagnostics for Item 60659 / Source 60966 recorded a purchased Reader at
its first content frame with zero pages saved. The selected 1440 × 2048 canvas
exceeded the former 2,000,000-pixel limit during viewport fitting. The
adapter now uses one 2,949,120-pixel limit per part for viewport fitting,
compositor PNG decoding, and source ROI reconstruction and output. Oversized
PNGs are rejected before pixel decoding. The 4096 CSS-pixel per-axis viewport
limit and the existing frame, surface and pixel proof rules still apply.
Normal Batch uses the new limit automatically through its existing settings.

A generated Chromium regression reproduced the failure with the former limit
and verified C WebP output at 1440 × 2048 after the fix. A unit regression
checks that a 1441 × 2048 compositor PNG is rejected before decoding. In
shared Crawler Chrome, a bounded production Runner with the same target
identity as Batch saved the owned volume's cover and first spread as three
1440 × 2048 C WebP pages. The saved file and decoded RGBA hashes matched the
manifest for all three pages. The Runner stopped at the explicit
`max_pages=3` guard. The isolated manifest is in
`output/verification/ej-canvas-20261206-runner-041631244729/`. This run
performed no Catalog writes. Full-volume END and ZIP creation were outside
the verification scope. The ebookjapan Unit and Integration selection passed
505 tests with zero skips, and Ruff passed.

## Archive check and recrawl preparation (2026-11-29)

`python scripts/prepare_recrawl.py --site ebookjapan --show-all` checks completed
Catalog items on active Works. Add `--work-key` for exact Work scope or
`--item-id 60654` to select an Item. Use `--watchlist` for a separate Watchlist.
After the normal ZIP integrity checks, an archive with all page extensions
`.webp` is `PREFERRED_ONLY`, with case ignored. Any PNG is a fallback, including
on the cover and final page. Any unexpected format is `UNEXPECTED_FORMAT`.
The scanner checks extensions and ZIP CRC without decoding page pixels.
The default is a dry-run. Explicit `--apply` shares the GUI's recoverable backup
and Catalog `pending` workflow for selected candidates. See [Core](00_core.md).

The live Catalog dry-run for 『暁のヨナ』48巻 (Item 60654) reported
`FALLBACK_INCLUDED` with 229 PNGs and one recrawl candidate. The separately
generated WebP ZIP passed the same archive check as `PREFERRED_ONLY` with 229
pages. The Catalog SHA was unchanged by the dry-run. Apply behavior was
verified on isolated synthetic Catalogs and ZIPs. The prepare-recrawl Unit
selection and Batch sidecar regression passed 113 tests with zero skips.

## Source ROI capture with quarter-turn tiles (2026-11-29)

Purchased Reader capture supports the integer 1:1 tile layout observed in
『暁のヨナ』48巻. The viewer calls `rotate()` with 90, 180 or 270 degrees and
restores the identity with `setTransform(1,0,0,1,0,0)`. The hook checks each draw's
actual matrix and default paint state, maps the tile to canvas coordinates, and
records its orientation. It accepts floating-point error within `1e-12` in the
linear matrix coefficients and requires zero translation. The Python proof
maps implicit right/bottom canvas clipping back to the source crop, then
requires all tiles to cover the target exactly once. Left/top or fully outside
tiles, scaling, unsupported paint operations and other transforms fail the
source proof. The existing per-spread screenshot fallback and access, reset,
response-binding and pixel-equivalence guards still apply.

For rotated results, `source_roi_proof.roi_quarter_turns` is parallel to the
existing six-integer rows. Each row records source x/y, destination x/y and the
unrotated source crop width/height. Its orientation is the count of clockwise
90-degree turns on paste. The geometry hash covers the rows and orientations
for this layout. Both same-frame D references still have to pass the existing
comparison, and output must round-trip losslessly. The existing CLI and YAML
settings select this capture automatically.

The original 229-page ZIP for volume 48 contains 764 × 1200 D PNG pages. A
before-fix live reproduction matched its cover and first spread byte for byte
and returned `source-paint-state-unsupported`. The volume's observed source
layout uses 228 tiles per part, including right/bottom tiles that extend past
the canvas. A post-fix live sample saved the cover and first spread as three
C WebP pages at 764 × 1200, with RGB deltas at most 2 against the two same-frame
references and exact alpha and encoding round-trip.

The isolated production Runner then reached verified END at 229/229 pages of
the same owned volume and packaged all 229 as 764 × 1200 C/VP8L WebP pages, with
zero D fallbacks. The ZIP and retained manifest are under
`output/ej-yona-webp-20261129/`. The post-package audit verified ZIP CRC, page
order, decoded dimensions, encoded and RGBA hashes, and rotated ROI hashes for
all pages. Both current D references matched the original archive's decoded
RGBA on all 229 pages. The new pages had zero alpha mismatches and zero pixels
over the RGB tolerance. The new ZIP is 87,057,167 bytes (SHA-256
`e90e1631a8038f3c6d05e53bb4293b0195381a0f632c1f325241bf504b5895be`). The original
ZIP still matches the Catalog SHA-256. The acquisition used a dedicated Page
on the shared Chrome session and wrote neither Catalog nor Watchlist data.

The generated Chromium regression covers mixed rotations, clipped edges and
rejection of an unsupported transform even when the final pixels look the same.
The complete ebookjapan Unit and Integration selection passed 476 tests with
zero skips.

## Common Batch retry boundary (2026-11-22)

Normal CLI/GUI Batch can retry an eligible acquisition timeout once on a fresh
Page/Adapter, using the same target and freshly validated non-consuming direct
access. If both attempts end in eligible acquisition timeouts, both Pages close,
and both CrawlRun failures are saved, the Item remains pending and later
candidates can run. AccessGuard rejection, UNKNOWN/proof/guard
errors, cancellation, output/Catalog failures and grant-only never retry. New quota
intent cannot replay; only confirmed observed consumption with a persisted grant
can authorize direct recovery. First-attempt diagnostics/history remain; final
candidate counts and --limit count once. See [shared current behavior](00_core.md#normal-batch-single-retry-2026-11-22).
Adapter navigation/capture proof is unchanged. Local synthetic/browser coverage
is available; no new real-site retry verification was performed.

For a non-consuming direct `UnknownPageStateError`, normal Batch may skip the
episode for the current run after recording the failure and closing the Page.
The product must match the purchased viewer bound on entry. A visible body
canvas outside terminal slots and no access prompt allow the skip.
This check is covered by a local browser fixture.

## Discovery target pacing (2026-11-13)

CLI/GUI Discover uses shared `discovery_inter_target_delay_ms` (3000 ms in
the root YAML) after this target closes, only before another target starts.
The first/single/final target adds no delay; site changes retain the previous
site setting. Existing listing-page waits remain independent. See
[shared runtime details](00_core.md#phase-1-runtime-settings--pacing).
Synthetic CLI/worker ordering is verified; live timing is unverified.

## Page-turn pacing and bounded performance measurement (2026-11-10)

The distributed `crawler.yaml` explicitly sets `sites.ebookjapan.page_turn_delay_ms=0`.
This removes only the extra post-save fixed delay (previously the missing-site
default of 1000 ms per logical page/spread). Source/ROI proof, paired D
screenshots, readiness, frame/identity/surface guards, navigation-change wait,
retry/timeout/max-pages guards and access-stop behavior are unchanged.
The inter-candidate delay remains 3000 ms. Other site settings and the shared
missing-site default remain unchanged. A separately supplied runtime file or
explicit CLI override may still select a different delay.

The original bounded normal Runner measurement used the owned Angel 10 cover
and three spreads (seven pages) at native initial 1904 x 985 / DPR 1. All
seven outputs were C/WebP; all output hashes, decoded dimensions/RGBA and
recorded C proofs passed independent checks. Three spreads averaged 2.603 s
inside `capture_page`: 0.824 s for four Locator screenshots, 0.104 s for PNG
decode, 0.119 s for source body/decode/ROI, 0.161 s for full-pixel comparison,
0.424 s for lossless WebP encode/roundtrip and 0.971 s for remaining checks and
waits. These categories are disjoint; the state-check value is a residual,
not a dedicated wait timer. The extra fixed delay averaged 1.003 s and
normal advance/change wait 0.268 s per spread outside capture. These are
small-sample timings, not full-book throughput guarantees. Evidence:
`output/ej-performance-20261110/run-072620/summary.json` and `report.json`.
Timers forward original calls in a separate probe process; no Catalog writes
occurred and only the owned Page was closed. This result measured the old
1000 ms setting.

The zero-delay normal Runner check subsequently passed for the same seven
pages, all C/WebP and all seven byte-identical to the earlier run. Independent
hash/decode/dimension/source-RGBA/proof checks passed 7/7. Four post-save pacing
calls totaled 43 ms at the configured zero delay (browser round trips remain),
compared with 4020 ms previously. The two measured normal-spread capture-start
intervals were 2.404 and 2.903 s. The complete bounded Runner took 17.302 s
including entry, versus 26.515 s previously; this total difference also
includes initialization/cache/capture variability and is not all attributable
to pacing. Evidence: `output/ej-performance-20261110/run-073505/summary.json`
and `report.json`. This is first-seven-page evidence only, not END/ZIP or a
full-book timing guarantee. No Catalog writes occurred; the owned Page closed,
existing Pages remained open and adapter source hashes were unchanged.

Targeted validation: eight runtime configuration tests (explicit zero for
ebookjapan/Piccoma, defaults and invalid delays) and two Runner pacing/stop
tests passed; zero skipped, 45 unrelated cases deselected. The first pytest
attempt hit eight temporary-directory setup errors; rerunning with an isolated
workspace `--basetemp` passed. Ruff on the changed test and diff whitespace
checks passed. Full pytest and generated-browser Integration were not rerun
for this configuration-only change; bounded actual-site verification is above.

## Current same-URL source candidate selection (2026-11-10)

Normal capture now validates multiple source responses instead of rejecting
their count before image comparison. The production path uses
`SourceRequestLedger.load_current_src_candidates()` to freeze a cohort of at
most four requests for the current source Image's exact `currentSrc`. Each
request and response must belong to the current document, have exact held
object identity, and meet the existing loaded HTTP 200/non-redirect WebP
contract. A retained old-document request, unfinished response, duplicate
response event, body failure, AccessGuard stop or navigation cannot be silently
discarded to manufacture a unique match. Up to 8 MiB encoded bytes and five
seconds total body-read time are allowed per URL cohort; each body is attempted
once and no network fetch/retry is introduced. At most two URL cohorts are
needed for a spread. Existing per-source/target pixel and ROI limits remain.

Identical body bytes share one decode/ROI/comparison. Distinct bodies are
decoded sequentially and reconstructed with the current source dimensions and
complete current part ROI rows, then checked against both exact D references.
One passing candidate may be adopted. If several pass, their reconstructed
output RGBA must be exactly equal; different outputs that both satisfy the v2
tolerance remain ambiguous (`source-candidate-output-ambiguous`). Exact output
equality is per selected part and does not claim equality of unused atlas
pixels. No passing candidate returns `source-pixel-equivalence-failed`.
Expected unavailable/ambiguous/over-budget proof retains atomic fresh D spread
fallback. Each part is verified separately; a failure never emits a partial C
spread. Route/document/source/target/reset/access fatal gates remain in force.
The exact request cohort and each held response binding are revalidated after
body reads, after D capture and before C return. A late new request invalidates
the attempt without trying to chase an expanding cohort.

The per-part safe response proof now includes `candidate_count`,
`verified_candidate_count`, `selection_status` (`unique_request`,
`unique_verified_candidate`, `equivalent_bytes`, `equivalent_verified_pixels`),
and `candidate_policy_revision=ebookjapan-response-candidates-v1-20261110`.
No URLs, body bytes or pixels are persisted in these fields. This is C / source
ROI-derived output evidence; the selected request ID identifies its verified
input and does not assert which equivalent HTTP event populated the Image.
The v2 pixel policy and lossless roundtrip remain unchanged. No CLI/config or
Core/Batch/Catalog change is required. The old strict single-request binding
helper remains available, but normal capture uses the cohort API.

The user's 2026-11-10 06:11 run remains a historical failed run with 281 C and
six D parts (sequences 8–13, `source-request-ambiguous`); its files/classification
are unchanged. Bounded normal Runner live verification on that same owned
Angel 10 saved 15/15 C/WebP parts, including sequences 8–13, and stopped at the
unchanged `max_pages=15` guard. The independent saved-output decode/dimension
and RGBA-hash checks passed for all 15. This live attempt had one request per
selected source, so it did not reproduce the historical duplicate condition;
multiple real Image requests are verified by generated-browser tests instead.
There were no Catalog writes, and the owned Page closed with the shared page
count restored. Evidence: `output/ej-candidate-fix-20261110/live-report.json`.
This establishes neither full-book END nor ZIP completion. The existing user's
Catalog, Watchlist and original output are not rewritten by this verification.

Validation for this change: 129 Unit cases passed across the adapter,
source-capture, source-observer and source-pixels files; 239 browser Integration
cases passed across source-capture, source-hook and Viewer files, zero skipped.
The generated browser tests exercise real same-URL Image Request/Response
duplicates, distinct rejected bodies, byte-different exact-pixel equivalents,
and an atomic two-part spread. Unit cases additionally reject differing
within-tolerance passing outputs, late cohort/response changes, old documents,
unfinished responses and candidate/byte-budget overflow; candidate order is
tested both ways. Ruff (`src tests`) and whitespace checks on changed files
pass. The first broad Integration attempt had 29 temporary-directory setup
errors; the complete rerun with an isolated workspace `--basetemp` passed all
239 cases. Logs: `output/ej-candidate-fix-20261110/pytest-unit-v1.log` and
`pytest-integration-v1.log` in the same directory. Full pytest and a full-book
END/ZIP rerun were not performed: this is a site-local capture-selection change,
covered by the affected Unit/Integration group and the bounded live check.

> **Current source ROI comparison policy (revision `ebookjapan-owned-source-roi-v2-20261109`):** Each of the two exact D RGBA references is checked independently. A pixel is over tolerance if any RGB component differs by more than 2; the count passes only when `outlier_pixels * 10000 <= width * height` (equality accepted). Counts are union pixels, not channel counts or summed RGB deltas. Safe per-part proof includes both reference counts, total page pixels, half-open over-tolerance bounding boxes, the denominator/expression and max channel delta. There is no mean-error or cluster/location threshold. Exact alpha and dimension equality, exact D-reference-pair equality, source/response/ROI binding, and exact lossless roundtrip remain required. The reconstructed source/output RGBA is never edited to remove outliers. A failing part returns the complete fresh D spread. Root's separate offline saved-buffer V2 replay passed Run 8 sequences 54 and 55; sequence 54 had max channel delta 249 with 8/1,740,800 over-tolerance pixels and sequence 55 had max [1,1,2] with zero. Both preserved source/output RGBA and exact lossless roundtrip. Report: `output/ebookjapan_experiment/e2e-validation/outlier-policy-v2-20261109/actual-run8-pixel-replay-v2.json` (SHA-256 `F7E586F3FCA52F3594E731ACEEB5CA6639950A7EDDD83B347143D031ED0DAE7F`). Run 8 remains historical V1 C191/D2 and its files/classification were not rewritten; this offline two-part replay is not a new live or full-book V2 pass.

> **Current status (2026-11-10):** Stage 00/01 remain accepted. Stage 02 remains accepted for the one-work Angel 10 D baseline. Stage 03 conditionally adopts source ROI C after one actual-source Muda 2 cover passed independent pixel audit; Muda 2 limited-history observations, seven earlier C3 cases (`NOT_VERIFIED` / `UNASSIGNED`), and earlier Muda 1 candidate observations remain bounded. Muda 2 C1 health remains `current=false`; C proof relies on source lineage and complete per-part ROI reconstruction/comparison, not complete paint-history observation. Full owned listings and the 17-item Plan are verified. The user-approved two-representative scope, Angel 10 and Muda 1 DP1, is complete: Angel 10 remains accepted at strict END/ZIP; Muda 1 Run 8 reached strict END at 193/193 with 191 C/WebP and 2 D/PNG parts. Both Items are complete. Current Catalog: 2 completed / 15 pending, 2 successful Runs / 6 failed Runs, 2 Artifacts. Root's final artifact identity/visual/numeric audit passed; Independent Reviewer B0 accepted Run 8's strict 13-check archive audit and the final artifact identity/visual/numeric evidence. The other 15 Muda Items were intentionally excluded, so Full 17 capture is not claimed. Run 8 ZIP, manifest, strict audit, final identity audit and pixel report are listed below.
>
> **Current normal Viewer toolbar contract (2026-11-10):** The production D path hides the visible toolbar with the public Reader `i` shortcut after a fresh pinned-frame and complete-paint read. Immediately before the key it requires BODY focus, no editable mode, and no visible modal. Only the exact validated native seekbar may be blurred; after the final ready-frame read, focus is checked again with a BODY-only predicate that performs no recovery. The post-key frame must keep the route, document, viewport, slot/canvas identities, and paint signature stable while the toolbar becomes hidden; any still-visible native counter must retain its current/total value, and a hidden counter remains unknown. Unknown focus/modal state, an ignored key, or any frame drift fails closed before capture coverage. The action has no fixed entry viewport, DPR, backing-size, or canvas-rectangle prerequisite; the existing fit still derives its owned Page viewport from the live canvas. Lead live checks passed for Angel 10 and Muda DP1 at actual 1904 x 985 / DPR 1, plus an exact focused-seekbar blur case on Angel. At actual DPR 1, Muda natural source 1024 x 1408 produced an 816 x 1200 D target; the older isolated forced-DPR-1.5 wrapper observed 1280 x 1792 source and 1088 x 1600 target. These are separate renderings, not dimensions guaranteed across DPR states. The standard unwrapped CLI then saved three C/WebP parts at that actual viewport and stopped only at `max_pages=3`: `output/ej-viewport-fix-20261110/normal-cli-keyboard-final-v1.json` (SHA-256 `5658CFE4ED3F431DC66B9E9F8D914801B236826A6545AEB45F4E6823EB836C53`). This bounded result is not an END, ZIP, or full-book result; it was bound to the then-current adapter SHA-256 `4223955A381F2367381CC86D6E264FE627C5D444E3CC8722FD3496E5A975B97F`. Current terminal-fix source SHA-256: `viewer.py` `6d1d220823663ce00c07446da415fd04ceac853de2a934bbea594a0834faad7d`; `adapter.py` `91a26d3c5fa4b8ad27b2ca503d4260f8116c1dadcfe583fa27a6fed9e729ce01`.

> **Angel terminal retry and direct-layout support (2026-11-10):** Angel END still requires complete ordered capture coverage, the exact dead-end marker, a pinned root/shell, and a complete scoped action partition. That iteration accepted the `.book-last-dead-end__new-arrival` section when absent or present exactly once as a direct `SECTION` child with one direct heading anchor, one direct list, one list item and one item-link anchor; when present, exactly those two recommendation actions must be visible and partitioned as `recommendNewArrival`. Malformed, duplicate, nested list wrappers, extra direct module/item children, misparenting, partial visibility, hidden/incomplete actions, or unknown actions remain UNKNOWN. This follows a later normal CLI Angel retry that saved 287/287 pages (281 C/WebP and 6 D/PNG) but failed its final advance as `unknown-terminal-marker`; its first unknown sample at 90 ms classified 11 of 13 visible actions, with the new-arrival heading and item link as the two unknowns. The failed run stopped on that legacy sample; a separate bounded probe later showed those same two actions unknown during hydration until the lottery/native-header controls appeared. No verified END, ZIP, Artifact or Item completion was recorded. Root's read-only audit verified all 287 saved payload hashes, decodes, dimensions and RGBA plus the recorded C proof metadata; D sequences 8–13 remained D for `source-request-ambiguous`, not pixel outliers. This audit did not rerun source ROI comparison. The separate user Catalog remained pending with zero Artifacts (SHA-256 `2E97E5585B0FA3F63B443C92809606D6ACCA4E355B3049B88D834B3CFB83D514`). A last-page-only native probe on the unchanged 1904 x 985 / DPR 1 Page reached the observed new-arrival layout: it sampled `loading` at 37, 184 and 527 ms, then `end` and `_is_verified_end_frame=True` at 1288 and 2835 ms, with one valid module, two `recommendNewArrival` actions, 15 classified visible actions and zero unknowns. This live positive was the hydrated lottery/native-header variant; the legacy line-coupon-only profile is generated-fixture evidence only. Independent Reviewer B0 accepted this bounded terminal fix with BLOCKING=0. Probe `output/ej-terminal-fix-20261110/native-end-probe-final-v1.json` (SHA-256 `30668557ADDCFD0EAD7175790354D283D694A548D7E18D6C2484034B5E489773`) was limited to the site frame predicate: coverage remained false, there were zero captures and Catalog writes, and it is not a full-run END/ZIP result.
>
> **Historical isolated Muda 1 retry-wrapper experiment (not normal CLI policy):** The initial `devicePixelRatio` was recorded only as finite numeric metadata (or `null`); it was not a monitor/display prerequisite. Before Core entry, that experiment normalized its newly owned Page to a 1906 x 986 rendering viewport and internal rendering DPR 1.5 with an own-Page CDP metrics override, regardless of initial DPR. Run 5 exercised this isolated path from initial measured DPR 1 and passed its pre-body quality gate: output 1088 x 1600 with unchanged natural source 1280 x 1792. This wrapper work did not establish a production viewport or DPR requirement. Run 4's actual DPR remains UNKNOWN because it stopped before the override. Run 6 exposed a separate wrapper lifetime bug: the override session detached before BaseRunner navigation, so its first quality gate failed before a saved page. The isolated final wrapper retained the metrics session through the full Runner call and passed its generated navigation self-test. Run 7 exercised normalized rendering live and saved 193 C pages before its historical final-advance failure; Run 8 later reached strict END after the scoped terminal fix. Production Core remains unchanged; the site-local adapter includes the reviewed terminal profile.
>
> **Historical Muda 1 Run 5 final-spread failure:** Run 5 passed the live pre-body quality gate after normalizing render metrics to 1906 x 986 / DPR 1.5 despite initial measured DPR 1; source was 1280 x 1792 and target 1088 x 1600. It saved 191 pages (not 189): 187 C/WebP and 4 D/PNG across spreads 22–23 and 128–129, with `pixel-equivalence-failed`; atomic spread fallback does not establish that all four pages mismatched. At the final two-part frame, the unsafe intersecting 320 x 48.891 DIV persisted from +936 ms through 10.109 s at 2176 x 1600 / DPR 1 with toolbar hidden. Local #3 SHA-256 `E593D2639D761103E8AD9477429DA23FDA2B7A7268EAA17515B12A61908B59CF`; local #4 SHA-256 `983D2766C840531CB88D2EC00528E5C17AEF8BC2F12BF23E594EB8A91BB8D5D7`. The legacy risk was solely aggregate text-color plus one descendant media signal: the candidate had no own paint/text/media, six hidden descendants all under a computed zero-opacity ancestor, one hidden media, zero `display:none`, zero `visibility:hidden`, zero unclassified, and no visible descendants. Waiting alone did not resolve it. This identifies the local unsafe-DIV classification as an aggregate-signal false positive; the transient-overlay hypothesis was not established. Observation stopped at `title_match=false` although document/source/route/content remained true; hidden/missing title versus actual title change is UNKNOWN. Root's Core screenshot showed no obvious UI overlay, which is not pixel proof. Run 5's Catalog SHA-256 was `02B8463C3C95956C7FE509D5EF1E54F086ABD8947D3F6AE801CE003AB56DA6ED`; at that checkpoint 17 Items were 1 completed / 16 pending. Run 5 failed, no Muda ZIP was produced.
> **Post-fix Muda 1 surface-guard verification (local only):** On a fresh current-book page at native 193/193 with two 1088 x 1600 parts, fitted to 2176 x 1600 at DPR 1 with the toolbar hidden, the original 320 x 48.891 DIV remained as a conditional JavaScript candidate (`OPACITY_SHADOW_PROOF_REQUIRED`). The production async surface guard accepted it after bounded closed-shadow CDP proof at seven samples from 223 through 10,186 ms. Document/source/slot/canvas/draw identity remained stable; the absent counter/range were not inferred. This verifies only the local surface guard: no capture, source-body or pixel read, or Catalog mutation occurred, and the owned Page closed 1/1. Evidence: `output/ebookjapan_experiment/e2e-validation/muda1-div-surface-diagnostic-20261109/postfix-local5-v1.json` (SHA-256 `4C50A3D225C573641827D41BC82A074154A72F43B6B90EFC6F00A0D1BD1BA8C1`). Independent review accepted the local opacity qualifier / conditional closed-shadow proof fix; 142 Viewer-browser and 74 source-capture/pixel/capture/observer tests passed, 0 skipped. This is local guard evidence, not a Batch result.

> **Two historical-fallback spread local comparisons:** Numeric V1 (`local-pixel-live-v1.json`, SHA-256 `E86AACA4CE7D53FACE6E6AF3F9815FE816D1966D690C7C29ECD65E3069E62202`) stopped with a generic `SourcePixelProofError` and recorded no metrics; that failure did not identify the failing condition. A later offline diagnosis found a source-canvas/atlas fixture contract bug, corrected with a padded fixture. V2 (`local-pixel-live-v2.json`, SHA-256 `E3646DDB4237F9CE264A251A687724E39C4FECC09A4FBC1F66F90DA65BAC6116`) found an identity mismatch between a cached reader-entry counter and the fresh rewound current frame; it also recorded no metrics. Both closed their owned Page 1/1 and left the Catalog unchanged. V3 (`local-pixel-live-v3.json`, SHA-256 `519C5198524566146ED44A45195D7698A4ED875042020BCC725B8EF982CD56D9`) reconstructed four current parts at native target 22 and 128 (ordinals 171/170 and 65/64) and compared them with two current viewer D PNG references. In that order, max RGB deltas were [1,1,2], over-tolerance pixels 0, alpha mismatches 0, changed-pixel counts 87,393 / 94,706 / 88,847 / 106,463, and mean absolute channel differences 0.040954925 / 0.043108532 / 0.039403722 / 0.043795573. Both parts per spread matched D dimensions and lossless VP8L roundtrip. The current part/reference hashes do not establish historical mapping to Run 5; original Run 5 candidate deltas remain NOT_RECORDED. These local measurements do not produce a capture result.
>
> **Historical Run 7 C versus saved-D comparison (separate from the Run 8 D fallback audit):** Four Run 7 C parts were bound to current source ROI proof, encoded/RGBA hashes and part indexes, then compared against the historical saved-D PNG freeze with `source_pixels._pixel_difference`. Sequence 22 max RGB delta [1,1,2], 0 pixels over 2, mean 0.04095492494; sequence 23 max [226,226,226], 8 of 1,740,800 pixels over 2, mean 0.04366976869, with the 8 pixels in a 4 x 2 box [462,724,466,726]; sequence 128 max [1,1,2], 0 pixels over 2, mean 0.03940372243; sequence 129 max [96,95,96], 8 pixels over 2, mean 0.04409581801, with the 8 pixels in a 4 x 2 box [430,1244,434,1246]. Alpha mismatches were 0 for all four. Each small cluster is about 0.00046% of the part; the two sparse max-delta clusters are old-D dark/current-C near-white. Cause is UNKNOWN. This is Run 7 C versus historical saved D only; the historical candidate identity is NOT_RECORDED / NOT_RECOVERED, so this does not recover the original Run 5 candidate deltas. Evidence: `output/ebookjapan_experiment/e2e-validation/local-pixel-metrics-20261109/current-c-old-d-all4-v1.json` (SHA-256 `A3F6BD440B8AED52320F1993F0DB62B4D0136FE415E565321A4755626DC972AB`). Run 7 saved 193/193 C pages, then failed final advance; it is a historical failed Run.
>
> **Current normal Muda 1 batch status:**

Run 8 for Muda 1 DP1 reached strict END at 193/193 pages across 97 groups (one cover plus 96 spreads). It emitted 191 C/WebP pages and 2 D/PNG pages (sequences 54 and 55); A/B output counts were zero. The 195,521,968-byte ZIP is `output/ebookjapan_experiment/e2e/r/l/小説/ムダヅモ無き改革/001-ムダヅモ無き改革.zip` (SHA-256 `349A1A3E4117711996F2452E8950B374365F98E324880E1F6C3F8C3286ABEDE6`), with retained manifest SHA-256 `D76F338B62206CB4D5A349D3AAC2598217D12E8CD1BC5123A17FB42D4CFE8F02`. Strict audit `output/ebookjapan_experiment/e2e-validation/final-mu1-verification-20261109/strict-c-d-audit-run8.json` (SHA-256 `4BFA6A6B78B20BFA05605076D4A03A2D4E51C9AF3B2363F00B4C246368D48BB2`) passed 13/13 checks: all 193 payload CRC/decode/hash/dimension/RGBA checks passed, with 191/191 C-only RAM witnesses; D parts 54/55 were separately checked against their actual D references and current C candidates. Root's final artifact identity/visual/numeric audit `output/ebookjapan_experiment/e2e/r/final-run8-artifact-identity-v1.json` (SHA-256 `627FF379A9F4404DD0C0E77C1C0386A95F85F4F0272E6823960B54991FB8A1A9`) confirmed final ZIP items 1/97/193 byte-identical to the reviewed Run 7 cover/middle/ending samples and four earlier C parts; final D sequences 54/55 byte-match the actual current D reference pair. D-part pixel audit `output/ebookjapan_experiment/e2e-validation/local-pixel-metrics-20261109/run8-d-fallback-pixel-audit-v1.json` (SHA-256 `06A382D4374E351B8FACA427FB271A46EF70C2782F1E375270683D8F928704F8`): sequence 54 max RGB delta [249,249,249], 8/1,740,800 pixels over 2 in box [82,1092,86,1094], mean 0.03748295803; sequence 55 max [1,1,2], 0 pixels over 2, mean 0.03810623468; alpha mismatches 0 for both. This comparison does not change the emitted D classification. Root verified 2 completed Items, 15 pending, 2 successful Runs, 6 failed Runs and 2 Artifacts; Catalog SHA-256 `FD6C6126F1760FF339566B49EE7E27A7D9CFF2040AB8ADDE85F6168FE3DDCF6F`. The two-representative capture scope is complete; Independent Reviewer B0 accepted Run 8's strict 13-check archive audit and the final artifact identity/visual/numeric evidence. The other 15 Muda Items were intentionally excluded; Full 17 capture is not claimed.
>
> The site-local `viewer.py` qualifier suppresses only legacy aggregate text/media signals for a connected light-DOM HTML `div` with no direct non-space text, own media, or own paint and where every descendant element is under a computed `opacity: 0` boundary. That JavaScript result is conditional: before D accepts it, the existing guard uses a short-lived CDP session attached to the current Playwright Page and describes only the exact candidate with `DOM.describeNode(depth=64, pierce=false)`. The bounded inventory is limited to 512 light-DOM nodes; each element node must report an exact nonnegative `childNodeCount`, and `children` may be omitted only when that count is explicitly zero. Every reported count must match its child list; the inventory must contain no open, closed, nested, or declarative shadow root and have no unknown subtree fields. Candidate WeakRef identity, frame epoch, route/document, target canvas identity/geometry and opacity qualification are checked again after the protocol await. Candidate count is capped at eight per frame; the object group is released and the session detached. Playwright cannot inspect closed shadow roots, which is why this narrow Raw CDP exception is needed. No raw DOM attributes/text or protocol node data are persisted; ordinary unconditional surfaces open no CDP session. Missing/partial inventory, a shadow root, overflow, timeout, unknown fields or any candidate/frame/target drift remain unsafe. That surface-guard change did not alter source C/ROI selection; the current RGB pixel rule is documented above. Local review accepted the fix and the generated guard checks passed; this is not a normal Batch result. The two-representative scope is Angel 10 plus Muda 1 DP1; the other 15 Items remain excluded and no further full-book research is planned.

> The actual v5 pilot joined one current Image to a unique non-redirected HTTP 200 WebP response (242,556 bytes), reconstructed a 1088 by 1600 part from 256 ROIs in a 1280 by 1792 VP8 atlas, matched two exact D references with channel maxima [1,1,2] and zero alpha mismatches, and round-tripped lossless WebP exactly. Evidence: `output/ebookjapan_experiment/e2e-validation/source-c2-pilot-20261109/source-c2-pilot-live-v5-schema-correct.json` (SHA-256 `E96C58A2CE0B691455310912C946521E73F0CEA1A939703D39456D917A540D76`). At this V1 pilot snapshot, public `capture_page()` returned C only when each spread part passed source/target binding, exact ROI coverage, paired D references, per-channel RGB delta <= 2, exact alpha/dimensions, and exact lossless roundtrip; otherwise an expected proof-unavailable outcome returns a complete fresh D spread. Rights, route, layout, reset, access-guard, context-loss and internal failures remain fatal. Stage 04 run 4 remains the accepted 287-page D END+ZIP baseline. Stage 05 Full 17 / Plan 17 preflight passed. The first normal Angel 10 C Batch reached strict END with 287/287 C/WebP pages and no fallback; it produced Run 1 / Artifact 1 and completed one Item, leaving 16 pending. Independent Reviewer B0 accepted the 13-check C/D ZIP audit for this run. This was accepted at the earlier one-work checkpoint; the current scope also includes Muda 1 DP1 Run 8, completed as summarized above. Run 7 was a historical failed attempt; the other 15 Items remain excluded. Evidence: `output/ebookjapan_experiment/e2e/r/angel-actual-c-d-audit-v1.json` (SHA-256 `d8217da113bf14936c5402a8ba8a3456e282fa9a278ff570647672c5100a3082`); ZIP SHA `8dcf82d9043b7ffbc6f548ef93dbf43f8649472d506705c7b7ae6ae1fd3f3160`; prepackage manifest SHA `fdd10a5f4ec2ab0a1a17445490922660da1b805cd0af3e0b3b25a643dd837815`. This establishes source ROI-derived output and pixel equivalence for these captured pages under the limited history profile; whole-source capture remains NOT ESTABLISHED.

## Scope

`EbookJapanDiscoveryAdapter` supports authenticated Full Discovery for ebookjapan
series listings and emits only explicitly purchased books. It reuses the
existing Discovery registry, registration resolver, `DiscoveryService`,
Catalog reconciliation, GUI Full registration flow, and shared CDP
BrowserSession/Playwright Page. The adapter never writes Catalog state itself.

The registration URL is exactly
`https://ebookjapan.yahoo.co.jp/books/all/<positive-series-id>/`, with no
query, fragment, alias, foreign host or ambiguous redirect. The URL registration
dialog can prefill the Work title when safe title observation is enabled. A
single guarded GET of the full-list document checks the same-series detail link
and unique heading. A canonical tag, if present, must match the full-list URL.
Missing metadata permits manual title entry; conflicting identity or a redirect
blocks the observation. The operator still confirms the title and Work key.
The saved entry is the original canonical full-list URL. Full Discovery accepts
inclusive ranges and individual exclusions.
Incremental Discovery is rejected before Catalog reconciliation.

On 2026-11-29, the production resolver on shared CDP returned `暁のヨナ` for
`/books/all/128230/`, kept that URL and the same native series ID, and passed
save validation. Only the full-list document returned HTTP 200. The local Qt
registration test exercises prefill, confirmation, preview and isolated YAML
save. Live verification used read-only registration metadata.
Related Unit, Qt and Chromium tests passed 494 cases with zero skips.

Watchlist editing and URL registration details use the read-only complete-list
preview. The same authenticated listing proof as Full Discovery supplies all
products, newest first, with their title, canonical URL, oldest-first position,
and `owned`, `explicitly_not_owned`, or `free` observation. The preview writes no
Catalog or Watchlist state. Full resolves `from_url` (newer) and `through_url`
(older) against the entire listing before keeping purchased books. If a scope
has exclusions, Full preflight binds its fresh validated list to the same Page
and target, then consumes it once within 30 seconds. Invalid boundaries,
unknown exclusions and stale or mismatched replay fail closed.

On 2026-11-28, shared CDP Chrome verified the new read-only preview for series
134336. It returned all ten volumes in canonical order, one `owned` and nine
`explicitly_not_owned`, and produced a valid single-volume selection proposal.
Local Chromium passed all 16 listing tests, including scoped Full and
exclusion replay. The affected Unit/Qt and CLI/Policy selections passed 468
tests, with zero skips across the selections. Live verification covered the
preview and selection proposal for that series.

On 2026-11-29, shared-CDP preview for series 128230 (暁のヨナ) returned all 50
products: ten `free`, 39 `explicitly_not_owned`, and the purchased volume 48 at
global position 50. Volumes 35 and 47 each had two products with the same
volume label and distinct native product IDs, all retained in native order.
The preview produced a valid scope proposal for volume 48. A separate
read-only Full adapter run returned only that purchased product and retained
all 50 inventory positions. The related Unit and Chromium selections passed
177 tests with zero skips, including eight purchased Reader entry regressions.

The sale-card fix was verified on the supplied series 587790. Its full-list
preview returned six products, with volumes 1–5 priced at 99 yen in the observed
sale and classified as `explicitly_not_owned`. Volume 6 was `owned`. A
read-only Full adapter run returned only volume 6 and retained all six
inventory positions. No viewer was opened during the live check.
Related Unit and Chromium selections passed 188 tests with zero skips.

## Full listing and ownership

The adapter requires an exact series path, structural signed-in account shell
with `/mypage/` link, native total, selected `1巻から` order, complete stable
bottom listing IDs/count, matching DOM and layout order, and no list-local
pagination/load-more control. It buffers all card metadata and validates the
whole listing before the first yield. It first parses only the card structure
from the exact HTTP 200, non-redirect main-document response returned by
`page.goto`. The HTML parser accepts up to 32 MiB and retains each card's official
path and expected rights branch. Raw HTML and inline JSON are discarded after parsing.

Each card is classified independently. One visible card-local `購入済み`
without a price, basket action, or conflicting right is owned. One visible
price block plus one card-local basket action and no owned/conflicting badge
is explicitly not owned when the block shows a positive regular price or the
observed discount layout. The discount layout has separate visible original
price, positive lower price, and `M/Dまで` deadline. The three parts must
account for the full price-block text. An incomplete sale fails the price check.
One exact visible card-local `無料` badge without a
purchase badge, price, basket action or conflicting right marks a free card for
preview and inventory. The source response must show the corresponding unique
badge with no purchase badge or price. Hidden, missing or conflicting evidence
aborts the whole run as unknown. Before emission, the entire static product
ID/order/branch set must match the authenticated hydrated listing.
Unknown, duplicate, hidden/template/noscript, partial, reordered or mismatched
source structure fails closed. Only owned records are emitted, with official product
A-ID external IDs, exact card product URLs, `access_mode=owned`,
`available=True`, and oldest-first global display positions. Volume labels are
only populated from explicit title text; missing numbering remains unknown.
Different product IDs may have equal volume labels. Decreasing volume labels
still block the listing, and positions are assigned by native product order.
All cards and positions are attached using the existing
`CompleteListingInventory` hook. Its membership mask marks purchased books
selected by the current scope. For bounded Full, that mask supplies the
acquisition flags for known listed Sources of the same key. Whole-series Full
also uses the existing unavailable marking for previously owned Sources.

The AccessGuard is site-local to `ebookjapan.yahoo.co.jp`, stops on 403/429,
challenge or CAPTCHA, and is checked after the final snapshot before inventory
or record emission. The adapter does not open a Reader or click purchase, cart,
trial or other rights-changing controls.

## Verified behavior

On 2026-11-07, isolated production CLI Full Discovery completed for:

| Listing | Full inventory | Owned records | Re-run |
| --- | ---: | ---: | --- |
| Angel | 10 cards | 1 at global position 10 | 1 known; IDs/status preserved |
| Mudazumo | 16 cards | 16 at positions 1–16 | 16 known; IDs/status preserved |

The isolated Catalog contains 17 owned/available Sources and 17 pending Items;
no Batch or Crawl has run. The live run used only the phase01 Catalog and
Watchlist under `output/ebookjapan_experiment/phase01/`.

The original server response was also inspected in memory using a regular
shared-CDP GET; only a structural summary was saved. The exact product paths
matched dynamic Full Discovery. Angel positions 1–9 each had one static price
element and no exact purchased span; position 10 had one exact purchased span
and no price element. Position 10 also had one unrelated additional tag span.
Mudazumo's 16 cards each had one exact purchased span and no price element;
position 16 also had one unrelated additional tag span. The complete static
bitsets and product order matched dynamic Full Discovery. Static price elements
did not contain positive price text, so they are not a not-owned authority.
The original responses did not include the account shell or a native total
string; they did include the selected oldest-first sort control. Dynamic
authentication, native total/sort and visible card-right checks remain
mandatory. The bounded `registration_document` diagnostic ended in
`ObservationUnavailable` with a failed document request and no HTTP status; this
did not trigger AccessGuard and is unavailable transport evidence, not a site
rejection or proof that the server response lacks listing content.

## Source-capture boundary

The first-party PNG response observed during Stage 00 is not bound to a current
page. A (original bytes), B (lossless reconstruction) and C (source-derived
pixels) are unproven. Two D compositor cover controls (Angel and Mudazumo) are
retained only in the ignored phase02 research output, along with 287 D page
artifacts from a run that failed before END; these are not an adopted source
capture method. No
DRM/access-control bypass or decryption was attempted. An offline Site Policy
candidate is now prepared: only an available `owned` Catalog source is planned
as `direct`, with no quota consumption. It is not registered in CLI, Batch or
GUI and is not live-verified; Catalog state does not replace current Reader
ownership checks. ZIP creation and end-to-end acquisition remain later stages.
See `runbooks/ebookjapan-owned/PROGRESS.md` for the current gate.

## Stage 03 method ledger and local preparation

`output/ebookjapan_experiment/phase03/source-native-evidence.json` is a sanitized version 2 evidence-ledger snapshot from before conditional C adoption. It separates metadata-only runs, exact-response format observations, historical source-derived pixel candidates, and the accepted Stage 02 D control. Its recorded production class `D`, `source_native_proof_status=NOT_VERIFIED`, and `source_native_capture_class=UNASSIGNED` describe that earlier checkpoint; they do not supersede the separate accepted actual-source v5 C proof for one Muda 2 cover. The seven historical C3 candidates remain `UNASSIGNED`.

Current candidate profiles include seven cases and eleven page-part candidates: three covers, two middles, Angel 10 final and Muda 16 final. Of the five earlier cases, four used complete 256-operation ROI maps per part and the Muda 16 cover used 240; the new final cases use 256 ROI operations per Angel part and 240 per Muda 16 part. Candidate images remain in ignored phase03 directories; source bodies and raw URLs were not retained.

Position-only observations include Angel 10 middle 116/287 and Muda 1 middle 96/193; these are distinct from the pixel-comparison cases. The newer Angel 10 and Muda 16 final candidates were compared against two exact D references and passed independent Reviewer B0, but remain `NOT_VERIFIED` / `UNASSIGNED`. Muda 1 final was `UNKNOWN` at source metadata with a 320 by 49 div; its notification cause is unconfirmed. No final candidate establishes source proof.

The ordinary scratch API descriptor probe used blank 1x1 contexts and read no pixels. Earlier C1 attempts remained UNKNOWN, including a C2 rejection at `reset_count=2`. The later Muda 2 metadata-only C1 probe entered through the normal title alias and ended `current=false` / `offscreen-draw-state-unknown`; it read no body and caused no Catalog or RunArtifact changes. Follow-up v3 diagnostics report one install-time unknown callable and zero current-slot unknowns, with only opaque bounded descriptor facts; C1 current remains false. Evidence: `output/ebookjapan_experiment/e2e-validation/source-runtime-c1-diag-v3-20261109/runtime-metadata-c1-diagnostic-v3-live.json` (SHA-256 `e58ec7efbdc8b3d7b9826ca6085168997a1ba71a99a9ead48be2b209bc057503`). This C1 state is not promoted to healthy/full-history. The current conditional C path allows only the bounded observed profile and proves pixels through source lineage plus comparison with two exact D references.

The Page-only `__ejSourceObserver` runtime hook records bounded source ROI/transfer metadata and joins it through the existing D HTML draw callback. Source-state and clip history survive transfer batch resets until native context or dimension reset. Non-string `getContext` arguments are not re-coerced, `stop()` restores only hook-owned descriptors, and non-default filter values are projected only as a fixed marker. Diagnostics expose fixed method/state enums and up to eight opaque descriptor summaries; raw property names, values, source text, URLs and pixel bytes are never projected. The Muda 2 v3 evidence remains `current=false` with one install-unknown callable and zero current-slot unknowns. The accepted actual C capture therefore uses the explicit `muda2-install-unknown-callable-v3` limited-history profile and records `paint_history_complete=false` with `proof_basis=source-lineage+fullpixelcompare`.

The public C path reuses the source/currentSrc/frozen-response-cohort/one-read-per-body/ROI reconstruction pipeline and existing D reference renderer. It emits only a manual safe per-part projection in `ebookjapan_capture_parts[].source_roi_proof`; the projection includes six-integer ROI rows/hash, encoded source format/length/hash, source response opaque IDs/status/MIME/current-document match facts, source epoch/context/canvas and reset/transfer facts, target canvas/binding token/reset/draw and existing D draw generation, context/draw attributes, source/output RGBA hashes, two separate D-reference RGBA hashes, comparison maxima/tolerance, per-reference outlier counts/total/bbox/policy, alpha/dimension facts, output format/encoded hash, and exact roundtrip state. `source_epoch` and `source_width`/`source_height` describe the source-side ROI input; `width`/`height`, target canvas/token/reset/draw fields describe the output part. The output RGBA hash is separate from the D compositor hash and each reference hash. Top-level `ebookjapan_source_capture_attempt` records status, fixed failure reason if D fallback occurred, limited-history profile and proof basis. No raw URL, body, pixel buffer, capture object or Playwright object is retained in debug metadata. C is adopted only conditionally; C1 current remains false and full paint history is not claimed.

Independent actual v5 pilot evidence for one Muda 2 cover: `output/ebookjapan_experiment/e2e-validation/source-c2-pilot-20261109/source-c2-pilot-live-v5-schema-correct.json` (SHA-256 `E96C58A2CE0B691455310912C946521E73F0CEA1A939703D39456D917A540D76`), 256 ROIs, 1088 x 1600, two exact references, RGB maxima [1,1,2], alpha mismatch 0, and exact lossless WebP roundtrip. The separate generated-browser integration verifies the normal Core Runner/title-alias/END/manifest/ZIP flow for C, plus whole-spread D fallback, multi-part atomicity and fatal final reset/own-shadow/context-loss races. No live/browser operation was performed by this implementation turn; the actual v5 pilot was separately operated and accepted before promotion. The affected EbookJapan selection and validation results are recorded in `runbooks/ebookjapan-owned/PROGRESS.md`.

**Source-host evidence:** A metadata-only normal-owned Muda 2 observation established exact hostname `prod-contents-br-page.akamaized.net` for currentSrc, stable natural dimensions 1280 x 1792, one exact current-document Request match and no overflow; it read no response body or pixels. Evidence: `output/ebookjapan_experiment/e2e-validation/source-url-metadata-20261109/source-url-metadata-live-v1.json` (SHA-256 `58cd4c442f4160cb39ba0e74752760ba006a95b4de054967991e8ecd2b5f7487`). The adapter allows only this exact observed hostname for source Request/currentSrc binding and AccessGuard relevance; no suffix or wildcard matching. The actual v5 C pilot cited above is separate evidence of one successful source capture.

## Purchased Reader title verification

Reader entry compares the normalized title with the exact owned product's
title. It also accepts the observed `作品名 2巻` to `作品名(2)` alias. For a
listing caption ending in `...（巻番号）`, it reads the full `alt` from the
unique `img.lazy-img` inside the exact product link. The full title must extend
the visible prefix and preserve the volume number. It accepts `作品名（2）`
or `作品名 2巻` as the cover title, with whitespace before the number for
the `巻` form. The adapter requires the
resolved title to settle with the owned card and verifies it again before
clicking `読む`. It compares the complete title with the Reader, then pins the
Reader's own title to check for drift. Missing, ambiguous or conflicting
evidence prevents entry. Discovery keeps using the visible caption.

The short caption `作品名（2）` also supports the observed cover title forms
`作品名 2`, `作品名 2 副題` and `作品名 2巻`. Plain bare-number/kan-volume forms
use whole-title NFKC/whitespace normalization and do not require a separator
when the work/volume boundary is unambiguous. The unique
cover inside the exact product link must supply the same normalized work name
and volume number (1–999, no leading zeroes). The full alternate title
participates in owned-card stabilization and the pre-click recheck. The Reader
must exactly match the normalized full title to use this alias. The adapter
retains the listing caption as its content-context title in this case.
There is no general parenthesized-to-bare-number or kan-volume alias without
cover evidence. CLI/config, output format and Discovery behavior are unchanged.
Missing cover evidence, mismatched work/volume, leading zeroes or an ambiguous
joined numeric work name do not authorize the alternate form. Card stabilization
and the pre-click alias check also compare normalized titles, preserving raw
metadata and literal non-title ownership signals.

On 2026-12-09, Item 60666 / Source 60973 failed before saving any pages because
the caption was `アネモネは熱を帯びる（9）` while the Reader used
`アネモネは熱を帯びる　９巻`. A fresh shared-CDP owned-card preflight verified
that the exact product link `/books/642378/A006052446/` supplies that complete
Reader title in its unique cover alt. The normal Runner after this fix pinned
the cover-proven title, saved three WebP pages and stopped at `max_pages=3`.
Evidence is under `output/verification/ej-title-20261209-live/`, including
`report.json` and the retained run manifest. Only the dedicated Page was closed;
there were no Catalog or Watchlist writes. Full-book END/ZIP remains unverified
for this volume. Synthetic Unit and browser Integration regressions cover
acceptance and rejection of wrong/unproven titles, including pinned-title drift.
The affected adapter Unit and Viewer Integration files passed 305 tests with
zero skips. Changed-file Ruff and whitespace checks passed. Full `ruff check
src tests` still reports two unrelated DTZ001 errors in the unchanged Manga Park
Discovery/policy tests. Full pytest and Research/Probe tests were not run for
this site-local title helper change. Pytest emitted existing asyncio deprecation
and cache-write warnings; no tests failed.

Shared-CDP Chrome verified this on 『偽聖女クソオブザイヤー』5巻
(`A005963249`). The previous entry stopped before capture on the short caption
versus full Reader title. The corrected direct entry reached 1/143.

On 2026-11-30, shared-CDP Chrome confirmed that owned product `A004020934`
showed an abbreviated caption ending in `...（6）`, while its cover `alt`
matched the complete Reader title. After the fix, production `direct`
initialization reached `CONTENT` at `1/203` on `/viewer/purchased/B00164020934/`.
The bounded live check covered entry and frame readiness. The local Chromium
regression covers capture through END and ZIP for the abbreviated-title case
and rejects a Reader with the same caption prefix and volume but a different
complete title. The affected Unit and Chromium selections passed 373 tests
with zero skips.

The 2026-12-06 22:31 JST Batch reached END and created the ZIP for
『偽聖女クソオブザイヤー』5巻, then stopped before Reader entry for
『となりの信國さんは俺のことが好きな気がする』7巻 (`A005490833`, Item
60660 / Source 60967). The exact owned card had `...（7）` in the caption
and `　7巻` in the full cover title. The previous resolver accepted only a
parenthesized volume in the cover title of an abbreviated card. On 2026-12-07,
the corrected normal `direct` path verified the visible owned card and
reached `CONTENT` at `1/164` on `/viewer/purchased/B00165490833/`. The live
Reader used `（7）`, which matched the established `7巻` title alias.
This live check covered Reader entry and frame readiness, with zero captures
or Catalog writes. The regression check passed 238 ebookjapan unit tests
and 18 local Chromium entry, identity, and Runner tests with zero skips.

On 2026-12-08, the failed normal Batch for 『ゴゴゴゴーゴーゴースト』5巻
(Item 60664 / Source 60971 / product `A004286493`) was reproduced through
shared-CDP Chrome. Its owned caption was `ゴゴゴゴーゴーゴースト（5）`,
but its exact card's cover alt and the Reader both used
`ゴゴゴゴーゴーゴースト　5`. The cover resolver previously required a subtitle
after a bare volume number, so entry failed before capture. The resolver now
accepts the observed bare-number form through the same exact-card, stable
cover-title proof described above. Normal production `direct` initialization
then reached `CONTENT` at `1/185` on `/viewer/purchased/B00164286493/`.
Both probes closed their own Page; neither captured pages nor wrote Catalog.
Sanitized title/counter evidence is in
`output/verification/ebookjapan-gogogoghost-title-before-20261208.json` and
`output/verification/ebookjapan-gogogoghost-title-after-20261208.json`.
CLI/configuration and output metadata remain unchanged. Live full-volume
capture/END/ZIP was not run; generated Chromium fixtures cover the new title
form through Runner capture, END and ZIP, and reject wrong-volume and
unproven-cover Reader titles. The title-focused selection passed 53 tests;
the affected ebookjapan Unit and local Chromium Viewer selection passed all
456 tests with zero skips. Changed-file Ruff and diff checks passed. Whole-tree
`ruff check src tests` reported two unrelated existing DTZ001 findings in
`site_adapters/mangapark/discovery.py` and `tests/unit/test_mangapark_policy.py`.
Research/Probe and the full suite were not run for this site-local title fix.

## Final single pages and scoped terminal recommendations

The 2026-12-01 Batch saved 195 of 196 pages for 『無法島』6巻 (`A003328785`)
and 199 of 200 for 『ブレイク ブレイド』20巻 (`A003369181`) on each attempt.
Their waits stopped on the last single canvas because the old runtime expected
two parts after the cover. For even totals, the adapter now accepts one ready
canvas when the sole visible slot is the last pinned ordinal (0) and the next
one in capture order. A visible counter must agree with the total. The final
part records `side=single`, `derived_frame_shape=final_single` and no inferred
native page number. A complete two-part spread can still be ready on resumed
entry at the terminal counter, so the counter alone does not select the shape.
The existing capture, pixel and ordered coverage checks apply to the final
part. Once it commits complete coverage, the normal
left-edge advance can hit the direct, non-interactive
`.comic-viewer__pair--solo-right` wrapper to the left of its sole pinned slot.

All three affected Readers showed the exact dead-end marker with one extra
classless `DIV` inside each author and related-recommendation section. The
classifier accepts the wrapped shape only with the observed heading, list and
item structure. In this shape the author heading targets the same-origin
`/lists/authors/<id>/` route and each item targets `/books/<id>/`. All visible
actions still require a scoped classification, and the Runner requires complete
ordered slot coverage before END. This behavior uses the existing direct Batch /
CLI configuration.

In a bounded shared-CDP check, normal owned entry reached 1/196, 1/200 and
1/143 for the three products. The native seek control opened their last
frames. The production capture path returned one C part from ordinal 0 for
each even total and two C parts from ordinals 1 and 0 for the 143-page Reader.
The x=12 target check bound each even total to its solo-right wrapper and the
odd total to a pinned page slot. A single advance in each Reader reached a
terminal frame that passed the scoped action partition. The probe sampled
only the final frames, with no full slot coverage, Batch completion, ZIP or
Catalog write. The probe Pages were closed.
The ebookjapan regression selection passed 503 distinct tests with zero skips,
including the generated Chromium flow through END and ZIP for an eight-page
fixture and the existing two-part resume cases.

The 2026-12-06 Batch for 『偽聖女クソオブザイヤー』5巻 (`A005963249`,
Item 60659 / Source 60966) saved all 143 pages and stopped after the final
advance. The diagnostics show a stable route, complete ordered coverage and
the exact terminal marker. The new-arrival shape failed validation, and the
three controls revealed during hydration fell outside the recognized header.
The saved terminal DOM shows one classless `DIV` around the new-arrival heading
and list, plus a native header inside a direct `.comic-viewer__ui` `DIV`.

The optional new-arrival section accepts the existing direct layout or one
classless `DIV` around its heading and list. The wrapped shape requires a
same-origin `/mypage/arrival-alerts/all/` heading and exactly one item with
a same-origin `/books/<series>/<product>/` link. Both actions must be visible
and classified as `recommendNewArrival`. The native header is recognized as
a direct Viewer child or as the `DIV` header inside one direct
`.comic-viewer__ui` `DIV`. Its three controls still require the exact bar/menu
ancestry. Duplicate wrappers, malformed links, extra or outside actions, and
persistent incomplete hydration fail closed. The existing capture coverage
and exact marker checks still gate END.

A bounded shared-CDP check of the same owned product entered at 1/143 and
used the native seek control to reach 143/143 with pinned ordinals 1 and 0.
One left-edge advance at 2880 × 2048 CSS pixels and DPR ≈ 1 reached a frame
that passed `_is_verified_end_frame`. It had 14 classified visible actions,
including both new-arrival actions, and zero unknown actions. The native
header root was recognized with its controls hidden in this sample. The
generated Chromium fixture also verifies the wrapped header with the three
controls visible, delayed hydration, and Runner completion through ZIP.
The live probe covered the terminal predicate and made no captures or
Catalog writes. The ebookjapan unit and browser regression selection passed
all 518 tests with zero skips.

## Stage 02 bounded Viewer observations and accepted one-work D baseline

The probe entered Angel position 10 (`A000083590`) and Mudazumo global position
1 (`A000039104`) through the exact live owned card. For each, the Reader title
matched the card title, the route remained a purchased Viewer route, and the
entry counter was 1/N. The observed totals were Angel 287 and Mudazumo 193.
Each Reader had the same count of `.comic-viewer__page-slot` nodes as its
native total. A per-Page WeakMap assigned 287/193 unique ephemeral DOM-node
IDs; their entire order remained stable across three samples, one normal
left-edge step and restoration. These IDs are diagnostic references only and
are not site-native page IDs. No numeric page/slot/index/position attribute was
present on the sampled Angel slots.

Both viewers use the observed horizontal RTL spread layout. From counter 1/N,
one normal left edge followed by a center tap on the visible page canvas showed
counter 2/N. Two part canvases were then visible. Physical right-to-left slot
order was Angel DOM ordinals 285 then 284, and Mudazumo ordinals 191 then 190.
No formula maps these ordinals to page numbers. A normal opposite-edge action
and a guarded center reveal returned both Readers to the original 1/N counter,
visible slot/canvas node identities and geometry. The `role=status`
`.comic-viewer-loading` element remained positioned outside the viewport; its
presence is not treated as current-page loading state.

A temporary passive context/draw observer ran on a fresh probe-owned Mudazumo
position-one Reader. It recorded successful full-size `drawImage` transfers
from 1088×1600 `ImageBitmap` objects into 1088×1600 canvases, plus separate
1088×1600 HTML-canvas transfers into hidden 1088×1 strips. The selected visible
canvas was joined to its ephemeral DOM slot/canvas identities and hook ID.
These observations do not establish complete page paint, clipping, or source
provenance.

Natural `getImageData` through the already observed non-null 2D context on the
selected 1088×1600 canvas returned browser `SecurityError`
(`readback-security-blocked`) on the first attempt. No raw canvas bytes or data
URL were retained. This establishes a readback restriction for this specific
canvas and method; A/B/C remain unknown, not impossible. That probe did not
turn a page and closed its owned Reader at entry 1/193.

A separate fresh entry probe used one previously observed safe content-center
tap after a page-one/nonterminal check to hide the Reader toolbar. On its
probe-owned Page only, the viewport changed from 1906×986 to 2176×1600. The
same anchored canvas element changed from a 300×150 placeholder to a naturally
drawn 1088×1600 canvas rendered at CSS 1088×1600. Two
`Locator.screenshot(scale="css")` samples separated by animation frames
decoded to 1088×1600 with identical RGBA SHA-256; route/document, all 193 slot
element references/order, selected slot/canvas IDs, geometry, scroll and
successful observed transfer generation remained stable. Visual inspection
confirmed the full cover artwork with no toolbar overlay. The isolated file is
`output/ebookjapan_experiment/phase02/d-compositor-mudazumo1-entry-part1-css.png`.
It is a D compositor control for one cover only, not full-book coverage, END,
or A/B/C source proof. The viewport was restored and the owned Reader closed at
its anchored 1/193 entry.

The final Stage 02 runtime/test tree passed 115 affected tests (24 adapter unit + 91 local Chromium Viewer/Runner), 0 skipped. An independent Reviewer passed 37 browser and 4 geometry cases; runtime/test review is VERIFIED / BLOCKING 0. The finite-outline refinement remains a bounded supported Chromium case, not a universal paint proof, and the prior IMG rejection has not been explained. At that Stage 02 checkpoint, the accepted production result was the one-work Angel 10 D baseline recorded below; A/B/C remained unproven and Stage 04 CLI/Batch registration had not started.

The first isolated production-adapter live attempt used the phase01 Catalog read-only
and a new shared-CDP Page. The canonical series listing returned HTTP 200, with
native total 10, oldest-first order, and the exact visible owned position-10 card.
On this Page the account shell was initially absent, then appeared after about
899 ms as one visible `.account__user` with one `/mypage/` link; no account text
was read. The adapter entered the exact purchased Angel Reader and pinned its
visible title and 287-slot inventory, but stopped before capture with
`UnknownPageStateError: ebookjapan canvas did not redraw at its native CSS
viewport`. A bounded follow-up found the same pinned slot/canvas and backing
size, unchanged drawGeneration/successfulDraws at 1/1, no reset or observer
errors, and CSS geometry changing from 670.48x986 to 816x1200. The toolbar was
still visible; no PNG or slot coverage was produced. The local fit gate now has
two reviewed paths: accept the exact unchanged full-draw signature for a CSS-only
fit with all pins/health fields intact and CSS/backing 1:1, or accept a new
complete draw only with increased cumulative successfulDraws, positive current
generation, and reset/observer failures absent. A reset without redraw remains
rejected. A later isolated **hide-before-fit** diagnostic at the measured 1906 by 986 entry viewport hid the toolbar without changing the pinned Angel cover, then fitted the same canvas and produced one decoded 816 by 1200 D PNG (SHA-256 `ab1a2462559bdf6875885de5a520b6ccd38c34d317f6607767b17b7fd0706227`). Root visually QA-passed the upright full cover without UI. Evidence: `output/ebookjapan_experiment/phase02/live-angel10-first-20261107-155246-687880/`. A separate fresh owned-card entry verified native 1/287 afterward. This was a single D diagnostic frame only. A later production CoreRunner run saved 287 ordered D page artifacts but failed closed before verified END at `outset-painted-element:img`; no RunResult completion or ZIP was produced. See the terminal/baseline observations below.

`capture_page()` conditionally emits C from verified source ROIs or a complete fresh D compositor spread. D parts retain `capture_class=D`, `fallback_reason_code=SOURCE_NATIVE_PROOF_NOT_ESTABLISHED`, and revision `ebookjapan-owned-rendered-png-v1-20261108`; their `source_provenance` is `UNKNOWN` and `native_page_number=None`. Current C parts record `capture_method=C_source_roi_lossless`, `capture_class=C`, revision `ebookjapan-owned-source-roi-v2-20261109`, and `source_provenance=VERIFIED_SOURCE_ROI`; the per-call safe attempt projection identifies conditional adoption and any D fallback reason. Expected source-proof unavailability falls back only after capturing a complete fresh D spread; fatal access/rights/route/layout/reset/context/internal errors propagate. The current D renderer uses the public Viewer keyboard shortcut `i` to hide the toolbar before it fits the task-owned Page viewport. It requires a freshly verified route/document/layout and pinned frame, unchanged viewport/slot/canvas/paint signature, BODY focus without editable mode or modal UI, and repeats the BODY/modal guard immediately before the key after the final frame read. It allows blur only from the exact verified native range; it does not send `i` to an unknown focus target. Afterward it requires the toolbar hidden with the pinned Reader frame and capture surface intact; any still-visible native counter must retain its value, while a hidden counter remains unknown. This production action has no fixed entry viewport, DPR, backing-size, or canvas-rectangle profile. The prior post-fit center-click page turn remains historical evidence for removing geometry-dependent mouse action; the current capture path still hides first and fits second. The fit keeps either the exact unchanged full-draw signature or a fresh complete draw, while rejecting reset without redraw. The pinned frame must remain stable across two animation frames. Before and after each sample the unchanged D surface guards reject clipped/off-viewport canvases, unsafe canvas/ancestor transforms, opacity, filter, mask/blend, generated pseudo-elements, and painted overlaps from a bounded 20,000-node inventory; a 5x5 `elementFromPoint` grid is an additional occlusion check. A narrow local qualifier permits only an unrelated, complete HTML image with a simple solid finite outline when exact client/bounding rectangles agree, the image and all ancestors satisfy the supported HTML/no-effect/translation-only checks, DPR is at least 1, and the outline bounds expanded by width + absolute offset + 2 CSS pixels are strictly disjoint from every target canvas. Contact, target/ancestor outlines, unknown effects, and unsupported geometry still fail closed. This is a bounded supported Chromium case, not a universal CSS paint proof. The image that triggered the earlier live rejection has not been identified or shown to meet this qualifier; the positive disjoint-outline branch has not yet been exercised live. Two CSS-scale samples must still decode to equal RGBA and preserve route/document/slot/canvas/draw state; all spread parts return atomically. Metadata records run-local slot IDs, physical right-to-left order, `native_page_number=None`, an actually visible native counter only, and `source_provenance=UNKNOWN`. Core generic locator fallback remains blocked.

Normal advance uses the observed non-interactive left-edge page region. Before clicking, the current implementation rechecks committed slot/canvas nodes, backing dimensions, CSS rectangles, draw geometry, route, document, layout, and observer state in the same DOM sample used to bind the x=12 hit. Drift, an unpinned hit, interactive/modal/terminal ancestors, or unknown state fail before click. END requires complete ordered coverage plus one of two observed scoped profiles: Angel's exact terminal message and exhaustive scoped action partition, or the pinned `.book-last` shell/cell with its legacy seven-module/action partition or observed wrapped-recommendation variant and optional eighth new-arrival section, including only the one exact `a.matilda-banner` beneath its pinned banner module. Angel also checks the optional new-arrival section and native header ancestry described in Final single pages and scoped terminal recommendations. Muda header/control hydration remains `loading` until the complete three-control header and exact required action partition are present. Inactive hidden roots remain LOADING; visible malformed, modal, unknown, or extra actions remain fatal. Other D surface guards and atomic spread capture remain unchanged by the narrow outline exception.

Production CoreRunner history includes several distinct runs. Historical `core-run-angel10-20261107-200001-949259` reached END and created a ZIP but lost its current manifest during packaging; it remains PARTIAL, with an old/new comparison of 285/287 positions exact and 23 differing pixels. Historical `core-run-angel10-20261107-202212-410192` failed closed at page 285 with `outset-painted-element:img`. A later bounded 287/287 qualifier sample found zero candidate IMG nodes and did not identify the prior offender. The accepted current run is `core-run-angel10-20261107-215910-399914`: 287 ordered D pages reached actual END and produced a completed isolated ZIP with the exact prepackage manifest retained. The manifest SHA-256 is `3344d568e48089ec157e148cb20e30345edb71fcf7deae6e42b3c0a5cf2c4237`; the ZIP SHA-256 is `55d3e7298d1c9278f75e19e6540d26f940accd2f9c8c506dc303a5939f1d3933` (209,716,162 bytes). Tester passed 20 artifact checks and 9 visual samples; Reviewer and Lead accepted this one-work D baseline. Catalog before/after SHA matched at `7fce06b7e223c0c7abd7d48afdc7ec78dccb95b6e27b60317977971e048b6a1b`; owned Page close was confirmed 1/1. The run proves neither A/B/C nor a general capture policy, and does not resolve the earlier IMG failure.

A separate one-entry source-lineage probe installed a native-pass-through
main-frame `createImageBitmap` observer and grouped normal Page response
metadata. No main-frame `createImageBitmap` call occurred. No `Response.blob`
conversion call was recorded; whether that wrapper was available is not
captured in this evidence. The same Reader Page saw 10 `image/avif` and
one `image/webp` HTTP 200 responses from the observed ebookjapan Akamai image
host, but none was tied by object identity to the selected canvas's ImageBitmap
source. No response body was read. The listener stopped after 512 response
events and counted 528 additional events; this incomplete inventory does not
prove source absence. Worker processing was not instrumented. A remains
unproven at that Stage 02 checkpoint; A/B/C source work was carried into Stage 03 and is summarized in the current method ledger above. A later bounded OffscreenCanvas
observer identified one `transferToImageBitmap` output whose ephemeral
ImageBitmap identity matched a draw into the selected Mudazumo canvas. The
OffscreenCanvas draw history had exceeded its 64-call cap, so the bitmap's
source drawing and any response-byte origin were not proven. This does not
establish A, B or C. Exact sanitized evidence is in
`stage02-mudazumo1-source-lineage.json` and `PROGRESS.md`.

All Stage 02 artifacts are isolated under `output/ebookjapan_experiment/phase02/`. They include the accepted current manifest/ZIP, historical 287-page failed-closed output, two D cover diagnostics, the 200001 ZIP with lost current manifest, and the 202212 partial output. The current manifest was retained before packaging; no raw canvas readback bytes or source response bodies were retained. The accepted baseline is limited to Angel 10 and D capture. A/B/C provenance and final source-native capture policy remain unverified.

At the earlier pre-keyboard checkpoint, the affected selection passed 115 tests (24 adapter unit + 91 local Chromium Viewer/Runner), 0 skipped; its independent review passed 37 browser and 4 geometry cases. The later pre-keyboard D-policy selection passed 124 tests, 0 skipped; independent review verified 13 cases and the Lead accepted the scoped D policy. The current keyboard change is covered by the 238-test affected verification recorded in the owned progress ledger. The finite-outline matrix tests only the bounded supported shape and keeps contact/reach, unsupported effects/transforms/ancestors, and DPR below 1 fail-closed. Existing scoped END profiles, navigation atomicity, neutral CoreRunner ZIP/failure cases, and artifact invariants remain covered. `ruff check src tests` passed. The task-path `git diff --check` passed; a whole-tree check reports only the user's pre-existing `watchlist.yaml` trailing whitespace. Stage 03 diagnostic history and the limited actual-source C result are summarized above; that C result is one-cover evidence and does not establish general capture. The browser-default decoder variant passed 38 local synthetic checks and one live candidate attempt failed before D comparison or artifact output. Original-byte A, encoded-domain B, and a generally applicable C capture policy remain unverified.

## Stage 01 verification

- Unit parser/inventory tests: 34 passed.
- Browser-backed listing/history tests: 11 passed, including the 2.6-second
  temporary owned-to-price-to-owned hydration case, a complete zero-owned
  listing and an unresolved ownership mismatch that preserves prior Catalog
  availability.
- Affected shared Discovery, CLI, registration, worker and GUI tests: 393
  passed. Ruff and `git diff --check` passed.
- Broad full-suite validation is incomplete. A 7,533-test run timed out in
  pytest-asyncio teardown for `test_comicfuz_other_episode_route_fails_closed`
  while waiting in Windows IOCP polling. The 7,532-selected run excluded only
  that node and stopped at the first failure: 873 passed, 1 failed, 1
  deselected, 107 warnings; the Hanayume failure was WinError 3 creating a
  260-character path under the long temporary base. That exact node passed
  once under the verified short `.tmp/ej1h` base (230-character candidate
  path). This fits a path-length cause but does not prove it. The isolated
  ComicFuz module passed 69 tests, including the teardown node; ComicDays
  passed 136. No full-suite PASS is claimed. See the phase01 diagnostic JSON
  and log in `output/ebookjapan_experiment/phase01/`.

### 2026-11-07 production baseline and terminal probes

The earlier isolated production CoreRunner run `core-run-angel10-20261107-162050-596703` saved 287 ordered D PNG artifacts and then failed closed with `UnknownPageStateError: ebookjapan D canvas surface is unsafe (outset-painted-element:img)`. The exact failing method was not captured; attributing it to terminal advance is an inference from the completed-page Runner flow. That historical run produced no ZIP, completed RunResult, or Catalog write. Root independently verified decoded format/dimensions, source fingerprints, RGBA hashes, manifest order, and part grouping for all 287 files; this validates artifact integrity only. The later manifest-retained 215910–399914 run is the accepted one-work D baseline described above.

A subsequent isolated full-baseline attempt (`core-run-angel10-20261107-184139-316247`) historically stopped before `CrawlerRunner.run` because Playwright `BrowserType.connect_over_cdp` timed out after 180 seconds while initializing the shared browser. At that time a bounded Node WebSocket did receive a read-only `Browser.getVersion` response; no Page was created. A separate 10-second attach-only check, including `no_defaults=True`, also timed out. On 2026-11-07 at 19:53:57 JST another 10-second check ended in `TimeoutError` after 10.369 seconds and cleanup ended STOPPED. The user later restarted shared Crawler Chrome, after which Playwright attachment recovered and the 200001 and 202212 CoreRunner attempts above were performed. The cause of the earlier attach stall remains unknown.

An earlier owned Angel 10 normal-navigation probe reached one exact viewport-visible terminal marker after the final left-edge advance, with all 287 slots pinned and zero visible page slots. Its 12 visible actions shared the `.book-last-dead-end__inner`: one review action, one line-coupon action and ten recommendation actions; no destination was opened. A later bounded terminal metadata sample recorded 13 visible actions: review 1, line coupon 1, lottery 1, recommendation links 7, and three native header controls scoped under the same pinned Viewer header/bar/menu. No action was followed. Those checkpoints predated the observed new-arrival hydration. The runtime has separate explicit partitions for the legacy line-coupon profile and lottery/header variant, with the optional new-arrival partition described in the current terminal contract above; all require full ordered slot coverage and reject any unknown or extra action. The 200001 run later reached END but remains PARTIAL because its current manifest was lost; the later 215910 by 399914 run is the accepted manifest-retained one-work D baseline.

A separate owned Mudazumo 1 probe reached 193/193, made one validated normal edge advance, then remained `loading` for its 20-second bound with route stable, zero visible slots, and toolbar visible. A metadata-only snapshot found a distinct `.book-last` root with review, next-item, CTA, banner, and recommendation modules. Twelve visible actions were recorded; no CTA or recommendation was clicked; fresh entry restored 1/193. The local implementation has a separate scoped classifier for this observed profile. This was a terminal research probe, not a full Mudazumo capture/Batch run. No Batch, repeated Full Discovery, or Stage 05 live E2E is claimed.


## Stage 04 CLI registry wiring and Site Policy

`EbookJapanSitePolicy` is registered in the CLI Batch policy registry and remains a Catalog planning filter, not proof of current rights. It plans `direct` with `consumes_quota=False` only for `site=ebookjapan`, `available=True`, `access_mode=owned`, and a positive integer `display_position`; invalid owned positions are skipped with `owned_display_position_invalid` so a later Full Discovery can repair them. Other states remain ineligible, with no quota/resource or grant-only path. The policy opts into `display_position` Batch ordering: within each Work and first-seen discovery-key block, candidates sort by listing position ascending, with stable ties; a NULL-key group stays at its first-appearance position among explicit keys, and unknown positions stay stable at the end. Selected-key filtering remains active. `archive_order` continues to control archive naming only. The live adapter still rechecks the exact owned book before Reader entry. The GUI policy inventory discovers the class through `site_policies.__all__`; Manual Crawl and Batch adapter registries include `EbookJapanAdapter`. Stage 04 run 4 saved 287 ordered D pages, reached verified END, and produced a 209,716,162-byte isolated ZIP (SHA-256 `364623441ab91a0aa5638bf7d4260822d8534e4b3c5a9f2219eae2fd698e71ae`) with exact retained prepackage manifest SHA-256 `e8a1c37e9f709089f733f1ee8e4a44f105bffa8a41b94681e5d714b73b372c80`. The strict audit `output/ebookjapan_experiment/phase04/r/f075e92051fb4138ab273558a2f83b7b-strict-zip-audit.json` passed 11 checks; independent audit `output/ebookjapan_experiment/e2e-validation/rv04-3ea740/independent-current-zip-audit.json` and Stage 04 Reviewer B0 (`6facc89`) were accepted. The earlier three runs each saved 287 pages but failed before END/ZIP; attempt 3 diagnostics lack the failed terminal frame, so that attempt's precise cause remains UNKNOWN. Repeated Full preserved Source identities, run history, ZIP, and status hash/mtime; a following repeat Batch produced zero new runs, HTTP requests, and artifacts, with unchanged Catalog SHA. Actual GUI validation on isolated clone `gui/r11` used the real MainWindow, Controller, and worker without fakes; it succeeded with 1 skipped, 0 started, 0 HTTP. Local adapter/Viewer tests passed 162/0 skipped (158 warnings), independent validation passed 35/0 skipped, and Ruff passed. The broader suite remains incomplete as recorded in `PROGRESS.md`.

The ordering fix was verified separately against the existing isolated Stage 05 Catalog: normal read-only CLI Plan returned 17 candidates with Angel 10 first and Muda 1 through 16 in listing order, while the Catalog SHA stayed `4d839d7f34b4a695d31b68b5ba1b79afc7978e7bb656a0d74d1441682262e752`. The new report is `output/ebookjapan_experiment/e2e/r/stage05-plan-order-20261108-implemented.json` (SHA-256 `787492261ea2adae7922360b8ea9aab10c177e8aff8b682d901f12cbc36c2cf4`). The earlier pre-fix ordering check is superseded; no capture, run, or artifact was created by this Plan. The affected policy/planner/CLI, selected-key/Jump+/Magapoke/GUI, and Discovery selections passed 292 tests with 0 skipped; Ruff passed. The full suite was not run for this narrow opt-in, and no full-suite pass is claimed.

## Stage 05 representative E2E and offline audit

## Final representative-scope audit (2026-11-09)

At the earlier Angel-only checkpoint, the approved capture scope was one representative owned book, Angel 10. The final summary is `output/ebookjapan_experiment/e2e-validation/representative-final-audit-cfea49a7a71740b5a02a8c4ee2b33727/final-summary-v3.json` (SHA-256 `B874293BCCD05F12F9969FAB7AF6F8C4E765C0C710818795A4898EE4ABD50632`); v2 is superseded. Both series Full listings and the 17-item Plan passed. The Muda Plan contains DP1 through DP16 with exact IDs; DP1 has no official volume label, so no volume number is inferred. Final isolated Catalog SHA-256 at that checkpoint `AD456ADA4A1BA9576C1B9B0E214A3933235AEAA8F2C48DDC03D1BF419A1D3487`: 1 completed Item, 16 pending, 1 successful Run, 3 failed Runs, 1 Artifact. The Angel zero-eligible Batch skipped the completed Item and made 0 HTTP requests, Pages, new Runs, Artifacts, or ZIPs. The accepted ZIP SHA-256 is `8dcf82d9043b7ffbc6f548ef93dbf43f8649472d506705c7b7ae6ae1fd3f3160` (121,973,766 bytes); retained prepackage manifest SHA-256 is `fdd10a5f4ec2ab0a1a17445490922660da1b805cd0af3e0b3b25a643dd837815`. Independent Reviewer B0 accepted strict END, 287/287 C/WebP pages, 144 groups, D/A/B zero, no fallback, and 287/287 in-RAM witnesses. The immediate-before prepackage manifest baseline was not recorded, so no immediate before/after equality claim is made.

Muda 1 Run 2 saved 191 C pages, then failed on an unsafe intersecting DIV. No Artifact was produced; cause remains unknown and is not linked to the earlier 320 x 49 metadata candidate or notification. Run 3 was outside approved scope due to a Reviewer stub error and entered public capture/C2 but stopped before the first saved page at unverified viewport 1904 x 985: SQL `page_count` was NULL, manifest body-image count was 0, no new ZIP/Artifact was created, and a separate 910,670-byte diagnostic screenshot exists. Its body-attempt count is unknown; do not describe it as zero body/pixel reads. It recorded 1,032 requests and 0 403/429; owned Page closed 1/1. Controlled Run 4 used an isolated Muda 1 quality wrapper and stopped before override, Core entry, navigation, source/body access, or capture because initial DPR did not match the wrapper's expected 1.5; actual DPR was not saved. It made 0 site requests, created no new output, and closed its owned Page 1/1. The wrapper's DPR/source checks are specific to that attempt, not global runtime restrictions. The old statement that production required a 1906 x 986 entry viewport and three backing/rectangle profiles is superseded by the current keyboard action described above; the initial shared-CDP Page viewport and actual DPR are not normalized; the later fit may resize the owned Page from live canvas geometry.

At that historical checkpoint, the other 15 Muda Items were outside the one-work scope and Muda 1 was incomplete. The accepted C result is limited source-ROI-derived output paired with exact D references, per-channel RGB delta <= 2, exact alpha/dimensions and exact lossless roundtrip. It does not prove A original-page bytes, B encoded-domain lossless reconstruction, complete paint history, or whole-source provenance. The seven prior C3 cases remain `NOT_VERIFIED` / `UNASSIGNED`; full 17-item capture is not reported as passed.


The ignored `output/ebookjapan_experiment/e2e-validation/` synthetic audit preparation is VERIFIED: independent Reviewer 19 cases passed (2 positive, 17 negative); the Tester passed 2 positive and 8 negative cases; 4 existing validator-negative cases passed. This verifies only the offline audit logic.

A fresh isolated environment passed Stage 05 Full 17 and Plan 17. This preflight checkpoint preceded the normal Batch below. Evidence: `output/ebookjapan_experiment/e2e/r/full-discovery-stage05-check.json` (SHA-256 `7b8ffde11bee85b21514e412eff97e8ecdf8272bf303f3408103ea66b6c2836b`). Its inventory had 26 records and 17 distinct owned Source/Items; at the preflight checkpoint all Items were pending and 0 CrawlRun rows and 0 Artifact rows were present. The first normal Stage 05 Batch result is recorded above.

The first normal Angel 10 Stage 05 Batch reached 287/287 and strict END with 144 frame groups (one cover plus 143 spreads); every output was C/WebP, with D/A/B zero and no fallback. It created one Run and Artifact, completed one Item, and left 16 pending. The Reader Page closed at 1/1; source pins were unchanged. The archive was 121,973,766 bytes, ZIP SHA `8dcf82d9043b7ffbc6f548ef93dbf43f8649472d506705c7b7ae6ae1fd3f3160`, with prepackage manifest SHA `fdd10a5f4ec2ab0a1a17445490922660da1b805cd0af3e0b3b25a643dd837815`. Audit `output/ebookjapan_experiment/e2e/r/angel-actual-c-d-audit-v1.json` (SHA-256 `d8217da113bf14936c5402a8ba8a3456e282fa9a278ff570647672c5100a3082`) passed 13 checks, including 287/287 independent RAM pixel witnesses; run evidence SHA-256 `f88d31fb76b1293f5a8a2ae4e36726238bc6e0bba9d520b51deac1e6c0912cde`. Reviewer B0 accepted this run's audit. The audit scopes its proof to captured source ROI parts and explicitly does not establish whole-source capture or complete paint history. This was the one-work PASS checkpoint before the two-representative scope; Muda DP1 Run 8 completed as described above. The other 15 Muda Items remain excluded.
