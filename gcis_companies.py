"""依團隊交換規格 v0.1 擷取公司登記資料。使用專案鎖定的 Pydantic 版本。"""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from email.parser import BytesHeaderParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


from pydantic import ValidationError

from schemas import Company, CompanyIdentity, TAX_ID_PATTERN


MASTER_FILE = Path(__file__).resolve().parent / "data" / "company_master.csv"
API = "https://data.gcis.nat.gov.tw/od/data/api/5F64D864-61CB-4D0D-8AD9-492047CC1EA6"
TAIPEI = timezone(timedelta(hours=8))
REQUEST_INTERVAL = 1.0
last_request_finished = None
WINDOWS_CURL = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "curl.exe"
TAX_IDS = (
    "84355899", "30901647", "07618057", "33838628", "53186146",
    "97015768", "12858252", "16394917", "16044341", "22101002",
    "75940820", "83599094", "12613876", "80112843", "47086838",
)
COLUMNS = (
    "company_tax_id", "company_name", "company_status", "capital_stock_twd",
    "paid_in_capital_twd", "responsible_name", "company_address_raw",
    "company_address_clean", "company_setup_date_raw", "company_setup_date",
    "company_change_date_raw", "company_change_date", "register_authority",
    "source_name", "source_url", "source_file", "source_record_id",
    "source_as_of", "source_period", "retrieved_at", "quality_flags",
)


def now():
    return datetime.now(TAIPEI)


def query_url(tax_id, skip):
    parameters = {"$format": "json", "$filter": f"Business_Accounting_NO eq {tax_id}",
                  "$skip": skip, "$top": 50}
    return API + "?" + urlencode(parameters, quote_via=quote)


def windows_request(url):
    """使用 Windows 內建 curl 的 Schannel 進行 HTTPS 憑證驗證。"""
    try:
        result = subprocess.run(
            [str(WINDOWS_CURL), "--disable", "--silent", "--show-error",
             "--include", "--suppress-connect-headers", "--max-time", "15",
             "--header", "Accept: application/json", "--url", url],
            capture_output=True, timeout=20, check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise URLError("Windows curl 執行逾時") from error
    if result.returncode != 0:
        raise URLError(result.stderr.decode("utf-8", errors="replace").strip()
                       or f"Windows curl 結束代碼 {result.returncode}")

    response = result.stdout
    while True:
        header, separator, body = response.partition(b"\r\n\r\n")
        status_line, _, header_fields = header.partition(b"\r\n")
        status_match = re.fullmatch(rb"HTTP/\S+ (\d{3})(?: .*)?", status_line)
        if not separator or status_match is None:
            raise URLError("無法讀取 Windows curl 回傳的 HTTP 狀態")
        status = int(status_match.group(1))
        if status < 200:
            response = body
            continue
        if not 200 <= status < 300:
            headers = BytesHeaderParser().parsebytes(header_fields)
            raise HTTPError(url, status, "", headers, None)
        return body


def request_body(url):
    """以上一次請求結束為起點，至少等一秒才發出下一次。"""
    global last_request_finished
    if last_request_finished is not None:
        while (remaining := last_request_finished + REQUEST_INTERVAL - time.monotonic()) > 0:
            time.sleep(remaining)
    retrieved_at = now().isoformat(timespec="seconds")
    try:
        if sys.platform == "win32" and WINDOWS_CURL.is_file():
            return windows_request(url), retrieved_at
        request = Request(url, headers={"Accept": "application/json"})
        with urlopen(request, timeout=15) as response:
            return response.read(), retrieved_at
    finally:
        last_request_finished = time.monotonic()


def fetch(url):
    """只重試暫時性 HTTP／網路錯誤，保留最後一次錯誤。"""
    for attempt in range(3):
        try:
            return request_body(url)
        except HTTPError as error:
            status = error.code
            retry_after = error.headers.get("Retry-After", "")
            error.close()
            if status in (401, 403):
                raise RuntimeError(f"HTTP {status}，請確認官方來源 IP 白名單") from error
            if status not in (408, 429, 500, 502, 503, 504) or attempt == 2:
                raise RuntimeError(f"HTTP {status}") from error
            delay = int(retry_after) if retry_after.isascii() and retry_after.isdigit() else 0
            if delay > 60:
                raise RuntimeError(f"HTTP {status}，伺服器要求 {delay} 秒後再試") from error
            time.sleep(max(delay, 2 ** attempt))
        except (OSError, URLError) as error:
            if attempt == 2:
                raise RuntimeError(f"連線或讀取失敗（{error}）") from error
            time.sleep(2 ** attempt)


def api_rows(payload):
    """接受記錄陣列及常見 JSON 包裝，其他格式列入待確認。"""
    if isinstance(payload, dict):
        payload = payload.get("value", payload.get("data", payload))
    if isinstance(payload, dict) and "Business_Accounting_NO" in payload:
        payload = [payload]
    if not isinstance(payload, list) or any(not isinstance(row, dict) for row in payload):
        raise ValueError("API JSON 結構異常，請查閱原始回應")
    return payload


def collect(tax_id, batch, stats):
    """儲存每頁原始回應，收完所有頁面後才交付這家公司的記錄。"""
    records = []
    for skip in range(0, 500001, 50):
        url = query_url(tax_id, skip)
        body, retrieved_at = fetch(url)
        relative_path = f"raw/{tax_id}_{skip}.json"
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeError) as error:
            (batch / f"raw/{tax_id}_{skip}.bin").write_bytes(body)
            raise ValueError("API 回傳非 JSON，原始回應已存為 .bin") from error
        (batch / relative_path).write_bytes(body)
        rows = api_rows(payload)
        stats["raw_count"] += len(rows)
        records.extend((row, url, relative_path, retrieved_at) for row in rows)
        if len(rows) < 50:
            return records
    raise ValueError("已達官方分頁上限，請檢查回傳資料")


