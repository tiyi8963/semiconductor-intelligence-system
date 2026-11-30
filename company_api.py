import json
from pathlib import Path

from fastapi import FastAPI, HTTPException

app = FastAPI(title="半導體設備公司查詢 API")

# 使用已確認成功的爬蟲批次。日後要換批次，修改這裡的資料夾名稱。
DATA_FILE = Path(
    r"E:\project_onedragon\gcis_output\20261128_114907_656241\companies.json"
)


def load_companies():
    """讀取爬蟲清洗後的公司資料。"""
    try:
        with DATA_FILE.open(encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError as error:
        raise HTTPException(status_code=503, detail="找不到公司資料檔") from error
    except (OSError, ValueError) as error:
        raise HTTPException(status_code=503, detail="無法讀取公司資料檔") from error


@app.get("/companies")
def list_companies():
    return load_companies()


@app.get("/companies/{tax_id}")
def get_company(tax_id: str):
    # 統編用字串比對，保留 07618057 的前導零。
    for company in load_companies():
        if company["company_tax_id"] == tax_id:
            return company

    raise HTTPException(status_code=404, detail="查無此統編的公司")