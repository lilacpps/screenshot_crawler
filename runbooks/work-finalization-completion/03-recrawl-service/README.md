# Phase 3 — prepare_recrawl 共通Service
開始: Phase 0のポリシー/CLI監査、Phase 1のarchive gate、Phase 2のinventory。Implementerが最小抽出、Reviewerが品質判定と互換性を確認。

- scripts/prepare_recrawl.py の検査/準備処理を maintenance/recrawl.py 等へ抽出し、CLIを薄い入口として残す。--workのtitle指定・--site/--item-id/--force/--ignore-missing等は安全性に反しない範囲で維持。--work-key追加、曖昧なtitleの変更操作は拒否、watchlist/catalog組の明示。既存テストの期待変更は仕様差を説明。
- read-only scanはwork_key/Item/Sourceの対象を固定。取得担当内completedの現役成功ZIPだけを品質判定。pending等は取得状況へ、担当外/archivedは除外。複数現役候補、外部coverage、共有path、所有不明、履歴だけ、Artifactなしを曖昧/欠損として報告し、自動変更しない。判定ポリシーがなくても構造/存在検査は可能な範囲で実施。
- PREFERRED_ONLY/FALLBACK_INCLUDED/UNEXPECTED_FORMAT/BROKEN/MISSING/AMBIGUOUS_ARTIFACTを維持。未対応policyをUNKNOWNとして明示。site別正常形式/例外を現行code/note/テストで確認し、根拠のあるものだけ追加。JPEGのみを普遍的な正解にしない。形式別枚数・総ページ数・根拠・実測SHA-256・policy revisionを返す。ZIP CRC/安全member、既存ページ情報との整合を確認。情報不足を成功にしない。
- scanはDB/Watchlist/ZIPを変更しない。applyはPhase 4の共通安全契約へ接続。CLIで既存applyが安全でなくなる中間状態を残さず、必要ならPhase 3–4を同一リリースで提供する。
受入/テスト: 既存prepare_recrawl unit、site別例外、混合拡張子、unknown、broken/missing/ambiguity、scope/archived、同名別Work、--force、--ignore-missing、読み取り専用不変。BLOCKING-0でPhase 4へ。
