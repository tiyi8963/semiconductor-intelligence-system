import argparse
import json
import re
from collections import Counter
from datetime import date, time
from html import unescape
from urllib.parse import urlencode

from common import C, announcement_months, collection_log, companies, report, requested_months, snapshots, trace, write_csv
from market_history import SEGMENTS, announcement_markets, history_lines, listing_dates, transitions

FIELDS = ("company_tax_id stock_code announcement_id announcement_date announcement_time "
          "announcement_title announcement_url announcement_content event_date announcement_category").split()
CELLS = re.compile(r"<td\b[^>]*>(.*?)</td>", re.I | re.S)


def plain(html):
    return unescape(re.sub(r"<[^>]*>", "", html)).strip()


def roc_date(value):
    match = re.fullmatch(r"(\d{3})/?(\d{2})/?(\d{2})", value.strip())
    if not match:
        raise ValueError(f"日期格式異常 {value!r}")
    year, month, day = map(int, match.groups())
    return date(year + 1911, month, day).isoformat()


def parse_list(html, meta):
    if "資料庫中查無需求資料" in html and "seq_no.value" not in html:
        return []
    rows = []
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.I | re.S):
        if "seq_no.value" not in tr:
            continue
        code, _, day, clock, title, *_ = (plain(cell) for cell in CELLS.findall(tr))
        native = dict(re.findall(r"\.([\w]+)\.value='([^']*)'", tr))
        day = roc_date(day)
        clock = time.fromisoformat(clock).isoformat()
        if (code != meta["stock_code"] or day[:7] != meta["period"] or not title
                or native["co_id"] != code or native["spoke_date"] != day.replace("-", "")
                or native["spoke_time"].zfill(6) != clock.replace(":", "")
                or native["TYPEK"] != SEGMENTS[meta["market"]] or not native["seq_no"].isdecimal()):
            raise ValueError("列表與詳細識別欄位不一致")
        row_id = ":".join(native[key] for key in ("TYPEK", "co_id", "spoke_date", "spoke_time", "seq_no"))
        year, month = map(int, meta["period"].split("-"))
        url = meta["source_url"].split("?")[0] + "?" + urlencode(
            dict(step=2, firstin="true", year=year - 1911, month=month, **native))
        rows.append(dict(trace(meta, record_id=row_id), stock_code=code, announcement_id=native["seq_no"],
                         announcement_date=day, announcement_time=clock, announcement_title=title,
                         announcement_url=url, announcement_content="", event_date="", announcement_category=""))
    if not rows or len(rows) != html.count("seq_no.value"):
        raise ValueError("查詢回應缺少完整的公告列表")
    return rows


