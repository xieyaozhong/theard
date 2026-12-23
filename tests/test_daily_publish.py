import os
import sys
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs
from unittest.mock import patch

from scripts import affiliate_preflight, publisher_run, threads_publisher
from scripts.daily_production import LINK_POOL_CAPTIONS
from scripts.threads_publisher import ThreadsPublishError


class PermissionTests(unittest.TestCase):
    def setUp(self):
        self.token = "dummy-token-for-offline-tests"
        self.enterContext(patch.dict(os.environ, {"THREADS_ACCESS_TOKEN": self.token}))
        self.get_json = self.enterContext(patch.object(affiliate_preflight, "get_json"))
        self.metadata = {
            "user_id": "123",
            "is_valid": True,
            "scopes": ["threads_basic", "threads_content_publish", "threads_manage_replies"],
            "expires_at": int(time.time()) + 30 * 86400,
        }
        self.get_json.return_value = {"data": self.metadata}

    def test_valid_token_for_this_account(self):
        self.assertIsNone(affiliate_preflight.check_permissions("123"))
        self.get_json.assert_called_once()
        self.assertEqual(self.get_json.call_args.args[0], "debug_token")

    def test_each_required_permission_is_enforced(self):
        scopes = self.metadata["scopes"]
        for missing in scopes:
            with self.subTest(missing=missing):
                self.metadata["scopes"] = [s for s in scopes if s != missing]
                with self.assertRaises(ThreadsPublishError) as error:
                    affiliate_preflight.check_permissions("123")
                self.assertNotIn(self.token, str(error.exception))

    def test_invalid_expired_or_wrong_account_token_is_rejected(self):
        for field, value in (("is_valid", False), ("expires_at", 1), ("user_id", "456")):
            with self.subTest(field=field), patch.dict(self.metadata, {field: value}):
                with self.assertRaises(ThreadsPublishError) as error:
                    affiliate_preflight.check_permissions("123")
                self.assertNotIn(self.token, str(error.exception))


class DailyDuplicateTests(unittest.TestCase):
    today = date(2026, 12, 13)

    def test_utc_rollover_at_taipei_midnight(self):
        for timestamp, expected in (
            ("2026-12-12T15:59:59+0000", False),
            ("2026-12-12T16:00:00+0000", True),
            ("2026-12-13T15:59:59Z", True),
            ("2026-12-13T16:00:00Z", False),
        ):
            with self.subTest(timestamp=timestamp):
                post = {"text": LINK_POOL_CAPTIONS[0], "timestamp": timestamp}
                self.assertEqual(affiliate_preflight.already_posted([post], self.today), expected)

    def test_any_daily_template_counts_even_if_not_most_recent(self):
        newer = {"text": "週末散步", "timestamp": "2026-12-13T14:00:00+08:00"}
        for caption in LINK_POOL_CAPTIONS:
            with self.subTest(caption=caption):
                daily = {"text": caption, "timestamp": "2026-12-13T12:30:00+08:00"}
                self.assertTrue(affiliate_preflight.already_posted([newer, daily], self.today))

    def test_unrelated_post_or_empty_history_does_not_block(self):
        post = {"text": "週末散步", "timestamp": "2026-12-13T04:30:00Z"}
        self.assertFalse(affiliate_preflight.already_posted([post], self.today))
        self.assertFalse(affiliate_preflight.already_posted([], self.today))


class DailyWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.summary = Path(self.enterContext(tempfile.TemporaryDirectory())) / "summary"
        self.enterContext(patch.dict(os.environ, {
            "GITHUB_STEP_SUMMARY": str(self.summary),
            "THREADS_ACCESS_TOKEN": "offline-only",
            "THREADS_USER_ID": "123",
            "THEARD_LINK_POOL_MODE": "1",
        }))
        self.preview = {
            "id": "post-001", "caption": LINK_POOL_CAPTIONS[0],
            "products": [{"reply_url": f"https://s.shopee.tw/item{n}"} for n in range(4)],
        }
        for name, value in (
            ("run_pipeline", {"status": "READY_TO_PUBLISH"}),
            ("load_json", [self.preview]), ("save_json", None),
            ("check_permissions", None), ("recent_posts", [{"id": "456"}]),
        ):
            self.enterContext(patch.object(publisher_run, name, return_value=value))
        self.send = self.enterContext(patch.object(threads_publisher, "_send"))
        self.real_args = ["--publish", "--confirm", publisher_run.CONFIRMATION]

    def invoke(self, *args):
        with patch.object(sys, "argv", ["publisher_run.py", *args]):
            publisher_run.main()

    def writes(self):
        return [(req.full_url.rsplit("/", 1)[-1], parse_qs(req.data.decode()))
                for (req,), _ in self.send.call_args_list if req.data]

    def test_dry_run_no_traffic(self):
        self.invoke()
        self.send.assert_not_called()

    def test_probe_never_publishes(self):
        self.preview["topic_tag"] = "旅遊"
        self.send.side_effect = [{"id": "749"}, {"status": "FINISHED"}, {"id": "750"}, {"status": "FINISHED"}]
        self.invoke("--probe-reply")
        (_, main), (_, reply) = self.writes()
        self.assertEqual([endpoint for endpoint, _ in self.writes()], ["threads", "threads"])
        self.assertEqual(main["topic_tag"], ["旅遊"])
        self.assertNotIn("reply_to_id", main)
        self.assertEqual(reply["reply_to_id"], ["456"])
        self.assertNotIn("topic_tag", reply)
        self.assertEqual({f["auto_publish_text"][0] for f in (main, reply)}, {"false"})

    def test_two_distinct_containers_and_two_publish_calls(self):
        self.send.side_effect = [
            {"id": "500"}, {"status": "FINISHED"}, {"id": "501"},
            {"id": "600"}, {"status": "FINISHED"}, {"id": "601"},
            {"permalink": "https://www.threads.com/@tester/post/Ab-1_2"},
            ThreadsPublishError("timeout"),
        ]
        self.invoke(*self.real_args)
        summary = self.summary.read_text(encoding="utf-8")
        self.assertIn("[主文](https://www.threads.com/@tester/post/Ab-1_2)", summary)
        self.assertIn("分潤留言（601）", summary)
        writes = self.writes()
        self.assertEqual([w[0] for w in writes], ["threads", "threads_publish"] * 2)
        self.assertEqual(writes[1][1]["creation_id"], ["500"])
        self.assertEqual(writes[2][1]["reply_to_id"], ["501"])
        self.assertEqual(writes[3][1]["creation_id"], ["600"])
        self.assertIn("分潤", writes[2][1]["text"][0])

    def test_topic_tag_is_sent_with_the_main_post_only(self):
        self.preview["topic_tag"] = "旅遊"
        self.send.side_effect = [
            {"id": "500"}, {"status": "FINISHED"}, {"id": "501"},
            {"id": "600"}, {"status": "FINISHED"}, {"id": "601"},
            ThreadsPublishError("timeout"), ThreadsPublishError("timeout"),
        ]
        self.invoke(*self.real_args)
        self.assertEqual([w[1].get("topic_tag") for w in self.writes()], [["旅遊"], None, None, None])

    def test_refused_tag_falls_back_once_but_other_errors_do_not_retry(self):
        self.send.side_effect = [ThreadsPublishError("HTTP 400 code=100"),
                                 {"id": "500"}, {"status": "FINISHED"}, {"id": "501"}]
        self.assertEqual(threads_publisher.publish_text("測試", topic_tag="旅遊"), {"id": "501"})
        self.assertEqual([w[0] for w in self.writes()], ["threads", "threads", "threads_publish"])
        self.assertNotIn("topic_tag", self.writes()[1][1])
        for tag, error in (("旅遊", "HTTP 500"), ("旅遊", "Network failure"), (None, "HTTP 400")):
            with self.subTest(tag=tag, error=error):
                self.send.reset_mock()
                self.send.side_effect = [ThreadsPublishError(error)]
                with self.assertRaises(ThreadsPublishError):
                    threads_publisher.publish_text("測試", topic_tag=tag)
                self.assertEqual(self.send.call_count, 1)

    def test_malformed_tag_never_leaves_the_machine(self):
        for tag in ("", "a.b", "a&b", "#旅遊", "長" * 51, "a\nb"):
            with self.subTest(tag=tag), self.assertRaises(ThreadsPublishError):
                threads_publisher.create_text_container("測試", topic_tag=tag)
        self.send.assert_not_called()

    def test_summary_only_accepts_public_threads_links_and_handles_failed_lookup(self):
        link = "https://www.threads.com/@tester/post/Ab-1_2"
        with patch.object(publisher_run, "get_json", side_effect=[
            {"permalink": link}, {"permalink": link + "?key=private"}, ThreadsPublishError("timeout")
        ]):
            self.assertEqual(publisher_run.published_link("主文", "501"), f"[主文]({link})")
            self.assertEqual(publisher_run.published_link("主文", "501"), "主文（501）")
            self.assertEqual(publisher_run.published_link("留言", "601"), "留言（601）")

    def test_duplicate_or_bad_link_stops_before_writing(self):
        with patch.object(publisher_run, "already_posted", return_value=True):
            with self.assertRaisesRegex(ThreadsPublishError, "already exists"):
                self.invoke(*self.real_args)
        self.preview["products"][0]["reply_url"] = "https://s.shopee.tw.other.example/test"
        with self.assertRaises(ThreadsPublishError):
            self.invoke(*self.real_args)
        self.send.assert_not_called()

    def test_partial_success_does_not_resend(self):
        self.send.side_effect = [
            {"id": "500"}, {"status": "FINISHED"}, {"id": "501"},
            ThreadsPublishError("HTTP 403"),
        ]
        with self.assertRaisesRegex(ThreadsPublishError, "Parent 501 is live"):
            self.invoke(*self.real_args)
        self.assertEqual(len(self.writes()), 3)

    def test_missing_permission_stops_before_main(self):
        publisher_run.check_permissions.side_effect = ThreadsPublishError("missing")
        with self.assertRaises(ThreadsPublishError):
            self.invoke(*self.real_args)
        self.send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
