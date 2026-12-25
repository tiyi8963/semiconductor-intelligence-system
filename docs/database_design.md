# 台灣半導體設備產業競爭情報分析系統｜五表設計 v1

2026-12-23 已在 PostgreSQL 18.7 測試庫完成五表建置、匯入及對帳。正式環境待確認。

資料庫為 `semiconductor_intelligence`，五張表使用 `public`。目標相容 PostgreSQL 16～18。此版保存一組完整交換資料，營收可涵蓋多月，沒有另建歷史批次表。建表順序、實測範圍與後端交接見[操作與驗收手冊](database_runbook.md)。

## 先看一家公司如何串起四種資料

從主檔的一個統編出發，分別查公司、工廠、營收、公告。假設一家公司有 3 間工廠與 2 個月營收，直接把兩組明細按統編接在一起會得到 6 列，每月營收被算 3 次。要先在各表依分析單位彙總，再接回主檔。

```mermaid
erDiagram
    company_master ||--o| companies : "公司登記"
    company_master ||--o{ factories : "工廠"
    company_master ||--o{ monthly_revenue : "統編及股號"
    company_master ||--o{ announcements : "統編及股號"
    company_master {
        text company_tax_id PK
        text stock_code UK
    }
    companies {
        text company_tax_id PK, FK
    }
    factories {
        text factory_registration_id PK
        text company_tax_id FK
        text factory_operator_tax_id
    }
    monthly_revenue {
        text company_tax_id PK, FK
        text stock_code FK
        text revenue_month PK
        text reporting_scope PK
    }
    announcements {
        text source_record_id PK
        text company_tax_id FK
        text stock_code FK
        text announcement_id
    }
```

圖只列關鍵欄位。PK 是主鍵，FK 是外鍵，UK 表示唯一。每筆明細必須能找到一家公司。從主檔看，登記資料在建表限制下有零或一筆，完整交付另要求每家公司恰有一筆且全名一致。其他明細可有零到多筆。

| CSV 路徑（從 Repo 根目錄算起） | 同名資料表每列的意義 | 唯一性 |
|---|---|---|
| `data/company_master.csv` | 一家研究公司 | 統編主鍵，股號唯一，另宣告統編＋股號唯一供外鍵引用 |
| `data/processed/companies.csv` | 一家公司當次登記資料 | 統編主鍵 |
| `data/processed/factories.csv` | 一筆工廠登記 | 工廠登記編號主鍵 |
| `data/processed/monthly_revenue.csv` | 一家公司一個月一種申報口徑 | 統編＋月份＋口徑為一組主鍵 |
| `data/processed/announcements.csv` | 一則重大訊息 | 完整來源鍵為主鍵 |

## 已確認的資料與關聯

