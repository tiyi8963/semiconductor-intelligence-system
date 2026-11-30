import csv
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException

app = FastAPI(title="半導體設備公司查詢 API")
COMPANIES_FILE = Path(
    r"E:\project_onedragon\gcis_output\20261128_114907_656241\companies.json"
)
DATA_DIR = Path(__file__).resolve().parent / "data"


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


@app.get("/companies")
def list_companies():
    return load_companies()


@app.get("/companies/{tax_id}")
def get_company(tax_id: str):
    for company in load_companies():
        if company["company_tax_id"] == tax_id:
            return company
    raise HTTPException(404, "查無此統編的公司")


@app.get("/companies/{tax_id}/factories")
def list_factories(tax_id: str):
    return company_rows(tax_id, "factories.csv")


@app.get("/companies/{tax_id}/monthly-revenue")
def list_monthly_revenue(tax_id: str):
    return company_rows(tax_id, "monthly_revenue.csv")
