# Discovery / Catalog / Batch Design

## quota対象の公開無料化からの復旧（2026-12-09）

- `AccessResourceUnavailableError(refresh_discovery=True)` はAdapterが要求話の
  既存アクセスを肯定確認し、resource操作を一度もしていない場合だけ使用する。
  未知状態・timeout・identity不一致・残数切れ・消費不明には付けない。
- 通常Batchとgrant-onlyの共通CLI/GUI orchestrationが要求を記録する。
  対象Page、借用resolver guardが終了してから復旧し、失敗した話へのentry replayはしない。
- 登録済みの同じkey・site・Work・Source identity、選択key、enabled/archiveと取得範囲を
  検証し、既存DiscoveryServiceでそのkeyだけをFull同期する。Catalogへの直接writeは禁止。
- 同じsiteの1 Batch run全体で自動Fullは最大3回、同一Workは最大1回。
- WatchlistのIncremental対象OFFは、この元keyだけの有界Full復旧を抑制しない。
  resource passをまたいで共有し、開始前に回数を記録し、失敗・中止で返却しない。
- Fullがcompleteで、元の同一Sourceがavailable/freeへ変わった場合だけ、同じkey・Work・
  requested resourceの別quota候補を再計画する。元話と既存の失敗除外話を再選択しない。
  既存Policy/stock resolver/cooldown/AccessGuard/消費確認を再適用する。
- 復旧は元のスキップ枠に最大1候補を割り当て、`--limit`による枠数を増やさない。
  grant-onlyで公開無料話を取得せず、normalのdeferred経路はgrant後に同じ新候補だけを取得する。
- Full後も元話の公開無料化が確認できなければ、そのrunの同site自動Discoveryを打ち切る。
  不完全Discovery、access拒否、所有不一致、消費や記録の異常は停止し、通常失敗規則を維持する。
- 自動Discoveryの操作期限は180秒。サイト固有の有界走査制約と通常のDiscovery pacingも守る。
  共通CoreやBatchへsite selector/resource名を追加しない。

## Championcross manually acquired rentals (2026-12-06)

When the public row has the exact waiting/instant-ticket icon pair, the
matching visible authenticated row may confirm an active rental through
one exact `eliRentStat` marker with the observed active-rental label and a
finite positive countdown. `mode-read` is a read-history marker and is not
required. Discovery retains the independently classified `access_mode`; a
display countdown supplies a conservative `access_granted_until` only when no
native timer or future saved grant exists. Durations of at most one hour
supply no direct grant. Public free, quota and paid labels alone do not replace
or clear the previous bound. Full and Incremental Discovery use exact native
timer evidence and the explicit negative tuple documented below.

Batch schedules an available quota or paid source with an active future grant
as `direct` without recording new ticket use. The exact episode reader must
show a supported current access marker and fresh same-target native rental
proof; `mode-read` is not required. Native target proof requires both the exact
episode and Work-series rows. The adapter rechecks access before capture and
END. If either native target row or exact current access marker is absent, the
reader stops as unknown.
Automatic paid/coin rental or purchase remains unsupported. Work and Premium
Ticket use is described separately below.

## Championcross Work Ticket Batch access (2026-12-18)

Championcross supports the existing `work_ticket` resource for one selected
Catalog episode per Work. The planner keeps the existing Catalog ordering and
offers quota candidates through the ordinary Batch path; Work selection does
not navigate to a series or inspect sibling episodes. A local confirmed
Work Ticket use creates the existing Work-scoped cooldown state, with a
23-hour minimum, and the fresh native expiry is stored on the selected Source.
An active grant remains a direct candidate. A local cooldown skip occurs
before a browser Page is created.

The episode adapter requires positive authentication and exact Catalog,
canonical, episode-native, Work-header, and `seriesHash` identity. Before an
action it requires native `waitAndFree` state with no access, bonus disabled
false, a unique visible enabled uncovered `wfRead` control, and the exact
site-observed action gate. The observed missing recovery field is accepted only
with this matching client/UI evidence; explicit null, malformed, positive
recovery, stale, or conflicting state stops before action. One scoped POST
containing only the target `articleIds` is permitted after the UI click. The
adapter does not retry or switch resource after dispatch.
The served no-recovery Work component sends the compact JSON body as a string
without setting a Content-Type header. A local synthetic Chromium request
emitted `text/plain;charset=UTF-8`; the site-local Work/Premium checkout guards
and Premium observer accept that exact normalized default while retaining prior
`application/json` support. Bare plain, other charsets, extra plain parameters,
and other media types remain blocked. No shared transport behavior changed.

Consumption is committed only after the exact checkout response and fresh
same-account episode and `seriesHash`-bound series access report the target
grant with a positive bounded native countdown. The source expiry uses the
native remaining time from request start minus a one-second safety bound.
Batch persists confirmed consumption before waiting for the Viewer or
capturing. A later Viewer/capture failure retains that grant and leaves the
Item pending. Any post-dispatch missing/contradictory proof, observer overflow,
account change, or non-200 other than 403/429 is an unconfirmed fatal outcome,
not an expected resource-unavailable skip. HTTP 403/429 remain fatal access
stops, and no possible debit is recorded as consumption without complete grant
proof. An unresolved dispatch is not replayed. Normal Batch continues on the
same Page through END and packaging. Grant-only confirms consumption without
capturing pages, creating an Artifact, or completing the Item.

The served Work success callback reloads the current episode document. The
site-local guard permits one exact canonical same-episode main-frame GET only
after HTTP 200 from the exact Work checkout Request. It consumes the permit
before transport, rejects query/fragment/off-target/repeated navigation and
redirects, clamps it to the bounded reconciliation deadline, and revokes it on
all entry exits. For this reload only, native confirmation requires positive
same-account authentication plus exact target episode and pinned-series
requests that all started after reload. Current-grant checks apply the same
three-request generation boundary. Old authentication or native rows cannot
prove the refreshed document; missing or pre-reload observations wait only
within the existing deadline, while wrong, negative, or malformed fresh
evidence leaves the attempt unconfirmed. The checkout-triggered reload guard
has synthetic Browser coverage. During C3 preparation, a separate read-only
same-page reload on the already-granted C1/C2 target (Work `17c3325950e64`,
episode `09c21ae455176`) returned HTTP 200, followed by fresh HTTP 200 auth,
exact episode, and same-Work series reads from the live Viewer client. This
confirms ordinary client refresh behavior, not a checkout-triggered guard pass.

Historical Stage B1 remains an unresolved checkout request without a response
and is not replayed. The separate C1 Work checkout returned HTTP 200 but its
Batch stopped at `unexpected_navigation` before same-run native proof, so C1
consumption remains unconfirmed. A later C2 read showed a positive finite Work
grant, production Discovery persisted its expiry, and a separate direct/no-
resource C2 run reached actual Runner END with 16 pages and a ZIP Artifact.
Those later observations do not retroactively confirm C1 Batch consumption.
The exact Work-root charge-status label remains unverified; C0 observed the
availability marker only on the episode page. Stage B1's exception-path
snapshot is diagnostics-only and did not reach END, ZIP, or Artifact.

A separate C3 normal Work attempt on Source/Item 201, Work `113178d170944`,
episode `6759fc2ecbd44`, received HTTP 200 for the exact checkout and the
same-target reload. Fresh auth, episode, and pinned `6..6` reads proved a
positive finite `waitAndFree` grant, which was persisted with the Work resource
state. The Runner then stopped on `off_target_episode_api`; Item 201 remained
pending with no END, ZIP, or Artifact. The confirmed use is retained and never
replayed. A later exact-target read-only check confirmed the current finite
grant and no entry controls. A separate read-only request trace found a
same-target `/api/episodes/<target>/like` GET with query; it was aborted before
dispatch and was not marked as prefetch. The failing Batch retained only the
broad guard reason, so this later request shape is consistent with but does
not prove the trigger. Work and Premium guards silently abort exactly that
same-target auxiliary GET when exactly one ticket resource is configured,
without using its response as proof; all other episode suffix/query and
wrong-target requests remain fail-closed. The live request shape was directly
observed only on the Work Viewer; Premium handling is synthetic. A corrected
zero-resource existing-grant Work entry reached the Viewer with fresh native
proof; the production guard aborted the observed same-target `/like` GET
without a violation or new resource operation.

Using that saved C3 grant, a separate C4 direct/no-resource Batch reached actual
Runner END with 23 pages. Item 201 completed and Run 2 produced one ZIP
Artifact of 10,264,444 bytes. No checkout or resource consumption occurred;
the Work resource state stayed unchanged. The Source expiry advanced by only
0.186209 seconds through the native callback. Independent audit passed for all
23 decoded WebP/VP8L pages, manifest/progress slot coverage, actual END, ZIP
CRC/order/member hashes, Catalog Run/Artifact/Item state, and first/middle/last
visual samples. Report: `.tmp/championcross-tickets/tester/p4/c4-independent-artifact-audit.md`.
C4 capture, output, and audit snapshots are isolated under
`.tmp/championcross-tickets/p4-stage-c4/`; C3 receipt and failed-run evidence
are under `.tmp/championcross-tickets/p4-stage-c3/`.

## Championcross Premium Ticket Batch access (2026-12-18)

Championcross also supports the account-wide `premium_ticket` resource. Normal
Batch and grant-only `all` use explicit `work_ticket` then `premium_ticket`
passes. Only Premium opts into per-Work stock resolution; Work Ticket selection
stays on its existing Catalog cooldown and exact episode entry path. Premium
candidates retain their original Catalog order and are clipped to the fresh
account stock count N. The resolver checks only the first Catalog candidate for
that Work. A proven Work-ready state skips Premium for that Work; zero stock
stops the Premium pass before an entry Page, and unknown state fails closed.

The bounded resolver visits the official home, may use the optional daily free
gacha only when fresh authenticated state says `canRollGacha=true` and
`gachaTimes=0`, then reads fresh stock before selecting the first N candidates.
The gacha action is one bodyless UI dispatch per BrowserContext run, including
when its outcome is uncertain. A client retry after HTTP 429 is blocked. The
resolver waits five seconds before refreshing stock. Optional UI failure can
recover through read-only home/auth/stock checks; an auth contradiction is fatal.
Unknown dialogs are not dismissed. Resolver preparation does not visit Work
listings or search sibling episodes.

For an exact Catalog target, the adapter requires fresh same-account stock and
native target access, opens the selected `ifRead` control once, and confirms
only the unique matching dialog showing one ticket and the observed 15-day
term. The single permitted checkout body is
`{"articleIds":[<target episode id>],"amount":0,"ticketCount":1}`. A
confirmed Premium use requires HTTP 200, unchanged authenticated account,
stock reduced by one, unchanged paid coins, and fresh same-target native
`purchased` access with a positive expiry no longer than 15 days. Premium expiry
uses that native timer without the Work Ticket cap or a Work cooldown update.
The Batch layer persists confirmed consumption before Viewer readiness and
capture. Normal Batch continues on the same Page through END and packaging;
grant-only records the grant, returns at END with no pages or Artifact, and
leaves the Item pending. Any uncertain post-dispatch outcome is fatal and is
never replayed.

These Premium paths have synthetic Browser/Batch coverage. Live verification is
also complete for one normal Premium flow: E3D confirmed the receipt, finite
15-day native grant (stock 14→13; coins unchanged), and same-run Runner END25,
ZIP, Catalog Run 7 / Artifact 3, with independent audit B0 and a successful
zero-resource revisit. Earlier E3C separately produced a site-observed debit
(stock 15→14) and purchased grant, but its automatic receipt and same-run capture
remain unknown; its run is immutable and was not replayed. No live gacha spin was
performed.

### P5 E2B lifecycle update (2026-12-19)

Work and Premium have different served completion behavior. Work arms a
one-shot waiter for its exact canonical same-target document reload and requires
the bound HTTP 200 document plus fresh post-reload native proof before capture.
Premium completes in the same document. After the exact checkout request gets
HTTP 200, it performs one bounded auth, stock, target-episode, and exact pinned
series read set inside the original entry deadline. Receipt requires same
account, stock decreased by one, unchanged coins, and fresh finite purchased
proof. Completed contradictions from the checkout epoch stay terminal, and all
valid pending auth/stock/episode reads block receipt even if a newer good row
has completed. A shorter positive postcheckout episode timer caps expiry. Once
the receipt is committed, later Viewer failure retains it; capture still needs
the same-document current-access proof. Current-grant waits do not issue network
refreshes. A same-target `/like` GET is aborted before dispatch only when
exactly one ticket resource is configured, and never supplies access proof.

Live status remains separate from these synthetic gates. P5 E1's Work receipt
was confirmed and persisted, but its Batch stopped before capture and is never
replayed. Work2 E4 received checkout/reload HTTP 200 but its automatic receipt
remains unknown; a later read-only positive native grant was used by a separate
zero-resource direct Run 2 that completed Item 72 with END20 and audited
END/ZIP/Catalog. That later Run does not confirm E4 or same-run
consumption-to-END. Premium E0 verified stock 15 and a unique `1枚`/`15日間`
modal without confirmation. E3C later had one site-observed Premium debit
(stock 15→14, coins unchanged) and a fresh finite purchased grant on a separate
read-only reconciliation. E3C's automatic receipt/Catalog callback and
same-run END/ZIP remain unconfirmed; no gacha spin has occurred.
The prior E2B snapshot passed 258 tests with 0 skips across the Championcross
adapter/policy unit tests, full Viewer browser file, Premium Browser/resolver
selection, and all five Premium Batch cases. A later Premium E3 attempt stopped
before confirmation with checkout/debit 0. A bounded read-only comparison
isolated a valid recovery countdown decrement (`50,253` to `50,250`) as the
only changed episode field. The narrow comparison correction passed 20
focused and 148 affected tests with 0 skips, and independent review approved
the delta. A separate E3B attempt also stopped before confirmation: checkout
and debit were zero, stock remained 15, and saved DOM showed `rentConf` under
`.dialog-content-wrap > .dialog-content > .dialog-btns`, not as a direct dialog
child as the prior selector expected. The exact-chain source/fixture correction
passed Ruff, compilation, 9 focused tests, and the 151-case affected Premium
selection with 0 skips; independent review approved it. E3C passed an unpaid
production preflight and sent one exact checkout POST that returned HTTP 200.
The Premium path is same-document and did not request a document reload. The
initial Batch did not complete automatic receipt proof or write a Source
callback. A later separate read-only reconciliation observed stock 15→14,
unchanged coins, and a fresh finite purchased grant on the exact target episode
and pinned series row. This confirms one site-observed Premium debit/grant, but
not the missing automatic receipt or Catalog completion. E3C produced no
END/ZIP/Artifact in its own run and is never replayed. The current adapter
performs one bounded same-document auth/stock/episode/pinned-series read set
after checkout HTTP 200, preserves completed contradictions and valid pending
reads, and keeps all proof inside the original deadline. The affected unit and
browser selections have 307 unique passes and 0 skips; one test-double setup
failure and one Windows path-length failure passed isolated reruns on the same
source. See the ticket [PROGRESS](../runbooks/championcross-tickets/PROGRESS.md)
for commands, output, and final review status.

E3D completed one exact Premium checkout for Source/Item 199 / episode
`298f6ae5ce349`: receipt confirmed, stock 14→13, coins unchanged, same-document
Runner END25, ZIP and Catalog Run 7 / Artifact 3 completed Item 199. Independent
audit B0 verifies same-run slots 1–25, image/hash/progress data, ZIP integrity,
and visual samples; a separate zero-resource revisit also passed. Work3 used
one exact Work Ticket for Source/Item 49 / episode `6cfec75258a9d` / Work
`534bba8740256`, then reached receipt, END15, ZIP and Catalog Run 1 / Artifact 1
in that same execution. Independent audit B0 and a fresh zero-resource revisit
passed. Both requested same-run resource flows are verified. The two successful
same-run verifications used Work 1 and Premium 1; total site-observed Premium
debits were 2 including E3C, whose automatic receipt remains unknown. Gacha and
coin spend were 0; historical Work attempts remain separately ledgered. The first Run 6 slot audit
failure was retracted: body count 23 is cardinality, and prior same-episode DOM
maps physical slots 0=top PR, 1=blank and body slots 2–24; corrected audit B0
passes, with no claim that the prior DOM was Run 6 DOM. Details and retained
failure history are in the ticket [PROGRESS](../runbooks/championcross-tickets/PROGRESS.md).

Full and Incremental Discovery also reconcile Championcross's authenticated
episode/Work native rental state into the existing Source grant expiry. A fresh
same-account, exact-query, unique-target `waitAndFree` or `purchased` row with a
positive bounded timer uses request start plus remaining seconds minus one.
Work is bounded to 72 hours and Premium to 15 days. A fresh native timer can
replace an older deadline to represent a verified renewal. Identity-matched
display rental countdowns are weaker and only establish a conservative expiry
when neither a fresh native timer nor a future saved expiry exists; display
evidence never extends or shortens a saved future grant. Incomplete, duplicate,
unknown or conflicting evidence preserves the existing grant. Clear is limited
to an authenticated exact query and unique target row with
`hasAccess=false`, `accessType` `waitAndFree` or `paidContent`, and a missing or
exact-zero timer. `purchased` is not ownership and does not rewrite the public
access mode.

An active finite grant can make an independently classified public `quota` or
`paid` Source eligible for direct access after exact same-target native and
Viewer proof; unrented `paid` and `unknown` remain ineligible. The unread rental
Viewer may use the exact paid-price wrapper and does not require historical
`mode-read`. Existing grants require no new ticket use in normal Batch; a
grant-only target is an expected already-granted skip with no consumption,
Artifact, or Item completion. Only exact same-document ordinary, campaign, or
member-campaign free proof sets `refresh_discovery=True`; a rental is not a
public-free refresh signal. Native positive updates and explicit clears occur
through Discovery, not direct Catalog writes or a change to the shared
consumption callback. That callback remains monotonic for initial grants and
extensions; it does not persist shortening or clear. During a current Page,
the effective deadline is the minimum of the saved Source bound, fresh native
bound and current exact proof. The native/current proof still blocks at the
earlier deadline, and the next Discovery refresh persists a shorter bound or
explicit clear.

The synthetic direct-rental fixtures include both exact episode and Work-series
native rows. They do not establish that every omitted-preview live target is
present in both responses. No live P3 ticket, gacha, capture, or save action
was performed.

For the first Catalog quota target in Work `17c3325950e64`, the natural
same-Work windows omitted the target. A bounded exact-number `10..10` response
returned that target as its sole row; this is empirical point-response evidence
for that target only, not proof of the UI's automatic range formula. The
corrective implementation keeps exact target/query binding, treats pending or
conflicting observations as unknown, and caps current access at a newer shorter
same-type timer. The R3 point-mapping preflight was a bounded observation for
Work `17c3325950e64` / episode `09c21ae455176`; it did not establish the UI's
automatic range formula or strict-probe header identity. Later, C3 independently
verified fresh target-bound native proof for Work `113178d170944` / episode
`6759fc2ecbd44`, and C4 reused that saved grant for a direct capture. These
later observations do not generalize range mapping to other Works.

## Championcross campaign free episodes (2026-12-02)

Championcross maps the exact row-local `eliFreeBadge` with `無料` or
`今なら無料` to `free`. The member-only `eliMemFreeBadge` with `今なら無料`
requires the same badge on the exact matching episode in the settled
authenticated listing. Conflicting or incomplete access evidence is
`unknown`. Campaign expiry is left unset. The observed waiting/instant-ticket
icon pair continues to classify as `quota`.

Free Batch candidates open their exact Catalog episode URL once per attempt.
The adapter checks the canonical URL, Work header, Viewer Work ID, and live
entry gate on that document. A current preview row, when present, must match
the episode and show the supported free access evidence. When the observed
preview omits the episode, a matching episode header and the site's direct
Viewer mode provide the entry proof for the identity-bound Catalog candidate.
Batch performs no Work listing navigation. A mismatched route or identity
fails the acquisition without following the unexpected page. An exact charge
gate on the requested episode is an unavailable candidate. The adapter
rechecks the episode and access gate before capture and END.

Manual crawl keeps the bounded canonical Work listing lookup for a campaign
episode missing from the preview. A fresh Full or Incremental Discovery
updates existing Catalog access modes.

## HERO'S WEB manually acquired rentals (2026-11-24)

Discovery recognizes the authenticated exact-row `eliRentStat` structure with
the `レンタル中 閲覧期限` prefix and a duration of `D日+H時間`, `H時間` or `M分`.
It retains `access_mode=quota` and uses the scan start plus the displayed
duration minus one hour for rounding as the scheduling bound in `access_granted_until`.
Hours must be 0–23, the day/hour duration is capped at 15 days, and the
minute-only display accepts 0–59 minutes. A nonpositive conservative duration
clears the scheduling grant, so minute-only rows supply no direct candidate.
Known free/quota/paid observations explicitly replace or clear the previous
grant; unknown observations preserve it. Full and Incremental both refresh
every validated range and retain existing Item status/history.

The visible authenticated owner may show this rental while the observed
zero-area hidden public list retains the exact quota-icon pair or the exact
paid coin-price structure. This access difference requires positive
same-document auth and identical ordered episode identity, title, date and
other row metadata. The visible rental supplies `quota` and the conservative
grant. A later complete observation of the paid price on the visible owner
classifies the Source as `paid` and clears the grant. Root, style, range,
stability and navigation checks remain required.

Site Policy admits an available quota Source only while its aware finite grant
is future, selecting `direct` with no resource consumption. Expired/unproven
quota remains ineligible. Identity-bound Batch entry still requires the exact
current episode/Work and actual usable Viewer, with charge/login gates and
non-GET requests blocked. Manual crawl retains its free-only preflight. No
automatic ticket use, resource pass, grant-only action or Catalog schema change
is introduced.

## Normal Batch single retry (2026-11-22)

Normal CLI/GUI Batch gives an eligible acquisition timeout one fresh-page retry:
initial attempt plus one retry, at most two attempts of the same Item/Source/Target.
No error-message or page-position equality comparison is required. A successful
retry continues the Batch. If both attempts end in eligible acquisition timeouts,
the continuation gate requires both Pages to be closed and both failed CrawlRuns
to be recorded. Leave the Item pending, keep its failed candidate result, and
continue to later eligible candidates and sites. Exclude that Item for the rest
of the current Batch, including existing resource passes and later sites in the
same GUI job. A retry that becomes unavailable or fails outside this gate stops
the Batch, subject to the readable-viewer UNKNOWN rule below. Expected first-attempt
unavailability keeps its existing skip behavior.
Grant-only, Discovery and manual single-URL crawl do not acquire this retry loop.

Only an exact PageChangeTimeoutError, Playwright TimeoutError or built-in TimeoutError
raised while CrawlerRunner.run is active is eligible for retry. UNKNOWN never
replays. Access stops, capture-unavailable errors, guard limits, entry-not-attempted/auth
signals, configuration/output failures and packaging/finalization failures stop.
Failure recording or consumption-persistence errors also prohibit
retry. AccessGuard 403/429/challenge/CAPTCHA and operator cancellation stop immediately;
a fatal rejection observed during timeout diagnostics/cleanup takes precedence.
The shared repeated-content guard raises SameContentExceededError (a subtype
of PageChangeTimeoutError), so it cannot be mistaken for a retryable timeout.
Existing relevant-host rules and Adapter-internal bounded retries remain authoritative.

For `UnknownPageStateError` during non-consuming direct acquisition, the adapter's
bounded read-only check must confirm the exact episode, visible body, and absence
of access gates. Every registered Batch site supplies this check. Page turns, END
proof, and capture readiness are outside this check.
Keep that Item pending, record the failure, and continue once all attempted Pages
close and failed CrawlRuns are recorded. Exclude the Item for the current run.
Unproven viewer state, access rejection, uncertain consumption, open Pages,
recording failures, and interruption stop the Batch.

After successful bounded Page cleanup, Executor revalidates the exact target and
current Site Policy. Only eligible non-consuming direct access can be retried.
A newly consuming quota candidate additionally requires matching confirmed observed
consumption and its persisted grant; a before-run reservation is insufficient.
No refund, new quota use, resource/source fallback, resume-session reuse or automatic
Discovery occurs. BookWalker quota/capture sessions retain their no-auto-retry
contract. Yanmaga opts out through SitePolicy.allows_automatic_candidate_retry()
because even direct GET can initiate first-free rental and its entry must not replay.

Before the retry, apply the site's existing inter_candidate_delay_ms once (default
3000 ms, explicit 0 remains valid); cooperative stop checks are at most 200 ms apart.
The retry opens a fresh Page and Adapter, restarts acquisition from the beginning,
and uses a new output directory and CrawlRun. First-attempt files/diagnostics and
all confirmed consumption remain. Only successful packaging/finalization completes
the Item. An earlier confirmed resource-pass stop applies even when the direct
retry ends in a candidate-local failure.

