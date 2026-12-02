"""使用暫存交換檔、模擬官方回應與應用程式的 ASGI 入口測試。"""

import asyncio
import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

import company_api as api
import gcis_companies as etl
from schemas import Company, CompanyMaster, MonthlyRevenue

ID = "07618057"
STAMP = "2026-11-27T17:30:00+08:00"
META = dict(source_name="測試來源", source_url="https://example.org/data", retrieved_at=STAMP)
RAW = dict(Business_Accounting_NO=ID, Company_Name="測試公司", Company_Status_Desc="核准設立",
           Capital_Stock_Amount="1,000", Paid_In_Capital_Amount="0", Responsible_Name="甲",
           Company_Location="  測試路  1 號 ", Company_Setup_Date="0950309")
FACTORY = dict(META, company_tax_id=ID, factory_operator_tax_id=ID, factory_registration_id="93E00202",
               factory_name="測試廠", address_raw="測試路", address_clean="測試路", registration_status="生產中")
REVENUE = dict(META, company_tax_id=ID, stock_code="2467", revenue_month="2026-10",
               reporting_scope="unknown", monthly_revenue_raw="0", source_revenue_unit="TWD",
               monthly_revenue_twd="0", previous_month_revenue_twd="100", mom_growth_pct="-100.00",
               yoy_growth_pct="")


