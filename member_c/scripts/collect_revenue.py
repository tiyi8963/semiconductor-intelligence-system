import argparse
import json

from common import C, MARKETS, collect, companies, month_range
from etl_revenue import read_month
from market_history import SEGMENTS, listing_dates, revenue_market, transitions

OPEN_API = {
    "TWSE": "https://openapi.twse.com.tw/v1/opendata/t187ap05_L",
    "TPEX": "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O",
}


def validate_unit(meta):
    html = (C.parent / meta["source_file"]).read_bytes().decode("cp950", errors="replace")
    if "單位：千元" not in html or "營業收入統計表" not in html:
        raise ValueError("未找到官方單位標示")


def validate_openapi(meta):
    rows = json.loads((C.parent / meta["source_file"]).read_bytes())
    if not isinstance(rows, list) or not rows or "資料年月" not in rows[0]:
        raise ValueError("OpenAPI 月營收格式異常")


def main():
    parser = argparse.ArgumentParser(description="下載公開資訊觀測站月營收彙總表")
    parser.add_argument("--start", default="2026-10")
    parser.add_argument("--end", default="2026-10")
    parser.add_argument("--cross-check", action="store_true")
    args = parser.parse_args()
    periods = list(month_range(args.start, args.end))
    return collect("revenue", lambda collector: collect_months(collector, periods, args.cross_check))


def collect_months(collector, periods, cross_check):
    failures = 0
    master = companies()
    listed, emerging = listing_dates(master), transitions()
    emerging_periods = []
    for period in periods:
        year, month = map(int, period.split("-"))
        for market, segment in MARKETS.items():
            url = f"https://mopsov.twse.com.tw/nas/t21/{segment}/t21sc03_{year - 1911}_{month}.csv"
            meta = collector.get(f"{period}_{market}.csv", url, read_month, period=period, market=market,
                                 source_name="MOPS_REVENUE", kind="monthly")
            failures += "error" in meta
        if any(revenue_market(code, period, master, listed, emerging) == "EMERGING" for code in master):
            emerging_periods.append(period)
            segment = SEGMENTS["EMERGING"]
            url = f"https://mopsov.twse.com.tw/nas/t21/{segment}/t21sc03_{year - 1911}_{month}.csv"
            meta = collector.get(f"{period}_EMERGING.csv", url, read_month, period=period, market="EMERGING",
                                 source_name="MOPS_REVENUE", kind="monthly")
            failures += "error" in meta
    end = periods[-1]
    year, month = map(int, end.split("-"))
    for market, segment in MARKETS.items():
        url = f"https://mopsov.twse.com.tw/nas/t21/{segment}/t21sc03_{year - 1911}_{month}_0.html"
        meta = collector.get(f"{end}_{market}.html", url, validate_unit, period=end, market=market,
                             source_name="MOPS_REVENUE", kind="unit")
        failures += "error" in meta
    if emerging_periods:
        period = emerging_periods[-1]
        year, month = map(int, period.split("-"))
        url = f"https://mopsov.twse.com.tw/nas/t21/rotc/t21sc03_{year - 1911}_{month}_0.html"
        meta = collector.get(f"{period}_EMERGING.html", url, validate_unit, period=period, market="EMERGING",
                             source_name="MOPS_REVENUE", kind="unit")
        failures += "error" in meta
    if cross_check:
        for market, url in OPEN_API.items():
            meta = collector.get(f"{market}_openapi.json", url, validate_openapi, market=market,
                                 source_name=f"{market}_REVENUE", kind="openapi")
            failures += "error" in meta
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