The logical candidate, GUI progress and --limit count once. Each actual acquisition
attempt has its own CrawlRun; candidate_retry events and retry_scheduled/retry_started
metrics retain the first error, CrawlRun ID and diagnostic directory. Only the final
candidate result changes success/failure counts. retry_count is 1 only after the
second attempt starts, including when that attempt fails. The CLI and GUI job
retain a failure outcome after the remaining eligible work finishes.

## Younganimal Premium stock passes (2026-11-21)

Younganimal exposes explicit Work Ticket, then account-wide `premium_ticket`
passes in normal Batch and grant-only `all`, using the Hanayume stock-selection
contract below. Premium alone opts into per-Work resolution: read live stock N,
open only the first candidate to verify eligibility/wallet, select the first N
Catalog candidates, and refresh stock at the next Work. Zero stops the pass;
unknown state fails closed. No search through quota episodes, per-Work Premium
limit, durable balance, Work cooldown update, or implicit resource fallback.

The current native labels are すぐ無料チケット / すぐ無料ガチャ. Home preparation
closes the unique open campaign dialog with its `popClose` or legacy `closeCpPop`
button, including a delayed popup that obstructs the home link or spin button.
The handlers stay active through the spin. Each home/gacha route permits one
campaign close and one charge-complete notice close (at most four total).
Younganimal also dismisses the observed charge-complete informational popup:
an open native `dialog.dialog[data-e2e="pop"]` with the exact Japanese
`h2.dialog-h.mode-waitfree` heading, through its unique footer
`div.dialog-f > button.dialog-f-btn` labeled `閉じる`. The read link and top X
are not used. Missing/changed/duplicate controls or a form-owned close are
rejected. Known campaign buttons accept the observed `button` and `submit` types.
Worker stdout `Younganimal home popup:` records bounded structural metadata at
home readiness with a popup, detection/dismissal and preparation/close failure.
It includes dialog/control tag/class/`data-e2e`/type/role, heading-marker count,
close/read label booleans and covering-element ancestors. Titles, URLs, account
values, HTML, images and raw API data are excluded. Unknown popups are not clicked.
The native daily action is attempted
once only when `canRollGacha=true,gachaTimes=0`; an absent home entry or already
used native state continues to stock selection. After one click, wait five seconds,
then read fresh ticket stock. Result/API outcome matching and result-panel waits
are deliberately absent. Optional preparation errors are logged without replay;
recover positive account authentication and fresh stock before selecting anything.
Unknown stock/auth/access and AccessGuard/cancellation still stop. No public share
or replay occurs. The existing total 65-second resolver budget remains.

Premium entry validates the selected header and three native IDs, positive
authentication, continuing Work Ticket recovery, exact ticket stock/coins, then
`ifRead` and `rentConf` (1枚 / 15日間). A page-local gate permits only one exact
zero-coin, one-ticket POST for that episode. Confirmation requires HTTP 200,
same-account fresh native `purchased/hasAccess=true`, positive <=15-day timer,
exactly one stock debit and unchanged coins. Existing bounded native parsers,
aggregate-conflict checks and episode route guard are retained. Confirmed debit
and expiry survive later Viewer/capture failure. Younganimal's existing no-cap
expiry policy preserves the native expiry; no shared production change is added.
Work Ticket keeps its original one-per-Work / 23-hour path. See
`note/11_younganimal.md` and `runbooks/younganimal-premium/README.md` for validation.

## Hanayume Premium stock passes (2026-11-21)

Hanayume exposes `work_ticket`, then `premium_ticket` (すぐ無料チケット).
Normal Batch and grant-only `all` replan between explicit passes. Only Premium
opts into per-Work stock selection. Work Ticket retains its Catalog-only 23-hour
cooldown, one-per-Work limit and original entry path. Premium has account-wide
live stock, no per-Work consumption limit and no durable resource balance/state.

Premium's guarded resolver visits home and closes the unique open
`dialog.dialog.mode-campaign[data-e2e="pop"]` through its scoped
`button.dialog-btn.mode-campaign[type="submit"]` with `popClose` or legacy
`closeCpPop`. The handler also covers a campaign that appears while the home link
or gacha spin waits for actionability; it is removed after the spin/settle or on
failure. The close is attempted at most once per home/gacha route (two total).
Duplicate, repeated or unknown controls are not clicked. Worker stdout records
`Hanayume home popup:` structural diagnostics on detection and home-navigation
failure, and a dismissal result: bounded dialog/control tag, class, `data-e2e`,
type, home/gacha phase, link/spin counts, covering-element ancestors and their
controls, plus other visible modal structures. No text, HTML, account values,
URLs or images are logged. The resolver follows the visible daily gacha
link if present. A positively ready
account with no visible link continues to stock selection. On the gacha page,
only native `canRollGacha=true, gachaTimes=0` permits one normal spin. After the
click, wait five seconds without checking the result, then fetch fresh stock.
Result-field parsing, result-panel matching and the old 35-second result wait
are removed. A preparation error is logged and skips the remaining gacha work;
read-only home/auth recovery and a new stock request are required to continue.
Pre-gacha stock never authorizes selection after either success or failure.
Unknown stock/auth/access, fatal AccessGuard stops and cancellation remain fatal.
No daily ledger, share, retry or replay is implemented. Existing resolver budget
configuration retains a bounded total 65-second preparation budget. This optional step may acquire free stock but
does not consume an access resource or create a grant/Artifact.

`GET /api/userPoint.bonusValue` is the account balance; `paidCoin` is separate.
Home zero ends the pass before episode entry. Otherwise only the first Catalog
candidate is opened to verify its exact episode/work IDs, current Work Ticket
recovery and episode wallet stock. Only the first N candidates in the unchanged
Catalog order are selected. No later candidate is opened to discover eligibility.
At each next Work the balance is refreshed; zero stops the whole Premium pass,
and unknown/contradictory state stops closed. Charged Work Ticket state selects
no Premium target for that Work. Every selected entry independently verifies its
exact native three-ID binding; no additional listing traversal is introduced.

Entry validates the unique `ifRead` action, then the unique open confirmation
with `1枚`, `15日間` and `レンタルする`. Each action is dispatched at most once.
A page-local checkout gate permits exactly one native POST containing only the
selected `articleIds`, `amount=0`, `ticketCount=1`; other/duplicate checkouts are
aborted. Confirmation requires HTTP 200, exactly one stock debit, unchanged
coins, continuing Work Ticket recovery and exact current-episode
`purchased/hasAccess=true` with 1..1296000 seconds. The native request-start plus
remaining seconds minus one supplies expiry; it is not capped by the unrelated
72-hour Work Ticket fallback. Confirmed debit is latched before later viewer/
capture/packaging failures. Viewer readiness/control disappearance still gate
successful entry. At most two exact read-only account/current-episode refreshes
share one five-second reconciliation window; clicks are never retried.

Normal capture continues on the same Page. Grant-only saves the source grant,
captures no CONTENT/ZIP and leaves Item pending. Premium never updates Work
Ticket cooldown. A preexisting readable target spends nothing; entry-only skips
that target without ending the Work or inventing consumption. Confirmed last
ticket completes its candidate before stopping without another Page or sleep.

## Comic DAYS Premium stock passes (2026-11-21)

Comic DAYS exposes `work_ticket` followed by `premium_ticket` (native label:
いつでもチケット). Normal Batch and grant-only `all` replan between these explicit
passes. Explicit `--grant-only work_ticket` never selects Premium. Within each
pass, existing Catalog ordering and acquisition scope remain authoritative.
Work Ticket keeps its one-per-Work limit, 23-hour cooldown and exact entry path.

Both execution modes use guarded per-Work selection only for Premium. Work
Ticket uses its original candidate path: Catalog cooldown checks run without
stock resolver Pages or waits, then eligible targets use exact entry. The
resource-aware Policy hooks return false for Work Ticket/the default pass and
true for Premium. Premium visits the official home, waits three seconds,
then reads one Work page's `userAccount.eventTicketCount` and Work Ticket state.
The home visit happens on each Premium Work stock resolution; no daily timer or
durable balance/cache is used. Only the first N quota candidates are selected,
bounded further by the shared execution limit. The native full Atom feed binds
their episode IDs to the observed series without opening them individually.
Zero ends the Premium pass before entry or later Work checks. Unknown stock
stops closed. A charged Work Ticket selects no Premium candidate for that Work.

Each selected entry still rechecks the exact target, 72-hour contract, native
Work Ticket priority, positive stock and unique visible Premium control. One
normal UI click is confirmed by exactly one account ticket debit, unchanged
Work Ticket recharge state and the same episode's unlocked viewer with both
ticket controls absent. No click is retried. The existing read-only recovery
window handles a possibly dispatched click. Last-ticket success finishes its
capture/package or entry-only persistence before stopping the pass. Premium
does not update Work Ticket cooldown; grants use the existing conservative
71-hour fallback and fresh Discovery may replace it with native expiry.
Paid actions and implicit resource fallback remain forbidden. No schema change.
An already-readable selected Premium target is non-consuming: normal entry
continues to the existing capture flow, while grant-only skips only that target
with `already_accessible`/`stop_work=False` and does not invent a grant or debit.

## Yanmaga saved episode entry (2026-11-21)

Normal acquisition uses the saved canonical public episode URL, without internal
Full Discovery or work-list expansion. An ordinary direct episode GET may start
first-free rental intentionally. Confirmed finite grants are still saved through
the existing observer before capture where available. Initial navigation failure
does not trigger another entry/metadata retry: explicit Full Discovery refreshes
changed access state and can recover a finite active rental for replanning.
Catalog `free` does not distinguish ordinary-free from first-free and is not
converted into a new persisted subtype.

Existing grants still require future saved expiry and fresh exact active Rental
History before Source entry, using the safe account page rather than a work list.
Work Ticket also keeps complete history preflight and one exact Source modal
submission. The target-bound live modal replaces work-row markers as the resource
proof. No implicit resource fallback, quota-rule change, new Catalog schema,
automatic Discovery or Item/Artifact success on failure is introduced.
Viewer terminal evidence comes from the main reader's current-episode native
rental-card response and exact displayed controls, not saved Catalog ordering.

## Yanmaga rental refresh (2026-11-20)

Authenticated Discovery observes the complete bounded native Rental History,
including GET/Turbo More pages, before classifying markerless rented episodes.
A fresh exact active rental with a finite bound may replace an expired or
missing stored grant and classify the Source as `quota`; Site Policy selects
`direct` while the confirmed grant is active. A complete exact absent/expired
history observation explicitly clears the stored grant. A previously known
`quota` Source retains that underlying category when its current listing is
otherwise unknown, so Policy can select quota after the grant ends. Previous
free/paid/unknown states are not guessed into quota from inactive history.
Unknown, incomplete or ambiguous history neither proves expiry nor clears a
grant. Actual ticket availability and consumption remain live Adapter proofs;
refresh does not consume a ticket, refund quota, or alter Item/Run/Artifact state.

Rental History contains rental events: a re-rental can produce multiple cards
for the same exact episode across its native pages. After complete bounded
traversal, accept one valid active card only when every other exact-target card
is explicitly expired under the existing native structure checks. All-expired
cards prove inactivity. Multiple active cards, hidden/malformed cards, and
target anchors outside the verified collection remain unknown; card order does
not select a winner. The same resolution applies to existing-grant preflight.

Discovery and the existing-grant direct preflight accept exact Rental History
countdowns up to ten days. A fresh finite countdown above the 72-hour Work
Ticket bound is recorded as `paid` with a rental expiry. A previously identified
`paid` Source keeps that mode when the history countdown shortens or complete
history proves inactivity. While the grant is active, Policy selects `direct`
without consuming a resource. Once the grant expires, the paid Source is
ineligible. Work Ticket and first-free consumption confirmation retain their
respective countdown limits.

Yanmaga's day-only countdown uses observation start plus `D*24-1` hours,
minus five seconds of response-clock margin, as an eligibility estimate in
`access_granted_until` (including D=1). It is not a proven exact expiry or
lower bound: the display's rounding is not exposed. Before Source entry the
Adapter must reconfirm that exact rental is currently active, even while the
stored estimate remains future. Fresh finite observations refresh an existing
quota Source's grant as well; fresh verified inactivity clears it. Hour
countdowns retain their existing one-hour-margin lower-bound contract.

## Hanayume read-only Catalog repair

Stage 01 repair is independent of normal Discovery reconciliation and the
16-missing-ID automatic identity limit. It compares all stored histories,
including an already completed new Source, and emits candidates/annotations
only. An exact two-endpoint API identity is distinct from equal body bytes;
no Item status or Source identity is inherited. Availability is a comparison
partition, not a durable generation marker. Reports do not affect Batch,
acquisition flags, scope, archive_order or archive_segments. Persistent
retirement across later Full Discovery is implemented by Stage 02 as an explicit
local maintenance action, documented in the repair Runbook.

Stage 02 consumes a human-adopted report, not an automatic equivalence claim.
It retains old completed identity graphs only with verified existing ZIP facts
and a pristine donor; otherwise the operator may retain the old acquisition as
external coverage on current Items or use/reacquire the current structure.
No new completed Item is fabricated from a split/merge guess. Old Sources are
assigned to `history:hanayume-repair:<original-key>` with acquisition disabled.
The maintenance registers this noncurrent local binding in the existing
acquisition-scope configuration history, not in native listing evidence. Scope
Sync therefore classifies it through the existing removed-key rule. Ordinary
Full only enables its current key, leaving retained histories disabled.
Vacated old IDs receive inactive aliases; if the site lists such an old ID
again, the existing key-ownership guard stops incomplete rather than creating
a duplicate pending acquisition. Explicit re-review is then required.
Run/Artifact/resource histories and archive locators remain intact. Identity
maintenance may remove only an already validated history-free donor. Apply is
backed up, token-bound, one transaction and idempotent; no Watchlist edit or
normal Discovery/Batch/Grant-only contract changes are introduced.
For old/new pending pairs adopting the current side, obsolete old rows without
any acquisition/usage history, grants, manual edits, sibling Sources or custom
Targets are explicitly deleted instead of archived. Pending rows with protected
state are retained with a reason. The current `(site, external_id)` remains,
so repeated current Full listings update it without recreating a duplicate.
Deleted obsolete IDs have no alias reservation; if the site publishes such an
old ID again, ordinary Discovery can create a new pending acquisition for it.
This differs from completed identity reuse, whose old IDs remain reserved.
The history key is a local Catalog binding, never a new Watchlist target or
Work. Ordinary unbounded Full currently enables all Sources under its key,
including missing/unavailable rows; availability and acquisition assignment are
separate. Scope Sync also assigns every unbounded-key Source as owner. Moving
retained rows to a noncurrent binding preserves OFF without changing these rules.
Completed Items would still be excluded from Batch even if this flag were ON.

Stage 03A can separately move history-only ZIP files into Books-history and
update all matching Artifact locators after backup/hash/reference preflight.
Current Items (including retained old acquisitions now serving new IDs), active
external coverage and shared paths are preserved. Pre-migration projections are
read-only. Existing Run/status/manifest snapshots are not rewritten; historical
status sidecars may still require separate numbering/collision maintenance.
File/DB updates have a recovery journal, not a cross-filesystem atomic commit;
forced termination requires explicit recovery from that journal and backup.

## Hanayume coin-only episode classification (2026-10-25)

During its existing listing traversal, Hanayume Discovery classifies an otherwise
unknown row as `paid` only with fresh canonical-series authentication and an
exact same-work/episode natural `GET /api/series/access` observation with
`accessType=paidContent`, strict `hasAccess=false`, and an omitted
`timeRemainingInSeconds` field. This positively observed denial clears a stale
`access_granted_until`. Null, malformed, zero, positive or out-of-range timer
fields are distinct from omission and do not prove this state. Missing,
duplicate, foreign, unauthenticated or unsupported native rows remain unknown
and preserve stored grants. Exact free classifications retain precedence;
the existing public/history conflict gate and premium-ticket rental expiry
rules remain required. The adapter issues no extra API request. Existing
Policy excludes a paid Source without a future grant from Batch, with no
ticket or coin consumption.

## Hanayume episode identity changes

The Hanayume adapter can report a candidate only after an exhausted unbounded
Full listing. It probes a bounded set of missing old IDs and requires exact,
non-redirecting old and new API responses with mutually consistent native
episode, summary, access, series, and index identifiers. Title, display order,
content ID, and neighboring rows are diagnostic signals only. Any malformed,
foreign, ambiguous, or incomplete result remains unresolved and is surfaced
to the operator.

The common maintenance transaction updates the current Source external ID and
web/default locator while retaining Item/Source IDs, status, CrawlRuns,
Artifacts, quota records, and archive paths. Historical
`crawl_runs.external_id_snapshot` values remain unchanged. It rejects a donor
with any acquisition history or a running old CrawlRun, invalidates the old
listing proof, and marks acquisition scope stale. Automatic carry-forward
rebuilds the proof after that same exhausted Full; a manual CLI apply requires
a subsequent successful Full Discovery. Catalog schema/version is unchanged.
The explicit CLI procedure and dry-run token are in
`docs/HANAYUME_SOURCE_IDENTITY.md`.

## Younganimal active rentals, manual ticket grants, and direct reader entry (2026-10-18)

Younganimal Discovery joins settled `epListUser` account rows to canonical
public episode identities using exact normalized titles. Account rows never add
Items or display positions; duplicate IDs and title conflicts fail closed.
Exact normalized `レンタル中 閲覧期限 D日+H時間` observations map to `paid`
with `access_granted_until = observation start + D days + H hours - 1 hour`.
This conservative lower bound requires days 0..14, hours 0..23 and a positive
duration. Exact free remains free and takes precedence. Unrecognized or
ambiguous observations preserve a previously stored grant; a positively
observed denial or valid grant may refresh it.

An exact public row-local `今なら無料` badge maps to `free` only with fresh
authenticated natural-response evidence for the same work and episode:
`accessType=trial` or `memberOnlyFree`, `hasAccess=true`, and an omitted
`timeRemainingInSeconds` field. The badge alone, a native permission alone,
missing/duplicate/foreign native rows, unsupported types, contradictory access,
or any timer field do not prove free access. Such badge observations remain
unknown and preserve stored grants. A proven free observation clears a stale
grant; no campaign expiry is inferred (`free_until=NULL`). The existing
non-consuming direct reader entry still rechecks the live episode access gate.
This site-local contract was verified on 2026-10-25; it adds no API requests.

During ordinary canonical work-listing traversal, the adapter may observe the
site's natural `GET /api/series/access` and `GET /api/auth/session` responses.
It issues no additional API requests. An authenticated, exact work-bound
`seriesAccess.episodeAccesses` row with `accessType=waitAndFree` is classified:
`hasAccess=false` with a missing or exact zero timer is a `quota` candidate;
null, positive, or malformed timers leave that state unknown. `hasAccess=true`
with a valid positive `timeRemainingInSeconds` is a quota access grant using
the conservative request-start-plus-seconds-minus-one bound. An exact
rental-label bound may shorten that grant.
For coin-only episodes, an exact `accessType=paidContent`, `hasAccess=false`
row with no `timeRemainingInSeconds` field maps to `paid` and clears a stored
grant as a positively observed denial. This is the live-observed unpaid
coin state (2026-10-24); no price/text heuristic or additional request is used.
Other paid-content access/timer combinations remain unknown and preserve a
stored grant. Exact free and active rental labels retain precedence; paid-content
timers never create or shorten a grant. Other access types, contradictory
timers, missing or duplicate rows, foreign work IDs, and unavailable
authentication remain unknown. These native observations do not override an
exact free label or an active rental classification. Manual grants therefore
become non-consuming `direct` when an
active native timer is observed; unknown native state preserves existing grant
metadata.

The natural-response observer drains its bounded pending bodies after the
listing traversal. Discovery checks AccessGuard again after that drain and
before constructing or yielding records, so a late fatal response cannot make
an incomplete listing appear complete.

`YounganimalSitePolicy` exposes a `work_ticket` pass with work scope and a
limit of one ticket per work. A consumed ticket starts a local minimum 23-hour
same-work cooldown; a longer configured interval is honored. Free and active
rental sources remain non-consuming `direct`. Its subsequent account-wide
Premium pass follows the stock contract at the top of this document. The source classification is
implemented in Discovery and SitePolicy.
The Younganimal adapter now implements the explicit `quota + work_ticket`
entry and grant-only path locally: it uses the exact Catalog episode URL,
requires fresh authenticated work/episode state and one trusted wait-free
control, and confirms use with the observed target-bound checkout plus native
false-to-true state. Normal Batch then keeps the same Page for the existing
Viewer/Capture path; grant-only records the use and leaves the Item pending.
This Phase 03 synthetic implementation awaits independent review and Phase 04
live CLI verification. No shared Core, Catalog schema, or resource orchestration
change was made.

Incremental refreshes every row in the validated requested scope so old access
changes are not hidden by a newest-known streak. This uses the existing stop
hook and adds no requests beyond the natural responses from the already-buffered
listing traversal; incremental never reconciles unseen sources as unavailable.
The existing direct-entry route and strict body, identity, capture, and END proof
remain required. No shared Catalog schema, Core access strategy, or resource
rules change.

## Hanayume Work Ticket minute countdowns (2026-10-24)

Authenticated Work Ticket rental history accepts the exact `レンタル中 閲覧期限 `
prefix with `N日+H時間`, `H時間`, or `1分` through `59分`. Minute countdowns
were observed on NG Life, Boku no Chikyuu wo Mamotte, and Souryuu no Sobayounin.
The unique episode-local `mode-read` row and single rental marker remain required;
the display alone never establishes access. The exact native work/episode
`waitAndFree`, `hasAccess=true`, and strictly positive bounded remaining seconds
are still required, and expiry still uses the native request start plus seconds
minus one. Zero/out-of-range minutes and malformed labels remain unrecognized.
Premium-ticket display-derived expiry retains its existing hours-based contract.

## Hanayume premium-ticket rentals (2026-10-24)

The API name `purchased` can represent an already active premium-ticket rental;
it does not establish permanent ownership. Discovery accepts its public/history
badge difference only with fresh series authentication, an exact same-work/episode
native `purchased` row with `hasAccess=true` and no explicit zero timer, and a
unique matching-title account row with one `eliRentStat` marker that is also its
sole access label. The account row must have `mode-read` or exactly the observed
`series-eplist-item mode-store-item-blank` classes. Read-only live investigation
of 高嶺と花 第4話① on 2026-11-22 confirmed the latter shape with an active exact
`purchased` grant and rental countdown; `mode-read` is therefore not mandatory
for this Premium rental shape. Work Ticket history still requires `mode-read`;
other unrecognized unread classes do not establish a grant.
The exact displayed `D日+H時間` or `H時間`
countdown supplies `access_granted_until`: observation start plus the displayed
duration minus one hour, matching the display granularity conservatively.
Days are bounded to 0..14 and hours to 0..23; zero/one-hour lower bounds,
unsupported units and malformed text establish no grant. The native 72-hour
Work Ticket timer limit remains unchanged and is not used to calculate this
premium-ticket expiry. Exact free labels keep precedence; other verified premium
rentals use `access_mode=paid` with the display-derived expiry, never `owned`.

Hanayume SitePolicy selects an available paid source as non-consuming `direct`
only before its stored expiry. A paid source without a future expiry is skipped
and never falls back to a Work Ticket. Discovery records no ticket use or work
cooldown and introduces no premium-ticket consumption operation. Existing
`waitAndFree` grants retain their native-second expiry calculation. No CLI,
shared runtime, Catalog schema or resource-selection change is needed.

## Piccoma access classification and viewer entry

Piccoma's observed listing marker sets `{waitfree}`, `{waitfree, zeroPlus}`,
and `{waitfree, bingefree}` (each with the `PCM-epList_status_` prefix) classify
as `quota`: 待てば¥0, ¥0＋, and 爆読み. This is inventory classification,
not unconditional free access or permission to consume a resource. Standalone
zeroPlus/bingefree, conflicting free/point/grant markers and unknown marker
combinations remain unknown. These badges alone establish no access grant.

For point-priced episodes, the sole `PCM-epList_status_point` access marker
plus one positive integer current-price `.js_point` within that marker proves
`paid`, even when the status wrapper also contains campaign copy or an old
`PCM-prdEp_point_off` price. Old prices and campaign text are not parsed as
current prices. Multiple, empty, zero, negative or malformed current prices
remain unknown. Without a current-price node, the previously supported exact
positive-integer whole label is retained. Discovery and fresh viewer preflight
use the same rule. Piccoma Policy returns an ineligible `paid` decision, so
pending Items count as 有償未取得 without enabling purchase or resource use.

For a purchased episode, Discovery requires the logged-in listing's exact
`購入済み` status with one visible `PCM-epList_status_buy` badge and no conflicting
access marker. It records `owned` with no grant expiry. The Piccoma Policy
selects an available `owned` Source as non-consuming `direct`. Viewer preflight
revalidates the target row using the same rule, then opens its canonical reader
URL. It accepts `/web/viewer/s/{product}/{episode}` for the same product and
episode after this purchase proof or an active manual grant. The Catalog and
manifest keep the canonical `/web/viewer/{product}/{episode}` URL.

