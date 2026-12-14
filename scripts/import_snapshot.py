"""五份正式交換檔的離線檢查、首次匯入及對帳。預設不連線。"""
import argparse
import csv
import hashlib
import io
import re
import sys
from collections import Counter
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DATABASE = "semiconductor_intelligence"

COMMON = """
    source_name source_url source_file source_record_id source_as_of source_period
    retrieved_at quality_flags
""".split()

# 表名、欄名與 SQL 來自固定白名單，絕不把 CSV 標頭當 SQL。
COLUMNS = {
    "company_master": """
        company_tax_id stock_code company_name company_short_name market
        research_category selection_reason selection_source_url
    """.split(),
    "companies": """
        company_tax_id company_name company_status capital_stock_twd paid_in_capital_twd
        responsible_name company_address_raw company_address_clean company_setup_date_raw
        company_setup_date company_change_date_raw company_change_date register_authority
    """.split() + COMMON,
    "factories": """
        company_tax_id factory_operator_tax_id factory_registration_id factory_name
        address_raw address_clean county_city district industry_raw products_raw
        registration_status registration_date_raw registration_date
        establishment_approval_date_raw establishment_approval_date
    """.split() + COMMON,
    "monthly_revenue": """
        company_tax_id stock_code revenue_month reporting_scope monthly_revenue_raw
        source_revenue_unit monthly_revenue_twd previous_month_revenue_twd
        previous_year_same_month_revenue_twd ytd_revenue_twd
        previous_year_ytd_revenue_twd mom_growth_pct yoy_growth_pct revenue_note
    """.split() + COMMON,
    "announcements": """
        company_tax_id stock_code announcement_id announcement_date announcement_time
        announcement_title announcement_url announcement_content event_date
        announcement_category
    """.split() + COMMON,
}

TRACE_OPTIONAL = {"source_as_of", "source_period", "quality_flags"}
OPTIONAL = {
    "company_master": {
        "research_category", "selection_reason", "selection_source_url",
    },
    "companies": TRACE_OPTIONAL | {
        "company_change_date_raw", "company_change_date", "register_authority",
        "source_file", "source_record_id",
    },
    "factories": TRACE_OPTIONAL | {
        "county_city", "district", "industry_raw",
        "products_raw", "registration_date_raw", "registration_date",
        "establishment_approval_date_raw", "establishment_approval_date",
    },
    "monthly_revenue": TRACE_OPTIONAL | {
        "previous_month_revenue_twd", "previous_year_same_month_revenue_twd", "ytd_revenue_twd",
        "previous_year_ytd_revenue_twd", "mom_growth_pct", "yoy_growth_pct",
        "revenue_note", "source_file", "source_record_id",
    },
    "announcements": TRACE_OPTIONAL | {
        "announcement_id", "announcement_time", "announcement_content",
        "event_date", "announcement_category", "source_file",
    },
}

KEYS = {
    "company_master": ("company_tax_id",),
    "companies": ("company_tax_id",),
    "factories": ("factory_registration_id",),
    "monthly_revenue": ("company_tax_id", "revenue_month", "reporting_scope"),
    "announcements": ("source_record_id",),
}
CHOICES = {
    "market": {"TWSE", "TPEX"},
    "research_category": {"equipment", "component", "service"},
    "reporting_scope": {"consolidated", "individual", "unknown"},
    "source_revenue_unit": {"TWD", "TWD_THOUSAND"},
}
PATTERNS = {
    "company_tax_id": r"[0-9]{8}",
    "factory_operator_tax_id": r"[0-9]{8}",
    "stock_code": r"[0-9]{4}",
    "factory_registration_id": r"[A-Za-z0-9]+",
    "announcement_id": r"[0-9]+",
    "quality_flags": r"[a-z][a-z0-9_]*(;[a-z][a-z0-9_]*)*",
}


