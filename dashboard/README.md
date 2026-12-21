# 晶鏈情報 Dashboard v0.7 本機操作

以下指令使用 Windows PowerShell、Git、64 位元 Python 3.12.10 與新版 Edge。每個常駐服務各用一個視窗，均從前端專案根目錄執行。先用 python --version 確認版本，若有多個 Python，建立環境時可改用 py -3.12。已經有環境的組員請直接核對版本，不要覆蓋既有環境。

## 1. 取得程式與正式資料

以下適用於 v0.7 已推送至 feat/dashboard 後。若只有舊版 81551e2，先取得完整 v0.7 交付檔案。只複製 index.html 無法載入。

~~~powershell
git clone --branch feat/dashboard https://github.com/tiyi8963/semiconductor-intelligence-system.git
Set-Location semiconductor-intelligence-system
git branch --show-current
git rev-parse --short HEAD
git diff --exit-code a78a547de2d88af0f35ebdeccbd5f705bd52d6c8 -- data
python --version
python -m venv .venv
~~~

確認分支為 feat/dashboard、頁面版本為 v0.7、資料比對無差異。舊版前端凍結點為 a48822a。共同主檔在 data/company_master.csv，其他四表在 data/processed，包含 companies.csv、factories.csv、monthly_revenue.csv、announcements.csv。後端另讀同目錄的 companies.json。五表應有 15、15、34、879、1583 筆。若缺檔或版本不符，先向團隊取得正確快照，勿重跑清洗或更改校驗值。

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

## 3. 準備後端與啟動 API

保留 8766。另開 PowerShell，回到前端專案根目錄。以下建立相鄰的獨立 worktree，不切換前端分支。若已存在，先確認 git worktree list 與後端版本，略過建立步驟。

~~~powershell
git fetch origin backend
git worktree add --detach ..\semiconductor-backend-3f4fd45 3f4fd4578b30f4e882bd43988c9c874da06cc1ec
$backend = '..\semiconductor-backend-3f4fd45'
git -C $backend rev-parse HEAD
python -m venv "$backend\.venv"
& "$backend\.venv\Scripts\python.exe" -m pip install --only-binary=:all: -c "$backend\requirements.txt" fastapi uvicorn pydantic
& "$backend\.venv\Scripts\python.exe" -m pip check
~~~

核對 Jimmy 版本 3f4fd45。使用他的版本約束，驗證過 FastAPI 0.165.0、Uvicorn 0.54.0、Pydantic 2.14.4、Starlette 1.10.0。安裝需能連套件來源。若解析失敗，核對 Python 版本與來源，不自行降級。

每次啟動後端時，在前端根目錄執行完整區塊，確保使用相鄰 worktree 的 company_api，而非前端根目錄同名舊檔。

~~~powershell
$env:COMPANY_DATA_DIR = (Resolve-Path .\data\processed).Path
$env:COMPANIES_FILE = Join-Path $env:COMPANY_DATA_DIR companies.json
..\semiconductor-backend-3f4fd45\.venv\Scripts\python.exe -B -m uvicorn company_api:app --app-dir ..\semiconductor-backend-3f4fd45 --host 127.0.0.1 --port 8000
~~~

確認 [Swagger](http://127.0.0.1:8000/docs) 有 announcements，開啟 [API 整合](http://127.0.0.1:8766/?mode=api)。等資料就緒，確認 15 家、34 座、879 筆營收及 1583 則公告。停止自己啟動的服務可在各視窗按 Ctrl+C。

## 4. 驗收與排錯

保持 8000、8766 開啟。根目錄執行以下命令，應有三項通過（正式資料、真實 API、上游斷線）。斷線測試會短暫使用自動分配的本機回環埠，不停止 8000 服務。

~~~powershell
.\.venv\Scripts\python.exe -B dashboard/test_snapshot.py
~~~

在 Edge 開啟 [前端測試](http://127.0.0.1:8766/tests.html)，等待「完成 46 項」。保留 18765 為未監聽狀態。測試只在自己的 iframe 切換、模擬無服務及延遲真實回應。不要在測試期間操作 iframe。出現 FAIL 時保留訊息並核對下表。

| 現象 | 檢查方式 |
|---|---|
| 找不到 Python 或目錄 | 檢查目前目錄、Python 版本、相鄰 worktree 名稱及各自 .venv。 |
| 連接埠占用 | 用 Get-NetTCPConnection -LocalPort 8000,8766 核對現有服務。勿停止他人程序。變更代理程式後重啟自己的代理。 |
| 502、504 或連線失敗 | 檢查 Swagger、後端視窗和資料路徑，服務恢復後按重新載入，或手動選 CSV。 |
| 404、503 或資料校驗失敗 | 核對後端 commit、公告路由、資料環境變數及五表基線。 |
| 畫面仍是舊版、腳本載入失敗 | 使用 HTTP 網址而非雙擊檔案。核對 adapter.js、config.js 及入口版本，再按 Ctrl+F5。 |

## 5. 代理與正式環境界線

8766 僅監聽 127.0.0.1，動態提供設定，以 /api 轉送白名單 GET 到 127.0.0.1:8000，以 /snapshot/ 讀本機五份 CSV。此代理只供開發驗收。8765 讀磁碟的 config.js，預設 apiBase 留空。如未來使用正式 HTTPS 端點，在靜態版 dashboard/config.js 設定 apiBase 為 API 根網址，不含 /companies、查詢參數或憑證，保留 proxy 為 false。不可將本機代理部署到正式環境。

Jimmy 尚需提供 CORS、共同主檔 API 與正式網址。Jacky、Jimmy 尚需完成 PostgreSQL 與 API 對帳。GCP 部署、直接跨來源及正式五表 API 仍待驗收。詳見 [交接文件](../docs/dashboard_api_handoff.md) 和 [使用手冊](USER_GUIDE.md)。
