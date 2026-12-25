## 成員 B：商工資料蒐集、清洗與 FastAPI 後端

負責經濟部商工登記資料的擷取、清洗、欄位驗證及後端 API。已完成 FastAPI 串接團隊的 Google Cloud SQL PostgreSQL 測試資料庫，並透過 Docker 部署至 GCP Cloud Run，提供六個公開唯讀 GET API，同時保留本機 CSV / JSON 資料來源。2026-12-25 已完成雲端 API、POST 拒絕、CORS、Rate Limiting、資料對帳與五表唯讀權限查核。Dashboard v0.8 已串接 Cloud Run 並部署 GitHub Pages（成員 C 回報）；正式網站端到端驗收仍待完成。

### 主要程式

| 檔案 | 用途 |
| --- | --- |
| `gcis_companies_v2.py` | 商工登記資料擷取與清洗（V2.0.1） |
| `schemas.py` | Pydantic 資料模型與欄位驗證 |
| `company_api.py` | FastAPI 公司、工廠、月營收、重大訊息及共同企業主檔查詢、CORS 與 Rate Limiting |
| `database.py` | PostgreSQL Proxy / Connector 連線、唯讀交易及參數化查詢管理 |
| `.env.example` | 資料庫連線及資料來源設定範例 |
| `test_backend.py` | V2 ETL、資料模型、檔案模式 API 及 CORS 回歸測試 |
| `test_backend_postgres.py` | PostgreSQL API 整合測試與資料內容對帳 |
| `test_rate_limit.py` | 滑動視窗限流、HTTP 429、並行請求、CORS 及預檢測試 |
| `requirements.txt` | 專案 Python 套件清單 |
| `Dockerfile` | Cloud Run 容器建構與啟動設定 |
| `.dockerignore` | Docker 建構檔案白名單 |
| `.gcloudignore` | GCP 原始碼上傳檔案白名單 |

### 執行環境

以下指令以 Windows CMD 為例，請在專案根目錄執行。部署及本機測試使用 Python 3.15.3。若已建立並啟用 `.venv`，可跳過前兩個指令。

```bat
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
```

### 商工資料蒐集與清洗

預設以線上模式依共同公司名單查詢 15 家研究公司；若未提供共同名單，程式可使用內建備用清單。

```bat
python gcis_companies_v2.py
```

線上模式需符合官方 API 的授權及介接限制。若只需重新清洗已保存的原始回應，不必重新連線，可指定既有批次的 `raw` 目錄。例如整合版本中保存的批次：

```bat
python gcis_companies_v2.py --mode offline --raw-dir "gcis_output\20261208T095525_517847+0800\raw"
```

若本機沒有上述批次，請改成實際的原始資料目錄。查詢單一公司及檢視其他參數：

```bat
python gcis_companies_v2.py --tax-id 07618057
python gcis_companies_v2.py --help
```

每次執行均在 `gcis_output/` 建立新的時間戳記批次目錄：

| 輸出 | 用途 |
| --- | --- |
| `raw/` | 原始 API 回應與來源紀錄 |
| `companies.csv` | 清洗後的公司資料 |
| `companies.json` | 清洗後的公司資料（JSON） |
| `needs_review.json` | 待確認資料與查詢事件 |
| `quality_report.txt` | 資料品質、筆數對帳與來源說明 |

新批次不會自動覆蓋 `data/processed/` 的正式交換資料。更新前應先確認品質報告，再與組員協調正式資料版本。統編應保留為八位字串，資本額以新臺幣元表示。

### 啟動 FastAPI

後端透過 `COMPANY_DATA_SOURCE` 選擇資料來源。未設定時預設為 `files`；建議在啟動及測試前明確指定模式。

| 模式 | 資料來源 |
| --- | --- |
| `files` | 本機團隊正式交換資料（JSON / CSV） |
| `postgres` | GCP Cloud SQL PostgreSQL，本機使用 Auth Proxy（proxy），Cloud Run 使用 Python Connector（connector） |

#### 本機檔案模式

檔案模式讀取專案根目錄下的團隊正式交換資料：

```text
data/
├── company_master.csv
└── processed/
    ├── companies.csv
    ├── companies.json
    ├── factories.csv
    ├── monthly_revenue.csv
    └── announcements.csv
```

