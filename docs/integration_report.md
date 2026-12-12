# 三人資料整合基線｜2026-12-13

保留三人原始分支與提交歷史；整合交換檔使用既有 Git blob，不重寫 CSV。資料筆數依先前交付驗收：共同主檔 15、工廠 34、商工 15、營收 879、重大訊息 1583。尚須執行整合測試。

- Jacky: 83e28e0fc9a5271ec9251bd4fa7bf7e36b65150d（工廠）
- Jimmy: 649114facedd6cb7c58c0d3b6227104615f60d6d（商工）
- Steven: a43744f55239fe5184f7540dd74c3a5f614475d5（MOPS）

原始檔案與程式保留；根 README 沿用 Jacky 的說明，根 requirements 採 Jimmy 版本（已包含 Jacky 的 pandas pin），Steven 保留獨立 requirements。API 原本預設 data/，本階段可透過 COMPANY_DATA_DIR 指向 data/processed；尚未實測。共同主檔三個研究分類/佐證欄尚待補，701 筆營收口徑 unknown，不得當作已確認同口徑比較。正式主機、PostgreSQL、備援、Dashboard 均未驗收。
