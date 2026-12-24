import json
import os
import struct
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import date, datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

from affiliate import check_offers
from core.io import DATA, load_json
from scripts import affiliate_preflight, evening_slot, post_queue, publisher_pipeline, publisher_run
from scripts import threads_publisher, trend_post
from scripts.taiwan_signals import Signal
from scripts.threads_publisher import ThreadsPublishError

TAIPEI = post_queue.TAIPEI
CATALOG = load_json(DATA / "affiliate-catalog.json")
VERIFIED = date.fromisoformat(CATALOG["verified_on"])
IDS = [p["id"] for p in CATALOG["products"] if p["active"]]


def evening(day):
    return datetime.combine(date.fromisoformat(day), evening_slot.OPENS, TAIPEI)


def question(offset, text="今天吃什麼？\n\n認真問。", **extra):
    return {"date": (VERIFIED + timedelta(offset)).isoformat(), "kind": "question", "topic_tag": "日常",
            "text": text, **extra}


def offers(offset, text="我先提名兩樣。\n\n連結放留言。", **extra):
    return {**question(offset, text), "kind": "list", "facts_checked_on": VERIFIED.isoformat(),
            "items": [{"id": pid, "reason": "先看尺寸"} for pid in IDS[:2]], **extra}


class QueueCase(unittest.TestCase):
    def use(self, *posts):
        self.enterContext(patch.object(post_queue, "load_json", return_value={"posts": deepcopy(list(posts))}))
        return post_queue.load_queue()


class QueueTests(QueueCase):
    def test_planned_posts_are_publishable_on_their_dates(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(publisher_pipeline, "PREVIEW", root))
        clock = self.enterContext(patch.object(publisher_pipeline, "datetime"))
        for entry in post_queue.load_queue():
            # Later lists need a new catalog review first. Past ones may use offers that have closed.
            if not VERIFIED <= date.fromisoformat(entry["date"]) <= VERIFIED + check_offers.MAX_REVIEW_AGE:
                continue
            with self.subTest(date=entry["date"]):
                clock.now.return_value = now = evening(entry["date"])
                post = post_queue.queued_post(now)
                (root / "daily.json").write_text(json.dumps([post]), encoding="utf-8")
                self.assertEqual(publisher_pipeline.run_pipeline()["errors"], [])
                reply = publisher_run.build_reply(post)
                self.assertEqual(bool(reply), entry["kind"] == "list")
                self.assertLessEqual(len(publisher_run.ANSWER_LEAD + reply), 500)
                if reply:
                    self.assertTrue(reply.startswith("以下是蝦皮分潤連結"))
                    self.assertIn("留言", post["caption"])
                    self.assertEqual(reply.count("https://s.shopee.tw/"), len(entry["items"]))
                if image := entry.get("image"):
                    header = (post_queue.CARDS / image).read_bytes()[:24]
                    self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n")
                    self.assertEqual(struct.unpack(">II", header[16:]), (1080, 1350))

    def test_mistakes_are_rejected_before_anything_runs(self):
        for posts in (
            [question(1, "看這裡 https://example.com")], [question(1, poll=["好"])], [question(1, topic_tag="#日常")],
            [question(1, poll=["好", "好"])], [question(1, poll=["好", "字" * 26])], [question(1, note="?")],
            [question(1), question(1, "別的")], [question(2), question(1, "別的")], [question(1), question(2)],
            [question(1, items=[])], [offers(1, items=[])], [offers(1, poll=["好", "不好"])],
            [offers(1, facts_checked_on=(VERIFIED + timedelta(2)).isoformat())],
            [offers(1, image="missing-card.png", alt="貓")], [offers(1, also_under="2026-01-01")],
        ):
            with self.subTest(posts=posts), self.assertRaises(ValueError):
                self.use(*posts)

    def test_expired_facts_and_closed_offers_stop_only_lists(self):
        self.use(offers(1), offers(8, "晚了。"), question(9))
        first, late, last = (evening(p["date"]) for p in post_queue.load_queue())
        self.assertEqual(len(post_queue.queued_post(first)["products"]), 2)
        with self.assertRaises(ValueError):
            post_queue.queued_post(late)
        self.assertEqual(post_queue.queued_post(last)["products"], [])
        self.assertIsNone(post_queue.queued_post(last + timedelta(1)))
        closed = {**CATALOG, "products": [{**p, "active": p["id"] != IDS[0]} for p in CATALOG["products"]]}
        with patch.object(post_queue, "load_catalog", return_value=closed), self.assertRaises(ValueError):
            post_queue.queued_post(first)

    def test_a_post_edited_on_threads_still_counts_as_published(self):
        planned = self.use(question(1))[0]
        stamp = evening(planned["date"]).isoformat()
        for text, expected in ((planned["text"], True), ("今天吃什麼？\n改過的第二行", True), ("晚餐時間", False)):
            with self.subTest(text=text):
                posts = [{"id": "1", "text": text, "timestamp": stamp}]
                self.assertEqual(affiliate_preflight.already_posted(posts, date.fromisoformat(planned["date"])), expected)

    def test_questions_go_out_even_when_the_offer_review_is_overdue(self):
        self.use(question(20), offers(21, "清單。"))
        self.enterContext(patch.object(check_offers, "PREVIEW", Path(self.enterContext(tempfile.TemporaryDirectory()))))
        self.enterContext(redirect_stdout(StringIO()))
        for offset, expected in ((20, True), (21, False), (22, False)):
            with self.subTest(offset=offset):
                self.assertEqual(check_offers.prepare(evening((VERIFIED + timedelta(offset)).isoformat()), ""), expected)


