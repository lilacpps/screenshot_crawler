# 書籍ファイル命名規則

## 1. 目的

漫画・小説・技術書・雑誌などの電子書籍について、ファイル名を統一し、一覧表示・検索・並び替え・将来の自動処理をしやすくする。

基本方針は以下とする。

- 通常のファイル名はタイトルを先頭にする
- Crawlerの`output/Books/<genre>/<title>/`配下のZIPは、正規化後タイトルが
  50文字未満ならZIP filenameにもタイトルを含め、50文字以上ならタイトルを
  directoryだけで表す
- 区切り文字は半角ハイフン `-`
- ハイフンの前後に空白を入れない
- 巻数・話数など、並び順に関係する情報をタイトルの直後に置く
- 存在しない項目は省略する
- ジャンルはファイル名に含めず、フォルダで分類する
- 通常ケースを優先し、特殊なケースのために命名を過度に複雑化しない

---

## 2. 基本形式

```text
タイトル-順序情報-作者名-版情報.ext
```

すべての項目を必須とはしない。

必要な情報だけを、以下の順番で記載する。

```text
タイトル
↓
巻数・話数・年月・号数など
↓
作者名
↓
版情報
```

### 例

```text
第01巻-原泰久.zip
容疑者Xの献身-東野圭吾.epub
達人プログラマー-DavidThomas・AndrewHunt-第2版.epub
SoftwareDesign-2026-09.pdf
```

---

## 3. 漫画

基本形式：

```text
作品名-第01巻-作者名.ext
```

例：

```text
第01巻-原泰久.zip
第02巻-原泰久.zip
第10巻-原泰久.zip
```

### 巻数

巻数は原則として **2桁のゼロ埋め** とする。

```text
第01巻
第02巻
第09巻
第10巻
第99巻
```

100巻未満の作品では、2桁表記を標準とする。

### 100巻以上の作品

100巻以上存在する作品では、その作品に限って **3桁のゼロ埋め** に統一する。

```text
第001巻
第002巻
第099巻
第100巻
```

連載途中で100巻に到達した場合は、その時点で既存巻も含めて3桁表記へ一括変更する。

```text
変更前
第01巻-作者名.zip
第99巻-作者名.zip

変更後
第001巻-作者名.zip
第099巻-作者名.zip
第100巻-作者名.zip
```

同一作品内で2桁表記と3桁表記を混在させない。

### Manga ONEなど話数単位の配信

話単位で配信される漫画は、巻数ではなく話数を順序情報にする。
話数は2桁以上のゼロ埋めとし、前編・後編は別ファイルとして保持する。

```text
第01話.zip
第01話-前編.zip
第01話-後編.zip
第10話.zip
第100話.zip
```

前編・後編の統合、および話数から巻数への変換は後工程で行う。配信元から
前編・後編の情報が取得できない場合は、話数だけを付ける。

---

## 4. 小説

### 単巻作品

```text
作品名-作者名.ext
```

例：

```text
容疑者Xの献身-東野圭吾.epub
吾輩は猫である-夏目漱石.epub
```

### シリーズ作品

```text
作品名-第01巻-作者名.ext
```

例：

```text
銀河英雄伝説-第01巻-田中芳樹.epub
銀河英雄伝説-第02巻-田中芳樹.epub
```

巻数表記は漫画と同じルールを使用する。

---

## 5. 技術書・実用書

基本形式：

```text
書名-作者名.ext
```

版がある場合：

```text
書名-作者名-第2版.ext
```

例：

```text
達人プログラマー-DavidThomas・AndrewHunt-第2版.epub
EffectiveJava-JoshuaBloch-第3版.pdf
```

複数著者の場合は `・` で区切る。

```text
書名-山田太郎・鈴木一郎.pdf
```

著者が非常に多い場合は、必要に応じて代表著者のみとする。

---

## 6. 雑誌

雑誌は巻数ではなく発行年月を基本とする。

```text
雑誌名-YYYY-MM.ext
```

例：

```text
SoftwareDesign-2026-01.pdf
SoftwareDesign-2026-02.pdf
SoftwareDesign-2026-09.pdf
```

号数も必要な場合：

```text
雑誌名-YYYY-MM-No.001.ext
```

例：

```text
SoftwareDesign-2026-09-No.485.pdf
```

年月を `YYYY-MM` とすることで、年月順に自然に並ぶようにする。

---

## 7. 完全版・新装版など

通常とは異なるシリーズや形態であることを明確にしたい場合は、タイトル直後に角括弧 `[]` で記載する。

```text
作品名[完全版]-第01巻-作者名.ext
作品名[新装版]-第01巻-作者名.ext
```

