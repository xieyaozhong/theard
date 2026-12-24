"""Choose sellable offers: the private daily list first, then the recently reviewed catalog."""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from affiliate.daily_offers import TAIPEI, _unique_keys
from core.io import DATA, PREVIEW, load_json, save_json

# Social commissions did not move once between 2026-12-13 and 2026-12-24; two offers of 32 closed.
MAX_REVIEW_AGE = timedelta(days=7)


def load_catalog() -> dict:
    return load_json(DATA / "affiliate-catalog.json")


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


def reviewed_catalog(catalog: dict, now: datetime) -> dict:
    """Use every active offer while the last complete review is recent. Stock stays unverified."""
    age = now.astimezone(TAIPEI).date() - date.fromisoformat(catalog["verified_on"])
    if not timedelta(0) <= age <= MAX_REVIEW_AGE:
        raise ValueError("The catalog review is outdated or dated in the future.")
    return {**catalog, "products": [dict(p, stock_status="unknown")
                                    for p in catalog["products"] if p["active"] is True]}


def current_catalog(now: datetime) -> dict:
    catalog = load_catalog()
    if os.getenv("THEARD_REQUIRE_DAILY_OFFERS") == "1":
        payload = load_json(PREVIEW / "eligible.json")
        if payload == {"catalog": catalog["verified_on"]}:
            return reviewed_catalog(catalog, now)
        return filter_catalog(catalog, payload, now)
    return catalog


def _fills_a_scene(catalog: dict) -> bool:
    return len({p["category"] for p in catalog["products"]}) >= 4


def _question_ready(now: datetime) -> bool:
    """Lists need offers. Questions, which also stand in for lists and unplanned days, do not."""
    from scripts.post_queue import load_posts

    today = now.astimezone(TAIPEI).date().isoformat()
    dated, reserve = load_posts()
    return bool(reserve) or any(p["date"] == today and p["kind"] == "question" for p in dated)


def prepare(now: datetime, raw: str) -> bool:
    path = PREVIEW / "eligible.json"
    save_json(path, {})
    reviewed = load_catalog()
    choice = None
    try:
        payload = json.loads(raw, object_pairs_hook=_unique_keys)
        catalog = filter_catalog(reviewed, payload, now)
    except (ValueError, KeyError, TypeError):
        message = "沒有台北當日或前一日的每日核對清單。"
    else:
        confirmed = len(payload["eligible"])
        pending = len(catalog["products"]) - confirmed
        message = (f"蝦皮 {catalog['checked_on']} 已確認正分潤且有貨 {confirmed} 件，"
                   f"當日已確認正分潤、庫存待查的候補商品 {pending} 件。")
        if payload.get("pending") and not pending:
            message += "前一日庫存待查的商品已排除。"
        if _fills_a_scene(catalog):
            choice = payload
        else:
            message += "每日清單未滿四種可搭配的品項。"
    if choice is None:
        # A failed daily check used to look like "nothing to sell" and silently stopped the posts.
        verified = reviewed["verified_on"]
        try:
            catalog = reviewed_catalog(reviewed, now)
        except ValueError:
            message += f"商品總表上次核對日是 {verified}，超過 7 天，請重新核對分潤。"
        else:
            if _fills_a_scene(catalog):
                choice = {"catalog": verified}
                message += (f"改用 {verified} 核對過的商品總表共 {len(catalog['products'])} 件，"
                            "留言會提醒讀者以商品頁為準。")
            else:
                message += "商品總表也未滿四種可搭配的品項。"
    if choice is None and _question_ready(now):
        choice = {"question": now.astimezone(TAIPEI).date().isoformat()}
        message = "::warning::" + message + "今天改發不需要商品的提問。"
    ready = choice is not None
    if not ready:
        message += "已停止發文。"
    if ready:
        save_json(path, choice)
    print(("" if ready else "::error::") + message)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as fh:
            fh.write(message + "\n\n")
    if output := os.getenv("GITHUB_OUTPUT"):
        with Path(output).open("a", encoding="utf-8") as fh:
            fh.write(f"ready={str(ready).lower()}\n")
    return ready


if __name__ == "__main__":
    # A red run makes GitHub notify the owner. A green "skipped" run went unnoticed for days.
    raise SystemExit(0 if prepare(datetime.now(TAIPEI), os.environ.get("SHOPEE_DAILY_OFFERS", "")) else 1)