class PlannerTests(QueueCase):
    def test_reviewed_post_goes_first_and_trends_fill_the_gaps(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(trend_post, "PREVIEW", root))
        self.enterContext(redirect_stdout(StringIO()))
        fetch = self.enterContext(patch.object(trend_post, "fetch_signals"))
        self.use(question(1), offers(9, "過期清單。"))
        for offset, source in ((1, "queue"), (2, "taiwan-trend"), (9, "taiwan-trend")):
            with self.subTest(offset=offset):
                now = evening((VERIFIED + timedelta(offset)).isoformat())
                fetch.return_value = ([Signal("trends", "NBA", now, 1000)], [])
                trend_post.prepare(now, {}, preview=False, evening_only=True)
                post, = load_json(root / "daily.json")
                self.assertEqual(post["caption_source"], source)


class SendingTests(QueueCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"THREADS_ACCESS_TOKEN": "offline-only", "THREADS_USER_ID": "123"}))
        os.environ.pop("GITHUB_STEP_SUMMARY", None)
        self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(patch.object(threads_publisher.time, "sleep"))
        self.send = self.enterContext(patch.object(threads_publisher, "_send"))

    def writes(self):
        return [(req.full_url.rsplit("/", 1)[-1], {k: v[0] for k, v in parse_qs(req.data.decode()).items()})
                for (req,), _ in self.send.call_args_list if req.data]

    def test_question_with_a_poll_has_no_reply(self):
        self.use(question(1, poll=["去現場", "在家看"]))
        self.send.side_effect = [{"id": "1"}, {"status": "FINISHED"}, {"id": "2"}]
        result = publisher_run.send_pair(post_queue.queued_post(evening(question(1)["date"])), [])
        (_, main), (endpoint, _) = self.writes()
        self.assertEqual(endpoint, "threads_publish")
        self.assertEqual(json.loads(main["poll_attachment"]), {"option_a": "去現場", "option_b": "在家看"})
        self.assertIsNone(result["reply"])

    def test_list_goes_under_the_question_it_answers(self):
        asked = question(1)
        self.use(asked, offers(3, also_under=asked["date"]))
        post = post_queue.queued_post(evening(offers(3)["date"]))
        self.send.side_effect = [{"id": "1"}, {"status": "FINISHED"}, {"id": "2"}] * 3
        publisher_run.send_pair(post, [{"id": "90", "text": "別的"}, {"id": "77", "text": asked["text"]}])
        containers = [fields for endpoint, fields in self.writes() if endpoint == "threads"]
        self.assertEqual([c.get("reply_to_id") for c in containers], [None, "2", "77"])
        self.assertTrue(containers[2]["text"].endswith(containers[1]["text"]))
        # The daily post is complete, so a failure under the old question must not fail the run.
        self.send.side_effect = [{"id": "1"}, {"status": "FINISHED"}, {"id": "2"}] * 2 + [ThreadsPublishError("HTTP 500")]
        self.assertEqual(publisher_run.send_pair(post, [{"id": "77", "text": asked["text"]}])["reply"], {"id": "2"})

    def test_refused_image_falls_back_to_text_with_its_topic(self):
        image = {"url": "https://raw.githubusercontent.com/o/r/main/site/cards/a.png", "alt": "貓"}
        refused = [{"id": "1"}, {"status": "IN_PROGRESS"}, {"status": "ERROR"}]
        self.send.side_effect = refused * 2 + [{"id": "3"}, {"status": "FINISHED"}, {"id": "4"}]
        self.assertEqual(threads_publisher.publish_main("測試", topic_tag="跨年", image=image), {"id": "4"})
        self.assertEqual([(w.get("media_type"), w.get("topic_tag")) for _, w in self.writes()],
                         [("IMAGE", "跨年"), ("IMAGE", None), ("TEXT", "跨年"), (None, None)])
        self.assertEqual(self.writes()[0][1]["image_url"], image["url"])
        for bad in ({"url": "http://example.com/a.png", "alt": ""}, {"url": "https://example.com/a.png?x=1", "alt": ""}):
            with self.assertRaises(ThreadsPublishError):
                threads_publisher.create_container("測試", image=bad)

    def test_refused_reply_is_tried_again_without_a_second_main_post(self):
        self.use(offers(1))
        ready = [{"id": "1"}, {"status": "FINISHED"}, {"id": "2"}]
        self.send.side_effect = ready + [ThreadsPublishError("HTTP 400")] * 2 + ready
        self.assertEqual(publisher_run.send_pair(post_queue.queued_post(evening(offers(1)["date"])), [])["reply"], {"id": "2"})
        self.assertEqual([endpoint for endpoint, _ in self.writes()],
                         ["threads", "threads_publish", "threads", "threads", "threads", "threads_publish"])
        for error in (["HTTP 400"] * 3, ["Network failure"]):
            with self.subTest(error=error):
                self.send.side_effect = ready + [ThreadsPublishError(e) for e in error]
                with self.assertRaisesRegex(ThreadsPublishError, "is live"):
                    publisher_run.send_pair(post_queue.queued_post(evening(offers(1)["date"])), [])

    def test_probe_reports_each_refused_post_and_never_publishes(self):
        self.use(question(1), offers(2))
        self.enterContext(patch.object(affiliate_preflight, "recent_posts", return_value=[{"id": "9"}]))
        self.send.side_effect = [ThreadsPublishError("HTTP 400")] + [{"id": "1"}, {"status": "FINISHED"}] * 2
        self.assertFalse(post_queue.probe(post_queue.upcoming(VERIFIED)))
        self.assertEqual({endpoint for endpoint, _ in self.writes()}, {"threads"})
        self.assertEqual(self.writes()[-1][1]["reply_to_id"], "9")


class EveningTests(unittest.TestCase):
    def test_early_runs_wait_for_half_past_eight(self):
        for clock, expected in (("12:40:00", 0), ("14:59:59", 0), ("15:00:00", 19800), ("20:29:30", 30),
                                ("20:30:00", 0), ("23:50:00", 0)):
            with self.subTest(clock=clock):
                now = datetime.fromisoformat(f"2026-12-24T{clock}+08:00")
                self.assertEqual(evening_slot.seconds_to_wait(now), expected)


if __name__ == "__main__":
    unittest.main()
