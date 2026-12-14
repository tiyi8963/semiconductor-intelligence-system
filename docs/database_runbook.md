# 五表操作與驗收手冊

先讀[五表設計與 ERD](database_design.md)。目前只有離線結果。暫定 PostgreSQL 18，實際部署版本待伺服器環境確認。

以下以 Windows CMD 為例，在開啟 `semiconductor-intelligence-system` 的 Antigravity 終端機操作。請先確認所在目錄有本專案的 `scripts`、`docs`、`sql` 和既有 `.venv`。不用重建虛擬環境。

## 1. 現在可做的練習

先驗證程式怎麼處理前導零、缺值與錯誤資料。這個指令用虛構資料，不需要五份正式檔，也不連線。

```bat
.venv\Scripts\python.exe -I -B -X utf8 tests\test_import_snapshot.py -v
```

`-I` 隔離個人的 Python 搜尋路徑，`-B` 避免產生位元碼快取，`-X utf8` 使用 UTF-8，`-v` 顯示每項測試名稱。模擬游標只核對程式分支和預期呼叫順序，無法證明真正的鎖、SQL、提交或回滾可用。

## 2. 取得同一版本後，先只檢查 CSV

這次使用 GitHub `main` 的 [a78a547](https://github.com/tiyi8963/semiconductor-intelligence-system/tree/a78a547de2d88af0f35ebdeccbd5f705bd52d6c8/data) 隔離副本，沒有把整合資料寫回工廠分支。`feat/factory-data` 單獨只有工廠正式檔，直接使用預設目錄會列出四個缺檔。請使用團隊確認的同版完整快照。不要把不同批次或不同分支的零散檔案湊在一起，也不要用中間 CSV 代替。

若五份檔案已在目前 Repo 的 [data 對應位置](database_design.md)，不用指定路徑。程式從自身位置定位 data。

```bat
.venv\Scripts\python.exe -I -B -X utf8 scripts\import_snapshot.py --check
```

若是獨立取得的正式資料，以下範例把 `..\snapshot\data` 換成實際目錄。該目錄要同時含有 `company_master.csv` 和 `processed` 子目錄。相對路徑從執行指令的位置算起。後續每次都要帶相同的 `--data-dir`，否則會回到預設值。

```bat
.venv\Scripts\python.exe -I -B -X utf8 scripts\import_snapshot.py --check --data-dir "..\snapshot\data"
```

預設等同 `--check`。僅讀取 CSV，不讀 JSON，不執行清洗。Python 標準函式庫的 csv 模組處理 BOM、引號與跨行本文，轉型前每欄都是字串。來源保持原樣。

- 先核對檔案是否齊全，主檔若有錯先修正來源交付問題，再進行子表關聯核對。每份檔案須有正確標頭與至少一筆資料。若未來有合理的整檔零筆情境，先確認搜尋範圍與擷取結果。
- 檢查欄位與 [資料字典](database_design.md) 一致、必要值、合法日期、來源鍵、單位、成長率基期、主鍵唯一及跨表對應。檢查只判斷檔案內部一致性，五份同時少一家公司仍可能彼此吻合，需另核對研究名單與交付版本。
- 有問題時，終端機列出待確認清單。列號為該筆 CSV 在原檔結束的實體行，多行公告須往前看至紀錄開頭。先找資料負責人核實，勿改寫正式檔或自行補值。程式不產生含資料列的錯誤檔。
- 通過時，保存終端機的版本、五份 SHA-256 指紋、筆數、各欄 NULL 數、營收月份與口徑分布、公告序號種類。指紋用來辨認輸入位元組。核對同次交付的摘要，不能只看筆數或假設永遠等於第一次驗收數量。
- 正常結束碼為 0，輸入未通過為 1，連線、依賴、對帳或參數問題為 2。任何錯誤先停止後續步驟。

## 3. 未來才做｜先確認環境和權限

以下尚未執行。須等 Jacky 授權部署，並與管理員確認以下事項。

1. PostgreSQL 版本、UTF-8、主機與連線方式、TLS 信任設定，以及誰負責提供 `semiconductor_intelligence` 資料庫和 `public` 結構的建表權限。建表檔不建立資料庫。
2. 確認使用 `psql` 和專案 Python 的電腦能依管理員規範連線。讓 libpq 從外部連線設定取得主機、連接埠、使用者及憑證，例如使用管理員提供的服務設定。不要將密碼寫在命令、程式、Repo 或截圖裡。本程式不載入 .env。請先核對目標主機，只有資料庫同名不足以辨認環境。
3. 首次匯入帳號要能讀取完整五表、寫入並取得 `SHARE ROW EXCLUSIVE` 鎖，例如由表擁有者執行。僅有 SELECT、INSERT 可能不足。若管理員限制此鎖，先協調執行者，不替 API 帳號增加高權限。對帳用能讀完整五表的帳號。參考 [PostgreSQL 鎖與權限](https://www.postgresql.org/docs/16/sql-lock.html)。
4. 只有 `--verify` 和 `--apply` 需要 psycopg2。[整合版 requirements](https://github.com/tiyi8963/semiconductor-intelligence-system/blob/a78a547de2d88af0f35ebdeccbd5f705bd52d6c8/requirements.txt) 已列 psycopg2-binary 2.9.13，目前工廠分支的虛擬環境未偵測到它。先確認部署環境對應 Python 版本及套件可用性，需要安裝時另取得同意。此程式無須 SQLAlchemy、Docker 或圖形介面。

## 4. 未來才做｜首次建表

先確認五張目標表都尚不存在。建表檔用交易包住五張表、外鍵與索引。已有同名表就停下確認結構，勿刪表重來。`-X` 跳過個人 psql 啟動檔，`ON_ERROR_STOP` 在錯誤時停止，`-d` 指定資料庫，`-f` 讀取 SQL 檔。

```bat
psql -X -v ON_ERROR_STOP=1 -d semiconductor_intelligence -f sql\01_schema.sql
```

`CHECK` 限制單一列可接受的值，`NOT NULL` 排除缺值。複合外鍵要對應主檔相同欄位的唯一限制。主鍵已有索引，另外只為工廠與公告補上依公司查詢的索引。[PostgreSQL 限制條件](https://www.postgresql.org/docs/16/ddl-constraints.html)

## 5. 未來才做｜首次匯入

以下示例用 Repo 預設 data。再次確認 `--check` 指紋與交付版本相符，才可指定 `--apply`。這個模式可能寫入資料。

```bat
.venv\Scripts\python.exe -I -B -X utf8 scripts\import_snapshot.py --apply
```

- 每次先完整檢查輸入，再開連線。取得五表鎖時使用 NOWAIT，遇到不相容的鎖立即停止，避免與他人同時寫入。五表都空時，依序寫入主檔、公司、工廠、營收、公告。用參數傳入資料，Python 的 None 由驅動程式轉為 SQL NULL。
- 在同一筆交易內讀回五表，按型別逐欄核對並忽略列順序。全數相符才提交。發生例外時由交易管理機制回滾。提交途中若斷線，狀態可能不明，先做下一節的唯讀對帳，勿直接重試。
- 任一表已有資料，僅允許五表轉型後完全相同時無寫入結束。缺表、部分資料、額外列、同鍵異值或更正版都停止。原文換行風格改變也可能形成差異。先釐清來源，再另外決定更新計畫。
- 此策略適合目前小型單一快照，會將五表載入記憶體。未來要定期更新或保留歷史批次，應先重新設計更新與比對流程。

## 6. 未來才做｜驗收及保留證據

`--verify` 以唯讀交易比對完整內容，`02_verify.sql` 讓人員檢閱分布與代表性關聯。SQL 的輸出需人工核對，指令沒有報錯不代表驗收通過。

```bat
.venv\Scripts\python.exe -I -B -X utf8 scripts\import_snapshot.py --verify
psql -X -v ON_ERROR_STOP=1 -d semiconductor_intelligence -f sql\02_verify.sql
```

| 檢查 | 預期結果 |
|---|---|
| 版本及輸入 | 目標環境正確，兩次輸入指紋相同，五表逐欄相同 |
| 筆數與主鍵 | 每表總數等於同次 CSV 的筆數和相異主鍵數 |
| 關聯及規則 | 異常計數全部為 0，主檔與公司全名一致 |
| 缺值及口徑 | 各欄 NULL、口徑分組、首末月與公告序號種類對應同次檢查輸出 |
| 公司彙總 | 每家公司一列，三組明細筆數分別加總回各自輸入總數 |
| 明細示例 | 依公司、登記編號、月份口徑或公告鍵回查來源，核對數值與日期 |

待在授權的測試環境另驗建表衝突、首次匯入、相同重匯、內容不同的拒絕、同時寫入、末表失敗整批回滾，以及 API 的日期、金額、缺值與公告回傳。記錄版本、時間、操作者角色及不含機密的摘要。雲端備援、還原、手動切換另案驗收。
