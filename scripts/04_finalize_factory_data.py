"""補齊來源欄位、執行最終品質檢查，輸出 A 的正式工廠資料與報告。

先讀第三步 CSV 與已查證的來源紀錄，不在這裡重新下載或猜測擷取時間。
檢查通過才更新 factories.csv；未通過時另存待確認檔，不更新既有正式檔。
"""

import hashlib
import json
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd


# 1. 自動找到專案資料夾，讀取第三步結果與已保存的來源紀錄。
project_dir = Path(__file__).resolve().parent.parent
input_path = project_dir / "data" / "processed" / "factories_step03.csv"
metadata_path = project_dir / "data" / "raw" / "factory_source_metadata.json"

df = pd.read_csv(
    input_path,
    encoding="utf-8-sig",
    dtype="string",
    keep_default_na=False,
)
cleaned_df = df.copy()

# JSON 可以保存字典形式的紀錄；load() 將檔案內容讀成 Python 字典。
# with 結束時會自動關閉檔案，"r" 表示只讀取。
with open(metadata_path, "r", encoding="utf-8-sig") as metadata_file:
    source_metadata = json.load(metadata_file)

processed_at = datetime.now(ZoneInfo("Asia/Taipei"))

# 2. 補上共同規格中的來源欄位，不覆蓋先前的 quality_flags。
# retrieved_at 來自真正下載同版資料時的紀錄，不能改用今天的清洗時間。
cleaned_df["source_name"] = source_metadata["source_name"]
cleaned_df["source_url"] = source_metadata["source_url"]
cleaned_df["source_file"] = source_metadata["source_file"]
cleaned_df["source_record_id"] = cleaned_df["factory_registration_id"]
cleaned_df["source_as_of"] = source_metadata["source_as_of"]
cleaned_df["source_period"] = source_metadata["source_period"]
cleaned_df["retrieved_at"] = source_metadata["retrieved_at"]

# 3. 依團隊共同規格排列 23 個交付欄位。
# source_as_of / source_period 沒有可靠資料依據，因此留空，不由檔名推定。
output_columns = [
    "company_tax_id",
    "factory_operator_tax_id",
    "factory_registration_id",
    "factory_name",
    "address_raw",
    "address_clean",
    "county_city",
    "district",
    "industry_raw",
    "products_raw",
    "registration_status",
    "registration_date_raw",
    "registration_date",
    "establishment_approval_date_raw",
    "establishment_approval_date",
    "source_name",
    "source_url",
    "source_file",
    "source_record_id",
    "source_as_of",
    "source_period",
    "retrieved_at",
    "quality_flags",
]
cleaned_df = cleaned_df[output_columns].copy()

# 4. 準備 15 家研究公司的對照，供覆蓋率檢查與報告使用。
# 字典左邊是統編，右邊是報告使用的簡稱，不靠簡稱匹配工廠。
target_companies = {
    "84355899": "弘塑",
    "30901647": "辛耘",
    "07618057": "志聖",
    "33838628": "均豪",
    "53186146": "均華",
    "97015768": "萬潤",
    "12858252": "京鼎",
    "16394917": "瑞耘",
    "16044341": "世禾",
    "22101002": "鈦昇",
    "75940820": "公準",
    "83599094": "千附精密",
    "12613876": "華景電",
    "80112843": "宏碩系統",
    "47086838": "家碩",
}
target_tax_ids = list(target_companies.keys())
actual_tax_ids = cleaned_df["company_tax_id"].unique().tolist()

missing_companies = []
for tax_id in target_tax_ids:
    if tax_id not in actual_tax_ids:
        missing_companies.append(tax_id)

unexpected_companies = []
for tax_id in actual_tax_ids:
    if tax_id not in target_tax_ids:
        unexpected_companies.append(tax_id)

# 5. 重新讀取已保存的官方 ZIP，核對本次研究範圍的工廠紀錄。
# compression="zip" 讓 Pandas 直接讀取 ZIP 內的單一 CSV，不需先解壓縮。
archive_path = project_dir / source_metadata["source_file"]
raw_df = pd.read_csv(
    archive_path,
    compression="zip",
    encoding="utf-8-sig",
    dtype="string",
    keep_default_na=False,
)
source_subset = raw_df[raw_df["統一編號"].isin(target_tax_ids)].copy()

# 檔案指紋用來確認保存的 ZIP 沒有被換成另一個版本。
# "rb" 表示以二進位方式讀取，sha256() 依檔案內容產生指紋。
with open(archive_path, "rb") as archive_file:
    archive_fingerprint = hashlib.sha256(archive_file.read()).hexdigest()