Piccoma Discovery records already active manual unlocks as `access_mode=quota`
with the existing `access_granted_until` field, never as unconditional free.
Evidence requires the sole `PCM-epList_status_waitfreeRead` marker and normalized
`閲覧期限 残りN時間` text (positive whole hours, at most three digits). Since exact
expiry/rounding is not exposed, the eligibility bound is observation start plus
`N-1` hours. One-hour countdowns are not eligible; zero/minute/unknown forms
establish no grant. All validated rows explicitly observe the grant field to
clear stale grants, and record `access_checked_at`.

Both full and incremental Piccoma Discovery refresh the entire requested scope:
manual grants and purchases can change on old episodes beyond a known-row boundary. The
existing site-specific incremental stop hook is used; incremental still does
not reconcile unseen rows as unavailable. Item completion/artifacts are retained.

Normal Piccoma Batch admits available free and purchased sources, active manual grants, and
otherwise-eligible quota sources. Eligible quota candidates use the logical
`piccoma_ticket_auto` resource and site-owned live checks to choose one exact
free ticket kind; the default Batch does not require a Piccoma-only flag or
checkbox. Grant-only exposes `work_ticket` (waitfree / ¥0+) and
`binge_ticket` (binge-free). `--grant-only all` visits each Work once, checking
both resource pools together, then executing explicit Work-ticket followed by
Binge-ticket passes within that Work. After an earlier pass attempted entry,
the next pass replans against current Catalog and refreshes only this Work's
remaining original candidates. Its pre-entry selection is never reused after
an attempt. Work order is first appearance in the policy-ordered planned pools;
shared balances can therefore be allocated differently from the former
all-Works Work-ticket pass followed by all-Works Binge-ticket pass. Neither
pass falls back to another kind. It confirms
the target grant and leaves the Item pending without capture, packaging, or
completion. Normal Batch preserves the selected candidate ID sequence; the
Planner does not regroup direct and quota candidates. Explicit grant-only
groups the planned pool by Work in first-appearance order and resolves each
Work once before opening any episode entry. Piccoma reads the full product
listing and product-home stock using non-consuming GETs. Work grants admit at
most one charged waitfree use plus the observed ¥0+ stock on matching rows;
Binge grants admit only matching rows up to the observed per-product stock,
and do not spend a charged waitfree resource. A zero eligible balance skips
the Work without an eligibility POST or viewer request. Unknown or ambiguous
state stops closed. Selected rows retain their planned order within the Work.
Confirmed entry still rechecks live eligibility, the native modal and debit;
if a selected row becomes unavailable, remaining rows in that Work are skipped
and execution continues with the next Work. An unknown result stops the run.
The initial full listing is loaded once and the product home fetched once for
all requested resource pools. Without earlier entry attempts, these selections
are shared within this Work only; all-zero stock skips both pools after that
one check. Snapshots never become Catalog quota estimates. The account-wide Binge balance remains checked
in the native confirmation modal; product-home stock alone does not prove it.
Resource kind and
availability are revalidated by the Piccoma adapter immediately before use.
Other policies keep their existing ordering and resource contracts.

The optional `grant_only_all_per_work()` policy hook selects this orchestration;
its default is false. `BatchExecutor.resolve_access_resource_pools()` validates
every pool's Catalog/selection scope before network access and calls the site's
optional combined resolver under one AccessGuard and bounded operation. Each
resource result must cover exactly its own candidates once, with disjoint
selected/skipped IDs. Explicit resource exhaustion disables that resource for
later Works; ordinary unavailability ends only the current Work/resource.
UNKNOWN stops the run. The attempt limit is shared across resources and Works;
read-only snapshots do not count. Snapshot/entry and Work transitions retain
configured pacing, cleanup and cancellation checks. No all-Work live pre-scan
is performed. Each selected entry retains its separate fresh guarded Page and
the existing pre/post-consumption proof.

Normal Batch also opts into `resolve_batch_quota_per_work()`: immediately
before the first quota candidate for a Work/resource, it resolves that Work's
remaining quota pool once using the same non-consuming listing/home snapshot.
It also loads the listing once and fetches only home stock during preselection,
removing the former second listing GET. Entry/debit checks still fetch both.
For `piccoma_ticket_auto`, the pool is bounded by one charged waitfree use
plus the supported secondary stock (¥0+ or per-product Binge) on the observed
rows. An empty pool skips all those quota candidates without individual entry
checks. The selected pool is cached only within the current Batch phase;
normal candidate order, including interleaved free/active-grant direct rows,
is preserved. A later unavailable entry skips only that Work/resource's
remaining selected quota candidates; direct rows continue. Explicit pass-stop
and unknown-result behavior remain unchanged. Snapshot skips create no
CrawlRuns, grants, completed Items or Artifacts and do not count as entry
attempts. Balances are refreshed at the next Work and never persisted as
quota capacity. Each selected entry still proves current availability and
actual consumption; the Binge account balance remains modal authority.

Before a consuming attempt, the Piccoma adapter binds the fresh full-list row,
product-home state, login indicator, exact `/web/user/access` request/response,
one native confirmation modal, one concrete kind-specific affirmative control,
and one same-target viewer navigation. Product home is read-only. After entry,
the adapter keeps the owned Page on the viewer and uses a bounded same-origin
GET to read product-home state into a detached document; it never navigates the
Page away from the viewer to perform the post-state check. The normal Page preparation and native reader
readiness/capture gates remain in force. The adapter accepts only known ticket
statuses and observed zero-price copy; gift, paid, point, coin, ad, time-saving,
purchase redirects, ambiguous state, or unapproved mutation/navigation are
blocked or fail closed. An uncertain post-click outcome is not retried. A
positive target grant is persisted before capture, even if later capture or
packaging fails; attempt-kind and certainty are written to a sanitized JSONL
observer, not to Catalog schema.

The Planner and Executor also consult the Piccoma policy's same-Source
unresolved quota-run guard for both resources. Any prior running, failed,
malformed or unrecognized quota CrawlRun holds another consuming attempt; only
conclusive terminal history or a fresh active grant permits progress. A known
pre-click no-action result is durably distinguishable. This conservative
write-ahead use of existing CrawlRun history avoids a new table and prevents a
new Batch invocation from forgetting a possible prior debit. Catalog and
manifest source URLs remain canonical. Free, purchased, and newly granted rows
use no ticket stock. A stale grant-only plan skips these rows without opening a
viewer or starting a ticket attempt, and persists any newly observed active grant.

Site Policies may opt into a separate Work-scoped unresolved-quota-history
hook when a possible debit on one episode must block other episodes in that
Work. The default hook blocks nothing. Planner uses its blocked Work IDs to
remove matching consuming candidates. The CLI calls the Executor's local gate
before creating a Page for normal and grant-only runs, and the Executor
rechecks history before entry. The hook evaluates existing CrawlRun records.

ComicFUZ holds running attempts and untrustworthy history, including invalid
identity, invalid timing, and malformed proofs. A well-formed terminal failure
with unknown consumption remains in CrawlRun history and is eligible for a
fresh Work-page preflight on a later invocation, including the same JST day.
The existing site read checks the selected episode and Work charge before the
single CTA action. A current rental, unavailable charge, or unconfirmed entry
state yields a pre-action skip for that Work. An unknown outcome after a
possible debit still ends the current attempt. Normal Batch and grant-only
share this policy, and a confirmed consumption still drives the site's daily
cooldown. Piccoma retains its separate same-Source history guard.

ComicFUZ Discovery can record `unknown` for a relative-rental row. For an
available source with an exact-format native ID, a recorded non-future ticket
timestamp and no finite grant, normal Batch may schedule the existing
non-consuming rental revalidation for `quota` or `unknown`. The adapter must
confirm the exact live rental and zero-cost viewer request and response before
capture. A source classified `unknown` is ineligible for ticket consumption,
including in an explicit resource pass or grant-only plan. Inventory counts the
eligible revalidation as a direct candidate. Discovery retains the observed
access mode and the relative countdown creates no finite grant.

`PolicyDecision.pending_quota` is an inventory/display signal; it does not by
itself authorize execution. Piccoma's policy separately admits available quota
sources in normal Batch through `piccoma_ticket_auto` and in grant-only through
`work_ticket` then `binge_ticket`, subject to each pass's site-owned checks and
allowed ticket kinds. Other policies may leave quota sources ineligible until a grant
or site-specific access-resource path applies. Active grants are direct,
unavailable sources remain unavailable, and completed, external and skipped
Item status retains precedence. Rediscovery refreshes previously unknown ¥0＋
sources; no Catalog backfill is required.

## Z6 Zeblack site-native Work Ticket orchestration (2026-09-30)

Zeblack keeps the broad Catalog classification: `POINT`,
`TICKET_UNAVAILABLE`, `TICKET_AVAILABLE`, and `RENTAL` remain
`sources.access_mode=quota`. Catalog schema version 6 is unchanged by this
site-specific behavior; no additional migration or site-specific table/column
is introduced here.

Discovery treats a protobuf `RENTAL` observation with
`remainingRentalTime > 0` as an explicit observed local grant. It stores
`observed_at + remainingRentalTime` in the existing
`sources.access_granted_until` field and marks the observation through the
existing `access_granted_until_observed=True` contract. A non-RENTAL status is
also an explicit live grant-state observation, so a stale existing grant is
cleared safely. Item status is never changed by Discovery, including for a
completed Item. Existing latest-first ordering, exact DOM/protobuf set
validation, bounded Discovery, and incremental stopping remain unchanged.

Zeblack policy evaluates an active, future `access_granted_until` as
`direct` with reason `active_rental` and `consumes_quota=False`. A confirmed
Work Ticket consumption persists a conservative local grant of
`consumed_at + 71 hours`; `resource_state_scope("work_ticket")` remains
unchanged and no Catalog schema change is required.

For the Work Ticket resource, Batch uses a small site-owned resolver. It
groups the pending quota/work-ticket candidates by Work/title, loads the
site-native chapter/list once on the ordinary path, and reuses the production ChapterV3
decoder. The resolver intersects live `TICKET_AVAILABLE` chapter IDs with
Catalog `sources.external_id`, preserves live list order, and selects the
first matching pending candidate. Completed Items are not resolver input. A
live ticket with no Catalog match ordinarily ends with
`work_ticket_target_not_in_catalog`; an empty live ticket set ordinarily ends
with `work_ticket_unavailable`. When the pending IDs are present but have no
live match, the bounded predecessor-reread exception below may first restore
eligibility. It never acquires another chapter's rights as an implicit fallback.
The selected candidate may still perform the existing
production preflight before the exact ticket entry flow.

The resolver's chapter-list navigation, protobuf response-body reads, and
same-load duplicate drain share one bounded observation deadline. A stalled
response body therefore ends as an explicit resolver timeout instead of an
unbounded wait, and cancellation propagates immediately. Resolver operation,
AccessGuard stop, and cleanup joins are bounded as well. The timeout and
AccessGuard-stop paths use the same bounded cancellation join, and cleanup
failure does not replace the original timeout or stop error. Batch prints
resolver start, completion, and failure status so the empty direct phase is
not confused with a stalled direct crawl.

The production pre-click entry path also uses bounded polling for asynchronously
hydrated chapter rows and mainName controls. It trims only surrounding
presentation whitespace from the decoder-observed mainName at the identity
boundary before the row-scoped exact match; this does not change resolver,
Discovery, or ticket-modal semantics.

Normal Zeblack Batch is one bounded cycle:

```text
Phase A: direct FREE / active RENTAL crawl and package
Phase B: for each Work/title, one live resolver snapshot then same-Page grant-only Work Ticket
Phase C: one Catalog replan and direct crawl of newly active RENTAL sources
```

Phase B does not capture, package, or complete Items. Phase C is not followed
by another grant loop. Normal `--limit` counts final crawl/package slots: a
completed Phase A slot leaves no ticket to consume; otherwise only the
remaining slots may be granted and crawled. Grant-only `--limit` counts
selected grant attempts; resolver snapshots are read-only and do not consume
the limit.

The generic deferred Batch path derives its resource from the planned
candidate `quota_resource`; it has no Zeblack or `work_ticket` resource branch.
An incomplete candidate resource or a mixed deferred resource set fails closed.
The resolver is site access for pacing purposes. When there was a previous
site access, the sequence is `inter_candidate_delay_ms -> Work resolver ->
same-Page selected grant -> close Page`; the next Work resolver and Phase C
start after the same delay. No inter-candidate delay is inserted between
a Work snapshot and its prepared entry. With no Phase A site access there is no
leading delay before the resolver. A resolver that reaches the site but
selects no candidate still establishes the pacing state for a subsequent
explicit resource pass; local-only skips do not add a delay. The shared
AccessGuard, metrics, exact entry flow, and non-Zeblack/Magapoke resource
orchestration remain unchanged.

## Z7 deferred access candidate representation (2026-10-01)

Planner semantics and `BatchPlan.candidates` remain unchanged: deferred sites
still retain the broad quota candidate pool so the site-owned live resolver can
intersect it with current availability. The CLI uses a generic
`consumes_quota` partition helper to present immediate candidates separately
from the deferred pool; it does not branch on a site name or resource name.

For a deferred site, `batch plan` and the normal `batch run` summary show the
total broad plan, immediate/direct count, and deferred pool count/resource.
Only immediate candidates are listed individually; deferred candidate
order/title/URL details are kept out of normal output. The resolver diagnostic
still reports its pool size, and only the resolver-selected candidate(s) enter
grant execution. Explicit deferred `--grant-only` uses the same pool summary
and reports live resolver selection instead of presenting the whole pool as
immediately executable. Non-deferred sites retain their existing output and
execution representation. No Catalog schema, migration, or version change is
required.

## Deferred grant work sequencing (updated 2026-10-17)

Explicit deferred `batch run --grant-only <resource>`, `--grant-only all`, and
the grant phase within normal deferred Batch process one planned Work at a time:
resolve that Work's live target, execute
its selected grant through the existing entry-only executor, report the result,
then move to the next Work. They do not resolve all Works in advance. Work order
is the order of first appearance in the Planner pool, not Watchlist file order.
The site-owned resolver retains authority over ChapterV3 eligibility, exact
Catalog identity and native chapter order. A missing Work identity, a selected
source outside the current Work, or multiple selected targets for one Work
fails closed before any grant click.

For these deferred grant phases, one Work uses a single Page and adapter from
snapshot through ticket entry and consumption confirmation. The existing
entry-only executor receives a context-scoped, single-use prepared access handle.
The adapter validates the same Page, observation document, canonical target and
current quota/resource configuration; only then may Runner skip its initial goto.
Zeblack reuses that exact decoded snapshot instead of performing another live
observer reload. A same-URL reload invalidates the document handle. Rejection,
expired context or repeated use fails closed without a new snapshot or click.
The resolver's AccessGuard stays active throughout entry, is borrowed by Runner,
and is closed once by its owning context; requests are not counted twice.

`inter_candidate_delay_ms` separates consecutive Works after page cleanup:
resolver -> selected grant -> close Page -> delay -> next Work's resolver.
Snapshot and entry are one logical operation, so no artificial delay or second
Page is inserted inside that operation. Zeblack's chapter/list loads once per
eligible Work on the ordinary path, followed by its existing chapter/modal/viewer
flow. Conditional predecessor rereading below deliberately refreshes the list;
only its final observation is handed to entry.
A resolver with no target still requires the delay before the next site's
operation. Catalog-only skips do not open a Page or introduce an extra delay.
Grant-only `--limit` counts selected grant attempts, including unavailable or
failed entry attempts; read-only checks do not count. Once the limit is reached,
later Works are not visited, and `all` shares the same limit across Policy passes.

For these deferred grant phases, print one `OK` / `NG` / local `SKIP` result per planned
Work/resource immediately and print the full result list on normal completion,
failure or interruption. Resolver-only unavailable/missing-target outcomes are
included; non-selected sibling chapters are not additional Work failures.
`OK` requires positive current-attempt consumption confirmation. A later
finalization failure remains `OK` with a failure annotation, while unconfirmed
click/entry failure is `NG` with consumption explicitly unconfirmed. Expected
unavailability ends only the current Work, including a site-owned unavailable
entry result; ambiguity, timeout and AccessGuard rejection stop the run. Later
Works are `未実行`, with `stopped` or `limit_reached`, never ordinary `NG`.

`batch run --watchlist PATH` defaults to `watchlist.yaml`. Display labels use
the latest Watchlist label matched by Source.discovery_key, site and Work key.
Missing or mismatched Watchlist entries use Work.title marked `[Catalog名]`.
This is display-only: it does not change execution scope, enable/disable state,
output metadata, source URLs or Catalog state. Results are incrementally flushed
as `grant_result` records in the existing metrics JSONL (work_id, label, resource,
source_id, status, reason and resource_consumed). These records do not increment
candidate counters. `source_id` is NULL until a live target is selected; no
chapter is displayed for resolver-only or unattempted outcomes. Only Works with
planned deferred candidates appear. Interruption during the wait before a Work's
resolver leaves that Work unattempted.

Zeblack confirmed Work Ticket use now also persists existing work-scoped resource
state. Before a site's consuming Page or snapshot is created, use that Work's
last confirmed consumption and `work_ticket_cooldown_hours` (site default 23) as
a local negative gate. Within the half-open interval [consumed_at, retry_at),
print `SKIP` with the Work label and next local check time. Equality permits live
checking; elapsed time never proves ticket availability. Normal Batch also
filters cooling Works before each Work resolver; FREE/active RENTAL direct
reads remain eligible. Unavailable or unconfirmed entry creates no consumption
record; confirmed consumption survives later failure. This applies to future
confirmed consumption records; old Source grant/rental deadlines are not used to
backfill work state, and manual account actions are not inferred.

Normal Batch runs direct -> per-Work prepared resolver/grant -> one post-grant
direct replan. It shares the explicit grant-only execution helper and Work-result
reporting. Normal Batch prints `Grant results:`; explicit grant-only retains
`Grant-only results:`. Prepare normal Work rows before Phase A, so a direct-phase
limit, failure or interruption leaves later grants explicitly unattempted.
Normal grant limits use the remaining Phase A crawl slots; post-grant capture
failure does not change a confirmed grant from OK to NG. These are grant results,
independent of final capture/package success. The remaining final crawl/package slots
limit selected grant attempts; read-only snapshots and local skips do not use
slots. Once that budget is reached, later Works are not visited. Only Sources
with positive current-run consumption confirmation enter the post-grant replan;
a historical quota timestamp or an unavailable entry is insufficient. Fatal
errors stop before later Works and before the post-grant phase. Expected
unavailability ends the current Work. Phase C captures/packages/completes only
newly granted direct candidates; no additional grant loop runs.
Non-deferred sites retain their existing resource pass behavior. Exact modal checks,
single ticket click, same-chapter viewer confirmation, grant persistence and
no-capture/no-package/no-completion semantics are unchanged. This change requires
no Catalog migration. The ordinary single-list-load guarantee applies to explicit
deferred grant-only and the normal Batch grant phase, with the predecessor-reread
exception below. Manual quota entry retains
its existing preflight.

### Zeblack conditional predecessor rereading (2026-10-29)

Both deferred grant paths may perform one non-consuming prerequisite reread per
Work when none of the pending candidate IDs is live `TICKET_AVAILABLE`. Older
completed chapters being ticket-available do not prevent this check. Candidates
must exist in the live list; the title detail page must show one visible native
ticket banner with a positive numeric stock and exact
`チケットでさっそく読もう！` message. Stock is permission to attempt this
bounded preparation, never proof that a particular chapter can use a ticket.

Refresh chapter/list after observing stock and stop preparing if a pending live
ticket match has already appeared. Otherwise validate stable, duplicate-free,
top-to-bottom DOM order against the complete protobuf ID set. From that order
find the first input quota candidate, excluding live FREE and active RENTAL
chapters, then take its immediate preceding row from the full list. Do not infer
adjacency from chapter numbers, IDs, Planner order, or a quota-only subset.

Open the predecessor only if it is live FREE or RENTAL whose observed remaining
time exceeds 185 seconds (the 180-second recovery bound plus a navigation
margin). Expired, missing, nearly expired or otherwise unconfirmed rights,
including `TICKET_AVAILABLE` predecessors requiring a new ticket, return an NG
reason indicating manual handling. Paid predecessors return a distinct paid NG.
Explicit Watchlist exclusions supplied by Batch also prohibit rereading. No
ticket, point, coin, purchase or advertisement-reward control acquires access
for this prerequisite. Expected unavailability ends the current Work and allows
the next Work to proceed; ambiguity, timeout and AccessGuard rejection retain
the existing fatal-stop behavior.

Use the same Page and AccessGuard to open that one predecessor, rewind with the
observed reverse control until page_0, and advance through contiguous unseen
content to the verified END/NEXT_CONTENT card. Never click next-story. Bound
content at 100 images and rewind/forward at 120 operations each; apply runtime
page-turn pacing to content turns, outside page-change waits. Use the observed
native close control and confirm return to the same title's chapter/list. A
cached native return need not emit a new API response. Explicitly reobserve the
list and intersect the final live ticket IDs with the original candidate pool;
the final Page/document/snapshot alone may enter the existing single-use prepared
handoff and exact ticket confirmation flow. Do not reread again if restoration
fails. Manual non-deferred quota entry is unchanged.

Rereading persists site reading history, but creates no content files, package,
Artifact, CrawlRun, Item completion, quota consumption timestamp or Work cooldown.
Only the subsequent existing confirmed ticket action may record consumption.
The ordinary path does not visit the title detail page or reread any chapter.
No Catalog schema or CLI/configuration flag is added.

## Z5-6 Zeblack production Work Ticket entry flow

`SourceTarget.locator`と`RunConfig.source_url`はcanonical viewer URLのまま保持する。
最初のブラウザ入口だけがAdapter hookでsite-localに変わり、`quota + work_ticket`では
`https://zebrack-comic.shueisha.co.jp/title/{title_id}/chapter/list`へ遷移する。
Runnerはこの入口を最初に1回開き、Zeblack Adapterはlive `title_chapter_list` protobufをauthorityとして
target chapterのstatusと`target.main_name`を取得する。現実装ではlive observer自身もchapter/listを
bounded reloadするため、quota runではlistが2回ロードされる既知の制約がある。viewer URLへ直接gotoして
ticketを探す旧flowはproduction flowではない。

`TICKET_AVAILABLE`のときは、対象`#chapter{chapter_id}`のrow count=1 / visible、row内の
`mainName` exact leaf control count=1 / visibleを確認して、そのcontrolだけを1回clickする。
URLが同じchapter-list URLに留まることを確認し、target mainName、exact `チケットを使って読む`、
exact `キャンセル`を含む同一のvisible common ancestorをbounded DOM inspectionで特定する。
ticket controlが1件でvisible / enabled / supported element、かつPOINT/ITEM/COIN/purchase controlが
scope内にない場合だけticket controlを1回clickする。chapter clickもticket clickもretryしない。
その後、target chapterと一致するviewer URLへの遷移と安定した`page_N` contentを確認してから、
`AccessConsumption(consumed=True, resource="work_ticket")`を記録する。曖昧なrow、mainName、modal、
control、unexpected navigation、paid controlはfail closedする。

`FREE` / `RENTAL`はticket modalを開かず、live確認後にcanonical target viewerへ遷移する。
`entry_only`では`work_ticket_not_needed`としてviewer遷移もしない。POINT / unavailable statusは
existing pass-local resource skip semanticsを維持し、viewer gotoやpaid fallbackを行わない。

この変更はgeneric initial-navigation hookとRunner integration、Zeblack Adapter / live state / testsの
範囲に限定し、Catalog schema、Discovery output、Batch planner/executorのsite branch、Site Policyの
quota ruleは変更しない。

## Zeblack Z5 Site Policy / runtime access status

Zeblack Discovery deliberately keeps a broad Catalog classification:
`POINT`, `TICKET_UNAVAILABLE`, `TICKET_AVAILABLE`, and `RENTAL` remain
`access_mode=quota` where the production decoder observes those statuses.
That Catalog classification is not proof that a Work Ticket is currently
usable. Before an explicit Zeblack `quota` / `work_ticket` run, the Adapter
performs a site-local live check against the current page-triggered
`title_chapter_list` protobuf and uses the target `ConsumptionStatus` as the
runtime authority. It does not call `DiscoveryService` or synchronize Catalog.

Only live target `TICKET_AVAILABLE` may reach the exact ticket-only entry
control. POINT, COIN, coin-only, and ambiguous/unknown states never trigger a
point/coin/purchase fallback. The live check also returns all current
`TICKET_AVAILABLE` chapter IDs: an unavailable target with another available
chapter is a non-terminal `AccessResourceUnavailableError`, while zero
available chapters stops only the explicit Work Ticket resource pass.

