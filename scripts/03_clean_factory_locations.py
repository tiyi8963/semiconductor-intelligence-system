"""整理第二步的地址，新增縣市與鄉鎮市區，保留原始地址。

本版針對目前 34 筆地址建立小型地區對照，不是全台地址解析器。
不在對照裡的地區留空並標記待確認，不猜測、不刪除工廠。
輸出 factories_step03.csv 與 address_issues_step03.csv；重跑會更新這兩份檔案。
"""

from pathlib import Path
import pandas as pd


pd.set_option("display.unicode.east_asian_width", True)

# 1. 自動找到專案資料夾，讀取第二步結果，保留日期與先前的 quality_flags。
project_dir = Path(__file__).resolve().parent.parent
input_path = project_dir / "data" / "processed" / "factories_step02.csv"

df = pd.read_csv(
    input_path,
    encoding="utf-8-sig",
    dtype="string",
    keep_default_na=False,
)
cleaned_df = df.copy()

# 2. 根據目前 34 筆原始地址中明確出現的縣市、行政區建立對照。
# 字典的鍵是縣市，值是該縣市在本批資料出現的行政區清單。
# 本表只涵蓋目前的研究資料；新增地區要核對後再擴充。
area_lookup = {
    "新竹縣": ["湖口鄉", "竹北市", "寶山鄉"],
    "新北市": ["林口區", "土城區"],
    "臺中市": ["南屯區", "西屯區", "后里區", "大雅區"],
    "新竹市": ["東區", "香山區"],
    "高雄市": ["路竹區", "燕巢區", "仁武區"],
    "苗栗縣": ["竹南鎮", "頭份市"],
    "臺南市": ["新市區", "安南區"],
}

# 目前資料出現的園區前綴，只在地址開頭時移除。
park_prefixes = ["新竹科學園區", "中部科學園區"]

# 只統一已知的縣市名稱，不把「台元一街」等街道文字改成「臺」。
county_name_aliases = {
    "台中市": "臺中市",
    "台南市": "臺南市",
}


# 3. 處理單筆地址，先移除已知園區前綴，再統一縣市名稱。
def normalize_address(address_text):
    address_text = address_text.strip()

    for prefix in park_prefixes:
        # startswith() 只判斷開頭，不會取代地址中間相同的文字。
        if address_text.startswith(prefix):
            address_text = address_text[len(prefix):].strip()
            # 移除一個符合的前綴後，就結束這個 for 迴圈。
            break

    # items() 每次提供一組「原名稱、標準名稱」。
    for old_name, new_name in county_name_aliases.items():
        if address_text.startswith(old_name):
            address_text = new_name + address_text[len(old_name):]
            break

    return address_text


# 4. 只在地址開頭能明確匹配時，回傳縣市名稱。
def get_county_city(address_text):
    # 直接對字典做 for 迴圈，會依序取得字典的鍵，也就是各縣市名稱。
    for county_city in area_lookup:
        if address_text.startswith(county_city):
            return county_city

    return ""


# 5. 先確認縣市，再從剩餘地址開頭比對該縣市的行政區。
# 不能看到地址中出現「區」就直接截取，因為後面可能有「工業區」。
def get_district(address_text):
    county_city = get_county_city(address_text)

    if county_city == "":
        return ""

    # 去掉開頭的縣市文字，只留下後面的地址。
    remaining_address = address_text[len(county_city):]

    for district in area_lookup[county_city]:
        if remaining_address.startswith(district):
            return district

    # 不在本版對照中的行政區留空，交給人確認，不代表原地址一定錯誤。
    return ""


# 6. 沿用函式 + apply()，處理整欄地址。
# address_raw 保持原樣；只有 address_clean 會更新成整理後的地址。
cleaned_df["address_clean"] = cleaned_df["address_clean"].apply(normalize_address)
cleaned_df["county_city"] = cleaned_df["address_clean"].apply(get_county_city)
cleaned_df["district"] = cleaned_df["address_clean"].apply(get_district)

# 7. 縣市或行政區任一欄沒解析到，就列為待確認。
# | 是 Pandas 逐列的「或」；左右兩個比較條件都要加括號。
unparsed_address = (
    (cleaned_df["county_city"] == "") | (cleaned_df["district"] == "")
)

# 在既有標記後新增 unparsed_address，不覆蓋第二步可能留下的日期異常。
# 原本沒標記時，字串會先變成 ;unparsed_address，再去除頭尾分號。
cleaned_df.loc[unparsed_address, "quality_flags"] = (
    cleaned_df.loc[unparsed_address, "quality_flags"] + ";unparsed_address"
).str.strip(";")

address_issues = cleaned_df[unparsed_address].copy()

# 8. 查看解析結果、實際修改地址的筆數與縣市分布。
address_changed_count = (df["address_clean"] != cleaned_df["address_clean"]).sum()

print("一、地區處理結果")
print("研究公司數：", cleaned_df["company_tax_id"].nunique())
print("工廠紀錄數：", len(cleaned_df))
print("本步驟整理地址筆數：", address_changed_count)
print("成功取得縣市筆數：", (cleaned_df["county_city"] != "").sum())
print("成功取得行政區筆數：", (cleaned_df["district"] != "").sum())
print("待確認地址筆數：", len(address_issues))

print("\n二、縣市工廠紀錄數")
print(cleaned_df["county_city"].value_counts())

print("\n三、前 5 筆地區資料")
show_columns = ["factory_registration_id", "county_city", "district"]
print(cleaned_df[show_columns].head(5))

if not address_issues.empty:
    print("\n四、需要人工確認的地址")
    issue_columns = [
        "factory_registration_id",
        "address_raw",
        "address_clean",
        "county_city",
        "district",
        "quality_flags",
    ]
    print(address_issues[issue_columns])

# 9. 另存第三步的階段結果，保留來源資料與第二步結果。
output_dir = project_dir / "data" / "processed"
output_path = output_dir / "factories_step03.csv"
issues_path = output_dir / "address_issues_step03.csv"

cleaned_df.to_csv(output_path, index=False, encoding="utf-8-sig")
address_issues.to_csv(issues_path, index=False, encoding="utf-8-sig")

print("\n輸出完成")
print("階段結果檔：", output_path)
print("地址待確認檔：", issues_path)
print("待確認檔只有欄位名稱、沒有資料列時，表示本次沒有待確認地址。")
