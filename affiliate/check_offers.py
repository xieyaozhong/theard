"""Apply the private, Taipei-day availability list to reviewed offers only."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from affiliate.daily_offers import TAIPEI, _unique_keys
from core.io import DATA, PREVIEW, load_json, save_json


def filter_catalog(catalog: dict, payload: dict, now: datetime) -> dict:
    today = now.astimezone(TAIPEI).date()
    # GitHub cron runs can start many hours late and cross Taipei midnight.
    # Accept yesterday's verified list too, so a delayed run still publishes
    # instead of skipping a whole day; anything older stays fail-closed.
    fresh = {today.isoformat(), (today - timedelta(days=1)).isoformat()}
    if (not isinstance(payload, dict) or set(payload) != {"date", "eligible"}
            or payload["date"] not in fresh or not isinstance(payload["eligible"], list)):
        raise ValueError("Missing, malformed or outdated daily Shopee observations.")
    ids = payload["eligible"]
    products = {p["id"]: p for p in catalog["products"] if p["active"] is True}
    if (any(not isinstance(pid, str) or pid not in products for pid in ids)
            or len(ids) != len(set(ids))):
        raise ValueError("Unexpected or duplicate ID in daily Shopee observations.")
    # The local collector already sorted the items by the social media rate.
    # Titles, reviewed links and categories always come from the checked-in catalog.
    return {**catalog, "products": [products[pid] for pid in ids], "checked_on": payload["date"]}


def current_catalog(now: datetime) -> dict:
    catalog = load_json(DATA / "affiliate-catalog.json")
    if os.getenv("THEARD_REQUIRE_DAILY_OFFERS") == "1":
        return filter_catalog(catalog, load_json(PREVIEW / "eligible.json"), now)
    return catalog


def prepare(now: datetime, raw: str) -> bool:
    path = PREVIEW / "eligible.json"
    save_json(path, {})
    try:
        payload = json.loads(raw, object_pairs_hook=_unique_keys)
        catalog = filter_catalog(load_json(DATA / "affiliate-catalog.json"), payload, now)
    except (ValueError, KeyError, TypeError):
        message = "未取得台北當日或前一日有效的蝦皮核對結果，暫停這次選品及發文。"
        ready = False
    else:
        count = len(catalog["products"])
        ready = len({p["category"] for p in catalog["products"]}) >= 4
        message = f"蝦皮 {catalog['checked_on']} 核對完成，有庫存且社群分潤率大於零的商品共 {count} 件。"
        if ready:
            save_json(path, payload)
        else:
            message += "未滿四種可搭配的品項，略過本次發文。"
    print(("" if ready else "::warning::") + message)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as fh:
            fh.write(message + "\n\n")
    if output := os.getenv("GITHUB_OUTPUT"):
        with Path(output).open("a", encoding="utf-8") as fh:
            fh.write(f"ready={str(ready).lower()}\n")
    return ready


if __name__ == "__main__":
    prepare(datetime.now(TAIPEI), os.environ.get("SHOPEE_DAILY_OFFERS", ""))
