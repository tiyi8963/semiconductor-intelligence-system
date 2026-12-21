# Dashboard v0.7 前後端交接與本機驗收

2026-12-21｜Steven｜feat/dashboard 工作區，基於 81551e2。Jimmy backend 3f4fd45，正式資料 a78a547de2d88af0f35ebdeccbd5f705bd52d6c8。

| 資料 | 本機整合來源 | CSV 模式相對 data/ 的檔案 | 筆數 |
|---|---|---|---:|
| 共同主檔 | CSV | company_master.csv | 15 |
| 商工 | GET /companies | processed/companies.csv | 15 |
| 工廠 | GET /companies/{tax_id}/factories | processed/factories.csv | 34 |
| 月營收 | GET /companies/{tax_id}/monthly-revenue | processed/monthly_revenue.csv | 879 |
| 重大訊息 | GET /companies/{tax_id}/announcements | processed/announcements.csv | 1583 |

後端商工來源是 companies.json。一次完整載入為 1 份主檔與 46 次 API GET。公司清單已有詳細欄位，無須再發 15 次單筆查詢。各明細按統編核對。統編及股票代碼維持八位、四位字串。工廠登記編號、營收統編＋月份＋口徑、公告 source_record_id 分別作鍵，絕不補造 announcement_id。TWD 元及百分點以原值讀取，圖表換算億元。日期 YYYY-MM-DD、月份 YYYY-MM。保留 null，不補零。unknown 僅供單企業查看。

## 版本及來源

本機 8766 由 local_preview.py 在回環位址提供 /api，僅轉送指定 GET 至 127.0.0.1:8000。/snapshot/ 僅開放上表五檔。代理動態供應本機 config.js。獨立靜態版本以 dashboard/config.js 為設定來源，預設 GitHub Raw 固定版本 CSV。正式環境只需提供 index.html、adapter.js、config.js。取得正式 HTTPS API 後設定 apiBase，再驗證該網域的 CORS 與回應。不得將測試代理部署到 GCP。

adapter.js 將欄位按名稱排序、空值對應 CSV 空欄、正規化換行、依列排序後核對 SHA-256。校驗不改寫原始資料。任一資料集不符就停止顯示並提示，不會混用舊結果。更換資料版本前須先驗收五表、更新路徑、筆數、摘要與日期範圍並重跑測試。僅適用固定資料版本。

## 實測

- Python 三項測試通過。另以獨立代理連到未監聽的本機埠，確認上游不可用時回傳 HTTP 502。重跑原五表各五項檢查，五表摘要相符。46 組直接 API 與代理回應位元組相同，四表 2511 筆逐欄一致。商工、工廠、月營收與公告 null 各 45、160、2582、4725。共同主檔另計 15 筆。
- Edge 46 項通過（原 29 項及新增 17 項）。兩模式五頁分析內容、企業明細、公告搜尋與分頁、近一年、月增率及未確認口徑限制通過。46 條實際 API 路徑，CSV 切換未新增 API 請求。178 筆合併、701 筆 unknown。8765 GitHub CSV 另在 Edge 確認 v0.7、資料就緒及四項 KPI。
- 負向測試使用實際回應副本移除或重複資料、改變統編型態，另讀取 HTML 檢查非 JSON、將測試期限設為 0 驗證逾時。改指無服務埠後隱藏舊結果、保持 API 選項，重試成功。另啟同版 FastAPI 於 18765，暫時代理在實例停止前後分別回傳 200、502。關閉測試連線時有一次 Windows 10054，兩個回應均已收到。
- 初測發現隱藏企業明細殘留及舊靜態服務間歇性重設。已清除隱藏明細，兩個前端入口改用持續連線。未進行長時間壓力測試。

## 提交前 P1 複驗

首次成功載入後，企業選取不再依賴載入中的資料物件。失敗重試保留志聖與弘塑兩家（工廠 4、營收 120、公告 361），清空選取後快速連切仍維持空集合。延遲已取得的 CSV 回應，確認較新的 API 結果不被覆寫。主檔相容性以選取集合與新統編交集測試，不修改正式快照。

兩模式均核對 15 家明細名稱與統編、志聖 2026-10 營收 10.13 億元、月增 7.21%、年增 80.68%，以及董事會搜尋 924 則與首批 40 則內容。每家三類明細路徑逐一確認。重現步驟見 [前端 README](../dashboard/README.md)。

## 待交付

- Jimmy 確認正式 HTTPS URL、允許開發與正式前端來源的 CORS、共同主檔 /company-master 及研究欄位可空規則。此版回應仍缺 Allow-Origin，主檔 404。保留 API 的識別碼、金額精度、成長率與 null 契約。
- Jacky 提供 PostgreSQL 五表版本、匯入與主外鍵對帳、備份還原證據，和 Jimmy 核對 DB 查詢結果。
- Steven 待契約到位後移除主檔 CSV 依賴並重跑直接跨來源驗收。尚未進行 GCP、正式 CORS 或資料庫整合驗收。