Zeblack's Site Policy exposes only `work_ticket`, uses work-scoped oldest-first
planning with `quota_limit=None`, and commits source and work-wide resource state
only after confirmed same-chapter viewer content. The local negative gate uses
the configured work cooldown (default 23 hours); it does not infer live resource
restoration. Grant-only uses the generic entry-only contract; it records
confirmed consumption, leaves the Item pending, and creates no package.

### Current title-402 direct viewer navigation verification (2026-09-30)

The latest `main` was reviewed at commit `8c84b5a`. Through the shared Crawler
Chrome/CDP session, a read-only `title_chapter_list` observation for title
`402` decoded 167 chapters with `FREE=3`, `RENTAL=0`,
`TICKET_AVAILABLE=1`, `TICKET_UNAVAILABLE=0`, `POINT=139`, `COIN=24`,
`TICKET_UNAVAILABLE_COIN_ONLY=0`, and `UNKNOWN=0`. The oldest/current ticket
candidate was chapter `341029`, `第4話 電話できないッ!!`.

The visible DOM row `#chapter341029` was clicked exactly once. The page stayed
on `/title/402/chapter/list`, no new page or access dialog appeared, no exact
ticket/point/item/coin/purchase control was clicked or visible, and a second
read-only protobuf observation still reported `341029=TICKET_AVAILABLE`.

One direct `page.goto()` to
`/title/402/chapter/341029/viewer` was then allowed by the unchanged
`TICKET_AVAILABLE` state. The viewer loaded three visible `page_N` images and
no exact access control was clicked. The following protobuf observation changed
to `341029=RENTAL`, `RENTAL=1`, `TICKET_AVAILABLE=0`, with
`remainingRentalTime=259195`. Network observation showed the viewer document
GET followed by `POST /api/v3/chapter_viewer` returning `200` protobuf; request
bodies and credentials were not saved.

This is live evidence that direct viewer navigation itself can consume a Work
Ticket. It supersedes the previous general assumption that opening the viewer
only reveals the ticket action. The chapter-list row click and direct viewer
navigation are not equivalent: only the latter consumed the ticket in this
check. The production implementation was intentionally not changed in this
research run; until a new adapter flow is implemented and verified, production
quota entry must not begin from a direct viewer URL.

### Current title-3890 confirmation modal verification (2026-09-30)

The latest `main` was reviewed at commit `f475a75`. The shared Crawler Chrome/CDP
read-only observation for title `3890` decoded 201 chapters:
`FREE=24`, `RENTAL=0`, `TICKET_AVAILABLE=1`, `TICKET_UNAVAILABLE=0`,
`POINT=150`, `COIN=26`, `TICKET_UNAVAILABLE_COIN_ONLY=0`, and `UNKNOWN=0`.
The candidate was chapter `58493`, `第25話 プロの実力`.

The row `#chapter58493` was inspected without using viewer navigation. The root
is a pointer-cursor `div` with no semantic descendant; one root click did not
open a modal. The visible chapter-title paragraph is the actual user-facing
click target observed in this run: `#chapter58493 p`. Clicking it once kept the
URL on `/title/3890/chapter/list` and opened a confirmation modal.

The modal has no `role=dialog`, `alertdialog`, native `dialog`, or
`aria-modal=true`. Its observed container was the CSS-module
`div[class*="_modalBase_"]`, with `_animation_`, `_container_`, and `_inner_`
ancestors. Its chapter identity was `第25話 プロの実力`, and its ticket area
showed `所持チケット` / `× 1枚`. There was exactly one visible exact-text
`チケットを使って読む` control and exactly one visible exact-text
`キャンセル` button. POINT, ITEM, COIN, and purchase controls were absent.
The exact ticket control was not clicked.

Clicking the exact `キャンセル` button once removed the modal and left the URL
on chapter-list. A fresh read-only protobuf still reported
`58493=TICKET_AVAILABLE` and `TICKET_AVAILABLE=[58493]`, with unchanged status
counts. No `POST /api/v3/chapter_viewer` occurred during the modal/cancel flow,
and Work Ticket consumption remained zero.

The observed safe flow is therefore `chapter/list -> #chapter58493 p -> modal`;
the exact ticket control is the later consuming step. CSS-module classes are
diagnostic evidence only and are not approved as production selectors. This
research run did not modify the production implementation.

### Current title-66 live verification (2026-09-30)

Title `66` was checked through the shared CDP browser. Read-only protobuf
observation decoded 229 chapters with `FREE=3`, `RENTAL=0`,
`TICKET_AVAILABLE=1`, `POINT=193`, and `COIN=32`. The oldest/current candidate
was chapter `6077`. A bounded singleton Discovery and read-only Batch plan
completed with one `quota` candidate using `work_ticket` and
`after_observed_consumption`; Catalog started as pending with no quota state,
CrawlRun, or Artifact.

The immediate preflight still observed `6077=TICKET_AVAILABLE`, but the
production `batch run --grant-only work_ticket --limit 1` safely skipped with
`work_ticket_not_needed` after its live preflight observed `RENTAL` and
preexisting same-chapter content. `ticket_click_attempted=false`,
`AccessConsumption.consumed=false`, no point/coin/purchase fallback was used,
and no quota timestamp was committed. This title-66 run does not verify Work
Ticket consumption; it is superseded as the current Z5 completion status by
the final title-3890 production verification below.

The subsequent normal RENTAL run completed independently with no additional
ticket click, 19 source-native JPEG pages, `next_content`, a ZIP Artifact, and
`Item=completed`. The post protobuf state was `RENTAL=1` and
`TICKET_AVAILABLE=0`. The temporary operator artifacts are under
`output/zeblack_z5_title66/` and are not repository fixtures.

The 2026-09-30 Z5-1 live check did not click the exact control
`チケットを使って読む`, and therefore did not consume a Work Ticket. Human
observation confirms that selecting/opening a `TICKET_AVAILABLE` chapter only
reveals that action; the action itself is the consuming step. A POINT chapter
instead exposes `ポイントを使って読む`; the Work Ticket flow must never
click it or fall back to it. The later `TICKET_AVAILABLE -> RENTAL` observation
is not attributed to this read-only check. This title-66 statement is historical
and did not test direct viewer navigation; the title-402 verification above
supersedes its generalization about viewer opening. A follow-up implementation
experiment must preserve the chapter-row/direct-viewer distinction.

### Final production Work Ticket verification: title 3890 / chapter 58493 (2026-09-30)

The latest `main` was verified at
`002eeb4e3250d513e4c2d4ebb3fdd5c04cd1c6d2`
(`Fix Zeblack Work Ticket modal lookup`). Using the shared Crawler Chrome/CDP
session, the read-only protobuf preflight on chapter/list reported
`58493=TICKET_AVAILABLE`, `TICKET_AVAILABLE=[58493]`, and
`FREE=24, RENTAL=0, POINT=150, COIN=26`. The target was
`第25話 プロの実力`; no viewer URL was opened before the production run.

The reused Catalog and singleton Batch Plan were read-only checked before
execution: `Item=pending`, `Source.access_mode=quota`, `available=true`,
`quota_started_at=NULL`, `access_granted_until=NULL`, `Artifact=0`, and no
Work-scoped resource state. There were two preserved failed CrawlRuns. The
Plan had one candidate at the canonical viewer locator with
`access_strategy=quota`, `quota_resource=work_ticket`, `quota_scope=work`,
`quota_limit=NULL`, and
`quota_commit_mode=after_observed_consumption`.

The production `grant-only work_ticket --limit 1` command ran once. Its first
navigation was chapter/list. The adapter performed one exact target chapter
selection, passed bounded ticket-anchored modal validation (maximum ancestor
depth 12; actual depth was not persisted), found one exact ticket control and
zero point/item/coin/purchase controls, then clicked
`チケットを使って読む` exactly once. It reached the strict target viewer
identity `title_id=3890`, `chapter_id=58493` and confirmed stable in-viewport
`page_N` content. No page capture, ZIP, or Artifact was produced. The result
was `resource_consumed=true`, `entry_confirmed`, and
`AccessConsumption(consumed=True, resource=work_ticket)`.

After the run, `Source.quota_started_at` was committed at
`2026-09-30T16:37:19.291767+09:00`; `access_granted_until=NULL` is expected
because the current Zeblack policy returns the default `NULL`. No
`QuotaResourceState` was created because
`resource_state_scope("work_ticket")=None`. The new CrawlRun was
`succeeded`, `page_count=0`, `stop_reason=entry_confirmed`; the Item remained
`pending` and Artifact count remained 0.

The post-run chapter/list-only protobuf reported
`58493=RENTAL`, `remainingRentalTime=259113`, and
`TICKET_AVAILABLE=[]`, with counts `FREE=24, RENTAL=1, POINT=150, COIN=26`.
The Adapter consumption, Catalog quota timestamp, and live protobuf transition
agree. Exactly one Work Ticket was consumed. The bounded modal lookup fix is
therefore **production-managed Work Ticket consumption verified**; the prior
page-wide DOM timeout did not recur. Production code was not changed by this
verification.

### Current title-53 live verification (2026-09-30)

The shared-CDP read-only observation for title `53` decoded 411 chapters:
`FREE=3`, `TICKET_AVAILABLE=1`, `POINT=377`, `COIN=30`, `RENTAL=0`. The
oldest/current candidate was chapter `4844`, `標的4 退学クライシス`. Title-top
`チケットでさっそく読もう！ × 1` was retained as diagnostic evidence only;
the page-triggered protobuf remained runtime authority.

Full Discovery and bounded singleton Discovery completed without Catalog
side effects beyond the explicitly requested temporary Catalog. The singleton
Batch plan contained exactly one eligible `quota` candidate with the generic
resource `work_ticket`. The grant-only path did not click the ticket control:
the target changed to `RENTAL` before a safe consuming action was available,
and no `AccessConsumption` or local quota timestamp was recorded. The later
protobuf state was `FREE=3`, `RENTAL=1`, `TICKET_AVAILABLE=0`, `POINT=377`,
`COIN=30`; the transition is not attributed to the read-only checks.

The subsequent normal RENTAL Batch completed through the Zebrack ad and
last-page interstitial spreads using bounded, site-local `ArrowLeft` actions.
The explicit in-viewport `次の話を読む` signal still gates terminal
`NEXT_CONTENT`; counters and offscreen DOM markers alone are not terminal
authority. The resulting Item is `completed` with a `next_content` CrawlRun,
19 source-native JPEG entries, and a ZIP Artifact. Work Ticket consumption for
this title remains unverified.

> Site-native bounded Discoveryの詳細な採用仕様は `docs/BOUNDED_DISCOVERY.md` とし、本書のDiscovery仕様の一部として扱う。

## Zeblack Z4-1 production Discovery status

Zeblack Discovery is implemented for the strict chapter-list target
`https://zebrack-comic.shueisha.co.jp/title/{title_id}/chapter/list`.
The adapter captures the page-triggered
`https://api2.zebrack-comic.com/api/v3/title_chapter_list` protobuf response,
decodes title-correlated `ChapterV3` records, and requires an exact,
duplicate-free match between the top-to-bottom DOM `id="chapter{chapter_id}"`
sequence and the protobuf chapter sequence. Multiple responses must agree in
both chapter content and order. The validated sequence supplies the oldest-first
positions used by Discovery and the read-only complete-listing preview.
`mainName` supplies label metadata, including when its numbering restarts.
The protobuf also provides `status`, `remainingRentalTime`, and `price`.
Discovery emits `chapter_id` external identities in canonical latest-first order and maps
`FREE` to `free`, ticket/rental/point states to `quota`, coin states to
`paid`, and unknown enum values to `unknown`.

Unbounded full and incremental Discovery use the existing service semantics.
Bounded Discovery is inclusive and matches `from_url` / `through_url` by
viewer `chapter_id` only, with same-title validation and no partial yield.
The adapter is registered in the Discovery registry and the current Z5 Site
Policy is also registered in the Batch Policy registry. Dynamic ticket
eligibility remains runtime Adapter work; no ticket cooldown or rental-time
unit is inferred.

Z4-1 live verification on 2026-09-30 observed 250 Zeblack records with
`complete=True` and `stopped_reason=exhausted`; the temporary Catalog had 250
unique sources and web/default targets. The observed access-mode counts were
`free=16`, `quota=191`, `paid=43`, and `unknown=0`. Incremental mode preserved
the generic five-known-streak stop (`observed=5`, `new=0`, `known=5`). The
bounded #27 through #17 run emitted the 11-record inclusive slice, while the
reversed run failed closed with zero observed records.

## Phase 4A status

The Manga ONE Discovery adapter and minimal `discover` CLI are implemented.
The adapter accepts any chapter URL, reads `#chapterList` newest-first, uses
`chapter_id` as stable source identity, and follows bounded 10-chapter `次へ`
pagination. `無料`/`FREE`, `先読`/`先読み`, and unbadged cards map to `free`,
`paid`, and `quota`. Uncertain traversal raises `DiscoveryIncompleteError`,
so missing-source reconciliation is not performed. BookWalker Discovery is
implemented as a series-scoped adapter; its current boundary is the explicit
series-list target described in 8.4.

## Magapoke Discovery M1 status

Magapoke Discovery is implemented for any supported episode URL used as a
Watchlist target. The adapter preserves the URL path identity (`title_id` and
`episode_id`), scopes the episode list to the matching visible
`div.p-episode__sec`, and emits rows in the observed newest-to-oldest order.
When expansion is needed it activates the visible `もっと見る` button with
Enter and checks progress against the previous episode identities. `--free`
and the reading-reward badge `--get-point` map to `free`, `--ticket-free` and
`--renting` map to `quota`, `--point` maps to `paid`, `--purchased` maps to `owned`, and an unrecognized state
is `unknown`. Episode titles remain raw `order_label` values and
`order_key=None`.

The `--get-point` numeric reward (for example `5p`) is not an access price.
It may coexist with `--free`; conflicting free/quota/paid/owned modes still make
Discovery incomplete. Missing and unrecognized badges remain `unknown`.
The exact `.c-episode-item__ico--purchased` badge was verified on the same-work
episode row with the `購入済み` image alt. Read-history classes `is-read` and
`is-last-read` alone do not establish ownership. An available `owned` Source is
a non-consuming `direct` candidate; it does not create ticket/grant timestamps.

Full Discovery and incremental Discovery with an explicit scope expand and
validate the complete listing before yielding rows. Explicit scope needs the
complete listing for boundary validation and global display positions.
Unscoped incremental Discovery first yields the contiguous newest block
before `もっと見る`. The separately rendered oldest block is withheld until
the complete list is visible. The adapter requests one expansion only when
the service asks for more records and verifies the previously emitted prefix
before yielding newly available rows. Unrecognized layouts require complete
expansion to establish that prefix. The current generic known-source threshold
is five consecutive distinct known identities; a new identity resets the streak. The
older two-source examples later in this historical design note are superseded
by this current implementation value. Magapoke M3b carries a row-observed
active-rental lower-bound timestamp into the existing `access_granted_until`
field. `order_key` remains NULL. There is no schema change, ticket/point
control, or quota-consumption behavior.

## Jump+ Discovery production status

Jump+ production Discovery is implemented for the two observed episode-list
DOM variants (`role=tabpanel` and direct pagination). It validates the scoped
series identity, traverses all numeric ranges latest-first, expands bounded
`もっと見る` controls, deduplicates episode ids, and maps free/paid/manual
rental access without consuming points or starting rentals. Manual rental is
represented as `paid` with an observed `access_granted_until` when available.
The generic `access_granted_until_observed` flag allows a complete Jump+
refresh to clear an expired grant while preserving grants from adapters that do
not explicitly observe grant state. Jump+ Site Policy and Batch registration
are implemented in the current phase; automatic rental, point/ticket
consumption, quota, and grant-only handling remain NOT YET IMPLEMENTED.

## Phase 5A status

The read-only Batch Planner, Site Policy registry, Manga ONE Policy, and
BookWalker Policy are implemented. Magapoke M3b allows `free` and a `quota`
source with an observed, future `access_granted_until` using `direct` and
`consumes_quota=False`. Verified purchased `owned` Sources also use non-consuming
`direct`. `paid` and `unknown` are skipped; current ticket quota behavior is
defined in `docs/MAGAPOKE_BATCH_ACCESS.md`. `batch plan` reads pending Catalog items
and creates candidates; it never runs the Crawler or changes Catalog state.
BookWalker admits the first quota start from a free site-wide 05:00 JST window.
A normal Batch can then admit successive books using its measured remaining reader time.
Magapoke does not implement quota capacity or ticket consumption. Its displayed
whole-hour rental countdown is converted at observation time to a conservative
lower bound, not an exact rental expiry.

## Phase 5B status

`batch run` is implemented for Manga ONE and BookWalker. It consumes the
Phase 5A plan in stable order, creates a site-neutral `RunConfig`, runs the
existing crawler, packages successful output, and then marks the item
completed. It is sequential; eligible normal acquisition timeouts receive the
single retry specified above. A second eligible timeout leaves the Item pending
and allows later candidates after verified Page cleanup and failure recording.
The plan command remains read-only, while `batch run` may update local quota fields before
a quota crawl and item completion fields after successful packaging.

## 1. Status

この文書は、Discovery / Catalog / Batch Runnerの採用仕様を定める。

2026-09-20にCatalog Schema v3の目標仕様を採用し、現在のCatalog実装もv3である。
v2 DBはbackup後に破棄し、新規v3 DBをfull discoveryで再構築する。v2→v3 migrationは実装しない。

2026-09-19時点では、Watchlist + Catalog基盤、site-neutral Discovery framework、BookWalker series-scoped Discovery、Phase 5AのBatch Planner / Site Policy基盤 / Manga ONE Policy / BookWalker Policy、Phase 5BのManga ONE・BookWalker Batch Executor、BookWalker strict direct・quota entryが実装済みである。既存の `crawl --site --url` と `CrawlerRunner` のauto挙動は変更しない。BookWalker quotaの実サイトlive clickは未確認であり、synthetic/local CatalogでのBatch検証までを完了範囲とする。

実装済みの範囲:

- `watchlist.yaml` のload/validationとatomic write
- `watch list/add/remove/enable/disable` CLI
- SQLite Catalogの `works` / `items` / `sources` / `source_targets` / `crawl_runs` / `artifacts` schema version 3
- `(site, external_id)` によるsource upsertとexternal state update
- Discovery upsert相当でのlocal completed state保護
- `RunConfig`への `access_strategy` / output metadata入力
- Adapterへのstrategy validation hook
- packagingのfield単位 `explicit > adapter > fallback` merge
- site-neutral Discovery model / Adapter contract / registry
- full / incremental Discovery Serviceとscope reconciliation
- cross-site duplicate warningの最小heuristic
- read-only Batch PlannerとSite Policy registry
- Manga ONEのlocal quota window / active grant判定
- Manga ONE Batch Executor、quota local state persistence、sequential run、packaging後のcompleted更新
- BookWalker Site Policy（05:00 JST / site-wide capacity 1）、grant-less quota state persistence、strict direct/quota Batch run

実装時は `docs/SPEC.md`、`docs/ARCHITECTURE.md`、`docs/DECISIONS.md` と本書をauthorityとして扱う。

## 2. 目的

現在のScreenshot Crawlerは、指定された1つの `site + URL` を安全にcrawlする責務に限定している。

追加するsubsystemの目的は次のとおり。

- 利用者が明示した作品だけをDiscovery対象にする
- 作品ごとの公開URL、無料状態、quota状態等を収集する
- Discovery結果をSQLite Catalogへ保存する
- Catalogから、現在取得可能なものだけをBatch Runnerが選ぶ
- Batch Runnerが実行条件を解決し、既存Screenshot Crawlerへ具体的なcrawl requestを渡す
- 同一作品が別siteに存在しても自動統合しない
- 期間限定無料やquotaを可能な限りsiteから再取得し、手動status管理を主経路にしない

万能なsite横断作品DB、全siteの無制限探索、完全自動の書誌照合は目的にしない。

## 3. 全体構成

```text
watchlist.yaml
  human-managed discovery targets
        ↓
Discovery Service
        ↓
Discovery Adapter
  site-specific listing logic
        ↓
Catalog Service
        ↓
catalog.sqlite
  works / items / sources / source_targets / crawl_runs / artifacts
        ↓
Batch Runner + Site Policy
        ↓
Crawl Request
  site + URL + access strategy + optional metadata
        ↓
existing Screenshot Crawler
        ↓
ZIP / library
        ↓
Catalog update
```

重要な境界:

- Watchlistは「何を監視するか」の設定
- Catalogは「Discoveryした結果とlocal取得状態」の記録
- Discovery AdapterはDBを知らない
- CrawlerRunnerはDBを知らない
- Discovery ServiceとBatch RunnerだけがCatalogを利用する
- Site AdapterとDiscovery Adapterは別責務とする
- Site Policyはquota ruleを解決するが、Crawlerへquota rule自体は渡さない
- Crawlerへ渡すのは、今回の実行で必要な具体的な `access_strategy` と既知metadataだけとする

## 4. Watchlist

### 4.1 役割

Discovery対象は無制限に探索せず、`watchlist.yaml` に明示登録された起点だけに限定する。

Watchlistはhuman-managed configurationであり、Catalogの代替にはしない。

### 4.2 最小schema

Schema v3では、Watchlist targetをDiscovery scopeとWork identityへ明示的に結び付ける。

```yaml
targets:
  - key: juou-mangaone
    work_key: juou-to-yakusou
    site: mangaone
    url: https://manga-one.com/manga/2379/chapter/214131
    enabled: true
    label: 獣王と薬草

  - key: example-bookwalker
    work_key: example-work
    site: bookwalker
    url: https://bookwalker.jp/series/5678/list/
    enabled: false
    label: 作品B
```

fields:

- `key`: Watchlist内で一意なstable key。Discovery scope識別に使い、sourceの`discovery_key`へ保存する
- `work_key`: Workのstable identity。DB内部idとは別で、同じWorkの複数site target間で共有する
- `site`: Discovery Adapter名
- `url`: 作品ページ、シリーズページ等のDiscovery起点URL
- `enabled`: incrementalの巡回対象に含めるか。defaultは `true`。fullはOFFでも対象にする。
- `label`: 人間向けの必須表示名。新規Work作成時の初期titleにも使うが、identity authorityにはしない

`key` と `work_key` はURLやlabel変更後も維持する。1つのWorkにMangaOneとBookWalker等の
複数targetを登録してよい。カラー版・合本版等を別Workとして管理する場合は別`work_key`を使う。

### 4.3 操作

#### 作品のアーカイブ（2026-11-06）

Watchlistのトップレベルに任意の `archived_work_keys` を保存できる。

```yaml
archived_work_keys:
  - finished-work
targets: []
```

省略時は空のlist。同じ `work_key` の全site/keyと保持済みCatalog行へ共通に適用する。
各要素は前後の空白を含まない非空stringで、重複は禁止。登録targetがなくなっても
アーカイブ設定は保持でき、後から同じWorkへ登録を追加してもアーカイブ扱いを引き継ぐ。
`archive_order` / `archive_segments` は取得物の並び設定であり、アーカイブ除外とは独立する。

`WatchlistService.read_document()` はtargets・アーカイブWork一覧・revisionを同じreadから
返す。`set_work_archived(work_key, archived, expected_revision=...)` は既存のper-path lock、
CAS、atomic replaceでこの項目だけを保存する。既存のtarget編集でもこの項目を保持する。
周囲のコメント・未知field・改行を保持し、安全に書き換えられないflow形式のroot、
アーカイブfield内のコメントやanchor等では書き込まず停止する。直接YAML編集も可能。

通常のDiscovery、Batch、Grant-only、再開、採番、検査、再取得準備から除外する。
CLIの混合集合は対象外Workを表示し、通常Workを処理する。管理対象の実行直前に
Catalog job lock下で最新のWatchlistを検証する。アーカイブ操作と解除も同じlockを使用する。
実行開始は先に短いadmission lockで直列化する。サイト全体のquota計算では消費済みの履歴を保持する。
Item status、Watchlist `enabled`、Source担当flag、quota、番号、Catalog取得履歴、ZIPは保持する。
GUIはすべての表示モードで、アーカイブWorkを実行選択から除外する。
GUIの保存・表示・復帰手順は `GUI_README.md` を参照する。
終了確定済みのWorkだけが `archived_work_receipts` に終了記録の操作IDを持つ。
手動でYAMLからアーカイブを解除する場合は同Workの関連操作IDも削除する。

最低限、次を提供する。

```text
watch list
watch add
watch remove
watch enable
watch disable
```

YAMLの直接編集も許可する。

Watchlistからtargetをremove/disableしても、既存Catalog dataは自動削除しない。

## 5. Catalog

### 5.1 方針

Schema v3のCatalogはSQLiteの次の**6テーブル**を基本とする。

```text
works
  └─ items
       └─ sources
            └─ source_targets

items
  ├─ crawl_runs
  └─ artifacts
```

役割:

