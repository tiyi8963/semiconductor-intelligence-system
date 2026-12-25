"""獨立限流測試：直接呼叫 ASGI，無須網路、資料庫或 Uvicorn。"""

import asyncio
import json
import unittest
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import company_api as api


async def request(path, method="GET", headers=None):
    messages = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    await api.app(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "scheme": "http",
            "method": method,
            "path": path,
            "query_string": b"",
            "headers": [
                (key.lower().encode("ascii"), value.encode("ascii"))
                for key, value in (headers or {}).items()
            ],
            "root_path": "",
        },
        receive,
        send,
    )
    start = messages[0]
    body = b"".join(m.get("body", b"") for m in messages)
    response_headers = {
        key.decode("latin-1"): value.decode("latin-1")
        for key, value in start["headers"]
    }
    return start["status"], response_headers, body


class RateLimiterUnitTests(unittest.TestCase):
    def test_sliding_window_and_retry_after(self):
        now = [100.0]
        limiter = api.SlidingWindowRateLimiter(2, 60, lambda: now[0])
        self.assertIsNone(limiter.acquire())
        now[0] = 130.0
        self.assertIsNone(limiter.acquire())
        self.assertEqual(limiter.acquire(), 30)

        now[0] = 159.5
        self.assertEqual(limiter.acquire(), 1)
        self.assertEqual(len(limiter.timestamps), 2)

        now[0] = 160.0
        self.assertIsNone(limiter.acquire())
        self.assertEqual(limiter.acquire(), 30)

    def test_concurrent_requests_share_limit(self):
        limiter = api.SlidingWindowRateLimiter(3, 60, lambda: 100.0)
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(lambda _: limiter.acquire(), range(30)))
        self.assertEqual(results.count(None), 3)
        self.assertEqual(results.count(60), 27)
        self.assertEqual(len(limiter.timestamps), 3)

    def test_invalid_config_rejected(self):
        for limit, window in [(0, 60), (-1, 60), (300, 0), (300, -1)]:
            with self.subTest(limit=limit, window=window):
                with self.assertRaises(ValueError):
                    api.SlidingWindowRateLimiter(limit, window)


class RateLimitAPITests(unittest.TestCase):
    def setUp(self):
        # 使用獨立的計時與額度，測試結束自動還原，避免影響原測試。
        self.now = [100.0]
        self.enterContext(patch.object(api.rate_limiter, "limit", 2))
        self.enterContext(patch.object(api.rate_limiter, "window_seconds", 60))
        self.enterContext(patch.object(api.rate_limiter, "clock", lambda: self.now[0]))
        self.enterContext(patch.object(api.rate_limiter, "timestamps", deque()))
        self.load = self.enterContext(patch.object(api, "load_companies", return_value=[]))

    def call(self, path="/companies", method="GET", headers=None):
        return asyncio.run(request(path, method, headers))

    def exhaust(self):
        self.assertEqual(self.call()[0], 200)
        self.assertEqual(self.call()[0], 200)

    def test_429_prevents_downstream_query_and_resets(self):
        self.exhaust()
        status, headers, body = self.call()
        self.assertEqual(status, 429)
        self.assertEqual(headers["retry-after"], "60")
        self.assertEqual(headers["cache-control"], "no-store")
        self.assertEqual(json.loads(body)["detail"], "請求過於頻繁，請稍後再試")
        self.assertEqual(self.load.call_count, 2)
        self.now[0] += 60
        self.assertEqual(self.call()[0], 200)
        self.assertEqual(self.load.call_count, 3)

    def test_limit_shared_across_get_paths(self):
        self.assertEqual(self.call()[0], 200)
        self.assertEqual(self.call("/openapi.json")[0], 200)
        self.assertEqual(self.call()[0], 429)

    def test_cors_headers_on_429(self):
        self.exhaust()
        origin = api.CORS_ALLOWED_ORIGINS.split(",")[0].strip()
        allowed = self.call(headers={"Origin": origin})
        self.assertEqual(allowed[0], 429)
        self.assertEqual(allowed[1]["access-control-allow-origin"], origin)
        self.assertIn("retry-after", allowed[1]["access-control-expose-headers"].lower())
        rejected = self.call(headers={"Origin": "https://unapproved.invalid"})
        self.assertEqual(rejected[0], 429)
        self.assertNotIn("access-control-allow-origin", rejected[1])

    def test_options_not_counted_and_still_allowed_after_limit(self):
        origin = api.CORS_ALLOWED_ORIGINS.split(",")[0].strip()
        headers = {"Origin": origin, "Access-Control-Request-Method": "GET"}
        self.assertEqual(self.call(method="OPTIONS", headers=headers)[0], 200)
        self.exhaust()
        self.assertEqual(self.call()[0], 429)
        self.assertEqual(self.call(method="OPTIONS", headers=headers)[0], 200)

    def test_post_still_rejected_without_consuming_quota(self):
        self.assertEqual(self.call(method="POST")[0], 405)
        self.exhaust()
        self.assertEqual(self.call()[0], 429)
        self.assertEqual(self.call(method="POST")[0], 405)

    def test_openapi_documents_rate_limit(self):
        status, _, body = self.call("/openapi.json")
        self.assertEqual(status, 200)
        routes = json.loads(body)["paths"]
        self.assertEqual(len(routes), 6)
        for path, spec in routes.items():
            with self.subTest(path=path):
                self.assertIn("429", spec["get"]["responses"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
