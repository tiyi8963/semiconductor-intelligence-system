import csv
import json
from datetime import date, datetime
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi import Path as ApiPath
from pydantic import BaseModel, Field

app = FastAPI(title="半導體設備公司查詢 API")
COMPANIES_FILE = Path(
    r"E:\project_onedragon\gcis_output\20261128_114907_656241\companies.json"
)
DATA_DIR = Path(__file__).resolve().parent / "data"
TAX_ID_PATTERN = r"^[0-9]{8}$"
TaxId = Annotated[str, ApiPath(pattern=TAX_ID_PATTERN, description="8 位公司統編，保留前導零")]


class Company(BaseModel):
    # 公司登記欄位
    company_tax_id: str = Field(pattern=TAX_ID_PATTERN, examples=["07618057"])
    company_name: str
    company_status: str
    capital_stock_twd: int = Field(ge=0, description="資本總額，單位為新台幣元")
    paid_in_capital_twd: int = Field(ge=0, description="實收資本額，單位為新台幣元")
    responsible_name: str
    company_address_raw: str
    company_address_clean: str
    company_setup_date_raw: str
    company_setup_date: date
    company_change_date_raw: str | None = None
    company_change_date: date | None = None
    register_authority: str | None = None

    # 來源與擷取紀錄
    source_name: str
    source_url: str
    source_file: str | None = None
    source_record_id: str | None = None
    source_as_of: date | None = None
    source_period: str | None = None
    retrieved_at: datetime
    quality_flags: str | None = None


DATA_UNAVAILABLE = {503: {"description": "資料檔尚未就緒或無法讀取"}}
COMPANY_LOOKUP_ERRORS = {
    404: {"description": "查無此統編的公司"},
    **DATA_UNAVAILABLE,
}


def load_companies():
    try:
        with COMPANIES_FILE.open(encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError) as error:
        raise HTTPException(503, "無法讀取 companies.json") from error


def company_rows(tax_id: str, filename: str):
    # 先確認統編存在。CSV 已有資料但沒有匹配項目時，回傳空清單。
    get_company(tax_id)
    try:
        with (DATA_DIR / filename).open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, strict=True)
            if "company_tax_id" not in (reader.fieldnames or []):
                raise ValueError("缺少 company_tax_id 欄位")
            return [
                {key: value if value != "" else None for key, value in row.items()}
                for row in reader
                if (row["company_tax_id"] or "").strip() == tax_id
            ]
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
def get_company(tax_id: TaxId):
    for company in load_companies():
        if company["company_tax_id"] == tax_id:
            return company
    raise HTTPException(404, "查無此統編的公司")


@app.get("/companies/{tax_id}/factories", summary="依統編查詢工廠",
         responses=COMPANY_LOOKUP_ERRORS)
def list_factories(tax_id: TaxId):
    return company_rows(tax_id, "factories.csv")


@app.get("/companies/{tax_id}/monthly-revenue", summary="依統編查詢月營收",
         responses=COMPANY_LOOKUP_ERRORS)
def list_monthly_revenue(tax_id: TaxId):
    return company_rows(tax_id, "monthly_revenue.csv")