- `works`: ユーザーが1作品として管理する刊行・配信系列
- `items`: 巻・話・章・特典等の取得単位
- `sources`: site上のcontent identityとaccess/quota state
- `source_targets`: Web / Android等の具体的な取得経路
- `crawl_runs`: 実際に取得を試みた履歴
- `artifacts`: 生成・保有したZIP等の成果物metadata

画像・ZIP等のbinary本体はSQLiteへ格納しない。DBはidentity、状態、履歴、成果物metadataの正本とし、
大容量payloadはfilesystem/NAS等の外部storageへ置く。

### 5.2 works

`work` は「抽象的な原作作品」ではなく、ユーザーが一まとまりとして管理したい刊行・配信系列を表す。

概念fields:

```text
id
work_key           # stable, UNIQUE
title              # 表示・packaging用
author             # NULL可
genre              # NULL可
created_at
updated_at
```

`work_key` はDB内部idとは別のstable identityで、Watchlistから参照する。同じWorkで話ごとに取得siteが
異なってもよい。同じItemへ複数Sourceを明示的に紐付けることもできる。

通常版、フルカラー版、合本版等はv3では無理に正規化せず、必要なら別Workとして扱う。将来厳密な関係が
必要になった時点で `work_relations` を追加できる。既存6テーブルをそのために作り直さない。

### 5.3 items

`item` は実際に取得したい単位を表す。巻、話、章、特典等を同じtableで扱う。

概念fields:

```text
id
work_id
item_title         # 個別タイトルがある場合。NULL可
kind               # volume / episode / chapter / book / bonus / other等
order_key
order_label
status             # pending / completed / skipped / external
completed_at       # non-NULL is allowed only for completed
note               # generic operator-maintained note; does not affect Batch
created_at
updated_at
```

`local_path` はItemに置かない。物理成果物の場所は `artifacts.locator` が担当する。

`status=completed` は「過去に正常取得済みで、通常Batchでは再取得不要」という運用状態を意味する。
Artifactが移動・missing・deletedになってもItemを自動でpendingへ戻さない。再取得は明示的な操作とする。

`order_key` はsite間の完全照合authorityではない。同一Work内の並び、duplicate候補、quota allocation等に
利用できる範囲で使う。

### 5.4 sources

`source` は1つのItemへアクセスできるsite上のcontent identityと、その現在状態を表す。

概念fields:

```text
id
item_id
site
external_id
discovery_key
display_position   # nullable 1-based listing position; P2 assigns it after safe Discovery completion
access_mode        # owned / free / quota / paid / unknown
free_until
available
access_checked_at
last_seen_at
quota_started_at
access_granted_until
created_at
updated_at
```

基本unique key:

```text
UNIQUE(site, external_id)
```

stable external IDが取れないsiteでは、Discovery Adapterがsite固有のstable source keyを生成する。
URLやAndroid locatorそのものをSource identityにはしない。

同じWorkで第1話はsite A、第2話はsite BのようにSource siteがItemごとに異なってよい。
同一Itemが複数siteから取得可能で、人間または安全な処理で同一Itemと判断した場合は複数Sourceを紐付けてよい。
Discoveryがcross-site Itemを自動mergeすることは禁止する。

### 5.5 source_targets

`source_target` はSourceへのopaqueな取得経路を表す。

概念fields:

```text
id
source_id
backend            # opaque string: web / android / future backend
target_key         # source + backend内のstable route key
locator            # backend固有opaque locator
priority           # 小さい値を優先
enabled
created_at
updated_at
```

target identity:

```text
UNIQUE(source_id, backend, target_key)
```

通常のWeb Discoveryは:

```text
backend = web
target_key = default
locator = observed URL
```

をupsertする。

同一SourceがWebとAndroidの両方で取得可能なら、同じSource配下に `web/default` と
`android/default` を持てる。WebとAndroidでsite側identityを安全に共通化できない場合は、
同じItem配下へ別Sourceとして保持してよい。

`backend` と `target_key` はCatalog側でenum固定・site固有解釈しない。将来 `api` 等が増えても
Schema変更なしで追加できる。現行ExecutorはWebだけを実行可能とし、Android実行は将来のDispatcher /
Android Runnerへ分離する。

### 5.6 crawl_runs

`crawl_run` はCatalog管理下で実際に1回の取得を試みた履歴である。成功・失敗とも原則として保持する。

概念fields:

```text
id
item_id
source_id
target_id
site_snapshot
external_id_snapshot
backend_snapshot
target_key_snapshot
locator_snapshot
access_strategy
status              # running / succeeded / failed
started_at
finished_at
page_count
stop_reason
error_type
error_message
created_at
updated_at
```

run開始時にItem/Source/Target identityと実行時locator等をsnapshotとして保存する。後からTarget locatorが
変わっても過去runの入力を失わない。

terminalになったrunを削除して「現在状態だけ」に畳み込まない。再実行は新しいCrawlRunを作る。
巨大なHTML、screenshot、console log等はDBへ埋め込まず、`error_type` / 短い
`error_message` と必要に応じた外部diagnosticsで扱う。

### 5.7 artifacts

`artifact` は生成または手動登録された物理成果物のmetadataを表す。

概念fields:

```text
id
item_id
crawl_run_id        # NULL可。手動import等を許容
kind                # archive等
format              # zip等
sha256
byte_size
storage_backend     # filesystem等。将来拡張可能
locator             # 現在または最後に分かっている場所
state               # present / missing / deleted / unknown
last_verified_at
created_at
updated_at
```

Artifact identityをpathだけに依存させない。少なくともSHA-256とbyte sizeを保持できるようにし、ZIPを
別disk/NASへ移動した場合はArtifact locatorだけを更新する。削除した場合もrowは消さず、
`state=deleted` 等で履歴を保持する。

Artifactの移動・削除は、過去CrawlRunの `succeeded` やItemの `completed` を書き換えない。

将来同じArtifactの複数物理copyを同時管理する必要が出た場合は `artifact_locations` を追加する。
v3では1 Artifactにつき最大1 current locatorで十分とする。

### 5.8 external state / local state / history

Discoveryが更新してよいexternal state:

- sourceの `access_mode`
- `free_until`
- `available`
- `access_checked_at`
- `last_seen_at`
- adapterが明示的に観測した非NULLの `access_granted_until`
- Work / Itemの観測metadata
- Web `source_target` の `locator` と `enabled=true`

Discoveryが変更してはいけないlocal/history state:

- Itemの `status=completed` / `completed_at`
- Sourceの `quota_started_at`
- 過去 `crawl_runs`
- 過去/現在 `artifacts`

原則:

```text
Discovery = external state synchronization
Batch/Crawl = local execution/history state update
Artifact management = physical payload state update
```

`DiscoveredSource.access_granted_until` is optional. A non-NULL value may
refresh the existing Source grant; NULL means that Discovery made no grant
observation and therefore preserves the stored value. Discovery never writes
`quota_started_at`. Magapoke uses this exception only for a row-scoped active
rental countdown; it does not infer a grant from other quota states.

## 6. 別siteの同一作品

### 6.1 自動統合しない

異なるsiteのitem/sourceを、自動で同一itemへmergeしない。

ISBN、title fuzzy matching等を使ったsite横断automatic identity resolutionは初期実装では行わない。

### 6.2 Discovery時の重複候補警告

新しいwatch targetをDiscoveryするとき、Catalog内の別site itemと明らかに近い候補があれば警告する。

候補判定には、取得できる範囲で次を利用する。

- normalized title
- `kind`
- `order_key` / `order_label`

この判定はheuristicであり、**warning only**とする。

```text
Possible duplicate on another site:
  current:  site-b / 作品A / 第01巻
  existing: site-a / 作品A / 第01巻
```

警告によって自動merge、自動削除、自動completed化は行わない。

既存local libraryをCatalogへ自動importする機能は初期実装の対象外である。Catalogに存在しない既存fileは、このwarningの対象にならない。

## 7. Discovery Adapter

### 7.1 責務

Discovery Adapterは、Watchlist targetのsite固有listing pageを読み、Discovery結果を返す。

担当するもの:

- 作品/シリーズページの解析
- item候補の列挙
- source URL / external ID取得
- title / author / genre / kind / order取得（取得可能な範囲）
- `access_mode` 判定
- `free_until` 判定可能なら取得
- `available` 判定
- full/incremental traversalに必要なsite固有navigation

担当しないもの:

- SQLite read/write
- cross-site merge
- Batch優先順位
- Screenshot Crawler実行
- local artifact state更新

### 7.1.1 Existing source snapshot context and async proof

`DiscoveryService` may pass a Discovery adapter an immutable tuple of
existing `DiscoverySourceSnapshot` values for the exact target through the
optional `configure_source_snapshots(target, snapshots)` hook. The default
implementation is a no-op. The service reads existing sources for the target
site and passes only snapshots whose `discovery_key` equals `target.key`; the
tuple includes stored `access_granted_until`. Its same-site previous-source map
across discovery keys remains unchanged for reconciliation. Adapters
must validate any retained snapshot against the current exact source identity
and fresh site evidence. If an adapter awaits an additional proof after
validating a listing, it must take and validate a final full listing
snapshot before yielding records. Any identity, access, ordering, or content
drift makes the discovery incomplete and emits no records.

### 7.2 Mode capability preflight

Discovery adapters expose `supports_incremental_discovery`, which defaults to
`True` for compatibility. An adapter that implements only complete-list
reconciliation opts out with `False`. The service rejects an unsupported
incremental request with `DiscoveryIncompleteError` before acquiring the
Catalog job lock or mutating Catalog state. The CLI performs the same
capability check before resolving or connecting to CDP. GUI registration uses
the existing Full Discovery flow; incremental requests are rejected before
queueing, and a worker rejects an entire mixed selection before opening any
site session. A rejected mode is never silently changed to Full. Existing
bounded-scope capability checks keep their prior result semantics.

### 7.3 Access mode

共通の最小分類:

```text
owned
free
quota
paid
unknown
```

意味:

- `owned`: 購入済み等でquotaなしに取得可能
- `free`: quotaなしで現在取得可能
- `quota`: site/workごとの回数枠等を消費して取得可能
- `paid`: 追加購入等が必要。Batch対象外
- `unknown`: 安全に判定できない。Batch対象外

期間限定無料は別modeを増やさず:

```text
access_mode = free
free_until = <known expiry>
```

とする。

site上で終了日時を取得できない場合、`free_until = NULL` を許容する。手動status上書きを標準運用にはしない。

Comic DAYSでは、公式無料Atomに残る話でも、現在のreadable-product APIが
`can_read=false`かつ`is_free=false`、購入・レンタル・チケット利用可否の各flagがfalse、
`is_support_ticket=false`、全rental metadataがNULL、有限の正の`buy_price`という
観測済みの有料状態なら`paid`へ更新する。無料Atom掲載だけで無料とはみなさない。
無料Atom掲載話でも、`is_free=false`かつ`is_support_ticket=true`なら既存の
readable-productチケット判定を適用する。閲覧不可・未レンタル・チケット利用可能、
価格0・整数72時間・期限NULLの対応済み状態は`quota`、確認済み有効レンタルは
`quota`と観測した期限に更新する。無料feedへの掲載はこの現在の状態を上書きしない。
その他の無料／閲覧可否の不一致で分類を確定できない場合は`unknown`として継続する。
必須flagの欠落・型不正、ownership/unavailable状態、無料flagが揃った行の不正metadata、
一覧identity・件数・順序の不整合は引き続きincompleteとする。
逆に無料Atomへの追加前でも、現在のAPIが`can_read=true`・`is_free=true`、
未購入・未レンタル・チケット利用不要・利用不可ではない状態と、既存の無料metadata
検証（購入価格・期限NULL、通常無料または価格0・整数72時間のticket対応metadata）を
満たす場合は`free`へ更新する。Atomへの掲載を無料化反映の必須条件にはしない。
公開無料化と既存のチケットレンタルが併存する場合は、無料Atomに掲載され、
`can_read=true`・`is_free=true`・`has_rented_via_ticket=true`・
`rentable_via_ticket=false`・`is_support_ticket=true`、購入・ポイントレンタル・
利用不可の各flagがfalse、`rental_price=0`、`rental_term`と`buy_price`がNULL、
`rental_end_at`がタイムゾーン付きの有効な未来時刻という観測済みの組み合わせでのみ
`free`としてCatalogの旧レンタル期限をクリアする。無料Atomに掲載されていない場合は
この併存状態から無料を確定できないため`unknown`とする。
有効なticket rentalだけを根拠に無期限の`free`へ変更しない。
Full Discoveryは通常のexternal state更新を行い、取得済みItemのstatus・履歴・Artifactは維持する。

カドコミの検証済み形式の公開WEB話一覧では、アクセス制限表示がなく配信期限もない行を、作品IDによらず `free + free_until=NULL` とする。将来の配信期限がある行は `free + free_until`、期限切れ（現在時刻と同時を含む）は `unknown` とする。有料・購入・ログイン・チケット等の制限表示、期限の不正形式、一覧構造や話の識別が不明な場合は従来どおりfail-closedとする。これはカドコミDiscoveryの分類規則であり、一般の `unknown` SourceをBatchで無料扱いする規則ではない。既存の過去話へ反映する際は `full` Discoveryを使う。

## 8. Discovery mode

Discoveryは `full` と `incremental` の2modeを持つ。

実行頻度は本subsystemでは固定しない。外部schedulerまたは利用者が決める。

### 8.1 Full sync

`full` はWatchlist targetについて、現在列挙可能な全item/sourceを走査する。

用途:

- 初回Discovery
- 定期refresh
- 過去itemのfree/paid/quota状態変更検出
- URL変更の反映
- 期間限定無料の検出
- 公開終了sourceの検出

既存sourceを見つけた場合はINSERTせずUPSERTし、external stateを現在値へ更新する。

Full sync結果は最低限:

```text
results
complete: true / false
```

を持つ。

`complete=true` の場合だけ、同じ `discovery_key` に属する既存sourceのうち今回一度も観測されなかったものを:

```text
available = false
```

へ変更してよい。

`complete=false` の場合、未観測sourceをunavailableにしてはいけない。

sourceは物理削除しない。

### 8.2 Incremental sync

`incremental` は最新側から走査し、新しいitem/sourceと、走査範囲内で確認できた既存sourceのexternal stateだけを同期する。

既定の停止条件:

```text
異なる既知sourceが5件連続したら正常終了
```

既知sourceとは、stable source identityがCatalogに既に存在するものを指す。
ただし、site側のaccess状態遷移により「既知source 5件」が安全な境界にならない
場合は、Discovery frameworkに小さいsite-specific incremental stop hookを許容する。
defaultはこのknown-streak ruleを維持し、BookWalkerは8.4のstable-access boundaryを使う。

同一stable source identityの重複観測は連続known countを進めない。途中に未知sourceが現れた場合、連続known countと直前のknown identityは0へ戻す。

例:

```text
latest
  unknown -> add, known streak 0
  unknown -> add, known streak 0
  known   -> refresh, streak 1
  known   -> refresh, streak 2
  known   -> refresh, streak 3
  known   -> refresh, streak 4
  known   -> refresh, streak 5 -> stop
```

incremental syncでは、観測していない過去sourceを `available=false` にしない。

Championcrossのscopeなしincrementalは、Workの安定した完全なrange mapを確認した後、
数値rangeを最新側から必要な分だけ読む。各rangeの既存のidentity・row数・access・
安定性検証を完了し、run開始時の同一keyのsnapshotで既知5件が連続したら、
それより古いrangeを開かずに終了する。新規sourceでstreakをresetする。
ブラウザ読み取りとServiceの停止条件は共通の5件定数を使い、検証済みの最新prefixだけを
newest-firstでServiceへ渡す。全件既知なら通常5件、新着N件なら通常N+5件を同期する。
rangeページ自体は最大30行単位で取得・検証するため、通信が5行だけになる保証ではない。
初回や既知境界が見つからない場合は全rangeを読む。Full・complete-list previewと、
明示scope/除外を持つincrementalの境界検証は引き続き完全一覧を使う。
scope付きでもCatalog反映は共通known-streakを適用する。incrementalは旧話の手動grantや
無料化を全件再確認する手段ではなく、全体の権利・公開状態のrefreshにはFullを使う。

### 8.3 FullとIncrementalの関係

通常運用の想定:

```text
first discovery -> full
routine refresh -> incremental
periodic reconciliation -> full
```

頻度は仕様で固定しない。例えばweekly incremental等、運用側で設定できる。

### 8.4 BookWalker series-scoped Discovery

BookWalker Discoveryはsite全体や「まる読み10分」全対象を探索しない。
利用者がWatchlistへ明示登録したseries listだけを対象とする。

初期対応するtarget URL:

```text
https://bookwalker.jp/series/<series-id>/list/
```

series listは、そのtargetに属する商品の**grouping authority**とする。
同じlistに列挙された商品は、商品title文字列の推定結果にかかわらず同じ
Discovery group / packaging seriesとして扱う。購入特典、DJCD、番外編等が
listへ混在する場合も同じgroupには属するが、通常巻と推測してはいけない。

BookWalkerでのmetadata authority:

- `discovery_key`: Watchlist targetのstable `key`
- `external_id`: 商品URL `/de<uuid>/` のUUID
- `url`: 商品詳細ページURL
- `canonical_title`（Adapter observed field。CatalogではWork.titleへ反映）:
  non-emptyなWatchlist `label` があればそれを優先し、なければseries listのseries名を使う
- `kind`: 初期実装では `book`
- `order_key`: 通常巻・話として安全に数値化できる場合だけ設定
- `order_label`: 通常巻は正規化した巻表示。数値化できない特典・番外編等は、
  商品を識別できる短い表示を保持し、同名archive衝突を避ける
- author / genreはlistまたは商品ページから安全に取得できる場合だけ設定する

Discoveryはseries listから各商品を列挙し、必要な商品詳細ページを開いて
access controlを観測する。ただし**reader自体は開かない**。まる読み10分の
timerをDiscoveryで開始してはいけない。

BookWalker Discoveryはshared Crawler Chrome上のログイン済みsessionを前提とする。
GUIの完全一覧preview／巻頭素材の公開巻参照では、正規商品リンクと同じカードにある
`?sample=1`（試し読み）と`?sample=2`（無料で読む）を商品リンクから除外し、開かない。
商品リンクの正規形必須、未知のquery／fragmentの拒否、巻候補が複数なら手動選択する契約は保持する。
この一覧読取はreaderへのアクセス許可や素材取得を意味しない。
ログアウト状態、login prompt、account状態不明等によりowned / quota判定を
安全に行えない場合は、最初のrecordをyieldする前に
`DiscoveryIncompleteError` とし、推測で `paid` や `unknown` を保存しない。
途中のDOM/navigation不明もincompleteとし、fullではmissing reconciliationをしない。

商品詳細ページのaccess分類は、強いsignalだけを使い次を採用する。

```text
owned
  購入済みのfull reader「読む」を強く確認できる

free
  商品自身のmain action scopeで`read_free`と「無料で読む」を確認し、
  data-uuid・現在の商品UUID・HTTPS bookwalker.jpの同一商品URLが一致する。
  hrefは正規`/de<UUID>/?sample=2`だけを許可し、別host・追加query・fragmentを認めない。
  タイトルや無料badge、通常の試し読みだけではfreeにしない。

quota
  「まる読み10分」を強く確認できる
  data-action-label=read_maruyomi、またはvisible textの
  「まる読み」+「10分」等を使う

paid
  通常商品の「試し読み」だけを確認できる、または商品自身の操作欄で
  visibleな「予約する」・data-action-label=reserve・同一商品のdata-uuidを
  確認できる予約商品。または商品自身の操作欄で
  visibleな「コードを入力」・data-action-label=enter_codeを確認し、
  HTTPSのmember.bookwalker.jp/app/03/products/<同一UUID>/purchase/confirmへ
  向くリンクであることを確認できる購入特典

unknown
  reader入口なし、権限の強いsignalがない特殊商品、unsupported subscription、
  または安全に分類できない状態
```

複数signalが同時にある場合の優先順位は:

```text
owned > free > quota > paid > unknown
```

購入特典も、商品自身に購入済みfull reader「読む」があれば`owned`を優先する。
特典タイトルや一覧badgeだけでは`paid`としない。コード入力の判定は商品自身の
main action scope内に限定し、関連商品のボタン・非表示ボタン・別UUID・別hostを除外する。
コード入力はDiscovery専用のアクセス判定であり、reader入口の分類には追加せず、
コード入力や購入のリンクを自動操作しない。特典の巻番号を通常巻として解釈しない
既存のorder metadata契約は保持する。コード入力も通常trialと同じ有界settle期間で
遅れて表示されるowned/quotaを確認してから確定する。
既存の特典unknownを一括修正するにはseries listのFull Discoveryを使う。
Sourceのaccess_modeを通常のDiscovery upsertで更新し、Itemの取得状態は保持する。
Incrementalの既知owned/quota境界での停止は変更しない。

予約判定もDiscovery専用であり、予約ボタンをreader入口として分類・操作しない。
「シリーズ予約」、関連商品・非表示・別UUID・UUIDのない予約ボタンは根拠にしない。
予約商品は通常巻のorder metadataを保持する。配信予定日や経過時間からaccess_modeを
自動変更せず、次回Discoveryで通常trialならpaid、強いまる読みsignalならquota、
購入済みfull readerならownedへ更新する。予約signalにも既存paidの有界settleを適用する。

`subscription_reading` というaction名だけでは `quota` と判定しない。
読み放題MAX等と「まる読み10分」を混同しないため、quotaには
maruyomi固有のvisible/action signalを必須とする。

BookWalker公式仕様では「まる読み10分」は1日合計10分で、AM5:00 JSTに
リセットされ、当日の10分終了後は対象作品でも通常の「試し読み」が表示される。
そのためBookWalkerのstable full-access stateは保守的に扱う。

```text
existing owned + observed free/quota/paid/unknown -> ownedを維持
existing quota + observed paid/unknown      -> quotaを維持
existing paid/unknown + observed quota      -> quotaへupgrade
any non-owned + observed owned              -> ownedへupgrade
```

公開無料版は独立した商品UUIDのSource/Itemとして保持し、同じ巻番号の通常版や
別キャンペーン版へ自動mergeしない。無料版の全ページ公開を通常版の全ページ公開と
同一視しない。終了日時の書式は未確認のためDiscoveryの`free_until`はNULLとし、
entry時に現在の入口を確認する。既知freeはstable boundaryとせず再観測して
paid/unknownへ更新できる。既知quota/ownedより古い無料版も再確認する場合はFullを使う。
既存のURL範囲・個別除外を使って意図する無料商品だけを選択する。

trial観測だけで `quota -> paid` へdowngradeしてはいけない。
`available` はこのaccess-mode preservationとは別に、series list / productの
存在確認で更新する。

BookWalker incrementalはseries listのnewest側から走査するが、
genericなknown-source 2件では停止しない。採用停止条件は:

1. new sourceは商品ページを確認し、recordを同期して継続する
2. existing `paid` / `unknown` は商品ページを再確認し、継続する
3. **run開始前から** existing `quota` / `owned` だったsourceを1件確認したら、
   stable-access boundaryへ到達したものとして正常終了する
4. 今回のrunで `paid -> quota` へupgradeしたsource自身は停止境界にしない
5. stable boundaryがなければlist末尾まで走査する

incrementalでは未観測sourceをunavailableにしない。fullはseries list全体と
全商品詳細を走査し、clean exhaustion時だけ通常どおりmissing sourceを
`available=false` にできる。

同じBookWalker `external_id` が別のnon-null `discovery_key` にすでに所属する
場合、後から黙ってscopeを移動してはいけない。BookWalker Discoveryでは
scope conflictとしてincompleteにし、既存sourceの `discovery_key` や既存Work.titleを
上書きしない。

series list由来の observed title（CatalogのWork.title）はBatchからCrawlerへexplicit metadataとして
渡す。これにより、商品ページ側のtitle推定が揺れても、同一series targetの
通常巻は同じseries directoryへpackageされる。

公式挙動の参照:
`https://help.bookwalker.jp/faq/3102`

## 9. Catalog upsert

Discovery ServiceはAdapterから返された結果をCatalogへupsertする。

概念フロー:

```text
Watchlist target
  ↓
Discovery Adapter
  ↓
DiscoveredItem / DiscoveredSource
  ↓
Discovery Service
  ↓
Catalog upsert
```

Adapter自身からSQLiteへ書き込まない。

upsert時:

1. `(site, external_id)` 等のsite-stable identityでsourceを検索
2. 既存ならexternal stateを更新
3. 新規ならitem/sourceを作成
4. 別siteの類似itemがあればwarningを出すがmergeしない
5. full + completeの場合のみmissing sourceをunavailable化
6. 観測したWeb URLを同じsourceの`backend=web` targetへupsertする

## 10. Site Policy

### 10.1 方針

「sourceが今どのaccess状態か」と「そのsiteでは何回利用できるか」を分離する。

