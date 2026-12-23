"""Record one complete review of the catalog from stdin. Commission rates are never stored.

Input: {"checked_at": "YYYY-MM-DDTHH:MM:SS+08:00", "items": [["ID", "in|out|unknown|number", "18%"], ...]}
Every active product must be listed. Use null when the offer page shows no social media rate.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from affiliate.daily_offers import TAIPEI, _save_text, _timestamp, _unique_keys, _validate
from core.io import DATA

CATALOG = DATA / "affiliate-catalog.json"


def verify(batch: dict, now: datetime, path: Path = CATALOG) -> dict:
    if (not isinstance(batch, dict) or set(batch) != {"checked_at", "items"}
            or not isinstance(batch["items"], list)):
        raise ValueError("Invalid batch format.")
    stamp = _timestamp(batch["checked_at"], now.astimezone(TAIPEI))
    catalog = json.loads(path.read_text(encoding="utf-8-sig"))
    active = {p["id"]: p for p in catalog["products"] if p["active"] is True}
    rows = {}
    for row in batch["items"]:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("Expected [product ID, stock, rate].")
        pid, stock, rate = row
        _validate(pid, stock, rate)
        if pid not in active or pid in rows:
            raise ValueError("Unreviewed, inactive or duplicate product.")
        rows[pid] = (stock, rate)
    if unread := active.keys() - rows.keys():
        raise ValueError(f"{len(unread)} active products were not read. The review date stays unchanged.")
    closed = [pid for pid, (stock, rate) in rows.items()
              if stock in ("out", 0) or rate is None or Decimal(rate[:-1]) == 0]
    if len(closed) * 2 > len(active):
        raise ValueError("Most offers look closed. Check the Shopee sign-in before saving this review.")
    for pid in closed:
        active[pid]["active"] = False
    catalog["verified_on"] = stamp.date().isoformat()
    _save_text(path, json.dumps(catalog, ensure_ascii=False, indent=2) + "\n")
    remaining = {p["category"] for p in catalog["products"] if p["active"] is True}
    return {
        "verified_on": catalog["verified_on"], "active": len(active) - len(closed),
        "closed": [active[pid]["title"] for pid in closed],
        "categories_to_replace": sorted({active[pid]["category"] for pid in closed} - remaining),
    }


if __name__ == "__main__":
    try:
        data = json.loads(sys.stdin.read().lstrip("\ufeff"), object_pairs_hook=_unique_keys)
        print(json.dumps(verify(data, datetime.now(TAIPEI)), ensure_ascii=False, indent=2))
    except (KeyError, ValueError, OSError, TypeError) as exc:
        raise SystemExit(f"Catalog unchanged. {exc}") from None