`/company-master` 讀取 `company_master.csv`；`/companies` 與指定公司查詢讀取 `companies.json`；其餘三類明細讀取對應 CSV。

若目前的 `backend` 分支尚未包含正式交換資料，可從 `origin/main` 取出資料至專案外的獨立測試資料夾，不必合併分支。請先確認遠端分支及資料路徑存在（若已有自己的測試資料，先備份或另選目錄，避免解壓覆蓋）：

```bat
git fetch origin
git ls-tree --name-only origin/main:data
git ls-tree --name-only origin/main:data/processed
if not exist ..\api-test-data mkdir ..\api-test-data
git archive --format=zip -o "%TEMP%\semiconductor-data.zip" origin/main data/processed data/company_master.csv
tar -xf "%TEMP%\semiconductor-data.zip" -C ..\api-test-data
```

若使用專案預設資料路徑，直接啟動：

```bat
set COMPANY_DATA_SOURCE=files
python -m uvicorn company_api:app --reload
```

- Swagger UI：<http://127.0.0.1:8000/docs>
- OpenAPI 規格：<http://127.0.0.1:8000/openapi.json>
- 結束服務：`Ctrl+C`

#### 使用獨立測試資料夾

在專案根目錄的 Windows CMD 執行：

```bat
set COMPANY_DATA_SOURCE=files
set "COMPANY_DATA_DIR=%CD%\..\api-test-data\data\processed"
python -m uvicorn company_api:app --reload
```

| 環境變數 | 用途 | 預設值 |
| --- | --- | --- |
| `COMPANY_DATA_DIR` | 公司及三類明細資料位置 | 專案的 `data/processed/` |
| `COMPANIES_FILE` | 公司 JSON 路徑 | `COMPANY_DATA_DIR/companies.json` |
| `COMPANY_MASTER_FILE` | 共同企業主檔 CSV 路徑 | `COMPANY_DATA_DIR` 上一層的 `company_master.csv` |

若主檔不在預設位置，可再設定 `COMPANY_MASTER_FILE`。環境變數須在啟動服務前設定；修改後請重新啟動。

測試資料位於專案外，不需提交至 `backend` 分支。

#### GCP PostgreSQL 模式

本機開發使用 Cloud SQL Auth Proxy v2 與 Google IAM 自動資料庫驗證。請向資料庫負責人取得正確的專案 ID、執行個體連線名稱、IAM 帳號及五表 SELECT 權限；不需要建立新資料庫或使用管理員帳號。

