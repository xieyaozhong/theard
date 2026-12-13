"""Refresh reviewed offers from a new Shopee Taiwan product-offer export."""
from __future__ import annotations

import argparse
import csv
import json
import re
import tempfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

CATALOG = Path(__file__).resolve().parents[1] / "data" / "affiliate-catalog.json"
TAIPEI = ZoneInfo("Asia/Taipei")
FIELDS = {"商品編號", "商品名稱", "商品連結", "推廣連結", "分潤率"}


def refresh_catalog(csv_path: Path, catalog_path: Path = CATALOG) -> int:
    catalog = json.loads(catalog_path.read_text(encoding="utf-8-sig"))
    products = catalog["products"]
    active = {p["id"]: p for p in products if p["active"] is True}
    owners = {p["reply_url"]: p["id"] for p in products}
    if not active or len(owners) != len(products) or len(set(owners.values())) != len(products):
        raise ValueError("Expected active products with unique catalog IDs and links.")

    # The CSV has no embedded date. Reusing a download should preserve its date.
    exported = datetime.fromtimestamp(csv_path.stat().st_mtime, TAIPEI).date()
    if not date.fromisoformat(catalog["verified_on"]) <= exported <= datetime.now(TAIPEI).date():
        raise ValueError("Export is older than the catalog or dated in the future.")
    seen = set()
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        fields = reader.fieldnames or []
        if not FIELDS.issubset(fields) or len(fields) != len(set(fields)):
            raise ValueError("Expected the official Taiwan product offer CSV headers.")
        for row in reader:
            if None in row or any(not (row[key] or "").strip() for key in FIELDS):
                raise ValueError(f"Incomplete offer at line {reader.line_num}.")
            pid = row["商品編號"]
            if pid not in active:
                continue
            link, rate = row["推廣連結"], row["分潤率"]
            if (
                pid in seen or not re.fullmatch(r"[0-9]+", pid)
                or not re.fullmatch(r"https://shopee\.tw/product/[0-9]+/" + pid, row["商品連結"])
                or not re.fullmatch(r"https://s\.shopee\.tw/[a-zA-Z0-9_-]+", link)
                or owners.get(link, pid) != pid
                or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?%", rate)
                or not 0 < Decimal(rate[:-1]) <= 100
            ):
                raise ValueError(f"Invalid or duplicate offer at line {reader.line_num}.")
            active[pid]["reply_url"] = link
            owners[link] = pid
            seen.add(pid)
    if seen != set(active):
        raise ValueError("Missing active products. Review unavailable offers before refreshing.")

    catalog["verified_on"] = exported.isoformat()
    payload = json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"
    with tempfile.NamedTemporaryFile(dir=catalog_path.parent, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        path.write_text(payload, encoding="utf-8", newline="\n")
        path.replace(catalog_path)
    finally:
        path.unlink(missing_ok=True)
    return len(seen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path)
    args = parser.parse_args()
    try:
        count = refresh_catalog(args.csv_path)
    except (OSError, csv.Error, ValueError, KeyError, TypeError) as exc:
        parser.error(f"Catalog unchanged. {exc}")
    print(f"Refreshed {count} reviewed offers.")