def convert(table, field, value):
    """只把允許缺值的空欄轉成 None。其餘原文不做 strip。"""
    if value == "":
        if field in OPTIONAL[table]:
            return None
        raise ValueError("必要欄位缺值")
    if "\0" in value or value.strip().casefold() in {
        "", "null", "none", "nan", "待確認", "未提供", "不詳", "-",
    }:
        raise ValueError("無效字元、空白或缺值替代文字")
    if field in CHOICES and value not in CHOICES[field]:
        raise ValueError("不在允許的代碼範圍")
    if field in PATTERNS and not re.fullmatch(PATTERNS[field], value):
        raise ValueError("識別碼或旗標格式錯誤")
    if field.endswith("_url"):
        try:
            url = urlsplit(value)
            ok = url.scheme in ("http", "https") and url.hostname and url.username is None
        except ValueError:
            ok = False
        if not ok:
            raise ValueError("需要無帳密的 HTTP(S) 網址")
    if field in ("revenue_month", "source_period"):
        if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", value) or value.startswith("0000"):
            raise ValueError("需要合法 YYYY-MM")
    if field.endswith("_date") or field == "source_as_of":
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            try:
                return date.fromisoformat(value)
            except ValueError:
                pass
        raise ValueError("需要合法 YYYY-MM-DD")
    if field == "announcement_time":
        if re.fullmatch(r"[0-9]{2}:[0-9]{2}:[0-9]{2}", value):
            try:
                return time.fromisoformat(value)
            except ValueError:
                pass
        raise ValueError("需要合法 HH:MM:SS")
    if field == "retrieved_at":
        pattern = (r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                   r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:0[0-9]|1[0-5]):[0-5][0-9])")
        if re.fullmatch(pattern, value):
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                pass
        raise ValueError("需要含時區的 ISO 8601 時間，最多六位小數秒")
    if field.endswith("_twd"):
        if not re.fullmatch(r"-?[0-9]{1,19}", value):
            raise ValueError("需要整數元")
        number = int(value)
        if not -(2**63) <= number < 2**63 or (table == "companies" and number < 0):
            raise ValueError("金額超出範圍或資本額為負")
        return number
    if field.endswith("_pct"):
        if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]{1,5})?", value):
            raise ValueError("需要有限的十進位百分比")
        number = Decimal(value)
        if number.adjusted() >= 131072 or number.as_tuple().exponent < -16383:
            raise ValueError("比例超出 numeric 範圍")
        return number
    return value


def check_announcement(row, seen):
    # 原始時間可能只有四、五碼。補零只用於核對，不改來源鍵。
    match = re.fullmatch(
        r"(sii|otc|rotc):([0-9]{4}):([0-9]{8}):([0-9]{1,6}):([0-9]+)",
        row["source_record_id"],
    )
    if not match:
        return "來源鍵需要市場、股號、日期、時間與序號"
    _, code, day, clock, seq = match.groups()
    clock = clock.zfill(6)
    if int(clock[:2]) > 23 or int(clock[2:4]) > 59 or int(clock[4:]) > 59:
        return "來源鍵時間不合法"
    if (code != row["stock_code"] or day != row["announcement_date"].strftime("%Y%m%d")
            or (row["announcement_time"] and clock != row["announcement_time"].strftime("%H%M%S"))
            or (row["announcement_id"] and seq != row["announcement_id"])):
        return "來源鍵與公告欄位不符"
    identity = (code, day, clock, seq)
    if identity in seen:
        return "相同公告識別組合重複，請確認原生鍵"
    seen.add(identity)


def check_row(table, row, master, seen):
    """回傳跨欄位問題，不輸出原文或資料內容。"""
    tax = row["company_tax_id"]
    if table == "company_master":
        if row["stock_code"] in seen:
            yield "stock_code 重複"
        seen.add(row["stock_code"])
    elif tax not in master:
        yield "company_tax_id 在主檔不存在"
    elif table == "companies":
        if row["company_name"] != master[tax]["company_name"]:
            yield "company_name 與主檔不同"
    elif table == "factories":
        if row["factory_operator_tax_id"] != tax:
            yield "factory_operator_tax_id 與研究統編不符"
    elif row["stock_code"] != master[tax]["stock_code"]:
        yield "stock_code 與統編配錯公司"

    if table == "announcements":
        issue = check_announcement(row, seen)
        if issue:
            yield "source_record_id " + issue
    if table == "monthly_revenue":
        # 只核對換算結果，寫入時直接使用團隊交付的元金額。
        factor = 1000 if row["source_revenue_unit"] == "TWD_THOUSAND" else 1
        raw = row["monthly_revenue_raw"]
        if (not re.fullmatch(r"-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", raw)
                or len(raw) > 30 or int(raw.replace(",", "")) * factor != row["monthly_revenue_twd"]):
            yield "monthly_revenue_twd 與原始金額或來源單位不符"
        for base, pct in [("previous_month_revenue_twd", "mom_growth_pct"),
                          ("previous_year_same_month_revenue_twd", "yoy_growth_pct")]:
            if row[base] in (None, 0) and row[pct] is not None:
                yield f"{pct} 在基期缺少或為零時須留空"


