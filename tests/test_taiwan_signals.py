import unittest
from datetime import datetime
from io import BytesIO
from unittest.mock import patch

from scripts import taiwan_signals as rss


NOW = datetime.fromisoformat("2026-12-13T09:30:00+08:00")


def item(title, date="Sun, 13 Dec 2026 01:20:00 GMT", extra=""):
    return f"<item><title>{title}</title><pubDate>{date}</pubDate>{extra}</item>"


def feed(*items):
    return BytesIO(('<rss xmlns:ht="https://trends.google.com/trending/rss"><channel>'
                    + "".join(items) + "</channel></rss>").encode())


class TaiwanSignalsTests(unittest.TestCase):
    @patch.object(rss, "urlopen")
    def test_local_time_and_trend_fields(self, opened):
        extra = ("<ht:approx_traffic>1,000+</ht:approx_traffic>"
                 "<ht:news_item><ht:news_item_title>籃球 &amp; 直播</ht:news_item_title></ht:news_item>")
        opened.side_effect = [
            feed(item(" NBA  線上看 ", "Sat, 12 Dec 2026 17:20:00 -0800", extra)),
            feed(item("nba 線上看"), item("雨天")),
            feed(item("雨天"), item("演唱會")),
        ]
        signals, warnings = rss.fetch_signals(NOW)
        self.assertEqual(warnings, [])
        self.assertEqual([s.title for s in signals], ["NBA 線上看", "雨天", "演唱會"])
        self.assertEqual(signals[0].source, "trends")
        self.assertEqual(signals[0].traffic, 1000)
        self.assertEqual(signals[0].context, "籃球 & 直播")
        self.assertEqual(signals[0].published, NOW.replace(minute=20))

    @patch.object(rss, "urlopen")
    def test_freshness_limits_and_bad_dates(self, opened):
        opened.side_effect = [
            feed(item("expired", "Sat, 12 Dec 2026 01:29:59 GMT"),
                 item("limit", "Sat, 12 Dec 2026 01:30:00 GMT"),
                 item("future", "Sun, 13 Dec 2026 01:30:01 GMT"),
                 item("bad date", "bad"), item("naive", "Sun, 13 Dec 2026 01:30:00"),
                 item("  ")),
            feed(), feed(),
        ]
        signals, warnings = rss.fetch_signals(NOW)
        self.assertEqual([s.title for s in signals], ["limit"])
        self.assertEqual(len(warnings), 2)

    @patch.object(rss, "urlopen")
    def test_partial_outage_and_safe_diagnostics(self, opened):
        opened.side_effect = [TimeoutError("private"), BytesIO(b"<private"), feed(item("演唱會"))]
        signals, warnings = rss.fetch_signals(NOW)
        self.assertEqual([s.source for s in signals], ["entertainment"])
        self.assertEqual(len(warnings), 2)
        self.assertNotIn("private", str(warnings))

    @patch.object(rss, "urlopen")
    def test_no_fallback_when_all_inputs_invalid(self, opened):
        opened.side_effect = [
            BytesIO(b"x" * (rss.MAX_BYTES + 1)), BytesIO(b"<!DOCTYPE rss><rss/>"), OSError(),
        ]
        signals, warnings = rss.fetch_signals(NOW)
        self.assertFalse(signals)
        self.assertEqual(len(warnings), 3)

    def test_naive_reference_time_rejected(self):
        with self.assertRaises(ValueError):
            rss.fetch_signals(NOW.replace(tzinfo=None))


if __name__ == "__main__":
    unittest.main()