例：

```text
AKIRA[フルカラー版]-第01巻-大友克洋.zip
SLAMDUNK[新装再編版]-第01巻-井上雄彦.zip
```

使用例：

```text
[完全版]
[新装版]
[新装再編版]
[文庫版]
[フルカラー版]
[青空文庫]
```

同じ作品の別バージョンを区別する必要がない場合は付けなくてよい。

---

## 8. 作者名

日本人名は原則として空白を入れない。

```text
原泰久
東野圭吾
夏目漱石
```

外国人名についても、ファイル名上では原則として空白を省略する。

```text
JoshuaBloch
DavidThomas
```

複数著者の場合は `・` で区切る。

```text
DavidThomas・AndrewHunt
```

---

## 9. フォルダ構成

ジャンルはファイル名には入れず、フォルダ側で分類する。

例：

```text
Books/
├─漫画/
├─小説/
├─技術書/
└─雑誌/
```

必要に応じて、さらに作品単位・作者単位のフォルダを作ってよい。

例：

```text
漫画/
└─キングダム/
   ├─キングダム-第01巻-原泰久.zip
   ├─キングダム-第02巻-原泰久.zip
   └─キングダム-第03巻-原泰久.zip
```

フォルダ構成にかかわらず、ファイル名自体は本規則に従う。

CrawlerのZIPは、Windows上のパス長を抑えるため、正規化・サニタイズ後の
タイトル長で形式を切り替える。50文字ちょうどは省略対象とする。

```text
短いタイトル: 作品名-第01話-作者.zip
長いタイトル: 103-第９５話-業務用餅六志麻あさｋｉｓｕｉ.zip
```

Completion status JSONもZIPと同じstemを使うが、Work間の衝突を避けるため、
`output/crawl-status/<genre>/<title>/<stem>.json` に保存する。既存のstatus JSONは自動移行しない。

---

## 10. 使用しない文字

Windows等で問題になりやすいため、以下の文字はファイル名では使用しない。

```text
\ / : * ? " < > |
```

書名にこれらが含まれる場合は、安全な文字に置換または省略する。

例：

```text
A/Bテスト
↓
A・Bテスト
```

---

## 11. 基本ルールまとめ

命名順序：

```text
タイトル-順序情報-作者名-版情報.ext
```

代表例：

```text
キングダム-第01巻-原泰久.zip
容疑者Xの献身-東野圭吾.epub
銀河英雄伝説-第01巻-田中芳樹.epub
EffectiveJava-JoshuaBloch-第3版.pdf
SoftwareDesign-2026-09.pdf
SLAMDUNK[新装再編版]-第01巻-井上雄彦.zip
```

原則：

- タイトルを先頭にする
- 区切りは半角ハイフン `-`
- ハイフン前後に空白を入れない
- 巻数は原則2桁ゼロ埋め
- 話数は原則2桁ゼロ埋め。前編・後編は話数の後ろに付ける
- 100巻以上の作品のみ、その作品全体を3桁ゼロ埋めに統一する
- 同一作品内で2桁と3桁を混在させない
- 雑誌年月は `YYYY-MM`
- 特殊版は `[ ]`
- 作者名には原則空白を入れない
- ジャンルはフォルダで管理する
- ファイル名として使用できない文字は置換する

## 12. Catalog work-key横断の連番

CrawlerのZIPでは、Watchlistの同じ`work_key`に複数key/siteを明示した場合、
すべてのkeyに正の整数`archive_order`を指定すると、ZIP prefixをwork-wideに
連結する。まず`archive_order`昇順、各key内はそのsiteの`display_position`昇順で、
取得担当Sourceへ001から序数を割り当てる。これは作品内容の話数・巻数換算ではない。

担当範囲内ならpending/completed/skipped/external、無料/有償、available/unavailable
を問わず番号を予約する。`discovery_scope`で担当外となり`acquisition_enabled=0`
のSourceは採番しない。したがってゼブラックが100話を担当し、後続をBookWalkerが
2巻担当する場合は001〜100、101〜102になる。担当内のMagapoke有償話は後続の
予約番号を保持し、担当外の有償話は番号を消費しない。`enabled: false`はDiscoveryの
実行設定であり、担当範囲や番号を変えない。

For an interleaved replacement Work, optional `archive_segments` replaces
archive_order on every key. Each segment has a globally unique positive order
and optional oldest-first inclusive start_external_id/end_external_id, resolved
inside its own site/key. Segments concatenate by order and enabled Sources by
display_position; every enabled Source must be placed once. Missing/disabled
anchors, unknown/duplicate positions, overlap or unplaced rows fail closed even
for provisional numbering. Empty segment lists permit fully excluded keys.
Existing ZIPs are not renamed by editing or Full; use audit/renumber separately.

