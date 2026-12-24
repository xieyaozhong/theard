import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from affiliate import daily_offers as offers

NOW = datetime.fromisoformat("2026-12-13T11:30:00+08:00")


class DailyOffersTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(offers, "PREVIEW", root))
        self.sync = self.enterContext(patch.object(offers.subprocess, "run"))
        self.log = self.enterContext(redirect_stdout(StringIO()))
        products = [{"id": str(i), "active": i != 9} for i in range(1, 10)]
        self.enterContext(patch.object(offers, "load_json", return_value={"products": products}))
        self.path = root / "shopee-2026-12-13.json"

    def submit(self, *items, at=NOW, now=NOW, sync=False, allow=False):
        return offers.process({"checked_at": at.isoformat(), "items": list(items)}, now,
                              sync=sync, allow_unverified_stock=allow)

    def test_pending_is_opt_in_positive_separate_and_sorted(self):
        rows = [["1", "unknown", "9%"], ["2", "unknown", "13.5%"], ["3", "unknown", None],
                ["4", "unknown", "0%"], ["5", "in", "1%"], ["6", 0, "19%"], ["7", "out", "21%"]]
        self.assertNotIn("pending", self.submit(*rows))
        payload = self.submit(allow=True, sync=True)
        self.assertEqual(payload, {"date": "2026-12-13", "eligible": ["5"], "pending": ["2", "1"]})
        self.assertEqual(json.loads(self.sync.call_args.kwargs["input"]), payload)
        report = self.path.with_name("shopee-latest.csv").read_text(encoding="utf-8-sig")
        self.assertIn("待確認,,13.5%,候補（庫存待查）", report)
        self.assertEqual(json.loads(self.path.read_text())["items"]["2"]["stock"], "unknown")
        self.assertNotIn("pending", self.submit())
        midnight = NOW + timedelta(days=1)
        self.assertNotIn("pending", self.submit(at=midnight, now=midnight, allow=True))

    def test_commission_refresh_retains_today_stock_and_never_revives_out(self):
        self.submit(["1", 0, "20%"], ["2", "out", "35%"], ["3", 9, "10%"],
                    at=NOW - timedelta(minutes=3))
        updated = self.submit(*[[key, "unknown", "21%"] for key in ("1", "2", "3")], allow=True)
        self.assertEqual(updated, {"date": "2026-12-13", "eligible": ["3"]})
        saved = json.loads(self.path.read_text())["items"]
        self.assertEqual([saved[k]["stock"] for k in ("1", "2", "3")], [0, "out", 9])
        self.assertEqual(saved["3"]["rate"], "21%")

    def test_unresolved_historical_stockouts_block_until_restock(self):
        self.submit(["1", "out", "11%"], ["2", 0, "4%"], ["3", "out", "9%"])
        tomorrow = NOW + timedelta(days=1)
        self.submit(["1", "unknown", "15%"], ["3", 2, "1%"], at=tomorrow, now=tomorrow)
        then = NOW + timedelta(days=2)
        result = self.submit(*[[k, "unknown", "10%"] for k in ("1", "2", "3")],
                             at=then, now=then, allow=True)
        self.assertEqual(result, {"date": "2026-12-15", "eligible": [], "pending": ["3"]})

    def test_only_eligible_ids_in_numeric_order_leave_machine(self):
        self.submit(["1", 0, "20%"], ["2", 2, "9%"], ["3", "in", "10.1%"],
                    ["4", "out", "50%"], ["5", "unknown", "20%"], ["6", "in", None],
                    ["7", "in", "0%"], sync=True)
        self.sync.assert_called_once()
        args, kwargs = self.sync.call_args
        self.assertEqual(args[0], ["gh", "secret", "set", "SHOPEE_DAILY_OFFERS", "--repo", "xieyaozhong/theard"])
        self.assertEqual(json.loads(kwargs["input"]), {"date": "2026-12-13", "eligible": ["3", "2"]})
        self.assertIn("eligible=2 out=2 zero=1 unknown=2 missing=1", self.log.getvalue())
        self.assertNotIn("%", self.log.getvalue())
        stored = json.loads(self.path.read_text())["items"]
        self.assertEqual(stored["3"], {"stock": "in", "rate": "10.1%", "checked_at": NOW.isoformat()})
        report = self.path.with_name("shopee-latest.csv").read_text(encoding="utf-8-sig")
        self.assertIn("有貨,,10.1%,是", report)
        self.assertIn("缺貨,0,20%,否", report)
        self.assertIn("待確認,,20%,否", report)

    def test_partial_update_and_out_of_order_observations(self):
        earlier = NOW - timedelta(minutes=10)
        self.submit(["1", "in", "5%"], ["2", "in", "6%"], at=earlier)
        self.assertEqual(self.submit(["1", "unknown", "12%"])["eligible"], ["2"])
        self.assertEqual(self.submit(["1", "in", "12%"], at=earlier)["eligible"], ["2"])
        self.sync.assert_not_called()
        self.submit(["2", "in", None], sync=True)
        self.assertEqual(json.loads(self.sync.call_args.kwargs["input"])["eligible"], [])

    def test_no_spillover_to_next_taipei_date(self):
        self.submit(["1", "in", "10%"])
        midnight = datetime.fromisoformat("2026-12-14T00:00:00+08:00")
        result = self.submit(at=midnight, now=midnight)
        self.assertEqual(result, {"date": "2026-12-14", "eligible": []})
        self.assertTrue(self.path.exists())

    def test_malformed_does_not_overwrite_or_upload(self):
        self.submit(["1", "in", "15%"])
        saved = self.path.read_bytes()
        for row in (["2", "in", "5%"], ["9", "in", "5%"], ["99", "in", "5%"],
                    [3, 5, "5%"], ["3", True, "15%"], ["3", -1, None],
                    ["3", 1.0, None], ["3", "yes", "8%"], ["3", "in", "nan%"],
                    ["3", "in", "-1%"], ["3", "in", "101%"], ["3", "in", 0.1],
                    ["1", "out", "5%"], ["3", 1]):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.submit(["2", "in", "3%"], row, sync=True)
        self.assertEqual(self.path.read_bytes(), saved)
        self.sync.assert_not_called()

    def test_unread_day_never_replaces_the_uploaded_list(self):
        with self.assertRaisesRegex(ValueError, "Nothing to sync"):
            self.submit(sync=True, allow=True)
        self.sync.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_strict_taipei_time(self):
        for at in (NOW - timedelta(days=1), NOW + timedelta(seconds=1),
                   NOW.replace(tzinfo=None), NOW.astimezone(offers.ZoneInfo("UTC"))):
            with self.subTest(at=at), self.assertRaises(ValueError):
                self.submit(["1", "in", "12%"], at=at)
        self.assertFalse(self.path.exists())

    def test_failed_sync_keeps_local_observations_for_retry(self):
        self.sync.side_effect = subprocess.CalledProcessError(1, "gh")
        with self.assertRaises(subprocess.CalledProcessError):
            self.submit(["1", 4, "5%"], sync=True)
        self.sync.side_effect = None
        self.assertEqual(self.submit(sync=True)["eligible"], ["1"])


if __name__ == "__main__":
    unittest.main()
