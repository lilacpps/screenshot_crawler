# マンガPark Free-only Site Adapter — Progress

Initialized: 2026-12-05 JST  
Status: **IMPLEMENTED — Synthetic E2E PASS / Live capture NOT VERIFIED**

Site key: `mangapark`  
Implementation branch: `feat/mangapark-free`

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
| 01 Site Probe | PASS（観測範囲） | 匿名の公開一覧3作品、Free入口2作品、セスタス第1話の終端。実素材の保存許諾、日付なしの実rowは NOT VERIFIED |
| 02 Discovery / Catalog | PASS | Unit / browser Integration 42件成功、スキップなし。独立Reviewer BLOCKING 0。実サイトの一覧照合済み |
| 03 Viewer / Capture | PASS | Live Freeの先頭状態、対象61件成功。独立Reviewer BLOCKING 0。実サイト保存は NOT VERIFIED |
| 04 Free-only Batch | PASS | 標準Batchのfixture検証・実サイトのCLI Discovery / Plan・独立Reviewer BLOCKING 0 |
| 05 URL registration / GUI | PASS | URL登録・preview/exclusion/save、関連GUI、独立Reviewer BLOCKING 0 |
| 06 E2E / review | PASS（合成・対象回帰） | 独立Testerの標準CLI E2E、GUI/登録の独立レビュー、対象回帰。実サイト保存は NOT VERIFIED |

## Baseline / handoff

