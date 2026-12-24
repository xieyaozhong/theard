import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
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
        # An outdated review leaves the daily list as the only source unless a test says otherwise.
        self.reviewed = self.enterContext(patch.object(check_offers, "load_catalog", return_value={
            **CATALOG, "verified_on": (NOW.date() - timedelta(days=8)).isoformat()}))
        self.enterContext(patch("affiliate.daily_offers.PREVIEW", root))
        self.enterContext(patch("scripts.post_queue.load_posts", return_value=([], [])))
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

    def test_zero_stock_or_missing_positive_rate_cannot_fill_required_slot(self):
        for stock, rate in ((0, "11%"), ("out", "11%"), ("unknown", "0%"),
                            ("unknown", None), ("in", "0%"), ("in", None)):
            items = [[p["id"], stock, rate] if p["category"] == "power" else [p["id"], 3, "5%"]
                     for p in self.offers]
            with tempfile.TemporaryDirectory() as directory, patch("affiliate.daily_offers.PREVIEW", Path(directory)):
                payload = process({"checked_at": NOW.isoformat(), "items": items}, NOW,
                                  allow_unverified_stock=True)
            self.assertFalse(check_offers.prepare(NOW, json.dumps(payload)))
            self.assertNotIn("ready=true", self.output.read_text())

    def test_today_pending_offers_can_fill_a_scene_but_remain_unknown(self):
        payload = process({"checked_at": NOW.isoformat(),
                           "items": [[pid, "unknown", "2.5%"] for pid in self.ids]}, NOW,
                          allow_unverified_stock=True)
        self.assertEqual(payload["eligible"], [])
        self.assertCountEqual(payload["pending"], self.ids)
        self.assertTrue(check_offers.prepare(NOW, json.dumps(payload)))
        trend_post.prepare(NOW, {}, preview=False)
        self.assertEqual(publisher_pipeline.run_pipeline()["status"], "READY_TO_PUBLISH")
        post, = load_json(trend_post.PREVIEW / "daily.json")
        self.assertEqual({p["category"] for p in post["products"]},
                         {"stand", "earbuds", "cable", "power"})
        self.assertTrue(all(p["stock_status"] == "unknown" for p in post["products"]))
        # A preview cannot be promoted to confirmed stock by editing the local file.
        post["products"][0]["stock_status"] = "in"
        (trend_post.PREVIEW / "daily.json").write_text(json.dumps([post]), encoding="utf-8")
        self.assertEqual(publisher_pipeline.run_pipeline()["status"], "BLOCKED")

    def test_confirmed_stand_precedes_pending_and_unknown_fills_other_need(self):
        stands = [p["id"] for p in self.offers if p["category"] == "stand"]
        pending_stand, confirmed_stand = stands[:2]
        power = next(p["id"] for p in self.offers if p["category"] == "power")
        items = [[pid, "unknown", "20%"] if pid in {pending_stand, power} else [pid, "in", "1%"]
                 for pid in self.ids if pid not in stands[2:]]
        payload = process({"checked_at": NOW.isoformat(), "items": items}, NOW,
                          allow_unverified_stock=True)
        self.assertTrue(check_offers.prepare(NOW, json.dumps(payload)))
        trend_post.prepare(NOW, {}, preview=False)
        self.assertEqual(publisher_pipeline.run_pipeline()["status"], "READY_TO_PUBLISH")
        post, = load_json(trend_post.PREVIEW / "daily.json")
        selected = {p["id"]: p["stock_status"] for p in post["products"]}
        self.assertEqual(selected, {**dict.fromkeys(payload["eligible"], "in"), power: "unknown"})
        self.assertIn(confirmed_stand, selected)

    def test_only_confirmed_items_survive_taipei_midnight(self):
        midnight = datetime(2026, 12, 14, 16, 0, tzinfo=timezone.utc)
        pending = next(p["id"] for p in self.offers if p["category"] == "power")
        eligible = [pid for pid in self.ids if pid != pending]
        payload = {"date": TODAY, "eligible": eligible, "pending": [pending]}
        self.assertTrue(check_offers.prepare(midnight - timedelta(seconds=1), json.dumps(payload)))
        catalog = check_offers.current_catalog(midnight)
        self.assertEqual(catalog["checked_on"], TODAY)
        self.assertEqual([(p["id"], p["stock_status"]) for p in catalog["products"]],
                         [(pid, "in") for pid in eligible])
        # Four remaining IDs cover only three categories.
        self.assertFalse(check_offers.prepare(midnight, json.dumps(payload)))
        for moment in (midnight - timedelta(days=1, seconds=1), midnight + timedelta(days=1)):
            with self.subTest(moment=moment), self.assertRaises(ValueError):
                check_offers.filter_catalog(CATALOG, payload, moment)

    def test_pending_validates_schema_ids_and_overlap(self):
        confirmed = self.ids[:-1]
        other = self.ids[-1]
        base = {"date": TODAY, "eligible": confirmed, "pending": [other]}
        for change in ({"pending": None}, {"pending": other}, {"pending": {}},
                       {"pending": [other, other]}, {"pending": [confirmed[0]]},
                       {"pending": [int(other)]}, {"pending": ["999999999999999"]},
                       {"pending": [["bad"]]}, {"eligible": other}, {"date": None},
                       {"other": []}):
            with self.subTest(change=change):
                self.assertFalse(check_offers.prepare(NOW, json.dumps(base | change)))
        inactive = {**CATALOG, "products": [
            {**p, "active": False} if p["id"] == other else p for p in CATALOG["products"]
        ]}
        with self.assertRaises(ValueError):
            check_offers.filter_catalog(inactive, base, NOW)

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

    def review(self, days_ago, products=None):
        self.reviewed.return_value = {
            "verified_on": (NOW.date() - timedelta(days=days_ago)).isoformat(),
            "products": CATALOG["products"] if products is None else products,
        }

    def test_failed_daily_check_uses_recent_catalog_review(self):
        yesterday = (NOW - timedelta(days=1)).date().isoformat()
        for raw in ("", "bad", json.dumps({"date": TODAY, "eligible": []}),
                    json.dumps({"date": TODAY, "eligible": self.ids[:1]}),
                    json.dumps({"date": yesterday, "eligible": [], "pending": self.ids}),
                    json.dumps({"date": TODAY, "eligible": ["999999999999999"]})):
            for age in (0, 7):
                with self.subTest(raw=raw, age=age):
                    self.review(age)
                    self.assertTrue(check_offers.prepare(NOW, raw))
                    trend_post.prepare(NOW, {}, preview=False)
                    self.assertEqual(publisher_pipeline.run_pipeline()["status"], "READY_TO_PUBLISH")
                    post, = load_json(trend_post.PREVIEW / "daily.json")
                    self.assertTrue(all(p["stock_status"] == "unknown" for p in post["products"]))
                    self.assertIn("庫存與規格請以商品頁為準", trend_post.build_reply(post))

    def test_valid_daily_list_wins_over_catalog_review(self):
        self.review(0)
        self.assertTrue(self.check(self.ids))
        self.assertEqual({p["id"] for p in check_offers.current_catalog(NOW)["products"]}, set(self.ids))

    def test_old_or_future_review_stops_and_reports_an_error(self):
        for age in (8, -1):
            with self.subTest(age=age), redirect_stdout(StringIO()) as log:
                self.review(age)
                self.assertFalse(check_offers.prepare(NOW, ""))
                self.assertTrue(log.getvalue().startswith("::error::"))
                self.assertEqual(publisher_pipeline.run_pipeline()["status"], "BLOCKED")

    def test_review_expires_between_steps_and_cannot_be_forged(self):
        self.review(7)
        self.assertTrue(check_offers.prepare(NOW, ""))
        trend_post.prepare(NOW, {}, preview=False)
        with self.assertRaises(ValueError):
            check_offers.current_catalog(NOW + timedelta(days=1))
        (check_offers.PREVIEW / "eligible.json").write_text(json.dumps({"catalog": TODAY}), encoding="utf-8")
        self.assertEqual(publisher_pipeline.run_pipeline()["status"], "BLOCKED")

    def test_closed_offers_stay_out_of_the_fallback(self):
        self.review(1, [{**p, "active": p["category"] != "power"} for p in CATALOG["products"]])
        self.assertTrue(check_offers.prepare(NOW, ""))
        trend_post.prepare(NOW, {}, preview=False)
        self.assertEqual(load_json(trend_post.PREVIEW / "daily.json"), [])
        self.review(1, [p for p in CATALOG["products"] if p["category"] in {"fan", "cable", "stand"}])
        self.assertFalse(check_offers.prepare(NOW, ""))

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
