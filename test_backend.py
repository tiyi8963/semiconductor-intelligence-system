"""使用暫存交換檔、模擬官方回應與應用程式的 ASGI 入口測試。"""

import asyncio
import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from pydantic import ValidationError

import company_api as api
import gcis_companies_v2 as etl
from schemas import Announcement, Company, CompanyMaster, MonthlyRevenue

ID = "07618057"
STAMP = "2026-11-27T17:30:00+08:00"
META = dict(source_name="測試來源", source_url="https://example.org/data", retrieved_at=STAMP)
SOURCE_URL = etl.API_URL + "?" + urlencode(etl.build_api_params(ID, 0))
RAW = dict(Business_Accounting_NO=ID, Company_Name="測試公司", Company_Status_Desc="核准設立",
           Capital_Stock_Amount="1,000", Paid_In_Capital_Amount="0", Responsible_Name="甲",
           Company_Location="  測試路  1 號 ", Company_Setup_Date="0950309")
FACTORY = dict(META, company_tax_id=ID, factory_operator_tax_id=ID, factory_registration_id="93E00202",
               factory_name="測試廠", address_raw="測試路", address_clean="測試路", registration_status="生產中")
REVENUE = dict(META, company_tax_id=ID, stock_code="2467", revenue_month="2026-10",
               reporting_scope="unknown", monthly_revenue_raw="0", source_revenue_unit="TWD",
               monthly_revenue_twd="0", previous_month_revenue_twd="100", mom_growth_pct="-100.00",
               yoy_growth_pct="")

ANNOUNCEMENT = dict(META, company_tax_id=ID, stock_code="2467",
                    announcement_date="2026-11-27", announcement_title="測試重大訊息",
                    announcement_url="https://example.org/announcement")

MASTER = {
    "company_tax_id": ID,
    "stock_code": "2467",
    "company_name": "志聖工業股份有限公司",
    "company_short_name": "志聖",
    "market": "TWSE",
    "research_category": "",
    "selection_reason": "",
    "selection_source_url": "",
}


async def request(path, method="GET", headers=None):
    """直接呼叫 ASGI，回傳 HTTP 狀態、標頭與原始內容。"""
    messages = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    await api.app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                   "scheme": "http", "method": method, "path": path, "query_string": b"",
                   "headers": [(key.lower().encode("ascii"), value.encode("ascii"))
                               for key, value in (headers or {}).items()],
                   "root_path": ""}, receive, send)
    body = b"".join(m.get("body", b"") for m in messages)
    response_headers = {key.decode("latin-1").lower(): value.decode("latin-1")
                        for key, value in messages[0]["headers"]}
    return messages[0]["status"], response_headers, body


