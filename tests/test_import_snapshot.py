"""純離線測試。只用虛構資料與模擬游標，不開啟資料庫。"""
import csv
import io
import re
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import import_snapshot as job


def sample(table):
    values = {
        "company_tax_id": "01234567", "stock_code": "0001", "market": "TPEX",
        "company_name": "測試甲", "company_short_name": "甲",
        "source_name": "sample", "source_url": "https://example.org/data",
        "source_record_id": "otc:0001:20240229:90304:1", "source_file": "sample.csv",
        "retrieved_at": "2024-03-01T09:00:00+08:00", "company_status": "測試",
        "company_setup_date_raw": "1130229", "company_setup_date": "2024-02-29",
        "company_address_raw": "虛構地址", "company_address_clean": "虛構地址",
        "responsible_name": "虛構角色", "paid_in_capital_twd": "0",
        "capital_stock_twd": "9000000000", "factory_operator_tax_id": "01234567",
        "factory_registration_id": "01A00002", "factory_name": "甲廠",
        "address_raw": " 虛構地址 ", "address_clean": "虛構地址", "registration_status": "生產中",
        "revenue_month": "2024-02", "reporting_scope": "unknown", "monthly_revenue_raw": "10",
        "source_revenue_unit": "TWD_THOUSAND", "monthly_revenue_twd": "10000",
        "previous_month_revenue_twd": "0", "announcement_date": "2024-02-29",
        "announcement_time": "09:03:04", "announcement_id": "1",
        "announcement_url": "https://example.org/notice", "announcement_title": "測試",
        "announcement_content": "一,二\r\n第三行",
    }
    return {name: values.get(name, "") for name in job.COLUMNS[table]}


