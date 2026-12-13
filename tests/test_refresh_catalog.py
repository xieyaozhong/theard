import csv
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from affiliate.refresh_catalog import TAIPEI, refresh_catalog


class RefreshCatalogTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.catalog = root / "catalog.json"
        self.export = root / "offers.csv"
        self.now = datetime.now(TAIPEI)
        self.products = [
            {"id": pid, "active": pid != "3", "category": "hat", "title": "針織毛帽",
             "reply_url": "https://s.shopee.tw/old" + pid}
            for pid in ("1", "2", "3")
        ]
        self.catalog.write_text(json.dumps({
            "verified_on": (self.now.date() - timedelta(days=2)).isoformat(),
            "products": self.products,
        }), encoding="utf-8")
        self.original = self.catalog.read_bytes()

    def offer(self, pid):
        return {"商品編號": pid, "商品名稱": "賣場原始標題", "分潤率": "1.5%",
                "商品連結": "https://shopee.tw/product/123/" + pid,
                "推廣連結": "https://s.shopee.tw/new" + pid}

    def export_rows(self, *offers, days_old=1):
        with self.export.open("w", encoding="utf-8-sig", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=self.offer("1").keys())
            writer.writeheader()
            writer.writerows(offers)
        timestamp = (self.now - timedelta(days=days_old)).timestamp()
        os.utime(self.export, (timestamp, timestamp))

    def test_only_reviewed_active_links_change(self):
        self.export_rows(*(self.offer(pid) for pid in ("4", "2", "3", "1")))
        self.assertEqual(refresh_catalog(self.export, self.catalog), 2)
        for p in self.products[:2]:
            p["reply_url"] = self.offer(p["id"])["推廣連結"]
        self.assertEqual(json.loads(self.catalog.read_text("utf-8")), {
            "verified_on": (self.now.date() - timedelta(days=1)).isoformat(),
            "products": self.products,
        })

    def test_invalid_rows_leave_catalog_intact(self):
        for change in (
            {"商品編號": "1"}, {"商品編號": "4"}, {"分潤率": "0%"}, {"分潤率": "NaN%"},
            {"推廣連結": "https://s.shopee.tw.fake.test/new2"}, {"推廣連結": ""},
            {"推廣連結": "https://s.shopee.tw/old1"}, {"推廣連結": "https://s.shopee.tw/new1"},
            {"商品連結": "https://shopee.tw/product/123/1"},
        ):
            with self.subTest(change=change):
                self.export_rows(self.offer("1"), self.offer("2") | change)
                with self.assertRaises(ValueError):
                    refresh_catalog(self.export, self.catalog)
                self.assertEqual(self.catalog.read_bytes(), self.original)

    def test_old_or_future_download_rejected(self):
        for days_old in (4, -1):
            self.export_rows(self.offer("1"), self.offer("2"), days_old=days_old)
            with self.assertRaises(ValueError):
                refresh_catalog(self.export, self.catalog)
            self.assertEqual(self.catalog.read_bytes(), self.original)

    def test_headerless_download_rejected(self):
        self.export.write_text("https://s.shopee.tw/item1\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            refresh_catalog(self.export, self.catalog)
        self.assertEqual(self.catalog.read_bytes(), self.original)
