import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

C = Path(__file__).resolve().parents[1]
TAIPEI = timezone(timedelta(hours=8))
TRACE = "source_name source_url source_file source_record_id source_as_of source_period retrieved_at quality_flags".split()
MARKETS = {"TWSE": "sii", "TPEX": "otc"}


def companies():
    with (C.parent / "data/company_master.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    master = {row["stock_code"]: row for row in rows}
    ids = {row["company_tax_id"] for row in rows}
    if (len(rows) != 15 or len(master) != 15 or len(ids) != 15
            or any(len(key) != 8 or not key.isascii() or not key.isdecimal() for key in ids)
            or any(len(code) != 4 or not code.isascii() or not code.isdecimal() for code in master)
            or {row["market"] for row in rows} != MARKETS.keys()):
        raise ValueError("共同名單的家數、識別碼或市場不符合規格")
    return master


def month_range(start, end):
    for value in (start, end):
        if len(value) != 7 or datetime.strptime(value, "%Y-%m").strftime("%Y-%m") != value:
            raise ValueError("請使用 YYYY-MM")
    if start > end:
        raise ValueError("起月不可晚於迄月")
    year, month = map(int, start.split("-"))
    while (period := f"{year:04d}-{month:02d}") <= end:
        yield period
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


def announcement_months(parser):
    parser.add_argument("--month", action="append", default=[], help="月份 YYYY-MM，可重複指定")
    parser.add_argument("--start", help="起月 YYYY-MM，須搭配 --end")
    parser.add_argument("--end", help="迄月 YYYY-MM，須搭配 --start")


def requested_months(parser, args):
    try:
        if bool(args.start) != bool(args.end):
            raise ValueError("--start 與 --end 必須成對指定")
        periods = {period for month in args.month for period in month_range(month, month)}
        if args.start:
            periods.update(month_range(args.start, args.end))
        return sorted(periods)
    except ValueError as exc:
        parser.error(str(exc))


def batch(kind):
    folder = C / "raw" / kind / datetime.now(TAIPEI).strftime("%Y%m%dT%H%M%S%f%z")
    folder.mkdir(parents=True)
    return folder


class SourcePaused(Exception):
    pass


def download(folder, filename, url, **query):
    meta = dict(query, source_url=url, retrieved_at=datetime.now(TAIPEI).isoformat(timespec="seconds"))
    try:
        with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=25) as response:
            payload = response.read()
        path = folder / filename
        path.write_bytes(payload)
        meta["source_file"] = path.relative_to(C.parent).as_posix()
    except HTTPError as exc:
        meta["http_status"] = exc.code
        meta["error"] = str(exc)
        if exc.headers and exc.headers.get("Retry-After"):
            meta["retry_after"] = exc.headers["Retry-After"]
    except OSError as exc:
        meta["error"] = str(exc)
    write_json(folder / f"{filename}.json.meta", meta)
    print(json.dumps(meta, ensure_ascii=False), flush=True)
    return meta


def write_json(path, value):
    with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
    Path(handle.name).replace(path)


def request_key(url):
    parts = urlsplit(url)
    return urlunsplit(parts._replace(query=urlencode(sorted(parse_qsl(parts.query, keep_blank_values=True)))))