# 只排序編號清單來比較，不會改動 CSV 的資料列順序。
source_factory_ids = source_subset["工廠登記編號"].tolist()
result_factory_ids = cleaned_df["factory_registration_id"].tolist()

# 6. 檢查必填欄位的空白筆數。
# 日期、縣市、行政區與原始分類依共同草案允許缺值，另外統計或檢查。
required_columns = [
    "company_tax_id",
    "factory_operator_tax_id",
    "factory_registration_id",
    "factory_name",
    "address_raw",
    "address_clean",
    "registration_status",
    "source_name",
    "source_url",
    "source_file",
    "source_record_id",
    "retrieved_at",
]
required_blank_counts = {}
for column in required_columns:
    required_blank_counts[column] = int(
        (cleaned_df[column].str.strip() == "").sum()
    )


# 判斷單一統編格式，供 apply() 逐筆檢查。
def is_valid_tax_id(tax_id):
    return len(tax_id) == 8 and tax_id.isascii() and tax_id.isdigit()


# 最後再次檢查標準化日期，空白仍按可空欄位規則保留。
def is_valid_iso_date(date_text):
    if date_text == "":
        return True
    try:
        parsed_date = date.fromisoformat(date_text)
    except ValueError:
        return False
    return parsed_date.isoformat() == date_text and parsed_date <= processed_at.date()


# 7. 每個檢查項目都保存 True / False，方便一起判斷與輸出報告。
# .all() 檢查一整欄是否全部成立；.any() 則是只要有一筆成立。
checks = {
    "15 家公司全數匹配": len(missing_companies) == 0,
    "沒有研究範圍外的公司": len(unexpected_companies) == 0,
    "輸出為 15 家研究公司": cleaned_df["company_tax_id"].nunique() == 15,
    "輸出筆數與來源篩選筆數一致": len(cleaned_df) == len(source_subset),
    "工廠登記編號與來源清單一致": sorted(result_factory_ids) == sorted(source_factory_ids),
    "必填欄位沒有空白": sum(required_blank_counts.values()) == 0,
    "研究公司統編格式正確": cleaned_df["company_tax_id"].apply(is_valid_tax_id).all(),
    "工廠登記主體統編格式正確": cleaned_df["factory_operator_tax_id"].apply(is_valid_tax_id).all(),
    "沒有重複工廠登記編號": not cleaned_df["factory_registration_id"].duplicated().any(),
    "沒有整列完全重複": not cleaned_df.duplicated().any(),
    "第一版採用相同統編匹配": (cleaned_df["company_tax_id"] == cleaned_df["factory_operator_tax_id"]).all(),
    "沒有未處理的品質標記": (cleaned_df["quality_flags"].str.strip() == "").all(),
    "來源 ZIP 指紋與下載紀錄相符": archive_fingerprint == source_metadata["archive_sha256"],
    "來源曾核對與工作版本內容相同": source_metadata["verified_same_content_as_working_csv"] is True,
}

date_columns = {
    "registration_date_raw": "registration_date",
    "establishment_approval_date_raw": "establishment_approval_date",
}
for raw_column, clean_column in date_columns.items():
    with_date = cleaned_df[cleaned_df[raw_column].str.strip() != ""]
    without_date = cleaned_df[cleaned_df[raw_column].str.strip() == ""]
    checks[clean_column + " 格式與日期範圍正確"] = cleaned_df[clean_column].apply(is_valid_iso_date).all()
    checks[clean_column + " 有原始日期者未遺失轉換結果"] = (with_date[clean_column] != "").all()
    checks[clean_column + " 原始空白沒有被猜填"] = (without_date[clean_column] == "").all()

# all() 對字典所有檢查結果做總判斷，全部為 True 才通過。
all_passed = all(checks.values())

# 8. 通過時輸出正式檔；未通過時保留待確認版本，不更新舊的正式檔。
output_dir = project_dir / "data" / "processed"
if all_passed:
    output_path = output_dir / "factories.csv"
else:
    output_path = output_dir / "factories_needs_review.csv"

cleaned_df.to_csv(output_path, index=False, encoding="utf-8-sig")

