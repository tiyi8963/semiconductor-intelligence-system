"""GCIS 公司登記擷取、清洗與批次交付。"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "gcis_output"

VERSION = "2.0.1"
SPEC_VERSION = "v0.1（依專案 schemas.py；HackMD 原文待核對）"
API_URL = "https://data.gcis.nat.gov.tw/od/data/api/5F64D864-61CB-4D0D-8AD9-492047CC1EA6"
TAIPEI = timezone(timedelta(hours=8))
PAGE_SIZE, MAX_SKIP, MAX_PAGES = 50, 500_000, 20
MAX_RETRY_WAIT = 120
TAX_ID = re.compile(r"[0-9]{8}")
STOCK_CODE = re.compile(r"[0-9]{4}")
BATCH_NAME = re.compile(r"([0-9]{8})[T_]([0-9]{6})_([0-9]{6})(?:[+-][0-9]{4})?")
RAW_PAGE_NAME = re.compile(r"[0-9]{8}_[0-9]{1,6}\.json")
MISSING = {"", "none", "null", "nan", "不詳", "-", "—", "–"}
SECRET = re.compile(
    r'(?i)\b(?:j?sessionid|session[_-]id|access[_-]token|refresh[_-]token|'
    r'csrf[_-]?token|api[_-]?key|password|authorization|set-cookie)\b'
    r'["\']?\s*[=:]|\bbearer\s+[a-z0-9._~+/=-]+|-----BEGIN .*PRIVATE KEY-----'
)
FALLBACK = {
    "84355899": "3131", "30901647": "3583", "07618057": "2467",
    "33838628": "5443", "53186146": "6640", "97015768": "6187",
    "12858252": "3413", "16394917": "6532", "16044341": "3551",
    "22101002": "8027", "75940820": "3178", "83599094": "6829",
    "12613876": "6788", "80112843": "6895", "47086838": "6953",
}
FIELDS = (
    "company_tax_id", "company_name", "company_status", "capital_stock_twd",
    "paid_in_capital_twd", "responsible_name", "company_address_raw",
    "company_address_clean", "company_setup_date_raw", "company_setup_date",
    "company_change_date_raw", "company_change_date", "register_authority",
    "source_name", "source_url", "source_file", "source_record_id", "source_as_of",
    "source_period", "retrieved_at", "quality_flags",
)
REQUIRED = FIELDS[:10]
TEXT_FIELDS = {
    "Company_Name": "company_name",
    "Company_Status_Desc": "company_status",
    "Responsible_Name": "responsible_name",
    "Register_Organization_Desc": "register_authority",
}
AMOUNT_FIELDS = {
    "Capital_Stock_Amount": "capital_stock_twd",
    "Paid_In_Capital_Amount": "paid_in_capital_twd",
}
MESSAGES = {
    "unauthorized_ip": "官方拒絕授權，請確認對外 IP 已獲白名單授權。",
    "daily_quota": "官方每日介接額度已耗盡。",
    "connection_limit": "官方連線限制或 HTTP 429。",
    "service_unavailable": "官方維護或服務暫時不可用。",
    "invalid_parameters": "官方拒絕查詢參數，請核對開發指引。",
    "endpoint_unavailable": "端點不存在、未開放或回傳非預期轉址。",
    "timeout": "連線或讀取逾時。",
    "network_error": "網路傳輸失敗。",
    "tls_error": "HTTPS 憑證或 TLS 驗證失敗。",
    "http_error": "其他 HTTP 錯誤。",
    "non_json": "回應無法解析為 JSON。",
    "invalid_response": "JSON 結構有誤、超過分頁大小，或回應含疑似秘密資訊。",
    "no_data": "查詢成功且回傳空陣列。",
    "missing_raw": "找不到從 skip=0 開始的原始回應。",
    "incomplete_pagination": "缺少後續頁面、偵測到重複頁，或達到分頁上限。",
    "missing_source": "原始查詢網址、擷取時間或回應狀態無法確認。",
    "retry_after_limit": "官方要求的等待時間超過本次執行上限，已停止後續查詢。",
    "batch_stopped": "批次已停止，尚未進行後續查詢。",
}
TRANSIENT = {"connection_limit", "service_unavailable", "timeout", "network_error"}
STOP_CODES = {"unauthorized_ip", "daily_quota", "invalid_parameters",
              "endpoint_unavailable", "tls_error", "retry_after_limit"}


@dataclass
class Page:
    source_file: str
    source_url: str | None = None
    retrieved_at: str | None = None
    http_status: int | None = None
    rows: list[Any] = field(default_factory=list)
    error: str | None = None
    retry_after: float = 0


@dataclass
class Acquisition:
    pages: list[Page]
    status: str
    reason: str | None = None


def now_taipei() -> datetime:
    return datetime.now(TAIPEI)


def valid_tax_id(value: Any) -> bool:
    return isinstance(value, str) and TAX_ID.fullmatch(value) is not None


def load_company_master(path: Path, allow_fallback: bool,
                        validate_identity: Callable[[dict[str, str]], Any] | None = None) -> dict[str, str]:
    if not path.exists() and allow_fallback:
        return FALLBACK.copy()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        columns = reader.fieldnames or []
        if not {"company_tax_id", "stock_code"} <= set(columns) or len(columns) != len(set(columns)):
            raise ValueError("company_master.csv 須有唯一欄名 company_tax_id 與 stock_code。")
        result: dict[str, str] = {}
        stocks: set[str] = set()
        for row in reader:
            tax_id = (row["company_tax_id"] or "").strip()
            stock = (row["stock_code"] or "").strip()
            if (None in row or None in row.values() or not valid_tax_id(tax_id)
                or not STOCK_CODE.fullmatch(stock) or tax_id in result or stock in stocks):
                raise ValueError(f"company_master.csv 第 {reader.line_num} 列統編或股票代號無效或重複。")
            if validate_identity:
                validate_identity({"company_tax_id": tax_id, "stock_code": stock})
            result[tax_id] = stock
            stocks.add(stock)
    if not result:
        raise ValueError("company_master.csv 沒有研究公司。")
    return result


def build_api_params(tax_id: str, skip: int) -> dict[str, str | int]:
    return {"$format": "json", "$filter": f"Business_Accounting_NO eq {tax_id}",
            "$skip": skip, "$top": PAGE_SIZE}


def verified_url(url: Any, tax_id: str, skip: int) -> str | None:
    """只接受指向該統編及頁面的官方 URL，避免保存額外參數或憑證。"""
    if not isinstance(url, str) or re.search(r"[\x00-\x20\x7f]", url):
        return None
    try:
        parts = urlsplit(url)
        query = parse_qs(parts.query, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        return None
    endpoint = urlsplit(API_URL)
    expected = {key: [str(value)] for key, value in build_api_params(tax_id, skip).items()}
    if (parts.scheme, parts.netloc, parts.path, parts.fragment) == (
        endpoint.scheme, endpoint.netloc, endpoint.path, ""
    ) and query == expected:
        return url
    return None


def verified_time(value: Any) -> str | None:
    if not isinstance(value, str) or "T" not in value:
        return None
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if timestamp.utcoffset() is not None:
            return timestamp.astimezone(TAIPEI).isoformat()
    except (ValueError, OverflowError):
        pass
    return None


def missing(value: Any) -> bool:
    return (value is None or isinstance(value, str) and value.strip().casefold() in MISSING
            or isinstance(value, float) and math.isnan(value))


def clean_text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and not missing(value) else None


def clean_amount(value: Any) -> int | None:
    if type(value) is int:
        return value if value >= 0 else None
    text = clean_text(value)
    if text is None or not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", text):
        return None
    try:
        return int(text.replace(",", ""))
    except ValueError:
        return None


def convert_roc_date(value: Any) -> date | None:
    text = clean_text(value)
    if text is None or not re.fullmatch(r"[0-9]{7}", text) or text[:3] == "000":
        return None
    try:
        return date(int(text[:3]) + 1911, int(text[3:5]), int(text[5:]))
    except ValueError:
        return None


def read_json(body: bytes) -> Any:
    def invalid_constant(value: str) -> Any:
        raise ValueError(f"JSON 含非標準數值 {value}")

    def unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("JSON 含重複物件鍵")
        return obj

    data = json.loads(body.decode("utf-8-sig"), parse_constant=invalid_constant,
                      object_pairs_hook=unique_keys)
    # 拒絕無法以 UTF-8 輸出的孤立代理字元。
    json.dumps(data, ensure_ascii=False).encode("utf-8")
    return data


def classify_response(body: bytes, status: int | None) -> tuple[list[Any], str | None, bool]:
    """先辨識官方錯誤訊息，因為應用層錯誤可能仍使用 HTTP 200。"""
    try:
        payload = read_json(body)
        is_json = True
    except (ValueError, RecursionError):
        payload, is_json = None, False
    known_fields = {"Business_Accounting_NO", "Company_Location", "Company_Setup_Date",
                    "Change_Of_Approval_Data", *TEXT_FIELDS, *AMOUNT_FIELDS}
    # 不把合法公司欄位中的文字誤認為整個 API 的錯誤訊息。
    records_shape = isinstance(payload, list) and (
        not payload or any(isinstance(row, dict) and known_fields.intersection(row) for row in payload)
    )
    searchable = json.dumps(payload, ensure_ascii=False) if is_json else body.decode("utf-8-sig", errors="replace")
    if status in (401, 403) or not records_shape and "非授權介接之IP" in searchable:
        return [], "unauthorized_ip", is_json
    if not records_shape or status is not None and not 200 <= status < 300:
        for phrases, code in (
            (("超出本日最大介接次數",), "daily_quota"),
            (("本平臺介接服務達上限", "超出同時最大連線數量"), "connection_limit"),
            (("資料庫維護中", "暫時停止API服務"), "service_unavailable"),
            (("$format參數有誤", "$filter參數有誤", "$skip參數有誤", "$top參數有誤"), "invalid_parameters"),
            (("此API不存在", "此API不開放"), "endpoint_unavailable"),
        ):
            if any(phrase in searchable for phrase in phrases):
                return [], code, is_json
    if status is not None and not 200 <= status < 300:
        if status == 429:
            return [], "connection_limit", is_json
        if status == 408:
            return [], "timeout", is_json
        if status in (500, 502, 503, 504):
            return [], "service_unavailable", is_json
        if status in (400, 422):
            return [], "invalid_parameters", is_json
        if status in (404, 410) or 300 <= status < 400:
            return [], "endpoint_unavailable", is_json
        return [], "http_error", is_json
    if not is_json:
        return [], "non_json", False
    if not isinstance(payload, list) or len(payload) > PAGE_SIZE:
        return [], "invalid_response", True
    return payload, None, True


def contains_secret(body: bytes) -> bool:
    try:
        decoded = read_json(body)
        content = json.dumps(decoded, ensure_ascii=False)
    except (ValueError, RecursionError):
        content = body.decode("utf-8-sig", errors="replace")
    return SECRET.search(content) is not None


def export_json(path: Path, data: Any) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, allow_nan=False, indent=2)
        handle.write("\n")


def save_raw_data(raw_dir: Path, stem: str, body: bytes | None, page: Page,
                  is_json: bool, diagnostic_only: bool) -> None:
    if diagnostic_only:
        # HTML 可能包含隱藏的憑證或 session。保留除錯指紋及分類。
        page.source_file = f"raw/{stem}.diagnostic.json"
        export_json(raw_dir.parent / page.source_file, {
            "sha256": hashlib.sha256(body).hexdigest() if body is not None else None,
            "body_bytes": len(body) if body is not None else None,
            "reason": page.error,
        })
    else:
        page.source_file = f"raw/{stem}{'.json' if is_json else '.txt'}"
        with (raw_dir.parent / page.source_file).open("xb") as handle:
            handle.write(body or b"")
    save_page_metadata(raw_dir, stem, page)


def save_page_metadata(raw_dir: Path, stem: str, page: Page) -> None:
    export_json(raw_dir / f"{stem}.meta.json", {
        "source_url": page.source_url, "retrieved_at": page.retrieved_at,
        "http_status": page.http_status, "error": page.error,
    })


def retry_after_seconds(header: str | None) -> float:
    if not header:
        return 0
    try:
        if re.fullmatch(r"[0-9]+", header.strip()):
            return float(header)
        until = parsedate_to_datetime(header)
        if until.tzinfo is None:
            until = until.replace(tzinfo=timezone.utc)
        return max(0, (until - now_taipei()).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return 0


def fetch_company_data(raw_dir: Path, tax_id: str, skip: int, args: argparse.Namespace,
                       requests: Any, next_request: list[float]) -> Page:
    for attempt in range(1, args.attempts + 1):
        time.sleep(max(0, next_request[0] - time.monotonic()))
        body, is_json, diagnostic = None, False, True
        page = Page("")
        try:
            response = requests.get(API_URL, params=build_api_params(tax_id, skip),
                                    timeout=args.timeout, verify=True, allow_redirects=False)
        except requests.exceptions.SSLError:
            page.error = "tls_error"
        except requests.exceptions.Timeout:
            page.error = "timeout"
        except requests.exceptions.RequestException:
            page.error = "network_error"
        else:
            page.retrieved_at = now_taipei().isoformat()
            page.source_url = verified_url(response.url, tax_id, skip)
            page.http_status = response.status_code
            body = response.content
            page.rows, page.error, is_json = classify_response(body, page.http_status)
            sensitive = contains_secret(body)
            diagnostic = sensitive or not is_json and b"<" in body
            if sensitive and page.error is None:
                page.rows, page.error = [], "invalid_response"
            if page.error in TRANSIENT:
                page.retry_after = retry_after_seconds(response.headers.get("Retry-After"))
                if page.retry_after > MAX_RETRY_WAIT:
                    page.error = "retry_after_limit"
        retry = page.error in TRANSIENT and attempt < args.attempts
        delay = max(args.interval, page.retry_after, 2 ** (attempt - 1) if retry else 0)
        next_request[0] = time.monotonic() + delay
        stem = f"{tax_id}_{skip}" + (f".retry{attempt}" if retry else "")
        save_raw_data(raw_dir, stem, body, page, is_json, diagnostic)
        if not retry:
            return page
    raise AssertionError("至少須執行一次請求")


def load_legacy_sources(raw_dir: Path) -> dict[str, dict[str, str]]:
    """沿用舊版同批 companies.json 有明確逐頁引用的來源證據。"""
    if raw_dir.name != "raw":
        return {}
    legacy_file = raw_dir.parent / "companies.json"
    if not legacy_file.is_file():
        return {}
    try:
        rows = read_json(legacy_file.read_bytes())
    except (ValueError, RecursionError):
        return {}
    if not isinstance(rows, list):
        return {}
    sources: dict[str, dict[str, str]] = {}
    conflicts: set[str] = set()
    for row in rows:
        if not isinstance(row, dict) or row.get("source_name") != "GCIS_COMPANY":
            continue
        name = row.get("source_file")
        match = re.fullmatch(r"raw/([0-9]{8})_([0-9]{1,6})\.json", name) if isinstance(name, str) else None
        if not match:
            continue
        tax_id, skip_text = match.groups()
        if row.get("company_tax_id") != tax_id or row.get("source_record_id") != tax_id:
            continue
        url = verified_url(row.get("source_url"), tax_id, int(skip_text))
        timestamp = verified_time(row.get("retrieved_at"))
        if url and timestamp:
            meta = {"source_url": url, "retrieved_at": timestamp}
            if name in sources and sources[name] != meta:
                conflicts.add(name)
            sources[name] = meta
    return {name: meta for name, meta in sources.items() if name not in conflicts}


def load_raw_data(source: Path, raw_dir: Path, tax_id: str, skip: int,
                  legacy_sources: dict[str, dict[str, str]]) -> Page | None:
    stem = f"{tax_id}_{skip}"
    paths = [source / (stem + ext) for ext in (".json", ".txt", ".diagnostic.json")]
    present = [path for path in paths if path.is_file()]
    if not present:
        return None
    if len(present) != 1:
        return Page("", error="invalid_response")
    path = present[0]
    body = path.read_bytes()
    meta_path = source / f"{stem}.meta.json"
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            candidate = read_json(meta_path.read_bytes())
            if isinstance(candidate, dict):
                meta = candidate
        except (ValueError, RecursionError):
            pass
    elif path.suffix == ".json" and path.name == f"{stem}.json":
        meta = dict(legacy_sources.get(f"raw/{path.name}", {}))
    status = meta.get("http_status")
    page = Page(
        "", verified_url(meta.get("source_url"), tax_id, skip),
        verified_time(meta.get("retrieved_at")), status if type(status) is int and 100 <= status <= 599 else None,
    )
    if path.name.endswith(".diagnostic.json"):
        reason = meta.get("error")
        page.error = reason if isinstance(reason, str) and reason in MESSAGES else "invalid_response"
        page.source_file = f"raw/{stem}.diagnostic.json"
        try:
            diagnostic = read_json(body)
        except (ValueError, RecursionError):
            diagnostic = None
        values = diagnostic if isinstance(diagnostic, dict) else {}
        digest, size = values.get("sha256"), values.get("body_bytes")
        export_json(raw_dir.parent / page.source_file, {
            "sha256": digest if isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest) else None,
            "body_bytes": size if type(size) is int and size >= 0 else None,
            "reason": page.error,
        })
        save_page_metadata(raw_dir, stem, page)
        return page
    page.rows, page.error, is_json = classify_response(body, page.http_status)
    sensitive = contains_secret(body)
    if sensitive and page.error is None:
        page.rows, page.error = [], "invalid_response"
    if meta.get("error") == "retry_after_limit" and page.error in TRANSIENT:
        page.error = "retry_after_limit"
    save_raw_data(raw_dir, stem, body, page, is_json, sensitive or not is_json and b"<" in body)
    return page


def fingerprint(data: Any) -> str:
    serialized = json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("ascii")).hexdigest()


def collect_pages(get_page: Callable[[int], Page | None]) -> Acquisition:
    pages: list[Page] = []
    full_page_hashes: set[str] = set()
    for skip in range(0, min(MAX_SKIP + 1, MAX_PAGES * PAGE_SIZE), PAGE_SIZE):
        page = get_page(skip)
        if page is None:
            if skip == 0:
                return Acquisition(pages, "unexecuted", "missing_raw")
            return Acquisition(pages, "failed", "incomplete_pagination")
        pages.append(page)
        if page.error:
            return Acquisition(pages, "failed", page.error)
        if len(page.rows) < PAGE_SIZE:
            if len(pages) > 1 and any(not p.source_url or not p.retrieved_at for p in pages):
                return Acquisition(pages, "failed", "missing_source")
            if not any(p.rows for p in pages) and (
                page.http_status is None or not page.source_url or not page.retrieved_at
            ):
                return Acquisition(pages, "failed", "missing_source")
            return Acquisition(pages, "success", "no_data" if not any(p.rows for p in pages) else None)
        key = fingerprint(page.rows)
        if key in full_page_hashes:
            break
        full_page_hashes.add(key)
    return Acquisition(pages, "failed", "incomplete_pagination")


def normalize_company(raw: dict[str, Any], page: Page,
                      tax_id: str) -> tuple[dict[str, Any], dict[str, list[str]], set[str]]:
    """輸出欄位依交換順序配置；異常欄位與阻擋交付的原因另行累計。"""
    record = dict.fromkeys(FIELDS)
    issues: dict[str, list[str]] = {}
    blockers: set[str] = set()
    record.update(source_name="GCIS_COMPANY", source_url=page.source_url,
                  source_file=page.source_file, retrieved_at=page.retrieved_at)
    source_id = raw.get("Business_Accounting_NO")
    if valid_tax_id(source_id):
        record["source_record_id"] = record["company_tax_id"] = source_id
        if source_id != tax_id:
            issues["unmatched_company"] = ["company_tax_id"]
    else:
        issues["invalid_identifier"] = ["company_tax_id"]
    blockers.update(issues)
    for original, target in TEXT_FIELDS.items():
        value = raw.get(original)
        record[target] = clean_text(value)
        if record[target] is None and not missing(value):
            issues.setdefault("invalid_text", []).append(target)
    address = raw.get("Company_Location")
    record["company_address_clean"] = clean_text(address)
    record["company_address_raw"] = address if record["company_address_clean"] is not None else None
    for original, target in AMOUNT_FIELDS.items():
        amount = raw.get(original)
        record[target] = clean_amount(amount)
        if record[target] is None and not missing(amount):
            issues.setdefault("invalid_amount", []).append(target)
            if isinstance(amount, str) and re.search(r"元|圓|千|萬|億|TWD|NTD|NT\$|USD|[$¥€£]", amount, re.IGNORECASE):
                issues.setdefault("unknown_unit", []).append(target)
    for original, target in (("Company_Setup_Date", "company_setup_date"),
                             ("Change_Of_Approval_Data", "company_change_date")):
        value = raw.get(original)
        if not missing(value) and isinstance(value, (str, int)) and not isinstance(value, bool):
            record[target + "_raw"] = str(value)
        converted = convert_roc_date(value)
        if converted and page.retrieved_at and converted > datetime.fromisoformat(page.retrieved_at).date():
            converted = None
        setup = record["company_setup_date"]
        if target == "company_change_date" and converted and setup and converted.isoformat() < setup:
            converted = None
        record[target] = converted.isoformat() if converted else None
        if not converted and not missing(value):
            issues.setdefault("invalid_date", []).append(target)
    # 截至日與期別目前沒有已核對的官方輸出欄位。
    absent = [column for column in REQUIRED if record[column] is None]
    if absent:
        issues["missing_required"] = absent
        blockers.add("missing_required")
    missing_source = [name for name in ("source_url", "source_file", "retrieved_at") if not record[name]]
    if missing_source:
        issues["missing_source"] = missing_source
        blockers.add("missing_source")
    return record, issues, blockers


def process_acquisition(tax_id: str, acquisition: Acquisition,
                        valid: list[dict[str, Any]], review: list[dict[str, Any]],
                        counts: Counter, flags: Counter, missing_fields: Counter,
                        validate_row: Callable[[dict[str, Any]], list[str]] | None) -> int:
    # 只對確實匹配的完整原始物件去重。相同統編的不同來源內容全部列待確認。
    candidates: list[tuple[Any, Page, int, bool]] = []
    seen: set[str] = set()
    matches = 0
    for page in acquisition.pages:
        for index, raw in enumerate(page.rows, start=1):
            counts["raw"] += 1
            matched = isinstance(raw, dict) and raw.get("Business_Accounting_NO") == tax_id
            if matched:
                matches += 1
                key = fingerprint(raw)
                if key in seen:
                    counts["deduplicated"] += 1
                    continue
                seen.add(key)
            candidates.append((raw, page, index, matched))
    counts["matched"] += matches
    for raw, page, index, matched in candidates:
        if isinstance(raw, dict):
            record, issues, blockers = normalize_company(raw, page, tax_id)
            missing_fields.update(column for column in FIELDS[:13] if record[column] is None)
        else:
            record, issues, blockers = None, {"invalid_response": []}, {"invalid_response"}
        if matched and len(seen) > 1:
            issues["conflicting_duplicate"] = []
            blockers.add("conflicting_duplicate")
        if acquisition.status != "success":
            issues["fetch_error"] = []
            blockers.add("fetch_error")
        if record is not None:
            record["quality_flags"] = ";".join(sorted(issues)) or None
            if not blockers and validate_row:
                invalid_fields = validate_row(record)
                if invalid_fields:
                    issues["invalid_schema"] = invalid_fields
                    blockers.add("invalid_schema")
                    record["quality_flags"] = ";".join(sorted(issues))
        flags.update(issues.keys())
        if blockers:
            review.append({"kind": "record", "query_tax_id": tax_id, "source_file": page.source_file,
                           "source_row": index, "issues": issues, "record": record})
        else:
            valid.append(record)
    if acquisition.reason:
        last_page = acquisition.pages[-1] if acquisition.pages else None
        review.append({"kind": "query", "query_tax_id": tax_id, "status": acquisition.status,
                       "quality_flags": acquisition.reason, "detail": MESSAGES[acquisition.reason],
                       "http_status": last_page.http_status if last_page else None,
                       "source_file": (last_page.source_file or None) if last_page else None})
    return matches


def export_csv(path: Path, records: list[dict[str, Any]]) -> None:
    with path.open("x", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)


def generate_quality_report(batch: Path, mode: str, master_label: str, uses_project_schema: bool,
                            results: list[tuple[str, Acquisition, int]],
                            counts: Counter, flags: Counter, missing_fields: Counter,
                            valid: list[dict[str, Any]], review: list[dict[str, Any]],
                            offline_source: Path | None = None) -> None:
    status = Counter(result.status for _, result, _ in results)
    reasons = Counter(result.reason for _, result, _ in results if result.reason)
    times = sorted({p.retrieved_at for _, result, _ in results for p in result.pages if p.retrieved_at})
    record_reviews = sum(entry["kind"] == "record" for entry in review)
    observed = status["success"] + status["failed"]
    lines = [
        f"GCIS 公司登記資料品質報告　程式版本 {VERSION}",
        f"交換規格版本：{SPEC_VERSION}", f"API 網址：{API_URL}",
        "提供機關：經濟部商業發展署。公司登記基本資料－應用一，政府資料開放授權條款第 1 版。",
        f"模式：{mode}　研究清單：{master_label}",
        *([f"離線輸入目錄：{offline_source.resolve()}"] if offline_source is not None else []),
        f"欄位驗證：{'專案 schemas.py 與清洗規則' if uses_project_schema else '獨立版清洗及驗證規則'}",
        f"資料擷取時間範圍（UTC+8，頁面來源紀錄）：{(' 至 '.join((times[0], times[-1]))) if times else '無紀錄'}",
        f"預期研究公司數量（本批選取）：{len(results)}",
        f"實際查詢公司數量（本次發出 HTTP）：{observed if mode == 'online' else 0}",
        f"有查詢結果的公司數量（離線為重播結果）：{observed}",
        f"查詢成功（含查無資料）：{status['success']}　失敗：{status['failed']}　未執行：{status['unexecuted']}",
        f"原始資料筆數（可解析的資料陣列）：{counts['raw']}",
        f"統編匹配後筆數（去重前）：{counts['matched']}",
        f"未匹配或無效統編／列結構筆數：{counts['raw'] - counts['matched']}",
        f"重複資料移除筆數：{counts['deduplicated']}",
        f"清洗後有效筆數：{len(valid)}",
        f"待確認筆數（資料列）：{record_reviews}　查詢事件：{len(review) - record_reviews}　清單總計：{len(review)}",
        "對帳：預期公司數＝成功＋失敗＋未執行；原始筆數＝匹配＋未匹配或結構有誤。",
        "對帳：原始筆數＝去重移除＋有效＋待確認資料列；查詢事件按公司額外計算。",
        "", "各家公司（統編／查詢狀態／匹配筆數／原因）",
    ]
    for tax_id, result, matches in results:
        detail = MESSAGES[result.reason] if result.reason else ""
        lines.append(f"{tax_id}\t{result.status}\t{matches}\t{result.reason or ''}\t{detail}")
    for label, predicate in (
        ("查無資料", lambda r: r.reason == "no_data"),
        ("擷取或重播失敗", lambda r: r.status == "failed"),
        ("未執行或缺少離線輸入", lambda r: r.status == "unexecuted"),
    ):
        ids = ", ".join(tax_id for tax_id, result, _ in results if predicate(result))
        lines.append(f"{label}公司名單：{ids or '無'}")
    for heading, values in (("資料列品質代碼", flags), ("欄位空值（清洗後、去重後）", missing_fields),
                            ("查詢品質代碼", reasons)):
        lines.extend(("", heading))
        lines.extend(f"{name}：{count}" for name, count in sorted(values.items()))
        if not values:
            lines.append("無")
    lines.extend((
        "", "規則與待確認事項",
        "每筆資料可有多種異常，各代碼與欄位統計不可直接相加成待確認筆數。",
        "統編以八位 ASCII 字串精確比對；地址及日期原值保留，文字清理首尾空白。",
        "資本總額及實收資本額各以新臺幣元表達；僅接受非負整數及合法千分位，保留 0。",
        "民國日期限七位 YYYMMDD，輸出 YYYY-MM-DD；檢查曆日、擷取日及設立與異動日順序。",
        "缺值在 CSV 留空、JSON 為 null。原始筆數以每頁最終回應為準，暫時性錯誤的重試回應另存。",
        "必填、來源資訊、統編或重複衝突有誤及不完整查詢的資料送待確認；可空日期無效時加旗標。",
        "來源截至日與期別待官方明確提供；缺少離線來源網址或時間的資料待人工補證。",
        "正式 API 驗證需於已取得白名單授權的網路執行；HackMD 原文與共同主檔實際資料待核對。",
    ))
    with (batch / "quality_report.txt").open("x", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def load_project_validators() -> tuple[
    Callable[[dict[str, str]], Any] | None, Callable[[dict[str, Any]], list[str]] | None,
]:
    """位於團隊專案時直接沿用既有模型，獨立交付時使用同欄位規則。"""
    if not Path(__file__).resolve().with_name("schemas.py").is_file():
        return None, None
    from pydantic import ValidationError
    from schemas import Company, CompanyIdentity

    if set(Company.model_fields) != set(FIELDS):
        raise ValueError("專案 Company 模型的欄位已變動，請核對交換規格。")

    def validate_row(record: dict[str, Any]) -> list[str]:
        try:
            Company.model_validate(record)
        except ValidationError as exc:
            return [".".join(map(str, item["loc"])) for item in exc.errors()]
        return []

    def validate_identity(identity: dict[str, str]) -> None:
        try:
            CompanyIdentity.model_validate(identity)
        except ValidationError as exc:
            fields = ", ".join(".".join(map(str, item["loc"])) for item in exc.errors())
            raise ValueError(f"共同名單模型驗證失敗，請檢查欄位 {fields}。") from None

    return validate_identity, validate_row


def default_raw_dir(working_dir: Path, script_dir: Path) -> Path | None:
    """優先使用專案原始資料；其次重播標準輸出位置中時間最新的批次。"""
    for folder in dict.fromkeys((working_dir / "data/raw", script_dir / "data/raw")):
        if folder.is_dir():
            return folder

    archives = (working_dir / "gcis_output", script_dir / "gcis_output", script_dir.parent / "gcis_output")
    batches: list[tuple[tuple[str, ...], Path]] = []
    for archive in dict.fromkeys(archives):
        if not archive.is_dir():
            continue
        for batch in archive.iterdir():
            timestamp = BATCH_NAME.fullmatch(batch.name)
            raw = batch / "raw"
            if timestamp and raw.is_dir() and any(
                path.is_file() and RAW_PAGE_NAME.fullmatch(path.name) for path in raw.iterdir()
            ):
                batches.append((timestamp.groups(), raw))
    latest = max(batches, key=lambda entry: entry[0], default=None)
    return latest[1] if latest else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("online", "offline"), default="offline",
                        help="預設 offline，online 須明確指定才會連線")
    parser.add_argument("--tax-id", nargs="+", action="extend", metavar="統編")
    parser.add_argument("--raw-dir", type=Path, help="離線原始資料目錄，預設 data/raw 或最近的歷史批次")
    parser.add_argument("--out-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--master", type=Path, help="共同名單，預設 data/company_master.csv 或 company_master.csv")
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--interval", type=float, default=1)
    parser.add_argument("--attempts", type=int, default=3, help="總嘗試次數，範圍 1 到 6")
    args = parser.parse_args(argv)
    if args.mode == "offline":
        if args.raw_dir is None:
            try:
                args.raw_dir = default_raw_dir(Path.cwd(), Path(__file__).resolve().parent)
            except OSError as exc:
                parser.error(f"無法搜尋原始資料目錄：{exc}")
        if args.raw_dir is None or not args.raw_dir.is_dir():
            parser.error("找不到離線原始資料。請放在 data/raw，或用 --raw-dir 指定既有批次的 raw 目錄。")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout 須為正數。")
    if not math.isfinite(args.interval) or args.interval < 1 or not 1 <= args.attempts <= 6:
        parser.error("--interval 至少 1 秒，--attempts 須為 1 到 6。")
    if args.tax_id and (not all(map(valid_tax_id, args.tax_id)) or len(set(args.tax_id)) != len(args.tax_id)):
        parser.error("--tax-id 須為不重複的八位 ASCII 數字字串。")
    master_candidates = (Path("data/company_master.csv"), Path("company_master.csv"),
                         Path(__file__).resolve().parent / "data" / "company_master.csv")
    master_path = args.master or next((path for path in master_candidates if path.exists()), master_candidates[0])
    try:
        validate_identity, validate_row = load_project_validators()
    except (ImportError, ValueError) as exc:
        parser.error(f"無法載入專案交換模型：{exc}")
    try:
        master = load_company_master(master_path, allow_fallback=args.master is None,
                                     validate_identity=validate_identity)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(f"無法載入共同名單（{type(exc).__name__}）：{exc}")
    tax_ids = args.tax_id or list(master)
    if args.tax_id is None and len(tax_ids) != len(FALLBACK):
        parser.error("整批模式的共同名單須恰好包含 15 家公司。部分查詢請使用 --tax-id。")
    master_label = "命令列指定統編" if args.tax_id else (
        "共同名單 company_master.csv" if master_path.exists() else "需求提供的備用研究清單"
    )
    if args.mode == "online":
        try:
            import requests
        except ImportError:
            parser.error("online 模式需要 requests：python -m pip install requests")
    try:
        legacy_sources = load_legacy_sources(args.raw_dir) if args.mode == "offline" else {}
        args.out_dir.mkdir(parents=True, exist_ok=True)
        batch = args.out_dir / now_taipei().strftime("%Y%m%dT%H%M%S_%f%z")
        batch.mkdir()
        raw_dir = batch / "raw"
        raw_dir.mkdir()
        valid: list[dict[str, Any]] = []
        review: list[dict[str, Any]] = []
        counts: Counter = Counter()
        flags: Counter = Counter()
        missing_fields: Counter = Counter()
        results: list[tuple[str, Acquisition, int]] = []
        next_request = [0.0]
        stop = False
        for tax_id in tax_ids:
            if stop:
                result = Acquisition([], "unexecuted", "batch_stopped")
            elif args.mode == "online":
                result = collect_pages(lambda skip: fetch_company_data(
                    raw_dir, tax_id, skip, args, requests, next_request
                ))
                stop = result.reason in STOP_CODES
            else:
                result = collect_pages(lambda skip: load_raw_data(
                    args.raw_dir, raw_dir, tax_id, skip, legacy_sources
                ))
            matches = process_acquisition(tax_id, result, valid, review, counts, flags, missing_fields, validate_row)
            results.append((tax_id, result, matches))
        export_csv(batch / "companies.csv", valid)
        export_json(batch / "companies.json", valid)
        export_json(batch / "needs_review.json", review)
        generate_quality_report(batch, args.mode, master_label, validate_row is not None, results, counts, flags,
                                missing_fields, valid, review,
                                offline_source=args.raw_dir if args.mode == "offline" else None)
    except (OSError, ValueError) as exc:
        print(f"批次輸出或原始檔讀取失敗（{type(exc).__name__}）：{exc}", file=sys.stderr)
        return 1
    print(f"批次輸出：{batch.resolve()}")
    if args.mode == "offline":
        print(f"離線原始資料：{args.raw_dir.resolve()}")
    has_unresolved = any(entry["kind"] == "record" or entry["status"] != "success" for entry in review)
    return 1 if has_unresolved else 0


if __name__ == "__main__":
    raise SystemExit(main())