class Collector:
    def __init__(self, kind, downloader=download):
        self.folder = batch(kind)
        self.downloader = downloader
        self.cached = {}
        for meta in snapshots(kind):
            if "source_file" in meta and "error" not in meta:
                self.cached.setdefault(request_key(meta["source_url"]), []).append(meta)
        self.last_started = None
        self.consecutive_failures = 0
        self.stats = {"reused": 0, "requests": 0, "retries": 0}

    def get(self, filename, url, validate, *, reuse=True, retry=True, **query):
        key = request_key(url)
        for meta in reversed(self.cached.get(key, []) if reuse else []):
            try:
                validate(meta)
            except (OSError, ValueError, KeyError, TypeError, IndexError):
                continue
            self.stats["reused"] += 1
            return meta
        for attempt in range(1, 3 if retry else 2):
            if attempt == 2:
                sleep(4)
            elif self.last_started is not None:
                delay = 2 - (monotonic() - self.last_started)
                if delay > 0:
                    sleep(delay)
            self.last_started = monotonic()
            self.stats["requests"] += 1
            self.stats["retries"] += attempt == 2
            stem, suffix = filename.rsplit(".", 1)
            name = filename if attempt == 1 else f"{stem}_retry.{suffix}"
            meta = self.downloader(self.folder, name, url, **query)
            status = meta.get("http_status")
            if status in (401, 403, 429) or "retry_after" in meta:
                raise SourcePaused(f"官方來源回應 HTTP {status}，停止本次擷取")
            if "error" in meta:
                if status is None or status in (408, 500, 502, 503, 504):
                    continue
                break
            try:
                path = C.parent / meta["source_file"]
                with path.open("rb") as handle:
                    sample = handle.read(16384).decode("utf-8", errors="ignore")
                if any(message in sample.lower() for message in (
                    "request rejected", "access denied", "too many requests", "captcha",
                    "存取遭拒", "存取頻率", "查詢過於頻繁", "請勿頻繁", "驗證您是人類",
                )):
                    raise SourcePaused("官方回應含存取限制訊息，停止本次擷取")
                validate(meta)
            except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
                print(f"驗證失敗 {url} {exc}", flush=True)
                meta = dict(meta, error=f"驗證失敗 {exc}")
                break
            self.consecutive_failures = 0
            self.cached.setdefault(key, []).append(meta)
            return meta
        self.consecutive_failures += 1
        if self.consecutive_failures >= 3:
            raise SourcePaused("連續三項官方查詢下載或驗證失敗，停止本次擷取")
        return meta


def collect(kind, run):
    collector = Collector(kind)
    result = 0
    status = "完成"
    try:
        result = int(bool(run(collector)))
        if result:
            status = "部分失敗"
    except SourcePaused as exc:
        status = str(exc)
        result = 2
    summary = dict(collector.stats, status=status, finished_at=datetime.now(TAIPEI).isoformat(timespec="seconds"))
    write_json(collector.folder / "run.json", summary)
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return result


def snapshots(kind):
    for path in sorted((C / "raw" / kind).glob("*/*.json.meta")):
        yield json.loads(path.read_text(encoding="utf-8"))


def collection_log(kind):
    lines = []
    for path in sorted((C / "raw" / kind).glob("*/run.json")):
        item = json.loads(path.read_text(encoding="utf-8"))
        lines.append(f"  {item['finished_at']} {item['status']}｜重用 {item['reused']}｜"
                     f"請求 {item['requests']}｜重試 {item['retries']}｜{path.relative_to(C.parent).as_posix()}")
    return lines


def trace(meta, record_id="", period=""):
    return {"source_name": meta["source_name"], "source_url": meta["source_url"],
            "source_file": meta["source_file"], "source_record_id": record_id,
            "source_as_of": "", "source_period": period, "retrieved_at": meta["retrieved_at"],
            "quality_flags": ""}


def write_csv(filename, fields, rows):
    dest = C / "processed" / filename
    dest.parent.mkdir(exist_ok=True)
    with NamedTemporaryFile(dir=dest.parent, delete=False, mode="w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fields + TRACE)
        writer.writeheader()
        writer.writerows(rows)
    Path(handle.name).replace(dest)


def report(kind, lines):
    folder = C / "reports"
    folder.mkdir(exist_ok=True)
    dest = folder / "quality_report.txt"
    sections = {}
    current = None
    if dest.exists():
        for line in dest.read_text(encoding="utf-8").splitlines():
            if line in ("[announcements]", "[revenue]", "[expansion]"):
                current = line[1:-1]
                sections[current] = []
            elif current is not None:
                sections[current].append(line)
    sections[kind] = lines
    summary = "\n\n".join(
        "\n".join([f"[{key}]", *sections[key]]).rstrip() for key in sorted(sections)
    )
    with NamedTemporaryFile(dir=folder, delete=False, mode="w", encoding="utf-8") as handle:
        handle.write(summary + "\n")
    Path(handle.name).replace(dest)