# 9. 用 List 累積報告文字，再寫成文字檔。
# append() 的用法和之前課程組合文字摘要相同。
report_lines = [
    "成員 A：工廠資料清洗品質報告",
    "檢查結果：" + ("PASS" if all_passed else "NEEDS_REVIEW"),
    "清洗執行時間：" + processed_at.isoformat(timespec="seconds"),
    "",
    "一、來源追溯",
    "官方資料集：" + source_metadata["source_dataset_url"],
    "實際下載網址：" + source_metadata["source_url"],
    "保存的來源檔：" + source_metadata["source_file"],
    "ZIP 內原始檔名：" + source_metadata["csv_member_name"],
    "本次同版資料擷取時間：" + source_metadata["retrieved_at"],
    "來源說明：" + source_metadata["source_notes"],
    "來源 CSV 指紋：" + source_metadata["csv_sha256"],
    "",
    "二、資料筆數",
    f"原始全產業工廠紀錄：{len(raw_df)} 筆",
    f"研究範圍內來源紀錄：{len(source_subset)} 筆",
    f"研究範圍外、不納入本次分析：{len(raw_df) - len(source_subset)} 筆",
    f"第三步輸入紀錄：{len(df)} 筆",
    f"本次輸出紀錄：{len(cleaned_df)} 筆",
    f"輸出公司數：{cleaned_df['company_tax_id'].nunique()} 家",
    f"輸出欄位數：{len(cleaned_df.columns)} 欄",
    "本步驟刪除工廠紀錄：0 筆；未因日期缺少而刪除工廠。",
    "輸出檔案：data/processed/" + output_path.name,
    "",
    "三、最終檢查",
]
for check_name, passed in checks.items():
    result_label = "PASS" if passed else "FAIL"
    report_lines.append(f"{result_label} | {check_name}")

report_lines.append("")
report_lines.append("四、必填欄位空白筆數")
for column, count in required_blank_counts.items():
    report_lines.append(f"{column} | {count}")

report_lines.append("")
report_lines.append("五、允許空白與需要說明的欄位")
for column in [
    "establishment_approval_date_raw",
    "establishment_approval_date",
    "registration_date",
    "county_city",
    "district",
    "industry_raw",
    "products_raw",
    "source_as_of",
    "source_period",
]:
    count = (cleaned_df[column].str.strip() == "").sum()
    report_lines.append(f"{column} | 空白 {count} 筆")

report_lines.extend([
    "設立核准日期的 29 筆空白為來源未提供，保留空白，沒有拿登記核准日期代填。",
    "source_as_of 與 source_period 缺少可靠依據，因此留空，並非漏做欄位。",
    "未確認欄位不填 0、不填今天，也不把檔案修改時間當來源擷取時間。",
    "",
    "六、各公司工廠紀錄數",
])
for tax_id, company_name in target_companies.items():
    company_rows = cleaned_df[cleaned_df["company_tax_id"] == tax_id]
    report_lines.append(f"{tax_id} | {company_name} | {len(company_rows)} 筆")

report_lines.append("")
report_lines.append("七、縣市工廠紀錄數")
for county_city, count in cleaned_df["county_city"].value_counts().items():
    report_lines.append(f"{county_city} | {count} 筆")

report_lines.append("")
report_lines.append("八、登記狀態")
for registration_status, count in cleaned_df["registration_status"].value_counts().items():
    report_lines.append(f"{registration_status} | {count} 筆")

report_lines.extend([
    "",
    "九、資料使用範圍",
    "只包含共同名單 15 家公司以相同統編匹配的工廠登記，不含未建立對照的分公司或子公司。",
    "工廠可能另有其他產業用途，不能把每筆都稱為半導體專用工廠。",
    "這是保存版本的工廠名錄快照，不能當成所有歷年工廠或全球全部工廠。",
    "地址依目前 34 筆資料的 7 縣市、18 行政區對照整理；新增地區需再核對。",
    "地址整理是文字處理，沒有地理編碼，不代表已驗證實際座標。",
    "industry_raw、products_raw 等原始欄位保留原樣，不任意拆分或改寫。",
    "不推論未公開的實際供應交易關係。",
    "CSV 不保存資料型態，重新讀取識別碼時必須指定字串。",
])

if not all_passed:
    report_lines.extend([
        "",
        "本次未更新 factories.csv。若目錄已有同名正式檔，它是舊批次，不能當成本次通過結果。",
        "請先查看 factories_needs_review.csv 與上方 FAIL 項目。",
    ])

report_dir = project_dir / "reports"
os.makedirs(report_dir, exist_ok=True)
report_path = report_dir / "factory_quality_report.txt"

# join() 用換行字元將 List 中的每段文字接成一份報告。
with open(report_path, "w", encoding="utf-8-sig") as report_file:
    report_file.write("\n".join(report_lines) + "\n")

print("最終檢查結果：", "PASS" if all_passed else "NEEDS_REVIEW")
print("研究公司數：", cleaned_df["company_tax_id"].nunique())
print("工廠紀錄數：", len(cleaned_df))
print("輸出欄位數：", len(cleaned_df.columns))
print("通過檢查數：", sum(checks.values()), "/", len(checks))
print("資料輸出：", output_path)
print("品質報告：", report_path)
