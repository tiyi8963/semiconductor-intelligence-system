import argparse
import csv
import io
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation

from common import C, MARKETS, collection_log, companies, month_range, report, snapshots, trace, write_csv
from market_history import history_lines, listing_dates, revenue_market, transitions

AMOUNTS = {
    "monthly_revenue_twd": "營業收入-當月營收",
    "previous_month_revenue_twd": "營業收入-上月營收",
    "previous_year_same_month_revenue_twd": "營業收入-去年當月營收",
    "ytd_revenue_twd": "累計營業收入-當月累計營收",
    "previous_year_ytd_revenue_twd": "累計營業收入-去年累計營收",
}
RATES = {"mom_growth_pct": "營業收入-上月比較增減(%)", "yoy_growth_pct": "營業收入-去年同月增減(%)"}
FIELDS = ["company_tax_id", "stock_code", "revenue_month", "reporting_scope",
          "monthly_revenue_raw", "source_revenue_unit", *AMOUNTS, *RATES, "revenue_note"]
HEADERS = {"資料年月", "公司代號", "公司名稱", "備註", *AMOUNTS.values(), *RATES.values()}


def source_month(value):
    match = re.fullmatch(r"(\d{3})/?(0?[1-9]|1[0-2])", value.strip())
    if not match:
        raise ValueError("無效的民國年月")
    year, month = map(int, match.groups())
    return f"{year + 1911:04d}-{month:02d}"


def read_month(meta):
    payload = (C.parent / meta["source_file"]).read_bytes()
    try:
        data = payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        data = payload.decode("cp950")
    reader = csv.DictReader(io.StringIO(data, newline=""))
    if not HEADERS <= set(reader.fieldnames or ()):
        raise ValueError("營收表欄位不符")
    rows = list(reader)
    if not rows or {source_month(row["資料年月"]) for row in rows} != {meta["period"]}:
        raise ValueError("空表或來源資料年月不符")
    return rows


def number(value, integer, flags):
    value = value.strip()
    if value in ("", "-", "--", "—", "不詳", "N/A"):
        return ""
    try:
        if integer:
            return int(value.replace(",", "")) * 1000
        decimal = Decimal(value.rstrip("%"))
        if decimal.is_finite():
            return format(decimal, "f")
    except (ValueError, InvalidOperation):
        pass
    flags.add("invalid_number")
    return ""


def clean(raw, meta, company, known_unit):
    flags = {"unknown_reporting_scope"}
    row = dict(trace(meta, period=source_month(raw["資料年月"])),
               company_tax_id=company["company_tax_id"], stock_code=raw["公司代號"],
               revenue_month=source_month(raw["資料年月"]), reporting_scope="unknown",
               monthly_revenue_raw=raw[AMOUNTS["monthly_revenue_twd"]],
               source_revenue_unit="TWD_THOUSAND" if known_unit else "UNKNOWN",
               revenue_note="" if raw["備註"].strip() in ("", "-", "--") else raw["備註"])
    if not known_unit:
        flags.add("unknown_unit")
    if raw["公司名稱"].strip() not in (company["company_short_name"], company["company_name"]):
        flags.add("source_name_difference")
    for field, header in AMOUNTS.items():
        row[field] = number(raw[header], True, flags) if known_unit else ""
    for field, header in RATES.items():
        comparison = row["previous_month_revenue_twd" if field == "mom_growth_pct"
                         else "previous_year_same_month_revenue_twd"]
        row[field] = number(raw[header], False, flags) if comparison not in ("", 0) else ""
        if row[field] == "":
            flags.add(f"missing_{field}")
    if row["monthly_revenue_twd"] == "":
        flags.add("missing_required")
    return row, flags


def scope_evidence(logs):
    sources = list(snapshots("revenue_scope"))
    tracked = {meta["source_file"]: meta for meta in sources if "source_file" in meta}
    for meta in sources:
        logs.append(f"  口徑來源 {meta['stock_code']} {meta['retrieved_at']} {meta['source_url']} "
                    f"{meta.get('source_file', meta.get('error', ''))}")
        if "original_sha256" in meta:
            logs.append(f"  提交副本遮蔽 HTML 的 CSRF 值；原檔 SHA-256 {meta['original_sha256']}")
    evidence = defaultdict(list)
    with (C / "reports/revenue_scope_evidence.csv").open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            meta = tracked.get(row["evidence_source_file"])
            if (not meta or not (C.parent / meta["source_file"]).is_file()
                    or meta["stock_code"] != row["stock_code"] or meta["source_url"] != row["evidence_source_url"]
                    or row["reporting_scope"] not in ("consolidated", "individual")):
                raise ValueError(f"口徑佐證來源紀錄不符 {row}")
            evidence[row["stock_code"], row["revenue_month"]].append(row)
    return evidence