def encode(rows, header=None):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    fields = header or list(rows[0])
    writer.writerow(fields)
    for row in rows:
        writer.writerow([row[name] for name in fields])
    return stream.getvalue().encode("utf-8-sig")


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.files = {name: [sample(name)] for name in job.COLUMNS}

    def load(self):
        # 模擬五個檔案的位元組，避免讀到同事的檔案。
        def read(path):
            return encode(self.files[path.stem])

        with patch.object(Path, "read_bytes", read):
            return job.load_snapshot(Path("fixture"))

    def test_conversion_and_preservation(self):
        rows, issues, _ = self.load()
        self.assertEqual(issues, [])
        self.assertIsNone(rows["company_master"][0]["research_category"])
        self.assertEqual(rows["companies"][0]["capital_stock_twd"], 9000000000)
        factory = rows["factories"][0]
        self.assertEqual(factory["company_tax_id"], "01234567")
        self.assertEqual(factory["factory_registration_id"], "01A00002")
        self.assertEqual(factory["address_raw"], " 虛構地址 ")
        self.assertIsNone(factory["establishment_approval_date"])
        revenue = rows["monthly_revenue"][0]
        self.assertEqual(revenue["reporting_scope"], "unknown")
        self.assertEqual(revenue["previous_month_revenue_twd"], 0)
        self.assertEqual(revenue["monthly_revenue_twd"], 10000)
        notice = rows["announcements"][0]
        self.assertEqual(notice["source_record_id"], "otc:0001:20240229:90304:1")
        self.assertEqual(notice["announcement_content"], "一,二\r\n第三行")
        rate = "12.345678901234567891"
        self.assertEqual(job.convert("monthly_revenue", "mom_growth_pct", rate), Decimal(rate))

    def test_bad_values(self):
        for field, value in [
            ("company_tax_id", ""), ("stock_code", "１２３４"), ("revenue_note", "NULL"),
            ("revenue_note", "待確認"), ("source_period", "2025-13"), ("revenue_month", "0000-01"),
            ("source_as_of", "2025-02-29"), ("retrieved_at", "2025-01-01T10:30:00"),
            ("mom_growth_pct", "Infinity"), ("mom_growth_pct", "NaN"),
            ("monthly_revenue_twd", "1.2"), ("monthly_revenue_twd", str(2**63)),
            ("source_revenue_unit", "UNKNOWN"), ("source_url", "file:///sample"),
        ]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                job.convert("monthly_revenue", field, value)

    def test_header_checks(self):
        table = "company_master"
        names = job.COLUMNS[table]
        for header in [names[:-1], names + names[:1], names[::-1]]:
            issues = []
            job.read_table(encode(self.files[table], header), table, {}, issues)
            self.assertEqual(bool(issues), header != names[::-1])

    def test_wrong_company_pairs_and_owner(self):
        self.files["company_master"].append(dict(sample("company_master"), stock_code="0002",
                                                  company_tax_id="00000002", company_name="測試乙"))
        self.files["monthly_revenue"][0]["stock_code"] = "0002"
        self.files["factories"][0]["factory_operator_tax_id"] = "00000002"
        self.files["companies"][0]["company_name"] = "測試乙"
        problems = "\n".join(self.load()[1])
        for expected in ["配錯公司", "factory_operator_tax_id", "company_name", "缺主檔公司"]:
            self.assertIn(expected, problems)

    def test_duplicate_primary_keys(self):
        for table in job.COLUMNS:
            with self.subTest(table=table):
                self.files[table].append(sample(table))
                self.assertIn("主鍵", str(self.load()[1]))
                self.files[table].pop()

    def test_incomplete_snapshot_reports_missing_files_only(self):
        def read(path):
            if path.stem == "factories":
                return encode(self.files["factories"])
            raise FileNotFoundError

        with patch.object(Path, "read_bytes", read):
            rows, problems, _ = job.load_snapshot(Path("fixture"))
        self.assertFalse(rows)
        self.assertEqual(len(problems), 4)
        self.assertTrue(all("FileNotFoundError" in p for p in problems))

    def test_announcement_sequence_is_not_unique(self):
        notice = sample("announcements")
        notice.update(announcement_time="10:00:00", source_record_id="otc:0001:20240229:100000:1")
        self.files["announcements"].append(notice)
        self.assertFalse(self.load()[1])
        notice["source_record_id"] = "sii:0001:20240229:090304:1"
        notice["announcement_time"] = "09:03:04"
        self.assertIn("相同公告", str(self.load()[1]))

    def test_amount_and_base(self):
        self.files["monthly_revenue"][0].update(mom_growth_pct="0", monthly_revenue_twd="10")
        errors = str(self.load()[1])
        self.assertIn("基期", errors)
        self.assertIn("原始金額", errors)

    def test_failure_before_connection(self):
        self.files["announcements"][0]["source_record_id"] = ""
        err = io.StringIO()
        with patch.object(job, "database_action") as action, redirect_stderr(err), \
                patch.object(Path, "read_bytes", lambda p: encode(self.files[p.stem])):
            self.assertEqual(job.main(["--apply"]), 1)
            action.assert_not_called()
        self.assertIn("announcements.csv", err.getvalue())
        self.assertIn("source_record_id", err.getvalue())

    def test_default_offline(self):
        with patch.object(job, "database_action") as action, redirect_stdout(io.StringIO()), \
                patch.object(Path, "read_bytes", lambda p: encode(self.files[p.stem])):
            self.assertEqual(job.main([]), 0)
            action.assert_not_called()

    def test_mock_first_load_and_repeat(self):
        snapshot, issues, _ = self.load()
        self.assertFalse(issues)
        db = {t: job.tuples_for(t, rows) for t, rows in snapshot.items()}
        empty = {t: [] for t in db}
        cursor = Mock()
        with patch.object(job, "read_database", side_effect=[empty, db, db]):
            job.compare_or_insert(cursor, snapshot, True)
            job.compare_or_insert(cursor, snapshot, True)
        calls = cursor.executemany.call_args_list
        self.assertEqual(len(calls), 5)
        self.assertIn("public.company_master", calls[0].args[0])

    def test_mock_partial_changed_extra(self):
        snapshot = self.load()[0]
        db = {t: job.tuples_for(t, rows) for t, rows in snapshot.items()}
        for replacement in [[], db["companies"] * 2, [("內容不同",)]]:
            cursor = Mock()
            current = dict(db, companies=replacement)
            with patch.object(job, "read_database", return_value=current), \
                    self.assertRaises(job.ReviewNeeded):
                job.compare_or_insert(cursor, snapshot, True)
            cursor.executemany.assert_not_called()

    def test_mock_read_only_and_postcheck(self):
        snapshot = self.load()[0]
        empty = {t: [] for t in snapshot}
        cursor = Mock()
        with patch.object(job, "read_database", return_value=empty):
            with self.assertRaises(job.ReviewNeeded):
                job.compare_or_insert(cursor, snapshot, False)
            cursor.executemany.assert_not_called()
            with self.assertRaisesRegex(job.ReviewNeeded, "寫入後對帳不符"):
                job.compare_or_insert(cursor, snapshot, True)

    def test_static_sql_columns(self):
        # 只比對固定排版的欄名、可空性與驗收欄位。SQL 語法仍待實機驗證。
        ddl = (ROOT / "sql/01_schema.sql").read_text(encoding="utf-8")
        verify = (ROOT / "sql/02_verify.sql").read_text(encoding="utf-8")
        tables = re.findall(r"CREATE TABLE public\.(\w+) \((.*?)\n\);", ddl, re.S)
        self.assertEqual([table for table, _ in tables], list(job.COLUMNS))
        for table, body in tables:
            fields = re.findall(r"^    ([a-z_]+) [a-z]+( NOT NULL)?", body, re.M)
            self.assertEqual([k for k, _ in fields], job.COLUMNS[table])
            self.assertEqual({k for k, required in fields if not required}, job.OPTIONAL[table])
            self.assertIn("PRIMARY KEY (" + ", ".join(job.KEYS[table]) + ")", body)
            self.assertIn("public." + table, verify)
            for name in job.OPTIONAL[table]:
                self.assertIn(f"FILTER (WHERE {name} IS NULL)", verify)


if __name__ == "__main__":
    unittest.main()
