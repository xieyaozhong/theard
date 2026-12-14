import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from affiliate import check_offers
from affiliate.daily_offers import process, TAIPEI
from core.io import DATA, load_json
from scripts import publisher_pipeline, trend_post
from scripts.taiwan_signals import Signal

NOW = datetime(2026, 12, 14, 12, 30, tzinfo=TAIPEI)
TODAY = NOW.date().isoformat()
CATALOG = load_json(DATA / "affiliate-catalog.json")


class DailyGateTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.output = root / "out"
        self.summary = root / "run"
        self.enterContext(patch.dict(os.environ, {
            "THEARD_REQUIRE_DAILY_OFFERS": "1", "THEARD_TREND_MODE": "1",
            "GITHUB_OUTPUT": str(self.output), "GITHUB_STEP_SUMMARY": str(self.summary),
        }))
        self.enterContext(redirect_stdout(StringIO()))
        for mod in (check_offers, publisher_pipeline, trend_post):
            self.enterContext(patch.object(mod, "PREVIEW", root))
        self.enterContext(patch("affiliate.daily_offers.PREVIEW", root))
        self.enterContext(patch.object(trend_post, "fetch_signals", return_value=(
            [Signal("trends", "NBA", NOW, 1000)], [])))
        self.clock = self.enterContext(patch.object(publisher_pipeline, "datetime"))
        self.clock.now.return_value = NOW
        self.offers = [item for item in CATALOG["products"]
                       if item["category"] in {"power", "stand", "cable", "earbuds"}]
        self.ids = [item["id"] for item in self.offers]

    def check(self, ids):
        return check_offers.prepare(NOW, json.dumps({"date": TODAY, "eligible": ids}))

    def test_complete_flow_picks_higher_rate_within_need_only(self):
        offers = [[pid, "in", "2%"] for pid in self.ids]
        top = next(row for row in offers if row[0] == self.ids[-1])
        top[2] = "19.75%"
        payload = process({"checked_at": NOW.isoformat(), "items": offers}, NOW)
        self.assertTrue(check_offers.prepare(NOW, json.dumps(payload)))
        trend_post.prepare(NOW, {}, preview=False)
        self.assertEqual(publisher_pipeline.run_pipeline()["status"], "READY_TO_PUBLISH")
        post, = load_json(trend_post.PREVIEW / "daily.json")
        self.assertEqual(post["products"][0]["id"], top[0])
        self.assertEqual(post["checked_on"], TODAY)
        self.assertNotIn("19.75", self.summary.read_text(encoding="utf-8"))
        self.assertNotIn("19.75", str(post))
        self.clock.now.return_value = NOW + timedelta(hours=12)
        self.assertEqual(publisher_pipeline.run_pipeline()["status"], "BLOCKED")

    def test_unknown_zero_stock_or_zero_rate_cannot_fill_required_slot(self):
        for stock, rate in ((0, "11%"), ("unknown", "11%"), ("in", "0%"), ("in", None)):
            items = [[p["id"], stock, rate] if p["category"] == "power" else [p["id"], 3, "5%"]
                     for p in self.offers]
            with tempfile.TemporaryDirectory() as directory, patch("affiliate.daily_offers.PREVIEW", Path(directory)):
                payload = process({"checked_at": NOW.isoformat(), "items": items}, NOW)
            self.assertFalse(check_offers.prepare(NOW, json.dumps(payload)))
            self.assertNotIn("ready=true", self.output.read_text())

    def test_invalid_data_and_old_catalog_fail_closed_even_after_success(self):
        self.assertTrue(self.check(self.ids))
        trend_post.prepare(NOW, {}, preview=False)
        for raw in ("", "bad", "[]", '{"date":"2026-12-13","eligible":[]}',
                    '{"date":"2026-12-14","eligible":[],"eligible":[]}',
                    json.dumps({"date": TODAY, "eligible": self.ids + ["999999999999999"]}),
                    json.dumps({"date": TODAY, "eligible": self.ids + self.ids}),
                    json.dumps({"date": TODAY, "eligible": self.ids, "override": True})):
            self.assertFalse(check_offers.prepare(NOW, raw))
            self.assertEqual(publisher_pipeline.run_pipeline()["status"], "BLOCKED")

    def test_yesterdays_verified_list_survives_delayed_run(self):
        # A cron run delayed past Taipei midnight sees yesterday's list.
        yesterday = (NOW - timedelta(days=1)).date().isoformat()
        self.assertTrue(check_offers.prepare(
            NOW, json.dumps({"date": yesterday, "eligible": self.ids})))
        trend_post.prepare(NOW, {}, preview=False)
        post, = load_json(trend_post.PREVIEW / "daily.json")
        self.assertEqual(post["checked_on"], yesterday)
        self.assertEqual(publisher_pipeline.run_pipeline()["status"], "READY_TO_PUBLISH")
        # Two days old is stale and still fails closed.
        stale = (NOW - timedelta(days=2)).date().isoformat()
        self.assertFalse(check_offers.prepare(
            NOW, json.dumps({"date": stale, "eligible": self.ids})))

    def test_unrelated_products_do_not_replace_missing_need(self):
        self.assertTrue(self.check([p["id"] for p in CATALOG["products"] if p["category"] != "earbuds"]))
        trend_post.prepare(NOW, {}, preview=False)
        self.assertEqual(load_json(trend_post.PREVIEW / "daily.json"), [])

    def test_product_urls_match_reviewed_ids(self):
        for p in CATALOG["products"]:
            self.assertRegex(p["product_url"], r"^https://shopee\.tw/product/\d+/" + p["id"] + "$")
            self.assertEqual(p["offer_url"], "https://affiliate.shopee.tw/offer/product_offer/" + p["id"])


if __name__ == "__main__":
    unittest.main()
