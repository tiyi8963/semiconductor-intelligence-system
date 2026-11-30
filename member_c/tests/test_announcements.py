import contextlib
import io
import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import collect_announcements
import etl_announcements
from common import snapshots


class AnnouncementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.october = [meta for meta in snapshots("announcements")
                       if meta.get("period") == "2026-10"]
        august = next(meta for meta in snapshots("revenue_scope")
                      if meta.get("source_file", "").endswith("/3413_mops_2026-08.html"))
        cls.august = dict(august, period="2026-08", market="TWSE", source_name="MOPS_ANNOUNCEMENT")

    def run_etl(self, metas, *argv):
        with (patch.object(sys, "argv", ["etl_announcements.py", *argv]),
              patch.object(etl_announcements, "snapshots", return_value=iter(metas)),
              patch.object(etl_announcements, "write_csv") as write,
              patch.object(etl_announcements, "report") as report):
            code = etl_announcements.main()
        rows = write.call_args.args[2] if write.called else None
        return code, rows, "\n".join(report.call_args.args[1])

    def test_two_actual_months_preserve_october(self):
        code, original, _ = self.run_etl(self.october, "--month", "2026-10")
        self.assertFalse(code)
        self.assertEqual(len(original), 20)
        code, merged, report = self.run_etl(
            self.october + [self.august], "--month", "2026-08")
        self.assertTrue(code)  # The August scope source includes only one company.
        self.assertEqual([row for row in merged if row["announcement_date"][:7] == "2026-10"], original)
        self.assertGreater(Counter(row["announcement_date"][:7] for row in merged)["2026-08"], 0)
        self.assertEqual(len({row["source_record_id"] for row in merged}), len(merged))
        self.assertLess(len({row["announcement_id"] for row in merged}), len(merged))
        self.assertIn("2026-08 3131 擷取失敗或未查詢", report)

    def test_unqueried_month_preserves_existing_rows(self):
        code, original, _ = self.run_etl(self.october)
        self.assertFalse(code)
        code, rows, report = self.run_etl(self.october, "--start", "2026-10", "--end", "2026-11")
        self.assertTrue(code)
        self.assertEqual(rows, original)
        self.assertIn("2026-11 3131 擷取失敗或未查詢", report)
        self.assertIn("2026-10 3583 查詢成功，來源明示無公告", report)

    def test_failed_retries_preserve_existing_rows(self):
        _, original, _ = self.run_etl(self.october)
        bad = [dict(meta, error="timeout") for meta in self.october if "source_file" in meta]
        code, rows, _ = self.run_etl(self.october + bad)
        self.assertFalse(code)
        self.assertEqual(rows, original)
        code, rows, _ = self.run_etl(bad)
        self.assertTrue(code)
        self.assertIsNone(rows)

    def test_collector_combines_range_and_repeated_months(self):
        argv = ["collect_announcements.py", "--start", "2026-08", "--end", "2026-09",
                "--month", "2026-09", "--month", "2026-10"]
        with (patch.object(sys, "argv", argv),
              patch.object(collect_announcements, "collect") as runner):
            collect_announcements.main()
            run = runner.call_args.args[1]
        class Recorder:
            def get(self, filename, url, validator, **query):
                requests[query["period"]] += 1
                return {}
        requests = Counter()
        self.assertFalse(run(Recorder()))
        self.assertEqual(requests, {"2026-08": 15, "2026-09": 15, "2026-10": 15})

    def test_invalid_range_does_not_collect(self):
        with (patch.object(sys, "argv", ["collect_announcements.py", "--start", "2026-08"]),
              patch.object(collect_announcements, "collect") as collect,
              contextlib.redirect_stderr(io.StringIO()),
              self.assertRaises(SystemExit) as exit_code):
            collect_announcements.main()
        self.assertEqual(exit_code.exception.code, 2)
        collect.assert_not_called()

    def test_ambiguous_event_date_keeps_official_body(self):
        record_id = "sii:3583:20250107:103619:1"
        listing, detail = {}, {}
        for meta in snapshots("announcements"):
            if "source_file" not in meta:
                continue
            if meta.get("period") == "2025-01" and meta.get("stock_code") == "3583":
                listing = meta
            if meta.get("record_id") == record_id:
                detail = meta
        rows = etl_announcements.parse_list(etl_announcements.text_file(listing), listing)
        row, = [row for row in rows if row["source_record_id"] == record_id]
        body = etl_announcements.details(etl_announcements.text_file(detail), row)
        self.assertTrue(body["announcement_content"])
        self.assertEqual(body["event_date"], "")
        self.assertEqual(body["quality_flags"], "invalid_event_date")


if __name__ == "__main__":
    unittest.main()