1. 安裝 [Google Cloud CLI](https://cloud.google.com/sdk/docs/install-sdk) 與 [Cloud SQL Auth Proxy](https://cloud.google.com/sql/docs/postgres/sql-proxy)。
2. 使用獲授權的 Google 帳號登入並設定 ADC。將 `PROJECT_ID` 換成團隊提供的專案 ID。

```bat
gcloud auth login
gcloud config set project PROJECT_ID
gcloud auth application-default login
```

若 ADC 配額專案未設定且需要補上，使用 `gcloud auth application-default set-quota-project PROJECT_ID`；若缺少權限，與管理員確認，不應自行擴大 IAM 權限。

3. 在獨立 CMD 視窗啟動 Cloud SQL Auth Proxy。以下假設執行檔位於 `C:\gcp`，請將 `INSTANCE_CONNECTION_NAME` 換成實際連線名稱（格式為 `PROJECT_ID:REGION:INSTANCE_ID`）。

```bat
cd /d C:\gcp
cloud-sql-proxy.exe --auto-iam-authn --port 5433 INSTANCE_CONNECTION_NAME
```

出現 `Listening on 127.0.0.1:5433` 及 ready for new connections 後，保留此視窗運行。此例使用 5433 避免本機 PostgreSQL 5432 衝突；不需要將資料庫直接暴露給本機 IP。

4. 在專案根目錄建立本機 `.env`。若檔案不存在，可從範例複製；若已有設定，請勿直接覆蓋。

```bat
if not exist .env copy .env.example .env
```

| 環境變數 | 本機開發範例 |
| --- | --- |
| `DB_CONNECTION_MODE` | `proxy` |
| `DB_HOST` | `127.0.0.1` |
| `DB_PORT` | `5433` |
| `DB_NAME` | `semiconductor_intelligence` |
| `DB_USER` | 具備授權的完整 Google 電子郵件 |
| `DB_SSLMODE` | `disable`（僅本機 Proxy 連線，Proxy 到 Cloud SQL 使用加密連線） |
| `COMPANY_DATA_SOURCE` | `postgres` |

本機使用 Proxy 的自動 IAM 驗證，不需要將資料庫密碼或 ADC 憑證放入專案。`database.py` 的 proxy 模式使用 psycopg2、python-dotenv 和唯讀交易設定；connector 模式使用 Cloud SQL Python Connector 與 pg8000。

5. 確認 Python 能讀取資料庫，再啟動 FastAPI：

```bat
set DB_CONNECTION_MODE=proxy
python -c "from database import fetch_all; print(fetch_all('SELECT COUNT(*) AS total FROM public.companies'))"
set COMPANY_DATA_SOURCE=postgres
python -m uvicorn company_api:app --reload
```

Swagger UI：<http://127.0.0.1:8000/docs>。

PostgreSQL 模式的 API 使用 `public` 下的五張資料表，以參數化 SQL 按統編查詢；不執行 INSERT、UPDATE、DELETE 或建表操作。切換資料來源須重新啟動 API。結束本機測試時可分別以 Ctrl+C 停止 FastAPI 和 Proxy。

#### PostgreSQL 欄位相容性

- 公司統編、股票代號保留字串與前導零。
- PostgreSQL 日期與含時區時間交由 Pydantic 驗證；公告時間轉為時間字串。
- 月營收金額及增減率轉為字串，維持原 CSV API 的格式與數值精度；保留 `reporting_scope`，不可把 unknown 視為合併營收。
- SQL NULL 保留為 JSON null，不將缺值補成零。

### GCP Cloud Run 雲端部署

後端已部署至 Cloud Run，使用 Cloud SQL Python Connector 搭配 IAM 自動資料庫驗證。正式 API 不依賴開發者電腦上的 FastAPI 或任何本機 Proxy。

| 項目 | 目前設定 |
| --- | --- |
| Cloud Run 服務 | `semiconductor-api` |
| 部署區域 | `asia-east1` |
| Cloud SQL 執行個體 | `semiconductor-pg-test` |
| 資料庫 | `semiconductor_intelligence` |
| 資料來源 | `postgres` |
| 連線模式 | `connector` |
| 容器基底 | `python:3.15.3-slim` |
| CPU | 1 vCPU |
| 記憶體 | 512 MiB |
| 最小／最大執行個體 | 0／2 |
| Concurrency | 8 |
| API 存取 | 公開唯讀 GET |
| Rate Limiting | 每個 Python 程序 300 次 GET／60 秒，共享額度 |

### Cloud SQL 備援機制

本系統採用 Cloud Run Revision 與手動流量切換機制，
在不變更正式 API 網址及 Dashboard 設定的情況下，
切換主資料庫與備援資料庫。

| 項目 | 主庫 | 備援庫 |
| --- | --- | --- |
| Cloud SQL | semiconductor-pg-test | semiconductor-backup |
| Cloud Run Revision | semiconductor-api-00004-lgr | semiconductor-api-00005-rex |
| 正式流量 | 100% | 0% |

#### 備援切換指令

```cmd
gcloud run services update-traffic semiconductor-api ^
  --project=project-968ae6ac-a843-4339-b67 ^
  --region=asia-east1 ^
  --to-revisions=semiconductor-api-00005-rex=100
```

#### 切回主庫指令

```cmd
gcloud run services update-traffic semiconductor-api ^
  --project=project-968ae6ac-a843-4339-b67 ^
  --region=asia-east1 ^
  --to-revisions=semiconductor-api-00004-lgr=100
```

#### 備援演練結果

2026-12-25 已完成手動備援切換及復原演練。

- FastAPI IAM 服務帳號成功連線備援庫。
- 五張資料表唯讀權限驗證通過。
- 五張資料表共 2,526 筆，與備份還原筆數一致。
- 備援版本六個 GET API 測試通過。
- Cloud Run 正式流量成功切換至備援版本。
- Cloud Logging 確認備援版本處理正式 API 請求。
- 正式流量成功切回主庫，並確認主庫 API 請求正常。

本次為手動切換及復原演練，尚未驗證實際主庫故障、
自動故障轉移、RTO、RPO 或零停機能力。

#### 雲端 API 網址

- Base URL：<https://semiconductor-api-527232370885.asia-east1.run.app>
- Swagger UI：<https://semiconductor-api-527232370885.asia-east1.run.app/docs>
- OpenAPI：<https://semiconductor-api-527232370885.asia-east1.run.app/openapi.json>

#### 資料庫連線模式

| 模式 | 使用情境 | 驗證 |
| --- | --- | --- |
| `proxy` | 本機開發及資料對帳 | Cloud SQL Auth Proxy + 個人 IAM 帳號 |
| `connector` | Cloud Run | Cloud SQL Python Connector + 工作負載 IAM 服務帳號 |

Cloud Run 專用服務帳號須具備 Cloud SQL Client、Cloud SQL Instance User 權限，並在 Cloud SQL 中建立 IAM 資料庫使用者，取得資料庫 CONNECT、schema USAGE 及五張表 SELECT 權限。應確認沒有寫入權限、物件擁有權或不必要的高權限。Connector 查詢時設定 `SET TRANSACTION READ ONLY` 及 Asia/Taipei 時區，不使用服務帳號 JSON 金鑰。

#### Cloud Run 環境變數

| 名稱 | 設定 |
| --- | --- |
| `COMPANY_DATA_SOURCE` | `postgres` |
| `DB_CONNECTION_MODE` | `connector` |
| `INSTANCE_CONNECTION_NAME` | 實際執行個體連線名稱（PROJECT_ID:REGION:INSTANCE_ID） |
| `DB_NAME` | `semiconductor_intelligence` |
| `DB_USER` | Cloud SQL PostgreSQL IAM 服務帳號名稱（省略 .gserviceaccount.com 後綴） |
| `CORS_ALLOWED_ORIGINS` | Dashboard Origin 清單，以逗號分隔（含 https://tiyi8963.github.io） |
| `API_RATE_LIMIT_REQUESTS` | `300`（預設） |
| `API_RATE_LIMIT_WINDOW_SECONDS` | `60`（預設） |

雲端環境不得混用本機個人帳號設定，不需上傳 .env 或 ADC 憑證。

#### 建構與部署

`Dockerfile`、`.dockerignore` 與 `.gcloudignore` 限制建構檔案範圍。容器以非 root 使用者執行 Uvicorn，使用 PORT 環境變數（預設 8080）。

以下為已授權部署者使用的 CMD 範例。請將 PROJECT_ID、SERVICE_ACCOUNT_EMAIL、INSTANCE_CONNECTION_NAME 和 IAM_DB_USER 換成實際值，確認必要的 GCP API 與 IAM 權限已就緒：

```bat
gcloud run deploy semiconductor-api ^
  --source . ^
  --project PROJECT_ID ^
  --region asia-east1 ^
  --service-account SERVICE_ACCOUNT_EMAIL ^
  --port 8080 ^
  --cpu 1 ^
  --memory 512Mi ^
  --min-instances 0 ^
  --max-instances 2 ^
  --concurrency 8 ^
  --set-env-vars "COMPANY_DATA_SOURCE=postgres,DB_CONNECTION_MODE=connector,INSTANCE_CONNECTION_NAME=INSTANCE_CONNECTION_NAME,DB_NAME=semiconductor_intelligence,DB_USER=IAM_DB_USER,CORS_ALLOWED_ORIGINS=http://127.0.0.1:8766"
```

上例為單一 CORS 來源的部署範例，更新現有服務時應注意 --set-env-vars 會取代環境變數設定，並保留其餘必要設定。

團隊同意所有 API 回傳資料公開後，才授予此 API 服務的 allUsers 角色 roles/run.invoker（Cloud Run Invoker）。更新既有服務時應確認公開權限仍符合團隊決議；不需要公開資料庫或擴大 PostgreSQL 權限。

#### 更新 Rate Limiting 部署

已驗證修訂版本 `semiconductor-api-00003-fgt` 成功部署，後續再更新正式網域 CORS。既有 API 網址與其餘環境變數不變。從專案根目錄更新服務的 CMD 範例：

```bat
gcloud run deploy semiconductor-api ^
  --source . ^
  --project PROJECT_ID ^
  --region asia-east1 ^
  --update-env-vars "API_RATE_LIMIT_REQUESTS=300,API_RATE_LIMIT_WINDOW_SECONDS=60"
```

更新既有服務時採用 --update-env-vars，以保留資料庫及 CORS 設定；正式 CORS 清單可在 Cloud Run 的環境變數頁面編輯。

### API 路由

| 方法 | 路由 | 用途 |
| --- | --- | --- |
| GET | `/companies` | 列出研究公司 |
| GET | `/companies/{tax_id}` | 依統編查詢公司基本資料 |
| GET | `/companies/{tax_id}/factories` | 查詢工廠登記資料 |
| GET | `/companies/{tax_id}/monthly-revenue` | 查詢月營收 |
| GET | `/companies/{tax_id}/announcements` | 查詢重大訊息 |
| GET | `/company-master` | 查詢共同企業主檔，提供股票代號、簡稱、市場及研究分類 |

查詢參數 `tax_id` 為八位公司統編，保留前導零。例：`GET /companies/07618057/announcements`。

| HTTP 狀態碼 | 說明 |
| --- | --- |
| 200 | 查詢成功；公司存在且無對應明細時回傳空陣列 `[]` |
| 404 | 查無指定統編的公司 |
| 405 | 不支援的 HTTP 方法，例如 POST /companies |
| 429 | GET 請求超過限流額度，依 Retry-After 標頭建議的秒數稍後重試 |
| 422 | 統編格式不符合規定 |
| 503 | 資料檔尚未就緒、資料庫查詢失敗或資料驗證失敗 |

### 共同企業主檔與缺值規則

測試網址：<http://127.0.0.1:8000/company-master>。此路由不需查詢參數，回傳 JSON 陣列。原始整合基線包含 15 家企業。

| 欄位 | 意義 | 回傳型態 |
| --- | --- | --- |
| `company_tax_id` | 八位公司統編 | 字串 |
| `stock_code` | 四位股票代號 | 字串 |
| `company_name` | 公司全名 | 字串 |
| `company_short_name` | 公司簡稱 | 字串 |
| `market` | 上市／上櫃 | `TWSE` 或 `TPEX` |
| `research_category` | 研究分類 | `equipment`、`component`、`service` 或 `null` |
| `selection_reason` | 納入研究原因 | 字串或 `null` |
| `selection_source_url` | 支持納入研究的佐證網址 | 字串或 `null` |

單筆回傳範例（實際 API 包裝成陣列）：

```json
{
  "company_tax_id": "07618057",
  "stock_code": "2467",
  "company_name": "志聖工業股份有限公司",
  "company_short_name": "志聖",
  "market": "TWSE",
  "research_category": null,
  "selection_reason": null,
  "selection_source_url": null
}
```

- API 使用 `CompanyMasterResponse`，允許三個尚待補齊的研究欄位為空值。原有 `CompanyMaster` 嚴格驗證模型保持不變。
- CSV 的空白值及 PostgreSQL NULL 轉為 JSON `null`，不自行填入推測的研究分類或佐證。Dashboard 可顯示「尚未分類」或「尚未提供」。
- 非空研究分類、網址仍按模型驗證；必要值不合法或資料來源無法讀取時回傳 HTTP 503。
- 統編、股票代號請保持字串；與其他資料串接時以 `company_tax_id` 配對，而非公司名稱。

### Dashboard 串接注意事項

- 六個 GET 路由支援本機 CSV / JSON 與 GCP PostgreSQL 查詢，已完成雲端 API 測試及 15 家企業資料對帳。既有路由及 Pydantic 模型保留。
- PostgreSQL 建置、資料匯入及更新由資料庫負責人管理。
- 月營收 API 可能以字串表示金額及增減率；Dashboard 計算前應轉換型態並保留 reporting_scope，未確認口徑不得直接當作合併營收比較。

#### Dashboard 雲端 API 串接

修改成員 C 的 `dashboard/config.js` 以下兩個設定，保留其餘既有設定：

```javascript
apiBase: "https://semiconductor-api-527232370885.asia-east1.run.app",
proxy: false,
```

Dashboard 以 HTTPS 呼叫公開 GET API，不需要 IAM Token 或資料庫憑證。從 Dashboard 儲存庫根目錄啟動本機靜態預覽：

```bat
python -m http.server 8766 --bind 127.0.0.1 --directory dashboard
```

瀏覽器開啟 <http://127.0.0.1:8766>。此方式直接讀取 config.js，不使用會產生本機代理設定的 local_preview.py 一般模式。Dashboard v0.8 已部署至 GitHub Pages（成員 C 回報），正式 Origin 的 CORS 已設定並驗證。報告使用者只需要瀏覽器及網路，不需 Python、Google Cloud CLI 或本機 Proxy。

- 正式 Dashboard：<https://tiyi8963.github.io/semiconductor-intelligence-system/dashboard/>
- 前端交付：feat/dashboard，Commit 9b942cc（成員 C 回報）。
- C 回報 50/50 項 HTTPS 測試通過、47 條實際 API 請求路徑正常、五表 2,526 筆資料對帳一致。47 條為前端實際請求路徑，不代表後端新增 47 個不同路由。
- 正式網站端到端驗收仍待成員 C 完成。

#### CORS 設定

允許來源由 `CORS_ALLOWED_ORIGINS` 環境變數控制，預設為 http://127.0.0.1:8766；多個來源使用逗號分隔，例如：

```dotenv
CORS_ALLOWED_ORIGINS=http://127.0.0.1:8766,http://localhost:8766,https://tiyi8963.github.io
```

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in CORS_ALLOWED_ORIGINS.split(",")
        if origin.strip()
    ],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)
