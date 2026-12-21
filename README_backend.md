## 成員 B：商工資料蒐集、清洗與 FastAPI 後端

負責經濟部商工登記資料的擷取、清洗、欄位驗證及後端 API。現階段使用團隊整合後的 CSV / JSON 提供查詢服務；PostgreSQL 建置由資料庫負責人處理，後續再配合資料庫及 Dashboard 串接。

### 主要程式

| 檔案 | 用途 |
| --- | --- |
| `gcis_companies_v2.py` | 商工登記資料擷取與清洗（V2.0.1） |
| `schemas.py` | Pydantic 資料模型與欄位驗證 |
| `company_api.py` | FastAPI 公司、工廠、月營收、重大訊息及共同企業主檔查詢與 CORS 設定 |
| `test_backend.py` | V2 ETL、資料模型及 API 自動化測試 |
| `requirements.txt` | 專案 Python 套件清單 |

### 執行環境

以下指令以 Windows CMD 為例，請在專案根目錄執行。若已建立並啟用 `.venv`，可跳過前兩個指令。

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

後端預設讀取專案根目錄下的團隊正式交換資料：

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
python -m uvicorn company_api:app --reload
```

- Swagger UI：<http://127.0.0.1:8000/docs>
- OpenAPI 規格：<http://127.0.0.1:8000/openapi.json>
- 結束服務：`Ctrl+C`

#### 使用獨立測試資料夾

在專案根目錄的 Windows CMD 執行：

```bat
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
| 422 | 統編格式不符合規定 |
| 503 | 必要資料檔尚未就緒、無法讀取或驗證失敗 |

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
- CSV 的空白值轉為 JSON `null`，不自行填入推測的研究分類或佐證。Dashboard 可顯示「尚未分類」或「尚未提供」。
- 非空研究分類、網址仍按模型驗證；必要值不合法或檔案無法讀取時回傳 HTTP 503。
- 統編、股票代號請保持字串；與其他資料串接時以 `company_tax_id` 配對，而非公司名稱。

### Dashboard 串接注意事項

- 六個 GET 路由已可提供本機 CSV / JSON 查詢，`/company-master` 已完成 15 家企業的本機資料回傳檢查。
- 本機 CORS 已設定完成，允許 Dashboard 開發來源 `http://127.0.0.1:8766`；正式 GCP 前端網址待確認後另行加入。
- PostgreSQL 建置由其他組員負責；目前測試不需資料庫。後續資料庫串接及完整 Dashboard 整合仍待驗收。
- 月營收 API 目前可能以字串表示金額和增減率；Dashboard 計算前應確認型態並轉換，且保留 `reporting_scope`，未確認口徑不得當作合併營收直接比較。

#### CORS 設定與本機串接

| 服務 | 本機網址 |
| --- | --- |
| Dashboard（成員 C） | `http://127.0.0.1:8766` |
| FastAPI | `http://127.0.0.1:8000` |

`company_api.py` 已加入 `CORSMiddleware`：

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8766"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)
```

- 允許來源需完全符合協定、主機及 Port；`localhost` 與 `127.0.0.1` 為不同來源。
- 目前僅允許 GET 跨來源查詢，不開啟跨來源登入憑證。CORS 是瀏覽器讀取跨來源回應的限制，不是 API 身分驗證。
- 正式 GCP 前端網址確認後，再將其加入 `allow_origins`，並重新啟動或部署後端；不使用全來源萬用字元。
- `127.0.0.1` 代表各自的電腦。成員 C 在自己的電腦上測試時，需同步啟動 FastAPI 並準備正式交換資料。

啟動 FastAPI 後，在另一個 Windows CMD 視窗執行預檢：

```bat
curl.exe -i -X OPTIONS http://127.0.0.1:8000/company-master -H "Origin: http://127.0.0.1:8766" -H "Access-Control-Request-Method: GET"
```

本機已驗證以下回應：

```text
HTTP/1.1 200 OK
access-control-allow-origin: http://127.0.0.1:8766
access-control-allow-methods: GET
```

預檢通過表示瀏覽器可使用該來源發送允許的 GET 查詢；實際 Dashboard 畫面及資料處理仍需雙方串接測試。

### 自動化測試

```bat
python -m unittest test_backend -v
```

目前共 15 項測試，保留原本 V2 資料清洗及輸出、分頁完整性、官方回應錯誤分類、共同名單、Pydantic、原有 API 路由、CSV / JSON 異常及重大訊息錯誤處理；新增企業主檔正常回應與缺值驗證（`test_company_master`）、企業主檔錯誤處理（`test_company_master_errors`），並更新 Swagger 六條路由及回傳模型驗證。另新增兩項 CORS 測試：

| 測試函式 | 驗證內容 |
| --- | --- |
| `test_cors_preflight` | 允許的 Dashboard 來源 GET 預檢回傳 200；未授權來源或 POST 預檢回傳 400 |
| `test_cors_get` | 實際 GET 回應對允許來源包含正確的 CORS 標頭，對未授權來源不附加允許來源標頭 |

測試使用暫存資料及模擬官方回應，不需啟動 Uvicorn、連線政府 API 或 PostgreSQL。

本機執行結果（2026-12-21）：`Ran 15 tests in 0.300s`、`OK`。自動化測試全部通過，但不代表所有公司資料逐筆對帳、線上政府 API、資料庫或雲端部署已完成驗收。

### 資料來源與後續工作

- 商工資料來源：經濟部商業發展署，商工行政資料開放平臺「公司登記基本資料－應用一」，依政府資料開放授權條款第 1 版提供；實際來源與擷取時間見批次品質報告。
- 共同交換欄位：`docs/team_data_fields_draft_v0.1_hackmd.md`（團隊整合版本）。
- 後續：提交本次更新至 `backend` 分支、通知 Dashboard 負責人進行本機串接、確認正式 GCP 前端網址後更新 CORS，以及與資料庫負責人確認資料存取介面並進行完整整合驗收。
