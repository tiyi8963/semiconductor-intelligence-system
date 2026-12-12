import json
import re
from datetime import date, datetime

from common import C, MARKETS, snapshots

SEGMENTS = {**MARKETS, "EMERGING": "rotc"}


def listing_dates(master):
    result = {}
    for meta in snapshots("market_history"):
        market = meta.get("market")
        if market not in MARKETS or "source_file" not in meta:
            continue
        fields = (("公司代號", "營利事業統一編號", "上市日期") if market == "TWSE" else
                  ("SecuritiesCompanyCode", "UnifiedBusinessNo.", "DateOfListing"))
        rows = json.loads((C.parent / meta["source_file"]).read_bytes())
        for row in rows:
            code = str(row[fields[0]]).strip()
            if code not in master:
                continue
            if (master[code]["market"] != market
                    or str(row[fields[1]]).strip().zfill(8) != master[code]["company_tax_id"]):
                raise ValueError(f"{code} 官方公司基本資料與共同名單不符")
            result[code] = (datetime.strptime(str(row[fields[2]]).strip(), "%Y%m%d").date().isoformat(), meta)
    if set(master) != result.keys():
        raise ValueError("缺少研究公司官方上市櫃日期")
    return result


def transitions():
    result = {}
    for meta in snapshots("market_history"):
        if not meta.get("source_file", "").endswith("_emerging.html"):
            continue
        raw = (C.parent / meta["source_file"]).read_bytes()
        try:
            html = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            html = raw.decode("cp950")
        plain = re.sub(r"<[^>]*>", "", html)
        match = re.search(r"開始買賣日期[：:]\s*(\d+)年(\d+)月(\d+)日", plain)
        code = meta["stock_code"]
        if not match or not re.search(rf"代號[：:]\s*{code}\b", plain):
            raise ValueError(f"{code} 興櫃公告日期或代號未確認")
        year, month, day = map(int, match.groups())
        result[code] = dict(meta, effective_date=date(year + 1911, month, day).isoformat())
    return result


def revenue_market(code, period, master, listed, emerging):
    if period >= listed[code][0][:7]:
        return master[code]["market"]
    if code in emerging and period >= emerging[code]["effective_date"][:7]:
        return "EMERGING"
    return None


def announcement_markets(code, period, master, listed, emerging):
    market = revenue_market(code, period, master, listed, emerging)
    if code in emerging and (market == "EMERGING" or period == listed[code][0][:7]):
        return ("EMERGING", master[code]["market"])
    return (market,) if market else ()


def history_lines(listed, emerging):
    lines = [f"  {code} 上市櫃日 {day} {meta['source_url']} {meta['source_file']}"
             for code, (day, meta) in sorted(listed.items())]
    for code, meta in sorted(emerging.items()):
        lines.append(f"  {code} 興櫃日起 {meta['effective_date']} {meta['source_url']} {meta['source_file']}")
    return lines