```text
Source state
  free / quota / owned / ...

Site Policy
  quota limit
  quota scope
  quota consumption timing
  access grant duration
  site-specific eligibility
```

複雑なrule DSLやYAML rule engineは作らない。site-specific ruleが必要ならPythonの小さいPolicy実装に置く。

### 10.2 Quota

基本方針は、quotaを**crawl開始時に消費したものとして記録**する。

多くのsiteで、quota消費後に一定時間そのcontentを再閲覧できるケースを考慮する。

Catalogには最低限:

```text
quota_started_at
access_granted_until
```

を保持できるようにする。

例:

```text
crawl start at 2026-09-17 10:00
quota consumed
access_granted_until = 2026-09-18 10:00
```

その期間内のretry/re-crawlがsite上で追加quotaを消費しない場合、Policyは新しいquotaとして数えない。

ただし、quota scopeやgrant durationはsiteごとに異なり得る。

Policyは必要に応じて:

- site全体で1日N回
- 作品単位で1日N回
- source単位
- calendar-day reset
- rolling window
- grant duration（例: 24時間）

をsite固有codeで判断する。

初期実装で汎用quota rule engineは作らない。

Phase 5AのManga ONE Policyは、通常話1話を無料ライフ1個として扱う
local estimateを持つ。capacityは4、reset windowは09:00-21:00と
21:00-翌09:00のJST half-open interval、`quota_started_at` を同じ
window内で数える。`access_granted_until > now` のsourceはdirectであり、
quota slotを消費しない。grant durationは24時間として定義するが、
Phase 5Aではgrantを生成・永続化しない。Phase 5Bではquota crawl開始直前に
Policyのgrant期限を使って`quota_started_at`と`access_granted_until`を保存する。

このlocal estimateはCatalogが記録したquota消費だけを対象とする。利用者の
手動消費や別clientの実際のfree life残量は観測できない。

### 10.3 Access strategy

Catalogの `access_mode` はsourceの状態であり、Crawlerの今回の動作指定とは分ける。

Batch RunnerはSite Policyと `access_granted_until` 等を評価し、Crawlerへ次のsite-neutralな `access_strategy` を渡す。

```text
auto
  手動crawl等で利用。Site Adapterが従来どおりsite状態を観測して適切な入口を選ぶ。

direct
  新規quotaを消費しない前提でreaderへ入る。
  free / owned / quota消費後のgrant期間中など。

quota
  今回はquotaを利用してaccessを開始する意図を明示する。
```

例:

```text
source.access_mode = quota
access_granted_until > now
    -> access_strategy = direct

source.access_mode = quota
no active grant + quota eligible
    -> access_strategy = quota
```

Site Policyの `daily_limit` やreset ruleそのものをCrawlerへ渡さない。

`access_strategy` に応じたbutton選択、viewer entry等のsite固有操作はSite Adapterの責務とする。Manga ONE Adapterは`auto`/`direct`/`quota`を実行できる。BookWalkerは10.5のstrict entryを実装済みで、Batch Executorから`direct`/`quota`をAdapterへ渡す。Coreにsite名やquota button selectorの分岐を追加しない。

### 10.4 BookWalker Site Policy

**BookWalker quota resume拡張（2026-11-19、検証範囲はrunbook参照）:**
[quota resume runbook](../runbooks/bookwalker-resume/README.md) に従い、通常quota実行で
途中取得を自動継続し、eligibleな途中巻をquota割当より前に優先する。
再開参照の削除は新しい取得への切替であり、local quota履歴や過去出力を消さない。
終端確認済みのローカル完了再試行はreader・新規quotaを必要としない。
05:00 JST区切り、同windowの自動refund禁止、strict quota entryを維持する。
通常Batchは590秒を、各冊のまる読み押下直前から専用reader closeまでの合計で使う。
再開参照はCatalogごとのnamespaceに置き、read-only planで検証・優先し、execute時は
参照IDとmanifest revisionを再検証する。通常のCLI／GUI Batchから自動適用し、追加CLIは不要。
詳細・進捗・実quota未検証の限界はrunbookで管理する。

BookWalker公式の「まる読み10分」は1日合計10分である。
通常Batchは最初のquota開始に空きlocal枠を要求し、正常完了後は残りのローカル閲覧予算で続行できる。

window:

```text
05:00 JST <= now < 翌日05:00 JST
initial capacity = 1 quota start
scope = BookWalker site-wide
```

05:00より前は前日05:00から当日05:00までをcurrent windowとする。
別Batchの予約が1件でもあれば新しいquota candidateを選ばない。実行中の通常Batchは、
現windowの `quota_started_at` がそのBatchで正常完了した巻に限られ、残り秒数が確認できる場合、
Watchlistの選択・除外、途中巻の優先順とBatch件数上限に従い、次のquota candidateを1件ずつ再計画する。
終端確認済みのローカル完了再試行はquotaを割り当てない。

各冊は前の専用タブのcloseから先に進む。close後のZIP/Catalog処理と冊間待機は予算を使わない。
費やした秒数はそのBatchだけに保持する。別ブラウザ・端末の消費やサーバー側残時間は観測できないため、
毎回厳密にまる読み入口を確認し、利用できない場合はそこで停止する。
期限に達した巻は通常の `quota_time_budget` として確定済み画像を保存し、次の巻に進まない。

BookWalker quota candidateは、実readerを開く前に `quota_started_at` を
永続化する。以後のcrawl / packagingが失敗しても同じwindow内では自動refundせず、
自動再試行しない。次の05:00以降に再試行する。

手動で再実行する場合は作品管理GUIのCatalog欄の「BookWalker quota回復」を押し、
対象Catalogを確認して適用する。CLIでは `scripts/restore_bookwalker_quota.py --apply` を使う。
どちらもcurrent windowのlocal予約1件を解除し、次の1 quota attemptを許可する。
readerに入れなかった場合と、取得成功後に残時間で次の冊を取得する場合は
同じ操作とし、failed CrawlRunだけに限定しない。解除するSourceの
`quota_started_at` / `access_granted_until`はNULLに戻すが、CrawlRun、Item status、
Artifact、access modeは保持する。既に枠が空いていればno-opであり、枠を累積しない。
CLIの既定はdry-run。適用時はDB backupを作らず、Catalog job lockと既存の
timestamp compare-and-setで更新する。current windowに複数の予約がある場合は
自動選択せず停止する。過去windowの解除とSource/CrawlRun指定は提供しない。
サーバー側の残時間は変更・推定せず、strict quota entryは引き続き必須とする。

BookWalkerのまる読み10分には、Manga ONEのようなsource単位の24時間再閲覧grantを
仮定しない。BookWalkerでは `access_granted_until` をdirect判定の根拠にせず、
初期仕様ではNULLのまま扱う。実装時はBatch Executorを、quota policyが
grantを返さないsiteでも `quota_started_at` だけを安全に記録できるようにする。

`owned` sourceはquota capacityを消費せず `direct` として扱える。
`paid` / `unknown` はBatch対象外である。

運用上、BookWalker Discoveryはその日のまる読み利用前に行うのが望ましい。
Catalogにquota履歴がなくてもmanual利用は観測できないため、最終安全境界は
10.5のstrict quota entryとする。

### 10.5 BookWalker strict access strategy

BookWalker Site Adapterは既存manual crawl互換の `auto` と、
Batch用のstrict `direct` / `quota` を明確に分離する。

```text
auto
  現行のreader候補score/fallbackを維持する。
  手動crawlの互換経路。

quota
  「まる読み10分」の強い固有signalを持つcontrolだけを選ぶ。
  trial、購入済み「読む」、読み放題等へfallbackしない。

direct
  購入済みfull reader「読む」または上記のUUID-bound無料版入口を選ぶ。
  trial、まる読み10分、読み放題等へfallbackしない。
```

quota判定では `data-action-label=read_maruyomi`、またはvisible textで
「まる読み」かつ「10分」を確認する等、maruyomi固有signalを必須とする。
`subscription_reading` 単独はquota signalにしない。

requested strategyに合うcontrolが0件、複数で曖昧、または状態が不明な場合は
**click前に失敗**する。strict strategyからtrialへfallbackしてはいけない。
これによりtrial readerが正常ENDしてpartial contentをcompleted扱いする事故を防ぐ。

無料版は`access_mode=free`から非消費`direct`を選び、local quotaの残数や590秒予算に
依存しない。明示された`free_until`が現在時刻以下ならPolicyは`free_expired`で除外する。
購入済みと無料版を含め一致候補が複数なら曖昧として停止する。無料入口は安定観測後、
click直前にも同じ属性を要求する。遷移先はHTTPS viewer.bookwalker.jp、単一の同一CID、
実確認した単一cty=1、sampleなしまたは単一sample=2を要求する。
既知の試し読みcty=2、sample=1、別CID、CID/ctyの欠落・重複を拒否する。
無料終了で入口がtrial/quota/subscriptionだけになった場合はclick前に停止し、
completedにしない。通常のmax_pages・END・capture・packagingの契約は共通経路を使う。

## 11. Batch Runner

### 11.1 責務

Batch RunnerはCatalogから現在取得可能なsourceを選び、Site Policyを評価して具体的なCrawl Request相当のBatch Planを作る。Phase 5Aでは既存Screenshot Crawlerへ渡さず、read-only結果として返す。Phase 5BのBatch Executorはcandidateを順番に実行し、crawl + packaging成功後にCatalogを更新する。

CrawlerRunnerへCatalog依存を追加しない。

概念フロー:

```text
pending item
  ↓
eligible sources
  ↓
enabled executable source target（現行はwebのみ。priority ASC, id ASC）
  ↓
Site Policy
  ↓
choose one source
  ↓
resolve access_strategy
  ↓
reserve quota slot in memory only
  ↓
build Batch Candidate
  ↓
Phase 5B: existing crawl / persistence
```

`BatchPlan.quota_available` is the local capacity before this plan's
reservations. `BatchPlan.quota_remaining` is the residual after the plan's
in-memory reservations; neither value is written to Catalog.

### 11.1.1 Site Policy batch ordering

`SitePolicy.batch_ordering()` is an explicit opt-in for a site's candidate
order. The default `catalog` mode keeps the existing planner order, and the
existing `published_at` mode keeps its current behavior. The optional
`display_position` mode preserves each candidate pool's Work and
`discovery_key` first-appearance blocks, then sorts only within each
`(Work, discovery_key)` block by positive integer `Source.display_position`
ascending. Ties are stable. A `NULL` discovery key forms one group at its
first-appearance position among all keys, and missing or invalid positions
remain stable at that group's tail. The direct and quota pools are ordered separately and refilled into their
existing pool slots, so ordering does not change quota admission, consumption,
or access strategy. `selected_keys` filtering remains in effect before planning.
This mode does not use Source IDs, publication dates, or `archive_order` as a
fallback; `archive_order` remains an archive naming input.

When more than one pending item needs a new quota consumption, the Planner
groups quota-consuming candidates by `source.discovery_key`. Groups are
processed in the first Catalog-registration order of each Discovery group,
using the minimum `source.id` in that group. Within a group, the Catalog
`order_key` is used as a generic natural-order key: numeric values are sorted
by number, and a recognized `-前編` / `-後編` suffix sorts as part 0 / part 1.
Unparseable or missing order keys use a stable `order_label` fallback and
`item.id` only as a final tie-breaker; they do not fail the whole plan.
Candidates whose source has `discovery_key = NULL` are placed after explicit
Discovery groups and use the same stable item-order fallback. This ordering
applies only to new quota-consuming candidates. `free`, `owned`, and quota
sources with `access_granted_until > now` remain `direct` and do not enter
the quota allocation pool. Items beyond the allocated slots are reported as
`quota_exhausted`.

An optional site-policy `preserve_candidate_sequence(allow_quota_access)` hook
can retain the policy-selected candidate ID sequence for a narrowly scoped
opt-in flow that must interleave direct and consuming candidates in ordinary
Batch order. Its default is false, and policy approval is required; when true,
the Planner leaves candidate sequence intact while still applying eligibility,
quota admission and limits. It does not reorder candidates for unrelated sites.

### 11.2 Source priority

同一itemに複数sourceが明示的に存在する場合、基本優先順位は:

```text
1. free_untilが近いfree
2. 通常free
3. owned
4. quota
5. paid / unknown は対象外
```

同順位では安定した順序を使う。必要になった場合のみsite priorityを追加する。

sourceが`available=true`でPolicy上eligibleでも、`backend=web`かつ`enabled=true`のtargetが
存在しない場合は、そのsourceを`no enabled web target`としてskipする。Android targetだけの
sourceも現時点ではskipする。

異なるsite間のitemを自動で同一itemへmergeしないため、このpriorityは自動cross-site identity resolutionを意味しない。

### 11.3 Crawl execution history / success

Schema v3のBatch Executorはcandidate実行開始時に `crawl_runs.status=running` を作成し、
Item/Source/Target identityと実行時のsite/backend/locator等をsnapshotとして保存する。

概念フロー:

```text
validate candidate
  ↓
CrawlRun(running)
  ↓
必要ならquota local stateを記録
  ↓
Crawler
  ↓
normal stop
  ↓
package archive
  ↓
archive SHA-256 / byte size
  ↓
Artifact(state=present)
  ↓
CrawlRun(succeeded)
  ↓
Item(status=completed, completed_at=now)
```

crawl / viewer / packaging / Artifact persistence等が失敗した場合はCrawlRunを `failed` とし、
`finished_at`、`error_type`、短い `error_message` を記録する。Itemはcompletedにしない。

quota stateを保存した後に失敗してもquota stateは消去しない。site上ですでに消費されている可能性が
あるためである。ただしAdapterが`AccessEntryNotAttemptedError`で権利を利用する入口操作を
一度も試行していないことを明示した場合は、`before_run`で仮定したgrant期限だけを開始前の値へ戻す。
`quota_started_at`は保持し、local枠は自動refundしない。保存したtimestamp/期限から変化した
後続のgrant証拠は保持する。click開始後や消費不明の失敗はこの例外を使ってはならない。
Manga ONEは無料ライフ入口の探索timeoutにこの例外を使い、login入口が見える場合は理由も表示する。
directからquotaへの暗黙fallbackは行わない。
生成済みarchiveがある状態でCatalog persistenceに失敗してもarchiveを自動削除しない。

Artifactの後日の移動・missing・削除はCrawlRun succeededやItem completedを取り消さない。

### 11.4 Crawl Request

BatchからCrawlerへ渡す実行入力は、概念上次を持つ。

```text
site
source target locator -> existing RunConfig.source_url
access_strategy      # auto / direct / quota
output metadata      # optional
  title
  author
  order
  genre
```

`item_id` / `source_id` はCatalog orchestration上のidentityであり、CrawlerRunnerが理解する必要はない。Batch RunnerがrequestとCatalog rowの対応を保持する。

BatchCandidateはCatalog identityとして`item_id`、`source_id`、`target_id`を持ち、取得経路として
`backend`と`locator`を持つ。現時点でExecutorが受け付けるbackendは`web`だけであり、
`locator`を既存Crawlerの`RunConfig.source_url`へ変換する。

BatchCandidateは必要な場合だけ、Crawlerのmetadataとは別のpackaging-onlyな
`artifact_prefix`と`artifact_disambiguator`を持てる。`artifact_prefix`は
`Source.display_position`を最小3桁で表すarchive filename全体の先頭prefixであり、
`artifact_disambiguator`はarchive filenameとcompletion status filenameのsuffixに使う。
どちらもZIP内部の画像パス、`title` / `order`等のmetadataやCatalogの`order_label`は変更しない。
Batch Plannerの`metadata["order"]`は生の`Item.order_label`を維持し、positionはshared
`archive_position_prefix()`で`artifact_prefix`へ分離する。labelなしはprefixのみ、
position=NULLはprefixなしで従来のlabelを使い、`order_key`・ID・title等から推測しない。
Core packagingのprefixはarchive/status stemだけに適用し、library directoryはgenre/titleのままにする。Plannerは
site-scoped snapshotの全status Item/Sourceを対象に、`archive_stem()`後のsanitized base
stemを同一Work内で比較する。distinct Item IDが2件以上のcollision groupに属するSourceだけへ
`{site}-{Source.external_id}`を設定し、同一Itemの複数Sourceはcollision扱いしない。これは
Manga ONE/Magapokeを含むsite-neutralなルールである。通常itemではsuffixを付けない。

既存archiveのP4 renumberは、Catalogをread-only snapshotとして先に全scope
preflightする `scripts/renumber_archives.py` で行う。`--work-key`、`--site`、両方のAND、
または`--all`の明示scopeが必須で、defaultはdry-run、変更は`--apply`だけである。
Sourceごとに、archive/zip Artifactを生成した最新successful CrawlRunからcurrent Artifactを
最大1件選ぶ。成功runにarchiveがなければ古い成功runを調べるが、選択後のlocator欠損では
historical Artifactへfallbackせず`MISSING`とする。複数archive ZIPは`AMBIGUOUS`、非filesystem
は`UNSUPPORTED`、`display_position=NULL`は`NO_POSITION`としてskipする。

old pathのauthorityは常に`Artifact.locator`であり、new pathはその同じdirectory内でP3 shared
naming helperが得るstemの`.zip`である。P3と同じsame-site collision snapshotを全site sources
から作るため、P4のfiltered subsetだけではdisambiguator判定を変えない。internal/external
target collision、除外participantに依存する連鎖、status target collisionはpreflightで除外し、
overwriteはしない。実行対象はZIPを短い`.archive-renumber-{artifact_id}.tmp`へ、matching statusを
`.status-renumber-{artifact_id}.tmp`へ移してからfinalへ移す二段階renameを使う。rollback時も
`.archive-rollback-{artifact_id}.tmp`と`.status-rollback-{artifact_id}.tmp`を分離し、元の長い
basenameはtemp名へ含めない。matching `crawl-status/<genre>/<title>/<old-stem>.json` はJSONの`archive_path`がold locatorと同一fileを
指す場合だけrenameし、`archive_path`以外のfieldは保持する。status JSONの欠損は警告として表示し、
管理対象WorkでもZIPの所有、ハッシュ・サイズ、改名先、statusの候補パスを確認できればZIPだけを改名する。
管理対象Workでは、現にあるstatusの参照不一致・曖昧さや、改名先を占有する対象外statusにより適用を停止する。
未管理の旧Workではstatusの参照不一致を従来どおり警告として扱う。
Catalogはlocator/updated_atだけを更新する一括compare-and-set transactionを
使い、Catalog更新失敗時はZIP/statusをrollbackし、rollback不能時は`RECOVERY_REQUIRED`を出す。以前の
scope-local positionでrename済みのarchiveは、fixed full Discoveryでcorrected `Source.display_position`を
得た後、通常の`renumber_archives.py --dry-run` -> `--apply`で再renameでき、専用migrationは不要である。

手動crawlでは:

```text
access_strategy = auto
output metadata = 未指定可
```

をdefaultとし、現在のURL-only運用を維持する。

## 12. Existing Screenshot Crawlerとの境界

既存CLI:

```text
crawl --site <site> --url <url>
```

および `CrawlerRunner` の1 URL -> 1 run責務は維持する。

新subsystemはその上位orchestration layerとする。

```text
Batch Runner knows Catalog
CrawlerRunner does not know Catalog
```

Crawler側は既存`RunConfig`を拡張してCrawl Request相当の `access_strategy` と任意metadataを受け取る。別の巨大なrequest objectはまだ作らない。

### 12.1 Access strategyの扱い

Crawlerの共通層は `access_strategy` をsite policyとして解釈しない。

- `auto / direct / quota` というsite-neutralな実行意図をrun contextとして保持する
- Site Adapterが必要なsite固有entry logicへ利用する
- Coreにsite-specific quota ruleやselectorを入れない

### 12.2 Output metadata override

Crawlerはtitle/author/order/genreを任意入力として受け取れるようにする。

packaging metadataは**field単位**で次の優先順位とする。

```text
1. Crawl Requestの明示metadata（non-empty）
2. Site Adapterが `get_output_metadata()` 等で取得した値
3. packaging側の既存fallback
```

例:

```text
request.title = 作品A
request.order = 第12巻
request.author = NULL

adapter.title = サイト上の別表記
adapter.order = 第12巻
adapter.author = 作者A

resolved:
  title  = 作品A
  order  = 第12巻
  author = 作者A
```

Crawlerは明示metadataが欠けていても失敗せず、従来どおりsiteから取得を試みる。

source URLやmanifestの実URLはこのmetadata overrideで置換しない。

## 13. CLI案

GUIの複数サイト実行では、最大件数を各サイトへ独立に適用する。同じ指定値を各サイトの
`--limit`として渡し、先行サイトのcandidate開始数・成功数を後続サイトの枠から引かない。
通常Batchは取得スロット、Grant-onlyは試行数というサイト内の意味を維持し、
同サイトの複数resource passでは従来どおり一つの上限を共有する。0（GUI）は無制限。
通常Batchでは、続行条件を満たす一話に閉じた取得失敗を記録して後続サイトへ進む。Batchを停止するエラーと中断では後続サイトを開始しない。

名称は実装時に既存CLIとの整合を確認するが、最低限のcapabilityは次とする。

```text
watch list
watch add --key ... --site ... --url ... [--label ...]
watch remove --key ...
watch enable --key ...
watch disable --key ...

discover --key KEY --mode full|incremental
discover --site SITE --mode full|incremental [--yes]
discover --all --mode full|incremental [--yes]

catalog list [...filters...]

batch plan --site ... [--catalog ...]
batch run [...filters/limit...]  # Phase 5B
```

既存 `crawl` には、実装時に必要最小限のoptional inputを追加できる。

```text
crawl --site ... --url ...
      [--access-strategy auto|direct|quota]
      [--title ...]
      [--author ...]
      [--order ...]
      [--genre ...]
```

defaultは `access_strategy=auto`、metadata未指定とし、既存CLI互換を維持する。

Watchlistの `enabled` はincremental専用の巡回設定とする。既存値とYAML名は維持する。
fullは作品/key単位の明示実行を基本とし、OFFでも実行できる。
登録済みscope・個別除外・Archived Workの除外は両modeで維持する。

`discover` のtarget selectorは `--key KEY`、`--site SITE`、`--all` の
mutually exclusive required groupである。`--site SITE` は
`WatchlistService.list_targets()` のfile orderを維持し、`target.site == SITE` の
targetを選ぶ。site名のalias変換は行わない。`--all` は全登録targetを同じ順番で選ぶ。
incrementalだけは `enabled is True` に絞り、OFF targetをServiceへ渡さない。
`--key`、CLI/worker共通実行境界、Discovery Serviceも同じmode別判定を行う。

`--site/--all --mode full` は対象site・作品数・key数・OFF件数を表示し、
CDP接続・Catalog初期化前にYes/No確認する（既定No）。EOFはキャンセルとする。
非対話環境は明示 `--yes` が必要で、承認がなければ実行を拒否する。
`--key --mode full` は追加確認なしで実行する。

`--site` と `--all` は単なるCLI orchestrationであり、各targetについて既存の
`DiscoveryService.discover(page, target, mode)`を呼び出す。targetごとに
CDP endpointを既存の優先順位で解決し、BrowserSessionをconnect、Pageを
作成してDiscovery後にPageをcloseし、BrowserSessionをdisconnectする。
`--cdp-endpoint`は全targetで優先される。Crawler Chromeの自動起動は行わない。
Crawler Chromeは事前起動が必要であり、BatchはDiscoveryとは別コマンドである。

Discoveryのtarget間待機は`crawler.yaml`のsite別
`discovery_inter_target_delay_ms`で設定する（未設定3000ms、0で無効）。
CLIは`--crawler-config PATH`（既定`crawler.yaml`）、GUIは既存`runtime_path`を使い、
実行開始時に1回読み込む。CLI/GUI共通の`_discover_target()`はlocal検証後、
次のCDP接続前に直前targetのsite設定分だけ待つ。前targetのPage close/disconnect後に
適用し、最初・単一target・末尾には待機を追加しない。site切り替えでも状態を引き継ぐ。
incrementalのOFF/local capability rejectは待機せず状態も更新しない。接続attempt以降の失敗・
incomplete後にCLIが続行する場合も待機する。GUIは待機中も200ms以内の間隔で停止要求を確認する。
full/incremental/boundedと同一Work内の別keyも同じ規則で、実行を跨ぐ状態は保存しない。
Batchの`inter_candidate_delay_ms`とsite内の一覧ページ間待機は独立して維持する。
人工CLI/workerで検証し、追加delayの実サイト時間計測は未実施である。

