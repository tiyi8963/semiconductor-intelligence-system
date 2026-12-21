import csv
import json
import os
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi import Path as ApiPath
from fastapi.middleware.cors import CORSMiddleware
from pydantic import TypeAdapter

from schemas import Company, Factory, MonthlyRevenue, Announcement, CompanyMasterResponse, TaxId

app = FastAPI(title="半導體設備公司查詢 API")

# 允許成員 C 的本機 Dashboard 呼叫後端 API。
# 正式前端網址確認後，再加入允許的來源。
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8766"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)

DATA_DIR = Path(os.environ.get("COMPANY_DATA_DIR", Path(__file__).resolve().parent / "data" / "processed"))
COMPANIES_FILE = Path(os.environ.get("COMPANIES_FILE", DATA_DIR / "companies.json"))
COMPANY_MASTER_FILE = Path(
    os.environ.get("COMPANY_MASTER_FILE", DATA_DIR.parent / "company_master.csv")
)
CompanyPath = Annotated[TaxId, ApiPath(description="8 位公司統編，保留前導零")]
TAX_ID = TypeAdapter(TaxId)
COMPANIES = TypeAdapter(list[Company])


DATA_UNAVAILABLE = {503: {"description": "資料檔尚未就緒或無法讀取"}}
COMPANY_LOOKUP_ERRORS = {
    404: {"description": "查無此統編的公司"},
    **DATA_UNAVAILABLE,
}


def load_companies():
    try:
        with COMPANIES_FILE.open(encoding="utf-8-sig") as file:
            return COMPANIES.validate_python(json.load(file))
    except (OSError, ValueError, RecursionError) as error:
        raise HTTPException(503, "無法讀取 companies.json") from error


def company_rows(tax_id: str, filename: str, model):
    # 先確認統編存在。CSV 已有資料但沒有匹配項目時，回傳空清單。
    get_company(tax_id)
    try:
        with (DATA_DIR / filename).open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, strict=True)
            fields = reader.fieldnames or []
            required = {key for key, field in model.model_fields.items() if field.is_required()}
            if not required.issubset(fields) or len(fields) != len(set(fields)) or "" in fields:
                raise ValueError("CSV 標頭重複、空白或缺少必要欄位")
            matches = []
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError("CSV 欄數與標頭不符")
                if TAX_ID.validate_python(row["company_tax_id"]) == tax_id:
                    record = {key: value if value != "" else None for key, value in row.items()}
                    matches.append(model.model_validate(record))
            return matches
    except FileNotFoundError as error:
        raise HTTPException(503, f"尚未放入 {filename}") from error
    except (OSError, ValueError, csv.Error) as error:
        raise HTTPException(503, f"無法讀取 {filename}，請確認編碼與欄位") from error


@app.get("/companies", response_model=list[Company], summary="列出研究公司",
         responses=DATA_UNAVAILABLE)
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
    responses=DATA_UNAVAILABLE
)
def list_company_master():
    try:
        with COMPANY_MASTER_FILE.open(
            encoding="utf-8-sig",
            newline=""
        ) as file:
            reader = csv.DictReader(file, strict=True)
            fields = reader.fieldnames or []
            required = set(CompanyMasterResponse.model_fields)
            if not required.issubset(fields) or len(fields) != len(set(fields)):
                raise ValueError("CSV 欄位不符合規格")
            records = []
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError("CSV 欄數不符")
                record = {
                    key: value if value.strip() else None
                    for key, value in row.items()
                }
                records.append(CompanyMasterResponse.model_validate(record))
            return records
    except (OSError, ValueError, csv.Error) as error:
        raise HTTPException(status_code=503, detail="無法讀取 company_master.csv") from error
