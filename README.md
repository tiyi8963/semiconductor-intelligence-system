# semiconductor-intelligence-system
台灣半導體設備產業競爭情報分析系統

## 成員 A：工廠資料蒐集與清洗

目前完成共同名單 15 家公司的工廠資料整理。資料庫、API、Dashboard 與雲端備援屬後續團隊工作。

### 執行環境

- 目前使用 Python 3.15.0、Pandas 3.1.1。
- 指令以 Windows CMD 為例，請先將終端機切換到這份 Repo 的根目錄。

```bat
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
```

### 清洗流程

| 順序 | 程式 | 用途 |
| --- | --- | --- |
| 01 | `scripts/01_clean_factory_data.py` | 讀取保存的官方 ZIP、依統編篩選 15 家公司、整理文字及欄位名稱 |
| 02 | `scripts/02_clean_factory_dates.py` | 轉換民國日期，保留空白並標記異常 |
| 03 | `scripts/03_clean_factory_locations.py` | 整理地址、縣市與鄉鎮市區 |
| 04 | `scripts/04_finalize_factory_data.py` | 補來源欄位、核對來源並輸出正式資料及品質報告 |

各程式會依自身位置自動找到專案資料夾，不需修改成個人的 C 槽路徑。
第一步直接讀取 `data/raw/` 保存的官方 ZIP，檔名由同資料夾的來源紀錄指定，不需先解壓縮，也不依賴 Repo 外的 CSV。

完成環境準備後，依序執行下列四個指令；每一步成功後再執行下一步：

```bat
python scripts\01_clean_factory_data.py
python scripts\02_clean_factory_dates.py
python scripts\03_clean_factory_locations.py
python scripts\04_finalize_factory_data.py
```

最後一步預期顯示 `PASS`、15 家公司、34 筆紀錄、23 欄、20 / 20 項檢查通過。
這四支 Python 程式只處理本機資料；Commit、Push 與 PR 另由 Git 操作。

### 中間結果與本機學習檔案

- 第一至三步會依序建立 `factories_step01.csv`、`factories_step02.csv`、`factories_step03.csv`。
- 日期、地址待確認清單也由程式產生；只有欄位名稱、沒有資料列，代表本次沒有該類異常。
- 這些中間 CSV 已由 `.gitignore` 排除，組員依序執行四支程式即可重新產生。
- 原本讀取、篩選與檢查的三支學習程式保留在本機 `local_tests/`，以 `test_01`～`test_03` 命名，不納入提交。
- 重新編號只調整檔案與階段命名，正式清洗結果仍為 `data/processed/factories.csv`。

### 交付檔案

- `data/processed/factories.csv`：正式清洗結果，15 家公司、34 筆工廠紀錄、23 欄。
- `reports/factory_quality_report.txt`：最終檢查、來源追溯、缺值說明與使用範圍。
- `data/raw/factory_source_metadata.json`：實際下載網址、擷取時間與來源版本比對紀錄。
- `data/raw/` 內的官方 ZIP：保留下載版本，避免日後網站更新後無法重現。
- `docs/team_data_fields_draft_v0.1_hackmd.md`：共同欄位草案。

### 日期與來源說明

- 擷取時間記錄的是重新取得同內容官方檔案的實際時間，與清洗執行時間分開。
- 官方未明確提供快照截止日與期別，因此 `source_as_of`、`source_period` 留空；不依 `11510.csv` 檔名推定。
- 29 筆工廠設立核准日期原本未提供，保留空白，不使用其他日期代填。
- 資料只包含以相同公司統編匹配的工廠紀錄，不是所有子公司、歷年或全球工廠。
- 縣市與行政區對照只涵蓋目前 34 筆資料；新增地區需要核對後擴充。

### 讀取正式 CSV

```python
import pandas as pd

factories = pd.read_csv(
    "data/processed/factories.csv",
    encoding="utf-8-sig",
    dtype="string",
    keep_default_na=False,
)
```

CSV 不保存型態；統編、工廠編號等識別碼應以字串讀取，避免遺失前導零。
資料來源為經濟部產業發展署「登記工廠名錄」，官方資料集為 [政府資料開放平臺 6569](https://data.gov.tw/dataset/6569)，依政府資料開放授權條款第 1 版提供；使用時應標示來源。
