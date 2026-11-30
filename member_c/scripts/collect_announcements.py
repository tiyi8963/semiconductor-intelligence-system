import argparse
import json
from urllib.parse import urlencode

from common import C, announcement_months, collect, companies, requested_months
from etl_announcements import details, parse_list, text_file
from market_history import SEGMENTS, announcement_markets, listing_dates, transitions

HISTORY = "https://mopsov.twse.com.tw/mops/web/ajax_t05st01"

SOURCES = {
    "TWSE": "https://openapi.twse.com.tw/v1/opendata/t187ap04_L",
    "TPEX": "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O",
}


def main():
    parser = argparse.ArgumentParser(description="下載官方每日重大訊息或指定月份的歷史查詢")
    announcement_months(parser)
    parser.add_argument("--details", action="store_true", help="一併下載公告本文")
    args = parser.parse_args()
    periods = requested_months(parser, args)
    return collect("announcements", lambda collector: collect_months(collector, periods, args.details))


def validate_list(meta):
    return parse_list(text_file(meta), meta)


def validate_daily(meta):
    if not isinstance(json.loads((C.parent / meta["source_file"]).read_bytes()), list):
        raise ValueError("每日公告格式異常")


def collect_months(collector, periods, with_details):
    failed = False
    master = companies() if periods else {}
    listed, emerging = (listing_dates(master), transitions()) if periods else ({}, {})
    for period in periods:
        year, month = map(int, period.split("-"))
        routes = [(code, market) for code in master
                  for market in announcement_markets(code, period, master, listed, emerging)]
        for code, market in routes:
            params = dict(encodeURIComponent=1, step=1, firstin=1, TYPEK=SEGMENTS[market],
                          co_id=code, year=year - 1911, month=month)
            meta = collector.get(f"{period}_{code}_{market}.html", HISTORY + "?" + urlencode(params), validate_list,
                                 market=market, period=period, stock_code=code, source_name="MOPS_ANNOUNCEMENT")
            failed |= "error" in meta
            if "error" in meta or not with_details:
                continue
            for row in validate_list(meta):
                key = row["source_record_id"]
                filename = key.replace(":", "_") + ".html"
                detail = collector.get(filename, row["announcement_url"], lambda item: details(text_file(item), row),
                                       market=market, period=period, record_id=key, source_name="MOPS_ANNOUNCEMENT")
                failed |= "error" in detail
    if not periods:
        for market, url in SOURCES.items():
            meta = collector.get(f"{market}.json", url, validate_daily, reuse=False, market=market,
                                 source_name=f"{market}_ANNOUNCEMENT")
            failed |= "error" in meta
    return failed


if __name__ == "__main__":
    raise SystemExit(main())