def apply_scope(row, flags, evidence):
    matches = {item["reporting_scope"] for item in evidence
               if int(item["evidence_revenue_twd"]) == row["monthly_revenue_twd"]}
    # Only an explicit current-month statement in the source row qualifies.
    if re.match(r"^本月合併營收", row["revenue_note"]):
        matches.add("consolidated")
    if re.match(r"^本月個別營收", row["revenue_note"]):
        matches.add("individual")
    if len(matches) == 1:
        row["reporting_scope"] = next(iter(matches))
        flags.remove("unknown_reporting_scope")
    if len(matches) > 1:
        flags.add("conflicting_scope_evidence")
    if evidence and not matches and row["reporting_scope"] == "unknown" and row["monthly_revenue_twd"] != "":
        flags.add("scope_evidence_amount_mismatch")


def main():
    parser = argparse.ArgumentParser(description="清洗並驗證月營收")
    parser.add_argument("--start", default="2021-11")
    parser.add_argument("--end", default="2026-10")
    args = parser.parse_args()
    periods = list(month_range(args.start, args.end))
    master = companies()
    listed, emerging = listing_dates(master), transitions()
    routes = {(code, period): revenue_market(code, period, master, listed, emerging)
              for code in master for period in periods}
    expected_sources = {(period, market) for period in periods for market in MARKETS}
    expected_sources.update((period, market) for (_, period), market in routes.items() if market)
    batches = list(snapshots("revenue"))
    logs = []
    evidence = scope_evidence(logs)
    unit_markets = set()
    sources = {}
    revisions = set()
    for meta in batches:
        logs.append(f"{meta['retrieved_at']} {meta['market']} {meta.get('period', '')} {meta['source_url']} "
                    f"{meta.get('source_file', meta.get('error', ''))}")
        if "error" in meta:
            continue
        try:
            if meta["kind"] == "unit":
                html = (C.parent / meta["source_file"]).read_bytes().decode("cp950", errors="replace")
                if "單位：千元" in html and "營業收入統計表" in html:
                    unit_markets.add(meta["market"])
            if meta["kind"] == "monthly" and (meta["period"], meta["market"]) in expected_sources:
                key = (meta["period"], meta["market"])
                rows = read_month(meta)
                if key in sources:
                    columns = ("公司代號", *AMOUNTS.values(), *RATES.values(), "備註")
                    def target_values(records):
                        return {tuple(row[field] for field in columns) for row in records
                                if row["公司代號"] in master}
                    for change in target_values(rows) ^ target_values(sources[key][1]):
                        revisions.add((key[0], change[0]))
                sources[key] = (meta, rows)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            logs.append(f"  解析失敗 {exc}")
    candidates = defaultdict(dict)
    counts = Counter()
    for (period, market), (meta, rows) in sorted(sources.items()):
        counts["raw"] += len(rows)
        for raw in rows:
            code = raw["公司代號"]
            if code not in master:
                continue
            market_differs = routes[code, period] != market
            verified_transition = (code in emerging and market == master[code]["market"]
                                   and routes[code, period] in ("EMERGING", None)
                                   and raw["公司名稱"].strip() in
                                   (master[code]["company_short_name"], master[code]["company_name"]))
            if market_differs and not verified_transition:
                logs.append(f"  市場不符 {period} {market} {code}")
                counts["market_mismatch"] += 1
                continue
            counts["filtered"] += 1
            row, flags = clean(raw, meta, master[code], market in unit_markets)
            apply_scope(row, flags, evidence[code, period])
            if market_differs:
                if routes[code, period] is None:
                    flags.add("source_before_verified_listing")
                    logs.append(f"  掛牌前官方月報資料 {code} {period}；來源 {market}")
                else:
                    flags.add("source_market_differs_from_historical")
                    logs.append(f"  已確認轉板 {code} {period} 歷史市場 {routes[code, period]}；官方月報 {market}")
            payload = tuple(row[field] for field in FIELDS)
            values = candidates[(code, period)]
            counts["duplicates"] += payload in values
            if payload not in values or not market_differs:
                values[payload] = (row, flags)
    output = []
    issues = Counter()
    conflicts = []
    invalid = []
    for key, values in sorted(candidates.items()):
        if len(values) > 1:
            conflicts.append(" ".join(key))
            counts["conflict_rows"] += len(values)
            continue
        row, flags = next(iter(values.values()))
        issues.update(flags)
        if "missing_required" in flags:
            invalid.append(" ".join(key))
            continue
        row["quality_flags"] = ";".join(sorted(flags))
        output.append(row)
    write_csv("monthly_revenue.csv", FIELDS, output)
    coverage = {(row["stock_code"], row["revenue_month"]) for row in output}
    in_market = {key for key, market in routes.items() if market}
    before_listing_with_data = coverage - in_market
    outside = sorted(routes.keys() - in_market - coverage)
    missing = sorted(in_market - coverage)
    october = {row["stock_code"]: row for row in output if row["revenue_month"] == "2026-10"}
    checks = {}
    for meta in batches:
        if meta["kind"] != "openapi" or "error" in meta:
            continue
        try:
            for raw in json.loads((C.parent / meta["source_file"]).read_bytes()):
                code = raw.get("公司代號")
                if code in october and master[code]["market"] == meta["market"] and source_month(raw["資料年月"]) == "2026-10":
                    checks[code] = int(raw[AMOUNTS["monthly_revenue_twd"]]) * 1000 == october[code]["monthly_revenue_twd"]
        except (OSError, ValueError, TypeError, KeyError) as exc:
            logs.append(f"  OpenAPI 解析失敗 {meta['source_url']} {exc}")
    report("revenue", [
        f"月營收｜交換規格 v0.1｜{args.start} 至 {args.end}",
        f"可解析月報 {len(sources)}/{len(expected_sources)}；原始列 {counts['raw']}；"
        f"市場與公司篩選後 {counts['filtered']}；移除相同營收內容 {counts['duplicates']}；"
        f"衝突待確認候選列 {counts['conflict_rows']}；必要欄位待確認列 {len(invalid)}；輸出 {len(output)}。",
        f"已確認市場期間覆蓋 {len(coverage & in_market)}/{len(in_market)}；"
        f"另有掛牌前官方資料 {len(before_listing_with_data)} 筆；總覆蓋 {len(coverage)}/{len(routes)}；2026-10 {len(october)}/15；"
        f"OpenAPI 當月金額相符 {sum(checks.values())}/{len(checks)}；差異 {', '.join(k for k, v in checks.items() if not v) or '無'}。",
        "公司筆數 " + "、".join(f"{code} {sum(key[0] == code for key in coverage)}" for code in master),
        "缺公司月份 " + (", ".join(" ".join(key) for key in missing) or "無"),
        "早於目前可確認掛牌或興櫃且查無官方月報列的月份 " + (", ".join(" ".join(key) for key in outside) or "無"),
        "衝突鍵 " + (", ".join(conflicts) or "無") + "；缺必要值 " + (", ".join(invalid) or "無"),
        "同月份原始快照間營收內容有變動 " +
        (", ".join(" ".join(key) for key in sorted(revisions)) or "無"),
        f"不符歷史市場路徑的來源列 {counts['market_mismatch']}；日期異常整份來源見下方；品質旗標可重疊 {dict(sorted(issues.items()))}",
        "依股票代號與營收月份月底所屬市場匹配；統編保留原字串；各市場千元依官方 HTML 表頭核對後乘 1000。",
        "有官方轉板紀錄的興櫃月份，同時核對興櫃與現行市場月報。只在現行市場月報找到同公司同月時保留並標記；兩份內容衝突列待確認。",
        "早於已確認掛牌的月份，只有代號、公司名稱和期別均與官方現行市場歷史月報相符時才保留，並標記 source_before_verified_listing。",
        "口徑只採官方原始列的當月明示文字，或同公司、同月份且金額相符的公司官網表。",
        "逐月官網與更正公告佐證見 reports/revenue_scope_evidence.csv；華景電 2026-07 的口徑見該筆原始備註。",
        "季報、通用申報說明、缺少當月口徑標籤或無法讀取的頁面均不足以確認單月口徑。",
        "口徑筆數 " + str(dict(sorted(Counter(row["reporting_scope"] for row in output).items()))),
        *(f"口徑 {code}｜已確認 {sum(row['stock_code'] == code and row['reporting_scope'] != 'unknown' for row in output)}"
          f"｜unknown 月份 {', '.join(row['revenue_month'] for row in output if row['stock_code'] == code and row['reporting_scope'] == 'unknown') or '無'}"
          for code in master),
        "出表日為報表產出日期，source_as_of 留空；source_period 取原表資料年月。保留所有原始快照；每期選最新可解析快照。",
        "百分比保留官方百分點數值；比較值缺漏或為零則留空。",
        "掛牌日期來源", *history_lines(listed, emerging), "擷取批次", *collection_log("revenue"), *logs,
    ])
    return bool(missing or conflicts or set(sources) != expected_sources or any(not v for v in checks.values()))


if __name__ == "__main__":
    raise SystemExit(main())
