# Stage 00 — 現行契約・素材利用条件の確認

開始点: ../README.md、main の最新HEAD、既存 work-finalization-volume-builder / completion の実装済み契約。LeadがHEADと調査対象をPROGRESSに記録。Explorer/Reviewerはread-only、production writerはImplementerのみ。

## 作業
- maintenance/volume_builder のinventory/planner/export/storage、gui/work_finalization.py と巻コンパイル画面、終了確定・cleanupのmanifest/receipt検証、job lock/admission/deletion gate、既存設定パスを実コードとテストから確認する。旧runbookのファイル名やschemaを現行と仮定しない。
- BookWalkerのシリーズ一覧・商品識別・reader分類、通常crawlのmax_pages/END/NEXT_CONTENTの意味、共有CDPとアクセス制御を確認。既存series previewは掲載順の位置情報であって実巻番号とは限らない。metadataだけで安全な対応付けができるかを調査。
- BOOK☆WALKERの通常試し読みについて、閲覧可能性と画像のローカル保存・再利用の許諾を区別し、公式利用条件と明示的な権限を確認して根拠・確認日・対象範囲を記録する。DRM/アクセス制御回避、非公開データ取得、保存制限回避、購入/まる読み/会員特典/チケット等は対象外。許諾が確認できなければ自動取得はBLOCKED、許諾済みローカル素材の取り込み経路で他Stageを進める。推測で許可扱いしない。
- 人工画像または許諾済み素材で、本編先頭1～3枚と巻頭候補の照合を試す。余白/欄外文字差・白紙・似たページ・解像度差を観察。単ページ保存を前提とし見開き分割は不要。
- 10枚上限と通常のmax_pages guardを混同しない独立した素材準備の終了状態、既存の安全装置を維持する方法、manifest互換性・既存出力置換の承認/復旧契約を確定する。

## Exit / Tests
現行API・変更ファイル候補・ロック順・状態遷移・素材利用根拠・未検証事項をPROGRESSへ記録し独立review BLOCKING-0。許諾未確認の経路は未実装/無効のまま残す。既存のテスト分類と次Stageのfixture設計を確定。コード変更なしでもよい。
