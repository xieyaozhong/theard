"""Apply the private, Taipei-day availability list to reviewed offers only."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

from affiliate.daily_offers import TAIPEI, _unique_keys
from core.io import DATA, PREVIEW, load_json, save_json


def filter_catalog(catalog: dict, payload: dict, now: datetime) -> dict:
    today = now.astimezone(TAIPEI).date()
    # Only fully verified offers retain the previous-day grace period for late cron runs.
    fresh = {today.isoformat(), (today - timedelta(days=1)).isoformat()}
    if (not isinstance(payload, dict)
            or set(payload) not in ({"date", "eligible"}, {"date", "eligible", "pending"})
            or not isinstance(payload["date"], str) or payload["date"] not in fresh
            or not isinstance(payload["eligible"], list) or not isinstance(payload.get("pending", []), list)):
        raise ValueError("Missing, malformed or outdated daily Shopee observations.")
    confirmed = payload["eligible"]
    pending = payload.get("pending", [])
    ids = confirmed + pending
    products = {p["id"]: p for p in catalog["products"] if p["active"] is True}
    if (any(not isinstance(pid, str) or not re.fullmatch("[0-9]+", pid) or pid not in products for pid in ids)
            or len(ids) != len(set(ids))):
        raise ValueError("Unexpected or duplicate ID in daily Shopee observations.")
    # The first matching item wins. Keep both rate-sorted groups separate.
    selected = [dict(products[pid], stock_status="in") for pid in confirmed]
    if payload["date"] == today.isoformat():
        selected.extend(dict(products[pid], stock_status="unknown") for pid in pending)
    return {**catalog, "products": selected, "checked_on": payload["date"]}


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
        confirmed = len(payload["eligible"])
        pending = len(catalog["products"]) - confirmed
        ready = len({p["category"] for p in catalog["products"]}) >= 4
        message = (f"蝦皮 {catalog['checked_on']} 已確認正分潤且有貨 {confirmed} 件，"
                   f"當日已確認正分潤、庫存待查的候補商品 {pending} 件。")
        if payload.get("pending") and not pending:
            message += "前一日庫存待查的商品已排除。"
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
