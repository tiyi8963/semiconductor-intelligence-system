import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import common


class CollectionTests(unittest.TestCase):
    url = "https://mopsov.twse.com.tw/example"

    def make_collector(self, downloader, snapshots=()):
        with patch.object(common, "batch"), patch.object(common, "snapshots", return_value=snapshots):
            return common.Collector("test", downloader)

    def test_valid_cache_skips_network(self):
        download = Mock()
        prior = {"source_url": self.url + "?b=2&a=1", "source_file": "test"}
        collector = self.make_collector(download, (prior,))
        self.assertIs(collector.get("test.html", self.url + "?a=1&b=2", Mock()), prior)
        self.assertEqual(collector.stats["reused"], 1)
        download.assert_not_called()

    def test_access_limit_stops_immediately(self):
        for status in (401, 403, 429):
            with self.subTest(status=status):
                download = Mock(return_value={"http_status": status, "error": "limit"})
                collector = self.make_collector(download)
                with self.assertRaises(common.SourcePaused):
                    collector.get("test.html", self.url, Mock())
                download.assert_called_once()

    def test_retry_after_stops_without_retrying(self):
        download = Mock(return_value={"http_status": 503, "retry_after": "120", "error": "limit"})
        collector = self.make_collector(download)
        with self.assertRaises(common.SourcePaused):
            collector.get("test.html", self.url, Mock())
        download.assert_called_once()

    def test_targeted_followup_has_one_attempt(self):
        download = Mock(return_value={"http_status": 502, "error": "temporary"})
        collector = self.make_collector(download)
        self.assertIn("error", collector.get("test.html", self.url, Mock(), retry=False))
        download.assert_called_once()

    def test_transient_retry_is_bounded(self):
        download = Mock(return_value={"http_status": 502, "error": "temporary"})
        collector = self.make_collector(download)
        with patch.object(common, "sleep") as delay, patch.object(common, "monotonic", return_value=100):
            for _ in range(2):
                self.assertIn("error", collector.get("test.html", self.url, Mock()))
            with self.assertRaises(common.SourcePaused):
                collector.get("test.html", self.url, Mock())
        self.assertEqual(collector.stats, {"requests": 6, "retries": 3, "reused": 0})
        self.assertEqual([call.args[0] for call in delay.call_args_list], [4, 2, 4, 2, 4])