async def get(path):
    status, _, body = await request(path)
    return status, body.decode() if path == "/docs" else json.loads(body)


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root / "companies.json"
        self.enterContext(patch.object(api, "DATA_DIR", self.root))
        self.enterContext(patch.object(api, "COMPANIES_FILE", self.file))
        page = etl.Page(source_file=f"raw/{ID}_0.json", source_url=SOURCE_URL,
                        retrieved_at=STAMP, http_status=200, rows=[RAW])
        self.company, issues, blockers = etl.normalize_company(RAW, page, ID)
        self.assertFalse(issues)
        self.assertFalse(blockers)
        self.company = Company.model_validate(self.company).model_dump(mode="json")
        self.file.write_text(json.dumps([self.company]), encoding="utf-8")

    def csv_file(self, name, rows):
        with (self.root / name).open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)

    def test_cors_preflight(self):
        """允許成員 C 的 Dashboard，拒絕未授權來源及 POST 預檢。"""
        origin = "http://127.0.0.1:8766"
        path = "/company-master"

        status, headers, _ = asyncio.run(request(
            path, method="OPTIONS",
            headers={"Origin": origin, "Access-Control-Request-Method": "GET"}
        ))
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("access-control-allow-origin"), origin)
        self.assertEqual(headers.get("access-control-allow-methods"), "GET")
        self.assertNotIn("access-control-allow-credentials", headers)

        status, headers, _ = asyncio.run(request(
            path, method="OPTIONS",
            headers={"Origin": "http://127.0.0.1:8767",
                     "Access-Control-Request-Method": "GET"}
        ))
        self.assertEqual(status, 400)
        self.assertNotIn("access-control-allow-origin", headers)

        status, _, _ = asyncio.run(request(
            path, method="OPTIONS",
            headers={"Origin": origin, "Access-Control-Request-Method": "POST"}
        ))
        self.assertEqual(status, 400)

    def test_cors_get(self):
        """實際 GET 回應僅對已允許的來源附帶 CORS 許可標頭。"""
        origin = "http://127.0.0.1:8766"
        master_file = self.root / "company_master.csv"
        self.csv_file(master_file.name, [MASTER])
        with patch.object(api, "COMPANY_MASTER_FILE", master_file):
            status, headers, body = asyncio.run(request(
                "/company-master", headers={"Origin": origin}
            ))
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("access-control-allow-origin"), origin)
            self.assertEqual(json.loads(body), [
                dict(MASTER, research_category=None, selection_reason=None,
                     selection_source_url=None)
            ])
            status, headers, _ = asyncio.run(request(
                "/company-master", headers={"Origin": "http://127.0.0.1:8767"}
            ))
            self.assertEqual(status, 200)
            # CORS 由瀏覽器限制讀取回應，不是 API 身分驗證。
            self.assertNotIn("access-control-allow-origin", headers)

    def test_routes(self):
        self.csv_file("factories.csv", [FACTORY])
        self.csv_file("monthly_revenue.csv", [REVENUE])
        self.csv_file("announcements.csv", [ANNOUNCEMENT])
        expected = {"/companies": [self.company], f"/companies/{ID}": self.company,
                    f"/companies/{ID}/factories": [FACTORY],
                    f"/companies/{ID}/monthly-revenue": [dict(REVENUE, yoy_growth_pct=None)],
                    f"/companies/{ID}/announcements": [ANNOUNCEMENT]}
        for path, body in expected.items():
            with self.subTest(path=path):
                self.assertEqual(asyncio.run(get(path)), (200, body))

    def test_lookup_errors(self):
        for suffix in ("", "/factories", "/monthly-revenue", "/announcements"):
            self.assertEqual(asyncio.run(get("/companies/00000001" + suffix))[0], 404)
        self.assertEqual(asyncio.run(get("/companies/123"))[0], 422)
        self.assertEqual(asyncio.run(get(f"/companies/{ID}/factories"))[0], 503)
        self.csv_file("factories.csv", [dict(FACTORY, company_tax_id="00000001", factory_operator_tax_id="00000001")])
        self.assertEqual(asyncio.run(get(f"/companies/{ID}/factories")), (200, []))

    def test_announcements_errors(self):
        path = f"/companies/{ID}/announcements"
        self.assertEqual(asyncio.run(get("/companies/123/announcements"))[0], 422)
        self.assertEqual(asyncio.run(get(path))[0], 503)
        self.csv_file("announcements.csv", [dict(ANNOUNCEMENT, company_tax_id="00000001")])
        self.assertEqual(asyncio.run(get(path)), (200, []))
        self.csv_file("announcements.csv", [dict(ANNOUNCEMENT, announcement_date="2026-02-30")])
        self.assertEqual(asyncio.run(get(path))[0], 503)

    def test_company_master(self):
        master_file = self.root / "company_master.csv"
        # 同時測試尚未補齊的主檔與已補齊分類的主檔。
        complete = dict(MASTER, company_tax_id="84355899", stock_code="3131",
                        company_name="測試公司 B", company_short_name="公司 B",
                        market="TPEX", research_category="equipment",
                        selection_reason="測試納入理由",
                        selection_source_url="https://example.org/evidence")
        self.csv_file(master_file.name, [MASTER, complete])
        expected = [
            dict(MASTER, research_category=None, selection_reason=None,
                 selection_source_url=None),
            complete,
        ]
        with patch.object(api, "COMPANY_MASTER_FILE", master_file):
            self.assertEqual(asyncio.run(get("/company-master")), (200, expected))

    def test_company_master_errors(self):
        master_file = self.root / "company_master.csv"
        with patch.object(api, "COMPANY_MASTER_FILE", master_file):
            # 缺少檔案
            self.assertEqual(asyncio.run(get("/company-master"))[0], 503)

            # 欄位值不符合共同企業主檔規格
            for key, value in (
                ("company_tax_id", "123"),
                ("stock_code", "abc"),
                ("market", "invalid"),
                ("research_category", "invalid"),
                ("selection_source_url", "invalid"),
                ("company_name", ""),
            ):
                with self.subTest(key=key, value=value):
                    self.csv_file(master_file.name, [dict(MASTER, **{key: value})])
                    self.assertEqual(asyncio.run(get("/company-master"))[0], 503)

            # 缺少必要標頭、重複標頭、CSV 欄數不符或格式損壞
            self.csv_file(master_file.name, [MASTER])
            valid = master_file.read_text(encoding="utf-8-sig")
            for content in (
                "company_tax_id\n",
                valid.replace("stock_code", "company_tax_id", 1),
                valid.rstrip() + ",額外欄",
                valid.splitlines()[0] + "\n" + ID,
                '"未結束',
            ):
                with self.subTest(content=content):
                    master_file.write_text(content, encoding="utf-8-sig")
                    self.assertEqual(asyncio.run(get("/company-master"))[0], 503)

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
        self.assertEqual(len(spec["paths"]), 6)
        master_response = spec["paths"]["/company-master"]["get"]["responses"]["200"]
        self.assertEqual(
            master_response["content"]["application/json"]["schema"]["items"]["$ref"],
            "#/components/schemas/CompanyMasterResponse",
        )
        for route, model in (("factories", "Factory"), ("monthly-revenue", "MonthlyRevenue"),
                             ("announcements", "Announcement")):
            response = spec["paths"]["/companies/{tax_id}/" + route]["get"]["responses"]["200"]
            self.assertEqual(response["content"]["application/json"]["schema"]["items"]["$ref"],
                             "#/components/schemas/" + model)

    def test_etl_outputs(self):
        # 使用 V2 的離線模式及模擬官方資料，不連線、不寫入正式資料夾。
        master = self.root / "company_master.csv"
        self.csv_file(master.name, [dict(company_tax_id=ID, stock_code="2467")])
        cases = (
            ({}, STAMP, 0, None),
            ({"Company_Setup_Date": "0950230"}, STAMP, 1, "invalid_date"),
            ({"Paid_In_Capital_Amount": None}, STAMP, 1, "missing_required"),
            ({}, "2026-11-27T17:30:00", 1, "missing_source"),
        )
        for index, (changes, stamp, status, issue) in enumerate(cases):
            with self.subTest(index=index, issue=issue):
                source = self.root / f"input_{index}" / "raw"
                source.mkdir(parents=True)
                target = self.root / f"output_{index}"
                raw = json.dumps([dict(RAW, **changes)]).encode()
                (source / f"{ID}_0.json").write_bytes(raw)
                (source / f"{ID}_0.meta.json").write_text(json.dumps({
                    "source_url": SOURCE_URL, "retrieved_at": stamp,
                    "http_status": 200, "error": None,
                }), encoding="utf-8")
                args = ["--mode", "offline", "--tax-id", ID, "--master", str(master),
                        "--raw-dir", str(source), "--out-dir", str(target)]
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(etl.main(args), status)
                batch, = target.iterdir()
                self.assertEqual((batch / "raw" / f"{ID}_0.json").read_bytes(), raw)
                rows = json.loads((batch / "companies.json").read_text(encoding="utf-8"))
                review = json.loads((batch / "needs_review.json").read_text(encoding="utf-8"))
                self.assertEqual(len(rows), 1 - status)
                self.assertEqual(len(review), status)
                with (batch / "companies.csv").open(encoding="utf-8-sig", newline="") as file:
                    reader = csv.DictReader(file)
                    self.assertEqual(reader.fieldnames, list(etl.FIELDS))
                    self.assertEqual(len(list(reader)), len(rows))
                self.assertIn(etl.VERSION, (batch / "quality_report.txt").read_text(encoding="utf-8"))
                if rows:
                    self.assertEqual(rows[0]["company_setup_date"], "2006-03-09")
                    self.assertEqual(rows[0]["company_address_raw"], RAW["Company_Location"])
                    self.assertEqual(rows[0]["paid_in_capital_twd"], 0)
                    self.assertEqual(list(rows[0]), list(etl.FIELDS))
                    Company.model_validate(rows[0])
                else:
                    self.assertEqual(review[0]["kind"], "record")
                    self.assertIn(issue, review[0]["issues"])

    def test_master_list(self):
        master = self.root / "company_master.csv"
        self.assertEqual(etl.load_company_master(master, allow_fallback=True), etl.FALLBACK)
        with self.assertRaises(FileNotFoundError):
            etl.load_company_master(master, allow_fallback=False)
        rows = [dict(company_tax_id=f"{i:08}", stock_code=str(1000+i)) for i in range(15)]
        self.csv_file(master.name, rows)
        validate_identity, _ = etl.load_project_validators()
        self.assertEqual(etl.load_company_master(master, False, validate_identity),
                         {row["company_tax_id"]: row["stock_code"] for row in rows})
        for bad_rows in (rows[:-1] + [rows[0]],
                         rows[:-1] + [dict(rows[-1], stock_code=rows[0]["stock_code"])]):
            self.csv_file(master.name, bad_rows)
            with self.assertRaises(ValueError):
                etl.load_company_master(master, False, validate_identity)
        with self.assertRaises(ValidationError):
            CompanyMaster.model_validate(rows[0])

    def test_response_errors(self):
        for body, http_status, error in (
                (b"[]", 403, "unauthorized_ip"),
                (b"[]", 429, "connection_limit"),
                (b"[]", 503, "service_unavailable"),
                (b"not json", 200, "non_json")):
            with self.subTest(http_status=http_status, error=error):
                rows, actual, _ = etl.classify_response(body, http_status)
                self.assertEqual(rows, [])
                self.assertEqual(actual, error)

    def test_incomplete_pagination(self):
        full_page = etl.Page(source_file=f"raw/{ID}_0.json", source_url=SOURCE_URL,
                             retrieved_at=STAMP, http_status=200,
                             rows=[RAW] * etl.PAGE_SIZE)
        result = etl.collect_pages(lambda skip: full_page if skip == 0 else None)
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.reason, "incomplete_pagination")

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
