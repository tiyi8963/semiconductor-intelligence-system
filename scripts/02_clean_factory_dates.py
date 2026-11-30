"""將第一步的民國日期轉成 YYYY-MM-DD，並檢查日期是否合理。

保留原始日期欄位，不刪除工廠紀錄，不猜填空白或異常日期。
輸出 factories_step02.csv 與 date_issues_step02.csv；再次執行會更新這兩份階段結果。
"""

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd


pd.set_option("display.unicode.east_asian_width", True)

# 1. 自動找到專案資料夾，讀取第一步結果，不再從頭篩選 15 家公司。
project_dir = Path(__file__).resolve().parent.parent
input_path = project_dir / "data" / "processed" / "factories_step01.csv"

df = pd.read_csv(
    input_path,
    encoding="utf-8-sig",
    dtype="string",
    keep_default_na=False,
)
cleaned_df = df.copy()

# 判斷未來日期時，以台灣當天日期為準，不使用營收月份或檔名推測截止日。
# ZoneInfo 指定時區，datetime.now() 取得該時區目前時間，date() 只取日期部分。
today_in_taipei = datetime.now(ZoneInfo("Asia/Taipei")).date()

# 2. 定義一個處理單筆日期的函式，稍後交給 apply() 逐筆執行。
# 本份原始檔的日期格式是 7 碼「民國年 3 碼 + 月 2 碼 + 日 2 碼」。
# 例如 0950309 代表民國 95 年 3 月 9 日，應轉為 2006-03-09。
def convert_roc_date(date_text):
    # 只整理用來判斷的文字，不會把修改寫回原始 *_raw 欄位。
    date_text = date_text.strip()

    # 原始空欄維持空白，不補 0、不補今天，也不拿其他日期代填。
    if date_text == "":
        return ""

    # 檢查是不是 7 碼一般數字。格式不符合就留空，後面另外標記異常。
    if len(date_text) != 7 or not date_text.isascii() or not date_text.isdigit():
        return ""

    # 字串切片的結束位置不包含在內；int() 將數字文字轉成整數。
    roc_year = int(date_text[:3])
    month = int(date_text[3:5])
    day = int(date_text[5:7])

    # 民國元年是 1，民國年加上 1911 才是西元年。
    if roc_year < 1:
        return ""
    year = roc_year + 1911

    # date() 會檢查真實日曆，例如月份不能是 13、2 月不能有 30 日。
    # try / except 讓單筆不合法日期不會中斷整份資料的處理。
    try:
        converted_date = date(year, month, day)
    except ValueError:
        return ""

    # 這兩欄是已核准日期，若晚於台灣今天，先視為異常，不猜測修正。
    if converted_date > today_in_taipei:
        return ""

    # isoformat() 將日期物件轉成 YYYY-MM-DD 文字，方便存入 CSV。
    return converted_date.isoformat()


# 3. 沿用「函式 + apply()」的方式，分別建立兩個標準化日期欄位。
# 原始的 registration_date_raw 和 establishment_approval_date_raw 都保留。
cleaned_df["registration_date"] = cleaned_df["registration_date_raw"].apply(
    convert_roc_date
)
cleaned_df["establishment_approval_date"] = cleaned_df[
    "establishment_approval_date_raw"
].apply(convert_roc_date)

# 4. 分兩次篩選，找出「原本有填日期，但轉換後卻是空白」的異常紀錄。
# 空白日期不放進這個異常清單，避免把「未提供」誤當成「格式錯誤」。
registration_with_value = cleaned_df[
    cleaned_df["registration_date_raw"].str.strip() != ""
]
invalid_registration = registration_with_value[
    registration_with_value["registration_date"] == ""
]

establishment_with_value = cleaned_df[
    cleaned_df["establishment_approval_date_raw"].str.strip() != ""
]
invalid_establishment = establishment_with_value[
    establishment_with_value["establishment_approval_date"] == ""
]

# 5. 使用團隊約定的 quality_flags 記錄異常；沒有異常時留空。
# .index 取得篩選後紀錄的列索引。
# .loc[列索引, 欄位名稱] 會在 cleaned_df 的對應位置寫入標記。
cleaned_df["quality_flags"] = ""
cleaned_df.loc[invalid_registration.index, "quality_flags"] = "invalid_date"
cleaned_df.loc[invalid_establishment.index, "quality_flags"] = "invalid_date"

# 任一日期異常，該工廠就會出現在待確認清單；同一工廠只列一次。
date_issues = cleaned_df[cleaned_df["quality_flags"] == "invalid_date"].copy()

# 6. 印出轉換結果，方便核對有效日期、原始空白與異常各有幾筆。
print("一、日期處理範圍")
print("台灣今天日期：", today_in_taipei)
print("研究公司數：", cleaned_df["company_tax_id"].nunique())
print("工廠紀錄數：", len(cleaned_df))

print("\n二、登記核准日期")
print("成功轉換筆數：", (cleaned_df["registration_date"] != "").sum())
print(
    "原始空白筆數：",
    (cleaned_df["registration_date_raw"].str.strip() == "").sum(),
)
print("異常筆數：", len(invalid_registration))
print(cleaned_df[["registration_date_raw", "registration_date"]].head(5))

print("\n三、設立核准日期")
print("成功轉換筆數：", (cleaned_df["establishment_approval_date"] != "").sum())
print(
    "原始空白筆數：",
    (cleaned_df["establishment_approval_date_raw"].str.strip() == "").sum(),
)
print("異常筆數：", len(invalid_establishment))

print("\n四、日期異常涉及的工廠")
print("待確認工廠筆數：", len(date_issues))

if not date_issues.empty:
    show_columns = [
        "factory_registration_id",
        "registration_date_raw",
        "establishment_approval_date_raw",
        "quality_flags",
    ]
    print(date_issues[show_columns])

# 7. 另存第二步結果，不覆寫來源資料或第一步檔案。
# 第一步已建立這個資料夾，因此不需要再次建立資料夾。
output_dir = project_dir / "data" / "processed"

output_path = output_dir / "factories_step02.csv"
issues_path = output_dir / "date_issues_step02.csv"

cleaned_df.to_csv(output_path, index=False, encoding="utf-8-sig")
date_issues.to_csv(issues_path, index=False, encoding="utf-8-sig")

print("\n五、輸出完成")
print("階段結果檔：", output_path)
print("日期待確認檔：", issues_path)
print("若無日期異常，待確認檔只有欄位名稱，沒有資料列，屬於正常情況。")