`--site` と `--all` はtargetの失敗を収集して後続targetを続行し、最後にmode、
（`--site` ではsiteも）、target数、
成功数、失敗数と失敗理由を表示する。例外failureに加えて、DiscoveryResultの
`stopped_reason=incomplete`もtarget failureとして扱う。後続targetは続行し、
1件以上失敗した場合はCLI全体がnon-zero exitとなる。全成功またはmode別選択target
0件は正常終了する。`--site` の0件時は site名を含むメッセージを表示する。
DiscoveryResultのoptional `error` は捕捉した `DiscoveryIncompleteError` の
具体的な理由を保持する（成功時は `None`）。単一keyと複数targetのCLIはこの理由を
表示し、理由がない複数targetのfailureでは `Discovery incomplete` にfallbackする。
このfieldはrun-localであり、Catalog schemaやmissing-source判定を変更しない。
`--site --keep-open` と `--all --keep-open`
はtarget単位で接続を閉じるlifecycleと両立しないためCLI validationで拒否する。

## 14. Failure / Safety

- Watchlist外の作品を無制限探索しない
- Discovery Adapterの不明状態を推測でfree扱いしない
- `unknown` / `paid` は自動crawlしない
- full syncがincompleteならmissing sourceをunavailable化しない
- incrementalで未観測sourceをunavailable化しない
- source URLが変わってもstable external IDが同じなら同一sourceとWeb targetを更新する
- sourceがunavailableになってもsource targetを自動disable・削除しない
- cross-site duplicate heuristicはwarning only
- Discoveryでlocal completed stateを消さない
- crawl失敗をcompleted扱いしない
- quota消費記録はcrawl開始前後のcrashでも矛盾しにくい順序で永続化する
- active grantがあるquota sourceを新規quota消費として二重計上しない
- Batchがquota ruleそのものをCrawlerへ押し込まない
- Crawlerのmetadata overrideでmanifest/source URLを偽装しない
- Watchlist removeでCatalogをcascade deleteしない
- `batch plan` は `items.status`、`artifacts`、`completed_at`、`quota_started_at`、`access_granted_until` を変更しない
- planner内のquota仮予約をCatalogへ永続化しない
- BookWalker Discoveryでreaderを開いて10分timerを開始しない
- BookWalkerの既知quota/ownedをtrial/unknown観測だけでdowngradeしない
- BookWalker `quota` strategyからtrial/owned/subscriptionへfallbackしない
- BookWalker `direct` strategyからtrial/maruyomi/subscriptionへfallbackしない
- BookWalkerの同一external_idを別discovery_keyへ黙って移動しない
- BookWalker quota crawl失敗後に同じ05:00 windowで自動再試行しない

## 15. Acceptance Criteria

### Watchlist

- targetをadd/remove/list/enable/disableできる
- `key` が一意である
- disabled targetはincremental対象にならず、fullでは対象になる
- remove/disableで既存Catalog dataを削除しない

### Discovery

- Watchlist targetだけを探索する
- AdapterはSQLiteを直接操作しない
- full syncで新規sourceを追加できる
- full syncで既存sourceのURL/access/free_until等を更新できる
- complete full syncだけがmissing sourceをunavailable化する
- incomplete full syncで既存sourceを誤ってunavailable化しない
- incrementalはlatest側から走査する
- default incremental policyはknown source 5件連続で停止する
- site固有のstable boundaryが必要な場合は小さいoverrideを許容する
- incrementalで新規sourceを取りこぼさず追加できる
- incrementalは未観測過去sourceをunavailable化しない
- 別siteの類似itemはwarningし、自動mergeしない
- title/author/genre/orderを取得できるsiteではCatalog metadataへ反映できる
- Discoveryは同一sourceのWeb targetを最新locatorでupsertできる
- Web Discoveryが別backend targetを変更しない

### Catalog

- `works / items / sources / source_targets / crawl_runs / artifacts` の6テーブルで運用できる
- Watchlist `work_key` からstable Workをfind/createできる
- sourceはstable site identityでupsertできる
- source targetは`(source_id, backend, target_key)`でupsertできる
- 同一SourceにWeb/Android等の複数backend targetを保持できる
- Discovery external stateとItem completed / CrawlRun / Artifact stateを分離できる
- Watchlist `key` とsourceのDiscovery scopeを対応付けられる
- Work/Item metadataをNULL許容で保持し、packaging metadataへ利用できる
- Artifact locatorを変更してもItem/CrawlRun identityが変わらない
- Artifactがmissing/deletedでも過去のcrawl成功履歴を保持できる

### Batch

- paid/unknownを自動crawlしない
- free/owned/quotaをPolicyに従って選択できる
- 期限付きfreeを期限の近い順に優先できる
- quotaをcrawl開始時に記録できる
- site固有のaccess grant期間中は必要に応じて追加quotaを消費せずretryできる
- source stateとgrant状態から `access_strategy=direct|quota` を解決できる
- Site Policyのquota rule自体をCrawlerへ渡さない
- candidate実行開始時にCrawlRunを作り、成功/失敗を履歴として残せる
- crawl + packaging + Artifact persistence成功時だけitemをcompletedへ更新する
- `item_id / source_id / target_id / crawl_run_id / artifact_id` を対応付けられる
- `target_id / backend / target_key / locator` をcandidateまたはrun snapshotへ保持できる
- 現行Web Executorではenabled web targetのlocatorを既存`RunConfig.source_url`へ渡せる
- Android targetをCatalogに保存でき、Android-only sourceは現行Web Executorでは安全にskipできる
- 将来backend dispatcherを追加してもCrawlerRunnerをWeb/Android共通抽象へ無理に一般化しなくてよい
- Catalogにあるmetadataをoptional overrideとしてCrawlerへ渡せる
- CrawlerRunner自体はCatalogを知らない

### Crawler integration

- 手動crawlのdefaultは `access_strategy=auto` で既存挙動を維持する
- `access_strategy` をSite Adapterのsite固有entry logicへ伝えられる
- Coreにsite-specific quota ruleを追加しない
- title/author/order/genreをoptional inputとして受け取れる
- metadataは `explicit request > adapter > fallback` のfield単位優先順位で解決する
- 一部metadataだけ指定しても残りをAdapterから補完できる
- metadata未指定なら従来どおりAdapter取得を利用できる

### BookWalker

- Watchlistの `/series/<id>/list/` targetだけをDiscoveryする
- series list内の商品をtitle推定ではなく同一Discovery groupとして扱う
- series由来のWork.titleをBatch explicit metadataとして同一series packagingに使う
- Discoveryは商品詳細のcontrolを観測するだけでreaderを開かない
- owned / free / quota / paid / unknownを強いsignalで分類できる
- `subscription_reading` 単独をquota扱いしない
- trialだけの既存paid/unknownをincrementalで再確認できる
- run開始前からquota/ownedだった既知sourceをstable boundaryとしてincremental停止できる
- quota/ownedをtrial/unknown観測だけでdowngradeしない
- same external_id / different discovery_key conflictを黙って上書きしない
- BookWalker Policyは05:00 JST区切りで最初のlocal quota 1冊を選択し、同じBatch内の正常完了後は残り閲覧時間で続行する
- quota attemptはcrawl前に記録し、失敗しても同windowで自動再試行しない
- BookWalkerで `access_granted_until` をdirect根拠にしない
- `quota` strategyはまる読み10分以外をclickしない
- `direct` strategyは購入済みまたは同一商品UUIDの検証済み無料入口だけをclickする。無料版はquota非消費で複数冊を選べ、通常版のItemは完了にしない
- strict entry失敗時にitemをcompletedにしない

## 16. Schema transition policy

The current Catalog schema is v7. The explicit `catalog migrate` flow supports
the sequential v3 -> v4 -> v5 -> v6 -> v7 path with an automatic pre-migration
backup, one transaction, rollback on failure, `quick_check`, foreign-key
validation, and final schema validation. Normal Catalog runtime does not
implicitly migrate an older database. Schema v6 adds nullable `items.note` and nullable
`sources.display_position`, expands Item status to `pending | completed | skipped |
external`, and keeps only `pending` Batch-eligible. P1 stores display positions
and P2 assigns them during successful Discovery. P3 uses them for new Batch
archive/status names. P4 existing archive renumbering is implemented as a local
filesystem/Catalog maintenance command.

Schema v7 adds `sources.acquisition_enabled` (default `1`) and durable tables
for the last successful Watchlist scope fingerprint and complete-listing
identity/position evidence. The v6-to-v7 migration does not establish a scope
sync or alter existing access, Item status, runs, Artifacts or ZIP locators.
Watchlist `archive_order` is positive, unique and all-or-none within a
`work_key`. The P2 Scope Reconciler is implemented as a service and explicit
CLI preview/apply operation. Successful Discovery automatically reflects the
current key's acquisition flags after Catalog finalization. Batch
filtering and work-key archive naming remain tracked by
[`runbooks/work-key-archive-order/README.md`](../runbooks/work-key-archive-order/README.md).

Run `watch scope-sync --watchlist PATH --catalog PATH --work-key KEY --dry-run`
to inspect one Work, then use `--apply` to revalidate the Watchlist and
atomically sync that Work's `acquisition_enabled` flags. The alternative
`--site SITE` selector previews every distinct `work_key` represented by
Watchlist targets whose `site` equals SITE, including `enabled: false` targets.
The selectors are mutually exclusive. A shared Work is still validated across
all of its keys and Sources, including keys on other sites. An unknown site or
one with no Watchlist targets is a visible blocker; Catalog contents are never
used to infer targets.

Site dry-run reads all selected Works without applying any. Site apply
preflights every Work first and applies none if a preview is blocked or stale.
Under the Catalog job lock it then rechecks the site target set and uses the
existing per-Work transaction in sequence. This is not one site-wide database
transaction: if a later Work fails, JSON reports successful-return
`applied_work_keys`, the stage-affected `failed_work_key`, and only definitely
unattempted `not_applied_work_keys`, then stops. `failure_stage` disambiguates
`failed_work_key`: `preflight` names a blocked, unattempted Work; `apply` names
an attempted Work whose transaction may have committed before an exception;
`final_validation` names the Work whose final gate failed and may overlap the
successful-return list. Other stages retain their own error context. Re-run the site dry-run to
inspect and continue from the current state. Watchlist membership is rechecked
before each Work and after the sequence. The final Watchlist snapshot checks
both the site target set and each selected Work's full key/scope/order
fingerprint, so an edit to another site's key cannot be missed merely because
the selected site's target list stayed unchanged. Hand edits outside the lock
require a fresh preview. Site selection comes only from current Watchlist
targets; a Catalog-only Source for a removed key does not select its Work.

The optional explicit reconciler requires fresh complete Full evidence for every
required key. A first unbounded, unordered legacy sync can bootstrap only when
all existing Sources have matching current Watchlist key/site/work ownership;
every existing Source is enabled. Removed keys are retained disabled and their
last URL binding is kept to detect unsafe URL changes on later re-add. Migration
alone does not create a sync marker or change existing acquisition behavior.

### Work editing and interleaved archive segments (2026-10-27)

The Work editor supports new Works, new keys on existing Works, post-registration
scope edits and explicit cross-site episode replacements. A replacement changes
acquisition selection and archive placement; it never merges Items, transfers a
Source's discovery_key, propagates completion or deletes Catalog history/files.
The operator selects both site-native intervals; unequal episode counts are valid.

Watchlist targets optionally carry `archive_segments`, a sequence of mappings
with a positive integer `order` and optional nonempty `start_external_id` and
`end_external_id`. Boundaries are inclusive, oldest-first and resolved within
that target's site/key. Omitted boundaries extend to the oldest/newest known row,
including future discoveries at the open end. This differs from Discovery's
newest-first from_url/through_url order; the editor performs the conversion.
Within a Work, every target specifies segments or none does. Segment orders
are unique across that Work. Segment mode and archive_order are mutually exclusive.
`archive_segments: []` represents a key with no assigned rows. Legacy Watchlists
retain their existing archive_order/site-local naming behavior unchanged.

Segment naming concatenates segments by order, then acquisition-enabled Sources
by display_position within each inclusive interval. Every enabled Source must
appear exactly once. Unknown/disabled boundary identities, unknown/duplicate
positions, overlapping placement and unplaced enabled Sources stop that Work's
numbering even in provisional mode. A nonempty segment with no enabled known
Sources is unresolved and also stops numbering; use an explicit empty segment
list for a key with no assigned rows. This is an explicit segment-layout validation,
not a new work-wide Full/scope-sync stamp gate for legacy operation. Batch, GUI,
audit and renumber share the same naming contract; existing archives are untouched.

Segment definitions participate in ordering fingerprints and existing saved
configuration JSON, but not site scope fingerprints or acquisition bindings.
This is an optional JSON-field extension; Catalog remains schema v7 with no new
table/column. Saved-configuration restoration validates these fields as Watchlist
input. Ordering-only edits do not invalidate site Full proof.

The Work editor validates complete editing snapshots and one Catalog snapshot for
all keys together. New Works/keys/episodes need not exist in Catalog to save.
Unavailable future ZIP names are reported as pending Full, not invented and not
alone a save blocker. Conflicting ownership, malformed/mismatched/incomplete listing
proof and mismatched selection/placement remain blockers. The legacy single-key
editor retains its stricter artifact-based preview. Save changes only Watchlist,
under one revision CAS/atomic replacement; it never performs Catalog registration.

After save the GUI reloads Inventory and offers one explicit Full confirmation
for added/scope/URL-changed keys and all keys affected by ordering changes.
Yes queues the existing fingerprint-checked worker; No preserves the saved
configuration without running Discovery. OFF keys run Full without changing their
Incremental setting. Each
successful Full reflects its key's flags through the existing mechanism;
partial failure retains saved settings and prior failed-key flags without auto
retry or implicit scope apply. Old flags govern pending outer-boundary changes;
the existing exact exclusion safety overlay remains effective immediately.

### Discovery acquisition flags and Batch selection

The normal authority is existing acquisition flags, per-key display order and
Watchlist archive_order or explicit archive_segments. Discovery updates its key;
packaging concatenates keys or segments and calculates ordinals. Intermediate
numbers may be provisional subject to the segment resolution checks above;
one final explicit renumber can align existing ZIPs. DB stays v7: no schema,
per-key sync records or membership digests are added. Segments optionally extend
existing saved configuration JSON as specified above.

GUI and selected Batch do not gate on work-wide sync stamps or full-listing proof.
Existing evidence/binding data may reveal a pending range edit or known deletion;
show the affected key/action, warn, and use current flags. Numbering alone does
not require review. Proof refresh/expiry and position-only changes do not stale
saved acquisition bindings. Explicit scope-sync remains for deletion/offline
repair, including removal of a Work's last target. Unknown ownership is never
silently reassigned.

Audit and renumber calculate from the same flags/order as Batch without a prior
scope-sync or fresh Full proof. Whole-work selection, Work/site/key ownership,
preview revision checks, collisions, hash/size, sidecars, aliases and rollback
remain enforced. Preview is read-only and renumber apply is explicit. Ordinary
Discovery/Batch never rename existing archives.

`batch plan` and `batch run` accept `--watchlist` (default `watchlist.yaml`).
They use the current Catalog acquisition flags without requiring a Scope
Reconciler marker, fresh complete-listing evidence, or a matching Watchlist
fingerprint. A stale/missing marker, another key's incomplete Discovery, or a
Watchlist scope edit alone must not stop Batch. An explicit Watchlist is still
required; Works with no current Watchlist targets are skipped as
`acquisition_unmanaged`. Batch does not resolve scope boundaries online.

After successful Full Discovery, unbounded keys enable all their own Sources;
bounded keys apply inventory `in_scope` flags to their own classified Sources.
Successful incremental Discovery enables observed Sources, including newly
discovered ones, while unobserved rows keep their prior flags. A bounded Full
without inventory can enable observed rows but cannot exclude unclassified
ones. A failed/incomplete Discovery preserves existing flags; any new rows
already materialized retain the schema default (enabled). Rows belonging to
other keys/sites/Works remain untouched. Complete evidence still invalidates
on failed Full runs and structural changes for precise maintenance operations.
No work-wide sync marker is claimed by this per-key automatic update.

### Saved exclusion safety overlay

The Watchlist scope editor maps a checked complete listing to an inclusive
`from_url`/`through_url` range plus sorted `excluded_external_ids` holes. An
exclusion-bearing Discovery run must first prove the complete listing, target
identity, canonical positions, boundaries, and every excluded ID before it
creates a Work or upserts a Catalog Source. The proof and the subsequent
iterator are one adapter-bound observation; unsupported adapters and unknown,
out-of-range, stale, or malformed IDs fail closed. Magapoke, Zeblack, Jump+,
Comic DAYS, Piccoma, Hanayume, Younganimal, BookWalker and ebookjapan support
exclusion-only scope and one-shot replay. Zeblack, Jump+, Comic DAYS, Piccoma,
Hanayume, Younganimal, BookWalker and ebookjapan reject an expired, missing or
mismatched exclusion cache. ebookjapan binds the observation to the same Page
and target for up to 30 seconds.

Saving an outer boundary can remain pending until Full or explicit scope apply;
the existing Catalog flags continue to govern that temporary state. A newly
saved exact exclusion receives a narrow safety deny in Batch Planner before
Site Policy/quota selection. Executor rechecks the same site/key/external ID
before adapter, reader, resolver, grant, or capture entry. The deny also
covers explicit grant-only, deferred resolver, replan, and later resource
passes. If an excluded ID is not proven by the exact Source or a matching
complete inventory proof, the affected key is skipped before Policy. This does
not restore a global scope-sync/fingerprint gate or affect other keys' Sources.

Acquisition scope is eventually reflected: temporary extra acquisitions and
temporary archive-number drift are accepted. Removing a key alone keeps its
Catalog flags until optional explicit reconciliation; changing a scope is
reflected by the next successful Discovery or explicit scope apply. Item
status, crawl history, quota history and existing files are preserved.

Planner excludes `acquisition_enabled=0` before Site Policy evaluation and
quota-candidate allocation, with skip reason `acquisition_disabled`. Quota
history is calculated from the complete source set before candidate filtering,
so previously consumed quota remains accounted for even after a source leaves
the acquisition scope. Existing Item status, source availability, Site Policy,
access guards, and resource selection retain their independent meanings.

Normal, explicit grant-only, deferred resolver, replan, and additional resource
passes all use the same flag-based selection. Before creating an adapter or preparing a
resource resolver, Executor rechecks the exact Catalog Work/Item/Source/Target
identity, target locator, pending Item status, source availability and current
access mode, acquisition flag, and requested resource. Disabled flags and
forged candidate identities remain rejected. CLI Batch
run holds the shared Catalog job lock across planning and execution. For
`--grant-only all`, each resource pass is planned before shared Chrome/CDP
connection; if no pass contains an eligible candidate, the command finishes
without creating a browser session. Each resource is still replanned before
its execution pass.

Candidate revalidation reads only the current Work's Items and Sources, including
all of its sites and Item statuses; it does not reread the entire Catalog for
each candidate. The synchronous resolver-pool validation shares one such
snapshot per Work, discarded before the async resolver/entry. Each subsequent
execution or resolver call reads fresh Work rows. Pure archive numbering and
same-site collision results are reused only while their complete naming inputs
match (Work metadata, Item identity/order labels, Source identity/ownership,
position/acquisition flags, and current Watchlist targets). Completion and grant
updates do not alter naming. Current candidate identity, status, access decision,
resource state and capture output paths are still checked at entry; changed
naming or Watchlist ownership still rejects stale plans. This applies to normal
Batch, explicit grant-only, deferred grants and later resource passes. Watchlist
content is reread each time; unchanged content reuses validated immutable rows
instead of reparsing YAML. No persistent cache, schema, CLI or pacing change is
introduced.

Examples:

```powershell
python -m screenshot_crawler.cli batch plan --site mangaone --catalog catalog.sqlite --watchlist watchlist.yaml
python -m screenshot_crawler.cli batch run --site mangaone --catalog catalog.sqlite --watchlist watchlist.yaml
python -m screenshot_crawler.cli watch scope-sync --watchlist watchlist.yaml --catalog catalog.sqlite --work-key my-work --dry-run --json
python -m screenshot_crawler.cli watch scope-sync --watchlist watchlist.yaml --catalog catalog.sqlite --work-key my-work --apply --json
python -m screenshot_crawler.cli watch scope-sync --watchlist watchlist.yaml --catalog catalog.sqlite --site comicdays --dry-run --json
python -m screenshot_crawler.cli watch scope-sync --watchlist watchlist.yaml --catalog catalog.sqlite --site comicdays --apply --json
```

`scope-sync` is optional maintenance for inspecting/applying an entire Work
without running Discovery, including removed keys. Its strict preview/apply
contract still requires complete matching proof for the necessary keys.
Archive audit/renumber compute current names from saved acquisition flags and
Watchlist ordering without requiring this synchronization marker or listing proof. Ordinary Discovery-to-Batch operation needs no scope-sync
command. A stale candidate identity or a prefix changed since planning still
requires replanning.

### Discovery display position contract (P2 implemented)

Complete-listing inventory hooks and site-native bounded Discovery are
currently implemented for BookWalker, Jump+, Magapoke, MANGA ONE, Piccoma,
Zeblack, Hanayume, Younganimal, ComicFUZ, Kadocomi, Comic DAYS and ebookjapan.
ebookjapan checks scope against the authenticated full list and synchronizes
only purchased books within the selected scope, with their full-list positions.
Kadocomi Full Discovery validates and saves native positions by default, including
for a target without `discovery_scope` or `archive_order`. Without native work
data, an unconfigured target can still use the verified expandable public list
without changing positions or publishing a complete-listing proof. Invalid
native data or an unverified public list makes Full incomplete. Scoped or
archive-ordered targets still require native evidence. The Kadocomi inventory
represents the site-provided list observed for the work,
not a guarantee that every episode ever published is present. Missing native
episode numbers have no identity and are never synthesized. Existing Catalog
Sources absent from a complete proof retain their prior positions but block
scope synchronization as `missing_listing`.

Complete-listing evidence may include out-of-scope Sources owned by another
Discovery key within the same Work. These entries are listing evidence only:
their ownership, stored positions and other Source state remain unchanged.
An in-scope Source owned by another key, or any listed Source owned by another
Work, is rejected. Evidence refresh never transfers Source ownership.

`DiscoveryService` is the sole persistence/finalization authority, but a
bounded-capable Adapter supplies a run-local
`global_display_position` hint after it has observed the site's complete
listing and before it applies the configured scope slice. The hint is not a
schema column. It must be an `int >= 1` (with `bool` rejected), and conflicting
hints for one Source or one numeric position are fail-closed.

The sole meaning of `Source.display_position` is the 1-based position in the
site's complete work listing ordered oldest-to-newest. It is not an episode
number and is never inferred from `order_key`, `order_label`, numeric IDs,
titles, or dates. A bounded scope filters which Sources are synchronized; it
does not renumber them. For example, selecting complete-list positions 4..7
persists `4, 5, 6, 7`, not `1, 2, 3, 4`.

Adapters that already hold the complete listing attach global hints to yielded
records. The Service keeps those hints run-local and passes them to the atomic
`CatalogService.set_source_display_positions()` call only after safe
completion. A bounded run without hints is `incomplete`; it never falls back
to scope-local `1..N`. `DiscoveryIncompleteError` and hint validation failures
leave existing positions unchanged and newly created Sources NULL.

Unbounded full Discovery retains the existing canonical newest-to-oldest stream
followed by reverse assignment to `oldest=1 ... newest=N`. Incremental
Discovery retains the existing observed-position baseline plus append behavior
when it has no global hints by default. An Adapter may set
`allow_inferred_display_positions = False` when the observed listing cannot
establish lifetime positions. This opt-out suppresses only fallback inference:
full Discovery, exhausted incremental Discovery, and early-stopped incremental
Discovery preserve existing positions and leave new Sources NULL when complete
global hints are absent. Complete validated global hints are still applied.
The default is `True` to preserve existing adapters' behavior. Incomplete runs
still do not finalize positions. Bounded incremental Discovery still requires
a complete global hint for every observed Source and fails closed without one;
it does not use inferred or scope-local positions. Item status,
`completed_at`, and operator notes remain unchanged.

### Batch archive naming contract (P3 implemented)

Batch output uses the shared `archive_position_prefix()` helper. For a non-NULL
`display_position`, `artifact_prefix` is `{position:03d}` and `metadata["order"]`
remains the raw `order_label`; a NULL position passes no prefix and preserves
the legacy order label. No value is inferred from `order_key`, IDs, title text,
or numeric parsing. Core `archive_stem()` / `safe_component()` remains the
final sanitization authority and assembles filename components in this order:
`artifact_prefix -> optional title -> order -> author -> optional disambiguator`.
The sanitized Work title is included when it is shorter than 50 characters and
omitted at 50 characters or longer. The Work title always remains the library
directory component.
Therefore a positioned crawl uses the same desired stem for its ZIP and
`crawl-status/<genre>/<title>/<stem>.json` sidecar, for example
`003-作品名-番外編.zip` for a short title. A long-title equivalent omits the
title, for example `103-第９５話-作者.zip`. The prefix does not change the
`genre/title` library directory.