- 開始時の worktree-b は変更なし。GitHubの `refs/heads/main` とローカル `main` が `fb7c21f2d64e62d829d60f3d4881486d64569962` で一致することを確認し、同revisionから `feat/mangapark-free` を作成した。
- Reference: [Championcross free-only runbook](../championcross-free/README.md)、[ComicFUZ free-only runbook](../comicfuz-free/README.md)、[Yanmaga free-only runbook](../yanmaga-free/README.md)、[HERO'S WEB free-only runbook](../herosweb-free/README.md)。
- Explorerが公開表示と既存のDiscovery/CLI/GUI接続経路を独立調査した。実サイトはLeadが共通Crawler ChromeへのCDP接続で操作し、Playwrightで匿名の一時コンテキストを開閉した。既存タブとアカウント状態に対する操作は行っていない。
- Phase 01でOBSERVED / USER-REPORTED / INFERRED / UNKNOWNを分離し、各phaseでactual revision、変更範囲、テストコマンドと結果、Reviewer gate、再開点を追記する。
- Webチケットの実装は本runbookから分離。将来調査すべき事項（種類、利用条件、回復時刻、残量/消費確認、閲覧期限、アカウント差）を残す。今回のfree-only完了を妨げない。

## Phase 01 の観測

| 公開Work URL | 行数 | Free画像あり | Free画像なし・日付あり |
| --- | ---: | ---: | ---: |
| [拳闘暗黒伝セスタス](https://manga-park.com/title/31705) | 230 | 3 | 227 |
| [拳奴死闘伝セスタス](https://manga-park.com/title/553) | 110 | 1 | 109 |
| [本の虫令嬢は幼馴染に夢中な婚約者に愛想を尽かす](https://manga-park.com/title/109513) | 8 | 1 | 7 |

- **OBSERVED / 一覧**: 3作品とも単一ページの公開一覧。実rowは `body#title_page > .main-container > .row.title > .chapter > ul` の直下にあり、`data-chapter-name` が古い順で1から最終行まで連続する。すべての `data-url` は `/chapter/<data-chapter-id>` と一致。取得の追加ボタンやページングなし。公開コンテナの後ろにViewer、終端テンプレート、ポップアップ、サイトのfooterが続く。終端テンプレート側にも別の `.chapter` があるため、一覧のownerを限定する。独立した宣言総件数は観測していない。
- **OBSERVED / 分類**: 行直下の `.chapter-container > .free-badge` 内で、Freeは `img[src="/assets/img/mangadetail_badge_free.svg"]`。画像のaltは未設定。非Freeの比較rowは同じバッジ欄が空。日付は `.info-footer > .date > span`。観測したFree話にもすべて日付が付いていた。非Freeの日付なし、Freeのみのパターンはfixtureで検証する。
- **OBSERVED / 閲覧**: 匿名状態でセスタス第1話（383632）・第2分割話（383635）と比較作品第1話（821848）のFree行を通常クリックすると、作品URLのままページ内Viewerが開き、行と一致する話タイトルが表示された。383635ではViewerが表示する話タイトルが一覧内で一意だった。Viewer DOMに話ID属性は見つからず、OG URLも先頭話のままだった。同じ試行中の同一origin通信はGETのみ。作品ページ中の行の相対パスはidentity照合に使用し、Reader入口として直接アクセスしない。非Freeの行、購入・ログイン・チケットUIは操作していない。
- **OBSERVED / Viewer**: `#minobi > .manga-face.active` とページカウンター（numerator/denominator）が連動する。セスタス第1話の1280px幅では「ページ送り」のHTML案内＋画像の先頭見開きに続いて右から左へ画像2枚ずつ。表示カウンターは1、3、5、7、9、11／全12スロットで、HTML案内が最初の1スロットを占める。最終本文の次のArrowLeftで `.viewer-end-page` が表示され、Viewerの作品URLと最後のカウンターはそのまま。次話ボタンは操作していない。ArrowRightで先頭への復帰を確認した。比較作品の620px幅では最初のスロットが案内のみ、以後はArrowLeftで1画像ずつ。両方とも本文は描画済み `img.manga-image`、観測したURLのschemeはblob。画像データやURL本文は保存していない。
- **設計判断**: 登録は作品URLに限定する。Crawl targetは作品および話を含むローカルの識別子 `https://manga-park.com/title/<work-id>#chapter-<episode-id>` を使い、実際のナビゲーションは作品URLへ行う。行の順序はタイトルに含まれる話数や日時から再計算しない。
- **NOT VERIFIED / 権利と変種**: [公式規約](https://manga-park.com/terms) から、対象の市販作品を自動保存する許諾は確認できなかった。実素材の保存およびlive Batchは未実施とし、保存とBatchの受け入れ検証は自作素材に限定する。別形式のViewer、ログイン済み表示の変種、将来のWebチケット条件は範囲外または未検証。

## Phase 02 の開始条件

- 許可範囲はsite-localのDiscovery、AccessGuard設定とUnit/Integrationテスト。公開一覧が完全であることを確かめてからレコードを返し、Catalog書き込みはDiscoveryServiceに任せる。
- Free優先、日付のみquota、両方なしpaidを証明する。構造崩れ、連番欠落、重複、異なる作品、予期しない読み込み状態はfail closed。既存除外とpositionを完全一覧に対して再現する。
- Phase 02のmaterial diffをReviewerが確認し、BLOCKING解消後にViewerへ進む。
- 初版の実一覧照合では、作品タイトルの親階層が `.row.title.header-sp > .titleMain > .titleInfo` であることを再確認した。非Free行の空 `.free-badge` は正常に高さが0になる。
- **Live metadata PASS**: 修正後のDiscoveryのFull列挙と最終Phase 02のIncremental列挙で、セスタス230件（free 3、quota 227）を取得。作品IDと全体position 1–230を照合し、先頭 `31705:383632` と末尾 `31705:384319` を確認した。匿名CDPコンテキストで一覧だけを読み取った。
- 検証環境ではPython 3.14とPlaywright既定キャッシュのChromiumを使用。pytest一時ディレクトリは `output/mangapark_experiment/` 配下に隔離した。変更前のGUI smoke＋registryは38件成功。全体Ruffは変更前に12件（花ゆめadapterのSIM102 1件、既存Unit群のRUF100 11件）を検出。
- **Fixture PASS**: Phase 02の対象Unit / browser Integration は42件成功し、スキップなし。実際のローカルHTTP 302でリダイレクト先への送信がないことを確認。Fullで同期し、Incrementalでquota→freeになっても手動タイトル・完了状態・Artifactが残り、不完全な次回FullでSourceがunavailableにならないことを検証した。
- **Independent review PASS**: Reviewerがターゲット42件を独立再実行（スキップなし）し、対象Ruff・site README・noteの同期を確認。合成画像をローカルルートで配信し、未定義のfixture通信を遮断した修正後のdiffはBLOCKING 0。
- Phase 02のレビュー済み差分を作業ブランチ上のコミット `3820c79` に保存した。
- **Windowsテストパス**: 長い `--basetemp` で、変更前のChampioncross Batchテストが候補ディレクトリ作成時に WinError 206 になった。同じテストは `--basetemp output/mpb` で成功。この条件で始めたベースライン全体テストは中止し、Batch/ZIPを含む後続検証は短い専用の一時パスを使う。
- **登録・Batch接続前の回帰ベースライン**: 短い一時パスで、Batch/Executor/Scope/Catalog/Discoveryの既存Unit 356件、CLI/registry/GUI URL登録・Watchlist編集/Registrationの既存Unit 553件が成功。両実行とも失敗・スキップなし。

## Phase 03 の受け入れ条件

- **追加の通常操作観測**: セスタスの別のFree分割話（383635）は、1280px幅で先頭案内が表示されず、1–10が画像2枚ずつ、11が中央の画像1枚だった。11/11からArrowLeft 1回で、同じViewerのまま専用終端が表示された。先頭案内の有無は実際のDOMで判定し、全話に案内があるとは仮定しない。
- 実装初版のread-only Viewer照合は、Free行のクリック後に画面構造の検証で停止した。表示中の要素そのものに付く `.manga-page-image` / `.manga-page-html` と、通常時は隠れるツールバー内の話タイトルを、実DOMどおりに照合するよう修正する。本文の保存処理は呼び出していない。
- **追加の起動観測**: Viewerの表示直後はページカウンター要素自体が未生成の場合がある。同じViewer内で約1秒後に1/11が現れ、安定した先頭frameとの一致を確認した。起動待機を有界にし、重複や不正なカウンターは停止条件にする。
- **Live Viewer startup PASS**: 修正後のAdapterを `direct` として起動し、任意のWork keyと期待native ID `31705:383635` を渡した。セスタスの公開Free行から入場し、対象話と先頭位置（CONTENT、page 1）が一致。本文の保存処理は呼び出していない。
- **独立レビューの追加再現と修正**: クリックが待機している間にFree画像のopacityが0になると、Playwrightの表示判定では対象に残る。このfixtureでReader入口の判定差を再現し、待機中の変化をクリックのcapture phaseでも検証するよう修正した。
- **Fixture PASS**: Unit 7件、Browser Integration 12件、スキップなし。遅れて生成されるカウンター、画像切替の遅延とタイムアウト、1/1の本文、先頭案内の有無、見開きと片側、先頭復帰、画像再出現、最終見開きの終端、クリック待ち中のバッジ消失・非表示・競合・opacity変化、およびPNGの全画素一致を確認した。クリック検証追加後も実サイトの先頭識別が成功した。
- **Independent review PASS**: DiscoveryとViewerの61件を独立再実行し、スキップなし。対象Ruff成功。opacityのみが変わった場合もReaderを開かないこと、別話タイトル・時期尚早なEND・END欠落で正常終了しないことを独立fixtureで確認。BLOCKING 0。
- Phase 03のレビュー済み差分を作業ブランチ上のコミット `9fd6bad` に保存した。
- 作品一覧の再照合で、指定IDかつFreeの行が1つ確認できた場合に、その行だけを通常クリックする。Viewerのタイトルは一覧上の対象話と一意に結び付ける。作品URL・対象話のタイトル・同じViewerを確認できない場合は停止する。
- カウンターをスロットの番号として検証し、先頭の案内は本文から除く。表示中の単ページまたは右から左の見開きを順に扱う。未読込、番号の飛び、欠落、先頭案内以外の未知HTML、別話遷移、既知の終端表示がない場合は完了にしない。
- 自作fixtureで描画済み画像のPNG保存、順序、寸法、pixel equalityを確認する。市販作品の画像データ、blob URLの取得・保存、保護機能を回避する操作は検証に含めない。

## Phase 04 / 05 の事前調査

- Explorerが手動Crawl・Batch Viewer・Discovery・Site Policyの4 registry、既存の `crawler.yaml`、完全一覧previewの `PREVIEW_SITES` を接続箇所として確認。GUIのURLサイト判定はDiscoveryの `registration_hosts`、手動Watchlist入力は既存のsite欄を使用する。
- 既存のGUIは利用可能なGrant-only resourceが空のサイトでも「all」を提示し、workerで弾かれることを確認。サイトの対応resourceで実行可否を判断し、マンガPark単独および他サイトとの混在選択で意図しないGrant-only要求を作成しない設計とする。
- 話のfragment付きlocatorはCrawl targetの識別子。既存登録での所属照合では、locatorを書き換えず、Discovery keyと同じ既存Workの正規作品URLを使用する共通fallbackを検証する。

## Phase 04 の実サイトメタデータ検証

- **CLI PASS**: 専用Watchlist / Catalogを `output/mpl/` に作り、標準 `watch add` でセスタスの作品URLを登録。共通Crawler Chromeで `discover --mode full` が新規230、一覧完了を記録。 `discover --mode incremental` では既知230、新規0、一覧末尾まで照合した。
- **Batch Plan PASS**: 同じ専用Catalogの `batch plan` はdirect 3件、quota実行候補0件、quota扱いで除外227件。既存Catalogの候補順で話IDは383638、383635、383632。実サイトではReaderへ入らず、Batch実行と保存は自作素材の検証に限定した。
- **Batch fixture PASS**: 実装担当の選択実行はUnit 238件、Browser Integration 38件成功。Leadの別選択はCLI・Policy・runtime・URL resolver 454件、Batch/body Browser Integration 5件成功。いずれもスキップなし。標準実行で3ページのPNG、Manifest、ZIP、Catalog完了と再計画除外が整合し、Free失効、終端未確認、致命的403で誤完了・後続入場がないことを確認した。
- **Independent review PASS**: Unit 22件、Batch/body Browser Integration 5件成功、スキップなし。対応resourceを提供しないPolicy、4 registry、期限判定、metadata優先順位、完全なZIP・Catalog更新、失敗時保持を検証した。対象Ruffと差分チェックも成功、BLOCKING 0。
- Phase 04のレビュー済み差分を作業ブランチ上のコミット `4373da7` に保存した。

## 独立TesterのCLI E2E

- **Synthetic E2E PASS** (`4373da7`): networkを合成Playwright routeに限定し、標準CLI parserと `watch add` → Full Discovery → Batch Plan / Run → Incremental Discovery → 再計画を独立実行。専用Watchlist、Catalog、library、output、metricsは `output/mt06/` に隔離した。
- Fullで3話をfree・quota・paidに分類。初回Planはfree 1件だけ。合成のFreeバッジを消すと同じCatalog候補をskipし、Reader未入場、Item pending、Artifactなし。復元後は同候補をdirectで完了。Incrementalで追加されたfree `31705:383004` だけが次回のdirect候補となり、完了済みの `31705:383001` は保持・除外された。
- PNG全画素、3ファイルのManifest順とZIP順、ZIP CRC、Catalog ArtifactのSHA-256とサイズを照合。 `output/mt06/evidence.json`、`manifest.json`、CLIメトリクスが独立検証の証拠。権利resourceはnull、Readerに入ったのは合成無料話の成功実行1回。実サイトの保存は未実施。

## Phase 05 のGUI・登録検証

- 対応登録一覧にマンガParkを接続。作品URLの正規化、URLリストの同一作品重複、未対応URL、完全一覧Preview、取消時の無書き込み、除外付き保存、保存後のDiscovery / Planを合成Browser Integrationで検証した。
- 対応resourceのないサイトを含む選択では、GUIのGrant-only操作・キュー投入を停止する。対応済みサイトの設定が一時的に欠落した場合も明示したresourceを保持し、別のresourceへの自動変更を行わない。通常のBatch / Discoveryは同じ選択で利用できる。
- **影響範囲の回帰 PASS**: Batch / Catalog / Discovery / runtime Unit 390件、CLI / URL登録 / GUIのUnit 594件、GUI offscreen / Championcross browser Integration 86件、マンガParkのUnit / Browser Integration 82件。それぞれ失敗・スキップなし。各実行の選択範囲には一部重複がある。
- **Independent review PASS**: GUI実行入力と登録Browser Integrationを独立実行し19件成功、スキップなし。一時的なresource欠落を挟んでも明示の設定を保持し、別resourceへのフォールバックやキュー投入がないことを確認。Phase 05のexact diffはBLOCKING 0。実装担当のGUI・登録選択実行も153件成功、スキップなし。
- **Lint**: 変更ファイルのRuffと `git diff --check` は成功。 `ruff check src tests` の12件は着手前と同じ既存ファイルの診断。

## 最終確認と未検証範囲

- **独立Testerの最終GUI PASS**: offscreenでGUI実行入力全件とマンガPark登録・除外・保存ケースを再実行し、19件成功、失敗・スキップ0件。標準CLI E2Eと合わせてPhase 06の対象検証を完了した。
- 対象回帰は共通CLI・登録・GUI実行制御・Catalog・Batchと、既存Championcrossの公開一覧／登録browser testを含む。最終ツリーのfull pytestは未実施。着手時に試した全体実行は長い一時パスでWinError 206が出たため中止し、短い専用パスで対象テストを再実行した。既存のResearch test群には変更がなく、マンガParkの実サイト調査は本記録の通常操作の観測とした。
- 実サイトでは公開一覧3作品、セスタスの標準CLI Full / Incremental / Batch Plan、公開Free Viewerの通常ページ操作・終端観測、実装の先頭識別を確認した。日付なしの実row、ログイン差によるViewerの変種、実サイトの保存・Batch Runは **NOT VERIFIED**。
- Webチケットの利用可能性はユーザー確認を保持する。今後の調査事項はresourceの種類、利用条件、回復、残量と消費確認、閲覧期限、アカウント差。今回の差分は分類とdirect実行のみ。

## 取得形式の更新（2026-12-06 JST）

- 公開Viewerで観測した画像は、表示中の `img.manga-image` が参照する `blob:`。配信原本との同一性を立証できる経路は未確認。元バイトの読取は行わず、表示中の画像を `naturalWidth` × `naturalHeight` の等倍でCanvasへコピーする既存経路を使用した。
- 新規出力は、寸法と全RGBA画素の復号照合を通った可逆WebP（VP8L）を優先する。見開き内で一部の照合に失敗した場合やエンコード予算超過時は、その見開きの画素をすべてPNGで保持する。汎用スクリーンショットへのfallbackは無効。
- マンガParkのUnit / Browser Integration 84件、Packaging Unit 26件が成功し、スキップなし。合成素材でWebPの画素一致、片側の不一致で見開き全体がPNGになること、ManifestとBatch ZIPの形式・画素一致を検証。Packagingの長いタイトルのテストは短い専用一時パスで再実行した。対象Ruffと差分チェックは成功。全体Ruffは既存12件。実サイトの画像保存と配信原本との照合は未検証。

## 配信原画像の調査（2026-12-06 JST）

- 共通Crawler Chromeの匿名コンテキストで、セスタス `31705:383635` と比較作品 `109513:821848` の公開Freeを通常の入口から開き、先頭と1回のページ送りを観測した。本文の `img.manga-image` の `currentSrc` はすべて `blob:`。表示画像の自然寸法はそれぞれ 960×1365、960×1378。
- 同一originのXHRに `application/octet-stream` のHTTP 200を観測した。セスタスは入場5件・ページ送り2件、比較作品は入場4件・ページ送り2件。観測したレスポンスに、表示中の本文画像へURLで一対一に対応するものはなかった。Viewer入場中に観測した画像MIMEのSVGは本文外のDOM画像に対応した。
- `application/octet-stream` は中身の画像形式を特定しないため、配信JPEGか、スクランブルの有無や境界、配信原本とBlobの同一性はいずれも未確認。通常操作の際にブラウザが受け取るヘッダーとDOMだけを確認し、レスポンスやBlobの本文は取得・保存していない。
- はなゆめ＋と共通するのは、等倍の復号済み画素を可逆WebP（VP8L）にし、全RGBA画素の一致を検証する点。はなゆめ＋は描画元Canvasを由来まで照合し、マンガParkは表示中の完成済み画像要素を入力にする。原本の取得経路は今回の証拠から追加していない。

### ヘッダーと表示構造の再確認

- セスタス `31705:383635` の先頭見開きと次の見開きで、4パネルとも本文要素の中は単一の `img` で、本文要素内にCanvasや複数画像のタイルはなかった。各画像の `naturalWidth` × `naturalHeight` は960×1365、表示枠は約598×850 CSS px。画像は枠全体に一致し、画像自身に変形、本文要素と画像にマスク・クリップ・フィルターは観測しなかった。本文要素の変換は正のスケールと平行移動だった。
- 通常の入場／ページ送りで観測した同一originの `application/octet-stream` 7レスポンスに `Content-Disposition` と `Content-Range` はなく、本文 `img` へ直接対応するHTTPレスポンスもなかった。画像バイト、Viewer内部の復号・組立て処理は調査していない。描画後DOMの構造だけから、配信時のJPEG/WebP、スクランブルの有無、タイル境界は判定できない。
- 現行の可逆WebPは、Viewerが描画に使う完成済み `img` を960×1365の自然寸法で読み出した画素を基準にする。配信元や組立て前の元データまで追跡・照合済みという意味での source-native provenance は未確認。追加の実装変更はなし。

### 表示用Blobの形式と960×1365出力の追加確認

- セスタス `31705:383635` の先頭見開きと次の見開きで、表示中の同一origin `blob:` を参照する4枚がすべて自然寸法960×1365であることを再確認した。Blobの `Content-Type` だけを確認するブラウザ内の操作は4枚とも `TypeError` になった。先頭パネルの追加診断では該当URLのResource TimingもCSP違反イベントも観測できず、失敗理由と表示用BlobのMIMEは未特定。Blob本文の読み出しや画像保存は行っていない。配信原本への対応、配信形式、配信時のスクランブルとタイル境界は引き続き未検証。
- 実測と同じ960×1365の合成画像2枚を使い、外部通信を遮断したChromiumで現行のRunnerとAdapterを実行した。ENDまで到達し、両ファイルが960×1365の可逆WebP（VP8L）で、Manifestの寸法とMIMEも一致した。出力を再デコードして全RGBA画素が合成元と一致した。市販作品の実ファイル保存は未検証のまま。製品コードの変更はない。

### 初回読み込みとデコーダーによる表示形式の確認

- セスタス `31705:383635` を匿名で通常閲覧し、先頭と次の見開きに表示された4枚の `currentSrc` を、Chromeが画像を最初に読み込んだ際の `Network.responseReceived` に照合した。4枚とも自然寸法960×1365で、表示用Blobの `Content-Type` と `mimeType` はいずれも `application/octet-stream`。既知のSVGを使った合成対照では同じ観測で `image/svg+xml` が得られた。
- 汎用MIMEを付けた合成JPEG・WebP・PNGをChromiumで描画し、`PaintImage` 内の `Draw LazyPixelRef` と、同一プロセスの同じ画像識別子を持つ `Decode LazyPixelRef` 内の `Decode Image` を結び付けることで、形式を区別できることを確認した。実サイトの追加診断では他タブの記録を含めないよう一時プロファイルのChromeにCDP接続した。4枚それぞれの `currentSrc` から対応する描画とデコードを一意に照合し、4枚とも `imageType=JPEG` を確認した。照合結果だけを記録し、画像の本文やトレースファイルは保存していない。
- 確認したJPEGはブラウザに表示された完成画像の形式。HTTP配信時の形式、配信原本と表示用Blobのバイト同一性、スクランブルの有無とタイル境界、完成JPEGの保存経路は未確認。製品コードと既存の可逆WebP出力は今回変更していない。

### タイル境界の追加確認

- Chromiumの `PaintImage` に記録される描画元矩形を、実測と同じ960×1365の合成JPEGで検証した。全体を描画する場合は960×1365、正方形の枠に `object-fit: cover` で切り抜く場合は960×約958と記録され、元画像全体の描画と部分描画を区別できた。
- セスタス `31705:383635` の先頭と次の見開きで、4パネルすべてが各1つの `img` と各1つの描画ノードを持ち、Canvasは0。表示用Blobごとの描画元矩形は全件960×1365だった。一時プロファイルのChromeにCDP接続し、画像の本文やトレースファイルは保存していない。
- 観測した4枚の描画段階に、画像を部分矩形で描くタイル境界は見つからなかった。表示用JPEGができる前の処理はこの観測から判定できず、配信時のタイル構成、境界座標、8pxや16pxへの整列、スクランブルの有無は未確認。マンガParkと白泉社の公開資料からもこれらの技術仕様は確認できなかった。製品コードは変更していない。

### 表示用JPEGを再圧縮せず取得できる条件の確認

- 自作の960×1365 JPEGを `application/octet-stream` のBlobで表示する隔離・オフラインの検証を行った。有効中のURLから読んだデータはSHA-256が元JPEGと一致した。URLの明示的な無効化後は画像が表示されたままでもURLへの再アクセスが `TypeError` になる一方、Chromiumが初回画像読み込みを記録したデータとはバイト単位で一致した。
- 初回画像読み込みだけを行う独立試行でも、別々の960×1365の自作JPEG4枚（合計6,171,414バイト）すべてについて無効化後に記録から得たバイト列が元JPEGと一致した。Canvasへの描画や画像の再エンコードは使っていない。マンガParkでは初回の画像読み込みイベントと表示中の `img` の対応まで確認済みだが、実サイトでの画像本文の取得・保存は未検証。先行調査の `TypeError` の原因がBlob URLの無効化かどうかも未確定。製品コードの変更はない。
- 閲覧用の具体例として、マンガParkのオフラインViewer fixtureに自作テストチャートを表示し、初回の画像読み込みで渡されたJPEGをローカルの `output/mangapark-jpeg-example/viewer-display.jpg` に保存した。960×1365、154,394バイトで、入力JPEGとバイト単位で一致した。`output/` はGit管理外。実サイト素材は使用していない。

### 可逆WebP変更のマージ前確認

- マンガParkのUnit・Browser IntegrationとPackaging Unitを再実行し、110件が成功した（スキップなし）。対象Ruffと差分チェックも成功した。自作素材で画素一致、見開き単位のPNGフォールバック、Batch ZIPとManifestの整合を確認した。実サイトの画像保存は未検証。
- 独立レビューはBLOCKING 0。対象53ケースを確認した。Windowsの長いパスで失敗した既存のPackagingテスト1件は短い一時パスで再実行し成功した。合成素材でタイムアウト後にエンコーダーが再起動しないこと、エンコーダー例外と出力上限超過で見開き全体がPNGに戻ることも確認した。