def text_file(meta):
    # Legacy MOPS sometimes places non-UTF8 bytes in inline font attributes.
    raw = (C.parent / meta["source_file"]).read_bytes()
    encoding = "cp950" if re.search(rb"charset\s*=\s*[\x22\x27]?big5\b", raw[:4096], re.I) else "utf-8-sig"
    return raw.decode(encoding, errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def details(html, row):
    cells = [plain(cell) for cell in CELLS.findall(html[html.upper().find("<TABLE CLASS='HASBORDER'>"):])]
    data = {key: cells[cells.index(key) + 1] for key in
            ("序號", "發言日期", "發言時間", "主旨", "符合條款", "事實發生日", "說明")}
    if (data["序號"] != row["announcement_id"] or roc_date(data["發言日期"]) != row["announcement_date"]
            or data["發言時間"] != row["announcement_time"]
            or data["主旨"].split() != row["announcement_title"].split() or not data["說明"]):
        raise ValueError("明細識別欄位不符或本文為空")
    result = {"announcement_content": data["說明"], "announcement_category": "".join(data["符合條款"].split()),
              "event_date": "", "quality_flags": ""}
    if data["事實發生日"]:
        try:
            result["event_date"] = roc_date(data["事實發生日"])
        except ValueError:
            result["quality_flags"] = "invalid_event_date"
    return result


def main():
    parser = argparse.ArgumentParser(description="整合所有已保存月份的 MOPS 歷史重大訊息")
    announcement_months(parser)
    args = parser.parse_args()
    expected = set(requested_months(parser, args))
    master = companies()
    listed, emerging = listing_dates(master), transitions()
    queries = {}
    detail_sources = {}
    logs = []
    for meta in snapshots("announcements"):
        logs.append(f"{meta['retrieved_at']} {meta['source_url']} {meta.get('source_file', meta.get('error', ''))}")
        if "period" not in meta and "error" not in meta:
            try:
                daily = json.loads((C.parent / meta["source_file"]).read_bytes())
                if not isinstance(daily, list):
                    raise ValueError("每日快照格式異常")
                matching = sum(row.get("公司代號", row.get("SecuritiesCompanyCode")) in master for row in daily)
                logs.append(f"  每日快照成功，{len(daily)} 筆，研究公司 {matching} 筆")
            except (OSError, ValueError, AttributeError) as exc:
                logs.append(f"  每日快照解析失敗 {exc}")
        period = meta.get("period")
        if not period:
            continue
        expected.add(period)
        if "record_id" in meta:
            if "error" not in meta:
                detail_sources.setdefault((period, meta["record_id"]), []).append(meta)
        elif meta.get("stock_code") in master:
            queries.setdefault((period, meta["stock_code"], meta["market"]), []).append(meta)
    rows = {}
    conflicts = set()
    counts = Counter()
    statuses = {}
    outside_market = []
    routes = []
    for period in sorted(expected):
        for code in master:
            markets = announcement_markets(code, period, master, listed, emerging)
            if not markets:
                outside_market.append(f"{period} {code}")
            routes.extend((period, code, market) for market in markets)
    for key in routes:
        period, code, market = key
        statuses[key] = "擷取失敗或未查詢"
        for meta in reversed(queries.get(key, [])):
            if "error" in meta:
                continue
            try:
                records = parse_list(text_file(meta), meta)
            except (OSError, ValueError, KeyError) as exc:
                statuses[key] = f"解析失敗 {exc}"
                logs.append(f"  {period} {code} {statuses[key]} {meta['source_file']}")
                continue
            break
        else:
            continue
        statuses[key] = f"查詢成功 {len(records)} 筆" if records else "查詢成功，來源明示無公告"
        counts["raw"] += len(records)
        for row in records:
            record_id = row["source_record_id"]
            row["company_tax_id"] = master[code]["company_tax_id"]
            if record_id in rows:
                if any(row[field] != rows[record_id][field] for field in FIELDS):
                    conflicts.add(record_id)
                else:
                    counts["duplicate"] += 1
                continue
            rows[record_id] = row
    output = []
    missing_details = []
    for record_id, row in sorted(rows.items(), key=lambda item: (item[1]["announcement_date"], item[0])):
        if record_id in conflicts:
            continue
        key = (row["announcement_date"][:7], record_id)
        for meta in reversed(detail_sources.get(key, [])):
            try:
                parsed = details(text_file(meta), row)
                row.update(trace(meta, record_id=record_id))
                row.update(parsed)
                break
            except (OSError, ValueError, IndexError) as exc:
                logs.append(f"  明細解析失敗 {record_id} {exc}")
        flags = row["quality_flags"].split(";") if row["quality_flags"] else []
        if "invalid_event_date" in flags:
            counts["invalid_event_date"] += 1
            logs.append(f"  事實發生日格式無法確認 {record_id}；保留本文及官方原檔")
        code = row["stock_code"]
        day = row["announcement_date"]
        if code in emerging and emerging[code]["effective_date"] <= day < listed[code][0]:
            if record_id.split(":")[0] != SEGMENTS["EMERGING"]:
                flags.append("source_market_differs_from_historical")
                counts["market_differs"] += 1
        if not row["announcement_content"]:
            flags.append("detail_unavailable")
            missing_details.append(record_id)
        row["quality_flags"] = ";".join(flags)
        output.append(row)
    successful = sum(status.startswith("查詢成功") for status in statuses.values())
    if successful:
        write_csv("announcements.csv", FIELDS, output)
    by_company = Counter((row["announcement_date"][:7], row["stock_code"], row["source_record_id"].split(":")[0])
                         for row in output)
    failed = len(statuses) - successful
    report("announcements", [
        "歷史重大訊息｜交換規格 v0.1",
        "檢查月份 " + ("、".join(sorted(expected)) or "無"),
        f"公司月份市場查詢成功 {successful}/{len(statuses)}；失敗或未查詢 {failed}。",
        "早於目前可確認掛牌或興櫃日的公司月份 " + (", ".join(outside_market) or "無"),
        "依原始歷史快照整合所有保留月份，指定月份只加到覆蓋檢查。",
        f"有官方轉板紀錄時並查興櫃與現行市場。{counts['market_differs']} 筆公告來源市場與發言日所屬市場不同，保留原生識別碼並標記。",
        f"有效來源列表原始及篩選後筆數 {counts['raw']}；完全重複移除 {counts['duplicate']}；"
        f"衝突鍵 {len(conflicts)}；輸出 {len(output)}；明細待確認 {len(missing_details)}。",
        "輸出必要欄位缺值 0；無法確認日期、識別碼、公司及期別的列表列入解析失敗。",
        "公告序號搭配市場、股票代號、發言日期與時間定位；來源期別與截止日留空，查詢月份記在查詢參數。",
        "明細提供的事實發生日才填 event_date；每日 OpenAPI 快照用於查核可取得性。",
        f"無法確認事實發生日格式 {counts['invalid_event_date']} 筆；保留本文與來源，日期留空。",
        *(f"{period} {code} {status}；{market} 輸出 {by_company[period, code, SEGMENTS[market]]} 筆"
          for (period, code, market), status in statuses.items()),
        *("衝突 " + key for key in sorted(conflicts)),
        *("尚缺本文 " + key for key in missing_details),
        "掛牌日期來源", *history_lines(listed, emerging), "擷取批次", *collection_log("announcements"), *logs,
    ])
    return bool(not successful or failed or conflicts or missing_details)


if __name__ == "__main__":
    raise SystemExit(main())
