import csv
import json
import os
from collections import deque
from math import ceil
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi import Path as ApiPath
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import TypeAdapter

from schemas import Company, Factory, MonthlyRevenue, Announcement, CompanyMasterResponse, TaxId

from database import DatabaseError, fetch_all

app = FastAPI(title="半導體設備公司查詢 API")


class SlidingWindowRateLimiter:
    """每個 Python 程序共用的滑動時間視窗限流器。"""

    def __init__(self, limit, window_seconds, clock=monotonic):
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("API 限流次數與統計秒數必須大於 0")

        self.limit = limit
        self.window_seconds = window_seconds
        self.clock = clock
        self.timestamps = deque()
        self.lock = Lock()

    def acquire(self):
        """允許請求時回傳 None，否則回傳建議等待秒數。"""
        with self.lock:
            now = self.clock()
            cutoff = now - self.window_seconds

            while self.timestamps and self.timestamps[0] <= cutoff:
                self.timestamps.popleft()

            if len(self.timestamps) >= self.limit:
                remaining = self.timestamps[0] + self.window_seconds - now
                return max(1, ceil(remaining))

            self.timestamps.append(now)
            return None


class RateLimitMiddleware:
    """在 GET 路由執行前限流，不消耗資料庫連線。"""

    def __init__(self, app, limiter):
        self.app = app
        self.limiter = limiter

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "GET":
            retry_after = self.limiter.acquire()

            if retry_after is not None:
                response = JSONResponse(
                    status_code=429,
                    content={"detail": "請求過於頻繁，請稍後再試"},
                    headers={
                        "Retry-After": str(retry_after),
                        "Cache-Control": "no-store",
                    },
                )
                await response(scope, receive, send)
                return

        # OPTIONS 預檢和非 GET 請求保留原本處理方式。
        await self.app(scope, receive, send)


# 所有 GET 請求共享同一個程序的額度（不是每個 IP 的額度）。
# 設定錯誤時會在啟動時報錯，避免悄悄取消限流。
rate_limiter = SlidingWindowRateLimiter(
    limit=int(os.getenv("API_RATE_LIMIT_REQUESTS", "300")),
    window_seconds=int(os.getenv("API_RATE_LIMIT_WINDOW_SECONDS", "60")),
)
app.add_middleware(RateLimitMiddleware, limiter=rate_limiter)

# CORS 必須在限流之後加入，才能包住限流回應，
# 讓允許來源的 Dashboard 也能讀取 HTTP 429 狀態。

# 允許成員 C 的本機 Dashboard 呼叫後端 API。
# 正式前端網址確認後，再加入允許的來源。
CORS_ALLOWED_ORIGINS = os.getenv(
    "CORS_ALLOWED_ORIGINS",
    "http://127.0.0.1:8766"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in CORS_ALLOWED_ORIGINS.split(",")
        if origin.strip()
    ],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)

DATA_SOURCE = os.getenv("COMPANY_DATA_SOURCE", "files")
DATA_DIR = Path(os.environ.get("COMPANY_DATA_DIR", Path(__file__).resolve().parent / "data" / "processed"))
COMPANIES_FILE = Path(os.environ.get("COMPANIES_FILE", DATA_DIR / "companies.json"))
COMPANY_MASTER_FILE = Path(
    os.environ.get("COMPANY_MASTER_FILE", DATA_DIR.parent / "company_master.csv")
)
CompanyPath = Annotated[TaxId, ApiPath(description="8 位公司統編，保留前導零")]
TAX_ID = TypeAdapter(TaxId)
COMPANIES = TypeAdapter(list[Company])


COMMON_API_ERRORS = {
    429: {
        "description": "請求過於頻繁，請依 Retry-After 標頭稍後重試",
        "headers": {
            "Retry-After": {
                "description": "建議等待秒數",
                "schema": {"type": "integer"},
            }
        },
    },
    503: {"description": "資料檔尚未就緒或無法讀取"},
}
COMPANY_LOOKUP_ERRORS = {
    404: {"description": "查無此統編的公司"},
    **COMMON_API_ERRORS,
}


def load_companies():
    if DATA_SOURCE == "postgres":
        try:
            records = fetch_all(
                """
                SELECT *
                FROM public.companies
                ORDER BY company_tax_id
                """
            )
            return COMPANIES.validate_python(records)

        except (DatabaseError, ValueError, KeyError) as error:
            raise HTTPException(
                status_code=503,
                detail="無法讀取 PostgreSQL 公司資料"
            ) from error

    try:
        with COMPANIES_FILE.open(encoding="utf-8-sig") as file:
            return COMPANIES.validate_python(json.load(file))

    except (OSError, ValueError, RecursionError) as error:
        raise HTTPException(
            503, "無法讀取 companies.json"
        ) from error


