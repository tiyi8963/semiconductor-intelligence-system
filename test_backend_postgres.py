import os
import unittest
from collections import Counter

import requests

from database import fetch_all

from schemas import (
    Company,
    CompanyMasterResponse,
    Factory,
    MonthlyRevenue,
    Announcement
)

BASE_URL = os.getenv(
    "API_BASE_URL",
    "http://127.0.0.1:8000"
)


class PostgreSQLAPITests(unittest.TestCase):

    def get_data(self, path):
        response = requests.get(
            BASE_URL + path,
            timeout=30
        )

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        return response.json()

    def test_companies(self):
        db_rows = fetch_all(
            """
            SELECT company_tax_id
            FROM public.companies
            """
        )

        api_rows = self.get_data("/companies")

        self.assertCountEqual(
            [row["company_tax_id"] for row in db_rows],
            [row["company_tax_id"] for row in api_rows]
        )

    def test_company_details(self):
        companies = self.get_data("/companies")

        for company in companies:
            tax_id = company["company_tax_id"]

            with self.subTest(tax_id=tax_id):
                result = self.get_data(f"/companies/{tax_id}")
                self.assertEqual(result, company)

    def test_company_master(self):
        db_rows = fetch_all(
            """
            SELECT *
            FROM public.company_master
            ORDER BY company_tax_id
            """
        )

        self.assertEqual(
            self.get_data("/company-master"),
            db_rows
        )

    def check_detail_counts(self, table, endpoint):
        companies = fetch_all(
            "SELECT company_tax_id FROM public.companies"
        )

        db_rows = fetch_all(f"""
            SELECT company_tax_id, COUNT(*) AS total
            FROM public.{table}
            GROUP BY company_tax_id
        """)

        counts = Counter({
            row["company_tax_id"]: row["total"]
            for row in db_rows
        })

        for company in companies:
            tax_id = company["company_tax_id"]

            with self.subTest(table=table, tax_id=tax_id):
                api_rows = self.get_data(
                    f"/companies/{tax_id}/{endpoint}"
                )

                self.assertEqual(
                    len(api_rows),
                    counts[tax_id]
                )

                for row in api_rows:
                    self.assertEqual(
                        row["company_tax_id"],
                        tax_id
                    )

    def test_factories(self):
        self.check_detail_counts("factories", "factories")

    def test_monthly_revenue(self):
        self.check_detail_counts(
            "monthly_revenue",
            "monthly-revenue"
        )

    def test_announcements(self):
        self.check_detail_counts(
            "announcements",
            "announcements"
        )

    def test_not_found(self):
        response = requests.get(
            BASE_URL + "/companies/00000000",
            timeout=30
        )

        self.assertEqual(response.status_code, 404)

    def test_invalid_tax_id(self):
        response = requests.get(
            BASE_URL + "/companies/123",
            timeout=30
        )

        self.assertEqual(response.status_code, 422)

    def test_full_data(self):
        datasets = [
            ("companies", None, Company),
            ("company_master", None, CompanyMasterResponse),
            ("factories", "factories", Factory),
            ("monthly_revenue", "monthly-revenue", MonthlyRevenue),
            ("announcements", "announcements", Announcement)
        ]

        companies = fetch_all(
            "SELECT company_tax_id FROM public.companies"
        )

        total = 0

        for table, endpoint, model in datasets:
            rows = fetch_all(f"SELECT * FROM public.{table}")
            expected = []

            for row in rows:
                record = dict(row)

                if table == "announcements":
                    value = record["announcement_time"]

                    if value is not None:
                        record["announcement_time"] = value.isoformat()

                if table == "monthly_revenue":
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

                expected.append(
                    model.model_validate(record).model_dump(
                        mode="json"
                    )
                )

            if table == "companies":
                actual = self.get_data("/companies")

            elif table == "company_master":
                actual = self.get_data("/company-master")

            else:
                actual = []

                for company in companies:
                    tax_id = company["company_tax_id"]

                    actual.extend(
                        self.get_data(
                            f"/companies/{tax_id}/{endpoint}"
                        )
                    )

            with self.subTest(table=table):
                self.assertCountEqual(actual, expected)

            total += len(actual)

            print(f"\n{table}: {len(actual)} 筆")

        print(f"\n總對帳筆數：{total}")


if __name__ == "__main__":
    unittest.main(verbosity=2)