# 晶鏈情報 Dashboard v0.8 本機操作

## [正式 Dashboard](https://tiyi8963.github.io/semiconductor-intelligence-system/dashboard/)（v0.8）

[CSV 備用展示](https://tiyi8963.github.io/semiconductor-intelligence-system/dashboard/?mode=csv) · [發表流程與異常應對](USER_GUIDE.md) · [最終整合驗收](../docs/dashboard_api_handoff.md)

2026-12-25 完成 main `137ba83` 整合驗收。Pages 仍由 `feat/dashboard` 根目錄發布 `9a7178a`，兩版 Dashboard 內容一致。發表直接開啟正式網址即可，不必啟動本機服務或執行測試頁。

功能版 `814ccac` 的正式 Edge 驗收通過 64 項檢查，首輪 47 條 Cloud Run 路徑逐欄對帳，重複 API 讀取使用當次回應重播，斷線與 429 使用模擬。詳細範圍見[交接紀錄](../docs/dashboard_api_handoff.md)。

## Cloud Run 本機直接驗收

在專案根目錄執行 `python -B dashboard/local_preview.py --cloud`，開啟 [Dashboard](http://127.0.0.1:8766/) 或 [64 項回歸測試](http://127.0.0.1:8766/tests.html)。此模式只提供靜態檔案，不啟動 FastAPI，不轉送 /api。請使用 127.0.0.1，避免切換成不同的來源。下方本機模式與此模式共用 8766，一次只啟動一種。

瀏覽器預設直連 https://semiconductor-api-527232370885.asia-east1.run.app，`?mode=csv` 改讀 GitHub Raw 固定快照。兩者都需要網路。發布至其他網域前須確認該來源的 CORS。若更新資料版本，請同步核對 index.html 中的企業展示順序及 adapter.js 的校驗值。

以下指令使用 Windows PowerShell、Git、64 位元 Python 3.12.10 與新版 Edge。每個常駐服務各用一個視窗，均從前端專案根目錄執行。先用 python --version 確認版本，若有多個 Python，建立環境時可改用 py -3.12。已經有環境的組員請直接核對版本，不要覆蓋既有環境。

## 1. 取得程式與正式資料

以下保留原前端分支的本機重現步驟。要核對最終整合版，請以 main 的 `137ba83` 為準。只複製 index.html 無法載入。

~~~powershell
git clone --branch feat/dashboard https://github.com/tiyi8963/semiconductor-intelligence-system.git
Set-Location semiconductor-intelligence-system
git branch --show-current
git rev-parse --short HEAD
git diff --exit-code a78a547de2d88af0f35ebdeccbd5f705bd52d6c8 -- data
python --version
python -m venv .venv
~~~

確認分支為 feat/dashboard、頁面版本為 v0.8、資料比對無差異。v0.7 凍結點為 2e27727。共同主檔在 data/company_master.csv，其他四表在 data/processed，包含 companies.csv、factories.csv、monthly_revenue.csv、announcements.csv。後端另讀同目錄的 companies.json。五表應有 15、15、34、879、1583 筆。若缺檔或版本不符，先向團隊取得正確快照，勿重跑清洗或更改校驗值。

## 2. 只展示 CSV

前端與 Python 驗收腳本只用標準函式庫。從根目錄啟動以下服務並保持視窗開啟。

~~~powershell
.\.venv\Scripts\python.exe -B dashboard/local_preview.py
~~~

直接開啟 [8766 本機 CSV](http://127.0.0.1:8766/?mode=csv)。此模式不需後端、外網或 GCP。若省略 mode，此入口預設會連 API。

如需驗證獨立靜態網站，另開視窗執行以下命令，開啟 [8765 靜態 CSV](http://localhost:8765/index.html?mode=csv)。此模式從 GitHub Raw 讀取相同固定版本，需要網路。

~~~powershell
.\.venv\Scripts\python.exe -B dashboard/local_preview.py --static
~~~

## 3. 本機後端歷史重現（9d35e09）

保留 8766。另開 PowerShell，回到前端專案根目錄。以下建立相鄰的獨立 worktree，不切換前端分支。若已存在，先確認 git worktree list 與後端版本，略過建立步驟。

~~~powershell
git fetch origin backend
git worktree add --detach ..\semiconductor-backend-9d35e09 9d35e095a9b20ea96c9e8a0a77140396e88bb10a
$backend = '..\semiconductor-backend-9d35e09'
git -C $backend rev-parse HEAD
python -m venv "$backend\.venv"
& "$backend\.venv\Scripts\python.exe" -m pip install --only-binary=:all: -c "$backend\requirements.txt" fastapi uvicorn pydantic
& "$backend\.venv\Scripts\python.exe" -m pip check
~~~

核對 Jimmy 版本 9d35e09。使用他的版本約束，先核對實際安裝版本及 pip check。安裝需能連套件來源。若解析失敗，核對 Python 版本與來源，不自行降級。

每次啟動後端時，在前端根目錄執行完整區塊，確保使用相鄰 worktree 的 company_api，而非前端根目錄同名舊檔。

~~~powershell
$env:COMPANY_DATA_DIR = (Resolve-Path .\data\processed).Path
$env:COMPANIES_FILE = Join-Path $env:COMPANY_DATA_DIR companies.json
$env:COMPANY_MASTER_FILE = (Resolve-Path .\data\company_master.csv).Path
..\semiconductor-backend-9d35e09\.venv\Scripts\python.exe -B -m uvicorn company_api:app --app-dir ..\semiconductor-backend-9d35e09 --host 127.0.0.1 --port 8000
~~~

確認 [Swagger](http://127.0.0.1:8000/docs) 有 announcements 及 company-master（共六個 GET 路由），開啟 [API 整合](http://127.0.0.1:8766/?mode=api)。等資料就緒，確認 15 家、34 座、879 筆營收及 1583 則公告。停止自己啟動的服務可在各視窗按 Ctrl+C。

## 4. 驗收與排錯

保持 8000、8766 開啟。根目錄執行以下命令，應有四項通過（正式資料、真實 API、CORS 預檢、上游斷線）。斷線測試會短暫使用自動分配的本機回環埠，不停止 8000 服務。

~~~powershell
.\.venv\Scripts\python.exe -B dashboard/test_snapshot.py
~~~

在 Edge 開啟 [前端測試](http://127.0.0.1:8766/tests.html)，等待「完成 64 項」（原 50 項加 14 項模擬測試）。保留 18765 為未監聽狀態。測試只在自己的 iframe 切換、模擬無服務及延遲真實回應。不要在測試期間操作 iframe。出現 FAIL 時保留訊息並核對下表。

| 現象 | 檢查方式 |
|---|---|
| 找不到 Python 或目錄 | 檢查目前目錄、Python 版本、相鄰 worktree 名稱及各自 .venv。 |
| 連接埠占用 | 用 Get-NetTCPConnection -LocalPort 8000,8766 核對現有服務。勿停止他人程序。變更代理程式後重啟自己的代理。 |
| 502、504 或連線失敗 | 檢查 Swagger、後端視窗和資料路徑，服務恢復後按重新載入，或手動選 CSV。 |
| 404、503 或資料校驗失敗 | 核對後端 commit、公告路由、資料環境變數及五表基線。 |
| 畫面仍是舊版、腳本載入失敗 | 使用 HTTP 網址而非雙擊檔案。核對 adapter.js、config.js 及入口版本，再按 Ctrl+F5。 |

## 5. 直接 CORS 驗收

停止自己啟動的 8766 代理（保留 8000），在前端根目錄重新執行：

~~~powershell
.\.venv\Scripts\python.exe -B dashboard/local_preview.py --direct
~~~

使用 **http://127.0.0.1:8766**，不要使用 localhost。開啟 /?mode=api 與 /tests.html 重跑全部瀏覽器測試；畫面應顯示本機直接 CORS。此入口不轉送 /api，瀏覽器直接請求 8000；CSV 模式仍由 8766 提供。Network 應有 47 個不同 API 路徑（含 /company-master）且 API 模式不讀 CSV。恢復代理只需停止自己啟動的 8766，再不帶參數啟動。Python test_snapshot.py 的整合測試應在代理模式執行。

## 6. 代理與正式環境界線

未帶參數時，8766 以 /api 轉送白名單 GET 至本機 8000。--direct 直接呼叫本機 8000。--static 使用 8765，請指定 ?mode=csv，該來源未通過 Cloud Run CORS。不可將本機代理部署到正式環境。

## 7. 限流及驗收範圍

後端 `feat/backend-cloudrun 7b94521`（PR #4）記錄正式 Origin `https://tiyi8963.github.io` 的 GET 和 OPTIONS 已通過，跨來源可讀 Retry-After。每個後端程序的所有使用者共享 60 秒 300 次 GET。優先用本機 files 模式回歸，避免重複執行雲端測試。測試頁原有重試及切換流程會多次載入完整資料。

API 收到 429 時依 Retry-After 的整數秒數或標準 GMT 日期等待，0 秒至少等 1 秒，缺漏或無效時依序等 60、120 秒。每次請求最多自動重試兩次。頁內共用最晚期限，恢復後前三次發送各保留 300 毫秒間隔。切換來源會取消舊請求與等待，手動重載仍遵守冷卻期限。CSV 不套用 API 限流。每次網路嘗試均有獨立 15 秒逾時。

合併前的本機 Python 4/4、Edge 代理與本機直接 CORS 各 64/64。新增案例使用模擬回應，不觸發正式限流。詳見[交接文件](../docs/dashboard_api_handoff.md)。
