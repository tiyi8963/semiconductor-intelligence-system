"""初步清洗工廠資料：統一欄位名稱、整理文字空白，另存階段結果。

本程式會建立 data/processed/factories_step01.csv，不修改官方來源 ZIP。
再次執行會更新階段結果檔。日期轉換、縣市拆解及來源欄位留到後續步驟。
"""

import json
import os
from pathlib import Path
import pandas as pd


pd.set_option("display.unicode.east_asian_width", True)

# 1. 自動找到專案資料夾，再依來源紀錄讀取保存的官方 ZIP。
# __file__ 是這支程式的位置；第一個 parent 是 scripts，第二個是專案資料夾。
# Path 可以用 / 串接路徑，組員不必改成自己的 C 槽位置。
project_dir = Path(__file__).resolve().parent.parent
metadata_path = project_dir / "data" / "raw" / "factory_source_metadata.json"

# 來源紀錄是 JSON 檔，讀進來後可以用字典的方式取得來源檔名。
with open(metadata_path, "r", encoding="utf-8-sig") as metadata_file:
    source_metadata = json.load(metadata_file)

file_path = project_dir / source_metadata["source_file"]

df = pd.read_csv(
    file_path,
    compression="zip",
    encoding="utf-8-sig",
    dtype="string",
    keep_default_na=False,
)

target_tax_ids = [
    "84355899",  # 弘塑
    "30901647",  # 辛耘
    "07618057",  # 志聖
    "33838628",  # 均豪
    "53186146",  # 均華
    "97015768",  # 萬潤
    "12858252",  # 京鼎
    "16394917",  # 瑞耘
    "16044341",  # 世禾
    "22101002",  # 鈦昇
    "75940820",  # 公準
    "83599094",  # 千附精密
    "12613876",  # 華景電
    "80112843",  # 宏碩系統
    "47086838",  # 家碩
]

is_target_company = df["統一編號"].isin(target_tax_ids)
target_df = df[is_target_company].copy()

print("一、本次處理範圍")
print("研究公司數：", target_df["統一編號"].nunique())
print("工廠紀錄數：", len(target_df))

# 2. 使用字典建立「原始中文欄位 → 團隊英文欄位」的對照。
# 冒號左邊是原欄位名稱，右邊是要改成的名稱。
# rename() 只更改表格欄位名稱，不修改欄位裡的值。
column_names = {
    "統一編號": "factory_operator_tax_id",
    "工廠登記編號": "factory_registration_id",
    "工廠名稱": "factory_name",
    "工廠地址": "address_raw",
    "產業類別": "industry_raw",
    "主要產品": "products_raw",
    "工廠登記狀態": "registration_status",
    "工廠登記核准日期": "registration_date_raw",
    "工廠設立核准日期": "establishment_approval_date_raw",
}

cleaned_df = target_df.rename(columns=column_names).copy()

# 3. 整理識別碼、工廠名稱與狀態的前後空白。
# 這次用 = 將處理結果寫回 cleaned_df，和本機測試程式只判斷不同。
# 只整理指定欄位；名稱含 _raw 的欄位保留原始內容，不在這裡修改。
text_columns = [
    "factory_operator_tax_id",
    "factory_registration_id",
    "factory_name",
    "registration_status",
]

print("\n二、文字前後空白整理")

for column in text_columns:
    changed_count = (cleaned_df[column] != cleaned_df[column].str.strip()).sum()
    cleaned_df[column] = cleaned_df[column].str.strip()
    print(column, "：整理了", changed_count, "筆")

# 4. 另外建立共用的公司統編，以及整理後的工廠地址。
# 第一版已用 15 家公司的相同統編匹配，所以兩個統編欄位的值相同。
# 若未來納入不同統編的分公司，必須另查總分公司對照，不能直接套用。
cleaned_df["company_tax_id"] = cleaned_df["factory_operator_tax_id"]
cleaned_df["address_clean"] = cleaned_df["address_raw"].str.strip()

address_changed_count = (
    cleaned_df["address_raw"] != cleaned_df["address_clean"]
).sum()
print("address_clean：整理了", address_changed_count, "筆")

# 5. 選擇這一步已準備好的欄位，依共同規格排列。
# 未選入的來源欄位仍存在原始 CSV 與 target_df 中。
# 這是階段結果，尚未準備好的日期、地區與來源欄位不先猜填。
output_columns = [
    "company_tax_id",
    "factory_operator_tax_id",
    "factory_registration_id",
    "factory_name",
    "address_raw",
    "address_clean",
    "industry_raw",
    "products_raw",
    "registration_status",
    "registration_date_raw",
    "establishment_approval_date_raw",
]

cleaned_df = cleaned_df[output_columns].copy()

print("\n三、處理後的資料大小")
print("資料筆數：", len(cleaned_df))
print("欄位數量：", len(cleaned_df.columns))

print("\n四、處理後前 5 筆資料")
show_columns = ["company_tax_id", "factory_registration_id", "factory_name"]
print(cleaned_df[show_columns].head(5))

# 6. 建立輸出資料夾，將階段結果另存成新 CSV。
# os.makedirs()：資料夾不存在時建立；exist_ok=True 表示已存在也能繼續。
# index=False：不要把 Pandas 的列索引另存成一個多餘欄位。
# encoding="utf-8-sig"：使用團隊約定的 CSV 編碼。
output_dir = project_dir / "data" / "processed"
os.makedirs(output_dir, exist_ok=True)

output_path = output_dir / "factories_step01.csv"
cleaned_df.to_csv(output_path, index=False, encoding="utf-8-sig")

print("\n五、輸出完成")
print("階段結果檔：", output_path)
print("來源 ZIP 未修改；這一步不轉換日期、不刪除缺值或重複紀錄。")
