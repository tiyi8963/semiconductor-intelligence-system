## 成員 B：商工資料蒐集、清洗與 FastAPI 後端

負責經濟部商工登記資料的擷取、清洗、欄位驗證及後端 API。現階段使用團隊整合後的 CSV / JSON 提供查詢服務；PostgreSQL 建置由資料庫負責人處理，後續再配合資料庫及 Dashboard 串接。

### 主要程式

| 檔案 | 用途 |
| --- | --- |
| `gcis_companies_v2.py` | 商工登記資料擷取與清洗（V2.0.1） |
| `schemas.py` | Pydantic 資料模型與欄位驗證 |
| `company_api.py` | FastAPI 公司、工廠、月營收及重大訊息查詢 |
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

後端預設讀取團隊正式交換資料（需先完成 `company_api.py` 資料路徑更新）：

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

若目前分支尚未包含上述資料，請先取得團隊整合版本的資料檔。`company_master.csv` 是研究名單；API 公司清單實際讀取 `companies.json`，其他三類明細則讀取對應 CSV。

```bat
python -m uvicorn company_api:app --reload
```

- Swagger UI：<http://127.0.0.1:8000/docs>
- OpenAPI 規格：<http://127.0.0.1:8000/openapi.json>
- 結束服務：`Ctrl+C`

可透過 `COMPANY_DATA_DIR` 環境變數指定其他資料目錄；`COMPANIES_FILE` 可另外指定公司 JSON 檔。以下為 Windows CMD 範例，僅需在使用非預設目錄時設定：

```bat
set "COMPANY_DATA_DIR=E:\path\to\processed"
python -m uvicorn company_api:app --reload
```

### API 路由

| 方法 | 路由 | 用途 |
| --- | --- | --- |
| GET | `/companies` | 列出研究公司 |
| GET | `/companies/{tax_id}` | 依統編查詢公司基本資料 |
| GET | `/companies/{tax_id}/factories` | 查詢工廠登記資料 |
| GET | `/companies/{tax_id}/monthly-revenue` | 查詢月營收 |
| GET | `/companies/{tax_id}/announcements` | 查詢重大訊息 |

查詢參數 `tax_id` 為八位公司統編，保留前導零。例：`GET /companies/07618057/announcements`。

| HTTP 狀態碼 | 說明 |
| --- | --- |
| 200 | 查詢成功；公司存在且無對應明細時回傳空陣列 `[]` |
| 404 | 查無指定統編的公司 |
| 422 | 統編格式不符合規定 |
| 503 | 必要資料檔尚未就緒、無法讀取或驗證失敗 |

### 自動化測試

```bat
python -m unittest test_backend -v
```

目前新版測試共 11 項，涵蓋 V2 資料清洗及輸出、分頁完整性、官方回應錯誤分類、共同名單、Pydantic、五個 API 路由、CSV / JSON 異常、重大訊息錯誤處理及 Swagger 文件。測試使用暫存資料及模擬官方回應，不需啟動 Uvicorn 或連線 PostgreSQL。

預期全部通過時顯示 `Ran 11 tests` 及 `OK`。自動化測試通過不代表正式資料查詢、線上政府 API 或部署已完成驗收。

### 資料來源與後續工作

- 商工資料來源：經濟部商業發展署，商工行政資料開放平臺「公司登記基本資料－應用一」，依政府資料開放授權條款第 1 版提供；實際來源與擷取時間見批次品質報告。
- 共同交換欄位：`docs/team_data_fields_draft_v0.1_hackmd.md`（團隊整合版本）。
- 後續：驗證正式資料查詢、與資料庫負責人確認資料存取介面、與 Dashboard 負責人確認 API 回傳格式並進行整合測試。