async def get(path):
    messages = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    await api.app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                   "scheme": "http", "method": "GET", "path": path, "query_string": b"",
                   "headers": [], "root_path": ""}, receive, send)
    body = b"".join(m.get("body", b"") for m in messages)
    return messages[0]["status"], body.decode() if path == "/docs" else json.loads(body)


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root / "companies.json"
        self.enterContext(patch.object(api, "DATA_DIR", self.root))
        self.enterContext(patch.object(api, "COMPANIES_FILE", self.file))
        self.company, _ = etl.normalize(RAW, META["source_url"], "raw/公司.json", STAMP)
        self.file.write_text(json.dumps([self.company]), encoding="utf-8")

    def csv_file(self, name, rows):
        with (self.root / name).open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)

    def test_routes(self):
        self.csv_file("factories.csv", [FACTORY])
        self.csv_file("monthly_revenue.csv", [REVENUE])
        expected = {"/companies": [self.company], f"/companies/{ID}": self.company,
                    f"/companies/{ID}/factories": [FACTORY],
                    f"/companies/{ID}/monthly-revenue": [dict(REVENUE, yoy_growth_pct=None)]}
        for path, body in expected.items():
            with self.subTest(path=path):
                self.assertEqual(asyncio.run(get(path)), (200, body))

    def test_lookup_errors(self):
        for suffix in ("", "/factories", "/monthly-revenue"):
            self.assertEqual(asyncio.run(get("/companies/00000001" + suffix))[0], 404)
        self.assertEqual(asyncio.run(get("/companies/123"))[0], 422)
        self.assertEqual(asyncio.run(get(f"/companies/{ID}/factories"))[0], 503)
        self.csv_file("factories.csv", [dict(FACTORY, company_tax_id="00000001", factory_operator_tax_id="00000001")])
        self.assertEqual(asyncio.run(get(f"/companies/{ID}/factories")), (200, []))

    def test_invalid_json(self):
        for content in (b"{", b"{}", b"[null]", b"[{}]", b"\xff",
                        json.dumps([dict(self.company, company_setup_date="2023-02-29")]).encode()):
            self.file.write_bytes(content)
            self.assertEqual(asyncio.run(get("/companies"))[0], 503)
            self.assertEqual(asyncio.run(get(f"/companies/{ID}"))[0], 503)

    def test_invalid_csv(self):
        file = self.root / "monthly_revenue.csv"
        self.csv_file(file.name, [REVENUE])
        valid = file.read_text(encoding="utf-8-sig")
        for content in ('"未結束', "company_tax_id\n", valid.replace("stock_code", "company_tax_id"),
                        valid.rstrip() + ",額外欄", valid.splitlines()[0] + "\n" + ID,
                        valid.replace("2026-10", "2026-13")):
            file.write_text(content, encoding="utf-8-sig")
            self.assertEqual(asyncio.run(get(f"/companies/{ID}/monthly-revenue"))[0], 503)

    def test_swagger(self):
        status, html = asyncio.run(get("/docs"))
        self.assertEqual(status, 200)
        self.assertIn("SwaggerUIBundle", html)
        status, spec = asyncio.run(get("/openapi.json"))
        self.assertEqual(status, 200)
        self.assertEqual(len(spec["paths"]), 4)
        for route, model in (("factories", "Factory"), ("monthly-revenue", "MonthlyRevenue")):
            response = spec["paths"]["/companies/{tax_id}/" + route]["get"]["responses"]["200"]
            self.assertEqual(response["content"]["application/json"]["schema"]["items"]["$ref"],
                             "#/components/schemas/" + model)

    def test_etl_outputs(self):
        for index, (changes, stamp, status) in enumerate((
                ({}, STAMP, 0), ({"Company_Setup_Date": "0950230"}, STAMP, 1),
                ({"Paid_In_Capital_Amount": None}, STAMP, 1), ({}, "2026-11-27T17:30:00", 1))):
            target = self.root / str(index)
            raw = json.dumps([dict(RAW, **changes)]).encode()
            args = ["gcis_companies.py", "--tax-id", ID, "--out-dir", str(target)]
            with patch.object(sys, "argv", args), patch.object(etl, "fetch", return_value=(raw, stamp)), redirect_stdout(io.StringIO()):
                self.assertEqual(etl.main(), status)
            batch, = target.iterdir()
            self.assertEqual((batch / "raw" / f"{ID}_0.json").read_bytes(), raw)
            rows = json.loads((batch / "companies.json").read_text(encoding="utf-8"))
            review = json.loads((batch / "needs_review.json").read_text(encoding="utf-8"))
            self.assertEqual(len(rows), 1 - status)
            self.assertEqual(len(review), status)
            if rows:
                self.assertEqual(rows[0]["company_setup_date"], "2006-03-09")
                self.assertEqual(rows[0]["company_address_raw"], RAW["Company_Location"])
                self.assertEqual(rows[0]["paid_in_capital_twd"], 0)
                self.assertEqual(list(rows[0]), list(etl.COLUMNS))
            else:
                self.assertEqual(review[0]["status"], "field_issue")

    def test_master_list(self):
        master = self.root / "company_master.csv"
        with patch.object(etl, "MASTER_FILE", master):
            self.assertEqual(etl.research_tax_ids(), list(etl.TAX_IDS))
            rows = [dict(company_tax_id=f"{i:08}", stock_code=str(1000+i)) for i in range(15)]
            self.csv_file(master.name, rows)
            self.assertEqual(etl.research_tax_ids(), [row["company_tax_id"] for row in rows])
            self.csv_file(master.name, rows[:-1] + [rows[0]])
            with self.assertRaises(ValueError):
                etl.research_tax_ids()
            with self.assertRaises(ValidationError):
                CompanyMaster.model_validate(rows[0])

    def test_schema(self):
        for key, value in (("company_tax_id", 7618057), ("company_name", " "),
                           ("source_url", "本機檔案"), ("quality_flags", "a;;b"),
                           ("company_setup_date", 0), ("capital_stock_twd", True)):
            with self.subTest(key=key), self.assertRaises(ValidationError):
                Company.model_validate(dict(self.company, **{key: value}))
        for key, value in (("stock_code", 2467), ("revenue_month", "2026-00"),
                           ("monthly_revenue_twd", "1.1"), ("mom_growth_pct", "NaN"),
                           ("previous_month_revenue_twd", "0"), ("source_revenue_unit", "UNKNOWN")):
            with self.subTest(key=key), self.assertRaises(ValidationError):
                MonthlyRevenue.model_validate(dict(REVENUE, yoy_growth_pct=None, **{key: value}))


if __name__ == "__main__":
    unittest.main()