```

- Origin 必須符合協定、主機與連接埠，不包含路徑或結尾斜線；localhost 與 127.0.0.1 是不同的來源。
- 僅允許 GET，不開啟跨來源登入憑證，不使用全來源萬用字元。
- 已新增正式前端 Origin https://tiyi8963.github.io 至 Cloud Run CORS_ALLOWED_ORIGINS，保留既有本機來源；後續變更 Origin 時須部署新修訂版本。
- CORS 是瀏覽器跨來源讀取限制，不是 API 身分驗證或防爬蟲機制。

#### CORS 與 HTTP 方法驗證

```bat
curl.exe -i -H "Origin: http://127.0.0.1:8766" https://semiconductor-api-527232370885.asia-east1.run.app/companies
curl.exe -i -H "Origin: https://example.com" https://semiconductor-api-527232370885.asia-east1.run.app/companies
curl.exe -i -X POST -H "Content-Type: application/json" -d "{}" https://semiconductor-api-527232370885.asia-east1.run.app/companies
```

2026-12-25 驗證：允許來源回傳 200 與 access-control-allow-origin: http://127.0.0.1:8766；未允許來源回傳 200 但不附加允許來源標頭；POST /companies 回傳 405 與 allow: GET。本機 GET 預檢及錯誤來源／方法預檢也已於原回歸測試驗證。

#### 正式 GitHub Pages 網域驗證

```bat
curl.exe -s -D - -o NUL -H "Origin: https://tiyi8963.github.io" https://semiconductor-api-527232370885.asia-east1.run.app/companies
curl.exe -i -X OPTIONS -H "Origin: https://tiyi8963.github.io" -H "Access-Control-Request-Method: GET" https://semiconductor-api-527232370885.asia-east1.run.app/companies
```

2026-12-25 正式來源 GET 及 OPTIONS 均回傳 HTTP 200；兩者帶有正確的 Access-Control-Allow-Origin，且 OPTIONS 回應允許 GET。GET 回應亦暴露 Retry-After 標頭供跨來源前端讀取。

### API Rate Limiting

在 company_api.py 使用執行緒安全的滑動時間視窗（Sliding Window）Middleware，不需要 Redis、額外 Python 套件或其他基礎設施。每個 Python 程序共享 60 秒內 300 次 GET 的額度，包含 API 及文件等 GET 路徑；OPTIONS 與非 GET 請求不扣除額度，原有非 GET 方法處理維持不變。超出限制在執行路由及資料查詢前回傳 HTTP 429，包含 Retry-After（建議等待秒數）與 Cache-Control: no-store。

```dotenv
API_RATE_LIMIT_REQUESTS=300
API_RATE_LIMIT_WINDOW_SECONDS=60
```

CORS Middleware 包住限流 Middleware，使允許來源可讀取 429 狀態及 Retry-After 標頭。Swagger 六條 GET 路由均記載 429。

限流額度是每個 Python 程序由所有使用者共享，不是每位使用者／IP 或整個 Cloud Run 的全域上限。擴縮容或程序重新啟動可能改變實際可用額度或重置計數，429 回應本身仍可能產生運算及流量費用。這個機制不能保證雲端費用上限，也不能完整防禦惡意大量流量。Dashboard 遇到 429 應依 Retry-After 稍後重試，避免密集重試。

### 自動化測試

#### 原功能回歸測試（檔案模式）

```bat
set COMPANY_DATA_SOURCE=files
python -m unittest test_backend -v
```

目前共 15 項測試，保留原本 V2 資料清洗及輸出、分頁完整性、官方回應錯誤分類、共同名單、Pydantic、原有 API 路由、CSV / JSON 異常及重大訊息錯誤處理；新增企業主檔正常回應與缺值驗證（`test_company_master`）、企業主檔錯誤處理（`test_company_master_errors`），並更新 Swagger 六條路由及回傳模型驗證。另新增兩項 CORS 測試：

| 測試函式 | 驗證內容 |
| --- | --- |
| `test_cors_preflight` | 允許的 Dashboard 來源 GET 預檢回傳 200；未授權來源或 POST 預檢回傳 400 |
| `test_cors_get` | 實際 GET 回應對允許來源包含正確的 CORS 標頭，對未授權來源不附加允許來源標頭 |

測試使用暫存資料及模擬官方回應，不需啟動 Uvicorn、連線政府 API 或 PostgreSQL。

本機回歸測試結果：2026-12-24 與後續 Cloud Run 部署前的檔案模式回歸測試均為 15/15 通過。

#### Rate Limiting 測試

```bat
set COMPANY_DATA_SOURCE=files
python -m unittest test_backend test_rate_limit -v
```

新增 9 項測試，涵蓋滑動視窗、額度恢復、並行請求、非法設定、429 回應與不執行下游查詢、GET 路徑共享額度、CORS 與 Retry-After、OPTIONS 與 POST，以及 Swagger 429 文件。使用本機 ASGI 測試，不需要 Uvicorn、資料庫或對公開 API 發送大量請求。

2026-12-25 本機原回歸與限流合計 24/24 通過（0.332 秒，使用者端）。雲端 Swagger 已確認 429 文件；尚未對公開服務進行超額流量壓力測試。

#### PostgreSQL API 整合測試與資料對帳

完整對帳需要直接查詢 PostgreSQL，採用本機 proxy 模式時須保持 Cloud SQL Auth Proxy（5433）運行。API 可選擇本機 FastAPI 或 Cloud Run。

本機模式須另外啟動本機 FastAPI：

```bat
set DB_CONNECTION_MODE=proxy
set API_BASE_URL=http://127.0.0.1:8000
python test_backend_postgres.py
```

雲端公開 API 模式不需本機 FastAPI 或 Cloud Run Proxy：

```bat
set DB_CONNECTION_MODE=proxy
set API_BASE_URL=https://semiconductor-api-527232370885.asia-east1.run.app
python test_backend_postgres.py
```

測試涵蓋公司清單、單一公司、共同企業主檔、工廠、月營收、重大訊息、404、422，以及五表完整 API 資料內容對帳。對帳依 PostgreSQL 型別轉換後的 API 回傳內容比對，忽略資料列順序，使用唯讀帳號。

2026-12-25 Cloud Run 公開 API 驗收結果：

| 測試項目 | 結果 |
| --- | --- |
| 檔案模式回歸測試 | 15/15 通過 |
| Cloud Run PostgreSQL 模式整合測試（限流部署後） | 9/9 通過（27.948 秒） |
| Rate Limiting 自動化測試 | 9/9 通過 |
| 後端自動化測試合計 | 33/33 通過（本機 24 項、雲端 9 項分開執行） |
| POST /companies | 405 Method Not Allowed |
| 公開 API 無痕視窗存取 | 通過 |
| CORS 指定來源及未允許來源 | 通過 |
| 正式 GitHub Pages GET／OPTIONS | 均為 HTTP 200，允許正式 Origin |
| 雲端 Swagger 429 文件 | 已確認 |
| API 與 PostgreSQL 資料內容對帳 | 2,526 筆通過 |

| 資料表 | 本次對帳筆數 |
| --- | ---: |
| companies | 15 |
| company_master | 15 |
| factories | 34 |
| monthly_revenue | 879 |
| announcements | 1,583 |
| 合計 | 2,526 |

上述筆數與時間僅描述本次測試庫快照及測試環境，不代表固定資料量或效能保證。雲端 API 與 PostgreSQL 資料內容一致；尚未驗證所有原始爬蟲檔案逐欄對帳及 Dashboard 正式整合。測試完成後可關閉本機 Proxy，不影響 Cloud Run。

### 安全與權限

- `.env`、Google ADC 憑證、服務帳號金鑰及含個人帳號的本機測試檔不得提交至 GitHub；只提交 `.env.example`。個人連線測試與專案專用除錯設定不納入此次部署程式碼。
- Proxy 僅在本機回環位址提供開發連線，不使用公開監聽位址。
- 公開的是 Cloud Run GET API，而非 PostgreSQL 的存取權限。爬蟲資料匯入、更新與建表由資料庫負責人管理。
- 2026-12-25 Cloud SQL Studio 查核：服務帳號對 public 的五張業務資料表 SELECT 均為 true，INSERT、UPDATE、DELETE、TRUNCATE 均為 false；角色查詢顯示服務帳號及 cloudsqliamserviceaccount 均無 SUPERUSER、CREATEROLE、CREATEDB、BYPASSRLS 屬性。
- 資料庫 CONNECT 與 public schema USAGE 為 true；資料庫 CREATE（建立 schema）、public schema CREATE（建立物件）及 public 資料表擁有者角色測試均為 false。上述確認範圍為此資料庫的五張業務表及已查核的角色／schema 權限，不代表對所有資料庫物件或所有潛在權限的完整稽核。
- 公開 API 可被任何 HTTP 用戶端呼叫，CORS 無法阻擋 curl 或其他伺服器端程式。團隊須確認所有回傳欄位均可公開。
- 最小執行個體 0、最大執行個體 2，不代表費用上限。依部署負責人確認，已設定 Cloud Run 每月 US$5 預算警示，實際支出門檻為 50%／80%／100%；已部署每程序限流。預算警示並非強制停用或費用上限，仍應持續監控。
- 如需恢復私人 API，移除該 Cloud Run 服務的 allUsers Cloud Run Invoker 授權，並確認不存在其他公開存取設定。

### 資料來源與後續工作

- 商工資料來源：經濟部商業發展署，商工行政資料開放平臺「公司登記基本資料－應用一」，依政府資料開放授權條款第 1 版提供；實際來源與擷取時間見批次品質報告。
- 共同交換欄位：`docs/team_data_fields_draft_v0.1_hackmd.md`（團隊整合版本）。
- 資料庫設計及操作驗收：[`docs/database_design.md`](https://github.com/tiyi8963/semiconductor-intelligence-system/blob/feat/database/docs/database_design.md)、[`docs/database_runbook.md`](https://github.com/tiyi8963/semiconductor-intelligence-system/blob/feat/database/docs/database_runbook.md)。

### 後續工作

- [x] FastAPI 串接 Cloud SQL PostgreSQL。
- [x] Docker 容器建構及 Cloud Run 部署。
- [x] Cloud SQL Connector 與 IAM 驗證。
- [x] 公開 API 存取、POST 拒絕及 CORS 測試。
- [x] 雲端 API 整合測試與完整資料對帳。
- [x] 查核五張業務表讀寫權限、角色高階權限及 schema 建立／資料表擁有者角色。
- [ ] 持續確認公開欄位範圍及其他未涵蓋的資料庫權限。
- [x] 初版 feat/backend-cloudrun 已 Push 並建立新版 Pull Request，舊版 PR 已關閉。
- [ ] 提交 Rate Limiting 與本次文件更新至 feat/backend-cloudrun。
- [x] Dashboard 正式 API 串接及 GitHub Pages 部署（成員 C 回報）。
- [x] 正式 Origin CORS 設定及 GET／OPTIONS 驗證。
- [x] 設定 Cloud Run 預算警示、實作與部署 Rate Limiting。
- [ ] 持續監控流量與費用。
- [ ] 系統整合驗收。
