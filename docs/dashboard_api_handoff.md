# Dashboard v0.8 前後端交接與 Cloud Run 驗收

Steven（成員 C）｜[正式展示](https://tiyi8963.github.io/semiconductor-intelligence-system/dashboard/) · [CSV 備援](https://tiyi8963.github.io/semiconductor-intelligence-system/dashboard/?mode=csv) · [發表與異常應對](../dashboard/USER_GUIDE.md)

## 最終整合驗收｜2026-12-25

PR #2、#5 已合併至 main，#4 先合併至 backend，再整合至 [main 137ba83](https://github.com/tiyi8963/semiconductor-intelligence-system/commit/137ba83bb93ae751145e7fe608c8a70b44c127e4)。Pages 仍從 `feat/dashboard` 根目錄發布 `9a7178a`。兩版 dashboard 目錄的 Git Tree ID 相同，main 的 data 也與 `a78a547` 一致。發表期間保留現有分支與來源。

| 驗收環境 | 結果 |
|---|---|
| main 隔離副本，files 模式 | 後端及限流 24/24、匯入離線 14/14、Edge 代理 64/64。未重跑正式資料庫測試。 |
| Dashboard Python | 首輪 3/4，本機上游離線案例後續單項複驗通過。首輪合計 105/106。 |
| 正式 Pages，全新 Edge，無本機服務 | 單次 API 載入，47 個不同 Cloud Run HTTPS GET 全部 200，CORS 正常。五頁、企業切換、近一年、圖表、公告搜尋與分頁通過。 |
| 同頁手動切換 CSV | GitHub Raw 五檔通過校驗，四項 KPI 一致，API 請求總數仍為 47。 |

**離線案例追蹤**　`test_unavailable_upstream` 首輪及第一次單獨複驗均遇到 `WinError 10054`（連線重設）。後續 curl 在上游未啟動時取得預期的 `502 FastAPI unavailable`，再次單獨執行通過。根因未定，建議另機或 CI 複查。正式網站直接連 Cloud Run，未經這個本機代理。

**正式資料**　主檔 15、商工 15、工廠 34、月營收 879、公告 1,583，共 2,526 筆，逐欄對帳零差異，保留 7,557 個 null。營收中 178 筆為合併、701 筆為 unknown（79.75%）。未確認口徑只供單一企業觀察，不納入跨企業合併比較。公司總營收不能代表設備營收或市占率。

**備援證據**　[Jimmy 的演練紀錄（3d37233）](https://github.com/tiyi8963/semiconductor-intelligence-system/blob/3d37233/README_backend.md#備援演練結果) 記載 IAM 連線、備援五表唯讀與 2,526 筆還原筆數、六個 GET、手動切換 Cloud Run 流量、日誌確認及切回主庫。本次前端只驗證當時正式 API 與 CSV 展示，未驗證切換期間的五頁連續性、跨版本請求、真實故障、自動轉移、RTO、RPO 或零停機。

**證據保管**　兩包均在專案外。發表採用 `Dashboard-main-137ba83.zip`，內含 01–05 正式 API 五頁、06 CSV、network.csv、operations.json、reconciliation.csv 及 README.md。早期 `Dashboard-v08-review-9a7178a.zip` 保留分析與來源索引，其中 02–06 使用 CSV。兩包各有六張 1600 × 1100 截圖。

## 資料契約與歷史驗收

早期前端基準 `f631fe9`，固定資料 `a78a547de2d88af0f35ebdeccbd5f705bd52d6c8`。

| 資料 | 本機整合來源 | CSV 模式相對 data/ 的檔案 | 筆數 |
|---|---|---|---:|
| 共同主檔 | GET /company-master | company_master.csv | 15 |
| 商工 | GET /companies | processed/companies.csv | 15 |
| 工廠 | GET /companies/{tax_id}/factories | processed/factories.csv | 34 |
| 月營收 | GET /companies/{tax_id}/monthly-revenue | processed/monthly_revenue.csv | 879 |
| 重大訊息 | GET /companies/{tax_id}/announcements | processed/announcements.csv | 1583 |

後端商工來源是 companies.json。一次完整 API 載入為 47 次 API GET，不讀任何 CSV。公司清單已有詳細欄位，無須再發 15 次單筆查詢。各明細按統編核對。統編及股票代碼維持八位、四位字串。工廠登記編號、營收統編＋月份＋口徑、公告 source_record_id 分別作鍵，絕不補造 announcement_id。TWD 元及百分點以原值讀取，圖表換算億元。日期 YYYY-MM-DD、月份 YYYY-MM。保留 null，不補零。unknown 僅供單企業查看。

## 版本及來源

執行 `python -B dashboard/local_preview.py --cloud`，從 http://127.0.0.1:8766/ 使用 dashboard/config.js 直連 https://semiconductor-api-527232370885.asia-east1.run.app 。此模式不轉送 /api。切換 CSV 時讀取 GitHub Raw 固定快照，仍需網路。其他模式見 [操作說明](../dashboard/README.md)。正式前端只需 index.html、adapter.js、config.js，不部署測試代理。

adapter.js 將欄位按名稱排序、空值對應 CSV 空欄、正規化換行、依列排序後核對 SHA-256。校驗不改寫原始資料。任一資料集不符就停止顯示並提示，不會混用舊結果。更換資料版本前須先驗收五表、更新路徑、筆數、摘要與日期範圍並重跑測試。僅適用固定資料版本。

## v0.7 歷史實測（保留既有紀錄）

- Python 三項測試通過。另以獨立代理連到未監聽的本機埠，確認上游不可用時回傳 HTTP 502。重跑原五表各五項檢查，五表摘要相符。46 組直接 API 與代理回應位元組相同，四表 2511 筆逐欄一致。商工、工廠、月營收與公告 null 各 45、160、2582、4725。共同主檔另計 15 筆。
- Edge 46 項通過（原 29 項及新增 17 項）。兩模式五頁分析內容、企業明細、公告搜尋與分頁、近一年、月增率及未確認口徑限制通過。46 條實際 API 路徑，CSV 切換未新增 API 請求。178 筆合併、701 筆 unknown。8765 GitHub CSV 另在 Edge 確認 v0.7、資料就緒及四項 KPI。
- 負向測試使用實際回應副本移除或重複資料、改變統編型態，另讀取 HTML 檢查非 JSON、將測試期限設為 0 驗證逾時。改指無服務埠後隱藏舊結果、保持 API 選項，重試成功。另啟同版 FastAPI 於 18765，暫時代理在實例停止前後分別回傳 200、502。關閉測試連線時有一次 Windows 10054，兩個回應均已收到。
- 初測發現隱藏企業明細殘留及舊靜態服務間歇性重設。已清除隱藏明細，兩個前端入口改用持續連線。未進行長時間壓力測試。

## v0.7 提交前 P1 複驗（歷史紀錄）

首次成功載入後，企業選取不再依賴載入中的資料物件。失敗重試保留志聖與弘塑兩家（工廠 4、營收 120、公告 361），清空選取後快速連切仍維持空集合。延遲已取得的 CSV 回應，確認較新的 API 結果不被覆寫。主檔相容性以選取集合與新統編交集測試，不修改正式快照。

兩模式均核對 15 家明細名稱與統編、志聖 2026-10 營收 10.13 億元、月增 7.21%、年增 80.68%，以及董事會搜尋 924 則與首批 40 則內容。每家三類明細路徑逐一確認。重現步驟見 [前端 README](../dashboard/README.md)。

## v0.8 隔離環境實測

- Jimmy 原始後端測試 15/15 通過（隔離環境 Python 3.12.16 / FastAPI 0.141.1 / Pydantic 2.13.4 / Uvicorn 0.52.1 / Starlette 1.6.0，非 Jimmy 原鎖定版本；Windows 複驗結果見下節）。Python 整合測試 4/4 通過：固定快照、CORS 預檢、47 組直接及代理回應、上游不可用。
- 五表 2,526 筆逐欄核對一致；API null 合計 7,557（含主檔新增 45），701 筆 unknown 保留。未調整校驗值或正式資料。
- Node 執行實際 Adapter 與驗證函式，代理及直接 HTTP 各 47 個不同 API 路徑，無 CSV 請求；CSV 模式各讀 5 檔、資料一致。
- Chromium 執行檔不可用，該隔離環境未執行瀏覽器測試。Node HTTP 測試不等同瀏覽器 CORS 驗收。

## Windows 本機複驗（2026-12-24）

- Jimmy 9d35e09 獨立 worktree 使用 Python 3.12.10、FastAPI 0.165.0、Pydantic 2.14.4、Uvicorn 0.54.0、Starlette 1.10.0。pip check 通過，後端 15/15、代理模式 Python 整合 4/4。
- Edge 159.0.4402.55 無頭模式從 http://127.0.0.1:8766 執行 tests.html，代理與直接 CORS 各 50/50。直接模式連到 8000，8766 的 /api/companies 與 /api/company-master 均回傳 404。
- 兩種入口各自驗證 API 模式只讀 47 個不同 API 路徑，CSV 模式只讀 5 檔。瀏覽器收到的五表回應與 a78a547 的 2,526 筆逐欄一致，依既有規則將 null 與 CSV 空欄比對。保留 7,557 個 null 和 701 筆 unknown。

## Cloud Run 直接驗收（2026-12-25）

- 六種 GET 路由皆回傳 200。Dashboard 載入 47 條路徑，另查 15 家單一企業，均與清單一致。
- HTTPS 五表回應共 2,526 筆，逐欄比對 a78a547 無差異，保留 7,557 個 null 與 701 筆 unknown。
- 首輪發現總覽順序不同。統一前端排序後，Edge 159.0.4402.78 重跑 tests.html 通過 50/50，涵蓋五頁、篩選、搜尋、CSV 切換、模擬斷線及重試。
- 早期 CORS 預檢（已由後端 7b94521 更新）允許 http://127.0.0.1:8766 。http://127.0.0.1:8765 和候選來源 https://tiyi8963.github.io 均回傳 400。

## v0.8 限流處理與本機複驗（基準 9b942cc，已發布 814ccac）

- [後端 PR #4](https://github.com/tiyi8963/semiconductor-intelligence-system/pull/4) 最新檢查版本為 7b94521。依 Jimmy 的 README，Cloud Run 已允許 https://tiyi8963.github.io 的 GET 與 OPTIONS，並公開 Retry-After。五表 SELECT 允許，INSERT、UPDATE、DELETE、TRUNCATE 均不允許。後端 33/33（本機 24、雲端 9）及 2,526 筆一致為後端紀錄，本輪未重跑。
- 每程序共用 300 GET／60 秒。前端收到 429 依 Retry-After 整數秒或 GMT 日期等待，零秒至少等一秒，無效時退避 60、120 秒。每請求最多重試兩次，同頁採最晚期限並錯開恢復。切換 CSV 取消舊請求及等待，不能提前重置 API 冷卻時間。連線失敗、503、逾時仍走原失敗流程。
- 為避免消耗正式額度，本機使用既有隔離後端 9831dc5 的 files 模式及 a78a547 快照。Python 整合 4/4，獨立 Edge 設定檔下本機代理及直接 CORS 各 64/64（原 50 項及新增 14 項）。429 由測試頁模擬。五頁、47 條路徑、五表 2,526 筆、7,557 個 null、701 筆 unknown 均符合基準。

## 正式 Pages 驗收（2026-12-25，814ccac）

[正式 Dashboard](https://tiyi8963.github.io/semiconductor-intelligence-system/dashboard/) 由 feat/dashboard 根目錄發布。GitHub 建置成功，排除快取的 index.html、adapter.js、config.js、tests.html 與 Git 一致（正規化換行）。

- Edge 159.0.4402.78 全新環境，未啟動本機服務。首次檢查因 HTML 差異中止，確認為本機 AdGuard 額外注入 630 位元組後重驗。正式驗收單輪預設直連 Cloud Run HTTPS，47 條不同 GET 均 200，允許正式 Origin 並暴露 Retry-After，無代理或 CSV 混讀。
- 瀏覽器回應逐欄比對 a78a547 無差異。主檔 15、商工 15、工廠 34、營收 879、公告 1,583，合計 2,526 筆，7,557 個 null、701 筆 unknown。
- 正式頁面執行 64 項檢查通過。測試程式在正式頁面直接執行，調整 iframe 入口及非 JSON 測試的相對路徑。首輪使用真實 API，後續重複讀取重播該次回應，模擬斷線及 429，實際讀取 GitHub Raw 五檔。涵蓋五頁、企業切換、日期、比較、圖表、搜尋、分頁及重試。未對正式 API 壓測。
- 無非預期 JS、CORS 或 Mixed Content 錯誤。主機根路徑 /favicon.ico 回傳 404，僅影響圖示。

## 其他追蹤事項

若需補證，由 Jacky 核對主備資料及還原時間，Jimmy 在另行核准的演練中記錄流量與版本，Steven 同步保存切換前、中、後的畫面與 Network 紀錄。
