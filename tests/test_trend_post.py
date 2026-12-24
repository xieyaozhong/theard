import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from core.io import DATA, load_json
from scripts import publisher_pipeline, trend_post
from scripts.affiliate_preflight import already_posted, daily_history
from scripts.affiliate_scenes import CAPTION_SCENES, KEYWORD_TAGS, SCENES, topic_tag
from scripts.daily_production import LINK_POOL_CAPTIONS
from scripts.publisher_pipeline import validate_content
from scripts.publisher_run import build_reply
from scripts.taiwan_signals import Signal
from scripts.trend_planner import TAIPEI, match_products, plan, ranked_scenes, valid_plan

NOW = datetime(2026, 12, 13, 9, 30, tzinfo=TAIPEI)
TODAY = NOW.date()
CATALOG = load_json(DATA / "affiliate-catalog.json")
NBA = Signal("trends", "nba線上看", NOW, 1000)
CONCERT = Signal("trends", "演唱會", NOW, 100)


def choose(*signals, history=None, catalog=CATALOG):
    return plan(ranked_scenes(list(signals), NOW, history or {}), catalog, NOW)


class PlanningTests(unittest.TestCase):
    def test_catalog_and_every_hook_have_four_distinct_useful_offers(self):
        self.assertEqual(sum(len(s.captions) for s in SCENES), len(CAPTION_SCENES))
        for caption, scene in CAPTION_SCENES.items():
            with self.subTest(caption=caption):
                products = match_products(scene, CATALOG, TODAY)
                self.assertEqual(len(products), 4)
                post = {"caption": caption, "products": products, "caption_source": "taiwan-trend"}
                self.assertFalse(validate_content([post]))
                self.assertTrue(15 <= len(caption) <= 35)
                reply = build_reply(post)
                self.assertLessEqual(len(reply), 500)
                self.assertIn("分潤", reply)
                self.assertEqual(reply.count("https://s.shopee.tw/"), 4)
                for p in products:
                    self.assertIn(p["title"], reply)
                    self.assertIn(p["reason"], reply)
                    self.assertIn(p["reply_url"], reply)
        self.assertEqual({p["category"] for p in CATALOG["products"]},
                         {category for s in SCENES for category in s.needs})

    def test_traffic_recency_and_relevant_needs(self):
        post = choose(CONCERT, NBA)
        self.assertTrue(valid_plan(post, CATALOG, NOW))
        self.assertIn("NBA", post["caption"])
        self.assertEqual([p["category"] for p in post["products"]], ["stand", "earbuds", "cable", "power"])
        older = Signal("trends", NBA.title, NOW - timedelta(hours=20), NBA.traffic)
        self.assertIn("演唱會", choose(older, CONCERT)["caption"])

    def test_pending_stock_disclosure_and_no_claims_in_any_scene(self):
        for caption, scene in CAPTION_SCENES.items():
            with self.subTest(caption=caption):
                products = match_products(scene, CATALOG, TODAY)
                post = {"caption_source": "taiwan-trend", "caption": caption, "products": products}
                self.assertNotIn("庫存", build_reply(post))
                products[-1]["stock_status"] = "unknown"
                self.assertFalse(validate_content([post]))
                reply = build_reply(post)
                self.assertIn("庫存與規格請以商品頁為準", reply)
                self.assertIn("分潤", reply)
                self.assertEqual(reply.count("https://s.shopee.tw/"), 4)
                self.assertLessEqual(len(reply), 500)

    def test_stock_claim_on_unverified_offer_blocks_publication(self):
        post = choose(NBA)
        post["products"][0].update(stock_status="unknown", reason="現貨立即出貨")
        self.assertTrue(validate_content([post]))

    def test_two_distinct_headlines_required_without_search_trend(self):
        one = Signal("news", "冷氣團來了", NOW)
        two = Signal("news", "週末降溫", NOW)
        self.assertIsNone(choose(one, one))
        self.assertIn("降溫", choose(one, two)["topic"])

    def test_stale_future_sensitive_unrelated_or_no_evidence(self):
        for s in (Signal("trends", "NBA", NOW - timedelta(hours=25)),
                  Signal("trends", "演唱會", NOW + timedelta(minutes=1)),
                  Signal("trends", "颱風災情 陣雨", NOW),
                  Signal("trends", "捷運", NOW, context="重大事故"),
                  Signal("trends", "股價", NOW, context="NBA"),
                  Signal("news", "演唱會取消", NOW), Signal("untrusted", "NBA", NOW)):
            self.assertIsNone(choose(s))
        self.assertIsNone(choose())

    def test_light_captions_never_follow_bad_news(self):
        for title, context in (
            ("演唱會", "知名歌手過世 演唱會取消"), ("演唱會", "樂迷緬懷 歌手辭世一週年"),
            ("北捷", "北捷列車故障 通勤族受困"), ("北捷", "男子持刀砍人 傷者送醫"),
            ("高鐵", "高鐵沿線停電 旅客驚魂"), ("馬拉松", "跑者倒地 OHCA 搶救"),
        ):
            with self.subTest(title=title, context=context):
                self.assertIsNone(choose(Signal("trends", title, NOW, 5000, context)))
        for title in ("北捷跨年不收班", "總冠軍賽太刺激 NBA"):
            with self.subTest(title=title):
                self.assertIsNotNone(choose(Signal("trends", title, NOW, 5000)))

    def test_never_copy_raw_feed_into_post_or_reply(self):
        post = choose(Signal("trends", "NBA 秘密內容 https://bad.example", NOW))
        self.assertNotIn("秘密內容", str(post))
        self.assertNotIn("bad.example", build_reply(post))

    def test_distinguish_similar_but_unrelated_topics(self):
        for title in ("WNBA選秀", "房市降溫", "科技品牌人氣降溫"):
            self.assertIsNone(choose(Signal("trends", title, NOW)))
        train = ranked_scenes([Signal("trends", "高鐵春節搶票", NOW)], NOW, {})
        self.assertEqual([c.scene.name for c in train], ["搭火車出遠門"])
        self.assertIn("降溫", choose(Signal("trends", "氣象署發布週末降溫預報", NOW))["topic"])

    def test_missing_duplicate_or_invalid_offer_skips_scene_without_filler(self):
        for changes in ({"active": False}, {"reply_url": "https://s.shopee.tw.bad.example/a"},
                        {"reply_url": CATALOG["products"][1]["reply_url"]}):
            catalog = deepcopy(CATALOG)
            next(p for p in catalog["products"] if p["category"] == "cable").update(changes)
            self.assertIsNone(choose(NBA, catalog=catalog))
            self.assertIn("演唱會", choose(NBA, CONCERT, catalog=catalog)["topic"])

    def test_no_repeated_opening_and_prefers_a_different_scene(self):
        previous = choose(NBA)["caption"]
        history = {previous: "2026-12-12"}
        self.assertIn("演唱會", choose(NBA, CONCERT, history=history)["caption"])
        self.assertNotEqual(choose(NBA, history=history)["caption"], previous)
        exhausted = {caption: "2026-12-05" for caption in CAPTION_SCENES[previous].captions}
        self.assertIsNone(choose(NBA, history=exhausted))

    def test_detect_old_and_new_captions_without_recording_unrelated_posts(self):
        for text in (*LINK_POOL_CAPTIONS, *CAPTION_SCENES):
            rows = [{"text": text, "timestamp": "2026-12-12T16:01:00Z"},
                    {"text": text, "timestamp": "2026-12-12T15:30:00Z"},
                    {"text": "個人貼文"}]
            self.assertTrue(already_posted(rows, TODAY))
            self.assertEqual(daily_history(rows), {text: TODAY.isoformat()})

    def test_topic_tags_follow_threads_rules_and_the_matched_word(self):
        for tag in [s.tag for s in SCENES] + [tag for _, tag in KEYWORD_TAGS]:
            self.assertRegex(tag, r"^[^.&#]{1,50}$")
        self.assertEqual(choose(NBA)["topic_tag"], "NBA Threads")
        scenes = {s.name: s for s in SCENES}
        for name, keyword, tag in (("外出用手機看球", "中職", "棒球"), ("外出用手機看球", "英超", "日常"),
                                   ("晚上逛燈會拍照", "耶誕城", "聖誕節"), ("晚上逛燈會拍照", "燈會", "旅遊"),
                                   ("換手機整理舊配件", "iphone", "Apple"), ("搭捷運換車", "捷運", "日常")):
            self.assertEqual(topic_tag(scenes[name], keyword), tag)
        self.assertFalse(valid_plan({**choose(NBA), "topic_tag": "其他"}, CATALOG, NOW))

    def test_substitution_stale_and_previous_day_rejected(self):
        post = choose(NBA)
        self.assertFalse(valid_plan(post, CATALOG, NOW + timedelta(hours=16)))
        self.assertFalse(valid_plan({**post, "published": "2026-12-11T01:00:00Z"}, CATALOG, NOW))
        post["products"][1] = choose(CONCERT)["products"][1]
        self.assertFalse(valid_plan(post, CATALOG, NOW))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.out = self.root / "outputs"
        self.summary = self.root / "summary"
        self.enterContext(patch.dict(os.environ, {
            "THEARD_TREND_MODE": "1", "GITHUB_OUTPUT": str(self.out),
            "GITHUB_STEP_SUMMARY": str(self.summary),
        }))
        self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(patch.object(trend_post, "PREVIEW", self.root))
        self.enterContext(patch.object(publisher_pipeline, "PREVIEW", self.root))
        self.enterContext(patch("scripts.post_queue.load_posts", return_value=([], [])))
        self.enterContext(patch("scripts.evening_slot.load_json", return_value={"post_at": "20:30"}))
        self.fetch = self.enterContext(patch.object(trend_post, "fetch_signals", return_value=([NBA], [])))
        self.history = {LINK_POOL_CAPTIONS[1]: TODAY.isoformat()}

    def test_live_skip_and_no_legacy_fallback(self):
        (self.root / "daily.json").write_text('[{"old":true}]', encoding="utf-8")
        trend_post.prepare(NOW, self.history, preview=False)
        self.fetch.assert_not_called()
        self.assertIn("ready=false", self.out.read_text())
        self.assertEqual(publisher_pipeline.run_pipeline()["status"], "BLOCKED")

    def test_preview_still_works_on_day_already_posted(self):
        trend_post.prepare(NOW, self.history, preview=True)
        self.assertIn("ready=true", self.out.read_text())
        post, = json.loads((self.root / "daily.json").read_text(encoding="utf-8"))
        self.assertTrue(valid_plan(post, CATALOG, NOW))
        self.assertIn(post["caption"], self.summary.read_text(encoding="utf-8"))

    def test_unattended_runs_post_only_in_the_evening(self):
        for clock, expected in (("12:40", False), ("20:29", False), ("20:30", True),
                                ("23:45", True), ("23:46", False), ("03:10", False)):
            with self.subTest(clock=clock):
                self.out.unlink(missing_ok=True)
                hour, minute = map(int, clock.split(":"))
                now = NOW.replace(hour=hour, minute=minute)
                self.fetch.return_value = ([Signal("trends", "NBA", now, 1000)], [])
                trend_post.prepare(now, {}, preview=False, evening_only=True)
                self.assertIn(f"ready={str(expected).lower()}", self.out.read_text())
        # A reviewed manual run may still publish at any hour.
        self.out.unlink()
        self.fetch.return_value = ([NBA], [])
        trend_post.prepare(NOW, {}, preview=False)
        self.assertIn("ready=true", self.out.read_text())

    def test_several_quiet_days_fail_visibly(self):
        self.fetch.return_value = ([Signal("trends", "無關話題", NOW)], [])
        caption = LINK_POOL_CAPTIONS[0]
        trend_post.prepare(NOW, {caption: "2026-12-11"}, preview=False)
        with self.assertRaises(SystemExit):
            trend_post.prepare(NOW, {caption: "2026-12-10"}, preview=False)
        trend_post.prepare(NOW, {caption: "2026-12-10"}, preview=True)
        self.assertNotIn("ready=true", self.out.read_text())

    def test_network_failure_vs_no_match(self):
        self.fetch.return_value = ([Signal("trends", "無關話題", NOW)], [])
        trend_post.prepare(NOW, {}, preview=False)
        self.assertIn("ready=false", self.out.read_text())
        self.fetch.return_value = ([], ["Unavailable"])
        with self.assertRaises(SystemExit):
            trend_post.prepare(NOW, {}, preview=False)
        self.assertNotIn("ready=true", self.out.read_text())


if __name__ == "__main__":
    unittest.main()
