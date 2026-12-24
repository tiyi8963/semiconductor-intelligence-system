"""Run from the project root with python -B dashboard/test_snapshot.py."""
import csv
import http.client
import json
import hashlib
import unittest
import socket
import threading
from unittest.mock import patch
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
TAX = "company_tax_id"
TABLES = {
    "company_master": (15, [TAX], "/company-master"),
    "processed/companies": (15, [TAX], ""),
    "processed/factories": (34, ["factory_registration_id"], "/factories"),
    "processed/monthly_revenue": (879, [TAX, "revenue_month", "reporting_scope"], "/monthly-revenue"),
    "processed/announcements": (1583, ["source_record_id"], "/announcements"),
}


def read(name):
    with (DATA / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, strict=True))


class Snapshot(unittest.TestCase):
    def test_unavailable_upstream(self):
        # Reserve an unused loopback port without listening. No browser CORS
        # enforcement and no changes to the running FastAPI or preview process.
        import local_preview as preview
        with socket.socket() as offline, preview.ThreadingHTTPServer((preview.HOST, 0), preview.Preview) as server:
            offline.bind((preview.HOST, 0))
            with patch.object(preview, "UPSTREAM", offline.getsockname()), patch.object(preview, "PORT", server.server_port):
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                client = http.client.HTTPConnection(preview.HOST, server.server_port, timeout=15)
                try:
                    client.request("GET", "/api/companies", headers={"Connection": "close"})
                    response = client.getresponse()
                    self.assertEqual(response.status, 502)
                    self.assertIn(b"FastAPI unavailable", response.read())
                finally:
                    client.close()
                    server.shutdown()
                    worker.join()

    def test_cors(self):
        direct = http.client.HTTPConnection("127.0.0.1", 8000, timeout=15)
        self.addCleanup(direct.close)
        for origin, method, status in (("http://127.0.0.1:8766", "GET", 200),
                                       ("http://127.0.0.1:8767", "GET", 400),
                                       ("http://127.0.0.1:8766", "POST", 400)):
            direct.request("OPTIONS", "/company-master", headers={"Origin": origin, "Access-Control-Request-Method": method})
            response = direct.getresponse()
            self.assertEqual(response.status, status)
            if status == 200:
                self.assertEqual(response.getheader("Access-Control-Allow-Origin"), origin)
                self.assertEqual(response.getheader("Access-Control-Allow-Methods"), "GET")
            elif origin.endswith("8767"):
                self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            response.read()

    def test_baseline(self):
        master = {r[TAX]: r["stock_code"] for r in read("company_master")}
        for name, (total, fields, _) in TABLES.items():
            rows = read(name)
            keys = [tuple(r[k].strip() for k in fields) for r in rows]
            with self.subTest(table=name):
                self.assertEqual(len(rows), total)
                self.assertTrue(all(all(key) for key in keys))
                self.assertEqual(len(set(keys)), total)
                self.assertEqual({r[TAX] for r in rows}, set(master))
                self.assertTrue(all(None not in r and None not in r.values()
                                    and r.get("stock_code", master[r[TAX]]) == master[r[TAX]]
                                    and r.get("factory_operator_tax_id", r[TAX]) == r[TAX] for r in rows))
            lines = sorted(json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":")) for r in rows)
            digest = hashlib.sha256("\n".join(lines).encode()).hexdigest()
            self.assertIn(digest, Path(__file__).with_name("adapter.js").read_text("utf8"))
            print(name, total, digest[:12])

    def test_live(self):
        direct = http.client.HTTPConnection("127.0.0.1", 8000, timeout=15)
        preview = http.client.HTTPConnection("127.0.0.1", 8766, timeout=15)
        self.addCleanup(direct.close)
        self.addCleanup(preview.close)
        for name, (total, fields, suffix) in TABLES.items():
            rows = []
            for owner in read("company_master") if suffix not in ("", "/company-master") else [None]:
                path = "/company-master" if name == "company_master" else "/companies" + ("/" + owner[TAX] + suffix if owner else "")
                direct.request("GET", path, headers={"Origin": "http://127.0.0.1:8766"})
                response = direct.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader("Access-Control-Allow-Origin"), "http://127.0.0.1:8766")
                body = response.read()
                preview.request("GET", "/api" + path)
                forwarded = preview.getresponse()
                self.assertEqual(forwarded.status, 200)
                self.assertEqual(forwarded.getheader("X-Test-Upstream"), "127.0.0.1:8000")
                self.assertEqual(forwarded.read(), body, path)
                batch = json.loads(body)
                if owner:
                    self.assertTrue(batch and all(r[TAX] == owner[TAX] for r in batch))
                rows.extend(batch)
            self.assertEqual(len(rows), total)
            def key(row):
                return tuple(row[f] for f in fields)
            reference = {key(r): r for r in read(name)}
            self.assertEqual(set(map(key, rows)), set(reference))
            for r in rows:
                self.assertEqual({k: "" if v is None else str(v) for k,v in r.items()}, reference[key(r)])
            print(name, len(rows), "null", sum(v is None for r in rows for v in r.values()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