When every key omits both `archive_order` and `archive_segments`, existing site-local naming is retained.
Partial or duplicate ordering configuration fails closed. Legacy provisional
numbering keeps its deterministic fallback for unknown positions; segment mode
requires resolved placement. There is no global scope-sync/fresh-Full gate.
Batch uses the current pure naming plan for new candidates. Existing ZIP
stems, historical status mismatches, and ambiguous old Artifact records are inspected
only by the read-only `scripts/check_archives.py` command. Batch does not traverse
historical ZIP/status files at planning, execution, or replanning. The candidate ZIP
must be absent. A status sidecar is normally also required to be absent; Batch may reuse
only a completed sidecar whose normalized `archive_path` is the exact candidate ZIP,
whose page count is valid, and whose same-Source history is proven. A structured
`source_output_dir` must match the candidate site/Item/Source and at least one successful
CrawlRun at its encoded timestamp must have a ZIP Artifact for that Item. Other old
locator aliases or additional same-Source runs do not invalidate this structured proof.
A tokenless legacy sidecar requires unambiguous same-Item/Source filesystem Artifact
references at that path, each backed by a successful run; non-filesystem references
are not used as local-path proof, but do not invalidate otherwise complete filesystem
evidence. Explicit foreign/malformed tokens, missing run ownership, unreadable state,
and ambiguity stay hard failures. Candidate output state is checked before site access and again immediately
before packaging. A proven stale sidecar is refreshed as part of successful packaging;
crawl or pre-package failure preserves its old bytes. If packaging has generated the
new ZIP/status pair but subsequent hashing or Catalog finalization fails, the new pair
remains for inspection; Batch does not restore the stale status over it. Grant-only and resolver passes
create no ZIP/status output and skip occupancy checks; a later normal capture replan
restores them. The explicit audit does not modify old files, Artifact locators, or
Item status; a successful new acquisition still finalizes normally.
Use `python scripts/check_archives.py --work-key my-work --json` to inspect historical
names/statuses explicitly (`--site` selects complete Works across sites; `--all` scans
all Works). Catalog and Watchlist must exist; managed Work scope must be synchronized.
The audit makes no changes and exits 0 when clean, 1 for findings/errors, 2 for selector
usage errors. Use the separate strict renumber workflow when you choose to
align historical archives and Catalog metadata with current numbering.

既存workの変更後に明示renumberする例:

```powershell
python scripts/renumber_archives.py --watchlist watchlist.yaml --catalog catalog.sqlite --work-key my-work --status-dir output/crawl-status --dry-run --json
python scripts/renumber_archives.py --watchlist watchlist.yaml --catalog catalog.sqlite --work-key my-work --status-dir output/crawl-status --apply --json
```

Managed workは全site一括で検証し、`--site`による部分適用を拒否する。dry-runは
JSON一文書でold/new、除外ZIP、blocker、summaryを返す。Apply前に対象ZIPのCatalog
SHA-256/size、status JSON、filename/path collision、全Catalog Artifact locator aliasを
照合する。担当外ZIPを削除・上書きしない。ApplyはZIP、status sidecar、Artifact
locatorを一緒に更新し、途中失敗のrollback状態を検証する。状態を確定できなければ
復旧情報を出して停止する。

未同期の取得範囲は、先に`watch scope-sync --dry-run --json`で確認し、明示的な
`--apply --json`で同期する。新しいscope / URL / listing orderのFull証拠がない場合は
同期もBatchも許可されない。migration、scope sync、renumberはそれぞれ専用copyで
検証し、運用環境へ順に適用する前に個別backupを取る。詳細は
[`runbooks/work-key-archive-order/README.md`](../runbooks/work-key-archive-order/README.md)。
## 作品終了処理の完成品

既定の出力構成は `output/Books-finalized/<genre>/<title>/`。作品フォルダと
ZIP名には通常の書籍命名を適用する。第1巻は `第01巻`、第100巻が確認できる
作品では第1巻を `第001巻` とする。取得順prefixを外し、確定した物理巻番号、
作者、長タイトル時の作品名省略規則を適用する。別WorkやWindows正規化で
同名となる既存フォルダとの衝突はエラーになる。

統合巻の既存画像拡張子を保持し、ZIP内は `page-0001.ext` から通し番号を
付ける。既存巻ZIPはバイト列を保持してコピーする。管理記録は
`output/management/finalization/` に保存する。