def company_rows(tax_id: str, filename: str, model):
    # 先確認公司統編存在
    get_company(tax_id)

    # PostgreSQL 模式
    if DATA_SOURCE == "postgres":
        queries = {
            "factories.csv": """
                SELECT * FROM public.factories
                WHERE company_tax_id = %s
                ORDER BY factory_registration_id
            """,
            "monthly_revenue.csv": """
                SELECT * FROM public.monthly_revenue
                WHERE company_tax_id = %s
                ORDER BY revenue_month, reporting_scope
            """,
            "announcements.csv": """
                SELECT * FROM public.announcements
                WHERE company_tax_id = %s
                ORDER BY announcement_date DESC, source_record_id
            """
        }

        try:
            records = fetch_all(queries[filename], (tax_id,))

            for record in records:
                # 公告時間轉為字串
                if filename == "announcements.csv":
                    value = record["announcement_time"]

                    if value is not None:
                        record["announcement_time"] = value.isoformat()

                # 保留原本營收 API 的字串格式
                if filename == "monthly_revenue.csv":
                    fields = [
                        "monthly_revenue_twd",
                        "previous_month_revenue_twd",
                        "previous_year_same_month_revenue_twd",
                        "ytd_revenue_twd",
                        "previous_year_ytd_revenue_twd",
                        "mom_growth_pct",
                        "yoy_growth_pct"
                    ]

                    for field in fields:
                        if record[field] is not None:
                            record[field] = str(record[field])

            return [model.model_validate(row) for row in records]

        except (DatabaseError, ValueError, KeyError) as error:
            raise HTTPException(
                503, "無法讀取 PostgreSQL 明細資料"
            ) from error

    # 原本的 CSV 模式
    try:
        with (DATA_DIR / filename).open(
            encoding="utf-8-sig", newline=""
        ) as file:

            reader = csv.DictReader(file, strict=True)
            fields = reader.fieldnames or []

            required = {
                key for key, field in model.model_fields.items()
                if field.is_required()
            }

            if (
                not required.issubset(fields)
                or len(fields) != len(set(fields))
                or "" in fields
            ):
                raise ValueError("CSV 標頭重複、空白或缺少必要欄位")

            matches = []

            for row in reader:
                if None in row or None in row.values():
                    raise ValueError("CSV 欄數與標頭不符")

                if TAX_ID.validate_python(
                    row["company_tax_id"]
                ) == tax_id:

                    record = {
                        key: value if value != "" else None
                        for key, value in row.items()
                    }

                    matches.append(model.model_validate(record))

            return matches

    except FileNotFoundError as error:
        raise HTTPException(
            503, f"尚未放入 {filename}"
        ) from error

    except (OSError, ValueError, csv.Error) as error:
        raise HTTPException(
            503, f"無法讀取 {filename}，請確認編碼與欄位"
        ) from error


@app.get("/companies", response_model=list[Company], summary="列出研究公司",
         responses=COMMON_API_ERRORS)
def list_companies():
    return load_companies()


@app.get("/companies/{tax_id}", response_model=Company, summary="依統編查詢公司",
         responses=COMPANY_LOOKUP_ERRORS)
def get_company(tax_id: CompanyPath):
    for company in load_companies():
        if company.company_tax_id == tax_id:
            return company
    raise HTTPException(404, "查無此統編的公司")


@app.get("/companies/{tax_id}/factories", response_model=list[Factory],
         response_model_exclude_unset=True, summary="依統編查詢工廠",
         responses=COMPANY_LOOKUP_ERRORS)
def list_factories(tax_id: CompanyPath):
    return company_rows(tax_id, "factories.csv", Factory)


@app.get("/companies/{tax_id}/monthly-revenue", response_model=list[MonthlyRevenue],
         response_model_exclude_unset=True, summary="依統編查詢月營收",
         responses=COMPANY_LOOKUP_ERRORS)
def list_monthly_revenue(tax_id: CompanyPath):
    return company_rows(tax_id, "monthly_revenue.csv", MonthlyRevenue)

@app.get("/companies/{tax_id}/announcements", response_model=list[Announcement],
         response_model_exclude_unset=True, summary="依統編查詢重大訊息",
         responses=COMPANY_LOOKUP_ERRORS)
def list_announcements(tax_id: CompanyPath):
    return company_rows(tax_id, "announcements.csv", Announcement)


@app.get(
    "/company-master",
    response_model=list[CompanyMasterResponse],
    summary="查詢共同企業主檔",
    responses=COMMON_API_ERRORS
)
def list_company_master():
    # PostgreSQL 模式
    if DATA_SOURCE == "postgres":
        try:
            records = fetch_all(
                """
                SELECT *
                FROM public.company_master
                ORDER BY company_tax_id
                """
            )

            return [
                CompanyMasterResponse.model_validate(row)
                for row in records
            ]

        except (DatabaseError, ValueError, KeyError) as error:
            raise HTTPException(
                status_code=503,
                detail="無法讀取 PostgreSQL 共同企業主檔"
            ) from error

    # 原本的 CSV 模式
    try:
        with COMPANY_MASTER_FILE.open(
            encoding="utf-8-sig",
            newline=""
        ) as file:

            reader = csv.DictReader(file, strict=True)
            fields = reader.fieldnames or []
            required = set(CompanyMasterResponse.model_fields)

            if (
                not required.issubset(fields)
                or len(fields) != len(set(fields))
            ):
                raise ValueError("CSV 欄位不符合規格")

            records = []

            for row in reader:
                if None in row or None in row.values():
                    raise ValueError("CSV 欄數不符")

                record = {
                    key: value if value.strip() else None
                    for key, value in row.items()
                }

                records.append(
                    CompanyMasterResponse.model_validate(record)
                )

            return records

    except (OSError, ValueError, csv.Error) as error:
        raise HTTPException(
            status_code=503,
            detail="無法讀取 company_master.csv"
        ) from error
