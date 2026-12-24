import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from affiliate.daily_offers import TAIPEI
from affiliate.verify_catalog import verify

NOW = datetime(2026, 12, 28, 11, 40, tzinfo=TAIPEI)


class VerifyCatalogTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "catalog.json"
        products = [{"id": str(n), "title": f"商品{n}", "category": c, "active": n != 5}
                    for n, c in enumerate(("stand", "stand", "power", "scarf", "hat"), start=1)]
        self.path.write_text(json.dumps({"verified_on": "2026-12-24", "products": products}), encoding="utf-8")
        self.original = self.path.read_bytes()

    def run_review(self, *items, at=NOW, now=NOW):
        return verify({"checked_at": at.isoformat(), "items": list(items)}, now, self.path)

    def test_complete_review_moves_the_date_without_storing_rates(self):
        result = self.run_review(*[[str(n), "unknown", "18%"] for n in range(1, 5)])
        self.assertEqual(result, {"verified_on": "2026-12-28", "active": 4, "closed": [],
                                  "categories_to_replace": []})
        saved = self.path.read_text(encoding="utf-8")
        self.assertIn('"verified_on": "2026-12-28"', saved)
        self.assertNotIn("18", saved.replace("2026-12-28", ""))
        self.assertIn("商品1", saved)

    def test_closed_offers_are_disabled_and_empty_categories_reported(self):
        result = self.run_review(["1", "out", "20%"], ["2", "in", "5%"], ["3", 9, "1%"], ["4", "unknown", None])
        self.assertEqual(result["closed"], ["商品1", "商品4"])
        self.assertEqual(result["categories_to_replace"], ["scarf"])
        states = {p["id"]: p["active"] for p in json.loads(self.path.read_text("utf-8"))["products"]}
        self.assertEqual(states, {"1": False, "2": True, "3": True, "4": False, "5": False})

    def test_unread_or_signed_out_review_changes_nothing(self):
        rows = [[str(n), "unknown", "18%"] for n in range(1, 5)]
        blank = [[str(n), "unknown", None] for n in range(1, 5)]
        for items in ([], rows[:3], rows[:3] + [["5", "in", "9%"]], rows + [rows[0]], blank,
                      blank[:3] + rows[3:], rows[:3] + [["4", "in", 0.1]], rows[:3] + [["4", "in"]]):
            with self.subTest(items=items), self.assertRaises(ValueError):
                self.run_review(*items)
        for at in (NOW - timedelta(days=1), NOW + timedelta(minutes=1)):
            with self.subTest(at=at), self.assertRaises(ValueError):
                self.run_review(*rows, at=at)
        self.assertEqual(self.path.read_bytes(), self.original)


if __name__ == "__main__":
    unittest.main()