def file_path(root, table):
    folder = root if table == "company_master" else root / "processed"
    return folder / f"{table}.csv"


def read_table(data, table, master, issues):
    rows = []
    keys, seen = {}, set()
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = next(reader, [])
    expected = COLUMNS[table]
    if Counter(header) != Counter(expected):
        missing = sorted(set(expected) - set(header))
        issues.append(f"{table}.csv 標頭錯誤，缺欄 {missing}，多餘或重複欄數 "
                      f"{sum((Counter(header) - Counter(expected)).values())}")
        return rows
    for values in reader:
        where = f"{table}.csv 實體行末 {reader.line_num}"
        if len(values) != len(header):
            issues.append(f"{where} 欄數與標頭不符")
            continue
        row = {}
        for field, value in zip(header, values):
            try:
                row[field] = convert(table, field, value)
            except ValueError as error:
                issues.append(f"{where} {field} {error}")
        if len(row) != len(header):
            continue
        key = tuple(row[field] for field in KEYS[table])
        if key in keys:
            issues.append(f"{where} {KEYS[table]} 主鍵與第 {keys[key]} 行重複")
        keys[key] = reader.line_num
        issues.extend(f"{where} {error}" for error in check_row(table, row, master, seen))
        rows.append(row)
    if not rows:
        issues.append(f"{table}.csv 沒有可驗收的資料，請先確認交付範圍")
    return rows


def load_snapshot(root):
    snapshot, issues, digests = {}, [], {}
    # 先確認交付完整，避免把缺少主檔誤報成整批關聯錯誤。
    inputs = {}
    for table in COLUMNS:
        path = file_path(root, table)
        try:
            inputs[table] = path.read_bytes()
        except OSError as error:
            issues.append(f"{path.relative_to(root)} 無法讀取，請核對位置或權限 ({type(error).__name__})")
    if issues:
        return snapshot, issues, digests

    master = {}
    for table, data in inputs.items():
        digests[table] = hashlib.sha256(data).hexdigest()
        try:
            snapshot[table] = read_table(data, table, master, issues)
        except (UnicodeError, csv.Error) as error:
            issues.append(f"{table}.csv 請核對 UTF-8 與 CSV 格式 ({type(error).__name__})")
            snapshot[table] = []
        if table == "company_master":
            if issues:
                return snapshot, issues, digests
            master = {r["company_tax_id"]: r for r in snapshot[table]}
    registered = {r["company_tax_id"] for r in snapshot["companies"]}
    for tax in master.keys() - registered:
        issues.append(f"companies.csv 缺主檔公司統編 {tax} 的有效登記資料")
    return snapshot, issues, digests


def report(snapshot, digests):
    for table, rows in snapshot.items():
        nulls = [f"{field}={sum(row[field] is None for row in rows)}"
                 for field in COLUMNS[table] if field in OPTIONAL[table]]
        print(f"{table} 筆數={len(rows)} SHA256={digests[table]}")
        print("  NULL", *nulls)
    revenue = snapshot["monthly_revenue"]
    print("營收口徑", dict(Counter(r["reporting_scope"] for r in revenue)))
    months = [r["revenue_month"] for r in revenue]
    print("營收月份", min(months), "至", max(months))
    print("公告序號種類（不計空值）", len({r["announcement_id"] for r in snapshot["announcements"]
                                         if r["announcement_id"] is not None}))


def tuples_for(table, rows):
    return [tuple(row[field] for field in COLUMNS[table]) for row in rows]


