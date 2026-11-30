import csv
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from common import C, companies
from market_history import announcement_markets, listing_dates, revenue_market, transitions


class HistoryTests(unittest.TestCase):
    def test_listing_dates_and_market_transition(self):
        master = companies()
        listed, emerging = listing_dates(master), transitions()
        self.assertEqual(len(listed), 15)
        self.assertEqual(listed["6953"][0], "2024-05-13")
        self.assertEqual(emerging["6953"]["effective_date"], "2023-06-26")
        self.assertIsNone(revenue_market("6953", "2023-05", master, listed, emerging))
        self.assertEqual(revenue_market("6953", "2024-04", master, listed, emerging), "EMERGING")
        self.assertEqual(revenue_market("6953", "2024-05", master, listed, emerging), "TPEX")
        self.assertEqual(announcement_markets("6953", "2024-04", master, listed, emerging), ("EMERGING", "TPEX"))
        self.assertEqual(announcement_markets("6953", "2024-05", master, listed, emerging), ("EMERGING", "TPEX"))

    def test_previously_accepted_rows_are_preserved(self):
        # Hashes of the version 2 rows in a stable order, independent of CSV line endings.
        cases = (
            ("monthly_revenue.csv", "revenue_month", "2025-11", "2026-10", ("stock_code", "revenue_month"), 180,
             "f5e2dbf40370f199eb36ea4e04e0090ee76210bbdee3a4eb4b49dc7eeb20b4f2"),
            ("announcements.csv", "announcement_date", "2026-10-01", "2026-10-31", ("source_record_id",), 20,
             "ec3fa8d7efbbd4e7ebbb8e8d61dfa3f9e56d8efa8a0f42e1a43f138e65df3e30"),
        )
        for filename, field, start, end, order, count, digest in cases:
            with self.subTest(file=filename):
                with (C / "processed" / filename).open(encoding="utf-8-sig", newline="") as handle:
                    rows = [row for row in csv.DictReader(handle) if start <= row[field] <= end]
                rows.sort(key=lambda row: tuple(row[key] for key in order))
                normalized = json.dumps(rows, sort_keys=True, ensure_ascii=False).encode("utf-8")
                self.assertEqual(len(rows), count)
                self.assertEqual(hashlib.sha256(normalized).hexdigest(), digest)
