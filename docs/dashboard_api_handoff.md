# 前後端整合接縫 v0.6
2026-12-13｜提案，待 Jacky / Jimmy 確認。前端凍結 commit a48822a，資料基線 a78a547。

## 已有能力
Jimmy 的 main/company_api.py 已提供 GET /companies、/companies/{tax_id}、/companies/{tax_id}/factories、/companies/{tax_id}/monthly-revenue。現行程式讀 JSON/CSV，並非 DB。測試環境可設定 COMPANY_DATA_DIR 指向 data/processed。前端 index.html 的 readApiSnapshot 已以模擬 JSON 測試，尚未啟用；共同主檔及公告仍讀固定 CSV。

## 待交付
| 負責 | 交付 | 驗收 |
|---|---|---|
| Jacky | PostgreSQL 連線方式、五表 schema、ETL 匯入、雲端備份與還原證據 | 五表筆數與主外鍵核對；可重現備份還原 |
| Jimmy | HTTPS API base URL、OpenAPI、CORS、DB 查詢層 | 允許 https://tiyi8963.github.io；JSON 與狀態碼實測；不得暴露 DB 密碼 |
| Jimmy / Steven | 主檔與公告端點契約 | 建議 GET /company-master 及 /companies/{tax_id}/announcements，名稱待確認 |
| Steven | 切換資料 provider、正式 API 回歸驗收 | 來源標示、失敗提示、與同版本 CSV 對帳 |

## 欄位與限制
統編、股票代碼皆字串；日期 YYYY-MM-DD，月份 YYYY-MM；營收 TWD，成長率為百分點；null 不得改成數字 0。營收鍵為統編＋月份＋口徑；工廠登記編號及公告 source_record_id 唯一；工廠 operator 統編須與研究公司相符。營收口徑 consolidated/individual/unknown；unknown 不做跨企業比較。保留來源欄位。主檔研究分類、理由及網址目前空白，不得補造。

## 切換門檻
先使用固定快照 15/15/34/879/1583 筆對帳；目前 adapter 嚴格要求該版本筆數，未來更新須同步調整版本與驗收清單，不能直接當即時服務。現有 adapter 對 15 家各發兩次請求加公司清單，正式版可由團隊協議批次端點降低負載。不得在未驗證前默默混合新舊快照。API 失敗須明確標示，CSV 展示保留為獨立備援，不宣稱雲端容錯已完成。正式主機 URL、DB、CORS、完整 API 與備份證據均待提供。