def differences(snapshot, current):
    """不依賴資料庫回傳順序，連多餘列、筆數相同但值不同的情況都要檢出。"""
    changed = []
    for table in COLUMNS:
        expected = Counter(tuples_for(table, snapshot[table]))
        actual = Counter(current[table])
        if expected != actual:
            missing = sum((expected - actual).values())
            extra = sum((actual - expected).values())
            changed.append(f"{table} 缺少或不同 {missing} 列，多出或不同 {extra} 列")
    return changed


def read_database(cursor):
    result = {}
    for table, fields in COLUMNS.items():
        cursor.execute(f"SELECT {', '.join(fields)} FROM public.{table}")
        result[table] = cursor.fetchall()
    return result


class ReviewNeeded(Exception):
    """只帶可顯示的摘要，不附上連線資訊或資料列。"""


def compare_or_insert(cursor, snapshot, apply):
    if apply:
        # 僅在首次匯入期間排除並行寫入，鎖不到就停止。
        targets = ", ".join(f"public.{table}" for table in COLUMNS)
        cursor.execute(f"LOCK TABLE {targets} IN SHARE ROW EXCLUSIVE MODE NOWAIT")
    current = read_database(cursor)
    if not apply or any(current.values()):
        changed = differences(snapshot, current)
        if changed:
            raise ReviewNeeded("既有資料與輸入不一致，不寫入。\n" + "\n".join(changed))
        return "五表逐欄相同，未寫入。"

    for table, fields in COLUMNS.items():
        # 表名和欄名固定，所有資料值一律交由驅動程式綁定。
        placeholders = ", ".join(["%s"] * len(fields))
        sql = f"INSERT INTO public.{table} ({', '.join(fields)}) VALUES ({placeholders})"
        cursor.executemany(sql, tuples_for(table, snapshot[table]))
    changed = differences(snapshot, read_database(cursor))
    if changed:
        raise ReviewNeeded("寫入後對帳不符，取消整批。\n" + "\n".join(changed))
    return "首次匯入已提交，五表逐欄相同。"


def database_action(snapshot, apply):
    try:
        import psycopg2
    except ImportError:
        raise ReviewNeeded("連線模式需要 main 所列 psycopg2-binary，請先確認環境。") from None

    connection = None
    try:
        # 主機、使用者與驗證由外部 libpq 設定提供。程式不讀取 .env。
        connection = psycopg2.connect(dbname=DATABASE, connect_timeout=8)
        connection.set_session(
            isolation_level="READ COMMITTED" if apply else "REPEATABLE READ",
            readonly=not apply,
        )
        # 同一筆交易涵蓋五表，正常離開才提交，例外則回滾。
        with connection:
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL TIME ZONE 'UTC'")
                cursor.execute("SELECT current_database()")
                if cursor.fetchone()[0] != DATABASE:
                    raise ReviewNeeded("非指定專案資料庫，停止操作。")
                message = compare_or_insert(cursor, snapshot, apply)
        return message
    except psycopg2.Error as error:
        # 不列印驅動程式原始錯誤，以免顯示連線資訊或資料內容。
        raise ReviewNeeded(
            f"資料庫操作未確認成功，SQLSTATE={error.pgcode or '無'}。"
            "請核對版本、連線、權限、五表結構及鎖。若提交時斷線，先用 --verify 對帳。"
        ) from None
    finally:
        if connection is not None:
            connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR,
                        help="包含 company_master.csv 和 processed/ 的 data 目錄")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="只檢查 CSV（預設）")
    mode.add_argument("--verify", action="store_true", help="連線後以唯讀交易逐欄對帳")
    mode.add_argument("--apply", action="store_true", help="僅當五表全空時首次寫入")
    args = parser.parse_args(argv)
    snapshot, issues, digests = load_snapshot(args.data_dir)
    if issues:
        print(f"待確認清單，共 {len(issues)} 項，未連線。", file=sys.stderr)
        for issue in issues:
            print(issue, file=sys.stderr)
        return 1
    report(snapshot, digests)
    if not args.apply and not args.verify:
        print("離線檢查通過，未連線。")
        return 0
    try:
        print(database_action(snapshot, args.apply))
    except ReviewNeeded as error:
        print(f"待確認：{error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