def source_text(value):
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        return str(value)
    return None


def clean_text(value):
    text = source_text(value)
    if text is None or text.strip().casefold() in ("", "-", "none", "nan", "不詳"):
        return None
    return text.strip()


def parse_date(raw, field, issues):
    value = clean_text(raw)
    if value is None:
        return None
    try:
        if re.fullmatch(r"[0-9]{7}", value) and int(value[:3]) > 0:
            result = date(int(value[:3]) + 1911, int(value[3:5]), int(value[5:]))
        elif re.fullmatch(r"[0-9]{8}", value):
            result = date(int(value[:4]), int(value[4:6]), int(value[6:]))
        elif re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            result = date.fromisoformat(value)
        else:
            raise ValueError
        if result > now().date():
            raise ValueError
        return result.isoformat()
    except ValueError:
        issues.append(("invalid_date", field))
        return None


def parse_amount(raw, field, issues):
    value = clean_text(raw)
    if value is None:
        return None
    if re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", value):
        return int(value.replace(",", ""))
    issues.append(("invalid_amount", field))
    return None


def normalize(record, url, source_file, retrieved_at):
    """保留原始日期與地址，清洗欄位另外寫入。"""
    issues = []
    address = source_text(record.get("Company_Location"))
    setup = source_text(record.get("Company_Setup_Date"))
    change = source_text(record.get("Change_Of_Approval_Data"))
    row = {
        "company_tax_id": clean_text(record.get("Business_Accounting_NO")),
        "company_name": clean_text(record.get("Company_Name")),
        "company_status": clean_text(record.get("Company_Status_Desc")),
        "capital_stock_twd": parse_amount(record.get("Capital_Stock_Amount"), "capital_stock_twd", issues),
        "paid_in_capital_twd": parse_amount(record.get("Paid_In_Capital_Amount"), "paid_in_capital_twd", issues),
        "responsible_name": clean_text(record.get("Responsible_Name")),
        "company_address_raw": address,
        "company_address_clean": " ".join(address.split()) if clean_text(address) is not None else None,
        "company_setup_date_raw": setup,
        "company_setup_date": parse_date(setup, "company_setup_date", issues),
        "company_change_date_raw": change,
        "company_change_date": parse_date(change, "company_change_date", issues),
        "register_authority": clean_text(record.get("Register_Organization_Desc")),
        "source_name": "GCIS_COMPANY",
        "source_url": url,
        "source_file": source_file,
        "source_record_id": clean_text(record.get("Business_Accounting_NO")),
        "source_as_of": None,
        "source_period": None,
        "retrieved_at": retrieved_at,
    }
    row["quality_flags"] = ";".join(dict.fromkeys(code for code, _ in issues)) or None
    try:
        Company.model_validate(row)
    except ValidationError as error:
        for detail in error.errors():
            field = detail["loc"][0]
            code = "missing_required" if clean_text(row.get(field)) is None else "invalid_field"
            issues.append((code, field))
        row["quality_flags"] = ";".join(dict.fromkeys(code for code, _ in issues))
    return row, issues