依[共同欄位草案](team_data_fields_draft_v0.1_hackmd.md)、整合版 [main](https://github.com/tiyi8963/semiconductor-intelligence-system/tree/a78a547de2d88af0f35ebdeccbd5f705bd52d6c8) 及[前後端提案](https://github.com/tiyi8963/semiconductor-intelligence-system/blob/81551e28bb4128dc10f5e4f7ec52d8724d8cbd15/docs/dashboard_api_handoff.md)。這次 main 的五份檔案依上表順序各有 15、15、34、879、1,583 筆，僅供辨識快照。每次驗收重新讀檔計數。

- 公司與工廠以統編指回主檔。工廠只納入同統編，不靠地址或簡稱擴大，也不加年度限制。
- 營收和公告以 `(company_tax_id, stock_code)` 一起參照主檔。兩個代碼分別存在仍可能配錯，例如把甲公司的統編配上乙公司的股號。單獨再加統編外鍵沒有額外保障。
- 營收的 `unknown` 保留。本次 701 筆尚未確認口徑，不能作為已確認的合併營收比較。缺月份不補零。來源單位 UNKNOWN 無法核實元金額時阻擋匯入。
- 儲存公告完整鍵。依 [C 的解析邏輯](https://github.com/tiyi8963/semiconductor-intelligence-system/blob/a43744f55239fe5184f7540dd74c3a5f614475d5/member_c/scripts/etl_announcements.py#L39-L49)，鍵為 `TYPEK:co_id:spoke_date:spoke_time:seq_no`，依序為來源市場、股號、發言日、原生時間、序號。市場取來源，不拿主檔現行市場硬套。1,583 筆只有 16 種序號，完整鍵均唯一。27 筆時間不足六碼，核對時左補零，儲存時保留原鍵。
- 鍵不含擷取批次。對照 C 的 20261130T090621091840+0800 與 20261130T090802930516+0800 兩批 2026-10 列表，共同 14 家的 19 個鍵完全相同，也都出現在正式檔。這只驗證同日小樣本。轉板、更正、時間格式改變均可能換鍵。相同股號、日期、標準時間與序號卻有不同鍵時送人工確認，不自動合併。

## 暫定決策與待確認事項

1. 主檔的 `research_category`、`selection_reason`、`selection_source_url` 暫可為 NULL，本次快照各缺 15 筆。[後端 9d35e09 的模型](https://github.com/tiyi8963/semiconductor-intelligence-system/blob/9d35e095a9b20ea96c9e8a0a77140396e88bb10a/schemas.py#L89-L105)中，`CompanyMaster` 仍要求必填，`GET /company-master` 使用的 `CompanyMasterResponse` 已允許三欄回傳 JSON null。待串接時核對實際回應與前端顯示。
2. 公告來源鍵由通用可空收緊為必填。工廠依品質報告要求來源檔與原生鍵。完整檔案有任何缺鍵、重複、錯配就停下核對。修正申報、口徑轉正、分類補齊或公告更正需要另核准更新方式，不能直接重匯累加。
3. 正式環境仍須確認版本、權限、連線、UTF-8 與備援配置。備份需保留五表一致性、對應的輸入指紋及版本，還原後重做對帳。同步與手動切換另行演練。

## 資料字典與 CSV 對照

輸入欄名與 SQL 欄名逐欄相同，欄序可不同。下列四張明細表各自再附最後八欄，沒有第六張表。只有空欄可對應 NULL，必填空欄與替代文字送待確認。所有識別碼及原文按字串保留，含前導零、原文空白、換行。完整日用 YYYY-MM-DD，月份用 YYYY-MM，不虛構日期。時間戳保留時間點，原始時區字面值可回查 CSV。金額欄已是元，不再乘千。比例用精確十進位，12.5 表示 12.5%，比較基期為零或缺少時比率留空。

### company_master

| CSV → 同名 SQL 欄位 | PostgreSQL | 可為 NULL | 意義與規則 |
|---|---|---|---|
| `company_tax_id` | text | 否 | 公司統編，八位數字，主鍵 |
| `stock_code` | text | 否 | 股票代號，四位數字，唯一 |
| `company_name` | text | 否 | 商工登記全名 |
| `company_short_name` | text | 否 | 研究簡稱，不作關聯鍵 |
| `market` | text | 否 | 目前市場，TWSE 或 TPEX |
| `research_category` | text | 可 | 主要研究分類，equipment、component 或 service |
| `selection_reason` | text | 可 | 納入研究的理由 |
| `selection_source_url` | text | 可 | 支持理由的公開網址 |

### companies

| CSV → 同名 SQL 欄位 | PostgreSQL | 可為 NULL | 意義與規則 |
|---|---|---|---|
| `company_tax_id` | text | 否 | 公司統編，主鍵兼外鍵 |
| `company_name` | text | 否 | 正式全名，與主檔對帳 |
| `company_status` | text | 否 | 公司現況 |
| `capital_stock_twd` | bigint | 否 | 資本總額，非負整數元 |
| `paid_in_capital_twd` | bigint | 否 | 實收資本額，非負整數元 |
| `responsible_name` | text | 否 | 登記負責人，勿當作執行長 |
| `company_address_raw` | text | 否 | 原始公司地址 |
| `company_address_clean` | text | 否 | 整理後公司地址 |
| `company_setup_date_raw` | text | 否 | 原始公司設立日 |
| `company_setup_date` | date | 否 | 公司設立日 |
| `company_change_date_raw` | text | 可 | 原始最後異動日 |
| `company_change_date` | date | 可 | 最後異動日 |
| `register_authority` | text | 可 | 登記機關 |

### factories

| CSV → 同名 SQL 欄位 | PostgreSQL | 可為 NULL | 意義與規則 |
|---|---|---|---|
| `company_tax_id` | text | 否 | 研究公司統編，外鍵 |
| `factory_operator_tax_id` | text | 否 | 登記主體統編，本版等於研究公司統編 |
| `factory_registration_id` | text | 否 | 工廠登記編號，主鍵，保留字母和前導零 |
| `factory_name` | text | 否 | 工廠名稱，可重複 |
| `address_raw` | text | 否 | 原始工廠地址 |
| `address_clean` | text | 否 | 整理後工廠地址 |
| `county_city` | text | 可 | 縣市 |
| `district` | text | 可 | 鄉鎮市區 |
| `industry_raw` | text | 可 | 產業分類原文，不拆分 |
| `products_raw` | text | 可 | 主要產品原文，不拆分 |
| `registration_status` | text | 否 | 工廠登記狀態 |
| `registration_date_raw` | text | 可 | 原始登記核准日 |
| `registration_date` | date | 可 | 登記核准日 |
| `establishment_approval_date_raw` | text | 可 | 原始設立核准日 |
| `establishment_approval_date` | date | 可 | 設立核准日，不以登記日替代 |

### monthly_revenue

| CSV → 同名 SQL 欄位 | PostgreSQL | 可為 NULL | 意義與規則 |
|---|---|---|---|
| `company_tax_id` | text | 否 | 公司統編，主鍵第 1 欄、配對外鍵 |
| `stock_code` | text | 否 | 股票代號，配對外鍵 |
| `revenue_month` | text | 否 | 營收年月，主鍵第 2 欄 |
| `reporting_scope` | text | 否 | 申報口徑，主鍵第 3 欄，consolidated、individual 或 unknown |
| `monthly_revenue_raw` | text | 否 | 原始當月營收，按來源單位核對 |
| `source_revenue_unit` | text | 否 | TWD 或 TWD_THOUSAND，UNKNOWN 送待確認 |
| `monthly_revenue_twd` | bigint | 否 | 當月營收，元 |
| `previous_month_revenue_twd` | bigint | 可 | 上月營收，元 |
| `previous_year_same_month_revenue_twd` | bigint | 可 | 去年同月營收，元 |
| `ytd_revenue_twd` | bigint | 可 | 當年累計，元 |
| `previous_year_ytd_revenue_twd` | bigint | 可 | 去年同期累計，元 |
| `mom_growth_pct` | numeric | 可 | 月增率，百分點 |
| `yoy_growth_pct` | numeric | 可 | 年增率，百分點 |
| `revenue_note` | text | 可 | 營收備註 |

### announcements

| CSV → 同名 SQL 欄位 | PostgreSQL | 可為 NULL | 意義與規則 |
|---|---|---|---|
| `company_tax_id` | text | 否 | 公司統編，配對外鍵 |
| `stock_code` | text | 否 | 股票代號，配對外鍵 |
| `announcement_id` | text | 可 | 來源序號，可重複 |
| `announcement_date` | date | 否 | 發言日 |
| `announcement_time` | time | 可 | 發言當地時間 HH:MM:SS，不推定時區 |
| `announcement_title` | text | 否 | 公告主旨 |
| `announcement_url` | text | 否 | 公告定位網址 |
| `announcement_content` | text | 可 | 公告本文，保留換行 |
| `event_date` | date | 可 | 事實發生日，不以發言日代填 |
| `announcement_category` | text | 可 | 公告類別或條款 |

### 四張明細表共用的來源欄位

| CSV → 同名 SQL 欄位 | PostgreSQL | 可為 NULL | 意義與規則 |
|---|---|---|---|
| `source_name` | text | 否 | 來源名稱 |
| `source_url` | text | 否 | 實際來源網址 |
| `source_file` | text | 工廠除外 | 原始檔名或路徑，工廠必填 |
| `source_record_id` | text | 僅公司、營收 | 原生識別碼，工廠必填，公告必填且為主鍵 |
| `source_as_of` | date | 可 | 來源明示的資料截至日 |
| `source_period` | text | 可 | 來源明示的快照年月 |
| `retrieved_at` | timestamptz | 否 | 含時區的擷取時間，保留時間點 |
| `quality_flags` | text | 可 | 品質旗標，多個用分號分隔 |