Within one site planning snapshot, collision detection compares the sanitized
base stem without a disambiguator, grouped by Work and base stem, across all
Item statuses. A collision requires at least two distinct Item IDs. Only
Sources in such a group receive `{site}-{external_id}`; multiple Sources for
one Item alone do not. Cross-site or pre-existing filesystem collisions are
not resolved by the Planner and remain fail-closed through packaging's existing
`FileExistsError` behavior. Existing ZIPs, Artifact locators, and existing
crawl-status JSON are outside P3 and are not renamed.

Batch uses the last Catalog Source flags and rejects acquisition-disabled
rows before policy evaluation; it does not validate synchronization markers.
For a work whose every Watchlist key has `archive_order`, the shared naming
plan orders keys by `archive_order`, then enabled Sources by site
`display_position`. It reserves an ordinal regardless of Item status, access
mode, availability or paid state. Unordered works retain the prior site-local
`display_position` naming. Existing ZIP renumber is implemented as a work-wide
operation across sites.

Batch uses provisional numbering when the Catalog is incomplete: known
positions sort first, duplicate positions tie-break by Source ID, and unknown
positions follow in Source ID order. Enabled Sources with removed/unbound keys
follow current ordered keys (key then position/ID). Missing rows on another key
do not reserve invented positions. These temporary ordinals are not written to
`display_position`. Audit and renumber use the same current ordering as Batch; scope preview retains
its explicit proof checks. Existing files are repaired only by explicit maintenance. Invalid Watchlist
orders and actual Work/site identity mismatches are still errors.

Before Batch creates an archive, a work-wide preflight still validates the current
Catalog flags, provisional numbering, source identity, metadata, and candidate output paths.
Batch does not traverse historical ZIPs/status files at planning, candidate
execution, grant-only/resolver entry, or replanning. Historical ZIP stems,
ordinal differences, old status mismatches and ambiguous Artifact records are
inspected only by the explicit read-only `scripts/check_archives.py` command.
Batch never renames, deletes, or repairs historical files or Catalog rows.

The audit requires exactly one of `--work-key KEY`, `--site SITE`, or `--all`,
an existing `--catalog` (default `catalog.sqlite`) and an existing `--watchlist`
(default `watchlist.yaml`). Site selection audits every site of each Work that
has a Catalog Source on the selected site. Managed Works require current scope
sync before expected names can be reported; unmanaged, unordered Works use
their site-local positions. `--json` emits one report with `work_keys`,
`findings`, `errors`, and summary counts. Exit codes are 0 for no findings,
1 for findings or inspection errors, and 2 for invalid selectors. Missing
Catalog/Watchlist files are errors and are never created. The audit checks the
same historical names/sidecars previously observed by Batch; it does not read
ZIP contents, validate ZIP hashes, or repair files. Disabled Sources retain
the prior exclusion from this historical audit.

```powershell
python scripts/check_archives.py --catalog catalog.sqlite --watchlist watchlist.yaml --site jumpplus --json
```

The candidate ZIP path must be absent. A candidate status sidecar normally must
also be absent, except when it is a completed JSON record whose `archive_path`
equals the planned ZIP, whose page count is valid, and whose source identity is
proven by either the structured Batch output-directory token plus a successful
same-Item/Source/site/external-id CrawlRun with a ZIP Artifact, or unambiguous
same-Item/Source filesystem Artifact references for a legacy tokenless sidecar.
A structured token naming another Item/Source/site, or lacking a successful
matching run at its encoded timestamp with at least one same-Item ZIP Artifact,
is a hard error. Unrelated old locator aliases and multiple successful runs for
the same Item/Source do not invalidate a matching structured proof. For the
tokenless legacy fallback only, every filesystem Artifact reference at the
candidate path must have unambiguous successful same-Item/Source run ownership;
non-filesystem references are not used as local-path proof, but do not invalidate
otherwise complete filesystem evidence. Unreadable or incomplete evidence remains a hard error. This
permits `prepare_recrawl.py --apply` to move an old ZIP and return its Item to
pending while retaining the sidecar. Batch warns, then refreshes that sidecar as
part of successful packaging. A crawl or pre-package failure leaves the old
sidecar intact; a sidecar changed during the crawl blocks packaging and is
preserved. If packaging has generated the new ZIP/status pair and later hashing
or Catalog finalization fails, that pair remains for inspection under the existing
post-package failure contract; Batch does not restore the stale sidecar over it.
The executor repeats the ZIP/status check immediately before
packaging. Stale current naming plans, unsafe output state, identity/scope
mismatches, and access-policy failures remain fail-closed. Grant-only and
resolver passes create no output and skip occupancy checks; capture replanning
restores them. Use
`scripts/renumber_archives.py` separately when you choose to align existing
archives and Catalog locators; its strict collision, hash/size, status, alias,
CAS and rollback checks are unchanged.
See [BOOK_NAMING_RULES.md](BOOK_NAMING_RULES.md) and the
[work-key runbook](../runbooks/work-key-archive-order/README.md) for details.

Schema v2はsequential migrationの対象外であり、v2→v3 migrationは実装しない。
`catalog migrate`はv3以降のDBに対してのみcomplete migration pathを要求する。v2 DBを利用する場合は、
既存DBをschema-neutralなSQLite backupとして保持したうえで新しいv3以降のDBを初期化し、
Watchlist全targetを `full` discoveryする運用とする。

Schema v3以降はDBを運用データの正本として扱い、原則として破棄再構築しない。`catalog backup`は
SQLite online backup API、WAL対応、overwrite拒否、quick_check検証を提供する。現在の
`SCHEMA_VERSION=7`ではmigration registryにv3→v4→v5→v6→v7の各stepが登録されており、
`catalog migrate`は`PRAGMA user_version`に従ってこの順次migrationを明示的に実行する。
migration実行前にcomplete migration pathを確認してから`BEGIN IMMEDIATE`でwriter lockを取得し、
そのlock中にautomatic backupを作成する。続いて単一transactionのrollbackと成功後の
schema/integrity検証を行う。v2→v3 migrationは引き続きunsupportedである。Migrationだけでは
Watchlist scope syncや既存ZIPの改名を実行しない。

現行Catalogでは将来ケースを先取りして過剰なtableを作らない。必要になった時点で以下のような追加tableを
migrationで足せる境界を維持する。

```text
work_relations       # 通常版 / カラー版等
item_relations       # 合本のcontains関係等
artifact_locations   # 同一Artifactの複数copy
crawl_pages          # page単位履歴が本当に必要になった場合
```

## 17. Windows GUI P2/P3 selected execution and job management

Main-window `Incremental対象` switches immediately persist a key's Watchlist `enabled`
using revision CAS; they do not start a job, alter execution checks, apply scope
flags or change Batch selection. OFF keys remain selectable for Full and Batch. Parent
counts include all registered descendants. Save/refresh excludes GUI starts and
active jobs/dirty editors exclude switching. Existing queued requests are not
re-signed after a toggle: their Watchlist configuration drift check still applies.

The Windows GUI reuses this Discovery/Catalog/Batch contract through a
Qt-independent selected-execution request. A checked Watchlist key set is passed to
`BatchPlanner.plan(selected_keys=...)` before candidate and quota allocation;
`None` preserves legacy site-wide CLI behavior and an explicit empty set remains
empty. Site-wide quota history and Work-wide archive numbering continue to use
the complete Catalog state. Every resolver, deferred grant, additional-resource
pass, and post-grant replan retains the same selector.

Requested jobs are persisted separately in versioned `management.sqlite` and
run in a single worker subprocess, one site at a time. The worker performs a
lightweight multi-site configuration/selection validation under the existing Catalog
lock before browser access. New GUI requests bind Watchlist/runtime/environment,
effective endpoints and execution options, without hashing Catalog contents or
rebuilding Inventory. They have no detailed candidate confirmation: common CLI
planning uses the latest Catalog at execution and retains its existing guards.
Earlier queued jobs may update Catalog without invalidating a request; changed
configuration still stops it. Legacy persisted plan fingerprints retain their
original preflight. Watchlist-save Full keeps one target/warning Yes/No prompt.
Full across multiple Works or from a top-level site checkbox also requires one
confirmation (default No), showing sites, distinct Work/key counts and OFF inclusion.
Single-Work/key Full requires no additional prompt. Existing Full request
fingerprints predate this switch contract and must be recreated before execution.
The worker appends structured candidate/resource/task events to JSONL. The GUI does
not parse stdout; it records the metrics writer's emitted path and sanitized
stdout/stderr references. The GUI's `安全停止` requests a cooperative stop at safe
boundaries for the active job. The queue continues after worker exit. A forced
or unverified interruption remains `interrupted` with resource consumption
unknown and is never automatically retried. Incomplete event tails, management
DB/event/log write failures, or an unverifiable worker identity are fail-closed. A queued
job is never auto-started after GUI restart; Resume and rerun are explicit, with
rerun creating a fresh request from current selection and configuration.

The implementation, tests, Windows screenshot command, and non-live limitations
are recorded in [P2/P3 PROGRESS](../runbooks/gui-execution-p2-p3/PROGRESS.md).

The GUI scheduler stores its configuration and reservations in the management
DB. At dispatch it turns the bound site selection into an exact key set from
the latest Watchlist and builds the same signed execution request as manual
selection. Archived Works are excluded. Watchlist `enabled` applies only to
Incremental Discovery, and acquisition eligibility remains governed by the existing
Planner and Site Policy. Explicit unsupported resources stop preparation.
Full presets require `allow_full_discovery=true`, explicitly approved in the
editor for the saved sites, including OFF keys and future registered Works.
Changing action/sites clears the editor approval. Old JSON lacking this flag
loads with false and cannot prepare or enable Full until edited and approved.
Existing unstarted old reservations also require approval and re-creation.
For all-site presets, unsupported sites are excluded with a recorded reason.
See [GUI scheduler operation](GUI_README.md#スケジュール実行とプリセット).

## 18. 初期実装の非対象

- 全site・全作品の無制限Discovery
- site横断automatic item merge
- ISBN等を使った完全な書誌identity
- 既存local libraryの自動Catalog import
- GUI
- 汎用rule DSL
- 汎用quota engine
- 複雑なcrawl job history
- 複数site parallel batch
- 自動購入
- CAPTCHA / MFA回避
- BookWalkerのサーバー残時間の計測、別Batchへの残秒数の引継ぎ
- BookWalkerの途中停止巻を翌日同じrunへresumeする機能


## 19. Magapoke M3c1/M3c2 and Catalog schema v4

Catalog schema v4 adds nullable `sources.published_at` as Source-specific observed publication metadata. Date-only Magapoke observations use the live-confirmed `YYYY/MM/DD` format and normalize to aware JST midnight for stable ordering. Missing or malformed dates do not make Discovery incomplete. The field never belongs to Item and never becomes `order_key`.

`catalog migrate` explicitly migrates v3 to v4. It checks the complete migration path before taking a writer lock, creates a pre-migration backup while holding `BEGIN IMMEDIATE`, applies `ALTER TABLE`, advances `user_version`, runs `quick_check`, validates the final schema, then commits. Normal Catalog initialization never migrates a production database implicitly.

Magapoke Batch planning places direct candidates first. A quota source with a future observed grant uses direct access without consuming a new resource. The first quota pass offers at most one `work_ticket` candidate per Work, selected by oldest `Source.published_at` first, NULL last, stable item ordering, then `source_id DESC` for remaining ties. Work order is `Work.created_at`, then `Work.id`. After every direct and Work Ticket candidate has been attempted, Batch rereads Catalog and builds the Premium pass from still-pending quota sources. Premium candidates use `quota_resource="premium_ticket"`, `quota_scope="work"`, no per-Work limit, and the same oldest-date/stable tie ordering; this groups all selected episodes in one Work before moving to the next older Work. Premium is account-global and is never stored in Catalog. Manga ONE and BookWalker retain their existing site-wide quota allocation.

Jump+ Batch uses the same Policy-owned Work ordering for normal direct candidates: `published_at ASC`, NULL last, and `source_id DESC` for same-date ties. Jump+ Discovery remains latest-first; only the subsequent Batch candidate order is reversed by publication date within each Work. Jump+ has no supported automatic rental/resource pass, so this does not change access eligibility or resource consumption.

Site Policy declares ordered additional resource passes; the generic Planner does not interpret resource names. `PolicyDecision` carries site-neutral `quota_resource`, `quota_scope`, `quota_limit`, and `quota_commit_mode` metadata. Both Magapoke ticket resources use `after_observed_consumption`. The Adapter accepts only `work_ticket` and `premium_ticket` for quota, and keeps separate exact-control entry paths. Before every Premium candidate episode, its initial navigation selects `/my/setting` on the same guarded Page and reads exactly one visible `dl.p-my-setting__data--ticket`, with the exact `プレミアムチケット` label in `dt.p-my-setting__data-ttl` and an ASCII non-negative integer in `dd.p-my-setting__data-point`. Zero stops the pass as `premium_ticket_exhausted`; missing, duplicate, malformed or unreadable account balance stops it as `premium_ticket_balance_unknown`. Neither opens the episode or searches later candidates. Positive balance permits navigation to the original source episode, preserving source/context identity. Premium count is then read immediately before its click from exactly one semantic `dl.p-episode-purchase__point` whose normalized label is `プレミアムチケット` and value matches `N枚`. Header counts are diagnostic only. Missing, duplicate, or malformed balance data and unknown/ambiguous purchase actions fail closed. A zero balance never clicks and stops the Premium pass. After a positive account preflight, a Work Ticket-only or known point-only screen while Premium is requested is an expected `premium_ticket_unavailable` skip. Neither resource falls back to the other; points, coins, subscriptions, and paid purchase controls are never clicked.

The Adapter reports `AccessConsumption` only after the requested ticket control disappears and viewer canvas content is observed. The Executor persists `quota_started_at=consumed_at` and the conservative Magapoke grant `consumed_at + 71 hours` before packaging, including when crawling then fails. Unavailable, exhausted, and already-accessible cases leave quota state unchanged. This 71-hour grant is live-verified for Work Ticket (M3c1) and Premium Ticket (M3c2). Premium balance is re-read per candidate and is not persisted. Confirmed consumption from a balance of one in either account preflight or immediate pre-click state sets the site-neutral `AccessConsumption.stop_resource_pass` flag. Executor forwards it on successful normal/grant-only results after packaging/Item completion or grant-only finalization; CLI then closes the Page and ends the pass without another candidate or inter-candidate sleep. Starting zero never needs an episode request, and a confirmed last ticket never needs a following balance-check Page.

## Watchlist URL registration: read-only resolver

`registration.UrlResolver` uses optional DiscoveryAdapter registration hooks,
without invoking Discovery, opening a reader, or writing Watchlist/Catalog/ZIP.
The new entry validates HTTPS/exact official host, authority, query and path
strictly; existing Discovery parsers and saved targets retain their contracts.
The supported site entry forms are recognized, including ebookjapan's
`https://ebookjapan.yahoo.co.jp/books/all/<series-id>/` full-list URL and
Yanmaga's `https://yanmaga.jp/comics/<work-slug>` work URL. ebookjapan's
optional title observation reads only the exact full-list document. A unique
series heading must be bound by the same-series detail link; a canonical tag,
if present, must match the full-list URL. The saved URL remains the full-list
entry. The registration dialog still requires human confirmation.
Yanmaga uses its existing work parser and the decoded slug as same-site work
identity, saving the literal work URL in the same form as Watchlist. Its title
remains unknown until human confirmation; registration makes no browser request.
Yanmaga accepts the literal work slug and its UTF-8 percent-encoded form.
It decodes the slug once and requires printable characters. Both forms save
the same literal URL and share one work identity. The common guard permits
only escaped non-ASCII bytes in the path of an opted-in site. Encoded
delimiters, malformed UTF-8, and escaped authority or query components stay
blocked. Episode/viewer, continuation, query and trailing-slash forms remain
unsupported. This adds no complete-list detail capability.
Kadocomi's proven same-work
episode form converts to detail without opening the episode. Native identity
and title evidence are independent of URL eligibility; missing metadata requires
explicit human confirmation in the registration dialog.
Optional Kadocomi title observation handles only the exact detail document,
reads its unique known-suffix og:title, refuses redirects before following them,
and blocks unproven subresources. Browser Page lifecycle stays with the caller.
No general HTTP resolver or metadata fallback to full Discovery is added.
Stage 06A also supports pure Zeblack numeric viewer-to-list conversion and
optional BookWalker/ComicFUZ/Younganimal work-title observation. Piccoma observes
only the derived product listing and requires its input episode exactly once.
These four use a small one-document guard with no redirect/subresource/POST
dispatch and canonical plus site-owned native binding/title checks. They do not
provide new complete-list preview capabilities or change existing Discovery.

Championcross's optional title observation reads the exact canonical series
document through the same guard. A unique `og:title` must agree with the series
heading after removing its hidden site-name prefix. Verified titles prefill the
registration label for human confirmation. Missing or ambiguous title evidence
allows manual entry, while redirects and conflicting canonical URLs block the
observation and candidate.

Stage 06B adds Piccoma's exact product/episodes listing as an optional observed
conversion input. The registration hook strips the exact `?etype=E` suffix from
this listing form before deriving the query-free observation URL. Pure parse
remains blocked; one guarded listing GET must prove
canonical, oldest-first order, declared/exact count and same-product unique
episode/status rows. The existing site classifier selects the first unconditional
free DOM row. Immutable ephemeral input/document/seed/native-ID/DOM/access/time
evidence must pass the fresh pending parser, safe canonical seed parser,
site-owned default-deny validator and a valid timezone-aware, nonfuture observation
time at readiness/preview/save. Registration evidence has no elapsed-time expiry:
it binds a saved entry, not current free access or reading entitlement.
No reader/resource operation or save-time network occurs. Missing Work title may
be manually confirmed after URL proof; missing conversion proof may not. YAML
stores the proved seed, with original input separately shown in final preview.
This evidence does not enable a complete-list WorkEditor capability (Stage07).
Observations use dedicated Pages and retain their restrictive Page route through
caller cleanup/close, including error paths. Pages are not reused for browsing;
context-wide routing or the shared browser is never changed.

## Registration candidate drafts (Stage 02)

`registration/draft.py` is Qt-free and performs no persistence. It preserves
ordered origins, URL/evidence, labels/readings, manual keys, group selection and
per-Work versions. Only verified same-site work identities or exact canonical
URLs fold new input; cross-site/same-title hints never assign a Work. Existing
matches start unselected and require an explicit additional-key choice; stable
existing IDs remain untouched. Existing-Work selection inherits work_key,
including legacy hyphens; only newly suggested key text is normalized.
New registration work_key/key values accept lowercase ASCII alphanumeric words
separated by single hyphens or underscores. Suggestions use hyphens for words,
the site suffix and collision suffixes (e.g. `hello-world-piccoma-2`). Existing
and manually entered IDs retain their exact spelling; no IDs are migrated.
Human confirmation binds the current edited candidate; retry, membership, label
or key changes invalidate confirmation and the affected Work's detail proof.
New single-source Works need no scope. Existing-Work additions/multiple keys
require complete-list detail; sites outside the supported ten (Magapoke,
Jump+, Zeblack, Comic DAYS, Piccoma, Hanayume, Younganimal, BookWalker,
Kadocomi, HERO'S WEB) block that path.
BookWalker requires a complete single page in native latest-release order.
Kadocomi supports continuous ranges/open ends only, with its complete native
ID/position proof preserving gaps; individual exclusions and empty assignments
remain blocked. Preview reads inert Work JSON without access classification or
reader/bootstrap; normal Discovery remains responsible for current availability.
Read-only Catalog ownership snapshots can reject ambiguous/cross-Work sources.
Final fresh ownership validation and persistence are performed by
`registration/service.py` as described below.
Naming uses local pykakasi >=2.3,<3 from the GUI optional dependency; ASCII titles
bypass transliteration. Machine readings/slugs are suggestions, never identity
proof. Missing provider/unresolved characters require manual input; no hash
fallback, network dictionary or custom kanji dictionary exists. pykakasi 2.3.0
(GPL-3.0-or-later) bundles KAKASI/derived dictionaries in site-packages/pykakasi/data;
conversion does not download dictionaries or write into this repository.
Windows CPython 3.14.6 installation and kana/kanji conversion passed; Python 3.12
is package-supported but not separately executed here. API/license sources:
https://pykakasi.readthedocs.io/en/latest/api.html and
https://pypi.org/project/pykakasi/2.3.0/ (checked 2026-11-02).

## URL registration Work detail drafts (Stage 04)

The URL dialog opens WorkEditorDialog in explicit draft-only mode. The child
clones one WorkDraft, disables Work switching/add/reload, and never calls
apply_edit or emits watchlistSaved/fullRequested. Existing WorkEditor normal
save/Full behavior is retained. Each key requires an explicit scope/assignment
confirmation after listing retrieval and after changes. Preview validates all
complete listings without elapsed-time expiry, exact selection/sequence, same-site overlap and
existing Source ownership against a single read-only Catalog snapshot.
The preview also shows explicit scope/order/segments differences; confirm returns
only an immutable member patch with Watchlist revision, Catalog identity, Work
version, listing digests/timestamps and confirmed key set. Parent acceptance
checks stable fields and key membership and merges only that Work. Other Works'
edits remain intact. Cancel discards the child only. Listing completeness/digests,
valid nonfuture observation timestamps and snapshot identity are rechecked both
on child confirmation and later bulk preview/save. The same no-expiry rule applies
to normal Work editing. Elapsed editing time alone never clears confirmation or
scope/order settings. URL, member, setting or Catalog/Watchlist changes still
invalidate their bound proof. Explicit listing refresh still requires confirmation;
normal Discovery and reader entry remain responsible for current access checks.
Complete-list preview supports magapoke/jumpplus/zeblack/comicdays/piccoma/
hanayume/younganimal/bookwalker/kadocomi/herosweb/ebookjapan/comicfuz. ebookjapan requires
a signed-in session and displays purchased, priced unpurchased, and explicitly
free volumes. A priced unpurchased row can show a regular price or the verified
combination of original price, lower sale price, and sale deadline. Its Full
Discovery synchronizes only purchased products.
Kadocomi and ComicFUZ require a nonempty contiguous range. ComicFUZ previews
the public Work document's chapter groups with scripts disabled. Access status
is unknown in the preview and is checked by normal Discovery. Other sites
needing detail are blocked.
New single-source Works may skip detail.
Existing scope/order/segments/enabled are loaded unchanged; only explicitly
previewed scope/layout edits are allowed. No Source, Item, Artifact or ZIP moves.
`validate_work_snapshot` and `catalog_snapshot_identity` are Qt-free shared
functions; the existing GUI validation and fingerprint wrappers remain compatible.

## URL registration atomic save (Stages 01–05 implemented)

`RegistrationService` composes only selected ready Works into one Watchlist
proposal. Unrelated targets and unselected drafts remain unchanged. Existing
key/work_key/site/URL/enabled values cannot be silently replaced; scope,
archive_order and archive_segments require the accepted Work member proof.
Unknown native identity/title remains unknown: a strictly valid canonical URL,
explicit human label/Work/ID confirmation and unambiguous ownership suffice for
new single-key registration. Invalid/unsupported URLs cannot bypass validation.

Preview checks the original Watchlist revision/targets, current read-only Catalog
fingerprint, global key/Work uniqueness, source web locators and ownership,
selected-set overlaps, canonical URLs and complete-list proofs. Save holds
CatalogJobLock, rereads both stores, recomputes the entire preview and compares
the draft/proposal before one revision-CAS `WatchlistService.apply_edit`.
Source owner, Item, Artifact, Catalog schema, ZIP and acquisition history are
never rewritten. Catalog Source URLs come from SourceTarget web locators;
unresolved owners/locators block instead of being inferred from titles.
Display-time ownership indexes are cached only for the same immutable snapshot
and candidate signature; save always constructs a fresh snapshot under lock.

Successful readback returns explicit changed keys/revision, removes saved Works
from the draft and retains unselected edits. A committed write with unverified
readback freezes resaving and does not request Full. The MainWindow asks once
whether to run the existing independent Full Discovery job. No/Cancel means
Watchlist saved, Full not run, Catalog not synchronized; Full failures remain
job failures. There is no automatic scope-sync, archive renumber or Batch.

The registration preview starts with added/updated/unchanged counts and YAML
excerpts of additions and existing-target before/after changes. A read-only
`WatchlistService.format_targets_yaml` uses the writer's existing serializer;
optional fields retain their actual on-disk names and omission rules. Excerpts
omit unrelated targets and comments, while the unchanged save path preserves
them. Search and visible readiness reasons in the GUI do not change grouping,
ownership, confirmation, validation or persistence rules.

The final preview, atomic/race cases, normal and draft-only WorkEditor, Full
Yes/No/failure and Windows GUI flow use isolated synthetic data. Kadocomi
exact-detail metadata and the four Stage 06A paths have bounded one-work live
checks at that Stage05/06A checkpoint. The Stage07 listing evidence and site
coverage at that checkpoint are recorded in runbooks/watchlist-url-registration/PROGRESS.md.
See the site notes for coverage added after Stage07. Each live check applies to
the tested Work, account and operation.