def write_json(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def research_tax_ids():
    try:
        file = MASTER_FILE.open(encoding="utf-8-sig", newline="")
    except FileNotFoundError:
        return list(TAX_IDS)
    with file:
        reader = csv.DictReader(file, strict=True)
        fields = reader.fieldnames or []
        if not set(CompanyIdentity.model_fields).issubset(fields) or len(fields) != len(set(fields)):
            raise ValueError("共同名單標頭不符")
        identifiers = []
        stocks = set()
        for row in reader:
            if None in row or None in row.values():
                raise ValueError("共同名單欄數與標頭不符")
            identity = CompanyIdentity.model_validate(row)
            if identity.company_tax_id in identifiers or identity.stock_code in stocks:
                raise ValueError("共同名單的統編或股票代號重複")
            identifiers.append(identity.company_tax_id)
            stocks.add(identity.stock_code)
        if len(identifiers) != len(TAX_IDS):
            raise ValueError("共同名單應包含 15 家研究公司")
        return identifiers


def process_company(tax_id, batch, clean_rows, review):
    stats = {"company_tax_id": tax_id, "raw_count": 0, "matched_count": 0,
             "duplicate_count": 0, "source_url": query_url(tax_id, 0)}

    candidates = {}
    try:
        for record, url, path, retrieved_at in collect(tax_id, batch, stats):
            identifier = clean_text(record.get("Business_Accounting_NO"))
            if identifier != tax_id:
                code = ("unmatched_company" if identifier and re.fullmatch(TAX_ID_PATTERN, identifier)
                        else "invalid_identifier")
                review.append({"queried_tax_id": tax_id, "status": code, "source_file": path,
                               "source_record_id": identifier})
                continue
            stats["matched_count"] += 1
            key = json.dumps(record, sort_keys=True, ensure_ascii=False)
            if key in candidates:
                stats["duplicate_count"] += 1
            else:
                candidates[key] = normalize(record, url, path, retrieved_at)
    except (RuntimeError, ValueError) as error:
        status = "fetch_error" if isinstance(error, RuntimeError) else "invalid_response"
        stats["status"] = status
        stats["error"] = str(error)
        review.append({"queried_tax_id": tax_id, "status": status, "message": str(error)})
    else:
        stats["status"] = "no_data" if not stats["raw_count"] else "no_match"
        if stats["status"] == "no_data":
            review.append({"queried_tax_id": tax_id, "status": "no_data"})
        if len(candidates) > 1:
            stats["status"] = "conflicting_duplicate"
            for row, issues in candidates.values():
                review.append({"queried_tax_id": tax_id, "status": "conflicting_duplicate",
                               "record": row, "issues": issues})
        elif len(candidates) == 1:
            row, issues = next(iter(candidates.values()))
            stats["status"] = "ok"
            if issues:
                review.append({"queried_tax_id": tax_id, "status": "field_issue",
                               "record": row, "issues": issues})
                stats["status"] = "field_issue"
            # 必填值齊全的記錄可交付，可空日期異常仍留旗標。
            if not any(code in {"missing_required", "invalid_field"} for code, _ in issues):
                clean_rows.append(row)
    error_message = stats.get("error")
    message = f"｜{error_message}" if error_message else ""
    print(f"{tax_id} {stats['status']}{message}", flush=True)
    return stats


def write_outputs(batch, clean_rows, review, checks):
    with (batch / "companies.csv").open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(clean_rows)
    write_json(batch / "companies.json", clean_rows)
    write_json(batch / "needs_review.json", review)
    lines = [
        "GCIS 公司登記資料｜程式 1.0｜團隊交換規格 v0.1",
        f"官方端點 {API}",
        f"批次完成時間 {now().isoformat(timespec='seconds')}",
        "來源未提供明確資料截至日及期別，source_as_of、source_period 留空。",
        "依查詢統編精確匹配，完全相同的原始記錄去重。",
        "無法清洗的必要欄位或互相衝突的同統編記錄移入待確認。",
        "待確認筆數為清單項目數，同一項目可同時有多種異常。",
        f"查詢公司數 {len(checks)}",
        f"原始筆數 {sum(item['raw_count'] for item in checks)}",
        f"篩選後筆數（去重前） {sum(item['matched_count'] for item in checks)}",
        f"完全重複移除數 {sum(item['duplicate_count'] for item in checks)}",
        f"清洗交付筆數 {len(clean_rows)}",
        f"待確認筆數 {len(review)}",
    ]
    for code in ("missing_required", "invalid_date", "invalid_amount", "invalid_identifier"):
        count = sum(
            int(item["status"] == code)
            + sum(issue_code == code for issue_code, _ in item.get("issues", []))
            for item in review
        )
        lines.append(f"{code} 次數 {count}")
    lines.extend(f"{item['company_tax_id']} 匹配 {item['matched_count']} 筆｜{item['status']}｜{item['source_url']}"
                 for item in checks)
    (batch / "quality_report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tax-id", nargs="+", metavar="統編", help="指定 8 位數公司統編，預設讀取 data/company_master.csv，缺檔時使用既有 15 家名單")
    parser.add_argument("--out-dir", type=Path, default=Path("gcis_output"), help="輸出目錄")
    args = parser.parse_args()
    try:
        tax_ids = list(dict.fromkeys(args.tax_id)) if args.tax_id else research_tax_ids()
    except (OSError, ValueError, csv.Error) as error:
        parser.error(f"無法讀取研究公司名單（{error}）")
    if any(not re.fullmatch(TAX_ID_PATTERN, value) for value in tax_ids):
        parser.error("統編須為 8 位半形數字，包含前導零")

    # 每次使用新的批次目錄，原始檔及歷次輸出皆可追溯。
    batch = args.out_dir / now().strftime("%Y%m%d_%H%M%S_%f")
    (batch / "raw").mkdir(parents=True, exist_ok=False)
    clean_rows = []
    review = []
    checks = []
    for tax_id in tax_ids:
        checks.append(process_company(tax_id, batch, clean_rows, review))
    write_outputs(batch, clean_rows, review, checks)
    print(f"輸出目錄 {batch.resolve()}｜交付 {len(clean_rows)} 家｜待確認 {len(review)} 筆")
    return 1 if review else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except OSError as error:
        sys.exit(f"無法讀寫本機檔案（{error}）")
    except KeyboardInterrupt:
        sys.exit("已中止，已下載的原始回應仍保留在批次目錄。")
